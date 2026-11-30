import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

from app.reports.home_generation import (
    GeneratedHome,
    HomeSummaryError,
    generate_home_summary,
    home_source,
    validate_home,
)
from app.reports.home_summary import HOME_SUMMARY_FILE, HOME_SUMMARY_KIND, home_summary, home_summary_block
from app.reports.store import build_paragraphs, store_daily_report
from scripts.reports import run_daily
from tests.unit.test_report_sections import shared_bundle


def client_returning(*responses):
    client = MagicMock()
    client.chat.completions.parse.side_effect = [
        SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(parsed=GeneratedHome.model_validate(value)))])
        for value in responses
    ]
    return client


class HomeGenerationTests(unittest.TestCase):
    def setUp(self):
        self.bundle = shared_bundle()
        self.source = home_source(self.bundle, self.bundle)
        self.key = self.source["topic_ids"][0]

    def written(self, **changes):
        value = {"overview": "작업 중 떨어짐 사망 사고가 있어 고소작업 안전 확인이 필요합니다.",
                 "topics": [{"evidence_id": self.key, "title": "고소작업 중 떨어짐 사고",
                             "summary": "작업자가 떨어져 사망했다."}]}
        return {**value, **changes}

    def test_source_uses_the_briefing_items_and_code_picked_topics(self):
        self.assertEqual(self.source["target_date"], self.bundle["period"]["end"])
        self.assertEqual(len(self.source["items"]), 1)
        self.assertEqual(self.source["topic_ids"], [self.source["items"][0]["evidence_id"]])
        self.assertEqual(self.source["counts"]["사이렌"], 1)

    def test_invalid_answer_is_retried_once_with_the_problem(self):
        bad = self.written(overview="사망 사고 7건이 있었습니다.", topics=[])
        client = client_returning(bad, self.written())

        result = generate_home_summary(self.source, client=client, model="test-model")

        self.assertEqual(result["topics"][0]["title"], "고소작업 중 떨어짐 사고")
        retry_prompt = client.chat.completions.parse.call_args.kwargs["messages"][0]["content"]
        self.assertIn("입력에 없는 숫자(7)", retry_prompt)
        self.assertIn("같은 순서여야 합니다", retry_prompt)

    def test_repeated_failure_raises(self):
        long_title = self.written(topics=[{"evidence_id": self.key, "title": "가" * 31, "summary": "요약했다."}])

        with self.assertRaisesRegex(HomeSummaryError, "30자를 넘었습니다"):
            generate_home_summary(self.source, client=client_returning(long_title, long_title), model="test-model")

    def test_counts_and_report_day_are_allowed_numbers(self):
        result = validate_home(GeneratedHome.model_validate(self.written(
            overview=f"{date.fromisoformat(self.source['target_date']).day}일 사이렌 1건이 있었습니다.")), self.source)

        self.assertIn("사이렌 1건", result["overview"])

        target = date.fromisoformat(self.source["target_date"])
        for overview in (f"{target.year}년 {target.month}월 소식 총 {len(self.source['items'])}건을 모았습니다.",
                         f"'{target.year % 100}년 소식입니다."):
            with self.subTest(overview=overview):
                self.assertEqual(validate_home(GeneratedHome.model_validate(self.written(overview=overview)),
                                               self.source)["overview"], overview)

    def test_day_without_news_does_not_call_the_model(self):
        client = MagicMock()
        result = generate_home_summary({**self.source, "items": [], "topic_ids": []}, client=client, model="m")

        client.chat.completions.parse.assert_not_called()
        self.assertEqual(result["topics"], [])

    def test_home_card_uses_generated_sentences_and_falls_back_without_them(self):
        result = {"source": self.source, "model": "test-model", **self.written()}
        blocks = build_paragraphs(self.bundle, self.bundle)
        selected = date.fromisoformat(self.bundle["period"]["as_of"])

        with_ai = home_summary(selected, {"report_id": 1, "blocks": blocks + [home_summary_block(result)]})
        without_ai = home_summary(selected, {"report_id": 1, "blocks": blocks})

        self.assertEqual(with_ai["overview"], self.written()["overview"])
        self.assertEqual((with_ai["topics"][0]["title"], with_ai["topics"][0]["generated"]),
                         ("고소작업 중 떨어짐 사고", True))
        self.assertIsNone(without_ai["overview"])
        self.assertFalse(without_ai["topics"][0]["generated"])
        self.assertEqual(with_ai["topics"][0]["evidence_id"], without_ai["topics"][0]["evidence_id"])


class HomeBatchTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.folder = Path(directory.name)
        self.bundle = shared_bundle()
        (self.folder / "report").mkdir()
        (self.folder / "report" / "reports.json").write_text(json.dumps(self.bundle), encoding="utf-8")
        (self.folder / "evidence.json").write_text(json.dumps(self.bundle), encoding="utf-8")
        self.source = home_source(self.bundle, self.bundle)

    def write(self, generate):
        original = run_daily.generate_home_summary
        run_daily.generate_home_summary = generate
        self.addCleanup(setattr, run_daily, "generate_home_summary", original)
        return run_daily.write_home_summary(self.folder, self.folder / "evidence.json", self.folder / "report", "m")

    def test_same_briefing_reuses_the_saved_summary(self):
        result = {"source": self.source, "model": "m", "overview": "요약", "topics": []}
        first = self.write(lambda source, model: result)
        again = self.write(lambda source, model: self.fail("다시 생성하면 안 됩니다."))

        self.assertEqual((first[0], again[0]), ("done", "reused"))

    def test_failure_removes_a_summary_made_from_other_news(self):
        stale = {"source": {**self.source, "items": []}, "model": "m", "overview": "이전 요약", "topics": []}
        (self.folder / HOME_SUMMARY_FILE).write_text(json.dumps(stale), encoding="utf-8")

        def broken(source, model):
            raise HomeSummaryError("검사 실패")

        status, detail = self.write(broken)

        self.assertEqual(status, "failed")
        self.assertIn("검사 실패", detail["error"])
        self.assertFalse((self.folder / HOME_SUMMARY_FILE).exists())

    def test_store_attaches_the_summary_to_the_daily_report_only(self):
        # 어느 분야에도 배정되지 않은 보고 대상일 사이렌도 전사 본문에만 저장됩니다.
        key = self.bundle["reports"]["M6"]["primary"][0]["evidence_id"]
        self.bundle["evidence"]["siren:unassigned"] = {**self.bundle["evidence"][key], "title": "미배정 사고"}
        (self.folder / "report" / "reports.json").write_text(json.dumps(self.bundle), encoding="utf-8")
        # 원본 근거(evidence.json)에만 content_id가 있습니다(reports.json 근거에는 없음).
        payload = json.loads(json.dumps(self.bundle))
        payload["evidence"]["siren:unassigned"]["content_id"] = 77
        (self.folder / "evidence.json").write_text(json.dumps(payload), encoding="utf-8")
        self.source = home_source(self.bundle, self.bundle)
        self.assertEqual(len(self.source["items"]), 2)
        result = {"source": self.source, "model": "m", "overview": "요약", "topics": []}
        (self.folder / HOME_SUMMARY_FILE).write_text(json.dumps(result), encoding="utf-8")
        connection = MagicMock()

        def execute(sql, params=()):
            # 새 날짜로 보고 리포트 행을 INSERT하게 합니다(기존 행 조회는 없음, INSERT는 report_id 1).
            return MagicMock(fetchone=MagicMock(return_value=None if "FOR UPDATE" in sql else (1,)), rowcount=0)

        connection.execute.side_effect = execute
        store_daily_report(connection, self.folder)

        saved = {}

        for call in connection.execute.call_args_list:
            sql, params = call.args[0], call.args[1] if len(call.args) > 1 else ()
            if "INSERT INTO public.report (" in sql:
                saved[params[0], params[2]] = json.loads(params[6])

        self.assertEqual([block["kind"] for block in saved["DAILY", None] if block["kind"] == HOME_SUMMARY_KIND],
                         [HOME_SUMMARY_KIND])
        self.assertIn(("CUSTOM", "M6"), saved)
        self.assertTrue(all(block["kind"] != HOME_SUMMARY_KIND and block.get("group") != "unassigned"
                            for (kind, _), blocks in saved.items() if kind == "CUSTOM" for block in blocks))
        self.assertEqual([(block["kind"], block["evidence_id"], block["content_id"])
                          for block in saved["DAILY", None] if block.get("group") == "unassigned"],
                         [("BRIEFING_ITEM", "siren:unassigned", 77)])


if __name__ == "__main__":
    unittest.main()
