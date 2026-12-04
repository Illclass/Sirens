import hashlib
import unittest
from datetime import date, datetime
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from openai import APIConnectionError, LengthFinishReasonError

from app.news.discovery import (
    AccidentNews, DiscoveryResult, extract_accident, possible_duplicate, same_siren_accident, similar_kind,
)
from app.db.news.standalone import collect_standalone_news
from app.news.article_kinds import choose_representative, is_roundup
from app.news.siren import SEOUL
from app.news.verification import verify_articles


DAY = date(2026, 11, 24)
BODY = "24일 오전 경기 용인시 모현읍의 물류창고에서 하역하던 노동자가 지게차에 치여 숨졌다."
ARTICLE = {"title": "물류창고 지게차 사고", "body_text": BODY,
           "published_at": datetime(2026, 11, 25, 9, tzinfo=SEOUL)}


def event(**changes):
    return AccidentNews.model_validate({
        "accident_date": DAY, "province": "경기", "municipality": "용인시", "kind": "부딪힘",
        "severity": "사망", "evidence": BODY, "locality": "모현읍", **changes,
    })


def extract(candidate, article=ARTICLE, scope="single_accident"):
    client = MagicMock()
    client.chat.completions.parse.return_value = SimpleNamespace(choices=[
        SimpleNamespace(message=SimpleNamespace(parsed=DiscoveryResult(article_scope=scope, accident=candidate))),
    ])
    return extract_accident(article, client=client, since=date(2026, 11, 20), until=date(2026, 11, 25))


class AccidentDiscoveryTests(unittest.TestCase):
    def test_checks_event_date_location_mechanism_and_severity_in_the_body(self):
        self.assertEqual(extract(event()), event())

        for changes in ({"evidence": BODY + " 다른 내용"}, {"accident_date": date(2026, 11, 25)},
                        {"province": "서울"}, {"municipality": "작업"}, {"kind": "끼임"}, {"severity": "중상"}):
            with self.subTest(changes=changes):
                self.assertIsNone(extract(event(**changes)))

    def test_only_single_accident_articles_are_accepted(self):
        for scope in ("roundup", "follow_up", "other"):
            with self.subTest(scope=scope):
                self.assertIsNone(extract(event(), scope=scope))

    def test_duplicate_publisher_reports_are_combined_unless_places_are_explicitly_distinct(self):
        self.assertTrue(possible_duplicate(event(), event(locality=None)))
        self.assertFalse(possible_duplicate(event(), event(locality="백암면")))
        # 언론사마다 사고일을 하루 다르게 적는 일이 있어 ±1일은 같은 사고로 묶고, 이틀 이상은 다른 사고로 봅니다.
        self.assertTrue(possible_duplicate(event(), event(accident_date=date(2026, 11, 25))))
        self.assertFalse(possible_duplicate(event(), event(accident_date=date(2026, 11, 26))))

    def test_publisher_and_kosha_accident_types_are_compared_by_group(self):
        self.assertTrue(similar_kind("끼임", "부딪힘"))
        self.assertTrue(similar_kind("맞음", "무너짐"))
        self.assertTrue(similar_kind("질식", "중독·질식"))
        self.assertFalse(similar_kind("떨어짐", "끼임"))
        self.assertFalse(similar_kind("감전", "화재"))

    def test_news_matching_a_published_siren_is_the_same_accident(self):
        news = event(kind="끼임")

        self.assertTrue(same_siren_accident(news, date(2026, 11, 25), "경기 용인시", "부딪힘"))
        self.assertFalse(same_siren_accident(news, date(2026, 11, 26), "경기 용인시", "부딪힘"))
        self.assertFalse(same_siren_accident(news, DAY, "경기 평택시", "부딪힘"))
        self.assertFalse(same_siren_accident(news, DAY, "경기 용인시", "떨어짐"))
        self.assertFalse(same_siren_accident(news, DAY, None, "끼임"))

    def test_duplicate_identity_normalizes_an_omitted_municipality_suffix(self):
        self.assertEqual(extract(event(municipality="용인")).municipality, "용인")
        self.assertTrue(possible_duplicate(event(), event(municipality="용인")))

    def test_accepts_a_reported_accident_day_without_a_time(self):
        body = BODY.replace("24일 오전", "지난 24일")
        article = {**ARTICLE, "body_text": body}

        self.assertEqual(extract(event(evidence=body), article).accident_date, DAY)

    def test_province_may_be_named_elsewhere_in_the_article_or_as_jeonnam_gwangju(self):
        # 근거 대목이 광역 이름을 빼거나 '전남광주'로 쓰고 '여수산단'처럼 시군구에 산단을 붙여도 받는다.
        cases = (
            ("2일 오후 3시쯤 전남광주 여수산단 낙포부두 석탄 사업장에서 청소하던 작업자가 석탄에 깔려 숨졌다.",
             "여수산단 사일로 사고", "전남", "여수", "깔림·뒤집힘", date(2026, 12, 2)),
            ("전날 오전 7시40분께 광명시 소하동 아파트 신축 현장에서 작업자가 4m 아래로 추락해 숨졌다.",
             "경기 광명 공사현장 추락사", "경기", "광명", "떨어짐", date(2026, 11, 27)),
        )
        for evidence, title, province, city, kind, day in cases:
            with self.subTest(city=city):
                article = {"title": title, "body_text": evidence,
                           "published_at": datetime(day.year, day.month, day.day + 1, 9, tzinfo=SEOUL)}
                candidate = event(accident_date=day, province=province, municipality=city, kind=kind,
                                  evidence=evidence, locality=None)
                client = MagicMock()
                client.chat.completions.parse.return_value = SimpleNamespace(choices=[SimpleNamespace(
                    message=SimpleNamespace(parsed=DiscoveryResult(article_scope="single_accident", accident=candidate)))])
                found = extract_accident(article, client=client, since=day, until=day)
                self.assertIsNotNone(found)
                self.assertEqual(found.municipality, city)

    def test_province_missing_from_the_whole_article_or_a_different_city_is_still_rejected(self):
        evidence = "24일 오전 모현읍의 물류창고에서 하역하던 노동자가 지게차에 치여 숨졌다. 용인 경찰이 조사 중이다."
        article = {**ARTICLE, "body_text": evidence}

        self.assertIsNone(extract(event(evidence=evidence), article))  # 제목·본문 어디에도 '경기'가 없다
        self.assertIsNone(extract(event(evidence=BODY, municipality="평택")))
        self.assertIsNone(extract(event(evidence=BODY, province="해외")))

    def test_province_named_only_outside_the_evidence_in_the_body_is_accepted(self):
        evidence = "전날 오전 7시40분께 광명시 소하동 아파트 신축 현장에서 작업자가 4m 아래로 추락해 숨졌다."
        day = date(2026, 11, 27)
        article = {"title": "아파트 공사현장 추락사", "body_text": f"{evidence} 경기 지역 소방당국이 경위를 조사하고 있다.",
                   "published_at": datetime(2026, 11, 28, 9, tzinfo=SEOUL)}
        candidate = event(accident_date=day, municipality="광명", kind="떨어짐", evidence=evidence, locality=None)
        client = MagicMock()
        client.chat.completions.parse.return_value = SimpleNamespace(choices=[SimpleNamespace(
            message=SimpleNamespace(parsed=DiscoveryResult(article_scope="single_accident", accident=candidate)))])

        self.assertIsNotNone(extract_accident(article, client=client, since=day, until=day))

    def test_city_followed_directly_by_a_particle_is_still_rejected(self):
        # '여수산단의'처럼 산단 뒤에 조사가 바로 붙으면 시군구 표기로 보지 않는다(이번에 넓힌 범위 밖).
        evidence = "2일 오후 3시쯤 전남광주 여수산단의 석탄 사업장에서 청소하던 작업자가 석탄에 깔려 숨졌다."
        day = date(2026, 12, 2)
        article = {"title": "산단 사일로 사고", "body_text": evidence, "published_at": datetime(2026, 12, 3, 9, tzinfo=SEOUL)}
        candidate = event(accident_date=day, province="전남", municipality="여수", kind="깔림·뒤집힘",
                          evidence=evidence, locality=None)
        client = MagicMock()
        client.chat.completions.parse.return_value = SimpleNamespace(choices=[SimpleNamespace(
            message=SimpleNamespace(parsed=DiscoveryResult(article_scope="single_accident", accident=candidate)))])

        self.assertIsNone(extract_accident(article, client=client, since=day, until=day))

    def test_accident_type_named_only_in_the_title_is_accepted(self):
        body = "3일 오전 전남 영암군 서호면 공사 현장에서 화물차의 전선 묶음이 굴러떨어져 작업하던 70대 노동자가 숨졌다."
        day = date(2026, 12, 3)
        candidate = event(accident_date=day, province="전남", municipality="영암군", kind="맞음",
                          evidence=body, locality="서호면")

        for title, accepted in (("영암 공사 현장서 전선묶음에 맞은 70대 숨져", True), ("영암 공사 현장 사망사고", False)):
            with self.subTest(title=title):
                article = {"title": title, "body_text": body, "published_at": datetime(2026, 12, 3, 12, tzinfo=SEOUL)}
                client = MagicMock()
                client.chat.completions.parse.return_value = SimpleNamespace(choices=[SimpleNamespace(
                    message=SimpleNamespace(parsed=DiscoveryResult(article_scope="single_accident", accident=candidate)))])
                found = extract_accident(article, client=client, since=day, until=day)
                self.assertEqual(found is not None, accepted)


@patch.dict("os.environ", {"DATABASE_URL": "postgresql://example.test/db"})
@patch("app.db.news.standalone.load_dotenv")
@patch("app.db.news.standalone.OpenAI")
@patch("app.db.news.standalone.psycopg.connect")
class StandaloneCollectionTests(unittest.TestCase):
    def collect(self, failures):
        articles = iter([{**ARTICLE, "url": "https://example.test/a"}, {**ARTICLE, "url": "https://example.test/b"}])

        with patch("app.db.news.standalone.read_candidates", return_value=articles), \
                patch("app.db.news.standalone.extract_accident", side_effect=failures):
            return collect_standalone_news([], since=date(2026, 11, 20), until=date(2026, 11, 25), max_candidates=5, limit=3)

    def test_one_filtered_article_does_not_stop_the_remaining_candidates(self, *mocks):
        result = self.collect([LengthFinishReasonError(completion=MagicMock()), None])

        self.assertEqual(result["checked_bodies"], 2)
        self.assertEqual(result["skipped"], [{"stage": "article_facts", "url": "https://example.test/a",
                                              "error": "LengthFinishReasonError"}])
        self.assertEqual(result["errors"], [])

    def test_api_failure_still_stops_the_batch(self, *mocks):
        result = self.collect([APIConnectionError(request=MagicMock()), None])

        self.assertEqual(result["checked_bodies"], 1)
        self.assertEqual(result["errors"], [{"stage": "article_facts", "error": "APIConnectionError"}])

    def test_saved_news_is_excluded_before_crawling_and_does_not_use_the_candidate_limit(self, connect, *_):
        url = "https://www.yna.co.kr/view/AKR20261025004200060"
        legacy_url = "https://www.yna.co.kr/amp/view/AKR20261025004200060"
        saved_id = hashlib.sha256(legacy_url.encode()).hexdigest()
        other = "https://example.test/new-article"
        base = {**ARTICLE, "title": "물류창고 작업자 지게차에 치여 사망"}
        known = {**base, "url": url, "published_at": datetime(2026, 11, 25, 10, tzinfo=SEOUL)}
        candidate = {**base, "url": other}
        connection = connect.return_value.__enter__.return_value
        connection.execute.return_value.fetchall.return_value = [(saved_id, legacy_url)]

        with patch("app.db.news.standalone.read_article", return_value=(None, BODY)) as fetch, \
                patch("app.db.news.standalone.extract_accident", return_value=None) as extract:
            result = collect_standalone_news(
                [known, candidate], since=DAY, until=known["published_at"].date(), max_candidates=1, limit=1,
            )

        fetch.assert_called_once_with(other)
        self.assertEqual(extract.call_args.args[0]["url"], other)
        self.assertIn(saved_id, connection.execute.call_args.args[1][1])
        self.assertEqual(result["checked_bodies"], 1)


class ArticleKindTests(unittest.TestCase):
    def test_roundups_are_told_apart_from_single_accident_reports(self):
        for title in ("11월 12일 오늘의 안전 상황", "9월 23일 오늘의 안전 상황", "광양·순천·진도서 잇단 인명 사고…2명 사망·1명 심정지"):
            with self.subTest(title=title):
                self.assertTrue(is_roundup(title))

        # 한 사고를 다룬 기사는 '(종합)' 갱신 표시나 '잇단'·경영 표현이 있어도 종합 기사가 아닙니다.
        for title in ("울산서 옥외 탱크저장소 내부 청소작업자 2명 심정지 이송(종합)", "한솔제지 잇단 사망사고",
                      "[특징주] 한솔제지, 또 근로자 사망사고로 주가하락에 투자자 원성도", "광주·전남 공장서 끼임 사고"):
            with self.subTest(title=title):
                self.assertFalse(is_roundup(title))

    def test_roundups_are_not_verified_against_a_siren(self):
        with patch("app.news.verification.read_article") as read:
            ranks, unreadable, sources = verify_articles({"accident_date": DAY}, [
                {"url": "https://news.test/roundup", "title": "11월 12일 오늘의 안전 상황"}])

        read.assert_not_called()
        self.assertEqual((ranks, unreadable, sources), ({}, set(), {}))

    def test_accident_reports_are_preferred_over_stock_articles_as_representative(self):
        verified = {"https://a.test/stock": (3, 1), "https://b.test/report": (2, 1)}
        titles = {"https://a.test/stock": "[특징주] 한솔제지, 또 근로자 사망사고로 주가하락",
                  "https://b.test/report": "장항공장서 종이롤에 끼여 협력사 직원 숨져"}

        self.assertEqual(choose_representative(verified, titles), "https://b.test/report")
        self.assertEqual(choose_representative({"https://a.test/stock": (3, 1)}, titles), "https://a.test/stock")
        self.assertIsNone(choose_representative({}, titles))
