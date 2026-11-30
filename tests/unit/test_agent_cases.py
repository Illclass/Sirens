"""에이전트 브리핑 사고 보고서의 대상 고르기·유형 연결·보고서 작성(근거 검사)을 확인합니다."""
import unittest
from datetime import date
from types import SimpleNamespace
from unittest.mock import MagicMock

from app.reports.agent_cases import OFFICIAL_TYPES, official_type, order_cases
from app.reports.agent_generation import STATISTICS_EVIDENCE, AgentCaseReport, statistics_evidence, write_case_report
from tests.unit.test_agent_statistics import dataset
from app.reports.agent_patterns import pattern_evidence, weak_pattern
from app.reports.agent_statistics import build_statistics


def siren(siren_id, kind, description, day):
    return {"siren_id": siren_id, "title": f"사고 {siren_id}", "accident_type": kind, "accident_date": day,
            "description": description}


def client_returning(*reports):
    client = MagicMock()
    client.chat.completions.parse.side_effect = [
        SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(parsed=report))]) for report in reports]
    return client


def finding(text, *ids):
    return {"text": text, "evidence_ids": list(ids)}


def investigation():
    return {
        "subject": {"siren_id": "s1", "title": "사고 s1"},
        "briefing": {"overview": [], "suspected_causes": []},
        "trace": {"evidence": [
            {"evidence_id": "siren:s1", "kind": "siren", "title": "사이렌", "text": "11월 13일 비계에서 떨어져 1명 사망"},
            {"evidence_id": "case:1", "kind": "investigation_case", "title": "재해조사", "text": "안전난간 미설치"},
        ]},
    }


class CaseSelectionTests(unittest.TestCase):
    def test_every_siren_type_has_a_decided_official_mapping(self):
        siren_types = ("감전", "깔림·뒤집힘", "끼임", "떨어짐", "맞음", "무너짐", "부딪힘", "빠짐·익사", "온열질환", "이상온도 접촉",
                       "익사", "절단·베임·찔림", "중독", "중독·질식", "질식", "폭발·파열", "화재", "화재·폭발")

        self.assertEqual(set(siren_types), set(OFFICIAL_TYPES))
        self.assertEqual(official_type("맞음"), "물체에 맞음")
        self.assertEqual(official_type("폭발·파열"), "화재·폭발·파열")
        self.assertIsNone(official_type("온열질환"))
        self.assertIsNone(official_type("모르는 유형"))

    def test_groups_order_by_count_then_deaths_and_cases_by_severity_then_recency(self):
        groups = order_cases([
            siren(1, "끼임", "작업자 2명이 숨졌다.", date(2026, 11, 10)),
            siren(2, "떨어짐", "떨어져 사망했다.", date(2026, 11, 11)),
            siren(3, "떨어짐", "떨어져 사망했다.", date(2026, 11, 13)),
            siren(4, "떨어짐", "작업자 1명이 다쳤다.", date(2026, 11, 14)),
        ])

        self.assertEqual([group["accident_type"] for group in groups], ["떨어짐", "끼임"])
        self.assertEqual([case["siren_id"] for case in groups[0]["cases"]], ["3", "2", "4"])
        self.assertEqual(groups[0]["cases"][0]["official_type"], "떨어짐")
        self.assertEqual(order_cases([]), [])


class CaseReportTests(unittest.TestCase):
    def test_statistics_evidence_carries_year_to_date_and_forecast(self):
        stats = build_statistics(dataset())
        evidence = statistics_evidence(stats, "떨어짐")

        self.assertEqual(evidence.evidence_id, STATISTICS_EVIDENCE)
        self.assertIn("2026년 1~9월 사망 45명, 전년 같은 기간 75명, 증감 -30명(-40.0%)", evidence.text)
        self.assertIn("많이 발생하는 분기: 3분기(7~9월)", evidence.text)
        self.assertIn("판정: 변화 큼", evidence.text)
        self.assertIn("많이 나는 분기에 발생", statistics_evidence(stats, "떨어짐", 8).text)
        self.assertIn("많이 나는 분기 아님", statistics_evidence(stats, "떨어짐", 11).text)
        self.assertIsNone(statistics_evidence(stats, None))
        self.assertIsNone(statistics_evidence(stats, "없는 유형"))

    def test_report_keeps_only_sentences_backed_by_cited_evidence(self):
        good = report(
            headline=[finding("비계 추락이 반복된다.", "case:1")],
            summary=[finding("11월 13일 비계에서 떨어져 1명이 사망했다.", "siren:s1")],
            causes=[finding("안전난간이 없었을 가능성이 크다.", "case:1")],
            # 근거에 없는 숫자(3명)는 검사에서 빠져야 합니다.
            impact=[finding("같은 유형 사고로 3명이 숨졌다.", "case:1")],
            checklist=[finding("비계 안전난간 설치 여부를 점검한다.", "case:1")])

        written = write_case_report(investigation(), client=client_returning(good, good), model="gpt-test")

        self.assertEqual(written["report"]["impact"], [])
        self.assertEqual(written["dropped"][0]["field"], "impact")
        self.assertEqual(sorted(written["evidence"]), ["case:1", "siren:s1"])
        self.assertEqual(written["report"]["title"], "김해 물류창고 지붕 추락")

    def test_pattern_evidence_can_be_cited_and_overrides_agent_case_text(self):
        patterns = {
            "sirens": {"period": {"start": "2025-11-18", "end": "2026-11-17"}, "accident_type": "떨어짐", "total": 129,
                       "work_keyword": "비계", "same_work": 17, "basis": "same_work", "industries": [("건설업", 17)],
                       "time_bands": [("9~12시", 9)], "months": [("2026-11", 1)],
                       "this_case": {"industry": "제조업", "industry_count": 0, "time_band": "18~24시",
                                     "time_band_count": 0, "month": "2026-11", "month_count": 1},
                       "judgments": {"repeated": True, "rare_industry": True, "rare_time_band": True}},
            "cases": {"total": 45, "work_keyword": "비계", "same_work": 18, "enough_for_factors": True,
                      "cause_factors": [("작업발판·안전난간", 20)], "prevention_factors": [("작업발판·안전난간", 20)],
                      "representative": [{"content_id": 1, "accident_date": date(2023, 9, 1), "industry_name": "건설업",
                                          "accident_summary": "이동식비계 위에서 보수 중 추락", "process": "재해발생 과정 14:00 이동",
                                          "cause_points": [{"title": "안전난간 미설치", "detail": "최상부 난간 없음"}],
                                          "measure_points": [{"title": "안전난간 설치", "detail": ""}],
                                          "business_size_text": None, "same_work": True}]},
        }
        cited = report(findings=[{**finding("최근 1년 비계 추락 17건은 모두 건설업이었다.", "pattern:sirens"),
                                  "reason": "이번 사고 업종이 패턴에서 드묾"}],
                       cases=[finding("이동식비계 보수 중 추락했고 안전난간 미설치가 원인이었다.", "case:1")])

        written = write_case_report(investigation(), patterns=patterns, client=client_returning(cited), model="gpt-test")

        self.assertEqual(written["dropped"], [])
        self.assertIn("공개 사이렌 떨어짐 사고 129건, 그중 '비계' 관련 17건", written["evidence"]["pattern:sirens"]["text"])
        self.assertIn("원인: 안전난간 미설치(최상부 난간 없음)", written["evidence"]["case:1"]["text"])
        self.assertIn("판정: '비계' 관련 사고가 반복됨, 이번 업종(제조업)은 이 패턴에서 드묾, 이번 시간대(18~24시)는 드묾",
                      written["evidence"]["pattern:sirens"]["text"])
        cases_evidence = next(item for item in pattern_evidence(patterns) if item.evidence_id == "pattern:cases")
        self.assertIn("판정: 사례가 충분해 반복 원인으로 볼 수 있음", cases_evidence.text)
        self.assertEqual(written["report"]["findings"][0]["reason"], "이번 사고 업종이 패턴에서 드묾")

    def test_type_statistics_are_attached_even_when_sentences_skip_them(self):
        stats = build_statistics(dataset())

        written = write_case_report(investigation(), stats, "떨어짐", client=client_returning(report()), model="gpt-test")

        self.assertEqual(written["statistics"]["name"], "떨어짐")
        self.assertEqual(written["statistics"]["year_to_date"]["current"], 45)
        self.assertEqual(len(written["statistics"]["quarterly"]), 19)
        self.assertIsNone(write_case_report(investigation(), stats, None, client=client_returning(report()),
                                            model="gpt-test")["statistics"])

    def test_internal_judgment_words_do_not_reach_the_report(self):
        leaked = report(findings=[{**finding("비계 사고 판정은 반복이다.", "case:1"), "reason": "반복 여부"}])

        written = write_case_report(investigation(), client=client_returning(leaked, leaked), model="gpt-test")

        self.assertEqual(written["report"]["findings"], [])
        self.assertIn("판정", written["dropped"][0]["reason"])

    def test_headline_that_repeats_the_summary_is_rewritten_or_dropped(self):
        summary_like = report(headline=[finding("11월 13일 비계에서 작업자가 사망했다.", "siren:s1")])

        written = write_case_report(investigation(), client=client_returning(summary_like, summary_like),
                                    model="gpt-test")

        self.assertEqual(written["report"]["headline"], [])
        self.assertIn("헤드라인이 사고 개요", written["dropped"][0]["reason"])

    def test_headline_mode_follows_pattern_strength(self):
        weak = {"sirens": {"judgments": {"repeated": False, "rare_industry": False, "rare_time_band": False}},
                "cases": {"enough_for_factors": False}}
        strong = {"sirens": {"judgments": {"repeated": False, "rare_industry": True, "rare_time_band": False}},
                  "cases": {"enough_for_factors": False}}

        self.assertTrue(weak_pattern(weak))
        self.assertFalse(weak_pattern(strong))
        self.assertTrue(weak_pattern(None))
        self.assertEqual(write_case_report(investigation(), client=client_returning(report()),
                                           model="gpt-test")["headline_mode"], "risk")

    def test_title_with_numbers_is_blanked(self):
        written = write_case_report(investigation(), client=client_returning(report(title="11월 13일 김해 추락")),
                                    model="gpt-test")

        self.assertEqual(written["report"]["title"], "")


def report(**sections):
    base = {"title": "김해 물류창고 지붕 추락", "headline": [], "summary": [], "findings": [], "causes": [], "cases": [],
            "prevention": [], "impact": [], "checklist": [], "gaps": []}
    return AgentCaseReport.model_validate({**base, **sections})


if __name__ == "__main__":
    unittest.main()
