"""End-to-end tests for the RealismGate (X01, B01-B08, T01-T06) and CLI commands."""

from __future__ import annotations

import io
import json
import unittest
from contextlib import redirect_stdout

from everfeld.cli import main


class GateAndCliTests(unittest.TestCase):
    def test_full_realism_and_anti_tell_gate_passes(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = main(["gate", "--people", "55", "--ticks", "150", "--seed", "42", "--json"])
        self.assertEqual(rc, 0, msg=buf.getvalue())
        report = json.loads(buf.getvalue())
        self.assertTrue(report["passed"])
        self.assertEqual(report["failed_count"], 0)
        codes = {v["code"] for v in report["verdicts"]}
        self.assertTrue({"X01", "B01", "B02", "B05", "B06", "B07", "B08", "T01", "T02", "T03", "T04", "T05", "T06"}.issubset(codes))

    def test_breakpoints_and_person_cli_commands(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc_bp = main(["breakpoints"])
        self.assertEqual(rc_bp, 0)
        bp = json.loads(buf.getvalue())
        self.assertEqual(bp["stat_budget_255_normal"], 7141)
        self.assertEqual(bp["stat_budget_255_ascended"], 7193)

        buf2 = io.StringIO()
        with redirect_stdout(buf2):
            rc_p = main(["person", "2", "--seed", "42"])
        self.assertEqual(rc_p, 0)
        person_doc = json.loads(buf2.getvalue())
        self.assertEqual(person_doc["person_id"], "p_0002")


if __name__ == "__main__":
    unittest.main()
