"""담당자 맞춤 리포트 개편(법령·정책 변화 중심) 화면 구성을 확인합니다."""
import json
import re
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

from datetime import date

from app.reports.daily.drafting import GeneratedBatch, _priority_items, _same_subject, generate_daily_reports
from app.reports.daily.evidence import load_routing
from app.reports.render import published_domains, render_daily_report, write_report_files
from app.reports.daily.store import store_daily_report
from tests.unit.test_report_drafting import REMINDER


def notice(title):
    return {**REMINDER, "title": title, "selection": ["published_in_period"], "published_date": "2026-11-24",
            "purpose": "위험성평가 절차를 바꾼다.", "major_changes": "정기평가 주기를 바꾼다."}


def law_bundle():
    """M5에 위험성평가 예고 두 건이 배정되고 M3는 비어 있는 bundle입니다."""

    payload = {
        "mode": "daily",
        "period": {"start": "2026-11-24", "end": "2026-11-24", "as_of": "2026-11-25", "timezone": "Asia/Seoul"},
        "reports": {
            "M5": {"primary": [{"evidence_id": "document:cs", "code": "LAW-RA"},
                               {"evidence_id": "document:ra", "code": "LAW-RA"}],
                   "references": [], "review": [], "deadline_reminders": []},
            "M3": {"primary": [], "references": [], "review": [], "deadline_reminders": []},
        },
        "evidence": {"document:cs": notice("중대재해처벌법 시행령 개정안 입법예고"),
                     "document:ra": notice("사업장 위험성평가에 관한 지침 개정 행정예고")},
    }
    entries = [{"item_id": index, "decision": "include", "title": title, "facts": "정기평가 주기를 바꾼다.",
                "details": ["사내 위험성평가 절차서의 정기평가 주기를 확인한다."], "fact_sources": [1],
                "action_sources": [1], "priority": "none", "priority_line": ""}
               for index, title in ((1, "중대재해처벌법 시행령 개정안 입법예고"), (2, "사업장 위험성평가에 관한 지침 개정 행정예고"))]
    client = MagicMock()
    client.chat.completions.parse.return_value = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(parsed=GeneratedBatch.model_validate({"entries": entries})))])
    return generate_daily_reports(payload, client=client)


class CustomReportLayoutTests(unittest.TestCase):
    def test_item_reads_changes_then_deadline_without_check_row(self):
        markup = render_daily_report(law_bundle(), "M5")
        item = re.search(r'<article id="law-1".*?</article>', markup, re.S).group(0)
        labels = [re.sub(r"<[^>]+>", "", label).strip() for label in re.findall(r"<dt>(.*?)</dt>", item)]

        # 법령·정책 항목은 '확인할 점' 칸 없이 바뀐 내용 → 마감일 순서입니다(AI 표시는 반짝이 아이콘).
        self.assertEqual(labels[:2], ["바뀐 내용", "마감일"])
        self.assertNotIn("확인할 점", item)
        self.assertIn('aria-label="AI 제안"', item)
        self.assertIn("공식 의견 제출", item)

    def test_empty_priority_box_is_hidden(self):
        # 테스트 bundle의 우선 항목은 모두 마감 임박이라 '주요 마감일' 표에만 나오고 '먼저 확인' 칸은 생략됩니다.
        bundle = law_bundle()
        self.assertTrue(bundle["reports"]["M5"]["priorities"])
        markup = render_daily_report(bundle, "M5")

        self.assertIn("주요 마감일", markup)

        self.assertNotIn("먼저 확인", markup)
        self.assertNotIn("우선 조치 항목이 없습니다", markup)

    def test_press_release_of_a_listed_law_is_the_same_subject(self):
        laws = ["사업장 위험성평가에 관한 지침 전부개정"]

        self.assertTrue(_same_subject("위험성평가 지침 전부개정고시 발령", laws))
        self.assertTrue(_same_subject("‘위험성평가를’ 통해 모든 일터를 안전하게", laws))
        self.assertFalse(_same_subject("겨울철 한랭질환 예방 집중점검", laws))
        self.assertFalse(_same_subject("전부개정고시 발령 안내", laws))

    def test_same_subject_ignores_missing_titles_and_common_law_names(self):
        laws = [None, "산업안전보건법 시행령 일부개정령(안) 입법예고"]

        # 제목 없는 마감 알림이 섞여도 오류 없이 판단하고, 법 이름만 같은 다른 소식은 같은 소식으로 보지 않습니다.
        self.assertFalse(_same_subject("고용노동부, 산업안전보건법 위반 불시감독 결과", laws))
        self.assertTrue(_same_subject("산업안전보건법 시행령 개정으로 안전보건교육 의무 확대",
                                      ["산업안전보건법 시행령 일부개정령(안) 입법예고 — 안전보건교육 의무 확대"]))

    def test_due_soon_reminders_do_not_use_up_the_first_check_limit(self):
        def record(feed, title, end=None):
            return SimpleNamespace(feed=feed, title=title, opinion_end_date=end, deadline_not_elapsed=end is not None,
                                   accident_date=None, published_date=date(2026, 11, 24))

        evidence = {f"due:{index}": record("MOEL_LAWMAKING", None, date(2026, 11, 26)) for index in range(3)}
        evidence["law:op"] = record("MOEL_REVISION", "위험성평가 지침 개정")
        report = {"primary": [{"evidence_id": "law:op", "title": "위험성평가 지침 개정", "priority": "operational_change",
                               "priority_line": "평가 절차서를 대조한다."}],
                  "references": [], "review": [],
                  "deadline_reminders": [{"evidence_id": f"due:{index}", "days_remaining": 1} for index in range(3)]}

        items = _priority_items(report, evidence, date(2026, 11, 25), load_routing()["priority_policy"])

        self.assertEqual([item["reason"] for item in items], ["operational_change", "due_soon", "due_soon", "due_soon"])
        self.assertEqual(items[0]["text"], "평가 절차서를 대조한다.")

    def test_store_updates_renamed_work_domains(self):
        bundle = law_bundle()

        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            (folder / "report").mkdir()
            (folder / "report" / "reports.json").write_text(json.dumps(bundle), encoding="utf-8")
            (folder / "evidence.json").write_text(json.dumps(bundle), encoding="utf-8")
            connection = MagicMock()
            connection.execute.side_effect = lambda sql, params=(): MagicMock(
                fetchone=MagicMock(return_value=None if "FOR UPDATE" in sql else (1,)), rowcount=0)
            store_daily_report(connection, folder)

        upserts = [call.args for call in connection.execute.call_args_list if "INTO public.work_domain" in call.args[0]]
        self.assertIn("DO UPDATE", upserts[0][0])
        self.assertIn(("M5", "위험성평가"), [(params[0], params[1]) for _, params in upserts])

    def test_empty_domains_get_no_report_file(self):
        bundle = law_bundle()

        self.assertEqual(published_domains(bundle), ["M5"])

        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "report"
            write_report_files(output, bundle)

            self.assertEqual(sorted(path.name for path in output.glob("*.html")), ["M5.html", "index.html"])

        # 마감 알림이나 검토 후보만 있는 분야는 새 소식이 없으므로 리포트를 만들지 않습니다.
        bundle["reports"]["M3"]["deadline_reminders"] = [{"evidence_id": "document:ra", "days_remaining": 1,
                                                          "routing_status": "suggested"}]
        bundle["reports"]["M3"]["review"] = [{"evidence_id": "document:ra"}]
        self.assertEqual(published_domains(bundle), ["M5"])

        # 참고 항목이 하나라도 있으면 리포트를 만듭니다.
        bundle["reports"]["M3"]["references"] = [{"evidence_id": "document:ra"}]
        self.assertEqual(published_domains(bundle), ["M5", "M3"])

    def test_store_saves_custom_rows_and_pdf_keys_only_for_published_domains(self):
        bundle = law_bundle()

        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            (folder / "report").mkdir()
            (folder / "report" / "reports.json").write_text(json.dumps(bundle), encoding="utf-8")
            (folder / "evidence.json").write_text(json.dumps(bundle), encoding="utf-8")
            connection = MagicMock()
            connection.execute.side_effect = lambda sql, params=(): MagicMock(
                fetchone=MagicMock(return_value=None if "FOR UPDATE" in sql else (1,)), rowcount=0)

            with self.assertRaisesRegex(ValueError, "PDF 키"):
                store_daily_report(connection, folder, pdf_keys={None: "a", "M5": "b", "M3": "c"})

            store_daily_report(connection, folder, pdf_keys={None: "a", "M5": "b"})

        saved = [(call.args[1][0], call.args[1][2]) for call in connection.execute.call_args_list
                 if "INSERT INTO public.report (" in call.args[0]]
        self.assertEqual(saved, [("DAILY", None), ("CUSTOM", "M5")])


if __name__ == "__main__":
    unittest.main()
