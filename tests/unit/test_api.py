import json
import logging
import unittest
from datetime import date
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import psycopg
from fastapi.testclient import TestClient

from app.api.db import CONNECTION_OPTIONS, CONNECT_TIMEOUT, get_connection
from app.api.logging_config import JsonFormatter, QuietProbeFilter
from app.api.main import DOMAINS, app


def paragraph(key, domain, group, title, section="incident", **extra):
    """store.py가 적재하는 리포트 항목 블록."""

    return {"kind": "OTHER" if group == "review" else "SECTION", "evidence_id": key, "domain": domain, "group": group,
            "section": section, "title": title, "facts": f"{title} 내용", "body": f"{title} 내용", **extra}


ITEMS = [
    paragraph("siren:b", "M5", "references", "참조 사고"),
    paragraph("siren:a", "M5", "primary", "추락 사고", accident_type="떨어짐", imageContentId=10,
              analysis={"kind": "incident", "causes": ["추정: 덮개 미설치"]},
              citations=[{"source": "description", "quote": "떨어져 사망", "chunk_id": None, "page_number": None,
                          "source_url": "https://kosha.test/a"}]),
    paragraph("siren:c", "M5", "review", "검토 후보"),
    paragraph("document:9", "M1", "primary", "예산안", section="policy"),
]
# 전사(DAILY): '먼저 확인'(LEAD), 분야별 '최근 동향', 전 분야 항목.
DAILY_BLOCKS = [{"kind": "LEAD", "text": "M5 · 추락 사고"},
                {"kind": "SECTION", "title": "M5 최근 동향", "body": "떨어짐 사고가 늘었다."}, *ITEMS]
DAILY = (7, date(2026, 11, 10), "안전보건 일일 리포트 2026-11-10", "M1 1건 · M5 3건", "M5 · 추락 사고", DAILY_BLOCKS)
# 분야(CUSTOM): 그 분야의 '먼저 확인', '최근 동향', 항목만.
CUSTOM = (8, date(2026, 11, 10), "M5 위험성평가·중대재해 대응 일일 리포트 2026-11-10", "M5 3건", "추락 사고",
          [{"kind": "LEAD", "text": "추락 사고"}, {"kind": "SECTION", "title": "최근 동향", "body": "떨어짐 사고가 늘었다."},
           *[item for item in ITEMS if item["domain"] == "M5"]])


def database(daily=DAILY, custom=None):
    """report_type에 따라 DAILY·CUSTOM 행을 돌려주는 가짜 연결."""

    connection = MagicMock()

    def execute(sql, params=None):
        row = (custom if params and params[0] == "CUSTOM" else daily) if params else (1,)
        return SimpleNamespace(fetchone=lambda: row)

    connection.execute.side_effect = execute
    return connection


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.addCleanup(app.dependency_overrides.clear)

    def use(self, connection):
        app.dependency_overrides[get_connection] = lambda: connection
        return connection

    def test_liveness_does_not_touch_the_database(self):
        response = self.client.get("/ai/health")

        self.assertEqual((response.status_code, response.json()), (200, {"status": "ok"}))

    def test_readiness_checks_the_database_and_reports_503_when_it_is_down(self):
        connection = self.use(database())
        self.assertEqual(self.client.get("/ai/health/db").json(), {"status": "ok"})
        connection.execute.assert_called_once_with("SELECT 1")

        def unavailable():
            raise psycopg.OperationalError("connection refused to secret-host")

        app.dependency_overrides[get_connection] = unavailable
        response = self.client.get("/ai/health/db")

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json(), {"status": "error", "error": "OperationalError"})  # 접속 정보는 감춥니다.

    def test_connection_uses_readonly_autocommit_options(self):
        fake = MagicMock()

        with patch.dict("os.environ", {"DATABASE_URL": "postgresql://u:p@host/db"}), \
                patch("app.api.db.psycopg.connect", return_value=fake) as connect:
            generator = get_connection()
            connection = next(generator)
            self.assertIs(connection, fake.__enter__.return_value)
            with self.assertRaises(StopIteration):
                next(generator)

        connect.assert_called_once_with(
            "postgresql://u:p@host/db",
            autocommit=True,
            connect_timeout=CONNECT_TIMEOUT,
            options=CONNECTION_OPTIONS,
        )

    def test_daily_summary_counts_items_and_keeps_trends_but_not_lead_blocks(self):
        connection = self.use(database())

        body = self.client.get("/ai/reports/daily", params={"date": "2026-11-10"}).json()

        self.assertEqual(body["report_date"], "2026-11-10")
        self.assertEqual(body["domains"], {domain: {"M1": 1, "M5": 2}.get(domain, 0) for domain in DOMAINS})
        self.assertEqual(body["trends"], [{"title": "M5 최근 동향", "body": "떨어짐 사고가 늘었다."}])
        self.assertNotIn("blocks", body)
        self.assertEqual(connection.execute.call_args.args[1], ("DAILY", None, date(2026, 11, 10), date(2026, 11, 10)))

        self.client.get("/ai/reports/daily")
        self.assertEqual(connection.execute.call_args.args[1], ("DAILY", None, None, None))  # 날짜가 없으면 가장 최근

    def test_domain_report_reads_the_custom_row_with_its_own_header_and_trends(self):
        connection = self.use(database(custom=CUSTOM))

        body = self.client.get("/ai/reports/daily/2026-11-10/m5").json()

        self.assertEqual((body["report_id"], body["domain"], body["summary"]), (8, "M5", "추락 사고"))
        self.assertEqual(body["trends"], [{"title": "최근 동향", "body": "떨어짐 사고가 늘었다."}])
        self.assertEqual([item["title"] for item in body["items"]], ["추락 사고", "참조 사고"])  # 주 담당 → 참조, 검토 후보 제외
        first = body["items"][0]
        self.assertEqual((first["kind"], first["imageContentId"], first["citations"][0]["quote"]), ("SECTION", 10, "떨어져 사망"))
        self.assertEqual(first["analysis"]["causes"], ["추정: 덮개 미설치"])
        self.assertEqual(connection.execute.call_args.args[1], ("CUSTOM", "M5", date(2026, 11, 10), date(2026, 11, 10)))

    def test_domain_report_falls_back_to_the_daily_row_for_older_dates(self):
        self.use(database(custom=None))

        body = self.client.get("/ai/reports/daily/2026-11-10/M5").json()

        self.assertEqual((body["report_id"], body["title"]), (7, None))
        self.assertEqual([item["title"] for item in body["items"]], ["추락 사고", "참조 사고"])
        self.assertEqual(body["trends"], [{"title": "최근 동향", "body": "떨어짐 사고가 늘었다."}])
        self.assertEqual(self.client.get("/ai/reports/daily/2026-11-10/M1").json()["trends"], [])

    def test_swagger_documents_every_path_with_examples(self):
        spec = self.client.get("/ai/openapi.json").json()

        self.assertEqual(set(spec["paths"]), {
            "/ai/health", "/ai/health/db", "/ai/reports/daily", "/ai/reports/daily/{report_date}/{domain}",
        })
        self.assertIn("503", spec["paths"]["/ai/health/db"]["get"]["responses"])
        self.assertIn("examples", spec["components"]["schemas"]["ReportItem"])
        self.assertEqual(self.client.get("/ai/docs").status_code, 200)
        for path in ("/", "/ai", "/ai/"):
            self.assertEqual(self.client.get(path, follow_redirects=False).headers["location"], "/ai/docs")

    def test_metrics_endpoint_is_exposed_outside_swagger(self):
        self.use(database())
        self.client.get("/ai/reports/daily")

        response = self.client.get("/metrics")

        self.assertEqual(response.status_code, 200)
        self.assertIn("text/plain", response.headers["content-type"])
        self.assertIn("http_requests_total", response.text)
        spec = self.client.get("/ai/openapi.json").json()
        self.assertNotIn("/metrics", spec["paths"])

    def test_json_formatter_and_probe_filter_match_backend_schema(self):
        formatter = JsonFormatter(app_name="safesiren-ai-api")
        record = logging.LogRecord("app.api.main", logging.WARNING, __file__, 1, "DB 연결 지연", (), None)
        parsed = json.loads(formatter.format(record))

        self.assertEqual(parsed["app"], "safesiren-ai-api")
        self.assertEqual(parsed["level"], "WARN")
        self.assertEqual(parsed["logger_name"], "app.api.main")
        self.assertEqual(parsed["message"], "DB 연결 지연")
        self.assertTrue(parsed["timestamp"].endswith("+09:00"))
        self.assertIn("thread_name", parsed)

        probe_filter = QuietProbeFilter()
        ok_probe = logging.LogRecord("uvicorn.access", logging.INFO, __file__, 1,
                                     '%s - "%s %s HTTP/%s" %d', ("10.0.0.1:1", "GET", "/ai/health", "1.1", 200), None)
        fail_probe = logging.LogRecord("uvicorn.access", logging.INFO, __file__, 1,
                                       '%s - "%s %s HTTP/%s" %d', ("10.0.0.1:1", "GET", "/ai/health/db", "1.1", 503), None)
        api_call = logging.LogRecord("uvicorn.access", logging.INFO, __file__, 1,
                                     '%s - "%s %s HTTP/%s" %d', ("10.0.0.1:1", "GET", "/ai/reports/daily", "1.1", 200), None)

        self.assertFalse(probe_filter.filter(ok_probe))
        self.assertTrue(probe_filter.filter(fail_probe))
        self.assertTrue(probe_filter.filter(api_call))

    def test_unknown_domain_bad_date_and_missing_report(self):
        self.use(database(daily=None, custom=None))

        self.assertEqual(self.client.get("/ai/reports/daily/2026-11-10/M9").status_code, 404)
        self.assertEqual(self.client.get("/ai/reports/daily/2026-13-40/M1").status_code, 422)
        self.assertEqual(self.client.get("/ai/reports/daily", params={"date": "2026-11-10"}).status_code, 404)
        self.assertEqual(self.client.get("/ai/reports/daily/2026-11-10/M5").status_code, 404)


if __name__ == "__main__":
    unittest.main()