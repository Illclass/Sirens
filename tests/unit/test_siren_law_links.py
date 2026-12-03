import unittest
import unittest.mock
from datetime import date
from unittest.mock import MagicMock, patch

from app.db.sirens import law_links


class SirenLawLinksTests(unittest.TestCase):
    def test_backfill_queues_existing_sirens_and_drains_multiple_batches(self):
        connection = MagicMock()
        with patch.object(law_links, "law_link_schema_ready", return_value=True), \
             patch.object(law_links, "queue_missing_law_links", return_value=201) as queue, \
             patch.object(law_links, "process_law_link_batch", side_effect=[True, True, False]) as batch:
            summary = law_links.process_pending_law_links(connection, backfill=True)

        self.assertEqual(summary["queued"], 201)
        self.assertEqual(queue.call_args.args[1], 3)
        self.assertEqual(batch.call_count, 3)

    def test_regular_batch_reads_ocr_and_keeps_prevention_links_separate_from_citations(self):
        connection = MagicMock()
        cursor = connection.cursor.return_value.__enter__.return_value
        cursor.fetchone.return_value = {"ready": True}
        cursor.fetchall.return_value = [{
            "siren_id": "siren", "reference_date": date(2026, 11, 29), "attempts": 0,
            "content_id": 7, "chunks": ["굴착 장비 주변에서 근로자가 작업함"],
            "attachment_texts": ["「산업안전보건법」 제38조", "지게차가 후진 중 근로자와 충돌했다."],
        }]
        explicit = ("산업안전보건법", "제38조")
        related = ("산업안전보건기준에 관한 규칙", "제172조")
        references = {explicit: {"law_article_id": "explicit"}, related: {"law_article_id": "related"}}

        with patch.object(law_links, "read_articles", return_value=references) as read, \
             patch.object(law_links, "update_law_links", return_value=(False, [])) as update:
            summary = law_links.process_pending_law_links(connection)

        read.assert_called_once_with(cursor, {explicit, related}, date(2026, 11, 29))
        self.assertEqual(update.call_args.args[2], [(explicit, "source_citation"), (related, "related_work")])
        self.assertEqual(summary["completed"], 1)

    def test_general_prevention_reference_requires_matching_hazard_and_no_existing_link(self):
        connection = MagicMock()
        cursor = connection.cursor.return_value.__enter__.return_value
        cursor.fetchone.return_value = {"ready": True}
        base = {"reference_date": date(2026, 11, 29), "attempts": 0, "chunks": [], "attachment_texts": []}
        cursor.fetchall.return_value = [
            {**base, "siren_id": "first", "unlinked": True, "accident_type": "감전", "description": "전선에 접촉해 감전됨"},
            {**base, "siren_id": "second", "unlinked": True, "accident_type": "감전", "description": "사고 경위 조사 중"},
            {**base, "siren_id": "third", "unlinked": False, "accident_type": "감전", "description": "전선에 접촉해 감전됨"},
        ]
        general = ("산업안전보건법", "제38조")

        with patch.object(law_links, "read_articles", return_value={general: {}}) as read, \
             patch.object(law_links, "update_law_links", return_value=(False, [])) as update:
            law_links.process_pending_law_links(connection)

        read.assert_called_once_with(cursor, {general}, date(2026, 11, 29))
        self.assertEqual([call.args[2] for call in update.call_args_list], [[(general, "related_work")], [], []])

    def batch_with_pick(self, pick):
        connection = MagicMock()
        cursor = connection.cursor.return_value.__enter__.return_value
        cursor.fetchone.return_value = {"ready": True}
        cursor.fetchall.return_value = [{
            "siren_id": "siren", "reference_date": date(2026, 11, 29), "attempts": 0, "content_id": 7,
            "description": "지게차가 후진 중 근로자와 충돌했다.", "chunks": [],
            "attachment_texts": ["「산업안전보건법」 제38조"],
        }]
        with patch.object(law_links, "read_articles", return_value={}), \
             patch.object(law_links, "update_law_links", return_value=(False, [])) as update:
            summary = law_links.process_pending_law_links(connection, pick=pick)
        return update.call_args.args[2], summary

    def test_applicable_articles_come_after_citations_and_before_work_rules(self):
        cited, rule = ("산업안전보건법", "제38조"), ("산업안전보건기준에 관한 규칙", "제172조")
        duty = ("산업안전보건기준에 관한 규칙", "제179조")
        calls = []

        def pick(connection, row, limit):
            calls.append((row["description"], row["reference_date"], limit))
            return [duty, rule, cited]

        mentions, summary = self.batch_with_pick(pick)

        self.assertEqual(mentions, [(cited, "source_citation"), (duty, "related_work"), (rule, "related_work")])
        self.assertEqual(calls, [("지게차가 후진 중 근로자와 충돌했다.", date(2026, 11, 29), 3)])
        self.assertEqual(summary["applicable"], 1)

    def test_model_failure_keeps_rule_links(self):
        def pick(connection, row, limit):
            raise ValueError("모델 응답 형식 오류")

        mentions, summary = self.batch_with_pick(pick)

        self.assertEqual(mentions, [(("산업안전보건법", "제38조"), "source_citation"),
                                    (("산업안전보건기준에 관한 규칙", "제172조"), "related_work")])
        self.assertEqual(summary["applicable_failed"], 1)

    def test_picker_returns_law_keys_from_applicable_articles(self):
        row = {"description": "지게차 충돌", "reference_date": date(2026, 11, 29)}
        found = [{"law_name": "산업안전보건기준에 관한 규칙", "article_number": "제179조"}]
        with patch.object(law_links, "find_applicable_articles", return_value=found) as find:
            keys = law_links.applicable_picker("client", "model")("connection", row, 3)

        self.assertEqual(keys, [("산업안전보건기준에 관한 규칙", "제179조")])
        self.assertEqual(find.call_args.kwargs, {"client": "client", "model": "model", "as_of": date(2026, 11, 29),
                                                 "top_k": 3})

    def relink(self, apply, before, after):
        connection = MagicMock()
        reads = iter([before, after])
        with patch.object(law_links, "law_link_schema_ready", return_value=True), \
             patch.object(law_links, "queue_relink", return_value=[7, 8]) as queue, \
             patch.object(law_links, "read_siren_law_links", side_effect=lambda cur, ids: next(reads)), \
             patch.object(law_links, "process_law_link_batch", side_effect=[True, False]) as batch:
            summary = law_links.relink_law_links(connection, pick="pick", apply=apply, limit=2)
        return connection, queue, batch, summary

    def test_relink_dry_run_rolls_back_and_lists_changed_articles(self):
        old, new = ("산업안전보건법", "제38조"), ("산업안전보건기준에 관한 규칙", "제42조")
        connection, queue, batch, summary = self.relink(False, {7: {old: "related_work"}, 8: {new: "related_work"}},
                                                        {7: {new: "related_work"}, 8: {new: "related_work"}})

        self.assertIn(unittest.mock.call(force_rollback=True), connection.transaction.call_args_list)
        self.assertEqual(queue.call_args.args[1], 2)
        self.assertEqual(batch.call_args.args[3], "pick")
        self.assertEqual(batch.call_count, 2)
        self.assertEqual((summary["mode"], summary["queued"], summary["changed"], summary["unchanged"]), ("dry_run", 2, 1, 1))
        self.assertEqual(summary["changes"], [{"content_id": 7, "before": ["산업안전보건법 제38조"],
                                               "after": ["산업안전보건기준에 관한 규칙 제42조"]}])

    def test_relink_apply_commits_each_batch(self):
        connection, _, _, summary = self.relink(True, {}, {})

        self.assertNotIn(unittest.mock.call(force_rollback=True), connection.transaction.call_args_list)
        self.assertEqual(summary["mode"], "apply")

    def test_relink_queue_replaces_only_work_rule_articles(self):
        cursor = MagicMock()
        cursor.fetchall.return_value = [{"content_id": 7}]

        self.assertEqual(law_links.queue_relink(cursor, 5), [7])
        sql = cursor.execute.call_args.args[0]
        self.assertIn("relation_basis = 'related_work'", sql)
        self.assertIn("ON CONFLICT (siren_id) DO UPDATE", sql)
        self.assertEqual(cursor.execute.call_args.args[1], (5,))

