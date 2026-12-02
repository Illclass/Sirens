import json
import unittest

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from openai import LengthFinishReasonError
from pydantic import ValidationError

from app.reports.daily.drafting import EvidenceRecord, _siren_title, _whole_sentences, GeneratedBatch, ReportDraftError, generate_daily_reports
from app.reports.render import render_daily_report
from app.reports.render.domain import _ai_mark

MARK = {label: _ai_mark(label) for label in ("AI 제안", "AI 조사", "AI 분석")}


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
    "details": ["이동식 사다리 작업자", "최상부 발판에서 작업하지 않는다.", "작업 전 발판 위치를 묻는다.", "Safety Moment 사례"],
    "fact_sources": [2], "action_sources": [3],
    "priority": "before_work", "priority_line": "작업 전 최상부 발판 사용 제한을 전달한다.",
}


# 법령·정책 문서와 M5·M6 외 분야 사고의 확인·조치 필드: 업무 영향 (할 일 필드는 v14부터 없음)
TWO_DETAILS = ["작업발판 기준이 사내 점검표 항목과 관련된다."]
# M5 사고 필드: 위험성평가 재검토, 감소대책 (담당·시점 배정 필드는 v14부터 없음)
M5_DETAILS = ["사다리 최상부 발판 위험 재검토", "최상부 발판 사용 제한"]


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
    def assert_draft_rejected(self, payload, client, pattern, domain="M6"):
        """검증에 실패한 항목이 리포트를 멈추지 않고 원문 발췌로 대체되는지 확인합니다."""

        bundle = generate_daily_reports(payload, client=client)
        self.assertEqual(len(bundle["draft_failures"]), 1)
        self.assertRegex(bundle["draft_failures"][0]["error"], pattern)
        entry = next(item for section in ("primary", "references", "review") for item in bundle["reports"][domain][section])
        self.assertTrue(entry["draft_failed"])
        self.assertFalse(entry["generated"])
        self.assertEqual(entry["facts"], payload["evidence"][INCIDENT]["description"])
        self.assertEqual(entry["title"], payload["evidence"][INCIDENT]["description"])
        self.assertEqual(entry["priority"], "none")
        markup = render_daily_report(bundle, domain)
        self.assertNotIn("자동 요약 실패", markup)
        self.assertIn(entry["facts"], markup)

        for line in entry["prevention_checks"]:
            self.assertIn(line, markup)
        self.assertNotIn("AI 제안", markup)
        return bundle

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
        # 근거는 항목의 맨 마지막 행이고, 관련 법령 링크는 그 앞 행에만 있습니다.
        laws, sources = markup.split('<dt>근거</dt><dd class="report-source">', 1)
        self.assertIn('<dd class="report-laws">', laws)
        self.assertNotIn("joNo=0042", sources.split("</dl>", 1)[0])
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
        self.assertIn(f'{MARK["AI 제안"]}</dt>', markup)
        self.assertNotIn('class="report-group">확인·조치', markup)
        self.assertNotIn("<dt>업무 영향</dt>", markup)
        self.assertIn("https://example.test/kosha", markup)
        self.assertIn("https://example.test/deadline", markup)
        # 마감 임박 건은 '주요 마감일' 표에만 두고 '먼저 확인'에는 다시 싣지 않습니다.
        self.assertIn('id="deadline-1"', markup)
        self.assertNotIn('href="#deadline-1"', markup)
        self.assertIn("11. 26.", markup)
        self.assertNotIn(SOURCE["prevention_measures"][0], markup)

    def test_m6_uses_the_representative_article_as_a_separate_fact_source(self):
        payload = evidence_payload()
        article = {
            "title": "사다리 추락 보도", "source_url": "https://example.test/news",
            "relation_type": "REPRESENTATIVE_NEWS", "body_excerpt": "작업자는 추락 뒤 병원으로 옮겨졌다.",
        }
        payload["evidence"][INCIDENT]["related_news"] = [
            {**article, "relation_type": "RELATED_NEWS", "body_excerpt": "다른 기사 발췌"},
            article,
        ]

        without_news = generate_daily_reports(payload, client=model_client(ENTRY))
        item = without_news["reports"]["M6"]["primary"][0]
        self.assertEqual(without_news["draft_failures"], [])
        self.assertNotIn("보도에 따르면", item["facts"])
        self.assertNotIn("representative_news", [cite["source"] for cite in item["fact_citations"]])
        self.assert_draft_rejected(payload, model_client({
            **ENTRY, "facts": "작업자가 사다리에서 추락했다. 보도에 따르면 작업자는 병원으로 옮겨졌다.",
            "news_fact": "작업자는 병원으로 옮겨졌다.",
        }), "facts에는 사이렌 사고 설명만")

        client = model_client({
            **ENTRY, "facts": "작업자가 사다리에서 추락했다.", "news_fact": "기사에 따르면 작업자는 병원으로 옮겨졌다.",
            "fact_sources": [2],
        })

        bundle = generate_daily_reports(payload, client=client)

        report = bundle["reports"]["M6"]["primary"][0]
        self.assertEqual(report["facts"], "작업자가 사다리에서 추락했다. 보도에 따르면 작업자는 병원으로 옮겨졌다.")
        self.assertEqual([cite["source"] for cite in report["fact_citations"]], ["description", "representative_news"])
        self.assertEqual(report["fact_citations"][-1], {
            "source": "representative_news", "quote": article["body_excerpt"],
        })
        request = client.chat.completions.parse.call_args.kwargs["messages"][1]["content"]
        self.assertNotIn("다른 기사 발췌", request)
        markup = render_daily_report(bundle, "M6")
        # 관련 보도는 사고 항목 안에 붙고, 근거에 이미 인용한 대표 기사는 관련 보도에 다시 넣지 않습니다.
        self.assertNotIn('id="news-title"', markup)
        self.assertIn('대표 기사 본문 인용 · <a href="https://example.test/news"', markup)
        self.assertEqual(markup.count('href="https://example.test/news"'), 1)

        payload["reports"]["M5"] = payload["reports"].pop("M6")
        client = model_client(ENTRY)
        generate_daily_reports(payload, client=client)
        request = client.chat.completions.parse.call_args.kwargs["messages"][1]["content"]
        self.assertNotIn(article["body_excerpt"], request)

    @patch("app.reports.daily.drafting.OpenAI")
    def test_reminder_only_report_skips_the_model(self, openai):
        bundle = generate_daily_reports(evidence_payload(section=None, reminder=True))

        openai.assert_not_called()
        self.assertIsNone(bundle["model"])
        self.assertEqual(bundle["reports"]["M6"]["primary"], [])
        self.assertEqual(bundle["reports"]["M6"]["priorities"][0]["evidence_id"], NOTICE)

    def test_m6_siren_numbers_are_allowed_but_article_numbers_are_not(self):
        article = {
            "title": "사다리 추락 보도", "source_url": "https://example.test/news",
            "relation_type": "REPRESENTATIVE_NEWS", "body_excerpt": "작업자는 약 3m 높이에서 떨어져 병원으로 옮겨졌다.",
        }
        payload = evidence_payload()
        payload["evidence"][INCIDENT]["description"] = "높이 2m 이동식 사다리에서 작업자가 떨어져 사망했다."
        payload["evidence"][INCIDENT]["related_news"] = [article]
        entry = {**ENTRY, "fact_sources": [2], "news_fact": "작업자는 병원으로 옮겨졌다."}

        bundle = generate_daily_reports(payload, client=model_client({**entry, "facts": "높이 2m 사다리에서 떨어져 사망했다."}))
        self.assertEqual(bundle["draft_failures"], [])
        self.assertIn("높이 2m", bundle["reports"]["M6"]["primary"][0]["facts"])

        self.assert_draft_rejected(
            payload, model_client({**entry, "facts": "약 3m 높이 사다리에서 떨어져 사망했다."}), "기사 수치는 news_fact",
        )

    def notice_payload(self, section="primary"):
        """사이렌 대신 입법예고 한 건이 배정된 일일 근거입니다. sources: 1 title, 2 body, 3 purpose, 4 changes."""

        payload = evidence_payload(section=section)
        payload["evidence"][INCIDENT] = {
            "title": "산업안전보건 기준 일부개정안 행정예고", "feed": "MOEL_LAWMAKING",
            "source_url": "https://example.test/notice", "selection": ["published_in_period"],
            "published_date": "2026-11-24",
            "body_excerpt": "행정절차법 제46조에 따라 다음과 같이 공고합니다.",
            "purpose": "작업발판 기준을 명확히 하려는 것임.",
            "major_changes": "작업발판 폭 기준과 안전난간 설치 기준을 정비함. " * 6,
        }
        return payload

    def test_citation_errors_name_the_cause(self):
        bundle = generate_daily_reports(evidence_payload(), client=model_client({**ENTRY, "fact_sources": [2, 3]}))
        self.assertEqual(bundle["draft_failures"], [])
        self.assert_draft_rejected(
            evidence_payload(), model_client({**ENTRY, "action_sources": [1, 2, 3, 4, 5, 6]}), r"action_sources는 .*1~5개.*현재 6개",
        )
        self.assert_draft_rejected(
            evidence_payload(), model_client({**ENTRY, "action_sources": [9]}), r"없는 근거 번호.*1~",
        )

    def test_length_limits_only_stop_runaway_output(self):
        long_facts = "작업발판 폭 기준과 안전난간 설치 기준을 정비함. " * 16
        entry = {**ENTRY, "facts": long_facts[:450], "fact_sources": [4], "action_sources": [4],
                 "priority": "none", "priority_line": "", "details": TWO_DETAILS}

        bundle = generate_daily_reports(self.notice_payload(), client=model_client(entry))
        self.assertEqual(bundle["draft_failures"], [])

        bundle = generate_daily_reports(evidence_payload(), client=model_client({**ENTRY, "facts": "사다리 추락 " * 100}))
        self.assertRegex(bundle["draft_failures"][0]["error"], r"facts가 600자를 넘었습니다\(현재 \d+자\)")

    def test_empty_review_candidate_is_omitted_instead_of_failing(self):
        empty = {**ENTRY, "decision": "review", "title": "", "facts": "", "details": [],
                 "fact_sources": [], "action_sources": [], "priority": "none", "priority_line": ""}

        bundle = generate_daily_reports(evidence_payload(section="review"), client=model_client(empty))

        self.assertEqual(bundle["draft_failures"], [])
        self.assertEqual(bundle["reports"]["M6"]["review"], [])

    def test_failed_notice_falls_back_to_major_changes_not_the_boilerplate(self):
        bundle = generate_daily_reports(self.notice_payload(), client=model_client({**ENTRY, "action_sources": [9]}))
        entry = bundle["reports"]["M6"]["primary"][0]

        self.assertTrue(entry["draft_failed"])
        self.assertTrue(entry["facts"].startswith("작업발판 폭 기준"))
        self.assertEqual(entry["fact_citations"][0]["source"], "changes")

    def test_before_work_requires_official_prevention_measures(self):
        entry = {**ENTRY, "facts": "작업발판 기준을 정비함.", "fact_sources": [4], "action_sources": [4],
                 "details": TWO_DETAILS}

        bundle = generate_daily_reports(self.notice_payload(), client=model_client(entry))
        item = bundle["reports"]["M6"]["primary"][0]

        self.assertEqual(item["priority"], "operational_change")
        self.assertEqual(item["priority_line"], ENTRY["priority_line"])
        siren = generate_daily_reports(evidence_payload(), client=model_client(ENTRY))["reports"]["M6"]["primary"][0]
        self.assertEqual(siren["priority"], "before_work")

    def test_accident_date_is_hidden_from_the_model_but_kept_in_citations(self):
        payload = evidence_payload()
        dated = "'26년 11월 23일(월) 09:32경 " + SOURCE["description"]
        payload["evidence"][INCIDENT]["description"] = dated
        client = model_client({**ENTRY, "facts": SOURCE["description"]})

        bundle = generate_daily_reports(payload, client=client)

        request = client.chat.completions.parse.call_args.kwargs["messages"][1]["content"]
        self.assertNotIn("11월 23일", request)
        self.assertIn(SOURCE["description"], request)
        self.assertEqual(bundle["reports"]["M6"]["primary"][0]["fact_citations"][0]["quote"], dated)

    def test_every_invalid_item_is_reported_in_the_retry_prompt(self):
        payload = evidence_payload()
        payload["reports"]["M5"] = {**payload["reports"]["M6"]}
        invalid = {**ENTRY, "facts": "2026년 사다리에서 작업자가 떨어졌다."}
        result = GeneratedBatch.model_validate({"entries": [invalid, {**invalid, "item_id": 2, "details": M5_DETAILS}]})
        client = MagicMock()
        client.chat.completions.parse.return_value = SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(parsed=result))],
        )

        bundle = generate_daily_reports(payload, client=client)

        self.assertEqual({failure["domain"] for failure in bundle["draft_failures"]}, {"M5", "M6"})
        retry = client.chat.completions.parse.call_args_list[1].kwargs["messages"]
        self.assertIn("1번 facts의 수치", retry[0]["content"])
        self.assertIn("2번 facts의 수치", retry[0]["content"])
        self.assertEqual([item["item_id"] for item in json.loads(retry[1]["content"])["items"]], [1, 2])

    def test_only_failed_items_are_retried_and_passing_items_are_kept(self):
        payload = evidence_payload()
        payload["reports"]["M5"] = {**payload["reports"]["M6"]}
        invalid = {**ENTRY, "item_id": 2, "facts": "2026년 사다리에서 작업자가 떨어졌다.", "details": M5_DETAILS}
        first = GeneratedBatch.model_validate({"entries": [ENTRY, invalid]})
        second = GeneratedBatch.model_validate({"entries": [{**ENTRY, "item_id": 2, "title": "재시도 제목", "details": M5_DETAILS}]})
        client = MagicMock()
        client.chat.completions.parse.side_effect = [
            SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(parsed=batch))])
            for batch in (first, second)
        ]

        bundle = generate_daily_reports(payload, client=client)

        self.assertEqual(bundle["draft_failures"], [])
        retry = json.loads(client.chat.completions.parse.call_args_list[1].kwargs["messages"][1]["content"])
        self.assertEqual([item["item_id"] for item in retry["items"]], [2])
        titles = {domain: report["primary"][0]["title"] for domain, report in bundle["reports"].items()}
        self.assertEqual(titles, {"M6": ENTRY["title"], "M5": "재시도 제목"})

    def test_review_candidate_never_becomes_a_primary_item(self):
        bundle = generate_daily_reports(evidence_payload(section="review"), client=model_client(ENTRY))

        self.assertEqual(bundle["reports"]["M6"]["primary"], [])
        self.assertEqual(bundle["reports"]["M6"]["review"][0]["priority"], "none")
        self.assertEqual(bundle["reports"]["M6"]["priorities"], [])

    def test_allocated_reference_uses_evidence_when_the_model_omits_it(self):
        omitted = {
            **ENTRY, "decision": "omit", "title": "", "facts": "", "details": [],
            "fact_sources": [], "action_sources": [], "priority": "none", "priority_line": "",
        }
        client = model_client(omitted)
        payload = evidence_payload(section="references")
        bundle = generate_daily_reports(payload, client=client)
        report = bundle["reports"]["M6"]

        self.assertEqual(report["references"][0]["facts"], SOURCE["description"])
        self.assertEqual(report["references"][0]["prevention_checks"], SOURCE["prevention_measures"])
        self.assertEqual(report["priorities"], [])
        self.assertIn(INCIDENT, bundle["evidence"])

        references = render_daily_report(bundle, "M6").split('id="incident-title"', 1)[1].split('id="law-title"', 1)[0]
        self.assertIn(SOURCE["description"], references)
        self.assertIn(SOURCE["source_url"], references)
        self.assertEqual(generate_daily_reports(evidence_payload(), client=client)["reports"]["M6"]["primary"], [])

    def test_default_action_is_kept_for_fallback_but_not_sent_to_the_model(self):
        payload = self.notice_payload()
        payload["reports"]["M2"] = payload["reports"].pop("M6")
        payload["reports"]["M2"]["primary"] = [{"evidence_id": INCIDENT, "code": "LAW-SH", "default_action": "기본 조치 문장"}]
        client = model_client({**ENTRY, "action_sources": [9]})

        bundle = generate_daily_reports(payload, client=client)

        request = client.chat.completions.parse.call_args.kwargs["messages"][1]["content"]
        self.assertNotIn("기본 조치 문장", request)
        self.assertNotIn("default_action", request)
        self.assertEqual(bundle["reports"]["M2"]["primary"][0]["action"], "기본 조치 문장")

    def test_details_must_fill_every_field_in_order(self):
        for details in (["전달 대상만"], ["작업자", "", "질문"]):
            with self.subTest(details=details):
                self.assert_draft_rejected(
                    evidence_payload(), model_client({**ENTRY, "details": details}), r"details는 .*4개\(전달 대상, 핵심 메시지, 교육 포인트, 공유 채널\)",
                )

    def test_repeated_field_labels_are_removed(self):
        entry = {**ENTRY, "details": ["전달 대상 — 사다리 작업자", "핵심 메시지: 최상부 발판에서 작업하지 않는다.", "교육 포인트 · 발판 위치를 묻는다.", "공유 채널: Safety Moment"]}

        bundle = generate_daily_reports(evidence_payload(), client=model_client(entry))

        details = bundle["reports"]["M6"]["primary"][0]["details"]
        self.assertEqual([detail["text"] for detail in details],
                         ["사다리 작업자", "최상부 발판에서 작업하지 않는다.", "발판 위치를 묻는다.", "Safety Moment"])

    def test_section_label_is_removed_from_generated_titles(self):
        for title in ("사다리 추락 사고(참조)", "사다리 추락 사고 [주 담당]", "사다리 추락 사고 (검토 후보)"):
            with self.subTest(title=title):
                bundle = generate_daily_reports(evidence_payload(), client=model_client({**ENTRY, "title": title}))
                self.assertEqual(bundle["reports"]["M6"]["primary"][0]["title"], "사다리 추락 사고")

    def test_identical_actions_are_rewritten_once_then_accepted(self):
        payload = self.notice_payload()
        payload["reports"]["M2"] = payload["reports"].pop("M6")
        payload["evidence"]["document:2"] = {**payload["evidence"][INCIDENT], "title": "다른 개정안 행정예고"}
        payload["reports"]["M2"]["primary"].append({"evidence_id": "document:2"})
        same = {**ENTRY, "facts": "작업발판 기준을 정비함.", "fact_sources": [4], "action_sources": [4],
                "priority": "none", "priority_line": "", "details": ["개정 대상과 시행일을 확인한다."]}

        def batch(*entries):
            result = GeneratedBatch.model_validate({"entries": list(entries)})
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(parsed=result))])

        client = MagicMock()
        client.chat.completions.parse.side_effect = [
            batch(same, {**same, "item_id": 2}),
            batch({**same, "details": ["작업발판 폭 기준"]},
                  {**same, "item_id": 2, "details": ["안전난간 기준"]}),
        ]
        bundle = generate_daily_reports(payload, client=client)

        retry = client.chat.completions.parse.call_args_list[1].kwargs["messages"][0]["content"]
        self.assertIn("같은 분야의 다른 항목과 같습니다", retry)
        self.assertEqual([item["details"][0]["text"] for item in bundle["reports"]["M2"]["primary"]],
                         ["작업발판 폭 기준", "안전난간 기준"])
        self.assertEqual([detail["label"] for detail in bundle["reports"]["M2"]["primary"][0]["details"]],
                         ["확인할 점"])

        client = MagicMock()
        client.chat.completions.parse.side_effect = [batch(same, {**same, "item_id": 2}), batch(same, {**same, "item_id": 2})]
        bundle = generate_daily_reports(payload, client=client)

        self.assertEqual(bundle["draft_failures"], [])
        self.assertEqual(len(bundle["reports"]["M2"]["primary"]), 2)

    def test_omitted_primary_item_is_recorded_and_reference_is_not(self):
        omitted = {
            **ENTRY, "decision": "omit", "title": "", "facts": "", "details": [],
            "fact_sources": [], "action_sources": [], "priority": "none", "priority_line": "",
        }
        client = model_client(omitted)

        bundle = generate_daily_reports(evidence_payload(), client=client)

        self.assertEqual(bundle["reports"]["M6"]["primary"], [])
        self.assertEqual(bundle["draft_omissions"], [{"domain": "M6", "evidence_id": INCIDENT, "section": "primary"}])
        prompt = client.chat.completions.parse.call_args.kwargs["messages"][0]["content"]
        self.assertIn("명백히 무관할 때만 omit", prompt)

        references = generate_daily_reports(evidence_payload(section="references"), client=model_client(omitted))
        self.assertEqual(references["draft_omissions"], [])

    def test_allocated_reference_stays_in_references_if_model_marks_it_for_review(self):
        payload = evidence_payload(section="references")
        client = model_client({**ENTRY, "decision": "review"})

        bundle = generate_daily_reports(payload, client=client)
        report = bundle["reports"]["M6"]

        self.assertEqual(report["references"][0]["evidence_id"], INCIDENT)
        self.assertEqual(report["references"][0]["priority"], "none")
        self.assertEqual(report["review"], [])

    def test_generated_citation_from_another_record_is_rejected(self):
        client = model_client({**ENTRY, "action_sources": [8]})

        self.assert_draft_rejected(evidence_payload(), client, "없는 근거 번호")

        self.assertEqual(client.chat.completions.parse.call_count, 2)

    def test_generated_number_without_source_is_rejected(self):
        client = model_client({**ENTRY, "facts": "작업자가 높이 5m 사다리에서 떨어졌다."})

        self.assert_draft_rejected(evidence_payload(), client, "수치")

    def test_m2_inspection_release_gets_a_written_summary_like_other_domains(self):
        # M2 감독 결과도 원문 지적 목록을 떼어 붙이지 않고, 다른 분야처럼 모델이 쓴 주요 내용 문장을 씁니다
        # (지적 항목은 보도자료 분석과 '확인할 것'이 다룹니다).
        payload = evidence_payload()
        payload["reports"]["M2"] = payload["reports"].pop("M6")
        payload["evidence"][INCIDENT] = {
            **SOURCE, "feed": "MOEL_PRESS", "title": "제조공장 합동 감독 결과",
            "body_excerpt": "주요 위반사항은 ① 컨베이어 끼임 방지조치 미실시(→ 말림 위험), "
                            "② 체인 덮개 미설치, ③ 믹서기 방호울 미설치 등이었다.",
            "prevention_measures": [],
        }
        facts = "제조공장 합동 감독에서 컨베이어 끼임 방지조치와 체인 덮개·믹서기 방호울 미설치가 확인됐다."
        client = model_client({**ENTRY, "facts": facts, "details": TWO_DETAILS})

        bundle = generate_daily_reports(payload, client=client)

        self.assertEqual(bundle["reports"]["M2"]["primary"][0]["facts"], facts)
        # 주요 내용 문장을 비우면(예전처럼 목록을 기대하면) 모델 응답 오류로 보고 원문 발췌로 대체합니다.
        empty = generate_daily_reports(payload, client=model_client({**ENTRY, "facts": "", "fact_sources": [],
                                                                     "details": TWO_DETAILS}))
        self.assertRegex(empty["draft_failures"][0]["error"], "본문")
        self.assertTrue(empty["reports"]["M2"]["primary"][0]["draft_failed"])

    def test_m2_rejects_a_real_count_attributed_to_the_wrong_finding(self):
        payload = evidence_payload()
        payload["reports"]["M2"] = payload["reports"].pop("M6")
        payload["evidence"][INCIDENT]["description"] = "불법파견 등 총 39건의 노동관계법 위반이 확인됐다."
        entry = {**ENTRY, "facts": "불법파견 39건이 확인됐다.", "details": TWO_DETAILS}

        self.assert_draft_rejected(payload, model_client(entry), "수치와 집계 항목", domain="M2")

        entry["facts"] = payload["evidence"][INCIDENT]["description"]
        bundle = generate_daily_reports(payload, client=model_client(entry))
        self.assertEqual(bundle["reports"]["M2"]["primary"][0]["facts"], entry["facts"])

    def test_m2_allows_dates_and_article_numbers_outside_statistics(self):
        payload = self.notice_payload()
        payload["reports"]["M2"] = payload["reports"].pop("M6")
        payload["evidence"][INCIDENT]["major_changes"] = "ㅇ 12.8일 시행 예정인 법 체계에 맞춰 명칭을 변경하고 제46조를 정비"
        entry = {**ENTRY, "facts": "12월 8일 시행 예정인 법 체계에 맞춰 명칭을 바꾸고 제46조를 정비함.",
                 "fact_sources": [4], "action_sources": [4], "priority": "none", "priority_line": "", "details": TWO_DETAILS}

        bundle = generate_daily_reports(payload, client=model_client(entry))

        self.assertEqual(bundle["draft_failures"], [])

    def test_m2_checks_action_statistics_without_the_display_label(self):
        payload = evidence_payload()
        payload["reports"]["M2"] = payload["reports"].pop("M6")
        detail = "점검 대상은 3개소다."
        payload["evidence"][INCIDENT]["prevention_measures"] = [detail]
        entry = {**ENTRY, "details": [detail]}

        bundle = generate_daily_reports(payload, client=model_client(entry))

        self.assertEqual(bundle["draft_failures"], [])
        self.assertEqual(bundle["reports"]["M2"]["primary"][0]["action"].splitlines()[0], f"업무 영향: {detail}")
        entry["details"][0] = "위반 사업장은 3개소다."
        self.assert_draft_rejected(payload, model_client(entry), "수치와 집계 항목", domain="M2")

    def test_unknown_domain_is_rejected_before_impact_judgment(self):
        payload = evidence_payload()
        payload["reports"]["X1"] = payload["reports"].pop("M6")

        with patch("app.reports.daily.drafting.OpenAI") as client:
            with self.assertRaisesRegex(ReportDraftError, "알 수 없는 담당 분야.*X1"):
                generate_daily_reports(payload, impact=True)

        client.assert_not_called()

    def test_m5_preserves_the_incident_specific_action(self):
        payload = evidence_payload()
        payload["reports"]["M5"] = payload["reports"].pop("M6")
        entry = {
            **ENTRY, "details": ["사다리 사용 발판 위험", "제한 발판을 쓰지 않는 작업 방법"],
        }

        bundle = generate_daily_reports(payload, client=model_client(entry))

        item = bundle["reports"]["M5"]["primary"][0]
        self.assertEqual([detail["text"] for detail in item["details"]], entry["details"])
        self.assertEqual([detail["label"] for detail in item["details"]], ["위험성평가 재검토", "감소대책"])
        self.assertEqual(item["prevention_checks"], SOURCE["prevention_measures"])
        self.assertEqual(bundle["reports"]["M5"]["priorities"][0]["text"], ENTRY["priority_line"])

    def test_each_domain_keeps_its_own_action_and_gets_the_official_measures(self):
        payload = evidence_payload()
        payload["reports"]["M5"] = {**payload["reports"]["M6"]}
        m6 = {**ENTRY, "details": ["사다리 작업자", "최상부 발판 금지", "Safety Moment 질문", "홈페이지 게시"], "action_sources": [2]}
        m5 = {**m6, "item_id": 2, "details": ["최상부 발판 위험 재검토", "발판 사용 제한"]}
        client = MagicMock()
        client.chat.completions.parse.return_value = SimpleNamespace(choices=[SimpleNamespace(
            message=SimpleNamespace(parsed=GeneratedBatch.model_validate({"entries": [m6, m5]})))])

        bundle = generate_daily_reports(payload, client=client)

        for domain, entry in (("M6", m6), ("M5", m5)):
            details = bundle["reports"][domain]["primary"][0]["details"]
            self.assertEqual([detail["text"] for detail in details], entry["details"])
        self.assertEqual(bundle["reports"]["M6"]["primary"][0]["details"][0]["label"], "전달 대상")
        markup = render_daily_report(bundle, "M6")
        # M6의 네 필드는 '공유 방안' 한 행에 모이고, 필드 이름은 작은 표지로 남습니다.
        self.assertIn(f'<dt>공유 방안{MARK["AI 제안"]}</dt>', markup)
        self.assertIn('<span class="report-sub-label">전달 대상</span><p>사다리 작업자</p>', markup)
        for domain in ("M5", "M6"):
            self.assertEqual(bundle["reports"][domain]["primary"][0]["prevention_checks"], SOURCE["prevention_measures"])
        request = json.loads(client.chat.completions.parse.call_args.kwargs["messages"][1]["content"])
        perspectives = {item["domain"]: item["perspective"] for item in request["items"]}
        self.assertIn("교육", perspectives["M6"])
        self.assertIn("위험성평가", perspectives["M5"])

    def test_unknown_model_item_cannot_be_assigned_to_another_source(self):
        client = model_client({**ENTRY, "item_id": 2})

        self.assert_draft_rejected(evidence_payload(), client, "근거 ID")
        self.assertEqual(client.chat.completions.parse.call_count, 2)

    def test_reasoning_model_gets_no_temperature_and_a_larger_output_limit(self):
        for model, temperature, limit in (("gpt-4.1-mini", 0, 16000), ("gpt-6-luna", None, 32000)):
            with self.subTest(model=model):
                client = model_client(ENTRY)
                generate_daily_reports(evidence_payload(), client=client, model=model)
                options = client.chat.completions.parse.call_args.kwargs

                self.assertEqual(options.get("temperature"), temperature)
                self.assertEqual(options["max_completion_tokens"], limit)

    def test_output_limit_error_retries_the_batch_then_falls_back(self):
        truncated = LengthFinishReasonError(completion=SimpleNamespace(usage=None))
        ok = model_client(ENTRY).chat.completions.parse.return_value

        client = MagicMock()
        client.chat.completions.parse.side_effect = [truncated, ok]
        bundle = generate_daily_reports(evidence_payload(), client=client, model="gpt-6-luna")
        self.assertEqual(bundle["draft_failures"], [])
        retry = client.chat.completions.parse.call_args_list[1].kwargs["messages"][0]["content"]
        self.assertIn("출력 한도", retry)

        client = MagicMock()
        client.chat.completions.parse.side_effect = [truncated, truncated]
        self.assert_draft_rejected(evidence_payload(), client, "출력 한도")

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


class FallbackExcerptTests(unittest.TestCase):
    def test_fallback_facts_keep_whole_sentences_without_ellipsis(self):
        excerpt = "…예산 39억 원이 확정됐다고 밝혔다. 저소득 노동자가 지원대상이다. " + "가" * 30 + "다. 이번 제도는 일하는 모든"

        facts = _whole_sentences(excerpt, limit=60)

        self.assertEqual(facts, "예산 39억 원이 확정됐다고 밝혔다. 저소득 노동자가 지원대상이다.")
        self.assertNotIn("…", facts)
        self.assertIn(facts, excerpt)
        # 첫 문장이 길어도 자르지 않습니다.
        self.assertEqual(_whole_sentences("가" * 80 + "다. 둘째 문장이다.", limit=40), "가" * 80 + "다.")

    def test_siren_fallback_title_is_built_from_fields_instead_of_cutting_the_description(self):
        base = {"feed": "KOSHA_SIRENS", "title": "(261117)중대재해 발생 알림(3)", "selection": ["published_in_period"]}
        record = EvidenceRecord.model_validate({**base, "region": "경북 경주시", "cause_object": "클램프", "accident_type": "맞음"})

        self.assertEqual(_siren_title(record), "경북 경주시 클램프 맞음 사고")
        self.assertIsNone(_siren_title(EvidenceRecord.model_validate(base)))
        self.assertIsNone(_siren_title(EvidenceRecord.model_validate({**base, "feed": "MOEL_PRESS", "region": "서울",
                                                                       "accident_type": "떨어짐"})))
