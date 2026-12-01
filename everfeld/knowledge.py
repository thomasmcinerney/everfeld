"""Subjective player knowledge and decentralized street-price belief pricing."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Dict, Optional, Set, Tuple

VENDING_MAX_PRICE = 999_999_999
TEMPERAMENTS: Tuple[str, ...] = ("undercut", "round", "stubborn", "panic", "joke")


@dataclass
class PriceBelief:
    value: int
    confidence: float
    updated_day: int

    def decayed_confidence(self, current_day: int, half_life: float = 20.0) -> float:
        age = max(0, current_day - self.updated_day)
        if age == 0 or half_life <= 0:
            return self.confidence
        return round(self.confidence * (0.5 ** (age / half_life)), 4)


@dataclass(frozen=True)
class PriceQuote:
    price: int
    temperament: str
    typo: bool = False
    joke: bool = False


def price_undercut(believed_value: int, lowest_seen: Optional[int], npc_sell: int) -> int:
    floor = max(1, npc_sell)
    if lowest_seen is not None and lowest_seen >= max(floor, int(believed_value * 0.25)):
        # Undercut credible street competition by 1, ignoring 10x-off typos.
        return max(floor, lowest_seen - 1)
    return max(floor, believed_value)


def price_round(believed_value: int) -> int:
    if believed_value < 100:
        return max(1, (believed_value // 10) * 10 or believed_value)
    magnitude = 10 ** int(math.log10(believed_value))
    half_step = max(10, magnitude // 4 if believed_value < 5_000 else magnitude // 2)
    return max(1, int(round(believed_value / half_step)) * half_step)


def price_stubborn(believed_value: int, greed: float) -> int:
    multiplier = 1.22 + max(0.0, min(1.0, greed)) * 0.55
    return max(1, int(round(believed_value * multiplier)))


def price_panic(believed_value: int, unsold_days: int, npc_sell: int) -> int:
    floor = max(1, npc_sell)
    if unsold_days <= 2:
        return max(floor, int(round(believed_value * 0.96)))
    drop = max(0.30, 1.0 - 0.11 * unsold_days)
    return max(floor, int(round(believed_value * drop)))


def price_joke(rng) -> int:
    roll = rng.random()
    if roll < 0.35:
        return 1
    if roll < 0.75:
        return 111_111
    return VENDING_MAX_PRICE


def price_typo(intended_price: int) -> int:
    return max(1, intended_price // 10)


def ask_price(
    belief: PriceBelief,
    temperament: str,
    *,
    day: int,
    greed: float,
    half_life: float = 20.0,
    npc_sell: int = 1,
    lowest_seen: Optional[int] = None,
    unsold_days: int = 0,
    rng,
    force: Optional[str] = None,
) -> PriceQuote:
    """Quote an asking price from one seller's personal belief and street sightings only."""
    _ = belief.decayed_confidence(day, half_life=half_life)
    if force == "joke" or (force is None and temperament == "joke" and rng.random() < 0.12):
        return PriceQuote(price=price_joke(rng), temperament=temperament, joke=True)

    base = max(1, belief.value)
    if temperament == "undercut":
        raw = price_undercut(base, lowest_seen, npc_sell=npc_sell)
    elif temperament == "round":
        raw = max(npc_sell, price_round(base))
    elif temperament == "stubborn":
        raw = max(npc_sell, price_stubborn(base, greed=greed))
    elif temperament == "panic":
        raw = price_panic(base, unsold_days=unsold_days, npc_sell=npc_sell)
    else:
        raw = max(npc_sell, price_round(base))

    raw = min(VENDING_MAX_PRICE, max(1, raw))
    if force == "typo" or (force is None and raw >= 1_000 and rng.random() < 0.008):
        return PriceQuote(price=price_typo(raw), temperament=temperament, typo=True)
    return PriceQuote(price=raw, temperament=temperament)


@dataclass
class MobExperience:
    mob_id: str
    kills: int = 0
    deaths: int = 0
    est_hits_to_kill: float = 6.0
    drops_seen: Set[str] = field(default_factory=set)


class KnowledgeStore:
    """Per-person memory of visited maps, fought monsters, and observed vendor prices."""

    def __init__(self, knows_elements: bool = False) -> None:
        self.visited_maps: Set[str] = {"haven"}
        self.knows_elements: bool = knows_elements
        self.mobs: Dict[str, MobExperience] = {}
        self.prices: Dict[str, PriceBelief] = {}

    def record_map_visit(self, map_id: str) -> None:
        self.visited_maps.add(map_id)

    def record_fight(self, mob_id: str, hits_taken: int, won: bool, dropped_item: Optional[str] = None) -> None:
        mem = self.mobs.setdefault(mob_id, MobExperience(mob_id=mob_id))
        if won:
            mem.kills += 1
            mem.est_hits_to_kill = round(0.75 * mem.est_hits_to_kill + 0.25 * max(1, hits_taken), 2)
            if dropped_item:
                mem.drops_seen.add(dropped_item)
        else:
            mem.deaths += 1
            mem.est_hits_to_kill = round(mem.est_hits_to_kill * 1.25, 2)

    def observe_stall_price(self, item_id: str, observed_price: int, npc_sell: int, day: int) -> None:
        if observed_price <= 1 or observed_price >= VENDING_MAX_PRICE:
            return
        cur = self.prices.get(item_id)
        if cur is None:
            self.prices[item_id] = PriceBelief(max(npc_sell, observed_price), 0.55, day)
            return
        # Ignore 10x-off typos when updating belief.
        if observed_price < cur.value * 0.20:
            return
        blended = int(round(0.65 * cur.value + 0.35 * observed_price))
        self.prices[item_id] = PriceBelief(max(npc_sell, blended), min(0.98, round(cur.confidence + 0.08, 4)), day)

    def belief_for_item(self, item_id: str, npc_sell: int, day: int, initial_hint: Optional[int] = None) -> PriceBelief:
        cur = self.prices.get(item_id)
        if cur is not None:
            return cur
        seed_val = initial_hint if initial_hint is not None else max(50, npc_sell * 3)
        seeded = PriceBelief(seed_val, 0.35, day)
        self.prices[item_id] = seeded
        return seeded
