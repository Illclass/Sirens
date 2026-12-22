import json
import re
import tempfile
import unittest

from datetime import date
from pathlib import Path
from unittest.mock import MagicMock, patch

from app.agents.daily import analysis_targets, run_daily_analyses, run_domain_flows
from app.reports.render.allocation import analysis_order, casualties
from app.reports.daily.analyses import add_impact_references, attach_analyses, compact_analysis
from app.reports.daily.drafting import generate_daily_reports
from app.reports.daily.evidence import load_routing
from app.reports.render.page_estimate import estimate_pages
from app.agents.incident import _case_title
from app.reports.render import PAGE_MARGIN, _render_domain, _statistics_lines, render_daily_report
from app.reports.render.domain import _case_name, _source_name
from scripts.reports.generate_daily import main as generate_daily
from tests.unit.test_report_drafting import ENTRY, INCIDENT, evidence_payload, model_client
from app.reports.render.domain import _ai_mark

MARK = {label: _ai_mark(label) for label in ("AI 제안", "AI 조사", "AI 분석")}


SIREN_ID = INCIDENT.removeprefix("siren:")
LAW = "document:1105"


def payload():
    data = evidence_payload()
    data["evidence"][LAW] = {"feed": "MOEL_REVISION", "document_id": 1105, "title": "시행규칙 개정"}
    data["evidence"]["document:7"] = {"feed": "MOEL_PRESS", "document_id": 7, "title": "보도자료"}
    data["evidence"]["document:8"] = {"feed": "MOEL_LAWMAKING", "document_id": 8, "title": "입법예고"}
    data["reports"]["M4"] = {"primary": [{"evidence_id": "document:7"}], "references": [{"evidence_id": LAW}],
                             "review": [{"evidence_id": "document:8"}], "deadline_reminders": []}
    data["reports"]["M6"]["references"] = [{"evidence_id": LAW}]
    return data


def incident_output():
    briefing = {
        "overview": [], "suspected_causes": [{"text": "측정 없이 들어갔을 가능성이 추정된다.", "evidence_ids": [INCIDENT]}],
        "applicable_rules": [{"rule": "안전보건기준규칙 제619조의2", "requirement": "작업 전 산소 농도 측정",
                              "relevance": "사다리 작업", "evidence_ids": ["law:a"]}],
        "similar_cases": [{"case": "군산 탱크 사고", "common": "내부 작업", "different": "보수 작업", "evidence_ids": ["case:1"]}],
        "statistics": [], "prevention_points": [], "gaps": ["측정 여부 미확인"],
    }
    evidence = [{"evidence_id": INCIDENT, "title": "사고 개요", "kind": "siren", "source_url": "https://example.test/s"},
                {"evidence_id": "law:a", "title": "제619조의2", "kind": "law_article", "source_url": None},
                {"evidence_id": "case:1", "title": "군산 재해조사", "kind": "investigation_case",
                 "source_url": "https://example.test/c"},
                {"evidence_id": "chunk:9", "title": "인용 안 된 근거", "kind": "document_chunk", "source_url": None}]
    return {"agent": "incident_investigation", "model": "gpt-6-luna", "subject": {"siren_id": SIREN_ID},
            "briefing": briefing, "dropped": [], "stop_reason": "근거가 충분하다고 판단했습니다.",
            "trace": {"calls": [], "evidence": evidence}}


def law_output(document_id=1105):
    analysis = {
        "changes": [{"what": "제27조", "before": "", "after": "교육시간 면제 신설", "evidence_ids": ["doc:1105"]}],
        "effective": [{"text": "2025년 6월 1일 시행", "evidence_ids": ["doc:1105"]}],
        "obligations": [{"category": "교육", "text": "교육내용 반영", "evidence_ids": ["doc:1105"]}],
        "domain_impacts": [
            {"domain": "M4", "task": "이행점검", "impact": "교육 이행 확인 대상 변경", "action": "교육계획 반영 확인",
             "evidence_ids": ["doc:1105"]},
            {"domain": "M6", "task": "Safety Moment", "impact": "공유 자료 변경", "action": "교안 수정",
             "evidence_ids": ["doc:1105"]},
        ],
        "gaps": [],
    }
    return {"agent": "law_impact", "subject": {"document_id": document_id}, "comparison_basis": "신구조문대비표",
            "analysis": analysis, "dropped": [], "trace": {"calls": [], "evidence": [
                {"evidence_id": "doc:1105", "title": "시행규칙 개정 · 게시 본문", "kind": "law_document", "source_url": None}]}}


def bundle_with(analyses):
    data = evidence_payload(section="references")
    bundle = generate_daily_reports(data, client=model_client(ENTRY))
    return bundle, attach_analyses(bundle, {"analyses": analyses})


class TargetTests(unittest.TestCase):
    def test_only_assigned_sirens_law_changes_and_press_releases_are_analyzed_once(self):
        # 검토 후보(document:8)는 담당이 확정되지 않아 분석하지 않습니다.
        self.assertEqual(analysis_targets(payload()), [INCIDENT, LAW, "document:7"])

    def test_verdict_article_goes_to_the_verdict_agent_and_attaches_as_verdict(self):
        data = payload()
        data["evidence"]["document:3810"] = {"feed": "NEWS_VERDICT", "document_id": 3810, "title": "판결"}
        data["reports"]["M1"] = {"primary": [{"evidence_id": "document:3810"}], "references": [], "review": [],
                                 "deadline_reminders": []}
        verdict = {"agent": "verdict_impact", "model": "m", "subject": {"document_id": 3810, "press_kind": "판결"},
                   "analysis": {"analysis": []}, "dropped": [], "trace": {"evidence": []}}
        runners = {"incident": MagicMock(return_value=incident_output()), "law": MagicMock(return_value=law_output()),
                   "press": MagicMock(return_value={"agent": "press_impact", "subject": {"document_id": 7}}),
                   "verdict": MagicMock(return_value=verdict)}

        self.assertIn("document:3810", analysis_targets(data))

        with patch("app.agents.daily._connect", return_value=MagicMock()):
            result = run_daily_analyses(data, database_url="postgresql://example.test/db", runners=runners, flows=False)

        self.assertEqual(runners["verdict"].call_args.args[1], 3810)
        self.assertEqual(compact_analysis(result["analyses"]["document:3810"])["kind"], "verdict")

    def test_press_release_goes_to_the_press_agent_and_attaches_as_press(self):
        press = {"agent": "press_impact", "model": "gpt-test", "subject": {"document_id": 7, "press_kind": "감독·적발"},
                 "analysis": {"findings": [{"text": "컨베이어 끼임 방지조치 미실시", "evidence_ids": ["doc:7"]}]},
                 "dropped": [], "trace": {"evidence": [{"evidence_id": "doc:7", "title": "보도자료", "kind": "press_document",
                                                         "source_url": None}]}}
        runners = {"incident": MagicMock(return_value=incident_output()), "law": MagicMock(return_value=law_output()),
                   "press": MagicMock(return_value=press)}

        with patch("app.agents.daily._connect", return_value=MagicMock()):
            result = run_daily_analyses(payload(), database_url="postgresql://example.test/db", runners=runners,
                                        flows=False)

        self.assertEqual(runners["press"].call_args.args[1], 7)
        compact = compact_analysis(result["analyses"]["document:7"])
        self.assertEqual((compact["kind"], compact["press_kind"]), ("press", "감독·적발"))
        self.assertIn("doc:7", compact["sources"])

    def test_standalone_accident_article_is_analyzed_by_document_id(self):
        data = payload()
        data["evidence"]["document:2810"] = {"feed": "NAVER_NEWS", "document_id": 2810, "title": "독립 사고 기사"}
        data["reports"]["M6"]["primary"].append({"evidence_id": "document:2810"})
        news = {**incident_output(), "subject": {"document_id": 2810}}
        runners = {"incident": MagicMock(return_value=incident_output()), "news": MagicMock(return_value=news),
                   "law": MagicMock(return_value=law_output())}

        self.assertIn("document:2810", analysis_targets(data))

        with patch("app.agents.daily._connect", return_value=MagicMock()):
            result = run_daily_analyses(data, database_url="postgresql://example.test/db", runners=runners, flows=False)

        self.assertEqual(runners["news"].call_args.args[1], 2810)
        self.assertIn("document:2810", result["analyses"])

    def test_one_failed_item_does_not_stop_the_others(self):
        runners = {"incident": MagicMock(return_value=incident_output()),
                   "law": MagicMock(side_effect=ValueError("문서를 찾을 수 없습니다: 1105")),
                   "press": MagicMock(return_value={"agent": "press_impact", "subject": {"document_id": 7}})}

        with patch("app.agents.daily._connect", return_value=MagicMock()):
            result = run_daily_analyses(payload(), database_url="postgresql://example.test/db", runners=runners,
                                        flows=False)

        self.assertEqual(list(result["analyses"]), [INCIDENT, "document:7"])
        self.assertEqual(result["errors"], {LAW: "ValueError: 문서를 찾을 수 없습니다: 1105"})
        self.assertEqual(runners["incident"].call_args.args[1], SIREN_ID)
        as_of = date.fromisoformat(payload()["period"]["as_of"])
        self.assertEqual(runners["incident"].call_args.kwargs["as_of"], as_of)
        self.assertEqual(runners["law"].call_args.kwargs["as_of"], as_of)
        self.assertIn("elapsed_seconds", result["analyses"][INCIDENT])


    def test_domain_flows_skip_failures_and_empty_results(self):
        def flow(connection, client, model, data, domain, as_of):
            if domain == "M4":
                raise ValueError("집계 실패")
            return {"insights": [{"text": "최근 30일 떨어짐 증가", "evidence_ids": ["trend:a"]}], "sources": {}, "dropped": []} \
                if domain == "M6" else None

        with patch("app.agents.daily._connect", return_value=MagicMock()), \
                patch("app.agents.daily.make_client", return_value=MagicMock()):
            flows, errors = run_domain_flows(payload(), database_url="postgresql://example.test/db", model="m", flow=flow)

        self.assertEqual(list(flows), ["M6"])
        self.assertEqual(errors, {"M4": "ValueError: 집계 실패"})


class AttachTests(unittest.TestCase):
    def test_matching_analysis_is_attached_with_only_cited_sources(self):
        bundle, skipped = bundle_with({INCIDENT: incident_output()})

        self.assertEqual(skipped, [])
        self.assertEqual(list(bundle["analyses"][INCIDENT]["sources"]), [INCIDENT, "law:a", "case:1"])
        self.assertNotIn("trace", bundle["analyses"][INCIDENT])

    def test_standalone_article_analysis_is_attached_by_document_id(self):
        data = evidence_payload(section="references")
        bundle = generate_daily_reports(data, client=model_client(ENTRY))
        bundle["evidence"]["document:2810"] = {"feed": "NAVER_NEWS", "document_id": 2810}
        news = {**incident_output(), "subject": {"document_id": 2810}}

        skipped = attach_analyses(bundle, {"analyses": {"document:2810": news}})

        self.assertEqual(skipped, [])
        self.assertEqual(bundle["analyses"]["document:2810"]["kind"], "incident")

    def test_analysis_of_another_subject_or_missing_item_is_not_attached(self):
        other = {**incident_output(), "subject": {"siren_id": "other"}}
        bundle, skipped = bundle_with({INCIDENT: other, LAW: law_output()})

        self.assertEqual(bundle["analyses"], {})
        self.assertEqual([item["evidence_id"] for item in skipped], [INCIDENT, LAW])


class RenderTests(unittest.TestCase):
    def test_incident_analysis_is_shown_with_source_links(self):
        bundle, _ = bundle_with({INCIDENT: incident_output()})

        markup = render_daily_report(bundle, "M6")

        # 분석 행은 '핵심 내용'과 같은 라벨로 두고, 첫 분석 행 라벨에 AI 별을 붙입니다(큰 제목 없음).
        self.assertIn(f'<dt>원인 추정{MARK["AI 조사"]}</dt>', markup)
        self.assertNotIn('class="report-group"', markup)
        # 짧은 리포트는 가장 자세한 단계로 그립니다. 적용 법령은 조문 이름 아래에 조문이 정한 내용만 씁니다.
        self.assertIn(f'data-analysis-detail="{INCIDENT}=full"', markup)
        self.assertIn('<dt>적용 법령</dt><dd><p class="report-line-head">안전보건기준규칙 제619조의2</p>'
                      '<p class="report-line-sub">작업 전 산소 농도 측정.</p></dd>', markup)
        self.assertNotIn("사다리 작업", markup.split("<dt>적용 법령</dt>", 1)[1].split("</dd>", 1)[0])
        self.assertNotIn("…", markup)
        self.assertIn('<span class="report-sub-label">공통점</span><span>내부 작업</span></p>'
                      '<p class="report-line-sub"><span class="report-sub-label">차이점</span><span>보수 작업</span>', markup)
        self.assertIn('<a href="https://example.test/c"', markup)
        self.assertNotIn("인용 안 된 근거", markup)
        self.assertNotIn("<dt>통계·추세</dt>", markup)
        self.assertNotIn("<dt>확인 못한 점</dt>", markup)

    def test_recent_similar_sirens_join_the_similar_cases_row(self):
        bundle, _ = bundle_with({INCIDENT: incident_output()})
        bundle["evidence"][INCIDENT]["similar_accidents"] = [
            {"siren_id": "old", "accident_date": "2026-03-13", "summary": "탱크 내부 질식", "source_url": "https://example.test/old"}]

        markup = render_daily_report(bundle, "M6")
        row = markup.split("<dt>유사 사례</dt>", 1)[1].split("</dd>", 1)[0]

        # 분석한 사례 아래에 최근 비슷한 사고가 작은 표지로 붙고, 따로 행을 두지 않습니다.
        self.assertLess(row.index("군산 탱크 사고"), row.index("최근 비슷한 사고"))
        self.assertIn('href="https://example.test/old"', row)
        self.assertEqual(markup.count("<dt>유사 사례</dt>"), 1)

    def test_causes_show_as_one_analysis_without_limit_sentences(self):
        output = incident_output()
        output["briefing"]["suspected_causes"] = [
            {"text": "추정: 덮개가 없었을 가능성이 크다. 이 사고에서 덮개 설치 여부는 확인되지 않았다.", "evidence_ids": [INCIDENT]},
            {"text": "작업계획에 이동 경로가 빠졌을 가능성이 있다.", "evidence_ids": [INCIDENT]},
        ]
        bundle, _ = bundle_with({INCIDENT: output})

        markup = render_daily_report(bundle, "M6")

        # 여러 원인은 글머리표 없이 한 덩어리로, 앞의 '추정:'과 자료 한계 문장은 빼고 보여줍니다.
        self.assertIn(f"<dt>원인 추정{MARK['AI 조사']}</dt><dd><p>덮개가 없었을 가능성이 크다.</p>"
                      "<p>작업계획에 이동 경로가 빠졌을 가능성이 있다.</p></dd>", markup)
        self.assertNotIn("확인되지 않았다", markup)

    def test_linked_laws_merge_into_the_analysis_rules_once(self):
        bundle, _ = bundle_with({INCIDENT: incident_output()})
        law = {"law_name": "안전보건기준규칙", "version_effective_date": "2026-03-02", "effective_date": "2026-03-02",
               "article_title": None, "basis": "related_work"}
        bundle["evidence"][INCIDENT]["related_laws"] = [
            {**law, "article_number": "제619조의2", "source_url": "https://www.law.go.kr/a619-2"},
            {**law, "article_number": "제42조", "article_title": "추락의 방지", "source_url": "https://www.law.go.kr/a42"},
        ]

        markup = render_daily_report(bundle, "M6")

        # 분석이 다룬 조문은 제목에 링크로 한 번만, 분석에 없는 연결 조문은 같은 행 아래에 덧붙입니다.
        self.assertIn('<a href="https://www.law.go.kr/a619-2" target="_blank" rel="noopener noreferrer">'
                      '안전보건기준규칙 제619조의2</a>', markup)
        self.assertEqual(markup.count("a619-2"), 1)
        self.assertIn('<span class="report-sub-label">그 밖의 연결 조문</span>', markup)
        self.assertIn("안전보건기준규칙 제42조(추락의 방지)", markup)
        self.assertNotIn("<dt>관련 법령</dt>", markup)

    def test_analysis_sources_join_the_entry_citations_once(self):
        bundle, _ = bundle_with({})
        sources = {f"chunk:{i}": {"title": f"시행규칙 개정 · 신구조문대비표 p.{i}", "source_url": "https://example.test/1105"}
                   for i in range(3)}
        sources["news:1"] = {"title": "검증 기사 · 경주 공장 크레인 사고", "source_url": "https://example.test/news"}
        bundle["analyses"] = {INCIDENT: {"kind": "law", "result": law_output()["analysis"], "sources": sources}}

        sources["siren"] = {"title": "KOSHA 중대재해 사이렌 · 사고 개요", "source_url": "https://example.test/kosha"}
        markup = render_daily_report(bundle, "M6")
        row = markup.split("<dt>근거</dt>", 1)[1].split("</dd>", 1)[0]

        # 분석 근거는 '근거' 행 하나에 합치고, 리포트 원문과 같은 주소(KOSHA)는 다시 넣지 않습니다.
        self.assertNotIn("<dt>분석 근거</dt>", markup)
        self.assertEqual(row.count("https://example.test/1105"), 1)
        self.assertEqual(row.count("https://example.test/kosha"), 1)
        self.assertIn(">시행규칙 개정</a>", row)
        self.assertIn(">경주 공장 크레인 사고</a>", row)

    def test_m6_lists_a_cited_representative_and_a_shorter_related_url_once(self):
        output = incident_output()
        representative_url = "https://example.test/article/123?a=1&b=2"
        shorter_url = "https://example.test/article/12"
        output["briefing"]["suspected_causes"][0]["evidence_ids"].append("news:1")
        output["trace"]["evidence"].append({
            "evidence_id": "news:1", "title": "검증 기사 · 대표 기사", "kind": "news",
            "source_url": representative_url,
        })
        bundle, _ = bundle_with({INCIDENT: output})
        bundle["evidence"][INCIDENT]["related_news"] = [
            {"title": "대표 기사", "source_url": representative_url, "relation_type": "REPRESENTATIVE_NEWS"},
            {"title": "다른 기사", "source_url": shorter_url, "relation_type": "RELATED_NEWS"},
        ]

        markup = render_daily_report(bundle, "M6")

        self.assertEqual(markup.count('href="https://example.test/article/123?a=1&amp;b=2"'), 1)
        self.assertEqual(markup.count(f'href="{shorter_url}"'), 1)
        self.assertIn("<dt>관련 보도</dt>", markup)

    def test_law_impact_leaves_domain_work_to_the_draft_fields(self):
        bundle, _ = bundle_with({})
        bundle["analyses"] = {INCIDENT: {"kind": "law", "result": law_output()["analysis"], "sources": {},
                                         "comparison_basis": "신구조문대비표"}}

        markup = render_daily_report(bundle, "M6")

        self.assertIn(f'<dt>분석{MARK["AI 조사"]}</dt>', markup)
        self.assertNotIn("<dt>조항별 의미</dt>", markup)
        self.assertIn('<ul class="report-changes">', markup)
        # 분야 영향은 별도 행 대신 확인·조치의 업무 영향·할 일로 나오고, 비교 근거·확인 못한 점은 싣지 않습니다.
        for hidden in ("<dt>비교 근거</dt>", "<dt>이 분야 영향</dt>", "<dt>확인 못한 점</dt>"):
            self.assertNotIn(hidden, markup)
        self.assertNotIn("교안 수정", markup)

    def test_law_changes_show_only_what_changed_without_current_text(self):
        bundle, _ = bundle_with({})
        result = law_output()["analysis"]
        result["changes"] = [{"what": "제27조", "before": "교육 면제 없음", "after": "교육시간 면제 신설",
                              "evidence_ids": ["doc:1105"]}]
        bundle["analyses"] = {INCIDENT: {"kind": "law", "result": result, "sources": {}, "comparison_basis": "신구조문대비표"}}

        markup = render_daily_report(bundle, "M6")

        self.assertIn("<strong>제27조</strong>", markup)
        self.assertIn("교육시간 면제 신설", markup)
        # 현행·개정을 나란히 두지 않습니다.
        self.assertNotIn("교육 면제 없음", markup)
        self.assertNotIn('<span class="report-sub-label">현행</span>', markup)
        self.assertNotIn("현행 문구는 싣지 못했습니다", markup)

    def test_page_budget_reduces_detail_by_whole_items(self):
        bundle, _ = bundle_with({INCIDENT: incident_output()})

        full = render_daily_report(bundle, "M6")
        # 가장 자세한 단계가 예산을 조금 넘도록 쪽수를 잡으면 다음 단계로 내려갑니다.
        budget = float(full.split('data-estimated-pages="', 1)[1].split('"', 1)[0]) + PAGE_MARGIN - 0.05
        reduced = render_daily_report(bundle, "M6", max_pages=budget)
        smallest = render_daily_report(bundle, "M6", max_pages=0.1)

        self.assertNotIn(f"{INCIDENT}=full", reduced)
        self.assertNotIn("이 사고와의 연결", reduced)
        # 가장 줄인 단계: 참조 항목은 심층 분석과 확인·조치 없이 핵심 내용과 근거만 남습니다.
        self.assertIn(f'data-analysis-detail="{INCIDENT}=none;compact"', smallest)
        self.assertNotIn('class="report-group">심층 분석', smallest)
        self.assertNotIn("전달 대상", smallest)
        self.assertIn("<dt>핵심 내용", smallest)

    def test_higher_priority_items_get_detail_first_within_the_budget(self):
        bundle, _ = bundle_with({INCIDENT: incident_output()})
        second = dict(bundle["reports"]["M6"]["references"][0], evidence_id="siren:second")
        bundle["reports"]["M6"]["primary"] = [second]
        bundle["evidence"]["siren:second"] = bundle["evidence"][INCIDENT]
        bundle["analyses"]["siren:second"] = bundle["analyses"][INCIDENT]
        full = render_daily_report(bundle, "M6", max_pages=50)

        # '먼저 확인'에 오른 참조 항목이 그렇지 않은 주 담당 항목보다 앞섭니다(analysis_priority 첫 기준).
        self.assertIn(f'data-analysis-detail="{INCIDENT}=full,siren:second=full"', full)
        # 분석을 한 항목에만 넣을 수 있는 예산이면 우선순위가 높은 항목이 받습니다.
        one = estimate_pages(_render_domain(bundle, "M6", None, {INCIDENT: "brief", "siren:second": None}, False))
        both = estimate_pages(_render_domain(bundle, "M6", None, {INCIDENT: "brief", "siren:second": "brief"}, False))
        self.assertLess(one + 0.01, both)
        tight = render_daily_report(bundle, "M6", max_pages=one + PAGE_MARGIN + 0.005)
        self.assertIn(f'data-analysis-detail="{INCIDENT}=brief,siren:second=none"', tight)


    def test_page_estimate_grows_with_content(self):
        bundle, _ = bundle_with({})
        short = estimate_pages(render_daily_report(bundle, "M6"))
        bundle["reports"]["M6"]["references"] *= 12

        self.assertLess(short, 1.2)
        self.assertGreater(estimate_pages(render_daily_report(bundle, "M6", max_pages=50)), short + 2)

    def test_flow_insights_appear_after_the_items(self):
        bundle, _ = bundle_with({})
        bundle["insights"] = {"M6": {"insights": [
            {"text": "최근 30일 떨어짐 사고 17건으로 직전 9건보다 증가했다.", "evidence_ids": ["trend:a"]},
            # 증가가 아닌 추세나 리포트 항목 수 집계만 인용한 문장, 한계 문장은 싣지 않습니다.
            {"text": "맞음 추세는 비슷하다는 판정이다.", "evidence_ids": ["trend:b"]},
            {"text": "최근 30일 M6 리포트 항목은 12건이다.", "evidence_ids": ["flow:M6"]},
            {"text": "같은 현장 사고가 반복됐다. 원인은 확인되지 않았다.", "evidence_ids": ["paragraph:1"]},
        ], "sources": {"trend:a": {"kind": "trend"}, "trend:b": {"kind": "trend"}, "flow:M6": {"kind": "flow_counts"},
                       "paragraph:1": {"kind": "past_report"}}}}

        markup = render_daily_report(bundle, "M6")

        # 흐름 분석은 항목(바뀐 내용) 뒤, 리포트 맨 아래에 둡니다.
        self.assertLess(markup.index('id="priority-title"'), markup.index('id="incident-title"'))
        self.assertLess(markup.index('id="incident-title"'), markup.index('id="flow-title"'))
        self.assertIn("<p>최근 30일 떨어짐 사고 17건으로 직전 9건보다 증가했다.</p>", markup)
        self.assertIn("<p>같은 현장 사고가 반복됐다.</p>", markup)
        self.assertNotIn("비슷하다는 판정", markup)
        self.assertNotIn("리포트 항목은 12건", markup)
        self.assertNotIn("확인되지 않았다", markup)
        self.assertNotIn('id="flow-title"', render_daily_report(bundle, "M5") if "M5" in bundle["reports"] else "")

    def test_reports_without_analyses_are_unchanged(self):
        bundle, _ = bundle_with({})

        self.assertNotIn("AI 조사", render_daily_report(bundle, "M6"))


class LawImpactInReportTests(unittest.TestCase):
    def law_bundle(self):
        bundle, _ = bundle_with({})
        bundle["analyses"] = {INCIDENT: {"kind": "law", "result": law_output()["analysis"], "sources": {}}}
        bundle["reports"]["M5"] = {"name": "위험성평가·중대재해 대응", "primary": [], "references": [], "review": [],
                                   "deadline_reminders": [], "priorities": []}
        return bundle

    def test_law_agent_impact_replaces_the_draft_action_rows(self):
        markup = render_daily_report(self.law_bundle(), "M6")

        # 법령 개정 영향이 붙은 항목은 '할 일'·'확인할 점' 칸 없이 바뀐 내용과 개정 영향으로 보여줍니다.
        self.assertNotIn("<dt>확인할 점</dt>", markup)
        self.assertNotIn('class="report-group">확인·조치', markup)
        self.assertNotIn("<dt>할 일</dt>", markup)
        self.assertNotIn("<dt>전달 대상</dt>", markup)

    def test_law_analysis_shows_reason_scope_meaning_penalty_and_issues(self):
        bundle = self.law_bundle()
        result = bundle["analyses"][INCIDENT]["result"]
        result["changes"][0]["meaning"] = "일정 교육을 이수하면 정기교육 시간이 면제되어 교육 부담이 줄어든다."
        result.update(background=[{"text": "중복 교육 부담을 줄이려는 개정이다.", "evidence_ids": ["doc:1105"]}],
                      applies_to=[{"text": "방사선·항만 교육 이수 근로자", "evidence_ids": ["doc:1105"]}],
                      penalties=[{"text": "교육 미실시 시 과태료", "evidence_ids": ["doc:1105"]}],
                      issues=[{"text": "면제 인정 범위가 고시로 정해질 예정이다.", "evidence_ids": ["doc:1105"]}])

        markup = render_daily_report(bundle, "M6")
        block = markup.split('<dt>분석', 1)[1].split("<dt>근거</dt>", 1)[0]
        block = '<dt>분석' + block

        # 개정 영향은 '분석' 한 행에 작은 제목 없이 문단으로 잇습니다(이유 → 대상 → 제재 → 쟁점).
        labels = [re.sub(r"<[^>]+>", "", label) for label in re.findall(r"<dt>(.*?)</dt>", block)]
        self.assertEqual(labels, ["분석"])
        self.assertNotIn('report-sub-label', block)
        texts = ("중복 교육 부담을 줄이려는 개정이다.", "방사선·항만 교육 이수 근로자", "교육 미실시 시 과태료",
                 "면제 인정 범위가 고시로 정해질 예정이다.")
        self.assertEqual(sorted(texts, key=block.index), list(texts))
        # 조항별 현행·개정은 '바뀐 내용'에 두고, 개정 영향에는 조항별 실무 의미를 다시 싣지 않습니다.
        self.assertNotIn('일정 교육을 이수하면', block)
        self.assertNotIn('실무 의미', block)

    def test_statistics_are_split_one_period_per_line(self):
        self.assertEqual(_statistics_lines("떨어짐 통계: 2026-01-01~2026-09-30 잠정 사고 82건, "
                                           "2024-01-01~2024-12-31 확정 사고 162건. 이번 사고는 포함되지 않는다."),
                         "<p>떨어짐 통계</p><p>2026-01-01~2026-09-30 잠정 사고 82건</p>"
                         "<p>2024-01-01~2024-12-31 확정 사고 162건.</p><p>이번 사고는 포함되지 않는다.</p>")

    def test_draft_rows_stay_when_the_agent_found_no_impact_for_the_domain(self):
        bundle = self.law_bundle()
        bundle["analyses"][INCIDENT]["result"]["domain_impacts"] = [
            impact for impact in bundle["analyses"][INCIDENT]["result"]["domain_impacts"] if impact["domain"] != "M6"]

        markup = render_daily_report(bundle, "M6")

        self.assertIn(f'<dt>공유 방안{MARK["AI 제안"]}</dt>', markup)
        self.assertIn('<span class="report-sub-label">전달 대상</span>', markup)
        self.assertNotIn('class="report-group">확인·조치', markup)

    def test_domains_the_agent_found_affected_get_the_change_as_a_reference(self):
        bundle = self.law_bundle()
        bundle["analyses"][INCIDENT]["result"]["domain_impacts"].append(
            {"domain": "M5", "task": "중대재해 대응 매뉴얼", "impact": "신고 대상 확대", "action": "매뉴얼 점검",
             "evidence_ids": ["doc:1105"]})

        added = add_impact_references(bundle)

        # M4는 이 리포트에 없는 분야이고 M6는 이미 받은 분야라 M5만 추가됩니다.
        self.assertEqual(added, [{"domain": "M5", "evidence_id": INCIDENT, "task": "중대재해 대응 매뉴얼"}])
        self.assertEqual(add_impact_references(bundle), [])
        reference = bundle["reports"]["M5"]["references"][0]
        self.assertEqual((reference["priority"], reference["ai_impact"]["task"]), ("none", "중대재해 대응 매뉴얼"))
        markup = render_daily_report(bundle, "M5")
        self.assertNotIn("· AI 판단", markup)
        self.assertNotIn("<dt>확인할 점</dt>", markup)


class AnalysisPriorityTests(unittest.TestCase):
    POLICY = {"order": [{"code": code} for code in (
        "first_check", "primary", "casualties", "new_obligations", "deadline", "recent_repeat", "recent")]}

    def order(self, report, evidence):
        analyses = {key: {"result": record.pop("result", {})} for key, record in evidence.items()}
        return analysis_order(report, evidence, analyses, self.POLICY, "2026-11-18")

    def test_criteria_are_applied_in_policy_order(self):
        evidence = {
            "siren:a": {"description": "작업자가 떨어져 사망.", "accident_date": "2026-11-13"},
            "siren:b": {"description": "작업 중 쓰러져 사망(1명 사망, 2명 부상).", "accident_date": "2026-11-05"},
            "siren:c": {"description": "클램프가 튕겼다.", "accident_date": "2026-11-14"},
            "siren:d": {"description": "깔려 사망.", "accident_date": "2026-11-10",
                        "similar_accidents": [{"accident_date": "2026-09-15"}]},
            "document:1": {"opinion_end_date": "2026-11-20", "deadline_not_elapsed": True,
                           "result": {"obligations": [{"text": "교육"}]}},
            "document:2": {"opinion_end_date": "2026-12-07", "deadline_not_elapsed": True,
                           "result": {"obligations": [{"text": "교육"}]}},
        }
        report = {"primary": [{"evidence_id": key} for key in ("siren:a", "siren:b", "siren:c", "siren:d")],
                  "references": [{"evidence_id": "document:2"}, {"evidence_id": "document:1"}],
                  "priorities": [{"evidence_id": "siren:c"}]}

        # 먼저 확인(c) → 주 담당 중 인명 피해(b: 사망1·부상2) → 같은 피해면 최근 1년 유사 사고(d) → 최근(a)
        # → 참조 중 기한이 가까운 예고(document:1)
        self.assertEqual(self.order(report, evidence),
                         ["siren:c", "siren:b", "siren:d", "siren:a", "document:1", "document:2"])

    def test_casualties_count_people_from_the_official_description(self):
        self.assertEqual(casualties({"description": "(1명 사망, 1명 부상)"}), 11)
        self.assertEqual(casualties({"description": "떨어져 사망."}), 10)
        self.assertEqual(casualties({"description": "작업자 2명 중상"}), 2)
        self.assertEqual(casualties({}), 0)

    def test_unknown_criteria_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "severity"):
            analysis_order({}, {}, {}, {"order": [{"code": "severity"}]}, "2026-11-18")

    def test_routing_policy_uses_only_known_criteria(self):
        self.assertEqual(self.POLICY["order"], [{"code": rule["code"]} for rule in load_routing()["analysis_priority"]["order"]])

class GenerateCommandTests(unittest.TestCase):
    @patch("scripts.reports.generate_daily.write_report_files")
    @patch("scripts.reports.generate_daily.generate_daily_reports")
    def test_analyses_file_is_attached_after_drafting(self, generate, write):
        bundle, _ = bundle_with({})
        bundle.pop("analyses")
        generate.return_value = bundle

        with tempfile.TemporaryDirectory() as folder:
            evidence = Path(folder) / "evidence.json"
            analyses = Path(folder) / "analyses.json"
            evidence.write_text("{}", encoding="utf-8")
            analyses.write_text(json.dumps({"analyses": {INCIDENT: incident_output()}}), encoding="utf-8")

            code = generate_daily(["--input", str(evidence), "--output-dir", str(Path(folder) / "out"),
                                   "--analyses", str(analyses)])

        self.assertEqual(code, 0)
        self.assertIn(INCIDENT, write.call_args.args[1]["analyses"])


if __name__ == "__main__":
    unittest.main()


class CaseNameTests(unittest.TestCase):
    def test_investigation_case_names_are_readable(self):
        self.assertEqual(_case_title(date(2023, 3, 24), "맞음", "제조업"), "재해조사보고서(2023. 3. 24. 제조업 맞음 사고)")
        # 예전 분석에 저장된 이름도 화면에서는 같은 형식으로 보입니다.
        self.assertEqual(_source_name("재해조사보고서 2023-03-24 이상온도 접촉 기타"),
                         "재해조사보고서(2023. 3. 24. 기타 업종 이상온도 접촉 사고)")
        self.assertEqual(_case_name("재해조사보고서 2023-05-08 맞음 제조업: 경판 이탈"),
                         "재해조사보고서(2023. 5. 8. 제조업 맞음 사고): 경판 이탈")


class PressAnalysisRenderTests(unittest.TestCase):
    def test_press_analysis_is_paragraphs_and_this_domain_checks_only(self):
        bundle, _ = bundle_with({})
        result = {
            "summary": [{"text": "아워홈 합동 감독 결과", "evidence_ids": ["doc:7"]}],
            "analysis": [{"text": "컨베이어 끼임 방지조치 미실시 등 14건이 적발됐다.", "evidence_ids": ["doc:7"]},
                         {"text": "회전체 끼임은 실제 사망사고로 이어진 위험이다.", "evidence_ids": ["sirencount:a"]}],
            "findings": [{"text": "컨베이어 벨트 사이 끼임 방지조치 미실시", "evidence_ids": ["doc:7"]}],
            "applies_to": [], "dates": [],
            "linked_cases": [{"text": "최근 1년 공개 사이렌 중 '컨베이어'·'끼임' 사고 4건", "evidence_ids": ["sirencount:a"]}],
            "related_rules": [],
            "domain_impacts": [
                {"domain": "M6", "task": "현장 점검", "impact": "컨베이어 방호 점검 항목", "action": "점검표의 비상정지 항목을 대조합니다",
                 "evidence_ids": ["doc:7"]},
                {"domain": "M3", "task": "협력사 관리", "impact": "다른 분야 영향", "action": "다른 분야 할 일", "evidence_ids": ["doc:7"]}],
            "gaps": []}
        bundle["analyses"] = {INCIDENT: {"kind": "press", "press_kind": "감독·적발", "result": result, "sources": {}}}

        markup = render_daily_report(bundle, "M6")

        # 보도자료 분석은 '분석'(문단)과 '확인할 것' 두 행만, 작은 제목 없이 씁니다.
        self.assertIn(f'<dt>분석{MARK["AI 조사"]}</dt><dd><p>컨베이어 끼임 방지조치 미실시 등 14건이 적발됐다.</p>'
                      '<p>회전체 끼임은 실제 사망사고로 이어진 위험이다.</p><p>현장 점검 업무에서는 컨베이어 방호 점검 항목</p></dd>',
                      markup)
        self.assertIn("<dt>확인할 것</dt><dd>점검표의 비상정지 항목을 대조합니다</dd>", markup)
        self.assertNotIn("다른 분야", markup)
        for hidden in ("발표 내용", "사고와 연결", "근거 조문", "적발 항목"):
            self.assertNotIn(hidden, markup)
