import unittest
from datetime import date
from types import SimpleNamespace
from unittest.mock import MagicMock

import psycopg
from fastapi.testclient import TestClient

from app.api.db import get_connection
from app.api.main import DOMAINS, app


PARAGRAPHS = [
    {"domain": "M5", "group": "references", "title": "참조 사고", "facts": "참조"},
    {"domain": "M5", "group": "primary", "title": "추락 사고", "facts": "지붕에서 떨어졌다."},
    {"domain": "M5", "group": "review", "title": "검토 후보", "facts": "검토"},
    {"domain": "M1", "group": "primary", "title": "예산안", "facts": "예산 확정"},
]
ROW = (7, date(2026, 11, 10), "안전보건 일일 리포트 2026-11-10", "M1 1건 · M5 2건", "M5 · 추락 사고", PARAGRAPHS)


def connection_returning(row):
    connection = MagicMock()
    connection.execute.return_value = SimpleNamespace(fetchone=lambda: row)
    return connection


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.addCleanup(app.dependency_overrides.clear)

    def use(self, connection):
        app.dependency_overrides[get_connection] = lambda: connection
        return connection

    def test_liveness_does_not_touch_the_database(self):
        response = self.client.get("/health")

        self.assertEqual((response.status_code, response.json()), (200, {"status": "ok"}))

    def test_readiness_checks_the_database_and_reports_503_when_it_is_down(self):
        connection = self.use(connection_returning((1,)))
        self.assertEqual(self.client.get("/health/db").json(), {"status": "ok"})
        connection.execute.assert_called_once_with("SELECT 1")

        def unavailable():
            raise psycopg.OperationalError("connection refused to secret-host")

        app.dependency_overrides[get_connection] = unavailable
        response = self.client.get("/health/db")

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json(), {"status": "error", "error": "OperationalError"})  # 접속 정보는 감춥니다.

    def test_daily_summary_counts_items_per_domain_without_review_candidates(self):
        connection = self.use(connection_returning(ROW))

        body = self.client.get("/reports/daily", params={"date": "2026-11-10"}).json()

        self.assertEqual(body["report_date"], "2026-11-10")
        self.assertEqual(body["domains"], {domain: {"M1": 1, "M5": 2}.get(domain, 0) for domain in DOMAINS})
        self.assertNotIn("paragraphs", body)
        self.assertEqual(connection.execute.call_args.args[1], (date(2026, 11, 10), date(2026, 11, 10)))

        self.client.get("/reports/daily")
        self.assertEqual(connection.execute.call_args.args[1], (None, None))  # 날짜가 없으면 가장 최근 리포트

    def test_domain_items_are_primary_first_and_skip_review(self):
        self.use(connection_returning(ROW))

        body = self.client.get("/reports/daily/2026-11-10/m5").json()

        self.assertEqual(body["domain"], "M5")
        self.assertEqual([item["title"] for item in body["items"]], ["추락 사고", "참조 사고"])

    def test_unknown_domain_bad_date_and_missing_report(self):
        self.use(connection_returning(None))

        self.assertEqual(self.client.get("/reports/daily/2026-11-10/M9").status_code, 404)
        self.assertEqual(self.client.get("/reports/daily/2026-13-40/M1").status_code, 422)
        self.assertEqual(self.client.get("/reports/daily", params={"date": "2026-11-10"}).status_code, 404)


if __name__ == "__main__":
    unittest.main()
