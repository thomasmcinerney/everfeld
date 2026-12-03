"""Tests for subjective ResidentKnowledge, ask_price isolation, HandController latencies, and minor safety."""

from __future__ import annotations

import inspect
import random
import unittest

from everfeld.hands import (
    HUMAN_REACTION_FLOOR_MS,
    HandController,
    contains_unsafe_minor_content,
    enforce_minor_chat_safety,
)
from everfeld.knowledge import (
    TEMPERAMENTS,
    PriceBelief,
    ResidentKnowledge,
    ask_price,
)
from everfeld.world import MarketStall, StallListing


class TestSubjectiveKnowledgeAndPricing(unittest.TestCase):
    def test_ask_price_signature_and_temperament_behaviors(self) -> None:
        sig = inspect.signature(ask_price)
        self.assertEqual(tuple(sig.parameters.keys()), ("belief", "temperament", "rng", "allow_typo"))

        rng = random.Random(404)
        belief = PriceBelief(item_id="cinder_core", low_estimate=350, high_estimate=650)

        for temp in TEMPERAMENTS:
            prices = [ask_price(belief, temp, rng, allow_typo=True) for _ in range(40)]
            self.assertTrue(all(p > 0 for p, _, _ in prices))

        # Stubborn asks higher on average than panic
        stubborn_avg = sum(ask_price(belief, "stubborn", rng, allow_typo=False)[0] for _ in range(30)) / 30.0
        panic_avg = sum(ask_price(belief, "panic", rng, allow_typo=False)[0] for _ in range(30)) / 30.0
        self.assertGreater(stubborn_avg, panic_avg)

    def test_visible_stall_observation_ignores_joke_outliers(self) -> None:
        rng = random.Random(15)
        know = ResidentKnowledge(thrift_trait=0.5)
        b_before = know.belief_for("moonpetal", rng).midpoint()

        joke_stall = MarketStall(
            char_id="s1",
            owner_name="Joker",
            title="Showroom",
            map_id="haven",
            pos=(20, 17),
            listings=[
                StallListing("moonpetal", 1, unit_price=99_999, reference_worth=125, is_joke=True),
                StallListing("moonpetal", 4, unit_price=135, reference_worth=125),
            ],
        )
        know.observe_visible_stalls([joke_stall], rng)
        b_after = know.belief_for("moonpetal", rng).midpoint()
        self.assertLess(b_after, 600.0)
        self.assertGreater(know.evaluate_bargain_score("moonpetal", 60, rng), 1.3)
        self.assertEqual(b_before > 0, True)


class TestHandsAndMinorSafety(unittest.TestCase):
    def test_reaction_latency_floor_and_right_tail(self) -> None:
        rng = random.Random(91)
        hands = HandController(base_ping_ms=42, ping_jitter_ms=10, reaction_skill=0.6, wpm=62, typo_rate=0.08)
        samples = []
        for t in range(300):
            hands.step_session_tick(t, rng)
            samples.append(hands.sample_reaction_ms(rng))

        self.assertGreaterEqual(min(samples), HUMAN_REACTION_FLOOR_MS)
        samples_sorted = sorted(samples)
        median = samples_sorted[len(samples_sorted) // 2]
        p95 = samples_sorted[int(len(samples_sorted) * 0.95)]
        self.assertGreater(p95, median)

    def test_minor_chat_safety_hard_block(self) -> None:
        rng = random.Random(12)
        hands = HandController(wpm=70, typo_rate=0.05)

        self.assertTrue(contains_unsafe_minor_content("hey cutie want to date"))
        self.assertFalse(contains_unsafe_minor_content("pull the cinder stalker by the gate"))

        # Blocked whenever sender or audience has a minor
        self.assertIsNone(enforce_minor_chat_safety("you are my crush", sender_is_minor=True, audience_contains_minor=False))
        self.assertIsNone(enforce_minor_chat_safety("wanna be my gf", sender_is_minor=False, audience_contains_minor=True))

        blocked_utt = hands.compose_chat("hey sweetheart", sender_is_minor=True, audience_contains_minor=False, rng=rng)
        self.assertIsNone(blocked_utt)

        safe_utt = hands.compose_chat("heading to sunmeadow to farm herbs", sender_is_minor=True, audience_contains_minor=True, rng=rng)
        self.assertIsNotNone(safe_utt)
        self.assertGreaterEqual(safe_utt.typing_duration_ms, HUMAN_REACTION_FLOOR_MS + 100)


if __name__ == "__main__":
    unittest.main()
