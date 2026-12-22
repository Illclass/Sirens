import io
import json
import unittest
from contextlib import redirect_stdout
from datetime import date, datetime
from unittest.mock import Mock, patch
from zoneinfo import ZoneInfo
from types import SimpleNamespace

import requests

from app.collectors.news.client import search_news
from app.collectors.news.collector import DISCOVERY_QUERIES, inspect_query
from app.collectors.news.web import search_web_news
from app.news.siren import article_identity, find_siren_news, legacy_article_urls
from app.openai_models import collection_chat_options
from app.news.verdicts import VERDICT_QUERIES
from scripts.news.collect import collect_recent_news, collect_recent_verdicts, main


class NewsCollectionTests(unittest.TestCase):
    def test_luna_snapshot_uses_luna_chat_options(self):
        self.assertEqual(collection_chat_options("gpt-6-luna-2026-07-01"), {"reasoning_effort": "none"})
        self.assertEqual(collection_chat_options("gpt-4.1-mini"), {"temperature": 0})

    @patch("scripts.news.collect.collect_query")
    @patch("scripts.news.collect.collect_verdict_news", return_value={"saved": [], "errors": []})
    @patch("scripts.news.collect.collect_standalone_news")
    @patch("scripts.news.collect.datetime", wraps=datetime)
    def test_regular_verdict_collection_searches_a_week_and_skips_accident_saving(self, clock, accidents, verdicts, query):
        clock.now.return_value = datetime(2026, 11, 27, 1, tzinfo=ZoneInfo("Asia/Seoul"))
        query.return_value = ({"status": "results_exhausted"}, {})

        result = collect_recent_verdicts()

        self.assertEqual([call.args[0] for call in query.call_args_list], list(VERDICT_QUERIES))
        self.assertEqual(query.call_args.kwargs["since"], datetime(2026, 11, 21, tzinfo=ZoneInfo("Asia/Seoul")))
        self.assertEqual(verdicts.call_args.kwargs, {"max_candidates": 80, "limit": 15})
        accidents.assert_not_called()
        self.assertEqual(result["status"], "success")

    @patch("scripts.news.collect.collect_query")
    @patch("scripts.news.collect.collect_standalone_news", return_value={"saved": [], "errors": []})
    @patch("scripts.news.collect.datetime", wraps=datetime)
    def test_regular_collection_saves_independent_news_for_three_kst_days(self, clock, save, query):
        timezone = ZoneInfo("Asia/Seoul")
        clock.now.return_value = datetime(2026, 11, 27, 1, tzinfo=timezone)
        query.return_value = ({"status": "results_exhausted"}, {})

        result = collect_recent_news()

        self.assertEqual([call.args[0] for call in query.call_args_list], list(DISCOVERY_QUERIES))
        self.assertEqual(query.call_args.kwargs["since"], datetime(2026, 11, 25, tzinfo=timezone))
        self.assertEqual(save.call_args.kwargs,
                         {"since": date(2026, 11, 25), "until": date(2026, 11, 27), "max_candidates": 80, "limit": 10})
        self.assertEqual(result["status"], "success")

    def test_known_publisher_amp_and_tracking_variants_share_article_identity(self):
        original = "https://www.yna.co.kr/view/AKR20261025004200060"
        amp = "https://www.yna.co.kr/amp/view/AKR20261025004200060?input=naver"
        self.assertEqual(article_identity(amp), article_identity(original))
        self.assertNotEqual(article_identity(amp), article_identity(original.replace("0042", "0099")))
        self.assertIn(original, legacy_article_urls(amp))

    @patch.dict("os.environ", {"OPENAI_API_KEY": "test-key"})
    @patch("app.collectors.news.web.OpenAI")
    def test_external_search_returns_cited_publishers_only_without_model_text(self, openai):
        citation = SimpleNamespace(type="url_citation", title="보도 제목", url="https://example.test/1")
        alert = SimpleNamespace(type="url_citation", title="사이렌 공지", url="https://portal.kosha.or.kr/1")
        text = SimpleNamespace(type="output_text", text="https://uncited.test/1",
                               annotations=[citation, alert, citation])
        create = openai.return_value.__enter__.return_value.responses.create
        create.return_value = SimpleNamespace(status="completed", output=[
            SimpleNamespace(type="web_search_call"), SimpleNamespace(type="message", content=[text]),
        ])

        articles, error = search_web_news({"accident_date": date(2026, 11, 2), "region": "경기 용인시"})

        self.assertIsNone(error)
        self.assertEqual(articles, [{"title": "보도 제목", "url": citation.url, "feed": "WEB_NEWS"}])
        self.assertFalse(create.call_args.kwargs["store"])
        self.assertEqual(create.call_args.kwargs["max_tool_calls"], 1)
        self.assertEqual(create.call_args.kwargs["model"], "gpt-6-luna")
        self.assertEqual(create.call_args.kwargs["reasoning"], {"effort": "none"})

        search_web_news({"region": "경기 용인시"}, model="gpt-6-luna-2026-07-01")
        self.assertEqual(create.call_args.kwargs["reasoning"], {"effort": "none"})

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

    @patch("scripts.news.collect.collect_standalone_news", return_value={"saved": [], "errors": []})
    @patch("scripts.news.collect.collect_query")
    def test_cli_save_respects_the_historical_kst_window_and_caps(self, collect, save):
        timezone = ZoneInfo("Asia/Seoul")
        inside = {"published_at": datetime(2026, 11, 25, 23, 59, tzinfo=timezone)}
        later = {"published_at": datetime(2026, 11, 26, tzinfo=timezone)}
        collect.return_value = ({"status": "cutoff_reached"}, {"inside": inside, "later": later})

        with redirect_stdout(io.StringIO()):
            exit_code = main(["--save", "--through", "2026-11-25", "--days", "3",
                              "--query", "작업자 끼임", "--max-candidates", "15", "--limit", "3"])

        self.assertEqual(exit_code, 0)
        self.assertEqual(collect.call_args.kwargs["since"], datetime(2026, 11, 23, tzinfo=timezone))
        self.assertEqual(list(save.call_args.args[0]), [inside])
        self.assertEqual(save.call_args.kwargs,
                         {"since": date(2026, 11, 23), "until": date(2026, 11, 25), "max_candidates": 15, "limit": 3})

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

    @patch("app.collectors.news.collector.search_news", return_value=[])
    def test_retry_adds_locality_work_alias_and_accident_date(self, search):
        accident = {
            "accident_date": date(2026, 11, 2), "region": "경기 용인시",
            "cause_object": "세라믹 판넬", "description": "이동읍에서 외벽 자재를 옮기던 중",
            "accident_type": "깔림·뒤집힘",
        }

        find_siren_news(accident, broaden=True)

        search.assert_any_call("용인 이동읍 외벽자재 깔려", top_k=100, sort="date", start=1)
        search.assert_any_call("용인 이동읍 깔려 근로자 11월 2일", top_k=100, sort="date", start=1)

    @patch("app.collectors.news.collector.search_news", return_value=[])
    def test_three_attempts_use_distinct_query_sets(self, search):
        accident = {
            "accident_date": date(2026, 11, 2), "region": "경기 용인시",
            "cause_object": "세라믹 판넬", "description": "이동읍에서 외벽 자재 운반",
            "accident_type": "깔림·뒤집힘",
        }

        rounds = [find_siren_news(accident, search_attempt=attempt) for attempt in (1, 2, 3)]
        queries = [{query["query"] for query in result["queries"]} for result in rounds]

        self.assertIn("용인 세라믹판넬 사고", queries[0])
        self.assertIn("용인 이동읍 외벽자재 깔려", queries[1])
        self.assertIn("용인 깔려 숨져 11월 2일", queries[2])
        self.assertEqual(sum(map(len, queries)), len(set.union(*queries)))
