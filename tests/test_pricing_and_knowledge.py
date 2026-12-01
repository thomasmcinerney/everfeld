"""Tests for decentralized street-price beliefs, asking-price temperaments, and epistemic rules."""

from __future__ import annotations

import inspect
import unittest

from everfeld.knowledge import (
    TEMPERAMENTS,
    VENDING_MAX_PRICE,
    PriceBelief,
    ask_price,
    price_panic,
    price_round,
    price_stubborn,
    price_typo,
    price_undercut,
)


class _ScriptedRng:
    def __init__(self, values):
        self._vals = list(values)

    def random(self) -> float:
        return self._vals.pop(0) if self._vals else 0.5


class PricingAndKnowledgeTests(unittest.TestCase):
    def test_temperament_tuple_and_no_market_summary_parameter(self) -> None:
        self.assertEqual(TEMPERAMENTS, ("undercut", "round", "stubborn", "panic", "joke"))
        params = set(inspect.signature(ask_price).parameters)
        for forbidden in ("market", "summary", "daily", "worth"):
            self.assertNotIn(forbidden, params)

    def test_undercut_ignores_obvious_typo_and_respects_npc_floor(self) -> None:
        self.assertEqual(price_undercut(8_000, 5_000, npc_sell=100), 4_999)
        self.assertEqual(price_undercut(8_000, 100, npc_sell=100), 8_000)
        self.assertEqual(price_undercut(50, None, npc_sell=100), 100)

    def test_stubborn_panic_round_and_forced_joke_typo(self) -> None:
        self.assertGreater(price_stubborn(1_000, greed=1.0), price_stubborn(1_000, greed=0.0))
        self.assertEqual(price_round(2_600), 2_500)
        self.assertLess(price_panic(10_000, unsold_days=5, npc_sell=500), 7_000)
        self.assertEqual(price_typo(100_000), 10_000)

        belief = PriceBelief(value=80_000, confidence=0.9, updated_day=0)
        joke = ask_price(belief, "stubborn", day=0, greed=0.5, npc_sell=10_000, rng=_ScriptedRng([0.1]), force="joke")
        self.assertTrue(joke.joke)
        self.assertEqual(joke.price, 1)

        cap_joke = ask_price(belief, "joke", day=0, greed=0.5, npc_sell=100, rng=_ScriptedRng([0.95]), force="joke")
        self.assertEqual(cap_joke.price, VENDING_MAX_PRICE)

        typo = ask_price(belief, "round", day=0, greed=0.5, npc_sell=10, rng=_ScriptedRng([]), force="typo")
        self.assertTrue(typo.typo)
        self.assertEqual(typo.price, 8_000)


if __name__ == "__main__":
    unittest.main()
