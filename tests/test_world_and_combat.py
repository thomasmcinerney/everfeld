"""Tests for map occlusion, screen-bounded snapshots, card slotting, and human resident isolation."""

from __future__ import annotations

import random
import unittest

from everfeld.items import EquipSlot, Inventory
from everfeld.sim import WorldConfig, WorldSimulation
from everfeld.world import GameMap


class WorldAndCombatTests(unittest.TestCase):
    def test_wall_blocks_line_of_sight_and_hides_exact_monster_hp(self) -> None:
        rows = [
            "#########",
            "#...#...#",
            "#...#...#",
            "#########",
        ]
        gm = GameMap("corridor", rows, [("sproutling", 1)])
        gm.populate_spawns(random.Random(1))
        mob = next(iter(gm.mobs.values()))
        mob.pos = (6, 1)
        vis = gm.visible_from((2, 1), radius=8)
        self.assertNotIn((6, 1), vis)

        sim = WorldSimulation(WorldConfig(seed=5, population_size=12))
        any_sess = next(s for s in sim.sessions.values() if not s.is_autotrade)
        snap = sim.build_screen_snapshot(any_sess)
        for vm in snap.mobs:
            self.assertFalse(hasattr(vm, "hp"))
            self.assertIn(vm.health_band, {"healthy", "wounded", "critical"})
        sim.db.close()

    def test_card_slotting_respects_slot_capacity_and_equipment_type(self) -> None:
        inv = Inventory()
        sword = inv.add("tideblade")  # 2 weapon slots
        armor_card = inv.add("frostward_card")  # armor card -> cannot slot into weapon
        wep_card_1 = inv.add("cinderhound_card")
        wep_card_2 = inv.add("abyssal_knight_card")
        wep_card_3 = inv.add("cinderhound_card")

        self.assertFalse(inv.slot_card(sword.uid, armor_card.uid))
        self.assertTrue(inv.slot_card(sword.uid, wep_card_1.uid))
        self.assertTrue(inv.slot_card(sword.uid, wep_card_2.uid))
        self.assertFalse(inv.slot_card(sword.uid, wep_card_3.uid))
        inv.equip(sword.uid)
        self.assertEqual(len(inv.equipped_item(EquipSlot.WEAPON).cards), 2)

    def test_human_resident_session_is_never_moved_by_bot_scheduler(self) -> None:
        sim = WorldSimulation(WorldConfig(seed=19, population_size=20))
        human = sim.spawn_human_resident(name="Thomas", map_id="haven", pos=(7, 5))
        sim.run(ticks=60)
        self.assertEqual(human.pos, (7, 5))
        self.assertEqual(human.map_id, "haven")
        self.assertEqual(human.activity, "client_controlled")
        sim.db.close()


if __name__ == "__main__":
    unittest.main()
