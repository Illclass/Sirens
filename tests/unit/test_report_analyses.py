import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from app.agents.daily import analysis_targets, run_daily_analyses
from app.reports.analyses import attach_analyses
from app.reports.drafting import generate_daily_reports
from app.reports.pages import estimate_pages
from app.reports.render import PAGE_MARGIN, render_daily_report
from scripts.reports.generate_daily import main as generate_daily
from tests.unit.test_report_drafting import ENTRY, INCIDENT, evidence_payload, model_client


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
    def test_only_assigned_sirens_and_law_changes_are_analyzed_once(self):
        self.assertEqual(analysis_targets(payload()), [INCIDENT, LAW])

    def test_one_failed_item_does_not_stop_the_others(self):
        runners = {"incident": MagicMock(return_value=incident_output()),
                   "law": MagicMock(side_effect=ValueError("문서를 찾을 수 없습니다: 1105"))}

        with patch("app.agents.daily._connect", return_value=MagicMock()):
            result = run_daily_analyses(payload(), database_url="postgresql://example.test/db", runners=runners)

        self.assertEqual(list(result["analyses"]), [INCIDENT])
        self.assertEqual(result["errors"], {LAW: "ValueError: 문서를 찾을 수 없습니다: 1105"})
        self.assertEqual(runners["incident"].call_args.args[1], SIREN_ID)
        self.assertIn("elapsed_seconds", result["analyses"][INCIDENT])


class AttachTests(unittest.TestCase):
    def test_matching_analysis_is_attached_with_only_cited_sources(self):
        bundle, skipped = bundle_with({INCIDENT: incident_output()})

        self.assertEqual(skipped, [])
        self.assertEqual(list(bundle["analyses"][INCIDENT]["sources"]), [INCIDENT, "law:a", "case:1"])
        self.assertNotIn("trace", bundle["analyses"][INCIDENT])

    def test_analysis_of_another_subject_or_missing_item_is_not_attached(self):
        other = {**incident_output(), "subject": {"siren_id": "other"}}
        bundle, skipped = bundle_with({INCIDENT: other, LAW: law_output()})

        self.assertEqual(bundle["analyses"], {})
        self.assertEqual([item["evidence_id"] for item in skipped], [INCIDENT, LAW])


class RenderTests(unittest.TestCase):
    def test_incident_analysis_is_shown_with_source_links(self):
        bundle, _ = bundle_with({INCIDENT: incident_output()})

        markup = render_daily_report(bundle, "M6")

        self.assertIn('심층 분석 <span class="report-ai-tag">AI 조사</span>', markup)
        # 짧은 리포트는 가장 자세한 단계로 그려 조문 요구사항과 사고와의 연결까지 보여줍니다.
        self.assertIn(f'data-analysis-detail="{INCIDENT}=full"', markup)
        self.assertIn("<dt>적용 기준</dt><dd>안전보건기준규칙 제619조의2 — 작업 전 산소 농도 측정.<br>이 사고와의 연결: 사다리 작업</dd>",
                      markup)
        self.assertNotIn("…", markup)
        self.assertIn("공통점: 내부 작업<br>차이점: 보수 작업", markup)
        self.assertIn('<a href="https://example.test/c"', markup)
        self.assertNotIn("인용 안 된 근거", markup)
        self.assertNotIn("<dt>관련 통계</dt>", markup)
        self.assertNotIn("<dt>확인 못한 점</dt>", markup)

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

    def test_law_impact_leaves_domain_work_to_the_draft_fields(self):
        bundle, _ = bundle_with({})
        bundle["analyses"] = {INCIDENT: {"kind": "law", "result": law_output()["analysis"], "sources": {},
                                         "comparison_basis": "신구조문대비표"}}

        markup = render_daily_report(bundle, "M6")

        self.assertIn('class="report-group">개정 영향', markup)
        self.assertIn("<dt>바뀐 내용</dt>", markup)
        # 분야 영향·할 일은 리포트 초안의 업무 영향·할 일과 겹치므로, 비교 근거·확인 못한 점과 함께 싣지 않습니다.
        for hidden in ("공유 자료 변경", "<dt>비교 근거</dt>", "<dt>이 분야 영향</dt>", "<dt>확인 못한 점</dt>"):
            self.assertNotIn(hidden, markup)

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
        self.assertIn("<dt>핵심 내용</dt>", smallest)

    def test_earlier_primary_items_get_detail_first_within_the_budget(self):
        bundle, _ = bundle_with({INCIDENT: incident_output()})
        second = dict(bundle["reports"]["M6"]["references"][0], evidence_id="siren:second")
        bundle["reports"]["M6"]["primary"] = [second]
        bundle["evidence"]["siren:second"] = bundle["evidence"][INCIDENT]
        bundle["analyses"]["siren:second"] = bundle["analyses"][INCIDENT]
        full = render_daily_report(bundle, "M6", max_pages=50)
        one_full = render_daily_report(bundle, "M6")

        self.assertIn('data-analysis-detail="siren:second=full,', full)
        # 두 항목 모두 full인 쪽수보다 조금 작은 예산: 뒤 항목 하나만 단계가 내려가야 맞습니다.
        budget = float(full.split('data-estimated-pages="', 1)[1].split('"', 1)[0]) + PAGE_MARGIN - 0.1
        tight = render_daily_report(bundle, "M6", max_pages=budget)
        # 주 담당 항목이 먼저 자세한 단계를 받고, 넘치는 만큼 뒤 항목(참조)의 단계가 낮아집니다.
        self.assertIn('data-analysis-detail="siren:second=full,', tight)
        self.assertNotIn(f"{INCIDENT}=full", tight)
        self.assertIn("siren:second=full", one_full)

    def test_page_estimate_grows_with_content(self):
        bundle, _ = bundle_with({})
        short = estimate_pages(render_daily_report(bundle, "M6"))
        bundle["reports"]["M6"]["references"] *= 12

        self.assertLess(short, 1.2)
        self.assertGreater(estimate_pages(render_daily_report(bundle, "M6", max_pages=50)), short + 2)

    def test_reports_without_analyses_are_unchanged(self):
        bundle, _ = bundle_with({})

        self.assertNotIn("AI 조사", render_daily_report(bundle, "M6"))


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
