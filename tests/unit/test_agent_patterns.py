"""에이전트 브리핑 데이터 패턴(공개 사이렌 반복·업종·시간대, 재해조사 반복 원인·대표 사례) 계산을 확인합니다."""
import unittest
from datetime import date, time

from app.reports.agent_patterns import case_pattern, factors, points, siren_pattern, work_keyword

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

    def test_points_and_factors_from_investigation_text(self):
        items = points(CAUSES)

        self.assertEqual([item["title"] for item in items],
                         ["작업발판 미설치", "안전대 부착설비 미설치", "작업계획서 미작성 및 작업지휘자 미지정"])
        self.assertEqual(items[0]["detail"], "추락 위험 장소에 작업발판을 설치하지 않음")
        self.assertEqual(factors(items), {"작업발판·안전난간", "안전대 부착설비", "작업계획서·작업지휘자", "중량물·인양 취급"})

    def test_siren_pattern_places_this_case_inside_or_outside_the_pattern(self):
        past = [siren(date(2026, month, 1), 10, "건설업", "비계에서 떨어짐") for month in range(1, 7)]
        past.append(siren(date(2025, 1, 1), 10, "건설업", "비계에서 떨어짐"))  # 1년 밖
        past.append(siren(date(2026, 3, 1), 10, "제조업", "사다리에서 떨어짐"))
        case = siren(date(2026, 11, 13), 18, "제조업", "비계 발판 위 자재 유도 중 떨어짐")

        pattern = siren_pattern(past, case, date(2026, 11, 18))

        self.assertEqual((pattern["total"], pattern["work_keyword"], pattern["same_work"], pattern["basis"]),
                         (7, "비계", 6, "same_work"))
        self.assertEqual(pattern["industries"], [("건설업", 6)])
        self.assertEqual(pattern["this_case"]["industry_count"], 0)
        self.assertEqual((pattern["this_case"]["time_band"], pattern["this_case"]["time_band_count"]), ("18~24시", 0))
        self.assertEqual(pattern["judgments"], {"repeated": True, "rare_industry": True, "rare_time_band": True})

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


if __name__ == "__main__":
    unittest.main()
