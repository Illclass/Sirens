from contextlib import redirect_stdout
from io import StringIO
import json
import logging
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import httpx
from openai import APIStatusError

from app.logging_config import (
    compact_daily_report_steps,
    compact_moel_summary,
    log_event,
    quiet_stdio,
    run_daily_report_batch,
    run_moel_source,
    run_siren_batch,
    safe_error,
    safe_error_item,
    setup_batch_logging,
)
from scripts.moel import run as moel_run
from scripts.reports import run_daily
from tests.unit.test_run_daily import FakeSteps

SECRET = "Key (title)=(가짜-민감-행)"


class SafeErrorTests(unittest.TestCase):
    def test_exception_keeps_type_and_codes_but_drops_raw_message(self):
        error = type("UniqueViolation", (Exception,), {"sqlstate": "23505"})(f"duplicate key {SECRET}")
        self.assertEqual(safe_error(error), {"error_type": "UniqueViolation", "sqlstate": "23505"})

    def test_internal_message_is_summarized_and_subclasses_are_not_trusted(self):
        self.assertEqual(safe_error(RuntimeError("사이렌 파이프라인이 이미 실행 중입니다.")),
                         {"error_type": "RuntimeError", "error": "사이렌 파이프라인이 이미 실행 중입니다."})
        self.assertEqual(safe_error(ValueError(f"PDF 대기: {SECRET}")), {"error_type": "ValueError", "error": "PDF 대기"})
        subclass = type("ValidationError", (ValueError,), {})(f"input {SECRET}")
        self.assertEqual(safe_error(subclass), {"error_type": "ValidationError"})
        self.assertEqual(safe_error(ValueError("안내")), {"error_type": "ValueError"})

    def test_os_error_drops_file_path(self):
        error = FileNotFoundError(2, "No such file or directory", "/app/data/secret.json")
        self.assertEqual(safe_error(error), {"error_type": "FileNotFoundError", "error": "No such file or directory"})

    def test_text_forms_from_batch_scripts(self):
        self.assertEqual(safe_error(f"UniqueViolation: {SECRET}"), {"error_type": "UniqueViolation"})
        self.assertEqual(safe_error("DB 근거 조회 실패 (UndefinedTable, 42P01)"),
                         {"error_type": "UndefinedTable", "error": "DB 근거 조회 실패", "sqlstate": "42P01"})
        self.assertEqual(safe_error("리포트 DB 적재 실패 (UndefinedTable)"),
                         {"error_type": "UndefinedTable", "error": "리포트 DB 적재 실패"})
        self.assertEqual(safe_error("OpenAI 호출 실패 (APIStatusError, HTTP=500)"),
                         {"error_type": "APIStatusError", "error": "OpenAI 호출 실패", "http_status": 500})
        self.assertEqual(safe_error("APIStatusError: Error code: 503 - secret body"),
                         {"error_type": "APIStatusError", "http_status": 503})
        self.assertEqual(safe_error("PDF 생성 실패 (CalledProcessError, exit_code=1)"),
                         {"error_type": "CalledProcessError", "error": "PDF 생성 실패", "exit_code": 1})
        self.assertEqual(safe_error(f"M6 siren:123 항목은 초안 검증에 실패했습니다. (DraftError: {SECRET})"),
                         {"error_type": "DraftError", "error": "초안 검증에 실패했습니다."})
        self.assertNotIn("가짜", json.dumps(safe_error(f"리포트 생성 실패: {SECRET}"), ensure_ascii=False))


class BatchLoggingTests(unittest.TestCase):
    def test_unknown_text_in_exceptions_is_not_logged(self):
        marker = "SYNTHETIC_PRIVATE_DETAIL"
        out = StringIO()

        def runner():
            raise ValueError(f"validation failed for {marker}")

        with patch.dict(os.environ, {"LOG_FORMAT": "json"}), redirect_stdout(out):
            self.assertEqual(run_siren_batch(runner, logger_name="tests.sirens.value_error"), 1)
            logger = setup_batch_logging("tests.exc_info")
            try:
                runner()
            except ValueError:
                logger.exception("배치 실패")

        raw = out.getvalue()
        self.assertNotIn(marker, raw)
        self.assertNotIn("stack_trace", raw)
        self.assertEqual(json.loads(raw.splitlines()[-1])["error_type"], "ValueError")
        self.assertEqual(safe_error_item({"stage": "load", "error": f"invalid field {marker}"}), {"stage": "load"})
        self.assertEqual(safe_error(f"SyntheticSecretError: {marker}"), {})

    def test_stderr_warning_keeps_only_summary_and_error_type(self):
        out = StringIO()
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            (folder / "run.json").write_text(json.dumps({"steps": {"store": {"status": "inserted"}}}), encoding="utf-8")

            def runner():
                print(f"경고: 홈 AI 요약 문장을 만들지 못했습니다. 원문 문장으로 대체합니다. (OpenAIError: {SECRET})",
                      file=sys.stderr)
                print("Creating model: PP-OCRv5_mobile_det", file=sys.stderr)
                return 0

            with patch.dict(os.environ, {"LOG_FORMAT": "json"}), redirect_stdout(out):
                run_daily_report_batch("2026-11-30", folder, runner, logger_name="tests.daily.stderr")

        self.assertNotIn(SECRET, out.getvalue())
        rows = [json.loads(line) for line in out.getvalue().splitlines() if line.strip()]
        warning = next(row for row in rows if row.get("error_type") == "OpenAIError")
        self.assertEqual(warning["level"], "WARN")
        self.assertEqual(warning["message"], "경고: 홈 AI 요약 문장을 만들지 못했습니다. 원문 문장으로 대체합니다.")
        library_line = next(row for row in rows if row["message"] == "Creating model")
        self.assertEqual(library_line["level"], "INFO")

    def test_reused_pdf_without_files_is_partial(self):
        out = StringIO()
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            (folder / "run.json").write_text(json.dumps({"steps": {
                "evidence": {"status": "done"}, "report": {"status": "done"},
                "pdf": {"status": "reused"}, "store": {"status": "skipped"},
            }}), encoding="utf-8")
            with patch.dict(os.environ, {"LOG_FORMAT": "json"}), redirect_stdout(out):
                run_daily_report_batch("2026-11-30", folder, lambda: 0, logger_name="tests.daily.empty_pdf",
                                       pdf_requested=True)

        self.assertEqual(json.loads(out.getvalue().splitlines()[-1])["status"], "partial")

    def test_siren_and_moel_failures_do_not_log_raw_messages(self):
        out = StringIO()

        def broken():
            raise type("ValidationError", (ValueError,), {})(f"input {SECRET}")

        moel_result = {"status": "partial", "failed": 1, "documents": [
            {"post_id": "7", "status": "failed", "stage": "load", "error": f"PDF 대기: {SECRET}"},
        ], "errors": [{"stage": "collect", "post_id": None, "error": f"[Errno 2] No such file: {SECRET}"}]}

        with patch.dict(os.environ, {"LOG_FORMAT": "json"}), redirect_stdout(out):
            self.assertEqual(run_siren_batch(broken, logger_name="tests.sirens.safe"), 1)
            self.assertEqual(run_moel_source("revision", lambda: moel_result, logger_name="tests.moel.safe"), 1)

        self.assertNotIn("가짜", out.getvalue())
        rows = [json.loads(line) for line in out.getvalue().splitlines() if line.strip()]
        self.assertEqual(rows[1]["error_type"], "ValidationError")
        self.assertEqual(rows[2]["errors"][0], {"stage": "collect", "error": "[Errno 2] No such file"})
        self.assertEqual(rows[2]["errors"][1], {"id": "7", "stage": "load", "status": "failed", "error": "PDF 대기"})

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

    def test_compact_daily_report_steps_keeps_agent_briefing_counts_and_types_only(self):
        steps = compact_daily_report_steps({
            "steps": {
                "agent_briefing": {
                    "status": "failed", "seconds": 412.3, "output": "/data/agent_briefing.json",
                    "new_cases": 9, "cases": 8, "errors": 2, "error_types": ["APITimeoutError", "민감한-문구"],
                    "sources": {"cases": "new", "overview": "previous", "weather": "민감한-값"},
                    "error_details": {"8a0b429f-uuid": "APITimeoutError: 민감한-원문"},
                }
            }
        })

        agent = steps["agent_briefing"]
        self.assertEqual(agent, {"status": "failed", "seconds": 412.3, "new_cases": 9, "cases": 8, "errors": 2,
                                 "error_types": ["APITimeoutError"], "sources": {"cases": "new", "overview": "previous"}})
        self.assertNotIn("민감한", json.dumps(steps, ensure_ascii=False))

    def test_compact_daily_report_steps_keeps_weather_archive_and_insight_fields(self):
        steps = compact_daily_report_steps({
            "steps": {
                "agent_briefing": {
                    "status": "done", "archive_notes": 3, "weather_today": "failed",
                    "weather_error": "기상청 예보를 한 시도도 받지 못했습니다(JSONDecodeError). 민감한-원문",
                    "weather_hazards": ["cold", "민감한-값"], "weather_checked": 17, "weather_flagged": 2,
                },
                "home_summary": {"status": "done", "issues": 1, "insight": "weekly_rise"},
                "store": {"status": "stored", "archive_notes": 3},
            }
        })

        self.assertEqual(steps["agent_briefing"], {
            "status": "done", "archive_notes": 3, "weather_today": "failed", "weather_hazards": ["cold"],
            "weather_checked": 17, "weather_flagged": 2, "weather_error_type": "JSONDecodeError"})
        self.assertEqual(steps["home_summary"]["insight"], "weekly_rise")
        self.assertEqual(steps["store"]["archive_notes"], 3)
        self.assertNotIn("민감한", json.dumps(steps, ensure_ascii=False))
        self.assertNotIn("insight", compact_daily_report_steps({"steps": {"home_summary": {"insight": "아무 글"}}})["home_summary"])

    def test_home_section_summary_fields_and_dry_fire_hazard_are_logged_safely(self):
        steps = compact_daily_report_steps({"steps": {
            "home_summary": {"status": "done", "issues": 1, "sections": 3, "section_error": "APIStatusError (HTTP 503)"},
            "agent_briefing": {"status": "done", "weather_today": "ok", "weather_hazards": ["dry_fire", "cold"]},
        }})

        self.assertEqual(steps["home_summary"], {"status": "done", "issues": 1, "sections": 3,
                                                 "section_error_type": "APIStatusError"})
        self.assertEqual(steps["agent_briefing"]["weather_hazards"], ["dry_fire", "cold"])
        self.assertNotIn("section_error_type", compact_daily_report_steps(
            {"steps": {"home_summary": {"status": "done", "section_error": "민감한 원문"}}})["home_summary"])
        self.assertEqual(safe_error("분야별 소식 요약을 만들지 못했습니다. 다음 실행에서 다시 시도합니다. (APITimeoutError)")
                         .get("error"), "분야별 소식 요약을 만들지 못했습니다. 다음 실행에서 다시 시도합니다.")

    def test_weather_warning_keeps_its_fixed_summary(self):
        self.assertEqual(safe_error("오늘 기상청 예보를 받지 못했습니다. (JSONDecodeError)").get("error"),
                         "오늘 기상청 예보를 받지 못했습니다.")

    def test_network_failures_of_the_forecast_keep_their_error_type(self):
        for name in ("ReadTimeout", "ConnectTimeout", "ConnectionError", "HTTPError", "SSLError"):
            steps = compact_daily_report_steps({"steps": {"agent_briefing": {
                "weather_today": "failed", "weather_error": f"기상청 예보를 한 시도도 받지 못했습니다({name})."}}})
            self.assertEqual(steps["agent_briefing"]["weather_error_type"], name)

    def test_moel_summary_marks_a_backfill_run(self):
        summary = compact_moel_summary("press", {"status": "success", "since": "2026-01-01", "collection": 0})
        self.assertEqual(summary["since"], "2026-01-01")
        self.assertNotIn("since", compact_moel_summary("press", {"status": "success", "since": "아무 글", "collection": 0}))

    def test_agent_briefing_warning_keeps_its_fixed_summary_in_json_logs(self):
        fields = safe_error("에이전트 브리핑 일부를 만들지 못했습니다. (APITimeoutError, ValueError)")

        self.assertEqual(fields, {"error_type": "APITimeoutError", "error": "에이전트 브리핑 일부를 만들지 못했습니다."})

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

    def test_multiline_stderr_warnings_drop_continuation_lines_and_keep_following_logs(self):
        out = StringIO()
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            (folder / "run.json").write_text(json.dumps({"steps": {"store": {"status": "inserted"}}}), encoding="utf-8")

            def runner():
                print("경고: 홈 AI 요약 실패 (HomeSummaryError: 첫 줄\n가짜-민감-둘째줄\n세번째-비밀)", file=sys.stderr)
                print("리포트 생성 실패: 첫 줄\n가짜-민감-무괄호줄", file=sys.stderr)
                print("Creating model: PP-OCRv5_mobile_det", file=sys.stderr)
                return 0

            with patch.dict(os.environ, {"LOG_FORMAT": "json"}), redirect_stdout(out):
                run_daily_report_batch("2026-11-30", folder, runner, logger_name="tests.daily.multiline_stderr")

        raw = out.getvalue()
        self.assertNotIn("가짜-민감", raw)
        self.assertNotIn("세번째-비밀", raw)
        rows = [json.loads(line) for line in raw.splitlines() if line.strip()]
        self.assertEqual(len(rows), 5)
        self.assertEqual(rows[1]["level"], "WARN")
        self.assertEqual(rows[1]["error_type"], "HomeSummaryError")
        self.assertEqual(rows[2]["level"], "WARN")
        self.assertEqual(rows[2]["message"], "리포트 생성 실패")
        self.assertEqual(rows[3]["level"], "INFO")
        self.assertEqual(rows[3]["message"], "Creating model")

    def test_run_daily_json_mode_redacts_multiline_home_summary_openai_error_and_keeps_http_status(self):
        out = StringIO()
        with TemporaryDirectory() as temp:
            root = Path(temp)
            steps = FakeSteps()
            response = httpx.Response(503, request=httpx.Request("POST", "https://api.openai.com/v1/chat/completions"))
            api_error = APIStatusError(
                "Error code: 503 - 가짜-비밀-본문\n가짜-민감-둘째줄",
                response=response,
                body={"message": "가짜-비밀-본문"},
            )
            with patch.dict(os.environ, {"LOG_FORMAT": "json"}), \
                    redirect_stdout(out), \
                    patch.object(run_daily.collect_evidence, "main", steps.collect), \
                    patch.object(run_daily.analyze_daily, "main", steps.analyze), \
                    patch.object(run_daily.generate_daily, "main", steps.generate), \
                    patch.object(run_daily, "home_source",
                                 return_value={"issues": [{"evidence_id": "siren:1", "title": "t", "brief": "b"}]}), \
                    patch.object(run_daily, "section_sources", return_value=[]), \
                    patch.object(run_daily, "generate_home_summary", side_effect=api_error):
                code = run_daily.main(["--report-date", "2026-11-13", "--output-root", str(root),
                                       "--no-analysis", "--no-agent"])

        self.assertEqual(code, 0)
        raw = out.getvalue()
        self.assertNotIn("가짜-비밀", raw)
        self.assertNotIn("가짜-민감", raw)
        rows = [json.loads(line) for line in raw.splitlines() if line.strip()]
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[1]["level"], "WARN")
        self.assertEqual(rows[1]["error_type"], "APIStatusError")
        self.assertEqual(rows[1]["http_status"], 503)
        self.assertEqual(rows[2]["status"], "partial")
        self.assertEqual(rows[2]["steps"]["home_summary"]["error_type"], "APIStatusError")
        self.assertEqual(rows[2]["steps"]["home_summary"]["http_status"], 503)

    def test_run_moel_source_result_error_types_redacts_value_error_subclass_in_json_mode(self):
        out = StringIO()

        def broken():
            raise type("ValidationError", (ValueError,), {})("민감한-입력값-그대로")

        with patch.dict(os.environ, {"LOG_FORMAT": "json"}), redirect_stdout(out):
            code = run_moel_source(
                "investigation",
                broken,
                logger_name="tests.moel.investigation_safe",
                detail_types=(),
                result_error_types=(OSError, ValueError),
            )

        self.assertEqual(code, 1)
        self.assertNotIn("민감한-입력값", out.getvalue())
        row = json.loads(out.getvalue().strip())
        self.assertEqual(row["errors"], [{"stage": "pipeline", "error_type": "ValidationError"}])


if __name__ == "__main__":
    unittest.main()
