"""Subjective resident memory: noisy price beliefs, zone hazard impressions, resource spots, and peer trust."""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from everfeld.items import ITEM_CATALOG, ItemCategory, ItemRarity
from everfeld.world import Coord, MarketStall

TEMPERAMENTS: Tuple[str, ...] = ("undercut", "round", "stubborn", "panic", "joke")

JOKE_FLEX_PRICES: Tuple[int, ...] = (77_777, 88_888, 99_999, 123_456)


@dataclass
class PriceBelief:
    """One resident's subjective, imperfect estimate of what an item trades for."""

    item_id: str
    low_estimate: int
    high_estimate: int
    observed_samples: List[int] = field(default_factory=list)
    last_sold_price: Optional[int] = None
    unsold_cycles: int = 0

    MAX_SAMPLES = 12

    def midpoint(self) -> float:
        base_mid = (self.low_estimate + self.high_estimate) * 0.5
        if not self.observed_samples:
            return max(2.0, base_mid)
        sample_avg = sum(self.observed_samples) / float(len(self.observed_samples))
        weight = min(0.70, len(self.observed_samples) * 0.10)
        blended = base_mid * (1.0 - weight) + sample_avg * weight
        if self.last_sold_price is not None:
            blended = blended * 0.75 + self.last_sold_price * 0.25
        return max(2.0, blended)

    def observe_price(self, unit_price: int, rng: random.Random) -> None:
        """Assimilate a sighted stall listing, ignoring obvious joke outliers."""
        if unit_price <= 0:
            return
        cur_mid = self.midpoint()
        # Ignore absurdly high display prices (> 14x subjective midpoint)
        if unit_price > max(25_000, int(cur_mid * 14.0)):
            return
        # Slight human recall fuzziness (+/- 4%)
        remembered = max(1, int(round(unit_price * rng.uniform(0.96, 1.04))))
        self.observed_samples.append(remembered)
        if len(self.observed_samples) > self.MAX_SAMPLES:
            self.observed_samples = self.observed_samples[-self.MAX_SAMPLES :]
        self.low_estimate = max(1, int(min(self.low_estimate, remembered) * 0.9 + remembered * 0.1))
        self.high_estimate = max(self.low_estimate + 2, int(max(self.high_estimate, remembered) * 0.9 + remembered * 0.1))

    def record_sale(self, unit_price: int) -> None:
        self.last_sold_price = max(1, int(unit_price))
        self.unsold_cycles = 0
        self.low_estimate = max(1, int(self.low_estimate * 0.85 + unit_price * 0.15))
        self.high_estimate = max(self.low_estimate + 2, int(self.high_estimate * 0.85 + unit_price * 0.22))

    def record_unsold(self) -> None:
        self.unsold_cycles += 1
        self.high_estimate = max(self.low_estimate + 2, int(self.high_estimate * 0.94))


def _snap_human_round_price(raw_price: int, rng: random.Random) -> int:
    if raw_price < 25:
        return max(2, int(raw_price))
    psychological = rng.random() < 0.32
    if raw_price < 200:
        step = 10
        snapped = max(10, int(round(raw_price / step)) * step)
        return snapped - 1 if psychological and snapped > 10 else snapped
    if raw_price < 1500:
        step = 50
        snapped = max(50, int(round(raw_price / step)) * step)
        return snapped - 1 if psychological else snapped
    step = 250 if raw_price < 8000 else 500
    snapped = max(step, int(round(raw_price / step)) * step)
    return snapped - 1 if psychological else snapped


def ask_price(
    belief: PriceBelief,
    temperament: str,
    rng: random.Random,
    allow_typo: bool = True,
) -> Tuple[int, bool, bool]:
    """Compute a stall unit ask price strictly from personal `belief` and `temperament`.

    Returns `(unit_price, is_joke, is_typo)`. Takes NO global market or reference value inputs.
    """
    mid = belief.midpoint()
    unsold_discount = max(0.62, 1.0 - belief.unsold_cycles * 0.05)

    if temperament == "joke" and rng.random() < 0.28:
        return rng.choice(JOKE_FLEX_PRICES), True, False

    if temperament == "undercut":
        raw = mid * rng.uniform(0.84, 0.96) * unsold_discount
        chosen = max(2, int(round(raw)))
        if chosen >= 40 and rng.random() < 0.55:
            chosen = max(2, (chosen // 5) * 5 - 1)
    elif temperament == "round":
        raw = mid * rng.uniform(0.92, 1.12) * unsold_discount
        chosen = _snap_human_round_price(int(round(raw)), rng)
    elif temperament == "stubborn":
        stubborn_decay = max(0.88, 1.0 - belief.unsold_cycles * 0.015)
        raw = belief.high_estimate * rng.uniform(1.02, 1.28) * stubborn_decay
        chosen = _snap_human_round_price(int(round(raw)), rng)
    elif temperament == "panic":
        raw = belief.low_estimate * rng.uniform(0.62, 0.86) * unsold_discount
        chosen = max(2, int(round(raw)))
    else:
        raw = mid * rng.uniform(0.90, 1.18) * unsold_discount
        chosen = max(2, int(round(raw)))

    if allow_typo and chosen >= 80 and rng.random() < 0.022:
        fat_finger = max(2, chosen // 10)
        return fat_finger, False, True

    return max(2, chosen), False, False


def build_subjective_initial_belief(item_id: str, thrift_trait: float, rng: random.Random) -> PriceBelief:
    """Form an initial gut-feel price range from item rarity, category, and vendor sellback."""
    defn = ITEM_CATALOG[item_id]
    # Every resident can see an NPC merchant's buyback offer on their own item tooltip,
    # plus rarity intuition — with wide personal spread so no two people agree on exact value.
    vendor_floor = max(4, defn.npc_sell)
    rarity_mult = {
        ItemRarity.COMMON: rng.uniform(1.5, 2.9),
        ItemRarity.UNCOMMON: rng.uniform(1.9, 3.8),
        ItemRarity.RARE: rng.uniform(2.4, 5.2),
        ItemRarity.EPIC: rng.uniform(3.2, 7.5),
        ItemRarity.RELIC: rng.uniform(4.5, 9.5),
    }[defn.rarity]
    if defn.category == ItemCategory.RUNE:
        rarity_mult *= rng.uniform(1.2, 1.9)
    elif defn.category == ItemCategory.MATERIAL:
        rarity_mult *= rng.uniform(1.05, 1.55)

    thrift_bias = 0.88 + max(0.0, min(1.0, thrift_trait)) * 0.30
    anchor = max(vendor_floor + 2, int(round(vendor_floor * rarity_mult * thrift_bias)))
    low = max(vendor_floor + 1, int(round(anchor * rng.uniform(0.68, 0.88))))
    high = max(low + 4, int(round(anchor * rng.uniform(1.16, 1.58))))
    return PriceBelief(item_id=item_id, low_estimate=low, high_estimate=high)


@dataclass
class ZoneHazardImpression:
    map_id: str
    visits: int = 0
    kills: int = 0
    deaths: int = 0
    near_death_escapes: int = 0
    crowded_sightings: int = 0
    perceived_xp_per_visit: float = 0.0

    def danger_score(self) -> float:
        if self.visits <= 0:
            return 0.15
        raw = (self.deaths * 2.2 + self.near_death_escapes * 0.8) / float(max(1, self.visits))
        return round(min(1.0, raw), 4)


@dataclass
class ResourceSpotEntry:
    map_id: str
    node_type: str
    pos: Coord
    successes: int = 1
    empty_checks: int = 0

    def reliability(self) -> float:
        total = self.successes + self.empty_checks
        return self.successes / float(max(1, total))


class ResidentKnowledge:
    """Complete epistemic state of one simulated person across items, zones, nodes, and peers."""

    def __init__(self, thrift_trait: float = 0.5) -> None:
        self.thrift_trait = float(thrift_trait)
        self.price_beliefs: Dict[str, PriceBelief] = {}
        self.zone_impressions: Dict[str, ZoneHazardImpression] = {}
        self.resource_spots: Dict[str, List[ResourceSpotEntry]] = {}
        self.peer_trust: Dict[str, float] = {}

    def belief_for(self, item_id: str, rng: random.Random) -> PriceBelief:
        b = self.price_beliefs.get(item_id)
        if b is None:
            b = build_subjective_initial_belief(item_id, self.thrift_trait, rng)
            self.price_beliefs[item_id] = b
        return b

    def observe_visible_stalls(self, stalls: Sequence[MarketStall], rng: random.Random) -> int:
        """Update subjective price beliefs strictly from stalls visible on screen."""
        observed = 0
        for stall in stalls:
            for lst in stall.listings:
                if lst.item_id in ITEM_CATALOG and lst.qty > 0:
                    belief = self.belief_for(lst.item_id, rng)
                    belief.observe_price(lst.unit_price, rng)
                    observed += 1
        return observed

    def evaluate_bargain_score(self, item_id: str, listed_unit_price: int, rng: random.Random) -> float:
        """Subjective ratio `perceived_midpoint / listed_unit_price` (> 1.0 means perceived deal)."""
        if listed_unit_price <= 0:
            return 0.0
        belief = self.belief_for(item_id, rng)
        return round(belief.midpoint() / float(listed_unit_price), 4)

    def zone_impression(self, map_id: str) -> ZoneHazardImpression:
        imp = self.zone_impressions.get(map_id)
        if imp is None:
            imp = ZoneHazardImpression(map_id=map_id)
            self.zone_impressions[map_id] = imp
        return imp

    def record_zone_visit(self, map_id: str, visible_other_players: int = 0) -> None:
        imp = self.zone_impression(map_id)
        imp.visits += 1
        if visible_other_players >= 4:
            imp.crowded_sightings += 1

    def record_zone_combat_outcome(self, map_id: str, killed_mob: bool, died: bool, xp_gained: int = 0) -> None:
        imp = self.zone_impression(map_id)
        if killed_mob:
            imp.kills += 1
        if died:
            imp.deaths += 1
        if xp_gained > 0:
            alpha = 0.25
            imp.perceived_xp_per_visit = (1.0 - alpha) * imp.perceived_xp_per_visit + alpha * float(xp_gained)

    def remember_resource_node(self, map_id: str, node_type: str, pos: Coord, harvested: bool) -> None:
        entries = self.resource_spots.setdefault(map_id, [])
        for entry in entries:
            if entry.pos == pos and entry.node_type == node_type:
                if harvested:
                    entry.successes += 1
                else:
                    entry.empty_checks += 1
                return
        if len(entries) < 24:
            entries.append(
                ResourceSpotEntry(
                    map_id=map_id,
                    node_type=node_type,
                    pos=pos,
                    successes=1 if harvested else 0,
                    empty_checks=0 if harvested else 1,
                )
            )

    def best_remembered_spot(self, map_id: str, preferred_types: Optional[Sequence[str]] = None) -> Optional[Coord]:
        entries = self.resource_spots.get(map_id, [])
        if not entries:
            return None
        filtered = [
            e
            for e in entries
            if preferred_types is None or e.node_type in preferred_types
        ]
        if not filtered:
            return None
        best = max(filtered, key=lambda e: (e.reliability(), e.successes))
        return best.pos if best.reliability() >= 0.25 else None

    def adjust_peer_trust(self, peer_char_id: str, delta: float) -> float:
        cur = self.peer_trust.get(peer_char_id, 0.0)
        updated = round(max(-1.0, min(1.0, cur + float(delta))), 4)
        self.peer_trust[peer_char_id] = updated
        return updated

    def trust_for(self, peer_char_id: str) -> float:
        return float(self.peer_trust.get(peer_char_id, 0.0))

    def trusted_peers(self, min_trust: float = 0.15) -> List[str]:
        return [
            cid
            for cid, score in sorted(self.peer_trust.items(), key=lambda kv: -kv[1])
            if score >= min_trust
        ]
