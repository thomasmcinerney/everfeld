"""Tests for multi-hour WorldSimulation determinism, human avatar hooks, and WorldDatabase persistence."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from everfeld.sim import WorldConfig, WorldSimulation
from everfeld.stats import CharacterClass


class TestSimulationAndPersistence(unittest.TestCase):
    def test_deterministic_replay_and_gold_conservation(self) -> None:
        cfg = WorldConfig(seed=314, population_size=24, ticks_per_simulated_hour=24)
        sim1 = WorldSimulation(cfg)
        sim1.run_hours(16)
        snap1 = sim1.summary()
        sim1.db.close()

        sim2 = WorldSimulation(cfg)
        sim2.run_hours(16)
        snap2 = sim2.summary()
        sim2.db.close()

        self.assertEqual(snap1, snap2)
        self.assertTrue(snap1["gold_conserved"])
        self.assertGreater(int(snap1["total_kills"]), 0)

    def test_human_resident_isolation_and_explicit_move(self) -> None:
        cfg = WorldConfig(seed=99, population_size=14, ticks_per_simulated_hour=20)
        sim = WorldSimulation(cfg)
        person, h_char = sim.spawn_human_resident("PlayerHero", CharacterClass.MAGE, level=30)

        self.assertTrue(person.is_human_controlled)
        orig_pos = h_char.pos
        orig_gold = h_char.gold
        sim.run_ticks(50)

        # AI never moved or spent gold of human avatar
        self.assertEqual(h_char.pos, orig_pos)
        self.assertEqual(h_char.gold, orig_gold)
        self.assertTrue(sim.ledger.is_conserved(sim.total_circulating_gold()))

        # Explicit 1-tile move works; teleport jump > 1 tile is rejected
        self.assertFalse(sim.execute_human_move(h_char.char_id, (orig_pos[0] + 5, orig_pos[1])))
        self.assertTrue(sim.execute_human_move(h_char.char_id, (orig_pos[0] + 1, orig_pos[1])))
        sim.db.close()

    def test_sqlite_file_wal_and_checkpoints(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_file = str(Path(tmpdir) / "everfeld_test.sqlite3")
            cfg = WorldConfig(seed=17, population_size=16, ticks_per_simulated_hour=18, db_path=db_file)
            sim = WorldSimulation(cfg)
            sim.run_hours(6)
            snap = sim.summary()
            sim.db.save_checkpoint("hour_6", sim.tick, snap)

            loaded = sim.db.load_checkpoint("hour_6")
            self.assertIsNotNone(loaded)
            loaded_tick, loaded_payload = loaded
            self.assertEqual(loaded_tick, sim.tick)
            self.assertEqual(loaded_payload["circulating_gold"], snap["circulating_gold"])

            leaders = sim.db.top_characters(limit=5)
            self.assertEqual(len(leaders), 5)
            sim.db.close()


if __name__ == "__main__":
    unittest.main()
