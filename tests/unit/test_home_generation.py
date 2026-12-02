import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

from app.reports.home.generation import (
    GeneratedHome,
    HomeSummaryError,
    fallback_issues,
    generate_home_summary,
    home_source,
    validate_home,
)
from app.reports.home.summary import HOME_SUMMARY_FILE, HOME_SUMMARY_KIND, home_summary, home_summary_block
from app.reports.daily.store import build_paragraphs, store_daily_report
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
        self.key = self.source["issues"][0]["evidence_id"]

    def written(self, **changes):
        return {"issues": [{"evidence_id": self.key, "title": "고소작업 중 떨어짐 사고",
                            "summary": "이동식 사다리에서 작업자가 떨어져 사망했습니다.", **changes}]}

    def test_source_counts_the_briefing_and_picks_the_accident(self):
        self.assertEqual(self.source["target_date"], self.bundle["period"]["end"])
        self.assertEqual((self.source["total"], self.source["counts"][1]), (1, {"key": "siren", "label": "사이렌", "count": 1}))
        self.assertEqual([(issue["type"], issue["tier"], issue["highlight"]) for issue in self.source["issues"]],
                         [("accident", "B", "사망 1명")])

    def test_day_without_accidents_uses_the_deadline_notice(self):
        bundle = shared_bundle()
        bundle["evidence"] = {key: value for key, value in bundle["evidence"].items() if not key.startswith("siren:")}
        issues = home_source(bundle, bundle)["issues"]

        self.assertEqual([(issue["type"], issue["highlight"]) for issue in issues], [("deadline", "의견 마감 D-1")])

    def test_invalid_answer_is_retried_once_with_the_problem(self):
        bad = self.written(summary="작업자 7명이 떨어졌습니다.")
        client = client_returning(bad, self.written())

        result = generate_home_summary(self.source, client=client, model="test-model")

        self.assertEqual((result["issues"][0]["title"], result["generated"]), ("고소작업 중 떨어짐 사고", True))
        retry_prompt = client.chat.completions.parse.call_args.kwargs["messages"][0]["content"]
        self.assertIn("입력에 없는 숫자(7)", retry_prompt)

    def test_repeated_failure_raises(self):
        long_title = self.written(title="가" * 31)

        with self.assertRaisesRegex(HomeSummaryError, "30자를 넘었습니다"):
            generate_home_summary(self.source, client=client_returning(long_title, long_title), model="test-model")

    def test_issue_numbers_and_report_dates_are_allowed(self):
        target = date.fromisoformat(self.source["target_date"])
        result = validate_home(GeneratedHome.model_validate(self.written(
            summary=f"{target.month}월 {target.day}일 작업자 1명이 떨어져 사망했습니다.")), self.source)

        self.assertIn("1명", result[0]["summary"])

        with self.assertRaisesRegex(HomeSummaryError, "같은 순서여야 합니다"):
            validate_home(GeneratedHome.model_validate({"issues": []}), self.source)

    def test_day_without_issues_does_not_call_the_model(self):
        client = MagicMock()
        result = generate_home_summary({**self.source, "issues": []}, client=client, model="m")

        client.chat.completions.parse.assert_not_called()
        self.assertEqual((result["issues"], result["generated"]), ([], False))

    def test_block_is_the_screen_value_with_original_links(self):
        result = generate_home_summary(self.source, client=client_returning(self.written()), model="test-model")
        block = home_summary_block(result)
        selected = date.fromisoformat(self.bundle["period"]["as_of"])
        screen = home_summary(selected, {"report_id": 1, "blocks": build_paragraphs(self.bundle, self.bundle) + [block]})

        self.assertEqual((block["kind"], block["version"], block["generated"]), (HOME_SUMMARY_KIND, 2, True))
        self.assertEqual(screen["issues"], block["issues"])
        issue = screen["issues"][0]
        self.assertEqual((issue["rank"], issue["title"], issue["highlight"]), (1, "고소작업 중 떨어짐 사고", "사망 1명"))
        self.assertEqual((issue["source"]["siren_id"], issue["source"]["source_url"]),
                         ("example", "https://example.test/kosha"))

    def test_fallback_uses_the_original_title_and_sentence(self):
        written = fallback_issues(self.source)

        self.assertEqual(written, [{"evidence_id": self.key, "title": "이동식 사다리 추락 사고",
                                    "summary": "이동식 사다리에서 작업자가 떨어져 사망했다."}])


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
        original = run_daily.generate_sections
        self.section_calls = 0

        def generate_sections(sections, model):
            self.section_calls += 1
            return [{"key": group["key"], "count": len(group["items"]), "summary": "분야별 요약",
                     "evidence_ids": [group["items"][0]["evidence_id"]], "content_ids": []}
                    for group in sections]

        run_daily.generate_sections = generate_sections
        self.addCleanup(setattr, run_daily, "generate_sections", original)

    def write(self, generate):
        original = run_daily.generate_home_summary
        run_daily.generate_home_summary = generate
        self.addCleanup(setattr, run_daily, "generate_home_summary", original)
        return run_daily.write_home_summary(self.folder, self.folder / "evidence.json", self.folder / "report", "m")

    def test_same_briefing_reuses_the_saved_summary(self):
        result = {"source": self.source, "model": "m", "issues": fallback_issues(self.source), "generated": True}
        # 실제 생성처럼 받은 입력(source, 인사이트 포함)을 결과에 그대로 남깁니다.
        first = self.write(lambda source, model: {**result, "source": source})
        again = self.write(lambda source, model: self.fail("다시 생성하면 안 됩니다."))

        self.assertEqual((first[0], again[0]), ("done", "reused"))
        self.assertEqual(self.section_calls, 1)
        saved = json.loads((self.folder / HOME_SUMMARY_FILE).read_text(encoding="utf-8"))
        self.assertEqual(home_summary_block(saved)["section_summaries"][0]["summary"], "분야별 요약")

    def test_changed_insight_alone_reuses_issue_sentences_and_updates_the_insight(self):
        result = {"source": self.source, "model": "m", "issues": fallback_issues(self.source), "generated": True}
        insights = iter([None, {"kind": "cluster", "text": "오늘 사이렌 3건 중 3건이 끼임이었습니다.", "facts": {}}])
        original = run_daily.home_insight_for
        run_daily.home_insight_for = lambda payload, source: next(insights)
        self.addCleanup(setattr, run_daily, "home_insight_for", original)

        first = self.write(lambda source, model: {**result, "source": source})
        again = self.write(lambda source, model: self.fail("이슈 문장을 다시 쓰면 안 됩니다."))

        saved = json.loads((self.folder / HOME_SUMMARY_FILE).read_text(encoding="utf-8"))
        self.assertEqual((first[0], again[0]), ("done", "reused"))
        self.assertEqual(saved["source"]["insight"]["kind"], "cluster")

    def test_model_failure_saves_the_fallback_and_retries_next_run(self):
        stale = {"source": {**self.source, "issues": []}, "model": "m", "issues": [], "generated": True}
        (self.folder / HOME_SUMMARY_FILE).write_text(json.dumps(stale), encoding="utf-8")

        def broken(source, model):
            raise HomeSummaryError("검사 실패")

        status, detail = self.write(broken)
        saved = json.loads((self.folder / HOME_SUMMARY_FILE).read_text(encoding="utf-8"))

        self.assertEqual(status, "failed")
        self.assertIn("검사 실패", detail["error"])
        self.assertEqual((saved["generated"], saved["issues"]), (False, fallback_issues(self.source)))
        # 대체 문장은 재사용하지 않고 다음 실행에서 다시 생성합니다.
        result = {"source": self.source, "model": "m", "issues": fallback_issues(self.source), "generated": True}
        self.assertEqual(self.write(lambda source, model: result)[0], "done")

    def test_section_failure_preserves_issues_and_retries_only_sections(self):
        generate_sections = run_daily.generate_sections
        run_daily.generate_sections = MagicMock(side_effect=ValueError("검증 실패"))
        result = {"model": "m", "issues": fallback_issues(self.source), "generated": True}

        status, detail = self.write(lambda source, model: {**result, "source": source})
        saved = json.loads((self.folder / HOME_SUMMARY_FILE).read_text(encoding="utf-8"))
        # 분야 요약 실패는 이슈 문장 단계를 실패로 만들지 않고 사유만 남깁니다.
        self.assertEqual((status, saved["issues"], saved["section_summaries"]), ("done", result["issues"], []))
        self.assertEqual(detail["section_error"], "ValueError")

        run_daily.generate_sections = generate_sections
        status, _ = self.write(lambda source, model: self.fail("이슈는 재사용해야 합니다."))
        self.assertEqual((status, self.section_calls), ("done", 1))

    def test_unreadable_input_removes_the_previous_summary(self):
        (self.folder / HOME_SUMMARY_FILE).write_text("{}", encoding="utf-8")
        (self.folder / "report" / "reports.json").write_text("{", encoding="utf-8")

        self.assertEqual(self.write(lambda source, model: self.fail("부르면 안 됩니다."))[0], "failed")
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
        self.assertEqual(self.source["total"], 2)
        sections = [{"key": "siren", "count": 1, "summary": "분야별 요약", "evidence_ids": [key], "content_ids": []}]
        result = {"source": self.source, "model": "m", "issues": fallback_issues(self.source), "generated": False,
                  "section_summaries": sections}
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
        self.assertEqual(next(block["section_summaries"] for block in saved["DAILY", None]
                              if block["kind"] == HOME_SUMMARY_KIND), sections)
        self.assertIn(("CUSTOM", "M6"), saved)
        self.assertTrue(all(block["kind"] != HOME_SUMMARY_KIND and block.get("group") != "unassigned"
                            for (kind, _), blocks in saved.items() if kind == "CUSTOM" for block in blocks))
        self.assertEqual([(block["kind"], block["evidence_id"], block["content_id"])
                          for block in saved["DAILY", None] if block.get("group") == "unassigned"],
                         [("BRIEFING_ITEM", "siren:unassigned", 77)])


if __name__ == "__main__":
    unittest.main()
