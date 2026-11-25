import json
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from pydantic import ValidationError

from app.reports.drafting import GeneratedBatch, ReportDraftError, generate_daily_reports
from app.reports.render import render_daily_report


INCIDENT = "siren:example"
NOTICE = "document:notice"
SOURCE = {
    "title": "사다리 추락",
    "feed": "KOSHA_SIRENS",
    "source_url": "https://example.test/kosha",
    "selection": ["published_in_period"],
    "published_date": "2026-11-24",
    "accident_date": "2026-11-23",
    "description": "이동식 사다리에서 작업자가 떨어져 사망했다.",
    "prevention_measures": ["높이 1m를 넘는 사다리의 최상부 발판에서 작업하지 않는다."],
}
REMINDER = {
    "title": "예고 의견 제출",
    "feed": "MOEL_LAWMAKING",
    "source_url": "https://example.test/moel",
    "selection": ["deadline_reminder"],
    "published_date": "2026-11-20",
    "opinion_end_date": "2026-11-26",
    "deadline_not_elapsed": True,
    "deadline_sources": [{"date": "2026-11-26", "source_url": "https://example.test/deadline", "page_number": 2}],
}
ENTRY = {
    "item_id": 1, "decision": "include",
    "title": "이동식 사다리 추락 사고", "facts": SOURCE["description"],
    "action": "현장 관리자에게 아래 항목을 작업 전에 전달한다.",
    "fact_sources": [2], "action_sources": [3],
    "priority": "before_work", "priority_line": "작업 전 최상부 발판 사용 제한을 전달한다.",
}


def evidence_payload(*, section="primary", reminder=False):
    sources = {}
    report = {"primary": [], "references": [], "review": [], "deadline_reminders": []}

    if section:
        report[section] = [{"evidence_id": INCIDENT}]
        sources[INCIDENT] = SOURCE.copy()

    if reminder:
        report["deadline_reminders"] = [{"evidence_id": NOTICE, "days_remaining": 1, "routing_status": "suggested"}]
        sources[NOTICE] = REMINDER.copy()

    return {
        "mode": "daily",
        "period": {"start": "2026-11-24", "end": "2026-11-24", "as_of": "2026-11-25", "timezone": "Asia/Seoul"},
        "reports": {"M6": report},
        "evidence": sources,
    }


def model_client(entry):
    result = GeneratedBatch.model_validate({"entries": [entry]})
    client = MagicMock()
    client.chat.completions.parse.return_value = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(parsed=result))],
    )
    return client


class DailyReportDraftTests(unittest.TestCase):
    def test_related_law_is_linked_using_the_evidence_article(self):
        payload = evidence_payload()
        payload["evidence"][INCIDENT]["related_laws"] = [{
            "law_name": "산업안전보건기준에 관한 규칙", "law_key": "version-1",
            "version_effective_date": "2026-03-02", "effective_date": "2026-03-02",
            "article_number": "제42조", "article_title": "추락의 방지",
            "law_article_id": "article-1", "chunk_id": "law-chunk-1", "excerpt": "추락 방지 조문 발췌",
            "source_url": "https://www.law.go.kr/LSW/lsSideInfoP.do?joNo=0042", "basis": "related_work",
        }]

        bundle = generate_daily_reports(payload, client=model_client(ENTRY))
        markup = render_daily_report(bundle, "M6")

        self.assertIn("관련 법령", markup)
        self.assertIn("제42조 · 추락의 방지", markup)
        self.assertIn("joNo=0042", markup)
        sources, laws = markup.split('<div class="report-laws">', 1)
        self.assertIn('<div class="report-source">', sources)
        self.assertNotIn("joNo=0042", sources)
        payload["evidence"][INCIDENT]["related_laws"][0]["effective_date"] = "2026-11-26"

        with self.assertRaisesRegex(ValidationError, "시행되지 않은 관련 법령"):
            generate_daily_reports(payload, client=model_client(ENTRY))

    def test_ranked_report_preserves_actual_deadline_and_document_sections(self):
        client = model_client(ENTRY)
        bundle = generate_daily_reports(evidence_payload(reminder=True), client=client)
        report = bundle["reports"]["M6"]
        self.assertEqual([item["reason"] for item in report["priorities"]], ["before_work", "due_soon"])
        self.assertEqual(report["primary"][0]["fact_citations"][0]["quote"], SOURCE["description"])
        request = client.chat.completions.parse.call_args.kwargs
        model_input = json.loads(request["messages"][1]["content"])
        self.assertEqual(len(model_input["items"]), 1)
        self.assertNotIn("evidence_id", model_input["items"][0])
        self.assertNotIn("https://", request["messages"][1]["content"])
        self.assertFalse(request["store"])

        markup = render_daily_report(bundle, "M6")
        self.assertIn("<dt>확인·조치</dt>", markup)
        self.assertNotIn("<dt>업무 영향</dt>", markup)
        self.assertIn("https://example.test/kosha", markup)
        self.assertIn("https://example.test/deadline", markup)
        self.assertIn('href="#deadline-1"', markup)
        self.assertIn("11. 26.", markup)
        self.assertIn(SOURCE["prevention_measures"][0], markup)

    @patch("app.reports.drafting.OpenAI")
    def test_reminder_only_report_skips_the_model(self, openai):
        bundle = generate_daily_reports(evidence_payload(section=None, reminder=True))

        openai.assert_not_called()
        self.assertIsNone(bundle["model"])
        self.assertEqual(bundle["reports"]["M6"]["primary"], [])
        self.assertEqual(bundle["reports"]["M6"]["priorities"][0]["evidence_id"], NOTICE)

    def test_review_candidate_never_becomes_a_primary_item(self):
        bundle = generate_daily_reports(evidence_payload(section="review"), client=model_client(ENTRY))

        self.assertEqual(bundle["reports"]["M6"]["primary"], [])
        self.assertEqual(bundle["reports"]["M6"]["review"][0]["priority"], "none")
        self.assertEqual(bundle["reports"]["M6"]["priorities"], [])

    def test_generated_citation_from_another_record_is_rejected(self):
        client = model_client({**ENTRY, "action_sources": [8]})

        with self.assertRaisesRegex(ReportDraftError, "인용 근거 번호"):
            generate_daily_reports(evidence_payload(), client=client)

        self.assertEqual(client.chat.completions.parse.call_count, 2)

    def test_generated_number_without_source_is_rejected(self):
        client = model_client({**ENTRY, "facts": "작업자가 높이 5m 사다리에서 떨어졌다."})

        with self.assertRaisesRegex(ReportDraftError, "수치"):
            generate_daily_reports(evidence_payload(), client=client)

    def test_unknown_model_item_cannot_be_assigned_to_another_source(self):
        client = model_client({**ENTRY, "item_id": 2})

        with self.assertRaisesRegex(ReportDraftError, "근거 ID"):
            generate_daily_reports(evidence_payload(), client=client)

    def test_older_post_is_rejected_as_a_new_item(self):
        payload = evidence_payload()
        payload["evidence"][INCIDENT]["published_date"] = "2026-11-22"

        with self.assertRaisesRegex(ValidationError, "전날 공개분"):
            generate_daily_reports(payload, client=model_client(ENTRY))

    def test_html_treats_source_links_and_model_text_as_untrusted(self):
        payload = evidence_payload()
        payload["evidence"][INCIDENT]["source_url"] = "javascript:alert(1)"
        bundle = generate_daily_reports(payload, client=model_client({**ENTRY, "title": "<script>사고</script>"}))

        markup = render_daily_report(bundle, "M6")

        self.assertIn("&lt;script&gt;사고&lt;/script&gt;", markup)
        self.assertNotIn('href="javascript:', markup)
        self.assertNotIn("<script>", markup)

    def test_cited_attachment_merges_with_same_source_and_keeps_distinct_files(self):
        for url, has_attachment in ((SOURCE["source_url"], False), ("https://example.test/appendix", True)):
            with self.subTest(url=url):
                payload = evidence_payload()
                payload["evidence"][INCIDENT]["chunks"] = [{
                    "chunk_id": "example-chunk", "excerpt": SOURCE["description"],
                    "attachment_url": url, "page_start": 3, "page_end": 4,
                }]
                bundle = generate_daily_reports(payload, client=model_client({**ENTRY, "fact_sources": [4]}))

                markup = render_daily_report(bundle, "M6")

                self.assertEqual(markup.count(f'href="{SOURCE["source_url"]}"'), 1)
                self.assertEqual(markup.count(f'href="{url}"'), 1)
                self.assertEqual("첨부 원문" in markup, has_attachment)
                self.assertIn("3~4쪽", markup)

    def test_multiline_findings_are_displayed_as_separate_items(self):
        client = model_client({**ENTRY, "facts": "컨베이어 — 안전검사 미실시\n믹서기 — 방호울 미설치"})
        bundle = generate_daily_reports(evidence_payload(), client=client)

        markup = render_daily_report(bundle, "M6")

        self.assertIn('<ul class="report-findings"><li>컨베이어 — 안전검사 미실시</li>', markup)
        self.assertIn("<li>믹서기 — 방호울 미설치</li></ul>", markup)
