import unittest
from types import SimpleNamespace
from unittest.mock import patch

from scripts.moel import run


class MoelRunTests(unittest.TestCase):
    def test_runs_the_same_commands_as_the_batch_cronjob(self):
        with patch.object(run.subprocess, "run", return_value=SimpleNamespace(returncode=0)) as process, \
                patch("builtins.print"):
            self.assertEqual(run.main([]), 0)

        commands = [call.args[0][3:] for call in process.call_args_list]
        self.assertEqual(commands, [
            ["scripts.moel.press.run"],
            ["scripts.moel.revision.run"],
            ["scripts.moel.lawmaking.run"],
            ["scripts.moel.instruction.run", "--baseline-size", "10"],
            ["scripts.moel.investigation.run", "pipeline", "--baseline-size", "10"],
        ])

    def test_any_failed_collection_fails_the_run(self):
        codes = iter([0, 1, 0, 0, 0])

        with patch.object(run.subprocess, "run", side_effect=lambda *args, **kwargs: SimpleNamespace(
                returncode=next(codes))), patch("builtins.print"):
            self.assertEqual(run.main([]), 1)


if __name__ == "__main__":
    unittest.main()
