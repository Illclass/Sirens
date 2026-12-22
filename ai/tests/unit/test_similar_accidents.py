import unittest

from app.reports.daily.similar_accidents import _matching_work


def accident(description, accident_type="질식", cause_object=None):
    return {"description": description, "accident_type": accident_type, "cause_object": cause_object, "region": "울산 울주군"}


TANK = "울주군 소재 화학물질 보관 사업장 내 화학물질 저장탱크 내부에서 화학물질 배출 작업 중 쓰러져 사망"


class MatchingWorkTests(unittest.TestCase):
    def test_confined_space_work_links_asphyxiation_cases_with_different_equipment(self):
        reactor = accident("화학물질 제조 사업장에서 반응기 내부(밀폐공간) 흡수제 교체작업 중 질식(추정)으로 사망", cause_object="반응기")

        self.assertTrue(_matching_work(accident(TANK), reactor))

    def test_confined_space_clue_needs_it_on_both_sides(self):
        outdoor = accident("야외 하역장에서 질소 가스를 흡입해 쓰러져 사망", cause_object="질소")

        self.assertFalse(_matching_work(accident(TANK), outdoor))

    def test_confined_space_clue_is_not_used_for_other_accident_types(self):
        seed = accident("공장 내부에서 작업 중 떨어져 사망", accident_type="떨어짐")
        candidate = accident("창고 내부 선반에서 떨어져 사망", accident_type="떨어짐")

        self.assertFalse(_matching_work(seed, candidate))


if __name__ == "__main__":
    unittest.main()
