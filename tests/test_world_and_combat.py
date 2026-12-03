"""Tests for 2D zone maps, A* terrain pathfinding, LOS occlusion, and tactical combat."""

from __future__ import annotations

import random
import unittest

from everfeld.combat import (
    choose_offensive_skill_for_turn,
    distribute_kill_rewards,
    resolve_attack_against_mob,
    resolve_mob_retaliation,
    step_mob_ai_movement,
    tick_mob_statuses,
)
from everfeld.items import Inventory
from everfeld.skills import SKILL_CATALOG, SkillBook
from everfeld.stats import (
    CharacterClass,
    Element,
    StatBlock,
    StatusEffect,
    derive_combat_stats,
)
from everfeld.world import (
    MOB_TEMPLATES,
    GameMap,
    MobInstance,
    TerrainType,
    build_default_maps,
)


class TestWorldMapsAndPathfinding(unittest.TestCase):
    def test_default_world_zones_and_portals(self) -> None:
        maps = build_default_maps(random.Random(12))
        self.assertEqual(len(maps), 8)
        self.assertTrue(maps["haven"].is_safe_zone)
        self.assertGreaterEqual(len(maps["haven"].market_row_cells), 20)

        for mid, gm in maps.items():
            self.assertTrue(gm.is_walkable(gm.spawn_point), f"Spawn blocked in {mid}")
            for portal in gm.portals.values():
                self.assertIn(portal.dst_map, maps)
                dst_gm = maps[portal.dst_map]
                self.assertTrue(dst_gm.is_walkable(portal.dst_pos))

    def test_astar_prefers_faster_road_over_mud_and_avoids_walls(self) -> None:
        gm = GameMap("path_test", "Path Test", 24, 16, default_terrain=TerrainType.MUD)
        gm.spawn_point = (2, 2)
        # Paint fast road along y=4 and wall barrier at x=12 with gap at (12, 4)
        gm.paint_rect(2, 4, 20, 4, TerrainType.ROAD)
        gm.add_wall_line((12, 1), (12, 14), gap_at=(12, 4))

        path = gm.find_path((3, 8), (18, 8), max_expansions=500)
        self.assertTrue(len(path) > 0)
        self.assertEqual(path[-1], (18, 8))
        self.assertIn((12, 4), path)
        for step in path:
            self.assertTrue(gm.is_walkable(step))

    def test_screen_snapshot_los_and_loot_ownership(self) -> None:
        gm = GameMap("snap_test", "Snap Test", 22, 16, default_terrain=TerrainType.STONE)
        gm.spawn_point = (2, 2)
        gm.add_wall_line((11, 1), (11, 14))
        gm.mobs[1] = MobInstance(1, MOB_TEMPLATES["meadow_sprite"], (7, 8), (7, 8), 240)
        gm.mobs[2] = MobInstance(2, MOB_TEMPLATES["meadow_sprite"], (15, 8), (15, 8), 240)

        snap = gm.capture_screen("c1", (4, 8), current_tick=5, radius=13)
        vis_ids = [m.instance_id for m in snap.visible_mobs]
        self.assertEqual(vis_ids, [1])

        loot = gm.drop_loot("iron_ore", 3, (5, 8), owner_char_id="c1", current_tick=10, owner_lock_ticks=50)
        self.assertIsNone(gm.claim_ground_loot(loot.loot_id, "c2", (5, 8), current_tick=25))
        claimed = gm.claim_ground_loot(loot.loot_id, "c1", (5, 8), current_tick=25)
        self.assertIsNotNone(claimed)
        self.assertEqual(claimed.qty, 3)


class TestCombatEngine(unittest.TestCase):
    def test_player_skill_attack_threat_dot_and_rewards(self) -> None:
        rng = random.Random(88)
        gm = GameMap("arena", "Arena", 20, 20)
        mob = MobInstance(1, MOB_TEMPLATES["timber_prowler"], (10, 10), (10, 10), hp=400)
        gm.mobs[1] = mob

        sblock = StatBlock(strength=65, agility=70, vitality=40, dexterity=65, spirit=30)
        derived = derive_combat_stats(CharacterClass.ROGUE, 45, 25, sblock, weapon_power=75)
        book = SkillBook({"viper_fang": 5, "shadow_lunge": 4})

        picked = choose_offensive_skill_for_turn(
            CharacterClass.ROGUE, book, current_mana=50, current_stamina=100, nearby_enemy_count=1, now_ms=1000
        )
        self.assertIsNotNone(picked)

        # Attack until mob is defeated
        killed = False
        for tick in range(1, 25):
            ev = resolve_attack_against_mob(
                tick=tick,
                attacker_char_id="rogue_1",
                attacker_level=45,
                derived=derived,
                weapon_type="dagger",
                attack_element=Element.SHADOW,
                mob=mob,
                rng=rng,
                skill=SKILL_CATALOG["viper_fang"],
                skill_book=book,
                flanking_bonus=True,
            )
            if ev.killed_target:
                killed = True
                break

        self.assertTrue(killed)
        self.assertFalse(mob.alive)
        self.assertEqual(mob.target_char_id, "rogue_1")

        xp_shares, bounty, _ = distribute_kill_rewards(
            mob, "rogue_1", ["rogue_1", "cleric_2"], 1.0, 1.0, gm, current_tick=30, rng=rng
        )
        self.assertEqual(set(xp_shares.keys()), {"rogue_1", "cleric_2"})
        self.assertGreater(bounty, 0)

    def test_mob_dot_tick_ai_leash_and_retaliation(self) -> None:
        rng = random.Random(33)
        gm = GameMap("wilds", "Wilds", 30, 30)
        mob = MobInstance(1, MOB_TEMPLATES["cinder_stalker"], (25, 25), (6, 6), hp=120)
        mob.active_statuses[StatusEffect.BURN] = (50, "mage_1")
        gm.mobs[1] = mob

        # Pulled > 16 tiles from home (6, 6) -> leashes toward home and clears aggro
        mob.target_char_id = "mage_1"
        res = step_mob_ai_movement(10, gm, mob, {"mage_1": (26, 25)}, rng)
        self.assertIsNone(res)
        self.assertIsNone(mob.target_char_id)

        # DoT tick on multiple of 10 can finish low-HP mob
        mob.hp = 30
        killed_dot, killer_id, dot_dmg = tick_mob_statuses(mob, current_tick=20)
        self.assertTrue(killed_dot)
        self.assertEqual(killer_id, "mage_1")
        self.assertGreater(dot_dmg, 0)

        # Live mob retaliation respects stun
        boss = MobInstance(2, MOB_TEMPLATES["sovereign_world_boss"], (10, 10), (10, 10), hp=145000)
        boss.active_statuses[StatusEffect.STUN] = (40, "war_1")
        d_def = derive_combat_stats(CharacterClass.WARRIOR, 80, 40, StatBlock(vitality=80, strength=70))
        dmg_stunned, _ = resolve_mob_retaliation(
            25, boss, "war_1", 80, d_def, StatBlock(vitality=80), False, 0.15, rng
        )
        self.assertEqual(dmg_stunned, 0)


if __name__ == "__main__":
    unittest.main()
