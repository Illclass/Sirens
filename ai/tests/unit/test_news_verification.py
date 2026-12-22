import json
import unittest
from datetime import date, datetime, time
from unittest.mock import patch

from app.collectors.news.article import SEOUL, PublicHTTPSConnection, parse_article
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
        self.assertIsNotNone(match_article(YEONGAM, published.date(), body))
        self.assertIsNone(match_article(GEOJE, published.date(), body))

    def test_publisher_json_ld_provides_body_and_publication_date(self):
        data = {"@graph": [{"@type": "NewsArticle", "datePublished": "2026-11-14T11:55:00+09:00",
                            "articleBody": ROUNDUP}]}
        html = ('<script type="application/ld+json">' + json.dumps(data) + '</script>').encode()
        self.assertEqual(parse_article(html), (datetime(2026, 11, 14, 11, 55, tzinfo=SEOUL), ROUNDUP))

    def test_publication_time_uses_seoul_day_and_ignores_update_time(self):
        html = (b'<time datetime="2026-11-15T11:00:00+09:00">updated</time>'
                b'<meta property="article:published_time" content="2026-11-13T18:00:00Z">')

        self.assertEqual(parse_article(html)[0], datetime(2026, 11, 14, 3, tzinfo=SEOUL))
        self.assertIsNone(parse_article(b'<time datetime="2026-11-15">updated</time>')[0])

    def test_publisher_registration_label_provides_publication_time(self):
        html = '<ul class="info-text"><li>수정 2026-10-23 10:00</li><li>등록 2026-10-22 03:57:03</li></ul>'

        self.assertEqual(parse_article(html.encode())[0], datetime(2026, 10, 22, 3, 57, 3, tzinfo=SEOUL))

    def test_different_mechanism_wording_needs_two_distinct_matching_details(self):
        accident = dict(YEONGAM, accident_date=date(2026, 10, 14), accident_time=time(9, 38),
                        region="전북 완주군", cause_object="건조설비", accident_type="맞음",
                        description="화학 제품 제조 사업장에서 지게차로 건조설비를 설치하다 포크에 맞음")
        article = "14일 오전 9시 40분쯤 전북 완주군 화학제품 공장에서 건조기를 설치하다 지게차 포크에 끼여 숨졌다."
        published = date(2026, 10, 14)
        self.assertIsNotNone(match_article(accident, published, article))
        sparse = article.replace("화학제품 공장", "일반 사업장").replace("지게차 포크", "다른 물체")
        self.assertIsNone(match_article(accident, published, sparse))
        self.assertIsNone(match_article(accident, published, article.replace("오전 9시 40분", "오후 5시 40분")))

    def test_reported_discovery_can_be_later_than_accident_with_matching_details(self):
        accident = dict(YEONGAM, accident_date=date(2026, 9, 3), accident_time=time(11, 30),
                        region="경북 포항시", cause_object="조관기계", accident_type="끼임",
                        description="금속주조 사업장에서 조관기계 정비 중 상하부 프레임에 끼여 사망")
        article = "3일 오후 2시 18분쯤 포항 금속주조 공장에서 강관 제조용 프레임에 끼인 채 발견됐다."
        published = date(2026, 9, 4)
        self.assertIsNotNone(match_article(accident, published, article))
        self.assertIsNone(match_article(accident, published, article.replace("끼인 채 발견됐다", "끼여 숨졌다")))

    def test_last_month_uses_publication_month_even_when_day_number_matches(self):
        accident = dict(GEOJE, accident_date=date(2026, 10, 31), accident_time=time(16),
                        region="광주광산구", cause_object="압연설비", accident_type="끼임",
                        description="타이어 제조공장에서 작업 중 압연설비에 끼여 사망")
        body = "지난달 31일 오후 4시 00분께 광주 광산구 금호타이어 광주공장에서 압연설비에 끼였다."
        self.assertIsNotNone(match_article(accident, date(2026, 11, 1), body))

    def test_article_keeps_body_written_outside_paragraph_elements(self):
        html = (
            f"<div id='articleBody'><p>등록 2026.11.14 공지</p>{ROUNDUP}"
            "<br>소방 당국이 경위를 조사하고 있다.</div>"
        ).encode()
        _, body = parse_article(html)
        self.assertIsNotNone(match_article(YEONGAM, date(2026, 11, 14), body))
        self.assertIsNotNone(match_article(GEOJE, date(2026, 11, 14), body))

    def test_case_in_lead_can_use_relative_time_and_ignore_later_statistics(self):
        accident = dict(GEOJE, accident_date=date(2026, 8, 26), accident_time=time(14, 15),
                        region="서울 서대문구", cause_object="작업대",
                        description="대학교 건물에서 달비계로 외벽 방수작업 중 떨어짐")
        text = (
            "서울 서대문구 이화여대에서 외벽 방수 작업자가 추락해 숨졌다. "
            "현장에서 달비계에 올라 작업하던 남성은 전날 오후 2시 15분께 추락했다.\n"
            "경찰은 정확한 사고 원인을 조사하고 있다.\n"
            "떨어짐은 끼임·부딪힘과 함께 3대 사망 사고로 꼽힌다."
        )
        self.assertIsNotNone(match_article(accident, date(2026, 8, 27), text))

    @patch("app.news.verification.read_article")
    def test_unreadable_article_never_counts_as_verified(self, read):
        read.side_effect = [None, (date(2026, 11, 14), ""), (date(2026, 11, 14), ROUNDUP)]
        verified, unreadable, sources = verify_articles(YEONGAM, [
            {"url": "https://example.test/unreachable"}, {"url": "https://example.test/no-body"},
            {"url": "https://example.test/matching"},
        ])
        self.assertEqual(set(verified), {"https://example.test/matching"})
        self.assertEqual(unreadable, {"https://example.test/unreachable", "https://example.test/no-body"})
        self.assertEqual(sources, {"https://example.test/matching": {
            "body_text": ROUNDUP.strip(), "original_publication": date(2026, 11, 14),
        }})

    def test_public_article_body_blocks_are_read_without_image_metadata(self):
        body = "작업자가 철판 인양 작업 중 떨어진 철판에 깔렸다. 노동 당국은 사고 경위를 조사하고 있다."
        data = {
            "props": {"pageProps": {"articleView": {"contentArrange": [
                {"type": "image", "content": "사진 설명"},
                {"type": "text", "content": body},
            ]}}},
        }
        html = (
            '<meta property="article:published_time" content="2026-08-21">'
            '<script id="__NEXT_DATA__" type="application/json">'
            + json.dumps(data, ensure_ascii=False) + "</script>"
        ).encode()

        self.assertEqual(parse_article(html), (date(2026, 8, 21), body))

    def test_mbc_public_article_body_is_read_from_the_content_section(self):
        body = "작업자가 철근을 인양하던 중 낙하한 자재에 깔렸다. 경찰은 구체적인 사고 경위를 조사하고 있다."
        html = f'<section class="news_txt_cont"><!-- 메뉴 --><p>{body}</p></section>'.encode()

        _, text = parse_article(html)

        self.assertEqual(text.strip(), body)

    @patch("app.collectors.news.article.socket.create_connection")
    @patch("app.collectors.news.article.socket.getaddrinfo")
    def test_private_address_is_never_connected(self, resolve, connect):
        resolve.return_value = [(None, None, None, None, ("127.0.0.1", 443))]
        with self.assertRaises(OSError):
            PublicHTTPSConnection("publisher.test").connect()
        connect.assert_not_called()
