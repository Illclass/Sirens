import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pymupdf
from dotenv.main import load_dotenv as real_load_dotenv

from app.reports.daily.pdf_storage import upload_report_pdfs
from app.storage.s3_client import S3BucketSettings
from scripts.reports import run_daily
from tests.unit.test_report_analyses import INCIDENT, bundle_with, incident_output
from tests.unit.test_siren_images import S3


def argument(argv, name):
    return argv[argv.index(name) + 1]


def write_pdf(path):
    with pymupdf.open() as document:
        document.new_page()
        document.save(path)


class FakeSteps:
    """기존 명령 대신 결과 파일만 만들고 호출 인자를 기록합니다."""

    def __init__(self, *, evidence_code=0, analysis_code=0, write_analysis=True, report_code=0,
                 analysis_result=None, report_bundle=None):
        self.calls = []
        self.codes = (evidence_code, analysis_code, report_code)
        self.write_analysis = write_analysis
        self.analysis_result = analysis_result
        self.report_bundle = report_bundle

    def collect(self, argv):
        self.calls.append(("evidence", argv))
        if self.codes[0] == 0:
            Path(argument(argv, "--output")).write_text("{}", encoding="utf-8")
        return self.codes[0]

    def analyze(self, argv):
        self.calls.append(("analyses", argv))
        if self.write_analysis:
            result = self.analysis_result or {"targets": ["a", "b"], "analyses": {"a": {}}, "errors": {"b": "실패"}}
            Path(argument(argv, "--output")).write_text(json.dumps(result), encoding="utf-8")
        return self.codes[1]

    def generate(self, argv):
        self.calls.append(("report", argv))
        if self.codes[2] == 0:
            folder = Path(argument(argv, "--output-dir"))
            folder.mkdir()
            (folder / "M5.html").write_text("<html></html>", encoding="utf-8")
            bundle = self.report_bundle or {"draft_failures": [], "draft_omissions": [1], "evidence": {}, "reports": {}}
            (folder / "reports.json").write_text(json.dumps(bundle), encoding="utf-8")
        return self.codes[2]

    def home(self, folder, evidence, report, model):
        # 실제 모델을 부르지 않고, 두 번째 실행에서는 만든 요약을 재사용한 것으로 기록합니다.
        path = folder / run_daily.HOME_SUMMARY_FILE

        if path.exists():
            return "reused", {"output": str(path)}

        path.write_text("{}", encoding="utf-8")
        return "done", {"output": str(path)}

    def agent(self, folder, report_date, model, workers):
        # 실제 DB·모델을 부르지 않고, 두 번째 실행에서는 만든 브리핑을 재사용한 것으로 기록합니다.
        path = folder / run_daily.AGENT_FILE

        if path.exists():
            return "reused", {"output": str(path)}

        path.write_text("{}", encoding="utf-8")
        return "done", {"output": str(path)}

    def run(self, root, *extra):
        with patch.object(run_daily.collect_evidence, "main", self.collect), \
                patch.object(run_daily.analyze_daily, "main", self.analyze), \
                patch.object(run_daily.generate_daily, "main", self.generate), \
                patch.object(run_daily, "write_home_summary", self.home), \
                patch.object(run_daily, "write_agent_briefing", self.agent), patch("builtins.print"):
            return run_daily.main(["--report-date", "2026-11-13", "--output-root", str(root), *extra])


class RunDailyTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.root = Path(self.folder.name)
        self.addCleanup(self.folder.cleanup)

    def record(self):
        return json.loads((self.root / "2026-11-13" / "run.json").read_text(encoding="utf-8"))

    def test_steps_run_in_order_and_the_report_uses_the_analyses(self):
        steps = FakeSteps()

        self.assertEqual(steps.run(self.root), 0)

        self.assertEqual([name for name, _ in steps.calls], ["evidence", "analyses", "report"])
        self.assertEqual(argument(steps.calls[0][1], "--report-date"), "2026-11-13")
        self.assertIn("M7", steps.calls[0][1])
        self.assertEqual(argument(steps.calls[2][1], "--analyses"), str(self.root / "2026-11-13" / "analyses.json"))
        record = self.record()
        self.assertEqual(record["steps"]["analyses"]["completed"], 1)
        self.assertEqual(record["steps"]["analyses"]["errors"], 1)
        self.assertEqual(record["steps"]["report"]["draft_omissions"], 1)
        self.assertEqual(record["steps"]["pdf"]["status"], "skipped")

    def test_rerun_reuses_finished_steps_without_overwriting(self):
        FakeSteps(analysis_result={"targets": ["a"], "analyses": {"a": {}}, "errors": {}}).run(self.root)
        again = FakeSteps()

        self.assertEqual(again.run(self.root), 0)

        self.assertEqual(again.calls, [])
        self.assertEqual({step["status"] for name, step in self.record()["steps"].items() if name not in ("pdf", "store")},
                         {"reused"})
        self.assertEqual(self.record()["runs"], 2)

    def test_failed_analysis_still_produces_the_report_without_it(self):
        steps = FakeSteps(analysis_code=1, write_analysis=False)

        self.assertEqual(steps.run(self.root), 0)

        self.assertNotIn("--analyses", steps.calls[2][1])
        self.assertEqual(self.record()["steps"]["analyses"]["status"], "failed")

    def test_failed_analysis_file_is_retried_and_saved_report_is_refreshed(self):
        bundle, _ = bundle_with({})
        failed = {"targets": [INCIDENT], "analyses": {}, "errors": {INCIDENT: "실패"}}
        steps = FakeSteps(analysis_code=1, analysis_result=failed, report_bundle=bundle)
        self.assertEqual(steps.run(self.root), 0)
        self.assertNotIn("--analyses", steps.calls[2][1])

        folder = self.root / "2026-11-13"
        pdf = folder / "pdf"
        pdf.mkdir()
        (pdf / "M6.pdf").write_bytes(b"old PDF")
        recovered = {"targets": [INCIDENT], "analyses": {INCIDENT: incident_output()}, "errors": {}}
        retry = FakeSteps(analysis_result=recovered)

        with patch.object(run_daily, "write_report_files", side_effect=OSError("저장 실패")), patch("sys.stderr"):
            self.assertEqual(retry.run(self.root), 1)

        self.assertTrue((folder / "report" / "M5.html").exists())
        self.assertTrue((pdf / "M6.pdf").exists())

        again = FakeSteps()
        self.assertEqual(again.run(self.root), 0)
        self.assertEqual(again.calls, [])
        self.assertEqual([name for name, _ in retry.calls], ["analyses"])
        self.assertEqual(self.record()["steps"]["analyses"]["status"], "reused")
        self.assertEqual(self.record()["steps"]["report"]["status"], "refreshed")
        self.assertIn("심층 분석", (folder / "report" / "M6.html").read_text(encoding="utf-8"))
        self.assertTrue((pdf / "M6.pdf").exists())

    def test_insights_only_retry_refreshes_the_report_and_retries_deferred_store(self):
        bundle, _ = bundle_with({})
        bundle["reports"]["M5"] = {**bundle["reports"]["M6"], "name": "M5"}
        failed = {"targets": [], "analyses": {}, "insight_errors": {"M6": "실패"},
                  "insights": {"M5": {"insights": [{"text": "이전에 수집한 최근 동향", "evidence_ids": ["paragraph:1"]}],
                                      "sources": {"paragraph:1": {"kind": "past_report"}}}}}
        recovered = {"targets": [], "analyses": {}, "insight_errors": {"M5": "재시도 실패"},
                     "insights": {"M6": {"insights": [{"text": "회복된 최근 동향", "evidence_ids": ["paragraph:1"]}],
                                         "sources": {"paragraph:1": {"kind": "past_report"}}}}}

        with patch.object(run_daily, "store_daily_report", return_value={"status": "updated"}) as store, \
                patch.object(run_daily.psycopg, "connect"), patch.dict("os.environ", {"DATABASE_URL": "postgresql://x/y"}):
            self.assertEqual(FakeSteps(analysis_result=failed, report_bundle=bundle).run(self.root, "--store"), 1)
            self.assertEqual(self.record()["steps"]["store"]["status"], "deferred")
            store.assert_not_called()

            self.assertEqual(FakeSteps(analysis_result=recovered).run(self.root, "--store"), 0)
            self.assertEqual(self.record()["steps"]["report"]["status"], "refreshed")
            self.assertEqual(self.record()["steps"]["store"]["status"], "updated")
            store.assert_called_once()

        self.assertIn("회복된 최근 동향", (self.root / "2026-11-13/report/M6.html").read_text(encoding="utf-8"))
        self.assertIn("이전에 수집한 최근 동향", (self.root / "2026-11-13/report/M5.html").read_text(encoding="utf-8"))
        output = self.root / "2026-11-13/analyses.json"
        self.assertEqual(json.loads(output.read_text(encoding="utf-8"))["insight_errors"], {})

    def test_reusing_insights_preserves_a_global_error(self):
        previous = {"insights": {"M5": {"insights": [{"text": "이전 동향"}]}}}
        failed = FakeSteps(analysis_result={"targets": [], "analyses": {}, "insight_errors": {"*": "연결 실패"}})

        with patch.object(run_daily.analyze_daily, "main", failed.analyze):
            _, result = run_daily.run_analyses(self.root / "evidence.json", self.root / "analyses.json",
                                               "test-model", 1, previous)

        self.assertEqual(result["insights"], previous["insights"])
        self.assertEqual(result["insight_errors"], {"*": "연결 실패"})
        self.assertTrue(run_daily.analysis_pending(result))

    def test_analysis_configuration_error_still_produces_a_report(self):
        class MissingDatabase(FakeSteps):
            def analyze(self, argv):
                self.calls.append(("analyses", argv))
                raise SystemExit(2)

        steps = MissingDatabase()

        self.assertEqual(steps.run(self.root), 0)
        self.assertNotIn("--analyses", steps.calls[2][1])
        self.assertEqual(self.record()["steps"]["analyses"]["exit_code"], 2)

    def test_invalid_worker_count_fails_before_running_steps(self):
        steps = FakeSteps()

        with patch("sys.stderr"), self.assertRaises(SystemExit) as error:
            steps.run(self.root, "--workers", "0")

        self.assertEqual(error.exception.code, 2)
        self.assertEqual(steps.calls, [])

    def test_evidence_or_report_failure_stops_the_run(self):
        steps = FakeSteps(evidence_code=1)
        self.assertEqual(steps.run(self.root), 1)
        self.assertEqual([name for name, _ in steps.calls], ["evidence"])

        steps = FakeSteps(report_code=1)
        self.assertEqual(steps.run(self.root), 1)
        self.assertEqual(self.record()["steps"]["report"]["status"], "failed")

    def test_pdf_is_skipped_with_a_reason_when_chrome_is_missing(self):
        with patch.object(run_daily, "find_chrome", return_value=None), patch("sys.stderr"):
            self.assertEqual(FakeSteps().run(self.root, "--pdf", "--no-analysis"), 0)

        self.assertIn("크롬", self.record()["steps"]["pdf"]["reason"])
        self.assertEqual(self.record()["steps"]["analyses"]["status"], "skipped")

    def test_empty_pdf_folder_is_regenerated_instead_of_reused(self):
        (self.root / "2026-11-13" / "pdf").mkdir(parents=True)

        with patch.object(run_daily, "find_chrome", return_value="chromium"), \
                patch.object(run_daily, "print_pdfs", return_value=["index.pdf"]) as render:
            self.assertEqual(FakeSteps().run(self.root, "--pdf", "--no-analysis"), 0)

        render.assert_called_once()
        self.assertEqual(self.record()["steps"]["pdf"]["status"], "done")

    def test_complete_pdf_folder_is_reused_with_file_names(self):
        steps = FakeSteps()
        with patch.object(run_daily, "find_chrome", return_value=None), patch("sys.stderr"):
            steps.run(self.root, "--no-analysis")
        report = self.root / "2026-11-13" / "report"
        pdf = self.root / "2026-11-13" / "pdf"
        pdf.mkdir()
        for name in run_daily.expected_pdf_names(report):
            write_pdf(pdf / name)

        with patch.object(run_daily, "print_pdfs") as render:
            self.assertEqual(FakeSteps().run(self.root, "--pdf", "--no-analysis"), 0)

        render.assert_not_called()
        self.assertEqual(self.record()["steps"]["pdf"]["status"], "reused")
        self.assertEqual(self.record()["steps"]["pdf"]["files"], run_daily.expected_pdf_names(report))

    def test_header_only_and_stale_pdfs_are_not_reusable(self):
        folder = self.root / "2026-11-13"
        report, pdf = folder / "report", folder / "pdf"
        report.mkdir(parents=True)
        pdf.mkdir()
        html = report / "index.html"
        html.write_text("<h1>Report</h1>")
        target = pdf / "index.pdf"
        target.write_bytes(b"%PDF-")
        self.assertFalse(run_daily.complete_pdfs(pdf, ["index.pdf"], report))

        target.unlink()
        write_pdf(target)
        self.assertTrue(run_daily.complete_pdfs(pdf, ["index.pdf"], report))
        future = target.stat().st_mtime_ns + 1_000_000_000
        os.utime(html, ns=(future, future))
        self.assertFalse(run_daily.complete_pdfs(pdf, ["index.pdf"], report))

    def test_failed_pdf_regeneration_preserves_existing_files_and_skips_upload(self):
        bundle, _ = bundle_with({})
        steps = FakeSteps(report_bundle=bundle)
        self.assertEqual(steps.run(self.root, "--no-analysis"), 0)
        folder = self.root / "2026-11-13"
        report, pdf = folder / "report", folder / "pdf"
        old = pdf / run_daily.expected_pdf_names(report)[0]
        (report / "extra.html").write_text("<h1>Second report</h1>")
        pdf.mkdir()
        write_pdf(old)
        previous = old.read_bytes()

        def print_page(command, **options):
            output = Path(next(flag.split("=", 1)[1] for flag in command if flag.startswith("--print-to-pdf=")))
            if output.stem == "extra":
                write_pdf(output)
            else:
                output.write_bytes(b"%PDF-")

        with patch.dict("os.environ", {"DATABASE_URL": "postgresql://x/y"}), \
                patch.object(run_daily, "find_chrome", return_value="chromium"), \
                patch.object(run_daily.subprocess, "run", side_effect=print_page), \
                patch.object(run_daily, "upload_report_pdfs") as upload, \
                patch.object(run_daily.psycopg, "connect"), \
                patch.object(run_daily, "store_daily_report", return_value={"status": "stored"}) as store, \
                patch("sys.stderr"):
            self.assertEqual(steps.run(self.root, "--store", "--no-analysis", "--publish-pdf"), 1)

        self.assertEqual(old.read_bytes(), previous)
        self.assertFalse((pdf / "extra.pdf").exists())
        self.assertEqual(self.record()["steps"]["pdf"]["status"], "failed")
        upload.assert_not_called()
        self.assertEqual(store.call_args.kwargs, {})

        def print_valid_page(command, **options):
            output = Path(next(flag.split("=", 1)[1] for flag in command if flag.startswith("--print-to-pdf=")))
            write_pdf(output)

        with patch.object(run_daily, "find_chrome", return_value="chromium"), \
                patch.object(run_daily.subprocess, "run", side_effect=print_valid_page):
            self.assertEqual(steps.run(self.root, "--pdf", "--no-analysis"), 0)

        expected = run_daily.expected_pdf_names(report)
        self.assertTrue(run_daily.complete_pdfs(pdf, expected, report))
        self.assertNotEqual(old.read_bytes(), previous)
        self.assertEqual(self.record()["steps"]["pdf"]["files"], expected)

    def test_batch_pdf_publication_passes_confirmed_keys_to_the_store(self):
        bundle, _ = bundle_with({})
        keys = {None: "reports/index.pdf", "M6": "reports/M6.pdf"}
        result = {"targets": [], "analyses": {}}
        env = {"DATABASE_URL": "postgresql://x/y", "REPORT_PUBLISH_PDF": "1"}

        with patch.dict("os.environ", env), patch.object(run_daily, "find_chrome", return_value="chromium"), \
                patch.object(run_daily, "print_pdfs", return_value=["index.pdf", "M6.pdf"]) as render, \
                patch.object(run_daily, "upload_report_pdfs", return_value=keys), \
                patch.object(run_daily.psycopg, "connect"), patch.object(run_daily, "store_daily_report",
                                                                        return_value={"status": "stored"}) as store:
            self.assertEqual(FakeSteps(analysis_result=result, report_bundle=bundle).run(self.root, "--store"), 0)

        render.assert_called_once()
        self.assertEqual(store.call_args.kwargs, {"pdf_keys": keys})

    def test_pdf_settings_are_loaded_from_dotenv_before_printing(self):
        chrome = self.root / "test-chromium"
        chrome.touch()
        dotenv = self.root / ".env"
        dotenv.write_text(f"DATABASE_URL=postgresql://x/y\nREPORT_PUBLISH_PDF=1\n"
                          f"REPORT_CHROME_PATH={chrome}\nREPORT_CHROME_NO_SANDBOX=1\n", encoding="utf-8")
        keys = {None: "reports/index.pdf"}

        def print_page(command, **kwargs):
            target = Path(next(flag.split("=", 1)[1] for flag in command if flag.startswith("--print-to-pdf=")))
            write_pdf(target)

        with patch.dict("os.environ", {}, clear=True), patch.object(run_daily, "ENV_FILE", dotenv), \
                patch.object(run_daily, "load_dotenv", real_load_dotenv), \
                patch.object(run_daily.subprocess, "run", side_effect=print_page) as chromium, \
                patch.object(run_daily, "upload_report_pdfs", return_value=keys) as upload, \
                patch.object(run_daily.psycopg, "connect"), \
                patch.object(run_daily, "store_daily_report", return_value={"status": "stored"}):
            self.assertEqual(FakeSteps().run(self.root, "--store", "--no-analysis"), 0)

        chromium.assert_called_once()
        command = chromium.call_args.args[0]
        self.assertEqual(command[0], str(chrome))
        self.assertIn("--no-sandbox", command)
        # 외부 이미지가 늦어도 페이지 인쇄가 120초 프로세스 제한보다 먼저 끝나야 합니다.
        self.assertIn(f"--timeout={run_daily.CHROME_PAGE_TIMEOUT_MS}", command)
        self.assertLess(run_daily.CHROME_PAGE_TIMEOUT_MS, chromium.call_args.kwargs["timeout"] * 1000)
        upload.assert_called_once()

    def test_deferred_publication_prints_only_when_local_pdf_was_requested(self):
        for flags, status in (((), "deferred"), (("--pdf",), "done")):
            with self.subTest(flags=flags), patch.object(run_daily, "find_chrome", return_value="chromium"), \
                    patch.object(run_daily, "print_pdfs", return_value=["M5.pdf"]) as render, \
                    patch.object(run_daily, "upload_report_pdfs") as upload, \
                    patch.object(run_daily, "store_daily_report") as store:
                root = self.root / status
                code = FakeSteps(analysis_code=1).run(root, "--store", "--publish-pdf", *flags)
                record = json.loads((root / "2026-11-13" / "run.json").read_text(encoding="utf-8"))

                self.assertEqual(code, 1)
                self.assertEqual(record["steps"]["pdf"]["status"], status)
                self.assertEqual(record["steps"]["store"]["status"], "deferred")
                self.assertEqual(render.call_count, int(bool(flags)))
                upload.assert_not_called()
                store.assert_not_called()

    def test_publish_failure_stores_report_without_unverified_pdf_keys(self):
        bundle, _ = bundle_with({})

        with patch.dict("os.environ", {"DATABASE_URL": "postgresql://x/y"}), \
                patch.object(run_daily, "upload_report_pdfs", side_effect=OSError("upload failed")), \
                patch.object(run_daily, "find_chrome", return_value="chromium"), \
                patch.object(run_daily, "print_pdfs", return_value=["index.pdf", "M6.pdf"]), \
                patch.object(run_daily.psycopg, "connect"), \
                patch.object(run_daily, "store_daily_report", return_value={"status": "stored"}) as store, \
                patch("sys.stderr"):
            code = FakeSteps(report_bundle=bundle).run(self.root, "--store", "--no-analysis", "--publish-pdf")

        self.assertEqual(code, 1)
        self.assertEqual(self.record()["steps"]["publish"]["status"], "failed")
        self.assertEqual(self.record()["steps"]["store"]["status"], "stored")
        self.assertEqual(store.call_args.kwargs, {})

    def test_missing_chrome_with_publication_still_stores_the_report(self):
        bundle, _ = bundle_with({})

        with patch.dict("os.environ", {"DATABASE_URL": "postgresql://x/y", "REPORT_PUBLISH_PDF": "1"}), \
                patch.object(run_daily, "find_chrome", return_value=None), \
                patch.object(run_daily.psycopg, "connect"), \
                patch.object(run_daily, "store_daily_report", return_value={"status": "stored"}) as store, \
                patch("sys.stderr"):
            code = FakeSteps(report_bundle=bundle).run(self.root, "--store", "--no-analysis")

        self.assertEqual(code, 1)
        self.assertEqual(self.record()["steps"]["pdf"]["status"], "skipped")
        self.assertEqual(self.record()["steps"]["publish"]["status"], "failed")
        self.assertEqual(store.call_args.kwargs, {})

    def test_pdf_upload_validates_all_files_and_reuses_identical_objects(self):
        s3 = S3()
        settings = S3BucketSettings("offline-reports", "ap-northeast-2")
        (self.root / "index.pdf").write_bytes(b"%PDF-1.7 test daily")
        (self.root / "M6.pdf").write_bytes(b"<html>")

        def upload():
            return upload_report_pdfs(self.root, "2026-11-13", ["M6"], client=s3, settings=settings)

        with self.assertRaises(ValueError):
            upload()
        self.assertEqual(s3.puts, [])

        (self.root / "M6.pdf").write_bytes(b"%PDF-1.7 test custom")
        keys = upload()
        self.assertEqual(keys, upload())
        self.assertEqual(len(s3.puts), 2)
        self.assertTrue(keys[None].endswith("/index.pdf"))
        self.assertTrue(keys["M6"].endswith("/M6.pdf"))
        self.assertTrue(all(item["ContentType"] == "application/pdf" for item in s3.puts))

    def test_store_runs_only_when_asked_and_records_its_result(self):
        FakeSteps().run(self.root)
        self.assertEqual(self.record()["steps"]["store"]["status"], "skipped")

        stored = {"status": "stored", "report_id": 7, "paragraphs": 3, "contents": 2, "assignments": 2, "analyses": 1}
        with patch.object(run_daily, "store_daily_report", return_value=dict(stored)) as store, \
                patch.object(run_daily.psycopg, "connect"), patch.dict("os.environ", {"DATABASE_URL": "postgresql://x/y"}):
            self.assertEqual(FakeSteps(analysis_result={"targets": ["a"], "analyses": {"a": {}}, "errors": {}}
                                       ).run(self.root, "--store"), 0)

        self.assertEqual(store.call_args.args[1], self.root / "2026-11-13")
        self.assertEqual(self.record()["steps"]["store"], {"status": "stored", "seconds": self.record()["steps"]["store"]["seconds"],
                                                            "report_id": 7, "paragraphs": 3, "contents": 2, "assignments": 2,
                                                            "analyses": 1})


class RemoveOldReportsTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(__import__("shutil").rmtree, self.root, True)

    def day(self, name, store=None, files=("report/index.html", "pdf/m1.pdf")):
        folder = self.root / name
        for relative in files:
            (folder / relative).parent.mkdir(parents=True, exist_ok=True)
            (folder / relative).write_text("x", encoding="utf-8")
        if store is not None:
            (folder / "run.json").write_text(json.dumps({"steps": {"store": {"status": store}}}), encoding="utf-8")
        return folder

    def test_removes_only_stored_folders_older_than_keep_days(self):
        for name in ("2026-11-01", "2026-11-05", "2026-11-06"):
            self.day(name, "stored")
        self.day("2026-11-02", "updated")
        self.day("2026-11-03", "exists")
        self.day("2026-11-04", "deferred")   # 적재 보류: 다시 실행할 수 있게 남김
        self.day("2026-10-30", "failed")
        self.day("2026-10-29", "skipped")    # --store 없이 만든 폴더
        self.day("2026-10-28")               # 실행 기록 없음
        (self.root / "notes").mkdir()        # 날짜가 아닌 폴더

        removed = run_daily.remove_old_reports(self.root, run_daily.date(2026, 11, 13), keep_days=7)

        self.assertEqual(removed, ["2026-11-01", "2026-11-02", "2026-11-03", "2026-11-05"])
        self.assertEqual(sorted(path.name for path in self.root.iterdir()),
                         ["2026-10-28", "2026-10-29", "2026-10-30", "2026-11-04", "2026-11-06", "notes"])

    def test_keeps_folder_that_another_run_is_using(self):
        folder = self.day("2026-11-01", "stored")
        with (folder / ".run.lock").open("a") as lock:
            run_daily.fcntl.flock(lock, run_daily.fcntl.LOCK_EX | run_daily.fcntl.LOCK_NB)
            with patch("sys.stderr"):
                removed = run_daily.remove_old_reports(self.root, run_daily.date(2026, 11, 13))
        self.assertEqual(removed, [])
        self.assertTrue(folder.exists())

    def test_missing_root_removes_nothing(self):
        self.assertEqual(run_daily.remove_old_reports(self.root / "none", run_daily.date(2026, 11, 13)), [])

    def test_daily_run_cleans_old_stored_folders(self):
        self.day("2026-11-01", "stored")
        self.day("2026-11-10", "stored")
        with patch("builtins.print"):
            FakeSteps().run(self.root)
        self.assertFalse((self.root / "2026-11-01").exists())
        self.assertTrue((self.root / "2026-11-10").exists())
        self.assertTrue((self.root / "2026-11-13").exists())


if __name__ == "__main__":
    unittest.main()
