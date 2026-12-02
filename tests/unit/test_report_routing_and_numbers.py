"""분야 배정의 정부 예산 제외, M2 집계 수치 비교, 원문 대체 문장의 보도자료 부제 제거를 확인합니다."""
import unittest

from app.reports.daily.drafting import _statistics_as_quoted, _whole_sentences
from app.reports.daily.evidence import _match_routes, load_routing

RULES = load_routing()["rules"]


def routes(title):
    return _match_routes({"title": title, "feed": "MOEL_PRESS"}, RULES)[0]


class GovernmentBudgetRoutingTests(unittest.TestCase):
    def test_government_budget_news_goes_to_policy_trends_not_company_budget(self):
        self.assertEqual(routes("'산재보상 대리인 제도' 정부 예산안 확정"), ["GOV-PO"])
        self.assertEqual(routes("2027년 산업안전보건 예산 집행 지침 개정"), ["LAW-BU"])
        self.assertEqual(routes("산업안전보건관리비 계상 기준 개정안"), ["LAW-BU"])

    def test_safety_disclosure_guide_gets_a_primary_owner(self):
        # 안전보건 현황 공시는 사업주 공시 의무라 검토 힌트가 아니라 ESG·리스크관리(M1 주 담당)로 배정합니다.
        self.assertEqual(routes("「안전보건 현황 공시 가이드(안)」 행정예고"), ["ESG-RM"])


class StatisticWordingTests(unittest.TestCase):
    QUOTE = [{"quote": "산재보험 적용 대상자 중 월평균보수가 300만 원 미만인 저소득 노동자(유족)가 지원대상이다. "
                       "대리인의 보수는 사건 1건당 최대 70만 원 수준이다. 2027년 운영 예산 39억 원이 정부안으로 확정"}]

    def test_reworded_sentences_pass_when_number_qualifier_and_subject_match(self):
        for clause in ("월평균보수 300만 원 미만 저소득 노동자가 지원 대상입니다", "대리인 보수는 사건당 최대 70만 원입니다",
                       "운영 예산 39억 원이 확정됐습니다"):
            self.assertTrue(_statistics_as_quoted(clause, self.QUOTE), clause)

    def test_changed_qualifier_number_or_subject_is_rejected(self):
        for clause in ("월평균보수 300만 원 이하 노동자가 대상입니다", "대리인 보수는 평균 70만 원입니다", "예산 40억 원"):
            self.assertFalse(_statistics_as_quoted(clause, self.QUOTE), clause)
        self.assertFalse(_statistics_as_quoted("불법파견 39건이 확인됐다", [{"quote": "불법파견 등 총 39건의 노동관계법 위반이 확인됐다."}]))
        self.assertFalse(_statistics_as_quoted("위반 사업장은 3개소다", [{"quote": "점검 대상은 3개소다."}]))


class FallbackExcerptTests(unittest.TestCase):
    def test_press_release_subtitle_is_dropped_from_the_excerpt(self):
        text = ("- 2027년도 예산 39억 원 반영, 내년 3월부터 본격 시행 - 근로복지공단은 예산 39억 원이 확정됐다고 밝혔다. "
                "이번 제도는 국정과제의 일환이다.")
        self.assertTrue(_whole_sentences(text).startswith("근로복지공단은"))
        self.assertTrue(_whole_sentences("근로자 A-B 구간에서 작업 중 떨어졌다. 다음.").startswith("근로자 A-B"))


if __name__ == "__main__":
    unittest.main()
