import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.reports import run_daily


def argument(argv, name):
    return argv[argv.index(name) + 1]


class FakeSteps:
    """기존 명령 대신 결과 파일만 만들고 호출 인자를 기록합니다."""

    def __init__(self, *, evidence_code=0, analysis_code=0, write_analysis=True, report_code=0):
        self.calls = []
        self.codes = (evidence_code, analysis_code, report_code)
        self.write_analysis = write_analysis

    def collect(self, argv):
        self.calls.append(("evidence", argv))
        if self.codes[0] == 0:
            Path(argument(argv, "--output")).write_text("{}", encoding="utf-8")
        return self.codes[0]

    def analyze(self, argv):
        self.calls.append(("analyses", argv))
        if self.write_analysis:
            Path(argument(argv, "--output")).write_text(json.dumps({"targets": ["a", "b"], "analyses": {"a": {}},
                                                                    "errors": {"b": "실패"}}), encoding="utf-8")
        return self.codes[1]

    def generate(self, argv):
        self.calls.append(("report", argv))
        if self.codes[2] == 0:
            folder = Path(argument(argv, "--output-dir"))
            folder.mkdir()
            (folder / "M5.html").write_text("<html></html>", encoding="utf-8")
            (folder / "reports.json").write_text(json.dumps({"draft_failures": [], "draft_omissions": [1]}), encoding="utf-8")
        return self.codes[2]

    def run(self, root, *extra):
        with patch.object(run_daily.collect_evidence, "main", self.collect), \
                patch.object(run_daily.analyze_daily, "main", self.analyze), \
                patch.object(run_daily.generate_daily, "main", self.generate), patch("builtins.print"):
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
        FakeSteps().run(self.root)
        again = FakeSteps()

        self.assertEqual(again.run(self.root), 0)

        self.assertEqual(again.calls, [])
        self.assertEqual({step["status"] for name, step in self.record()["steps"].items() if name != "pdf"}, {"reused"})
        self.assertEqual(self.record()["runs"], 2)

    def test_failed_analysis_still_produces_the_report_without_it(self):
        steps = FakeSteps(analysis_code=1, write_analysis=False)

        self.assertEqual(steps.run(self.root), 0)

        self.assertNotIn("--analyses", steps.calls[2][1])
        self.assertEqual(self.record()["steps"]["analyses"]["status"], "failed")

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


if __name__ == "__main__":
    unittest.main()
