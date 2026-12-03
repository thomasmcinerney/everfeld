"""Tests for items, equipment durability/repair, rune socketing, blacksmith forging, and crafting."""

from __future__ import annotations

import random
import unittest

from everfeld.crafting import (
    RECIPE_CATALOG,
    RESOURCE_NODE_TEMPLATES,
    CraftQuality,
    ProfessionBook,
    ProfessionType,
    execute_craft,
    harvest_resource_node,
    salvage_equipment,
)
from everfeld.items import (
    ITEM_CATALOG,
    MAX_UPGRADE_LEVEL,
    SAFE_UPGRADE_CAP,
    EquipSlot,
    EquipmentInstance,
    Inventory,
    attempt_forge_upgrade,
    forge_upgrade_fee_and_reagent,
)


class TestItemsAndForging(unittest.TestCase):
    def test_durability_repair_and_rune_sockets(self) -> None:
        sword = EquipmentInstance(item_id="steel_broadsword", durability=120)
        base_ap = sword.effective_attack_power()
        self.assertEqual(sword.repair_cost_gold(), 0)

        sword.apply_wear(120)
        self.assertTrue(sword.is_broken())
        self.assertLess(sword.effective_attack_power(), base_ap)
        cost = sword.repair_full()
        self.assertGreater(cost, 0)
        self.assertFalse(sword.is_broken())
        self.assertEqual(sword.effective_attack_power(), base_ap)

        # Steel broadsword has 2 rune sockets
        self.assertTrue(sword.socket_rune("vigor_rune"))
        self.assertTrue(sword.socket_rune("frostward_rune"))
        self.assertFalse(sword.socket_rune("precision_rune"))
        self.assertTrue(sword.has_chill_ward())

    def test_safe_and_risky_forge_tempering(self) -> None:
        rng = random.Random(77)
        axe = EquipmentInstance(item_id="forgefather_greataxe", durability=170)
        for expected_lv in range(1, SAFE_UPGRADE_CAP + 1):
            fee, reagent = forge_upgrade_fee_and_reagent(axe)
            self.assertEqual(reagent, "obsidian_flux")
            self.assertGreater(fee, 0)
            ok, shattered = attempt_forge_upgrade(axe, rng)
            self.assertTrue(ok)
            self.assertFalse(shattered)
            self.assertEqual(axe.upgrade_level, expected_lv)

        fee_high, reagent_high = forge_upgrade_fee_and_reagent(axe)
        self.assertEqual(reagent_high, "ember_crystal")
        self.assertGreater(fee_high, 200)

        # Run multiple high-tier attempts to confirm upgrade cap and valid failure handling
        outcomes = set()
        for seed in range(30):
            probe = EquipmentInstance(item_id="steel_broadsword", upgrade_level=6, durability=120)
            ok, shattered = attempt_forge_upgrade(probe, random.Random(seed))
            outcomes.add((ok, shattered))
            self.assertLessEqual(probe.upgrade_level, MAX_UPGRADE_LEVEL)
        self.assertIn((True, False), outcomes)
        self.assertTrue((False, True) in outcomes or (False, False) in outcomes)

    def test_inventory_weights_equipping_and_surplus(self) -> None:
        inv = Inventory(max_weight=120)
        self.assertTrue(inv.add("copper_ore", 10))
        self.assertFalse(inv.add("copper_ore", 100))  # Exceeds max_weight

        inv2 = Inventory(max_weight=800)
        inv2.add("bronze_shortsword", 1)
        inv2.add("steel_broadsword", 1)
        inv2.add("vigor_rune", 1)
        # At level 10 only bronze_shortsword meets min_level; at level 30 steel_broadsword wins
        eq10 = inv2.equip_best_for_slot(EquipSlot.WEAPON, level=10)
        self.assertIsNotNone(eq10)
        self.assertEqual(eq10.item_id, "bronze_shortsword")

        eq30 = inv2.equip_best_for_slot(EquipSlot.WEAPON, level=30)
        self.assertIsNotNone(eq30)
        self.assertEqual(eq30.item_id, "steel_broadsword")
        self.assertEqual(inv2.socket_available_runes(), 1)


class TestCraftingAndGathering(unittest.TestCase):
    def test_recipe_crafting_stations_and_quality(self) -> None:
        rng = random.Random(55)
        inv = Inventory(max_weight=900)
        profs = ProfessionBook()
        profs.set_rank(ProfessionType.BLACKSMITHING, 45)

        recipe = RECIPE_CATALOG["forge_steel_broadsword"]
        inv.add("iron_ore", 10)
        inv.add("obsidian_flux", 4)

        # Fails if required forge station is absent
        res_no_station = execute_craft(
            recipe, inv, profs, available_gold=500, crafter_name="Torin",
            spirit_stat=30, rng=rng, available_stations=("hearth",),
        )
        self.assertFalse(res_no_station.succeeded)
        self.assertEqual(res_no_station.reason, "missing_station")

        # Succeeds at forge station and consumes exact reagents
        res_ok = execute_craft(
            recipe, inv, profs, available_gold=500, crafter_name="Torin",
            spirit_stat=45, rng=rng, available_stations=("forge",),
        )
        self.assertTrue(res_ok.succeeded)
        self.assertEqual(inv.count("iron_ore"), 5)
        self.assertEqual(inv.count("obsidian_flux"), 2)
        self.assertEqual(len(inv.gear_bag), 1)
        self.assertEqual(inv.gear_bag[0].crafter_tag, "Torin")
        self.assertIn(res_ok.quality, list(CraftQuality))

    def test_harvesting_and_salvage(self) -> None:
        rng = random.Random(19)
        inv = Inventory(max_weight=600)
        profs = ProfessionBook()
        profs.set_rank(ProfessionType.MINING, 10)

        # Insufficient skill for mythril_outcrop (min_skill 55)
        gained_high, _ = harvest_resource_node(RESOURCE_NODE_TEMPLATES["mythril_outcrop"], inv, profs, rng)
        self.assertEqual(gained_high, [])

        # Harvests copper_vein cleanly
        gained_low, _ = harvest_resource_node(RESOURCE_NODE_TEMPLATES["copper_vein"], inv, profs, rng)
        self.assertTrue(len(gained_low) >= 1)
        self.assertGreater(inv.count("copper_ore"), 0)

        # Salvage tempered epic weapon yields mythril_ore
        epic = EquipmentInstance(item_id="forgefather_greataxe", upgrade_level=5)
        salvaged = salvage_equipment(epic, inv, rng)
        self.assertTrue(any(iid == "mythril_ore" for iid, _ in salvaged))
        self.assertTrue(all(iid in ITEM_CATALOG for iid, _ in salvaged))


if __name__ == "__main__":
    unittest.main()
