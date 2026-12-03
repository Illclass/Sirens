import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from unittest.mock import patch

from scripts.sirens import link_laws


class LinkLawsCliTests(unittest.TestCase):
    def run_cli(self, *argv):
        with patch.object(link_laws, "relink", return_value={"status": "success"}) as relink, \
             patch.object(link_laws, "process_pending_law_links", return_value={"status": "success"}) as pending, \
             redirect_stdout(StringIO()):
            code = link_laws.main(list(argv))
        return code, relink, pending

    def test_relink_checks_twenty_by_default_and_applies_to_all(self):
        _, relink, pending = self.run_cli("--relink")
        self.assertEqual(relink.call_args.args, (False, 20))
        pending.assert_not_called()

        _, relink, _ = self.run_cli("--relink", "--apply")
        self.assertEqual(relink.call_args.args, (True, None))

        _, relink, _ = self.run_cli("--relink", "--apply", "--limit", "50")
        self.assertEqual(relink.call_args.args, (True, 50))

    def test_regular_run_keeps_backfill_behaviour(self):
        code, relink, pending = self.run_cli("--backfill")
        self.assertEqual(code, 0)
        pending.assert_called_once_with(backfill=True)
        relink.assert_not_called()

    def test_apply_requires_relink(self):
        with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
            link_laws.main(["--apply"])


if __name__ == "__main__":
    unittest.main()
