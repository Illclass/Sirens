import unittest
from datetime import date, datetime
from types import SimpleNamespace
from unittest.mock import MagicMock

from app.news.discovery import (
    AccidentNews, DiscoveryResult, extract_accident, possible_duplicate, same_siren_accident, similar_kind,
)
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
