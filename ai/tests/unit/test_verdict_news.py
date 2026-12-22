import unittest
from datetime import date, datetime
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from zoneinfo import ZoneInfo

from app.db.news import verdicts as verdict_store
from app.db.news.verdicts import matching_accidents
from app.news.verdicts import (
    Defendant, VerdictAccident, VerdictExtraction, candidate_title, extract_verdict, known_case_in_title, same_case,
    verdict_summary,
)
from app.reports.daily.evidence import (
    VERDICT_FEED,
    _assign,
    _company_only,
    _domain_routes,
    _match_routes,
    _read_verdict_sources,
    load_routing,
)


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

    def test_same_case_requires_nearby_dates_and_preserves_different_stages(self):
        case = ("세아베스틸", "1심", date(2026, 11, 24))

        self.assertFalse(same_case(case, ("세아 베스틸", "1심", None)))
        self.assertTrue(same_case(case, ("세아베스틸", "1심", date(2026, 11, 26))))
        self.assertFalse(same_case(case, ("세아베스틸", "기소", date(2026, 11, 23))))
        self.assertTrue(known_case_in_title("'노동자 5명 사망' 세아베스틸 전 대표 1심 집행유예", date(2026, 11, 25), [case]))
        self.assertFalse(known_case_in_title("세아베스틸 전 대표 추가 기소", date(2026, 11, 25), [case]))
        self.assertTrue(candidate_title("세아베스틸 전 대표 집행유예", "노동자 5명 사망"))
        self.assertFalse(candidate_title("세아베스틸 3분기 실적 발표"))
        self.assertFalse(known_case_in_title("세아베스틸 1심 뒤집은 항소심 선고", date(2026, 11, 25), [case]))
        self.assertFalse(known_case_in_title("세아베스틸 1심 선고", date(2027, 11, 25), [case]))
        self.assertFalse(known_case_in_title("세아베스틸 1심 선고", date(2027, 11, 25), [(case[0], case[1], None)]))
        self.assertFalse(known_case_in_title(None, date(2026, 11, 25), [case]))

    def test_old_or_future_dispositions_are_not_current_news(self):
        for day in (date(2026, 10, 1), date(2026, 12, 1)):
            with self.subTest(day=day):
                self.assertIsNone(extract_verdict(ARTICLE, client=client_returning(extraction(decision_date=day))))

        self.assertIsNotNone(extract_verdict(ARTICLE, client=client_returning(extraction(decision_date=None))))

    def test_collection_stops_model_calls_when_save_limit_is_met(self):
        verdict = extract_verdict(ARTICLE, client=client_returning(extraction()))
        candidates = [{**ARTICLE, "url": "https://example.test/a"},
                      {**ARTICLE, "url": "https://example.test/b", "title": "다른 회사의 판결"}]

        with patch.dict("os.environ", {"DATABASE_URL": "postgresql://example.test/db"}), \
                patch.object(verdict_store.psycopg, "connect"), patch.object(verdict_store, "OpenAI"), \
                patch.object(verdict_store, "known_cases", return_value=[]), \
                patch.object(verdict_store, "read_verdict_candidates", return_value=iter(candidates)), \
                patch.object(verdict_store, "extract_verdict", return_value=verdict) as extract, \
                patch.object(verdict_store, "store_verdict", return_value=10), \
                patch.object(verdict_store, "link_verdicts", return_value={}):
            result = verdict_store.collect_verdict_news(candidates, limit=1)

        self.assertEqual(len(result["saved"]), 1)
        extract.assert_called_once()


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


def rules_domains(rules):
    return sorted({domain for rule in rules.values() for domain in (rule["primary"], *rule["references"])})


class VerdictRoutingTests(unittest.TestCase):
    def test_linked_accidents_without_date_or_region_do_not_write_none(self):
        cursor = MagicMock()
        cursor.fetchall.return_value = [{
            "summary": "세아베스틸 1심", "verdict_news": {"evidence": "법원은 징역 1년을 선고했다."},
            "verdict_accidents": [
                {"kind": "news", "accident_date": None, "region": "경기 화성시", "text": "작업자 끼임 사망"},
                {"kind": "news", "accident_date": None, "region": None, "text": "추락 사고"},
                {"kind": "siren", "accident_date": "2024-03-02", "region": "충북 청주시", "text": "끼임 사망"},
            ],
        }]

        body = _read_verdict_sources(cursor, date(2026, 11, 27), date(2026, 11, 27))[0]["body_text"]

        self.assertNotIn("None", body)
        self.assertIn("연결된 원래 사고: 경기 화성시 · 작업자 끼임 사망", body)
        self.assertIn("연결된 원래 사고: 추락 사고", body)
        self.assertIn("연결된 원래 사고: 2024-03-02 충북 청주시 · 끼임 사망", body)

    def test_court_decisions_go_to_m1_only_and_early_stages_stay_out_of_domain_reports(self):
        rules = load_routing()["rules"]

        for stage, expected in (("1심", {"M1": "primary"}), ("송치", {})):
            with self.subTest(stage=stage):
                codes, matches = _match_routes({"feed": VERDICT_FEED, "verdict_news": {"stage": stage}}, rules)
                reports = {domain: {"primary": [], "references": [], "review": []} for domain in ("M1", "M2", "M5")}

                if not _company_only(codes, matches, rules):
                    _assign(reports, "document:1", rules, codes, matches)

                placed = {domain: group for domain, report in reports.items() for group, items in report.items() if items}
                self.assertEqual(placed, expected)

    def test_accidents_are_company_briefing_only(self):
        rules = load_routing()["rules"]

        for feed in ("KOSHA_SIRENS", "NAVER_NEWS", "MOEL_ACCIDENT_INVESTIGATION"):
            with self.subTest(feed=feed):
                codes, matches = _match_routes({"feed": feed, "title": "추락 사망", "siren_id": "1"}, rules)
                self.assertTrue(_company_only(codes, matches, rules))

        codes, matches = _match_routes({"feed": "MOEL_LAWMAKING", "title": "위험성평가 고시 개정"}, rules)
        self.assertFalse(_company_only(codes, matches, rules))

    def test_accident_response_laws_are_common_work_and_skip_domain_reports(self):
        rules = load_routing()["rules"]

        def placed(title, details=""):
            source = {"feed": "MOEL_LAWMAKING", "title": title, "purpose": details, "major_changes": ""}
            codes, matches = _match_routes(source, rules)
            reports = {domain: {"primary": [], "references": [], "review": []} for domain in rules_domains(rules)}

            if not _company_only(codes, matches, rules):
                _assign(reports, "document:1", rules, *_domain_routes(codes, matches, rules))

            return {domain: group for domain, report in reports.items() for group, items in report.items() if items}

        # 중대재해처벌법·비상대응은 모든 담당자의 공통 업무라 전사 브리핑에만 싣습니다(판결 규칙에도 걸리지 않음).
        self.assertEqual(placed("중대재해처벌법 시행령 일부개정령안 입법예고"), {})
        self.assertEqual(placed("비상대응 매뉴얼 개정"), {})
        # 산업안전 법령 제·개정(M2)이 함께 걸리면 그 규칙으로만 배정하고, M5는 위험성평가만 받습니다.
        self.assertEqual(placed("산업안전보건법 시행규칙 일부개정령(안) 입법예고", "중대재해처벌법 경영책임자 의무"),
                         {"M2": "primary"})
        self.assertEqual(placed("사업장 위험성평가에 관한 지침 일부개정 고시"), {"M5": "primary", "M6": "references"})

if __name__ == "__main__":
    unittest.main()
