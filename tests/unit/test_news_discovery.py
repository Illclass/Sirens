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
from app.news.siren import SEOUL


DAY = date(2026, 11, 24)
BODY = "24일 오전 경기 용인시 모현읍의 물류창고에서 하역하던 노동자가 지게차에 치여 숨졌다."
ARTICLE = {"title": "물류창고 지게차 사고", "body_text": BODY,
           "published_at": datetime(2026, 11, 25, 9, tzinfo=SEOUL)}


def event(**changes):
    return AccidentNews.model_validate({
        "accident_date": DAY, "province": "경기", "municipality": "용인시", "kind": "부딪힘",
        "severity": "사망", "evidence": BODY, "locality": "모현읍", **changes,
    })


def extract(candidate, article=ARTICLE):
    client = MagicMock()
    client.chat.completions.parse.return_value = SimpleNamespace(choices=[
        SimpleNamespace(message=SimpleNamespace(parsed=DiscoveryResult(accident=candidate))),
    ])
    return extract_accident(article, client=client, since=date(2026, 11, 20), until=date(2026, 11, 25))


class AccidentDiscoveryTests(unittest.TestCase):
    def test_checks_event_date_location_mechanism_and_severity_in_the_body(self):
        self.assertEqual(extract(event()), event())

        for changes in ({"evidence": BODY + " 다른 내용"}, {"accident_date": date(2026, 11, 25)},
                        {"province": "서울"}, {"municipality": "작업"}, {"kind": "끼임"}, {"severity": "중상"}):
            with self.subTest(changes=changes):
                self.assertIsNone(extract(event(**changes)))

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
