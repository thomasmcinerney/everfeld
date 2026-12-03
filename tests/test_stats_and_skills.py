"""Tests for attribute budgets, derived combat ratings, status resistances, skills, and AoE shapes."""

from __future__ import annotations

import random
import unittest

from everfeld.skills import (
    SKILL_CATALOG,
    ActiveAuraSet,
    AuraSpec,
    SkillBook,
    TargetType,
    compute_aoe_footprint,
)
from everfeld.stats import (
    ATTACK_SPEED_CAP,
    BUILD_ARCHETYPES,
    INSTANT_CAST_DEXTERITY,
    LEVEL_CAP,
    MASTERY_CAP,
    STAT_CAP,
    CharacterClass,
    CreatureSize,
    Element,
    StatBlock,
    StatName,
    StatusEffect,
    allocate_stats_for_character,
    armor_mitigation_factor,
    cast_time_multiplier,
    derive_combat_stats,
    elemental_multiplier,
    hit_probability,
    mastery_xp_for_next_rank,
    stat_budget_at_level,
    status_land_probability,
    step_stat_cost,
    swing_interval_ms,
    total_cost_for_stat,
    weapon_size_multiplier,
    xp_for_next_level,
)


class TestStatsAndFormulas(unittest.TestCase):
    def test_level_and_mastery_xp_monotonic(self) -> None:
        prev_xp = 0
        for lv in range(1, LEVEL_CAP + 1):
            cur = xp_for_next_level(lv)
            self.assertGreater(cur, prev_xp)
            prev_xp = cur

        prev_mxp = 0
        for mr in range(1, MASTERY_CAP + 1):
            cur_m = mastery_xp_for_next_rank(mr)
            self.assertGreater(cur_m, prev_mxp)
            prev_mxp = cur_m

    def test_stat_point_stepping_and_allocation_budget(self) -> None:
        self.assertEqual(step_stat_cost(1), 2)
        self.assertEqual(step_stat_cost(13), 3)
        self.assertEqual(total_cost_for_stat(1), 0)
        self.assertGreater(total_cost_for_stat(60), total_cost_for_stat(30))

        rng = random.Random(101)
        for arch in BUILD_ARCHETYPES:
            budget = stat_budget_at_level(75, veteran=True)
            block, unspent = allocate_stats_for_character(75, arch, rng, veteran=True, imperfection=0.04)
            self.assertEqual(block.spent_points() + unspent, budget)
            for st in StatName:
                self.assertGreaterEqual(block.get(st), 1)
                self.assertLessEqual(block.get(st), STAT_CAP)

    def test_derived_stats_and_caps(self) -> None:
        high_stats = StatBlock(
            strength=95,
            agility=110,
            vitality=85,
            intellect=95,
            dexterity=100,
            spirit=70,
        )
        derived = derive_combat_stats(
            char_class=CharacterClass.RANGER,
            level=90,
            mastery_rank=45,
            base_stats=high_stats,
            weapon_power=95,
            weapon_speed=145,
            haste_pct=0.35,
            is_ranged_weapon=True,
        )
        self.assertLessEqual(derived.attack_speed, ATTACK_SPEED_CAP)
        self.assertEqual(derived.cast_time_scale, 0.0)
        self.assertGreaterEqual(swing_interval_ms(derived.attack_speed), 240)
        self.assertEqual(cast_time_multiplier(INSTANT_CAST_DEXTERITY, 0), 0.0)
        self.assertGreater(cast_time_multiplier(30, 10), 0.5)

    def test_hit_armor_element_and_status_resistances(self) -> None:
        self.assertGreater(hit_probability(300, 200), hit_probability(200, 300))
        self.assertGreaterEqual(hit_probability(50, 900), 0.08)
        self.assertLessEqual(hit_probability(900, 50), 0.98)

        self.assertLess(armor_mitigation_factor(180, attacker_level=50), armor_mitigation_factor(20, attacker_level=50))
        self.assertGreater(elemental_multiplier(Element.FIRE, Element.FROST), 1.2)
        self.assertLess(elemental_multiplier(Element.FIRE, Element.FIRE), 0.6)
        self.assertGreater(weapon_size_multiplier("spear", CreatureSize.LARGE), weapon_size_multiplier("dagger", CreatureSize.LARGE))

        # Full vitality immunity at 90+ against stun
        self.assertEqual(status_land_probability(StatusEffect.STUN, 0.60, 92, 10, 10), 0.0)
        # Chill ward rune grants full chill immunity
        self.assertEqual(
            status_land_probability(StatusEffect.CHILL, 0.80, 20, 20, 20, chill_ward_rune=True),
            0.0,
        )
        # Diminishing returns halves crowd-control chance per stack
        p0 = status_land_probability(StatusEffect.STUN, 0.60, 30, 30, 30, diminishing_stacks=0)
        p1 = status_land_probability(StatusEffect.STUN, 0.60, 30, 30, 30, diminishing_stacks=1)
        self.assertAlmostEqual(p1, p0 * 0.5, places=3)


class TestSkillsAndAuras(unittest.TestCase):
    def test_skill_learning_prerequisites_and_combos(self) -> None:
        book = SkillBook()
        # Cannot learn sweeping_cleave before shield_bash or below mastery rank 6
        self.assertFalse(book.learn("sweeping_cleave", CharacterClass.WARRIOR, mastery_rank=10))
        self.assertTrue(book.learn("shield_bash", CharacterClass.WARRIOR, mastery_rank=2))
        self.assertFalse(book.learn("sweeping_cleave", CharacterClass.WARRIOR, mastery_rank=4))
        self.assertTrue(book.learn("sweeping_cleave", CharacterClass.WARRIOR, mastery_rank=8))

        derived = derive_combat_stats(CharacterClass.WARRIOR, 40, 15, StatBlock(strength=60, dexterity=35))
        cleave = SKILL_CATALOG["sweeping_cleave"]
        bash = SKILL_CATALOG["shield_bash"]

        base_mag = book.compute_skill_magnitude(cleave, derived, now_ms=1000)
        book.trigger_cooldown(bash, derived, now_ms=2000)
        combo_mag = book.compute_skill_magnitude(cleave, derived, now_ms=4000)
        self.assertGreater(combo_mag, base_mag)
        self.assertFalse(book.is_ready("shield_bash", now_ms=2200))
        self.assertTrue(book.is_ready("shield_bash", now_ms=9000))

    def test_aoe_footprints_and_aura_ticking(self) -> None:
        circle = compute_aoe_footprint((10, 10), (14, 10), TargetType.GROUND_AOE, radius=2, max_range=6)
        self.assertIn((14, 10), circle)
        self.assertGreater(len(circle), 9)

        line = compute_aoe_footprint((5, 5), (10, 5), TargetType.LINE_PIERCE, radius=1, max_range=5)
        self.assertEqual(line, [(6, 5), (7, 5), (8, 5), (9, 5), (10, 5)])

        cone = compute_aoe_footprint((10, 10), (12, 10), TargetType.CONE_FRONT, radius=2, max_range=2)
        self.assertIn((11, 10), cone)
        self.assertNotIn((8, 10), cone)

        auras = ActiveAuraSet()
        spec = AuraSpec("regen_test", "Regen", duration_ticks=20, armor_bonus=15, periodic_heal=30)
        auras.apply(spec, "c_1")
        self.assertEqual(auras.aggregate_modifiers()["armor_bonus"], 15.0)

        total_heal = 0
        for _ in range(20):
            h, _ = auras.step_tick()
            total_heal += h
        self.assertEqual(total_heal, 60)
        self.assertFalse(auras.has("regen_test"))


if __name__ == "__main__":
    unittest.main()
