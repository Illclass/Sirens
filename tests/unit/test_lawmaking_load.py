import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from app.collectors.moel.state import write_json
from app.db.moel import law, lawmaking
from scripts.moel.lawmaking import load


class LawmakingLoadTests(unittest.TestCase):
    def test_completion_queries_require_notice_details_only_for_lawmaking(self):
        for lookup, feed, notice_required in (
            (law.completed_versions, "MOEL_REVISION", False),
            (law.completed_versions, "MOEL_INSTRUCTION", False),
            (lawmaking.completed_versions, "MOEL_LAWMAKING", True),
        ):
            with self.subTest(feed=feed):
                connection = Mock()
                connection.execute.return_value.fetchall.return_value = [("100", "saved-version")]
                self.assertEqual(lookup(connection, ["100"], feed_code=feed), {"100": "saved-version"})
                sql, params = connection.execute.call_args.args
                self.assertEqual("JOIN legal_notices" in sql, notice_required)
                self.assertEqual(params, (feed, ["100"]))

    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(directory).resolve()
        self.path = self.root / "structured/100.json"
        self.notice_path = self.root / "notices/100.json"
        self.post = {
            "post_id": "100", "title": "규정 개정안", "notice_kind": "행정",
            "source_url": "https://example.test/100", "registered_at": "2026-11-20",
            "body": "의견을 2026년 12월 7일까지 제출", "attachments": [],
        }
        self.notice = {
            **self.post, "notice_number": "2026-522", "opinion_deadline": "2026-12-07",
            "opinion_deadline_sources": [{"source_url": self.post["source_url"], "text": self.post["body"]}],
        }
        write_json(self.path, self.post)
        write_json(self.notice_path, self.notice)

    def test_notice_without_attachments_uses_separate_feed_and_metadata(self):
        connection = Mock()
        with patch("scripts.moel.law_common.load_post.save_law_document", return_value={"chunk_count": 0}) as save:
            result = load.run_load(self.root, "100", connection)

        self.assertEqual((result["processed"], result["failed"]), (1, 0))
        feed, article, attachments, saved_connection = save.call_args.args
        self.assertEqual(feed["code"], "MOEL_LAWMAKING")
        self.assertEqual(article["document_kind"], "law_notice")
        self.assertEqual(article["metadata"]["opinion_deadline"], "2026-12-07")
        self.assertEqual(article["metadata"]["opinion_deadline_sources"], self.notice["opinion_deadline_sources"])
        self.assertEqual(attachments, [])
        self.assertIs(saved_connection, connection)
        self.assertIs(save.call_args.kwargs["save_details"], load.upsert_legal_notice)

    def test_notice_with_different_attachment_url_fails_before_storage(self):
        self.post["attachments"] = [{"file_id": "200", "source_url": "https://example.test/200"}]
        self.notice["attachments"] = [
            {"attachment_file_id": "200", "source_url": "https://example.test/201"},
        ]
        write_json(self.path, self.post)
        write_json(self.notice_path, self.notice)

        with patch.object(load, "load_document") as store:
            with self.assertRaisesRegex(ValueError, "예고 첨부 목록"):
                load.load_article(self.root, self.path, Mock())

        store.assert_not_called()
        self.assertEqual(json.loads(self.path.read_bytes()), self.post)

    def test_only_matching_collected_manifest_authorizes_retirement(self):
        self.post["attachment_manifest"] = []
        write_json(self.path, self.post)
        state_path = self.root / "collection/state.json"
        entry = {"status": "complete", "post": self.post,
                 "record_sha256": hashlib.sha256(self.path.read_bytes()).hexdigest()}
        state = {"version": 1, "board": "lawmaking", "baseline_ids": ["100"], "posts": {"100": entry}}

        with patch("scripts.moel.law_common.load_post.save_law_document") as save:
            load.load_article(self.root, self.path, Mock())
            self.assertFalse(save.call_args.kwargs["complete_manifest"])

            write_json(state_path, state)
            load.load_article(self.root, self.path, Mock())
            self.assertTrue(save.call_args.kwargs["complete_manifest"])

            write_json(self.path, {**self.post, "body": "변경된 수집 기록"})
            with self.assertRaisesRegex(ValueError, "수집 기록이 다릅니다"):
                load.load_article(self.root, self.path, Mock())

            entry["status"] = "failed"
            write_json(state_path, state)
            with self.assertRaisesRegex(ValueError, "수집이 완료되지 않았습니다"):
                load.load_article(self.root, self.path, Mock())

        self.assertEqual(save.call_count, 2)
