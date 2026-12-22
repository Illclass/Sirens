"""에이전트 브리핑 사고 보고서의 대상 고르기·유형 연결·보고서 작성(근거 검사)을 확인합니다."""
import unittest
from datetime import date
from types import SimpleNamespace
from unittest.mock import MagicMock

from app.reports.agent.cases import OFFICIAL_TYPES, official_type, order_cases
from app.reports.agent.generation import (AgentCaseReport, HeadlineOnly, _judgment_check, insight_angles, statistics_evidence,
                                          write_case_report)
from tests.unit.test_agent_statistics import cumulative, dataset
from app.reports.agent.patterns import pattern_evidence, weak_pattern
from app.reports.agent.statistics import build_statistics, type_section


def siren(siren_id, kind, description, day):
    return {"siren_id": siren_id, "title": f"사고 {siren_id}", "accident_type": kind, "accident_date": day,
            "description": description}


def client_returning(*reports, fallback_headline=()):
    """주어진 보고서를 차례로 돌려주고, 그 뒤의 헤드라인 대체 작성 요청에는 fallback_headline을 돌려줍니다."""

    queue = list(reports)

    def parse(**options):
        parsed = (queue.pop(0) if queue
                  else HeadlineOnly.model_validate({"headline": list(fallback_headline), "gaps": []}))
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(parsed=parsed))])

    client = MagicMock()
    client.chat.completions.parse.side_effect = parse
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
            siren(1, "끼임", "작업자 2명이 숨졌습니다.", date(2026, 11, 10)),
            siren(2, "떨어짐", "떨어져 사망했습니다.", date(2026, 11, 11)),
            siren(3, "떨어짐", "떨어져 사망했습니다.", date(2026, 11, 13)),
            siren(4, "떨어짐", "작업자 1명이 다쳤습니다.", date(2026, 11, 14)),
        ])

        self.assertEqual([group["accident_type"] for group in groups], ["떨어짐", "끼임"])
        self.assertEqual([case["siren_id"] for case in groups[0]["cases"]], ["3", "2", "4"])
        self.assertEqual(groups[0]["cases"][0]["official_type"], "떨어짐")
        self.assertEqual(order_cases([]), [])


class CaseReportTests(unittest.TestCase):
    def test_rejected_summary_uses_current_siren_text_and_keeps_its_evidence(self):
        source = investigation()
        source["trace"]["evidence"].append(
            {"evidence_id": "news:1", "kind": "news", "title": "보도", "text": "비계에서 떨어졌습니다."}
        )
        rejected = report(summary=[finding("11월 13일 비계에서 떨어졌습니다.", "news:1")])
        client = client_returning(rejected, rejected, fallback_headline=[finding("비계 작업 — 난간 점검", "case:1")])

        result = write_case_report(source, client=client, model="gpt-test")

        self.assertEqual(result["report"]["summary"],
                         [finding(source["trace"]["evidence"][0]["text"], "siren:s1")])
        self.assertIn("siren:s1", result["evidence"])
        self.assertTrue(any(item["field"] == "summary" for item in result["dropped"]))

    def test_type_section_writes_weight_industry_and_remaining_year(self):
        stats = build_statistics(dataset())

        section = type_section(stats, "떨어짐", "제조업", date(2026, 11, 18))

        # 떨어짐 45명 / 전체 120명 = 38%, 유형 중 1위. 제조업 행은 데이터에 없어 업종 문장은 생략됩니다.
        self.assertEqual(section["lines"][0], "떨어짐 사고사망은 2026년 1~9월 45명으로 전체 120명의 38%이며, 사고 유형 중 가장 많습니다.")
        self.assertEqual((section["scope"], section["scope_label"]), ("manufacturing", "제조업"))
        self.assertIn("올해 남은 10~12월에", section["lines"][-1])
        self.assertIn("지금(10~12월)은 예년 연간 사망의 25.0%가 발생한 시기입니다.", section["lines"][-1])
        self.assertEqual(len(section["chart"]["all"]), 19)
        self.assertIsNone(type_section(stats, None))
        self.assertIsNone(type_section(stats, "없는 유형"))

    def test_type_section_omits_share_and_rank_when_total_is_zero(self):
        years = {2025: [0, 0, 0, 0], 2026: [0, 0, 0]}
        rows = cumulative("전체", years, total=True) + cumulative("산소결핍", years)

        section = type_section(build_statistics(rows), "산소결핍", as_of=date(2026, 11, 18))

        self.assertEqual(section["lines"][0], "산소결핍 사고사망은 2026년 1~9월 0명입니다.")
        self.assertTrue(section["chart"]["all"])

    def test_type_section_compares_the_accident_industry(self):
        rows = dataset() + cumulative("떨어짐", {2025: [5, 5, 5, 5], 2026: [3, 3, 4]}, scope="construction")

        section = type_section(build_statistics(rows), "떨어짐", "건설업", date(2026, 11, 18))

        self.assertIn("건설업의 떨어짐 사고사망은 10명으로 전년 같은 기간 15명보다 5명(-33.3%) 줄었습니다.", section["lines"])

    def test_type_section_skips_the_industry_line_when_industry_is_unknown(self):
        rows = dataset() + cumulative("떨어짐", {2025: [5, 5, 5, 5], 2026: [3, 3, 4]}, scope="other")
        stats = build_statistics(rows)

        for industry in (None, "", "업종 미상", "분류불능"):
            section = type_section(stats, "떨어짐", industry, date(2026, 11, 18))
            self.assertEqual((section["scope"], section["scope_label"], section["chart"]["scope"]), (None, None, []))
            self.assertFalse(any("업종의" in line for line in section["lines"]))

        self.assertEqual(type_section(stats, "떨어짐", "도소매업", date(2026, 11, 18))["scope"], "other")

    def test_judgment_check_blocks_past_case_places_advice_findings_and_judgment_phrases(self):
        evidence = {
            "case:1": SimpleNamespace(kind="investigation_case", title="재해조사보고서(2022. 3. 2. 건설업)",
                                      text="경기도 고양시 소재 근생시설 신축공사 현장에서 비계 해체 중 추락"),
            "case:2": SimpleNamespace(kind="investigation_case", title="재해조사보고서(2021. 5. 1. 건설업)",
                                      text="서울특별시 소재 현장에서 비계 해체 중 추락"),
            "siren:s1": SimpleNamespace(kind="siren", title="KOSHA 중대재해 사이렌 · 사고 개요",
                                        text="서울 마포구 아파트 현장에서 비계 해체 중 추락"),
            "siren:s2": SimpleNamespace(kind="siren", title="공개 사이렌", text="경남 김해시 공장 지붕 채광창 추락"),
        }
        trace = SimpleNamespace(evidence=evidence)

        def reason(field, text):
            return _judgment_check(field, SimpleNamespace(text=text, evidence_ids=[]), trace)

        # 재해조사 사례(과거) 지역만 막고, 최근 사고를 이어 말하는 헤드라인은 허용합니다.
        self.assertIn("고양", reason("headline", "고양 비계 해체 추락에 이어 마포서도 같은 작업 중 추락"))
        for headline in ("지붕 채광창을 밟고 떨어진 사고가 김해에서도 발생", "비계 해체 중 추락이 마포에서도 발생",
                         "서울 비계 해체 중 추락"):
            self.assertIsNone(reason("headline", headline))
        self.assertIn("당부", reason("findings", "사다리 사고는 11건입니다. 작업발판 확보를 점검해야 합니다."))
        self.assertIn("당부", reason("findings", "보호구 요인은 28건입니다. 안전대 체결 상태가 핵심 항목입니다."))
        self.assertIsNone(reason("findings", "사다리 사고는 11건입니다. 모두 1~2m 높이의 이동식 사다리였습니다."))
        # 다른 칸의 할 일 문장은 막지 않습니다.
        self.assertIsNone(reason("checklist", "작업 전 점검표의 안전대 항목을 현장과 대조해 확인합니다."))
        self.assertIn("판정 줄", reason("findings", "비계 사고는 18건으로 반복되는 유형으로 분류됐습니다."))

    def test_report_keeps_only_sentences_backed_by_cited_evidence(self):
        good = report(
            headline=[finding("비계 추락 반복", "case:1")],
            summary=[finding("11월 13일 비계에서 떨어져 1명이 사망했습니다.", "siren:s1")],
            causes=[finding("부산 사례는 비계 단부에서 안전난간이 없어 떨어졌습니다.", "case:1")],
            # 근거에 없는 숫자(3명)는 검사에서 빠져야 합니다.
            legal=[finding("같은 유형 사고로 3명이 숨졌습니다.", "case:1")],
            checklist=[finding("비계 안전난간 설치 여부를 점검합니다.", "case:1")])

        written = write_case_report(investigation(), client=client_returning(good, good), model="gpt-test")

        self.assertEqual(written["report"]["legal"], [])
        self.assertEqual(written["dropped"][0]["field"], "legal")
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
            "cases": {"total": 45, "work_keyword": "비계", "same_work": 18, "factor_basis": "same_work", "enough_for_factors": True,
                      "cause_factors": [("작업발판·안전난간", 20)], "prevention_factors": [("작업발판·안전난간", 20)],
                      "representative": [{"content_id": 1, "accident_date": date(2023, 9, 1), "industry_name": "건설업",
                                          "accident_summary": "이동식비계 위에서 보수 중 추락", "process": "재해발생 과정 14:00 이동",
                                          "cause_points": [{"title": "안전난간 미설치", "detail": "최상부 난간 없음"}],
                                          "measure_points": [{"title": "안전난간 설치", "detail": ""}],
                                          "business_size_text": None, "same_work": True}]},
        }
        cited = report(findings=[finding("최근 1년 비계 추락 17건은 모두 건설업이었습니다.", "pattern:sirens")],
                       causes=[finding("이동식비계 보수 중 안전난간이 없어 떨어졌습니다.", "case:1")])

        written = write_case_report(investigation(), patterns=patterns, client=client_returning(cited), model="gpt-test")

        self.assertEqual(written["dropped"], [])
        self.assertIn("공개 사이렌 떨어짐 사고 129건, 그중 '비계' 관련 17건", written["evidence"]["pattern:sirens"]["text"])
        self.assertIn("원인: 안전난간 미설치(최상부 난간 없음)", written["evidence"]["case:1"]["text"])
        self.assertIn("판정: '비계' 관련 사고가 반복됨, 이번 업종(제조업)은 이 패턴에서 드묾, 이번 시간대(18~24시)는 드묾",
                      written["evidence"]["pattern:sirens"]["text"])
        cases_evidence = next(item for item in pattern_evidence(patterns) if item.evidence_id == "pattern:cases")
        self.assertIn("판정: '비계' 관련 사례가 충분해 반복 원인으로 볼 수 있음", cases_evidence.text)
        self.assertIn("원인에 나온 요인('비계' 관련 사례 18건 기준)", cases_evidence.text)

    def test_statistics_section_is_attached_by_code(self):
        stats = build_statistics(dataset())

        written = write_case_report(investigation(), stats, "떨어짐", industry="제조업", as_of=date(2026, 11, 18),
                                    client=client_returning(report()), model="gpt-test")

        self.assertEqual(written["statistics"]["name"], "떨어짐")
        self.assertTrue(written["statistics"]["lines"])

    def test_empty_advice_and_speculative_causes_are_rewritten_or_dropped(self):
        weak = report(findings=[finding("전체 통계 감소와 별개로 추락 위험을 관리해야 합니다.", "case:1")],
                      causes=[finding("난간이 없었을 가능성이 있습니다. 관리가 부족했을 가능성도 있습니다.", "case:1")])
        last_only = report(causes=[finding("부산 사례는 안전난간이 없어 떨어졌습니다. 이번 사고도 난간이 없었을 가능성이 있습니다.",
                                           "case:1")],
                           headline=[finding("옥상 추락 1건, 기타업 13건", "siren:s1")])

        written = write_case_report(investigation(), client=client_returning(weak, weak), model="gpt-test")

        self.assertEqual((written["report"]["findings"], written["report"]["causes"]), ([], []))
        reasons = " ".join(item["reason"] for item in written["dropped"])
        self.assertIn("당부 문장", reasons)
        self.assertIn("추정 표현", reasons)

        kept = write_case_report(investigation(), client=client_returning(last_only, last_only), model="gpt-test")
        self.assertEqual(len(kept["report"]["causes"]), 1)
        self.assertEqual(kept["report"]["headline"], [])
        self.assertIn("건수가 여러 개", kept["dropped"][0]["reason"])

    def test_internal_judgment_words_do_not_reach_the_report(self):
        leaked = report(findings=[finding("비계 사고 판정은 반복입니다.", "case:1")])

        written = write_case_report(investigation(), client=client_returning(leaked, leaked), model="gpt-test")

        self.assertEqual(written["report"]["findings"], [])
        self.assertIn("판정", written["dropped"][0]["reason"])

    def test_headline_that_repeats_the_summary_is_rewritten_or_dropped(self):
        summary_like = report(headline=[finding("11월 13일 비계에서 작업자가 사망했습니다.", "siren:s1")])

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

    def test_time_band_headline_is_allowed_but_clock_time_is_not(self):
        band = report(headline=[finding("비계 추락은 오전에 몰림, 이번은 11~13시", "siren:s1")])
        clock = report(headline=[finding("11시 13분 비계 추락", "siren:s1")])

        written = write_case_report(investigation(), client=client_returning(band), model="gpt-test")
        rejected = write_case_report(investigation(), client=client_returning(clock, clock), model="gpt-test")

        self.assertEqual(len(written["report"]["headline"]), 1)
        self.assertIn("사고 개요", rejected["dropped"][0]["reason"])

    def test_agent_case_excerpt_is_kept_when_pattern_case_is_added(self):
        patterns = {"sirens": {"total": 0, "judgments": {"repeated": False, "rare_industry": False, "rare_time_band": False}},
                    "cases": {"total": 1, "work_keyword": None, "same_work": 0, "enough_for_factors": False,
                              "cause_factors": [], "prevention_factors": [], "representative": [
                                  {"content_id": 1, "accident_date": date(2023, 9, 1), "industry_name": "건설업",
                                   "accident_summary": "보수 중 추락", "cause_points": [], "measure_points": [],
                                   "same_work": False}]}}
        cited = report(causes=[finding("안전난간 미설치가 원인이었습니다.", "case:1")])

        written = write_case_report(investigation(), patterns=patterns, client=client_returning(cited), model="gpt-test")

        self.assertIn("보수 중 추락", written["evidence"]["case:1"]["text"])
        self.assertIn("안전난간 미설치", written["evidence"]["case:1"]["text"])

    def test_type_section_skips_remaining_year_after_the_statistics_year(self):
        section = type_section(build_statistics(dataset()), "떨어짐", "제조업", date(2027, 1, 15))

        self.assertFalse(any("남은" in line or "지금" in line for line in section["lines"]))

    def test_severe_types_get_per_accident_line_evidence_and_headline_mode(self):
        rows = dataset() + cumulative("산소결핍", {year: [5, 5, 5, 5] for year in (2022, 2023, 2024, 2025)} | {2026: [2, 2, 2]})
        # 산소결핍은 사고 1건당 2명이 사망하도록 사고 건수를 사망자의 절반으로 둡니다.
        rows = [{**row, "accident_count": row["fatality_count"] // 2} if row["category_name"] == "산소결핍" else row
                for row in rows]
        stats = build_statistics(rows)

        section = type_section(stats, "산소결핍", "제조업", date(2026, 11, 18))
        written = write_case_report(investigation(), stats, "산소결핍", industry="제조업", as_of=date(2026, 11, 18),
                                    client=client_returning(report()), model="gpt-test")

        self.assertTrue(section["severe"])
        self.assertIn("사고 1건당 2.0명", " ".join(section["lines"]))
        self.assertEqual(written["headline_mode"], "severe")
        self.assertFalse(type_section(stats, "떨어짐", "제조업", date(2026, 11, 18))["severe"])

    def test_unknown_evidence_ids_are_stripped_when_other_evidence_remains(self):
        mixed = report(prevention=[finding("비계 단부에 안전난간을 설치합니다.", "case:1", "law:없는근거")],
                       legal=[finding("규칙 제14조는 낙하물 방지를 정합니다.", "law:없는근거")])

        written = write_case_report(investigation(), client=client_returning(mixed, mixed), model="gpt-test")

        self.assertEqual(written["report"]["prevention"][0]["evidence_ids"], ["case:1"])
        self.assertEqual(written["report"]["legal"], [])

    def test_small_sample_statements_are_not_findings(self):
        small = report(findings=[finding("굴착기 관련 사례 수가 적어 반복 요인으로 설명하기 어렵습니다.", "case:1")])

        written = write_case_report(investigation(), client=client_returning(small, small), model="gpt-test")

        self.assertEqual(written["report"]["findings"], [])
        self.assertIn("표본이 적다", written["dropped"][0]["reason"])

    def test_wrong_province_for_a_cited_district_is_rewritten_or_dropped(self):
        case_text = {"evidence_id": "case:2", "kind": "investigation_case", "title": "재해조사보고서",
                     "text": "부산 사하구 태양광발전소 지붕에서 채광창을 밟아 추락"}
        source = investigation()
        source["trace"]["evidence"].append(case_text)
        wrong = report(causes=[finding("경북 사하구 사례는 채광창을 밟아 떨어졌습니다.", "case:2")])
        right = report(causes=[finding("부산 사하구 사례는 채광창을 밟아 떨어졌습니다.", "case:2")])

        dropped = write_case_report(source, client=client_returning(wrong, wrong), model="gpt-test")
        kept = write_case_report(source, client=client_returning(right), model="gpt-test")

        self.assertEqual(dropped["report"]["causes"], [])
        self.assertIn("시도가 근거와 다릅니다", dropped["dropped"][0]["reason"])
        self.assertEqual(len(kept["report"]["causes"]), 1)

    def test_count_only_or_unlabeled_headlines_are_rejected_and_replaced(self):
        count_only = report(headline=[finding("최근 1년 채광창 사고 1건", "siren:s1")])
        unlabeled = report(headline=[finding("비계 붕괴 — 사고당 1명, 지반 점검", "siren:s1")])
        replacement = [finding("채광창 위 이동 — 덮개와 작업발판 확인", "case:1")]

        first = write_case_report(investigation(), client=client_returning(count_only, count_only,
                                                                           fallback_headline=replacement), model="gpt-test")
        second = write_case_report(investigation(), client=client_returning(unlabeled, unlabeled), model="gpt-test")

        self.assertEqual(first["report"]["headline"][0]["text"], "채광창 위 이동 — 덮개와 작업발판 확인")
        self.assertEqual(first["headline_mode"], "risk")
        self.assertIn("건수만", first["dropped"][0]["reason"])
        self.assertIn("사망을 붙여", second["dropped"][0]["reason"])

    def test_count_followed_only_by_repetition_is_replaced(self):
        repeated = report(headline=[finding("최근 1년 사고 1건으로 관련 사고가 반복됐습니다", "siren:s1")])
        replacement = [finding("채광창 위 이동 — 덮개와 작업발판 확인", "case:1")]

        written = write_case_report(
            investigation(), client=client_returning(repeated, repeated, fallback_headline=replacement), model="gpt-test"
        )

        self.assertEqual(written["report"]["headline"][0]["text"], "채광창 위 이동 — 덮개와 작업발판 확인")
        self.assertIn("건수만", written["dropped"][0]["reason"])

    def test_title_with_numbers_is_blanked(self):
        written = write_case_report(investigation(), client=client_returning(report(title="11월 13일 김해 추락")),
                                    model="gpt-test")

        self.assertEqual(written["report"]["title"], "")


class StatisticsInsightTests(unittest.TestCase):
    def section(self, shares):
        return {"name": "떨어짐", "scope_label": "제조업", "lines": ["떨어짐 사고사망은 2026년 1~9월 124명으로 전체 366명의 34%이며, 사고 유형 중 가장 많습니다."],
                "chart": {"all": [{"year": year, "quarter": 4, "fatalities": value} for year, value in ((2022, 64), (2023, 71), (2024, 64), (2025, 50))],
                          "seasonality": {"shares": shares}}}

    def test_evidence_adds_same_quarter_years_and_a_season_judgment(self):
        text = statistics_evidence(self.section([23.1, 25.0, 26.8, 25.1]), date(2026, 11, 18)).text

        self.assertIn("4분기(10~12월) 떨어짐 사고사망(최근 3개 연도): 2023년 71명, 2024년 64명, 2025년 50명", text)
        self.assertIn("판정: 특정 분기 몰림 없음", text)
        self.assertIn("판정: 3분기에 몰림", statistics_evidence(self.section([20.0, 22.0, 33.0, 25.0]), date(2026, 11, 18)).text)
        self.assertIsNone(statistics_evidence(None, date(2026, 11, 18)))
        # 이번 사고 날짜를 근거 첫 줄에 두어, 해석에 쓴 사고 달·분기 숫자가 근거에 없는 수치로 걸리지 않게 합니다.
        with_date = statistics_evidence(self.section([23.1, 25.0, 26.8, 25.1]), date(2026, 11, 18), date(2026, 11, 13)).text
        self.assertTrue(with_date.startswith("이번 사고: 2026년 11월 13일(4분기)\n"))
        self.assertTrue(statistics_evidence(self.section([23.1, 25.0, 26.8, 25.1]), date(2026, 11, 18), "2026-11-13")
                        .text.startswith("이번 사고: 2026년 11월 13일(4분기)"))

    def angled(self, scope, current, previous, total=124, shares=(23.1, 25.0, 26.8, 25.1), severe=False):
        section = self.section(list(shares))
        label = {"construction": "건설업", "manufacturing": "제조업", "other": "건설·제조 외 업종"}[scope]
        return {**section, "scope": scope, "scope_label": label, "type_total": total, "severe": severe,
                "severity": {"per_accident": 2.0}, "average": {"per_accident": 1.1},
                "change": {"current": current, "previous": previous, "change": current - previous},
                "scope_share": round(current / total * 100)}

    def test_code_picks_the_link_between_statistics_and_this_accident(self):
        def codes(section, quarter=4):
            return [angle["code"] for angle in insight_angles(section, quarter)]

        # 줄어드는 업종·몰림 없는 분기는 이을 뜻이 아닙니다('줄었지만 사고가 났다'를 막음).
        self.assertEqual(codes(self.angled("other", 21, 34)), [])
        self.assertEqual(codes(self.angled("construction", 82, 136)), ["main_industry"])
        self.assertEqual(codes(self.angled("manufacturing", 17, 20)), ["minor_industry"])
        self.assertEqual(codes(self.angled("manufacturing", 40, 30)), ["rising"])
        self.assertEqual(codes(self.angled("other", 21, 34, shares=(20.0, 22.0, 33.0, 25.0)), 3), ["peak_quarter"])
        self.assertEqual(codes(self.angled("other", 21, 34, shares=(20.0, 22.0, 33.0, 25.0)), 4), [])
        self.assertEqual(codes(self.angled("other", 21, 34, severe=True)), ["severe"])

        evidence = statistics_evidence(self.angled("construction", 82, 136), date(2026, 11, 18))
        self.assertIn("이을 뜻(1) 주된 업종: 떨어짐 사고사망 124명 중 건설업이 82명(66%)입니다.", evidence.text)
        self.assertEqual(evidence.metadata["angles"], [{"code": "main_industry", "anchor": "66%"}])
        self.assertIn("이을 뜻: 없음", statistics_evidence(self.angled("other", 21, 34), date(2026, 11, 18)).text)

    def test_insight_must_use_a_link_the_code_picked(self):
        def reason(text, angles):
            trace = SimpleNamespace(evidence={"stat:type": SimpleNamespace(title="", text="", metadata={"angles": angles})})
            return _judgment_check("statistics_insight", SimpleNamespace(text=text, evidence_ids=["stat:type"]), trace)

        made_up = "이번 사고는 감소 흐름과 별도로 해체 작업의 추락방호 조건이 주요 위험 지점임을 보여줍니다."
        self.assertIn("빈 배열", reason(made_up, []))
        self.assertIn("이을 뜻", reason(made_up, [{"code": "main_industry", "anchor": "66%"}]))
        self.assertIsNone(reason("떨어짐 사고사망 124명 중 66%가 건설업입니다. 이번 사고는 이 유형 사망이 가장 많이 나오는 업종의 비계 해체 사고입니다.",
                                 [{"code": "main_industry", "anchor": "66%"}]))

    def test_insight_must_compare_and_must_not_advise(self):
        trace = SimpleNamespace(evidence={"stat:type": SimpleNamespace(title="", text="")})

        def reason(text):
            return _judgment_check("statistics_insight", SimpleNamespace(text=text, evidence_ids=["stat:type"]), trace)

        self.assertIn("숫자만 읽는", reason("4분기에 예년 사망의 25.1%가 발생했습니다."))
        self.assertIn("당부", reason("떨어짐은 가장 많은 유형입니다. 비계 점검을 강화해야 합니다."))
        self.assertIsNone(reason("떨어짐은 올해 사고사망의 34%로 가장 많지만 제조업에서는 전년보다 27.6% 줄었습니다. "
                                 "이번 사고는 그 감소 흐름 속에 난 제조업 비계 추락이라, 비계 위험이 건설업에만 있지 않다는 점을 보여줍니다."))

    def test_insight_needs_the_official_statistics_evidence(self):
        text = "제조업의 추락 위험은 건설업보다 높습니다."
        siren_only = SimpleNamespace(text=text, evidence_ids=["siren:1"])
        # 공식 통계 근거가 없는 사고는 통계 해석을 쓰지 않고, 있는데 인용하지 않으면 다시 쓰게 합니다.
        self.assertIn("빈 배열", _judgment_check("statistics_insight", siren_only, SimpleNamespace(evidence={"siren:1": None})))
        self.assertIn("인용해", _judgment_check("statistics_insight", siren_only,
                                               SimpleNamespace(evidence={"siren:1": None, "stat:type": None})))

    def test_insight_with_only_a_statistics_fact_is_rewritten_or_left_empty(self):
        trace = SimpleNamespace(evidence={"stat:type": SimpleNamespace(title="", text="")})
        fact = SimpleNamespace(text="건설·제조 외 업종의 깔림·뒤집힘 사고사망은 2026년 1~9월 11명으로 전년 같은 기간 13명보다 2명(-15.4%) 줄었습니다.",
                               evidence_ids=["stat:type"])
        # 코드 통계 문장과 같은 사실만 있으면 다시 쓰게 하고, 끝내 뜻이 없으면 빠져 화면은 코드 문장을 보여 줍니다.
        self.assertIn("이번 사고와 잇는 문장이 없습니다", _judgment_check("statistics_insight", fact, trace))

    def test_reworded_decrease_cliches_and_sentence_headlines_are_rewritten(self):
        trace = SimpleNamespace(evidence={"stat:type": SimpleNamespace(title="", text="")})

        def insight(text):
            return _judgment_check("statistics_insight", SimpleNamespace(text=text, evidence_ids=["stat:type"]), trace)

        def headline(text):
            return _judgment_check("headline", SimpleNamespace(text=text, evidence_ids=[]), SimpleNamespace(evidence={}))

        self.assertIn("어느 사고에나", insight("이번 사고는 업종 전체의 감소가 개별 작업의 전도 위험 감소를 뜻하지 않음을 보여줍니다."))
        self.assertIn("어느 사고에나", insight("이번 사고는 감소한 건설업 떨어짐 통계 뒤에도 비계 해체에서 추락이 발생했음을 보여줍니다."))
        self.assertIn("명사형", headline("사다리 추락이 반복됐고, 이번엔 마트 진열 적재 중 발생했습니다"))
        self.assertIn("뜻이 흐린", headline("최근 1년 비계 관련 떨어짐 18건, 이번 사고도 같은 위험군"))
        self.assertIsNone(headline("비계 추락 17건은 모두 건설업, 이번 사고는 제조업"))

    def test_insight_must_say_what_the_link_means(self):
        trace = SimpleNamespace(evidence={"stat:type": SimpleNamespace(title="", text="")})

        def reason(text):
            return _judgment_check("statistics_insight", SimpleNamespace(text=text, evidence_ids=["stat:type"]), trace)

        for echo in ("제조업 떨어짐 사망은 전년보다 8명 줄었지만, 이번 사고도 제조업의 비계 작업 중 발생했습니다.",
                     "건설업 부딪힘 사망은 전년보다 7명 늘었습니다. 이번 영암 사고는 이 증가 흐름과 같은 건설업 부딪힘 유형입니다.",
                     "이번 김해 사고는 11월에 발생한 건설업 지붕 추락 사례입니다."):
            self.assertIn("다시 말하고", reason(echo))

        self.assertIn("어느 사고에나", reason("제조업 떨어짐 사망은 전년보다 8명 줄었습니다. "
                                         "이번 사고는 감소 흐름에서도 추락 위험이 남아 있음을 보여줍니다."))

        self.assertIsNone(reason("무너짐 사망은 예년 4분기에 33.4%로 평균 25%보다 8.4%p 높습니다. "
                                 "이번 사고는 건설업 무너짐이 늘어난 해에 사망이 몰리는 분기까지 겹쳐 난 사고라는 점을 보여줍니다."))


def report(**sections):
    base = {"title": "김해 물류창고 지붕 추락", "headline": [], "summary": [], "findings": [], "causes": [],
            "prevention": [], "legal": [], "statistics_insight": [], "checklist": [], "gaps": []}
    return AgentCaseReport.model_validate({**base, **sections})


if __name__ == "__main__":
    unittest.main()
