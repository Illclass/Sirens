from contextlib import redirect_stdout
from io import StringIO
import json
import logging
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from app.logging_config import (
    compact_daily_report_steps,
    compact_moel_summary,
    compact_siren_summary,
    log_event,
    quiet_stdio,
    run_daily_report_batch,
    run_moel_source,
    run_siren_batch,
    setup_batch_logging,
)
from scripts.moel import run as moel_run


class BatchLoggingTests(unittest.TestCase):
    def test_json_logger_outputs_loki_compatible_single_line_and_silences_prints(self):
        out = StringIO()
        with patch.dict(os.environ, {"LOG_FORMAT": "json", "APP_NAME": "safesiren-ai-batch"}):
            logger = setup_batch_logging("tests.batch", job="sirens-batch", stream=out)
            with quiet_stdio(logger):
                print("반복 노이즈 출력")
                log_event(logger, logging.WARNING, "부분 실패", status="partial", failed=1)

        lines = [line for line in out.getvalue().splitlines() if line.strip()]
        self.assertEqual(len(lines), 1)
        payload = json.loads(lines[0])
        self.assertEqual(payload["app"], "safesiren-ai-batch")
        self.assertEqual(payload["job"], "sirens-batch")
        self.assertEqual(payload["level"], "WARN")
        self.assertEqual(payload["message"], "부분 실패")
        self.assertEqual(payload["status"], "partial")
        self.assertEqual(payload["failed"], 1)
        self.assertIn("+09:00", payload["timestamp"])

    def test_run_siren_batch_logs_start_and_compact_summary(self):
        out = StringIO()
        raw = {
            "status": "success",
            "collection": {"downloaded": 2, "failed": 0, "held": 0, "errors": 0},
            "ocr": {"succeeded": 2, "failed": 0, "held": 0, "errors": []},
            "images": {"uploaded": 2, "reused": 50, "failed": 0, "errors": []},
            "database": {"inserted": 2, "failed": 0, "held": 0, "errors": []},
            "law_links": {"status": "success", "completed": 2},
            "news": {"status": "success", "linked": 3, "errors": []},
            "standalone_news": {"status": "success", "collection": {"saved": [{"id": 1}], "errors": []}},
            "verdict_news": {"status": "success", "collection": {"saved": [], "errors": []}},
        }

        def fake_runner():
            print("노이즈 출력")
            return raw

        with patch.dict(os.environ, {"LOG_FORMAT": "json"}), redirect_stdout(out):
            code = run_siren_batch(fake_runner, logger_name="tests.sirens")

        self.assertEqual(code, 0)
        rows = [json.loads(line) for line in out.getvalue().splitlines() if line.strip()]
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["job"], "sirens-batch")
        self.assertEqual(rows[1]["counts"]["collected"], 2)
        self.assertEqual(rows[1]["counts"]["images_reused"], 50)
        self.assertEqual(rows[1]["counts"]["standalone_news_saved"], 1)

    def test_run_moel_source_drops_skipped_and_keeps_errors(self):
        out = StringIO()
        raw = {
            "status": "partial",
            "collection": {"mode": "incremental", "discovered": 2, "collected": 1, "skipped": 98, "failed": 0},
            "completed": 1,
            "skipped": 98,
            "pending": 0,
            "failed": 1,
            "documents": [
                {"post_id": "100", "status": "skipped"},
                {"post_id": "101", "status": "completed"},
                {"post_id": "102", "status": "failed", "stage": "structure", "error": "ValueError"},
            ],
        }
        with patch.dict(os.environ, {"LOG_FORMAT": "json"}), redirect_stdout(out):
            code = run_moel_source("revision", lambda: raw, logger_name="tests.moel.revision")

        self.assertEqual(code, 1)
        rows = [json.loads(line) for line in out.getvalue().splitlines() if line.strip()]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["level"], "WARN")
        self.assertEqual(rows[0]["source"], "revision")
        self.assertEqual(rows[0]["skipped"], 98)
        self.assertEqual(rows[0]["completed_ids"], ["101"])
        self.assertEqual(rows[0]["errors"][0]["id"], "102")

    def test_run_daily_report_batch_logs_steps_from_run_json(self):
        out = StringIO()
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            (folder / "run.json").write_text(json.dumps({
                "steps": {
                    "evidence": {"status": "done", "seconds": 1.2, "output": "/app/data/evidence.json"},
                    "pdf": {"status": "done", "seconds": 12.0, "output": "/app/data/pdf", "files": ["a.pdf", "b.pdf"]},
                    "store": {"status": "inserted", "seconds": 0.8},
                }
            }), encoding="utf-8")

            with patch.dict(os.environ, {"LOG_FORMAT": "json"}), redirect_stdout(out):
                code = run_daily_report_batch("2026-11-30", folder, lambda: 0, logger_name="tests.daily")

        self.assertEqual(code, 0)
        rows = [json.loads(line) for line in out.getvalue().splitlines() if line.strip()]
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1]["status"], "success")
        self.assertEqual(rows[1]["steps"]["pdf"]["files"], 2)
        self.assertNotIn("output", rows[1]["steps"]["evidence"])

    def test_moel_run_emits_json_when_enabled(self):
        out = StringIO()
        with patch.dict(os.environ, {"LOG_FORMAT": "json"}), \
                patch.object(moel_run.subprocess, "run", return_value=SimpleNamespace(returncode=0)), \
                redirect_stdout(out):
            self.assertEqual(moel_run.main([]), 0)

        rows = [json.loads(line) for line in out.getvalue().splitlines() if line.strip()]
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["job"], "moel-batch")
        self.assertEqual(rows[1]["status"], "success")
        self.assertEqual(rows[1]["level"], "INFO")
    
    def test_compact_daily_report_steps_redacts_db_error_message_and_keeps_type_and_sqlstate(self):
        steps = compact_daily_report_steps({
            "steps": {
                "store": {
                    "status": "failed",
                    "seconds": 0.4,
                    "sqlstate": "23505",
                    "error": "UniqueViolation: duplicate key value\nDETAIL: Key (title)=(민감한-행-데이터) already exists.",
                }
            }
        })
        serialized = json.dumps(steps, ensure_ascii=False)
        self.assertNotIn("민감한-행-데이터", serialized)
        self.assertNotIn("error", steps["store"])
        self.assertEqual(steps["store"]["error_type"], "UniqueViolation")
        self.assertEqual(steps["store"]["sqlstate"], "23505")

    def test_run_daily_report_batch_marks_missing_requested_pdf_as_partial(self):
        out = StringIO()
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            (folder / "run.json").write_text(json.dumps({
                "steps": {
                    "evidence": {"status": "done", "seconds": 1.0},
                    "report": {"status": "done", "seconds": 5.0},
                    "pdf": {"status": "skipped", "reason": "크롬을 찾지 못했습니다(REPORT_CHROME_PATH)"},
                    "store": {"status": "skipped", "reason": "--store 없음"},
                }
            }), encoding="utf-8")

            with patch.dict(os.environ, {"LOG_FORMAT": "json"}), redirect_stdout(out):
                code = run_daily_report_batch(
                    "2026-11-30", folder, lambda: 0, logger_name="tests.daily.pdf_missing", pdf_requested=True,
                )

        self.assertEqual(code, 0)
        rows = [json.loads(line) for line in out.getvalue().splitlines() if line.strip()]
        self.assertEqual(rows[1]["status"], "partial")
        self.assertEqual(rows[1]["level"], "WARN")
        self.assertEqual(rows[1]["pdf_status"], "skipped")

    def test_run_daily_report_batch_separates_created_pdfs_from_publish_failure(self):
        out = StringIO()
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            (folder / "run.json").write_text(json.dumps({
                "steps": {
                    "pdf": {"status": "done", "seconds": 10.0, "output": "/app/data/pdf", "files": ["index.pdf", "M6.pdf"]},
                    "publish": {"status": "failed", "seconds": 0.5, "error": "ClientError: AccessDenied bucket=secret"},
                    "store": {"status": "inserted", "seconds": 0.8},
                }
            }), encoding="utf-8")

            with patch.dict(os.environ, {"LOG_FORMAT": "json"}), redirect_stdout(out):
                code = run_daily_report_batch(
                    "2026-11-30", folder, lambda: 1, logger_name="tests.daily.publish_fail", pdf_requested=True,
                )

        self.assertEqual(code, 1)
        rows = [json.loads(line) for line in out.getvalue().splitlines() if line.strip()]
        self.assertEqual(rows[1]["status"], "partial")
        self.assertEqual(rows[1]["level"], "WARN")
        self.assertEqual(rows[1]["pdf_files"], 2)
        self.assertEqual(rows[1]["pdf_status"], "done")
        self.assertIsNone(rows[1]["published_files"])
        self.assertEqual(rows[1]["publish_status"], "failed")
        self.assertIn("pdf=2건(done)", rows[1]["message"])
        self.assertIn("publish=failed", rows[1]["message"])
        self.assertNotIn("bucket=secret", out.getvalue())


if __name__ == "__main__":
    unittest.main()