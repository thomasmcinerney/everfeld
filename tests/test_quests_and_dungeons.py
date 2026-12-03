"""Tests for quest chains, repeatable contracts, faction standings, and procedural dungeons."""

from __future__ import annotations

import random
import unittest

from everfeld.dungeons import (
    DungeonDifficulty,
    DungeonTheme,
    generate_dungeon_instance,
)
from everfeld.items import Inventory
from everfeld.quests import (
    QUEST_CATALOG,
    FactionId,
    QuestJournal,
    ReputationTier,
)
from everfeld.stats import CharacterClass


class TestQuestsAndFactions(unittest.TestCase):
    def test_quest_chain_prerequisites_delivery_and_reputation(self) -> None:
        journal = QuestJournal()
        inv = Inventory(max_weight=600)

        # Cannot accept step 2 before completing step 1
        self.assertFalse(journal.accept_quest("meadow_patrol_2", level=15, current_tick=1))
        self.assertTrue(journal.accept_quest("meadow_patrol_1", level=5, current_tick=1))

        journal.record_zone_visit("sunmeadow")
        journal.record_kill("meadow_sprite", 5)
        self.assertIn("meadow_patrol_1", journal.ready_quest_ids(inv))

        reward1 = journal.turn_in_quest("meadow_patrol_1", inv, current_tick=40)
        self.assertIsNotNone(reward1)
        self.assertEqual(reward1.faction, FactionId.HAVEN_GUARD)
        self.assertGreater(inv.count("crimson_vial"), 0)
        self.assertTrue(journal.has_completed("meadow_patrol_1"))

        # Prerequisite now unlocked; test item delivery objective
        self.assertTrue(journal.accept_quest("meadow_patrol_2", level=10, current_tick=45))
        journal.record_kill("sun_stag", 6)
        self.assertNotIn("meadow_patrol_2", journal.ready_quest_ids(inv))
        inv.add("wild_venison", 2)
        self.assertIn("meadow_patrol_2", journal.ready_quest_ids(inv))

        reward2 = journal.turn_in_quest("meadow_patrol_2", inv, current_tick=80)
        self.assertIsNotNone(reward2)
        self.assertEqual(inv.count("wild_venison"), 0)

    def test_repeatable_contract_cooldown_and_serialization(self) -> None:
        journal = QuestJournal()
        inv = Inventory(max_weight=600)
        self.assertTrue(journal.accept_quest("contract_ore_supply", level=15, current_tick=10))
        journal.record_gather("copper_ore", 5)
        rw = journal.turn_in_quest("contract_ore_supply", inv, current_tick=50)
        self.assertIsNotNone(rw)

        # Blocked during cooldown, re-accepable after cooldown_ticks
        cd = QUEST_CATALOG["contract_ore_supply"].cooldown_ticks
        self.assertFalse(journal.accept_quest("contract_ore_supply", level=15, current_tick=50 + cd - 1))
        self.assertTrue(journal.accept_quest("contract_ore_supply", level=15, current_tick=50 + cd + 1))

        # Reputation tiers & round-trip dict serialization
        journal.factions.add_standing(FactionId.MERCHANT_LEAGUE, 15000)
        self.assertEqual(journal.factions.tier(FactionId.MERCHANT_LEAGUE), ReputationTier.EXALTED)
        self.assertGreater(journal.factions.best_merchant_discount(), 0.10)

        restored = QuestJournal.from_dict(journal.as_dict())
        self.assertEqual(restored.factions.tier(FactionId.MERCHANT_LEAGUE), ReputationTier.EXALTED)
        self.assertIn("contract_ore_supply", restored.active)


class TestProceduralDungeons(unittest.TestCase):
    def test_dungeon_connectivity_lever_traps_shrine_and_boss_phases(self) -> None:
        rng = random.Random(202)
        for theme in DungeonTheme:
            inst = generate_dungeon_instance(
                instance_uid=f"test_{theme.value}",
                theme=theme,
                difficulty=DungeonDifficulty.HEROIC,
                seed=909,
                created_tick=0,
                party_char_ids=["p1", "p2"],
            )
            self.assertTrue(inst.verify_connectivity())
            self.assertFalse(inst.gate_unlocked)

            # Boss gate is sealed until lever is pulled
            boss_center = inst.rooms[5].center
            gx, gy = inst.boss_gate_pos
            self.assertFalse(inst.gmap.is_walkable((gx, gy)))
            self.assertTrue(inst.pull_lever())
            self.assertTrue(inst.gmap.is_walkable((gx, gy)))
            self.assertTrue(len(inst.gmap.find_path(inst.gmap.spawn_point, boss_center, max_expansions=1200)) > 0)

            # Shrine grants one-time restoration
            h1, m1 = inst.activate_shrine()
            self.assertGreater(h1, 0)
            self.assertGreater(m1, 0)
            self.assertEqual(inst.activate_shrine(), (0, 0))

            # Trap disarm roll works
            if inst.traps:
                tid = next(iter(inst.traps.keys()))
                disarmed, backfire = inst.attempt_disarm_trap(tid, CharacterClass.ROGUE, 85, 85, rng)
                self.assertFalse(inst.traps[tid].armed)
                self.assertTrue(disarmed or backfire > 0)

            # Boss phase shifts at <= 65% and <= 30% HP, and unlocks chest 2 on defeat
            boss = inst.gmap.mobs[inst.boss_instance_id]
            inv = Inventory(max_weight=900)
            self.assertEqual(inst.open_chest(2, inv, rng), [])  # Locked before boss defeat

            boss.hp = int(boss.template.max_hp * 0.55)
            adds_p2 = inst.step_boss_mechanics(current_tick=20, rng=rng)
            self.assertEqual(inst.boss_state.phase, 2)
            self.assertEqual(adds_p2, 1)

            boss.hp = int(boss.template.max_hp * 0.20)
            adds_p3 = inst.step_boss_mechanics(current_tick=40, rng=rng)
            self.assertEqual(inst.boss_state.phase, 3)
            self.assertEqual(adds_p3, 1)

            boss.hp = 0
            boss.alive = False
            inst.step_boss_mechanics(current_tick=60, rng=rng)
            self.assertTrue(inst.completed)
            loot = inst.open_chest(2, inv, rng)
            self.assertTrue(len(loot) >= 1)


if __name__ == "__main__":
    unittest.main()
