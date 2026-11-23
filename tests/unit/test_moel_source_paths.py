import importlib
import subprocess
import sys
import unittest

from app.paths import PROJECT_ROOT


class MoelSourcePathTests(unittest.TestCase):
    def test_previous_db_import_is_compatible(self):
        old = importlib.import_module("app.db.moel")
        new = importlib.import_module("app.db.moel.press")
        self.assertIs(old.save_moel_document, new.save_moel_document)
        self.assertIs(old.get_connection, new.get_connection)

    def test_data_and_state_paths_use_press_directory(self):
        from scripts.moel.press import collect, structure, chunk, embed, load, run
        expected = PROJECT_ROOT / "data/moel/press"
        self.assertEqual(collect.DATA, expected)

        for module in (structure, chunk, load):
            self.assertEqual(module.DATA_DIR, expected)

        self.assertEqual(embed.INPUT, expected / "chunks/20266/20261101187.json")
        self.assertEqual(embed.OUTPUT, expected / "embeddings/20266/20261101187.json")
        self.assertEqual(run.STATE_PATH, expected / "pipeline/state.json")

    def test_source_specific_help_commands_work(self):
        modules = ["scripts.moel.press." + name for name in ("run", "load", "chunk", "structure")]
        modules.append("scripts.moel.revision.collect")

        for module in modules:
            with self.subTest(module=module):
                result = subprocess.run(
                    [sys.executable, "-B", "-m", module, "--help"],
                    cwd=PROJECT_ROOT, capture_output=True, text=True, timeout=20,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("usage:", result.stdout)
