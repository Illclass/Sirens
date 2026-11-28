import unittest
from datetime import date, datetime
from types import SimpleNamespace
from unittest.mock import MagicMock
from zoneinfo import ZoneInfo

from app.db.news.verdicts import matching_accidents
from app.news.verdicts import (
    Defendant, VerdictAccident, VerdictExtraction, candidate_title, extract_verdict, known_case_in_title, same_case,
    verdict_summary,
)
from app.reports.evidence import VERDICT_FEED, _assign, _match_routes, load_routing


BODY = ("전주지법 군산지원은 24일 중대재해처벌법 위반 혐의로 기소된 세아베스틸 전 대표이사에게 징역 2년에 집행유예 3년을, "
        "법인에 벌금 2억5000만원을 선고했다. 2022년 5월 군산공장에서 노동자 1명이 숨지는 등 노동자 5명이 숨졌다.")
ARTICLE = {"title": "세아베스틸 전 대표 집행유예", "body_text": BODY,
           "published_at": datetime(2026, 11, 24, 15, tzinfo=ZoneInfo("Asia/Seoul"))}


def client_returning(extraction):
    client = MagicMock()
    client.chat.completions.parse.return_value = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(parsed=extraction))])
    return client


def extraction(**changes):
    values = dict(article_scope="disposition", stage="1심", company="세아베스틸", decision_date=date(2026, 11, 24),
                  court="전주지법 군산지원", charges=["중대재해처벌법", "근로기준법"],
                  defendants=[Defendant(role="전 대표이사", outcome="징역 2년에 집행유예 3년"),
                              Defendant(role="법인", outcome="벌금 2억5000만원")],
                  accidents=[VerdictAccident(accident_month="2022-05", province="전북", municipality="군산", kind="부딪힘")],
                  evidence="전 대표이사에게 징역 2년에 집행유예 3년을, 법인에 벌금 2억5000만원을 선고했다.")
    return VerdictExtraction(**{**values, **changes})


class VerdictExtractionTests(unittest.TestCase):
    def test_disposition_is_checked_against_the_body(self):
        verdict = extract_verdict(ARTICLE, client=client_returning(extraction()))

        self.assertEqual(verdict.charges, ["중대재해처벌법"])  # 본문에 없는 혐의는 버립니다.
        self.assertEqual(verdict_summary(verdict),
                         "세아베스틸 1심(전주지법 군산지원): 전 대표이사 징역 2년에 집행유예 3년, 법인 벌금 2억5000만원")

    def test_reactions_schedules_and_unsupported_quotes_are_dropped(self):
        for changes in ({"article_scope": "reaction"},
                        {"evidence": "본문에 없는 문장으로 처분을 지어냈다고 가정한 대목이다."},
                        {"defendants": [Defendant(role="회장", outcome="항소심 진행 예정")]}):
            with self.subTest(changes=changes):
                self.assertIsNone(extract_verdict(ARTICLE, client=client_returning(extraction(**changes))))

    def test_same_case_tolerates_missing_or_nearby_dates_and_titles_skip_known_cases(self):
        case = ("세아베스틸", "1심", date(2026, 11, 24))

        self.assertTrue(same_case(case, ("세아 베스틸", "1심", None)))
        self.assertTrue(same_case(case, ("세아베스틸", "1심", date(2026, 11, 26))))
        self.assertFalse(same_case(case, ("세아베스틸", "기소", date(2026, 11, 23))))
        self.assertTrue(known_case_in_title("'노동자 5명 사망' 세아베스틸 전 대표 1심 집행유예", date(2026, 11, 25), [case]))
        self.assertFalse(known_case_in_title("세아베스틸 전 대표 추가 기소", date(2026, 11, 25), [case]))
        self.assertTrue(candidate_title("세아베스틸 전 대표 집행유예", "노동자 5명 사망"))
        self.assertFalse(candidate_title("세아베스틸 3분기 실적 발표"))


class VerdictMatchingTests(unittest.TestCase):
    def connection(self, sirens, news):
        connection = MagicMock()
        connection.execute.side_effect = lambda sql, params: SimpleNamespace(
            fetchall=lambda: sirens if "public.sirens" in sql else news)
        return connection

    def test_day_matches_link_sirens_and_news_but_month_matches_need_one_candidate(self):
        day = VerdictAccident(accident_date=date(2024, 6, 25), province="서울", municipality="강서구", kind="떨어짐")
        sirens = [(733, "서울 강서구", "떨어짐"), (734, "서울 강남구", "떨어짐")]
        news = [(900, "서울", "강서구", "떨어짐")]

        self.assertEqual(matching_accidents(self.connection(sirens, news), day), [733, 900])

        month = day.model_copy(update={"accident_date": None, "accident_month": "2024-06"})
        self.assertEqual(matching_accidents(self.connection(sirens, news), month), [])
        self.assertEqual(matching_accidents(self.connection(sirens, []), month), [733])
        self.assertEqual(matching_accidents(self.connection(sirens, []), month.model_copy(update={"kind": None})), [])


class VerdictRoutingTests(unittest.TestCase):
    def test_court_decisions_go_to_m1_and_m2_but_early_stages_are_m1_references(self):
        rules = load_routing()["rules"]

        for stage, expected in (("1심", {"M1": "primary", "M2": "references"}), ("송치", {"M1": "references"})):
            with self.subTest(stage=stage):
                codes, matches = _match_routes({"feed": VERDICT_FEED, "verdict_news": {"stage": stage}}, rules)
                reports = {domain: {"primary": [], "references": [], "review": []} for domain in ("M1", "M2", "M5")}
                _assign(reports, "document:1", rules, codes, matches)

                placed = {domain: group for domain, report in reports.items() for group, items in report.items() if items}
                self.assertEqual(placed, expected)


if __name__ == "__main__":
    unittest.main()
