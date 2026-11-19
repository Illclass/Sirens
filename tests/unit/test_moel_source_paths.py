import importlib
from pathlib import Path
import subprocess
import sys
import unittest

from app.paths import PROJECT_ROOT


class MoelSourcePathTests(unittest.TestCase):
    def test_previous_script_imports_are_same_modules(self):
        for name in ("collect", "structure", "chunk", "embed", "load", "run"):
            with self.subTest(name=name):
                self.assertIs(importlib.import_module("scripts.moel." + name),
                              importlib.import_module("scripts.moel.press." + name))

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

    def test_previous_and_new_help_commands_match(self):
        for name in ("run", "load", "chunk", "structure"):
            with self.subTest(name=name):
                results = [subprocess.run(
                    [sys.executable, "-B", "-m", prefix + name, "--help"],
                    cwd=PROJECT_ROOT, capture_output=True, text=True, timeout=20,
                ) for prefix in ("scripts.moel.", "scripts.moel.press.")]
                for result in results:
                    self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(results[0].stdout, results[1].stdout)

    def test_previous_collect_and_embed_entrypoints_dispatch_without_work(self):
        for name in ("collect", "embed"):
            with self.subTest(name=name):
                entry = "embed_chunks" if name == "embed" else "main"
                code = (
                    "import runpy; from unittest.mock import patch; "
                    f"from scripts.moel.press import {name} as module\n"
                    f"with patch.object(module, '{entry}', return_value=0) as call:\n"
                    "    try:\n"
                    f"        runpy.run_module('scripts.moel.{name}', run_name='__main__')\n"
                    "    except SystemExit as result:\n"
                    "        assert result.code == 0\n"
                    "    call.assert_called_once()\n"
                )
                result = subprocess.run([sys.executable, "-B", "-c", code], cwd=PROJECT_ROOT,
                                        capture_output=True, text=True, timeout=20)
                self.assertEqual(result.returncode, 0, result.stderr)
