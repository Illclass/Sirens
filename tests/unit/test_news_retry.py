import unittest
from datetime import timedelta

from app.db.news.siren_search import review_outcome


class NewsRetryTests(unittest.TestCase):
    def test_missing_and_unreadable_articles_have_a_bounded_retry_schedule(self):
        for retry, hours in enumerate((1, 6, 24)):
            with self.subTest(retry=retry):
                self.assertEqual(review_outcome(
                    "searched", has_verified=False, unreadable=set(), review_retries=retry,
                ), ("awaiting_articles", timedelta(hours=hours)))
                self.assertEqual(review_outcome(
                    "searched", has_verified=True, unreadable={"url"}, review_retries=retry,
                ), ("awaiting_verification", timedelta(hours=hours)))

        self.assertEqual(review_outcome(
            "searched", has_verified=False, unreadable=set(), review_retries=3,
        ), ("no_verified_articles", None))
        self.assertEqual(review_outcome(
            "searched", has_verified=True, unreadable={"url"}, review_retries=3,
        ), ("verification_incomplete", None))

    def test_complete_review_and_search_error_keep_their_existing_outcomes(self):
        for search_status in ("searched", "page_limit", "error", "insufficient_details"):
            with self.subTest(search_status=search_status):
                self.assertEqual(review_outcome(
                    search_status, has_verified=True, unreadable=set(), review_retries=0,
                ), (search_status, None))
