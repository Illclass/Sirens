"""에이전트 브리핑 데이터 패턴(공개 사이렌 반복·업종·시간대, 재해조사 반복 원인·대표 사례) 계산을 확인합니다."""
import unittest
from datetime import date, time

from app.reports.agent.patterns import case_pattern, factors, pattern_evidence, points, related_types, siren_pattern, weak_pattern, work_keyword

CAUSES = """❍ 작업발판 미설치
- 추락 위험 장소에 작업발판을 설치하지 않음
❍ 안전대 부착설비 미설치
- 안전대를 걸 설비가 없음
❍ 작업계획서 미작성 및 작업지휘자 미지정
- 중량물 취급 작업계획서 미작성"""


def siren(day, hour, industry, description):
    return {"siren_id": f"{day}-{hour}", "accident_date": day, "accident_time": time(hour, 0), "industry": industry,
            "description": description, "title": ""}


class PatternTests(unittest.TestCase):
    def test_work_keyword_prefers_specific_terms(self):
        self.assertEqual(work_keyword("이동식비계 위에서 작업 중"), "이동식비계")
        self.assertEqual(work_keyword("비계 발판에서 자재 유도"), "비계")
        self.assertIsNone(work_keyword("사무실에서 넘어짐"))

    def test_specific_keywords_win_over_the_words_they_contain(self):
        self.assertEqual(work_keyword("타워크레인 해체 중"), "타워크레인")
        self.assertEqual(work_keyword("달비계 작업 중"), "달비계")
        self.assertEqual(work_keyword("크레인으로 인양 중"), "크레인")

    def test_points_accept_other_bullet_markers(self):
        text = "m 황화수소 감지경보 설비 미설치\n- 경보 설비가 없음\n1) 접지를 실시하지 않음\nㅇ 작업계획서 미작성"

        self.assertEqual([item["title"] for item in points(text)],
                         ["황화수소 감지경보 설비 미설치", "접지를 실시하지 않음", "작업계획서 미작성"])
        self.assertEqual(points(text)[0]["detail"], "경보 설비가 없음")

    def test_related_types_pool_types_with_the_same_accident_mechanism(self):
        self.assertEqual(related_types("질식"), ["질식", "중독·질식"])
        self.assertEqual(set(related_types("화재")), {"화재", "폭발·파열", "화재·폭발"})
        self.assertEqual(related_types("익사"), ["익사", "빠짐·익사"])
        self.assertEqual(related_types(None), [])

    def test_points_and_factors_from_investigation_text(self):
        items = points(CAUSES)

        self.assertEqual([item["title"] for item in items],
                         ["작업발판 미설치", "안전대 부착설비 미설치", "작업계획서 미작성 및 작업지휘자 미지정"])
        self.assertEqual(items[0]["detail"], "추락 위험 장소에 작업발판을 설치하지 않음")
        self.assertEqual(factors(items), {"작업발판·안전난간", "안전대 부착설비", "작업계획서·작업지휘자", "중량물·인양 취급"})

    def test_siren_pattern_places_this_case_inside_or_outside_the_pattern(self):
        past = [siren(date(2026, month, day), 10, "건설업", "비계에서 떨어짐") for month in range(1, 7) for day in (1, 2)]
        past.append(siren(date(2025, 1, 1), 10, "건설업", "비계에서 떨어짐"))  # 1년 밖
        past.append(siren(date(2026, 3, 1), 10, "제조업", "사다리에서 떨어짐"))
        case = siren(date(2026, 11, 13), 18, "제조업", "비계 발판 위 자재 유도 중 떨어짐")

        pattern = siren_pattern(past, case, date(2026, 11, 18))

        self.assertEqual((pattern["total"], pattern["work_keyword"], pattern["same_work"], pattern["basis"]),
                         (13, "비계", 12, "same_work"))
        self.assertEqual(pattern["industries"], [("건설업", 12)])
        self.assertEqual(pattern["this_case"]["industry_count"], 0)
        self.assertEqual((pattern["this_case"]["time_band"], pattern["this_case"]["time_band_count"]), ("18~24시", 0))
        self.assertEqual(pattern["judgments"], {"repeated": True, "rare_industry": True, "rare_time_band": True})

    def test_recent_same_work_examples_are_included_in_model_evidence(self):
        past = [siren(date(2026, 5, day), 10, "건설업", f"비계 작업 경위 {day}") for day in range(1, 6)]
        past.append(siren(date(2026, 5, 6), 10, "건설업", "사다리에서 떨어짐"))
        case = siren(date(2026, 11, 13), 18, "제조업", "비계 위 자재 유도")
        pattern = siren_pattern(past, case, date(2026, 11, 18))

        evidence, = pattern_evidence({"sirens": pattern, "cases": case_pattern([], "비계")})
        examples = [line for line in evidence.text.splitlines() if line.startswith("같은 작업 사고 경위:")]

        self.assertEqual(examples, [f"같은 작업 사고 경위: 비계 작업 경위 {day}" for day in (5, 4, 3, 2)])

    def test_headline_pattern_distinguishes_accident_mechanism_from_equipment(self):
        as_of = date(2026, 11, 18)
        cases = {"enough_for_factors": False}
        roll = siren(date(2026, 11, 10), 19, "제조업", "지게차 집게에서 이탈하여 굴러가는 용지 롤에 부딪혀 사망")
        roof = siren(date(2026, 11, 11), 12, "건설업", "지붕에서 채광창을 밟고 떨어져 사망")
        forklift_history = [siren(date(2026, 5, day), 19, "제조업", "후진하는 지게차에 부딪혀 사망")
                            for day in range(1, 6)]
        roof_history = [siren(date(2026, 5, day), 12, "건설업", "밟고 있던 채광창이 깨지며 떨어져 사망")
                        for day in range(1, 6)]

        self.assertTrue(weak_pattern({"sirens": siren_pattern(forklift_history, roll, as_of), "cases": cases}))
        self.assertFalse(weak_pattern({"sirens": siren_pattern(roof_history, roof, as_of), "cases": cases}))

    def test_missing_times_do_not_make_a_recorded_time_band_rare(self):
        day = date(2026, 5, 1)
        known = siren(day, 10, "제조업", "질식")
        unknown = {**known, "accident_time": None}
        as_of = date(2026, 11, 18)

        with_mixed_times = siren_pattern([known] * 5 + [unknown] * 95, known, as_of)
        with_no_times = siren_pattern([unknown] * 5, known, as_of)

        self.assertEqual(with_mixed_times["time_bands"], [("9~12시", 5)])
        self.assertFalse(with_mixed_times["judgments"]["rare_time_band"])
        self.assertFalse(with_no_times["judgments"]["rare_time_band"])

    def test_small_comparison_groups_are_never_called_rare(self):
        past = [siren(date(2026, 5, day), 10, "건설업", "탱크 질식") for day in (1, 2, 3)]
        case = siren(date(2026, 11, 5), 13, "제조업", "저장탱크 내부 질식")

        pattern = siren_pattern(past, case, date(2026, 11, 18))

        self.assertEqual(pattern["this_case"]["industry_count"], 0)
        self.assertEqual(pattern["judgments"], {"repeated": False, "rare_industry": False, "rare_time_band": False})

    def test_working_hour_bands_are_never_called_rare(self):
        past = [siren(date(2026, 5, day), 10, "건설업", "채광창 추락") for day in range(1, 13)]
        case = siren(date(2026, 11, 13), 12, "건설업", "채광창 밟고 추락")

        pattern = siren_pattern(past, case, date(2026, 11, 18))

        self.assertEqual(pattern["this_case"]["time_band_count"], 0)
        self.assertFalse(pattern["judgments"]["rare_time_band"])

    def test_missing_industry_is_never_called_rare(self):
        past = [siren(date(2026, 5, day), 10, "건설업", "비계에서 떨어짐") for day in range(1, 13)]
        case = {**siren(date(2026, 11, 13), 18, None, "비계 위 작업 중 떨어짐"), "industry": None}

        self.assertFalse(siren_pattern(past, case, date(2026, 11, 18))["judgments"]["rare_industry"])

    def test_case_title_has_no_stray_space_without_industry(self):
        cases = {"total": 1, "work_keyword": None, "same_work": 0, "enough_for_factors": False, "cause_factors": [],
                 "prevention_factors": [], "representative": [
                     {"content_id": 7, "accident_date": date(2023, 9, 1), "industry_name": None, "accident_summary": "개요",
                      "cause_points": [], "measure_points": [], "same_work": False}]}
        sirens = {"total": 0}

        titles = [item.title for item in pattern_evidence({"sirens": sirens, "cases": cases})]

        self.assertIn("재해조사보고서(2023. 9. 1.)", titles)

    def test_few_same_work_cases_are_not_called_repeated(self):
        past = [siren(date(2026, 5, day), 10, "건설업", "롤러 후진") for day in (1, 2, 3)]
        past += [siren(date(2026, 6, day), 10, "건설업", "트럭 후진") for day in range(1, 11)]
        case = siren(date(2026, 11, 13), 10, "건설업", "롤러 후진 중 부딪힘")

        pattern = siren_pattern(past, case, date(2026, 11, 18))

        self.assertEqual((pattern["same_work"], pattern["basis"]), (3, "type"))
        self.assertEqual(pattern["judgments"], {"repeated": False, "rare_industry": False, "rare_time_band": False})

    def test_case_pattern_counts_factors_once_per_case_and_prefers_same_work_cases(self):
        cases = [
            {"content_id": 1, "accident_date": date(2024, 1, 1), "accident_summary": "사다리 작업", "causes": CAUSES,
             "prevention_measures": "❍ 작업발판 설치\n- 발판 설치"},
            {"content_id": 2, "accident_date": date(2023, 1, 1), "accident_summary": "비계 작업",
             "causes": "❍ 안전난간 미설치\n- 난간 없음\n❍ 작업발판 불량\n- 발판 파손", "prevention_measures": ""},
        ]

        pattern = case_pattern(cases, "비계")

        self.assertEqual(dict(pattern["cause_factors"])["작업발판·안전난간"], 2)
        self.assertEqual(pattern["same_work"], 1)
        self.assertEqual(pattern["representative"][0]["content_id"], 2)
        self.assertFalse(pattern["enough_for_factors"])

    def test_case_pattern_counts_repeated_causes_only_among_same_work_cases(self):
        scaffold = [{"content_id": index, "accident_date": date(2024, 1, index), "accident_summary": "비계 해체 작업",
                     "causes": "❍ 안전대 부착설비 미설치\n- 부착설비 없음", "prevention_measures": ""} for index in range(1, 6)]
        others = [{"content_id": index, "accident_date": date(2024, 2, index), "accident_summary": "지붕 작업",
                   "causes": "❍ 안전모 미착용\n- 보호구 없음", "prevention_measures": ""} for index in range(10, 20)]

        pattern = case_pattern(scaffold + others, "비계")

        self.assertEqual((pattern["total"], pattern["same_work"], pattern["factor_basis"]), (15, 5, "same_work"))
        self.assertTrue(pattern["enough_for_factors"])
        self.assertEqual(sum(count for _, count in pattern["cause_factors"]), 5)

        few = case_pattern(scaffold[:4] + others, "비계")

        # 같은 작업 사례가 적으면 유형 전체로 세되, 반복 원인으로 판정하지 않습니다.
        self.assertEqual((few["factor_basis"], few["enough_for_factors"]), ("type", False))


if __name__ == "__main__":
    unittest.main()
