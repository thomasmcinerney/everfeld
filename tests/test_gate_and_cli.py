"""Tests for the 16-check QA gate and all `everfeld` CLI subcommands."""

from __future__ import annotations

import io
import json
import unittest
from contextlib import redirect_stdout

from everfeld.cli import main
from everfeld.gate import run_realism_gate


class TestGateAndCli(unittest.TestCase):
    def test_realism_gate_passes_all_checks(self) -> None:
        report = run_realism_gate(seed=42, days=7, population_size=36)
        failed = [f"{r.check_id}:{r.detail}" for r in report.results if not r.passed]
        self.assertEqual(failed, [], f"Gate checks failed: {failed}")
        self.assertTrue(report.passed_all)
        self.assertEqual(len(report.results), 16)

    def test_cli_subcommands_exit_cleanly(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc_sim = main(["sim", "--seed", "21", "--pop", "16", "--days", "0", "--hours", "4", "--ticks-per-hour", "16", "--json"])
        self.assertEqual(rc_sim, 0)
        parsed = json.loads(buf.getvalue())
        self.assertTrue(parsed["gold_conserved"])

        for argv in (
            ["zones", "--seed", "21"],
            ["dungeons", "--seed", "21", "--difficulty", "heroic"],
            ["mechanics", "--char-class", "mage", "--level", "60", "--mastery", "30"],
            ["market", "--seed", "21", "--pop", "18", "--hours", "3"],
            ["roster", "--seed", "21", "--pop", "18", "--hours", "3", "--limit", "5"],
        ):
            out = io.StringIO()
            with redirect_stdout(out):
                rc = main(argv)
            self.assertEqual(rc, 0)
            self.assertTrue(len(out.getvalue().strip()) > 0)


if __name__ == "__main__":
    unittest.main()
