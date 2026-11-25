import unittest
from datetime import date
from unittest.mock import MagicMock, call, patch

from app.db.news.siren_search import link_articles, process_pending_news
from app.news.pipeline import search_and_verify_news


ACCIDENT = {
    "accident_date": date(2026, 11, 24), "accident_time": None, "region": "서울 마포구",
    "cause_object": "달비계", "description": "외벽 작업", "accident_type": "떨어짐",
}
NAVER_ARTICLE = {"url": "https://example.test/naver", "title": "네이버 후보"}
WEB_ARTICLE = {"url": "https://example.test/web", "title": "외부 후보", "feed": "WEB_NEWS"}
EMPTY_SEARCH = {"status": "searched", "articles": [], "queries": []}


class NewsPersistenceTests(unittest.TestCase):
    def test_unverified_articles_do_not_touch_news_tables(self):
        connection = MagicMock()

        self.assertEqual(link_articles(connection, 1, [NAVER_ARTICLE]), 0)

        connection.execute.assert_not_called()

    @patch("app.db.news.siren_search.stored_news", return_value=[])
    def test_only_verified_article_is_written_and_can_promote_a_legacy_candidate(self, _stored):
        connection = MagicMock()
        lock, document, content, insert, promote, representative = (MagicMock() for _ in range(6))
        document.fetchone.return_value = (2,)
        content.fetchone.return_value = (3,)
        insert.rowcount = 0  # The pair already exists as a legacy candidate.
        connection.execute.side_effect = [lock, document, content, insert, promote, representative]
        url = WEB_ARTICLE["url"]

        self.assertEqual(link_articles(
            connection, 1, [NAVER_ARTICLE, WEB_ARTICLE], verified={url: (True,)}, representative=url,
        ), 0)

        _, lookup, _, insert_relation, promote_candidate, set_representative = connection.execute.call_args_list
        self.assertEqual(lookup.args[1][-1], url)
        self.assertIn("'RELATED_NEWS'", insert_relation.args[0])
        self.assertEqual(insert_relation.args[1], (1, 3))
        self.assertIn("relation_type = 'RELATED_NEWS_CANDIDATE'", promote_candidate.args[0])
        self.assertEqual(promote_candidate.args[1], (1, 3))
        self.assertEqual(set_representative.args[1], (1, 3))


class NewsRetryTests(unittest.TestCase):
    def setUp(self):
        self.find = self.enterContext(patch(
            "app.news.pipeline.find_siren_news", return_value=EMPTY_SEARCH,
        ))
        self.verify = self.enterContext(patch(
            "app.news.pipeline.verify_articles", return_value=({}, set()),
        ))
        self.external = self.enterContext(patch(
            "app.news.pipeline.search_web_news", return_value=([], None),
        ))

    def test_changes_queries_immediately_and_checks_external_source_once_after_third_miss(self):
        self.find.return_value = {**EMPTY_SEARCH, "articles": [NAVER_ARTICLE]}
        self.external.return_value = ([WEB_ARTICLE], None)
        self.verify.side_effect = [({}, set()), ({WEB_ARTICLE["url"]: (True,)}, set())]
        order = MagicMock()
        order.attach_mock(self.find, "naver")
        order.attach_mock(self.external, "web")

        result = search_and_verify_news(ACCIDENT, [])

        self.assertEqual(order.mock_calls, [
            call.naver(ACCIDENT, search_attempt=1), call.naver(ACCIDENT, search_attempt=2),
            call.naver(ACCIDENT, search_attempt=3), call.web(ACCIDENT),
        ])
        self.assertEqual(self.verify.call_args_list, [
            call(ACCIDENT, [NAVER_ARTICLE]), call(ACCIDENT, [WEB_ARTICLE]),
        ])
        self.assertEqual(result["outcome"], "verified")
        self.assertEqual(result["naver_attempts"], 3)
        self.assertEqual(result["verified"], {WEB_ARTICLE["url"]: (True,)})

    def test_stops_as_soon_as_a_naver_candidate_is_verified(self):
        self.find.side_effect = [EMPTY_SEARCH, {**EMPTY_SEARCH, "articles": [NAVER_ARTICLE]}]
        self.verify.return_value = ({NAVER_ARTICLE["url"]: (True,)}, set())

        result = search_and_verify_news(ACCIDENT, [])

        self.assertEqual(result["outcome"], "verified")
        self.assertEqual(result["naver_attempts"], 2)
        self.external.assert_not_called()

    def test_previous_verified_article_skips_both_search_providers(self):
        previous = [(WEB_ARTICLE["url"], WEB_ARTICLE["title"], "RELATED_NEWS", WEB_ARTICLE["feed"])]

        result = search_and_verify_news(ACCIDENT, previous)

        self.assertEqual(set(result["verified"]), {WEB_ARTICLE["url"]})
        self.assertEqual(result["naver_attempts"], 0)
        self.find.assert_not_called()
        self.external.assert_not_called()

    def test_legacy_candidate_can_be_reverified_without_a_new_search_hit(self):
        previous = [(WEB_ARTICLE["url"], WEB_ARTICLE["title"], "RELATED_NEWS_CANDIDATE", WEB_ARTICLE["feed"])]
        self.verify.return_value = ({WEB_ARTICLE["url"]: (True,)}, set())

        result = search_and_verify_news(ACCIDENT, previous)

        self.verify.assert_called_once_with(ACCIDENT, [WEB_ARTICLE])
        self.assertEqual(result["outcome"], "verified")
        self.assertEqual(set(result["verified"]), {WEB_ARTICLE["url"]})

    def test_external_error_is_recorded_without_another_external_attempt(self):
        response = {"status": "error", "articles": [], "queries": [{"status": "error"}]}
        self.find.return_value = response
        self.external.return_value = ([], "APIConnectionError")

        result = search_and_verify_news(ACCIDENT, [])

        self.assertEqual(self.find.call_count, 3)
        self.external.assert_called_once_with(ACCIDENT)
        self.assertEqual(result["outcome"], "external_search_incomplete")
        self.assertEqual(result["errors"][-1], {"external_search": "APIConnectionError"})

    @patch.dict("os.environ", {"DATABASE_URL": "test"})
    @patch("app.db.news.siren_search.psycopg.connect")
    @patch("app.db.news.siren_search.stored_news", return_value=[])
    @patch("app.db.news.siren_search.link_articles", return_value=0)
    def test_normal_batch_processes_existing_pending_jobs_and_clears_schedule(self, link, stored, connect):
        connection = connect.return_value.__enter__.return_value
        schema, columns, jobs, job, update = (MagicMock() for _ in range(5))
        schema.fetchone.return_value = ("siren_news_search",)
        columns.fetchone.return_value = (2,)
        jobs.fetchall.return_value = [("id",)]
        job.fetchone.return_value = (1, *ACCIDENT.values())
        connection.execute.side_effect = [schema, columns, jobs, job, update]

        result = process_pending_news()

        self.assertEqual(result["status"], "success")
        self.assertEqual(result["naver_attempts"], 3)
        self.assertEqual(result["external_searched"], 1)
        self.assertEqual(result["review_exhausted"], 1)
        _, _, list_jobs, lock_job, finish = connection.execute.call_args_list
        self.assertNotIn("next_attempt_at", list_jobs.args[0])
        self.assertNotIn("next_attempt_at", lock_job.args[0])
        self.assertIn("next_attempt_at = NULL", finish.args[0])
        self.assertIn("finished_at = clock_timestamp()", finish.args[0])
        self.assertEqual(finish.args[1], (3, "no_verified_articles", 2, "id"))
