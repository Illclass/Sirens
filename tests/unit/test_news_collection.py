import io
import json
import unittest
from contextlib import redirect_stdout
from datetime import date, datetime
from unittest.mock import Mock, patch
from zoneinfo import ZoneInfo

import requests

from app.collectors.news.client import search_news
from app.collectors.news.collector import inspect_query
from app.news.siren import find_siren_news
from scripts.news.collect import main


class NewsCollectionTests(unittest.TestCase):
    @patch.dict("os.environ", {"NAVER_CLIENT_ID": "test", "NAVER_CLIENT_SECRET": "test"})
    @patch("app.collectors.news.client.requests.get")
    def test_client_passes_page_offset_and_preserves_default(self, get):
        get.return_value.json.return_value = {"items": []}

        search_news("추락")
        self.assertEqual(get.call_args.kwargs["params"]["start"], 1)
        search_news("추락", start=101, sort="date")
        self.assertEqual(get.call_args.kwargs["params"]["start"], 101)

        get.return_value.json.return_value = {"errorMessage": "invalid"}
        with self.assertRaisesRegex(ValueError, "기사 목록"):
            search_news("추락")

    @patch("app.collectors.news.collector.search_news")
    def test_counts_recent_urls_across_pages_and_stops_at_date_boundary(self, search):
        recent = {"url": "https://example.com/1", "published_at": "Sat, 21 Nov 2026 01:00:00 +0000"}
        old = {"url": "https://example.com/2", "published_at": "Fri, 20 Nov 2026 23:59:59 +0900"}
        search.side_effect = [
            [recent] * 98 + [dict(recent, url=None), dict(recent, published_at="bad")],
            [recent, old],
        ]
        since = datetime(2026, 11, 21, tzinfo=ZoneInfo("Asia/Seoul"))

        report, urls = inspect_query("추락", since=since, max_pages=3)

        self.assertEqual([call.kwargs["start"] for call in search.call_args_list], [1, 101])
        self.assertEqual(report["status"], "cutoff_reached")
        self.assertEqual(report["in_window"], 100)
        self.assertEqual(report["missing_urls"], 1)
        self.assertEqual(report["invalid_dates"], 1)
        self.assertEqual(urls, {recent["url"]})

    @patch("app.collectors.news.collector.search_news")
    def test_cli_reports_http_failure_and_continues_to_next_query(self, search):
        search.side_effect = [
            requests.HTTPError(response=Mock(status_code=429)),
            [],
        ]
        output = io.StringIO()
        with redirect_stdout(output):
            exit_code = main(["--query", "추락", "--query", "끼임"])

        report = json.loads(output.getvalue())
        self.assertEqual(exit_code, 1)
        self.assertEqual(report["queries"][0]["http_status"], 429)
        self.assertEqual(report["queries"][1]["status"], "results_exhausted")

    @patch("app.collectors.news.collector.search_news", return_value=[])
    def test_cli_default_includes_queries_that_recovered_missing_accidents(self, search):
        with redirect_stdout(io.StringIO()):
            self.assertEqual(main([]), 0)
        for query in ("작업자 치여 숨져", "작업자 맞아 숨져", "노동자 추락"):
            search.assert_any_call(query, top_k=100, sort="date", start=1)

    @patch("app.collectors.news.collector.search_news")
    def test_siren_search_revisits_accident_date_and_deduplicates_tracking_urls(self, search):
        first = {
            "title": "울주 온산 탱크저장소 근로자 2명 심정지",
            "description": "11월 5일 저장탱크에서 작업하다 쓰러져",
            "url": "https://example.test/news?id=17&utm_source=naver",
            "published_at": "Thu, 05 Nov 2026 15:30:00 +0900",
        }
        later = dict(first, url="https://example.test/news?id=18", description="탱크 청소 중 사고",
                     published_at="Wed, 18 Nov 2026 18:00:00 +0900")
        search.return_value = [later, first, dict(first, url="https://example.test/news?id=17&ref=naver")]

        report = find_siren_news({
            "accident_date": date(2026, 11, 5), "region": "울산 울주군", "cause_object": "저장탱크",
            "description": "화학물질 저장탱크 내부 작업 중", "accident_type": "질식(추정)",
        })

        self.assertEqual(report["status"], "searched")
        self.assertEqual([row["url"] for row in report["articles"]], ["https://example.test/news?id=17"])
        search.assert_any_call("울주 저장탱크 사고", top_k=100, sort="date", start=1)

    @patch("app.collectors.news.collector.search_news")
    def test_sparse_siren_keeps_only_results_with_matching_region_and_mechanism(self, search):
        article = {
            "title": "춘천 공사 현장에서 노동자 사망",
            "description": "춘천 공사 현장에서 작업자가 추락해 숨졌다.",
            "url": "https://example.test/news/1",
            "published_at": "Fri, 13 Nov 2026 18:30:00 +0900",
        }
        search.return_value = [
            article,
            dict(article, url="https://example.test/news/2", description="춘천에서 작업자가 감전돼 숨졌다."),
        ]
        result = find_siren_news({
            "accident_date": date(2026, 11, 13), "region": "강원 춘천시", "cause_object": None,
            "description": "공사 현장에서 작업 중 추락", "accident_type": "떨어짐",
        })
        self.assertEqual([row["url"] for row in result["articles"]], [article["url"]])
