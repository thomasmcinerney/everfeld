"""Tests for 255/120 stat budgets, step costs, ASPD/cast caps, and status immunity breakpoints."""

from __future__ import annotations

import random
import unittest

from everfeld.stats import (
    ASPD_CAP,
    BUILD_TEMPLATES,
    JobClass,
    StatName,
    StatusEffect,
    allocate_stats_for_character,
    calc_aspd,
    effective_cast_ms,
    hit_chance,
    stat_budget_at_level,
    status_land_probability,
    total_cost_for_stat,
)


class StatsAndBreakpointsTests(unittest.TestCase):
    def test_exact_255_stat_step_costs_and_budgets(self) -> None:
        self.assertEqual(total_cost_for_stat(99), 628)
        self.assertEqual(total_cost_for_stat(150), 1334)
        self.assertEqual(total_cost_for_stat(200), 2279)
        self.assertEqual(total_cost_for_stat(255), 3608)

        normal_255 = stat_budget_at_level(255, ascended=False)
        ascended_255 = stat_budget_at_level(255, ascended=True)
        self.assertEqual(normal_255, 7141)
        self.assertEqual(ascended_255, 7193)
        # Two stats at 255 require 7,216 points — deliberately just out of reach!
        self.assertGreater(2 * total_cost_for_stat(255), ascended_255)

    def test_instant_cast_and_aspd_cap(self) -> None:
        self.assertGreater(effective_cast_ms(3000, 149), 0)
        self.assertEqual(effective_cast_ms(3000, 150), 0)
        self.assertEqual(effective_cast_ms(3000, 220), 0)

        self.assertEqual(calc_aspd(168, total_agi=255, total_dex=180, haste_pct=0.25), ASPD_CAP)

    def test_uneven_status_immunity_thresholds(self) -> None:
        self.assertGreater(status_land_probability(StatusEffect.STUN, 0.6, total_vit=99, total_int=1, total_luk=1), 0.0)
        self.assertEqual(status_land_probability(StatusEffect.STUN, 0.6, total_vit=100, total_int=1, total_luk=1), 0.0)
        self.assertEqual(status_land_probability(StatusEffect.SLEEP, 0.6, total_vit=1, total_int=100, total_luk=1), 0.0)

        # Curse still lands at LUK 150; zero only at LUK 255.
        self.assertGreater(status_land_probability(StatusEffect.CURSE, 0.6, 1, 1, 150), 0.0)
        self.assertEqual(status_land_probability(StatusEffect.CURSE, 0.6, 1, 1, 255), 0.0)

        # Blind stops on VIT+INT >= 200 pairs when both >= 1, not when one is 0.
        self.assertEqual(status_land_probability(StatusEffect.BLIND, 0.6, 100, 100, 1), 0.0)
        self.assertEqual(status_land_probability(StatusEffect.BLIND, 0.6, 255, 1, 1), 0.0)

        # Freeze still lands at 255 INT unless unfrozen card is slotted.
        self.assertGreater(status_land_probability(StatusEffect.FREEZE, 0.6, 1, 255, 1, unfrozen_card=False), 0.0)
        self.assertEqual(status_land_probability(StatusEffect.FREEZE, 0.6, 1, 1, 1, unfrozen_card=True), 0.0)

    def test_equal_hit_and_flee_lands_82_percent_and_allocation_never_exceeds_budget(self) -> None:
        self.assertAlmostEqual(hit_chance(400, 400), 0.82, places=2)
        tmpl = BUILD_TEMPLATES[JobClass.VANGUARD][0]
        block, rem = allocate_stats_for_character(255, True, tmpl, knowledge=0.90, rng=random.Random(7))
        self.assertGreaterEqual(rem, 0)
        self.assertEqual(block.points_spent() + rem, 7193)
        self.assertEqual(block.get(StatName.STR), 255)


if __name__ == "__main__":
    unittest.main()
