import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from app.reports.daily.drafting import generate_daily_reports
from app.reports.render import render_daily_report, render_index
from scripts.reports import render_daily
from tests.unit.test_report_drafting import ENTRY, evidence_payload, model_client


class RenderDailyCommandTests(unittest.TestCase):
    def setUp(self):
        self.bundle = generate_daily_reports(evidence_payload(reminder=True), client=model_client(ENTRY))
        self.directory = Path(tempfile.mkdtemp())
        self.source = self.directory / "reports.json"
        self.source.write_text(json.dumps(self.bundle, ensure_ascii=False), encoding="utf-8")

    def run_command(self, *args):
        out, err = io.StringIO(), io.StringIO()

        with redirect_stdout(out), redirect_stderr(err):
            code = render_daily.main(list(args))

        return code, err.getvalue()

    def test_rerender_matches_rendering_of_the_saved_bundle(self):
        output = self.directory / "out"
        code, _ = self.run_command("--input", str(self.source), "--output-dir", str(output))

        self.assertEqual(code, 0)
        self.assertEqual({path.name for path in output.iterdir()}, {"M6.html", "index.html", "reports.json", "fonts"})
        font = output / "fonts/PretendardVariable.woff2"
        with font.open("rb") as stream:
            self.assertEqual(stream.read(4), b"wOF2")
        self.assertTrue((output / "fonts/OFL-Pretendard.txt").is_file())
        self.assertEqual((output / "M6.html").read_text(encoding="utf-8"), render_daily_report(self.bundle, "M6"))
        self.assertEqual((output / "index.html").read_text(encoding="utf-8"), render_index(self.bundle))
        self.assertEqual(json.loads((output / "reports.json").read_text(encoding="utf-8")), self.bundle)

    def test_existing_output_directory_is_not_overwritten(self):
        output = self.directory / "out"
        output.mkdir()
        (output / "keep.txt").write_text("keep", encoding="utf-8")

        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            render_daily.main(["--input", str(self.source), "--output-dir", str(output)])

        self.assertEqual([path.name for path in output.iterdir()], ["keep.txt"])

    def test_incompatible_bundle_leaves_no_output(self):
        broken = {**self.bundle, "reports": {"M6": {**self.bundle["reports"]["M6"]}}}
        del broken["reports"]["M6"]["priorities"]
        self.source.write_text(json.dumps(broken, ensure_ascii=False), encoding="utf-8")
        output = self.directory / "out"
        code, err = self.run_command("--input", str(self.source), "--output-dir", str(output))

        self.assertEqual(code, 1)
        self.assertIn("priorities", err)
        self.assertFalse(output.exists())
        self.assertEqual([path.name for path in self.directory.iterdir()], ["reports.json"])

    def test_evidence_json_is_rejected(self):
        self.source.write_text(json.dumps({**evidence_payload(), "mode": "period"}), encoding="utf-8")
        code, err = self.run_command("--input", str(self.source), "--output-dir", str(self.directory / "out"))

        self.assertEqual(code, 1)
        self.assertIn("일일 리포트", err)


if __name__ == "__main__":
    unittest.main()
