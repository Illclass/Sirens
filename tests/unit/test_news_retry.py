import json
import unittest
from datetime import date, datetime, time
from unittest.mock import MagicMock, call, patch

from app.db.news.siren_search import fill_missing_article_summaries, link_articles, process_pending_news
from app.news.pipeline import search_and_verify_news
from app.news.siren import SEOUL
from app.news.summary import ArticleSummary, summarize_article


ACCIDENT = {
    "accident_date": date(2026, 11, 24), "accident_time": None, "region": "서울 마포구",
    "cause_object": "달비계", "description": "외벽 작업", "accident_type": "떨어짐",
}
NAVER_ARTICLE = {"url": "https://example.test/naver", "title": "네이버 후보"}
WEB_ARTICLE = {"url": "https://example.test/web", "title": "외부 후보", "feed": "WEB_NEWS"}
EMPTY_SEARCH = {"status": "searched", "articles": [], "queries": []}
PUBLICATION = datetime(2026, 11, 23, 10, 30, tzinfo=SEOUL)
VERIFIED_SOURCE = {"body_text": "검증된 기사 원문", "original_publication": PUBLICATION}


class ArticleSummaryTests(unittest.TestCase):
    def test_safety_roundup_uses_the_workplace_accident_section(self):
        client = MagicMock()
        model = client.chat.completions.parse
        model.return_value.choices[0].message.parsed = ArticleSummary(summary="사업장 사고 두 건이 발생했다.")
        body = (
            " - (화재) 주택 화재\n - (사업장사고) 2건\n"
            " ① 공장 추락 사고\n ② 공사장 끼임 사고\n ■ 소방 안전 활동"
        )

        summary = summarize_article("11월 11일 오늘의 안전 상황", body, client=client)
        payload = json.loads(model.call_args.kwargs["messages"][1]["content"])
        self.assertEqual(model.call_args.kwargs["model"], "gpt-6-luna")
        self.assertEqual(model.call_args.kwargs["reasoning_effort"], "none")
        self.assertNotIn("temperature", model.call_args.kwargs)

        self.assertEqual(summary, "사업장 사고 두 건이 발생했다.")
        self.assertEqual(
            payload["article_body"], "- (사업장사고) 2건\n ① 공장 추락 사고\n ② 공사장 끼임 사고",
        )


class NewsPersistenceTests(unittest.TestCase):
    @patch("app.db.news.siren_search.summarize_article")
    @patch("app.db.news.siren_search.OpenAI")
    def test_missing_article_summaries_reuse_the_client_and_retry_failures(self, openai, summarize):
        connection = MagicMock()
        lock, lookup, update = MagicMock(), MagicMock(), MagicMock()
        lock.fetchone.return_value = (True,)
        client = openai.return_value.__enter__.return_value
        lookup.fetchall.return_value = [(1, "확인된 기사", "저장된 본문"), (2, "두 번째 기사", "재시도할 본문")]
        update.rowcount = 1
        connection.execute.side_effect = [lock, lookup, update, MagicMock(), MagicMock()]
        summarize.side_effect = ["저장된 본문의 요약", ValueError("잘못된 응답")]

        count, errors = fill_missing_article_summaries(connection)

        self.assertEqual(count, 1)
        self.assertEqual(errors, [{"stage": "article_summary", "document_id": 2, "error": "ValueError"}])
        openai.assert_called_once()
        self.assertEqual(summarize.call_args_list, [
            call("확인된 기사", "저장된 본문", client=client), call("두 번째 기사", "재시도할 본문", client=client),
        ])
        acquire, select, write, error, release = connection.execute.call_args_list
        self.assertIn("pg_try_advisory_lock", acquire.args[0])
        self.assertIn("'REPRESENTATIVE_NEWS'", select.args[0])
        self.assertIn("LIMIT", select.args[0])
        self.assertIn("nullif(btrim(summary), '') IS NULL", write.args[0])
        self.assertEqual(write.args[1], ("저장된 본문의 요약", 1, "확인된 기사", "저장된 본문"))
        self.assertIn("article_summary_failed_at", error.args[0])
        self.assertIn("pg_advisory_unlock", release.args[0])

    @patch("app.db.news.siren_search.OpenAI")
    def test_overlapping_summary_batch_skips_model_calls(self, openai):
        connection = MagicMock()
        connection.execute.return_value.fetchone.return_value = (False,)

        self.assertEqual(fill_missing_article_summaries(connection), (0, []))

        connection.execute.assert_called_once()
        openai.assert_not_called()

    def test_unverified_articles_do_not_touch_news_tables(self):
        connection = MagicMock()

        self.assertEqual(link_articles(connection, 1, [{**NAVER_ARTICLE, "body_text": "미검증 본문"}]), 0)

        connection.execute.assert_not_called()

    @patch("app.db.news.siren_search.stored_news", return_value=[])
    def test_only_verified_article_is_written_and_can_promote_a_legacy_candidate(self, _stored):
        connection = MagicMock()
        lock, document, update, content, insert, promote = (MagicMock() for _ in range(6))
        document.fetchone.return_value = (2, None)
        content.fetchone.return_value = (3,)
        insert.rowcount = 0  # 이 사고와 기사의 연결이 이미 검증 후보로 남아 있습니다.
        connection.execute.side_effect = [lock, document, update, content, insert, promote]
        url = WEB_ARTICLE["url"]
        article = {**WEB_ARTICLE, "body_text": "동일 사고로 검증된 언론사 기사 본문"}

        self.assertEqual(link_articles(
            connection, 1, [NAVER_ARTICLE, article], verified={url: (True,)}, representative=url,
        ), 0)

        _, lookup, update_body, _, insert_relation, promote_candidate = connection.execute.call_args_list
        self.assertEqual(lookup.args[1][-1], url)
        self.assertIn("nullif(btrim(body_text), '') IS NULL", update_body.args[0])
        self.assertEqual(update_body.args[1], (article["body_text"], None, None, 2, article["body_text"], None))
        self.assertIn("'REPRESENTATIVE_NEWS'", insert_relation.args[0])
        self.assertEqual(insert_relation.args[1], (1, 3))
        self.assertIn("'RELATED_NEWS_CANDIDATE'", promote_candidate.args[0])
        self.assertEqual(promote_candidate.args[1], (1, 3))

    @patch("app.db.news.siren_search.stored_news", return_value=[])
    def test_only_the_top_ranked_article_and_its_body_are_inserted(self, _stored):
        connection = MagicMock()
        lock, lookup, feed, document, link, new_content, relation, finish = (MagicMock() for _ in range(8))
        lookup.fetchone.return_value = None
        feed.fetchone.return_value = (2,)
        document.fetchone.return_value = (3,)
        link.fetchone.return_value = None
        new_content.fetchone.return_value = (4,)
        relation.rowcount = 1
        connection.execute.side_effect = [
            lock, lookup, feed, document, link, new_content, MagicMock(), MagicMock(), relation, finish,
        ]
        article = {**WEB_ARTICLE, **VERIFIED_SOURCE, "published_at": datetime(2026, 11, 24, tzinfo=SEOUL)}
        other = {**NAVER_ARTICLE, "body_text": "선택되지 않은 기사의 본문"}
        verified = {other["url"]: (False,), article["url"]: (True,)}

        self.assertEqual(link_articles(connection, 1, [other, article], verified=verified), 1)

        calls = connection.execute.call_args_list
        self.assertEqual(calls[3].args[1][2:], (
            article["url"], article["title"], article["body_text"], date(2026, 11, 23), time(10, 30),
        ))
        self.assertEqual(calls[5].args[1], (article["title"], PUBLICATION))
        self.assertEqual(calls[8].args[1], (1, 4))
        self.assertNotIn(other["body_text"], str(calls))


class NewsRetryTests(unittest.TestCase):
    def setUp(self):
        self.find = self.enterContext(patch(
            "app.news.pipeline.find_siren_news", return_value=EMPTY_SEARCH,
        ))
        self.verify = self.enterContext(patch(
            "app.news.pipeline.verify_articles", return_value=({}, set(), {}),
        ))
        self.external = self.enterContext(patch(
            "app.news.pipeline.search_web_news", return_value=([], None),
        ))

    def test_changes_queries_immediately_and_checks_external_source_once_after_third_miss(self):
        self.find.return_value = {**EMPTY_SEARCH, "articles": [NAVER_ARTICLE]}
        self.external.return_value = ([WEB_ARTICLE], None)
        sources = {WEB_ARTICLE["url"]: VERIFIED_SOURCE}
        self.verify.side_effect = [({}, set(), {}), ({WEB_ARTICLE["url"]: (True,)}, set(), sources)]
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
        self.assertEqual(result["articles"], [NAVER_ARTICLE, {**WEB_ARTICLE, **VERIFIED_SOURCE}])

    def test_stops_as_soon_as_a_naver_candidate_is_verified(self):
        self.find.side_effect = [EMPTY_SEARCH, {**EMPTY_SEARCH, "articles": [NAVER_ARTICLE]}]
        self.verify.return_value = ({NAVER_ARTICLE["url"]: (True,)}, set(), {NAVER_ARTICLE["url"]: VERIFIED_SOURCE})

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
        self.verify.return_value = ({WEB_ARTICLE["url"]: (True,)}, set(), {WEB_ARTICLE["url"]: VERIFIED_SOURCE})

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
    @patch("app.db.news.siren_search.fill_missing_article_summaries", return_value=(1, []))
    @patch("app.db.news.siren_search.find_standalone_article", return_value=None)
    @patch("app.db.news.siren_search.lock_articles")
    def test_normal_batch_processes_existing_pending_jobs_and_clears_schedule(
            self, lock, standalone, summaries, link, stored, connect):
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
        self.assertEqual(result["article_summaries"], 1)
        summaries.assert_called_once_with(connection, siren_id=None)
        _, _, list_jobs, lock_job, finish = connection.execute.call_args_list
        self.assertNotIn("next_attempt_at", list_jobs.args[0])
        self.assertNotIn("next_attempt_at", lock_job.args[0])
        self.assertIn("next_attempt_at = NULL", finish.args[0])
        self.assertIn("finished_at = clock_timestamp()", finish.args[0])
        self.assertEqual(finish.args[1], (3, "no_verified_articles", 2, "id"))
        self.assertEqual(standalone.call_count, 2)

    @patch.dict("os.environ", {"DATABASE_URL": "test"})
    @patch("app.db.news.siren_search.psycopg.connect")
    @patch("app.db.news.siren_search.stored_news", return_value=[])
    @patch("app.db.news.siren_search.find_standalone_article", return_value=123)
    @patch("app.db.news.siren_search.lock_articles")
    @patch("app.db.news.siren_search.link_representative", return_value=1)
    @patch("app.db.news.siren_search.fill_missing_article_summaries", return_value=(0, []))
    def test_pending_siren_reuses_saved_news_without_search(self, summaries, link, lock, standalone, stored, connect):
        connection = connect.return_value.__enter__.return_value
        schema, columns, jobs, job, update = (MagicMock() for _ in range(5))
        columns.fetchone.return_value = (2,)
        jobs.fetchall.return_value = [("id",)]
        job.fetchone.return_value = (1, *ACCIDENT.values())
        connection.execute.side_effect = [schema, columns, jobs, job, update]

        result = process_pending_news()

        self.assertEqual((result["verified"], result["linked"], result["naver_attempts"]), (1, 1, 0))
        link.assert_called_once_with(connection, 1, 123)
        self.find.assert_not_called()
        self.external.assert_not_called()
