import unittest
from datetime import date, time
from unittest.mock import patch

from app.collectors.news.article import PublicHTTPSConnection, parse_article
from app.news.verification import match_article, verify_articles


DAY = date(2026, 11, 13)
YEONGAM = {
    "accident_date": DAY, "accident_time": time(17, 40), "region": "전남 영암군",
    "cause_object": "도로포장용 롤러", "description": "도로포장 공사 중 롤러에 깔려 사망",
    "accident_type": "부딪힘",
}
GEOJE = {
    "accident_date": DAY, "accident_time": time(18, 24), "region": "경남 거제시",
    "cause_object": None, "description": "선박 제조 사업장 비계 발판에서 작업 중 추락",
    "accident_type": "떨어짐",
}
ROUNDUP = (
    "① 11.13. 17:40경 전남 영암군 도로포장 공사 현장에서 롤러에 깔려 사망. "
    "② 11.13. 18:24경 경남 거제시 선박 제조 사업장 비계에서 작업자가 떨어져 사망."
)


class NewsVerificationTests(unittest.TestCase):
    def test_roundup_validates_each_accident_without_combining_different_passages(self):
        published = date(2026, 11, 14)
        self.assertIsNotNone(match_article(YEONGAM, published, ROUNDUP))
        self.assertIsNotNone(match_article(GEOJE, published, ROUNDUP))
        wrong_site = dict(YEONGAM, region="경남 거제시")
        self.assertIsNone(match_article(wrong_site, published, ROUNDUP))

    def test_similar_accident_on_different_day_or_at_different_time_stays_unverified(self):
        published = date(2026, 11, 14)
        self.assertIsNone(match_article(YEONGAM, published, ROUNDUP.replace("11.13.", "11.12.")))
        self.assertIsNone(match_article(YEONGAM, published, ROUNDUP.replace("17:40", "14:40")))

    def test_matching_site_time_and_fatality_do_not_override_a_different_mechanism(self):
        article = (
            "13일 오후 5시 40분께 전남 영암군 도로포장 공사 현장에서 "
            "롤러를 점검하던 노동자가 사다리에서 추락해 사망했다."
        )
        self.assertIsNone(match_article(YEONGAM, DAY, article))
        self.assertIsNone(match_article(YEONGAM, DAY, article.replace("사다리에서 추락해", "")))
        self.assertIsNotNone(match_article(YEONGAM, DAY, article.replace("사다리에서 추락해", "롤러에 깔려")))

    def test_sparse_accident_requires_same_mechanism_and_time_for_verification(self):
        accident = dict(GEOJE, region="강원 춘천시", cause_object=None, description="공사 중 추락")
        body = "13일 오후 6시 24분께 춘천 공사 현장에서 노동자가 추락해 숨졌다."
        self.assertIsNotNone(match_article(accident, DAY, body))
        self.assertIsNone(match_article(accident, DAY, body.replace("오후 6시 24분께", "오후")))
        self.assertIsNone(match_article(accident, DAY, body.replace("추락해", "감전돼")))

    def test_collapse_and_excavator_fall_can_describe_the_same_incident(self):
        accident = dict(YEONGAM, region="강원 강릉시", cause_object="굴착기", accident_type="무너짐",
                        description="석축이 무너지면서 굴착기가 계곡 아래로 굴러 사망")
        body = "13일 오후 5시 40분께 강릉에서 석축이 무너지면서 굴삭기가 계곡으로 추락했다."
        self.assertIsNotNone(match_article(accident, DAY, body))
        self.assertIsNone(match_article(accident, DAY, body.replace("굴삭기가 계곡으로", "굴삭기 작업자가 사다리에서")))

    def test_article_date_resolves_relative_day_and_related_sidebar_is_ignored(self):
        html = b'<meta property="article:published_time" content="2026-11-14T11:55:00+09:00">'
        html += (
            "<article><p>어제 오후 <b>5시 40분</b>쯤 전남 영암군의 도로포장 공사 현장에서 "
            "롤러에 깔린 작업자가 치료 중 숨졌다. 경찰은 사고 경위를 조사하고 있다.</p>"
            f"<aside>{ROUNDUP}</aside></article>"
        ).encode()
        published, body = parse_article(html)
        self.assertIsNotNone(match_article(YEONGAM, published, body))
        self.assertIsNone(match_article(GEOJE, published, body))

    @patch("app.news.verification.read_article")
    def test_unreadable_article_never_counts_as_verified(self, read):
        read.side_effect = [None, (date(2026, 11, 14), ""), (date(2026, 11, 14), ROUNDUP)]
        verified, unreadable = verify_articles(YEONGAM, [
            {"url": "https://example.test/unreachable"}, {"url": "https://example.test/no-body"},
            {"url": "https://example.test/matching"},
        ])
        self.assertEqual(set(verified), {"https://example.test/matching"})
        self.assertEqual(unreadable, {"https://example.test/unreachable", "https://example.test/no-body"})

    @patch("app.collectors.news.article.socket.create_connection")
    @patch("app.collectors.news.article.socket.getaddrinfo")
    def test_private_address_is_never_connected(self, resolve, connect):
        resolve.return_value = [(None, None, None, None, ("127.0.0.1", 443))]
        with self.assertRaises(OSError):
            PublicHTTPSConnection("publisher.test").connect()
        connect.assert_not_called()
