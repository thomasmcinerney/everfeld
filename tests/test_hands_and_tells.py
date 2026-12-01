"""Tests for human reaction distributions, click scatter, QWERTY typos, and minor safety."""

from __future__ import annotations

import random
import statistics
import unittest

from everfeld.hands import (
    HUMAN_REACTION_FLOOR_MS,
    AttentionState,
    compose_chat_line,
    draw_reaction_ms,
    scatter_target_cell,
)
from everfeld.person import generate_person


class HandsAndAntiTellTests(unittest.TestCase):
    def test_reaction_delays_never_zero_tick_and_shift_with_attention(self) -> None:
        rng = random.Random(11)
        person = generate_person(0, rng)
        focused = [
            draw_reaction_ms(person, 0.75, AttentionState.FOCUSED, 10.0, rng)[0]
            for _ in range(80)
        ]
        distracted = [
            draw_reaction_ms(person, 0.75, AttentionState.DISTRACTED, 10.0, rng)[0]
            for _ in range(80)
        ]
        self.assertGreaterEqual(min(focused), HUMAN_REACTION_FLOOR_MS + person.base_ping_ms)
        self.assertGreater(statistics.pstdev(focused), 20.0)
        self.assertGreater(statistics.mean(distracted), statistics.mean(focused) * 2.0)

    def test_click_scatter_stays_on_walkable_cells(self) -> None:
        rng = random.Random(3)
        walkable = {(5, 5), (5, 6), (6, 5)}
        landed = {
            scatter_target_cell((5, 5), lambda c: c in walkable, skill_now=0.15, under_pressure=True, rng=rng)
            for _ in range(50)
        }
        self.assertTrue(landed.issubset(walkable))
        self.assertGreater(len(landed), 1)

    def test_minor_safety_blocks_romantic_chat(self) -> None:
        rng = random.Random(99)
        person = generate_person(1, rng)
        person.age = 16
        self.assertTrue(person.is_minor)
        spoken, ticks, blocked = compose_chat_line(person, "hey cute wanna marry in town", rng)
        self.assertTrue(blocked)
        self.assertEqual(spoken, "")
        self.assertEqual(ticks, 0)

        ok_text, ok_ticks, ok_blocked = compose_chat_line(person, "anyone farming cinder cavern", rng)
        self.assertFalse(ok_blocked)
        self.assertTrue(len(ok_text) > 0)
        self.assertGreaterEqual(ok_ticks, 3)


if __name__ == "__main__":
    unittest.main()
