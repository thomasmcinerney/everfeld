"""255/120 high-rate stat math, breakpoint tables, build templates, and element/refine rules."""

from __future__ import annotations

import random
from dataclasses import dataclass
from enum import Enum
from typing import Dict, List, Tuple

BASE_LEVEL_CAP = 255
STAT_CAP = 255
ASPD_CAP = 196
INSTANT_CAST_DEX = 150


class StatName(str, Enum):
    STR = "str"
    AGI = "agi"
    VIT = "vit"
    INT = "int"
    DEX = "dex"
    LUK = "luk"


ALL_STATS: Tuple[StatName, ...] = tuple(StatName)


class Element(str, Enum):
    NEUTRAL = "neutral"
    FIRE = "fire"
    WATER = "water"
    EARTH = "earth"
    WIND = "wind"
    SHADOW = "shadow"
    HOLY = "holy"


class Size(str, Enum):
    SMALL = "small"
    MEDIUM = "medium"
    LARGE = "large"


class JobClass(str, Enum):
    NOVICE = "novice"
    VANGUARD = "vanguard"
    ARCANIST = "arcanist"
    RANGER = "ranger"
    CLERIC = "cleric"
    ROGUE = "rogue"
    ARTISAN = "artisan"


SECOND_JOBS = frozenset(set(JobClass) - {JobClass.NOVICE})


class StatusEffect(str, Enum):
    STUN = "stun"
    POISON = "poison"
    SILENCE = "silence"
    BLEED = "bleed"
    SLEEP = "sleep"
    CURSE = "curse"
    BLIND = "blind"
    FREEZE = "freeze"


def step_stat_cost(current_value: int) -> int:
    """Point cost to raise one base stat from `current_value` to `current_value + 1`."""
    if current_value < 1 or current_value >= STAT_CAP:
        raise ValueError(f"Stat value {current_value} outside raising range 1..{STAT_CAP - 1}")
    return ((current_value - 1) // 10) + 2


def total_cost_for_stat(target_value: int) -> int:
    """Cumulative point cost to raise one stat from 1 to `target_value`."""
    if target_value < 1 or target_value > STAT_CAP:
        raise ValueError(f"Target stat {target_value} outside 1..{STAT_CAP}")
    return sum(step_stat_cost(s) for s in range(1, target_value))


def stat_budget_at_level(base_level: int, ascended: bool = False) -> int:
    """Total spendable stat points at `base_level` (7,141 normal / 7,193 ascended at 255)."""
    if base_level < 1 or base_level > BASE_LEVEL_CAP:
        raise ValueError(f"Level {base_level} outside 1..{BASE_LEVEL_CAP}")
    bonus = 52 if ascended else 0
    if base_level == 1:
        return 48 + bonus
    raw = 4 + sum((lv // 5) + 3 for lv in range(1, base_level))
    return max(48, raw) + bonus


def job_level_cap(job: JobClass) -> int:
    return 10 if job == JobClass.NOVICE else 120


@dataclass
class StatBlock:
    str_: int = 1
    agi: int = 1
    vit: int = 1
    int_: int = 1
    dex: int = 1
    luk: int = 1

    def get(self, stat: StatName) -> int:
        return getattr(self, "str_" if stat == StatName.STR else "int_" if stat == StatName.INT else stat.value)

    def set(self, stat: StatName, value: int) -> None:
        attr = "str_" if stat == StatName.STR else "int_" if stat == StatName.INT else stat.value
        setattr(self, attr, max(1, min(STAT_CAP, value)))

    def points_spent(self) -> int:
        return sum(total_cost_for_stat(self.get(s)) for s in ALL_STATS)

    def as_dict(self) -> Dict[str, int]:
        return {s.value: self.get(s) for s in ALL_STATS}


def calc_aspd(
    weapon_base_aspd: int,
    total_agi: int,
    total_dex: int,
    haste_pct: float = 0.0,
) -> int:
    """Compute attack speed capped at 196."""
    stat_gain = total_agi * 0.16 + total_dex * 0.04
    unbuffed = weapon_base_aspd + stat_gain
    with_haste = unbuffed + (200.0 - unbuffed) * haste_pct
    return max(100, min(ASPD_CAP, int(with_haste)))


def attack_interval_ms(aspd: int) -> int:
    """Milliseconds between auto-attacks; 196 ASPD = 200ms (5 swings/sec)."""
    clamped = max(100, min(ASPD_CAP, aspd))
    return (200 - clamped) * 50


def effective_cast_ms(base_cast_ms: int, total_dex: int) -> int:
    """Variable cast time reaches 0ms (instant cast) at 150 total battle DEX."""
    if base_cast_ms <= 0 or total_dex >= INSTANT_CAST_DEX:
        return 0
    return max(0, int(round(base_cast_ms * (1.0 - total_dex / INSTANT_CAST_DEX))))


def hit_chance(attacker_hit: int, defender_flee: int) -> float:
    """Equal HIT and FLEE lands ~82%; clamped to [5%, 95%]."""
    raw = 0.82 + (attacker_hit - defender_flee) * 0.01
    return round(max(0.05, min(0.95, raw)), 4)


def status_land_probability(
    effect: StatusEffect,
    base_chance: float,
    total_vit: int,
    total_int: int,
    total_luk: int,
    unfrozen_card: bool = False,
) -> float:
    """Pre-renewal style uneven status immunity thresholds at 255 stat scale."""
    if effect in {StatusEffect.STUN, StatusEffect.POISON, StatusEffect.SILENCE, StatusEffect.BLEED}:
        if total_vit >= 100:
            return 0.0
        return round(max(0.0, base_chance * (1.0 - total_vit / 100.0)), 4)
    if effect == StatusEffect.SLEEP:
        if total_int >= 100:
            return 0.0
        return round(max(0.0, base_chance * (1.0 - total_int / 100.0)), 4)
    if effect == StatusEffect.CURSE:
        if total_luk >= STAT_CAP:
            return 0.0
        return round(max(0.05, base_chance * (1.0 - total_luk / 320.0)), 4)
    if effect == StatusEffect.BLIND:
        if total_vit >= 1 and total_int >= 1 and (total_vit + total_int) >= 200:
            return 0.0
        return round(max(0.0, base_chance * (1.0 - (total_vit + total_int) / 200.0)), 4)
    if effect == StatusEffect.FREEZE:
        if unfrozen_card:
            return 0.0
        # Freeze still lands even at 255 INT without an unfrozen armor card.
        return round(max(0.12, base_chance * 0.65), 4)
    return round(base_chance, 4)


ELEMENT_TABLE: Dict[Tuple[Element, Element], float] = {
    (Element.FIRE, Element.EARTH): 1.75,
    (Element.FIRE, Element.FIRE): 0.25,
    (Element.FIRE, Element.WATER): 0.50,
    (Element.WATER, Element.FIRE): 1.75,
    (Element.WATER, Element.WATER): 0.25,
    (Element.WATER, Element.WIND): 0.50,
    (Element.WIND, Element.WATER): 1.75,
    (Element.EARTH, Element.WIND): 1.75,
    (Element.HOLY, Element.SHADOW): 1.75,
    (Element.SHADOW, Element.HOLY): 1.50,
    (Element.SHADOW, Element.SHADOW): 0.0,
}


def element_multiplier(attack_elem: Element, target_elem: Element) -> float:
    return ELEMENT_TABLE.get((attack_elem, target_elem), 1.0)


SIZE_MODIFIERS: Dict[Tuple[str, Size], float] = {
    ("dagger", Size.SMALL): 1.0, ("dagger", Size.MEDIUM): 0.75, ("dagger", Size.LARGE): 0.50,
    ("sword", Size.SMALL): 0.75, ("sword", Size.MEDIUM): 1.0, ("sword", Size.LARGE): 0.75,
    ("spear", Size.SMALL): 0.75, ("spear", Size.MEDIUM): 0.75, ("spear", Size.LARGE): 1.0,
    ("bow", Size.SMALL): 1.0, ("bow", Size.MEDIUM): 1.0, ("bow", Size.LARGE): 0.75,
    ("staff", Size.SMALL): 1.0, ("staff", Size.MEDIUM): 1.0, ("staff", Size.LARGE): 1.0,
    ("axe", Size.SMALL): 0.50, ("axe", Size.MEDIUM): 0.75, ("axe", Size.LARGE): 1.0,
}


def size_multiplier(weapon_type: str, target_size: Size) -> float:
    return SIZE_MODIFIERS.get((weapon_type, target_size), 1.0)


REFINE_RATES: Dict[int, float] = {
    1: 1.0, 2: 1.0, 3: 1.0, 4: 1.0,
    5: 0.60, 6: 0.40, 7: 0.40, 8: 0.20, 9: 0.20, 10: 0.10,
}


def attempt_refine(current_refine: int, rng: random.Random) -> Tuple[bool, int]:
    """Attempt +1 refine; failure past +4 destroys the equipment (returns False, 0)."""
    target = current_refine + 1
    if target > 10:
        return False, current_refine
    rate = REFINE_RATES[target]
    if rng.random() < rate:
        return True, target
    return False, 0


@dataclass(frozen=True)
class BuildTemplate:
    template_id: str
    job: JobClass
    targets_255: Dict[StatName, int]
    core_skills: Tuple[str, ...]
    preferred_weapon: str


BUILD_TEMPLATES: Dict[JobClass, Tuple[BuildTemplate, ...]] = {
    JobClass.VANGUARD: (
        BuildTemplate("agi_crit_vanguard", JobClass.VANGUARD, {StatName.STR: 255, StatName.AGI: 150, StatName.VIT: 100, StatName.LUK: 120, StatName.DEX: 80}, ("spiral_pierce", "parry", "berserk_stance"), "sword"),
        BuildTemplate("vit_spear_vanguard", JobClass.VANGUARD, {StatName.STR: 255, StatName.VIT: 180, StatName.DEX: 140, StatName.AGI: 90}, ("brandish_lance", "endure", "spiral_pierce"), "spear"),
    ),
    JobClass.ARCANIST: (
        BuildTemplate("instant_arcanist", JobClass.ARCANIST, {StatName.INT: 255, StatName.DEX: 150, StatName.VIT: 150, StatName.AGI: 80}, ("meteor_storm", "frost_nova", "arcane_amp"), "staff"),
    ),
    JobClass.RANGER: (
        BuildTemplate("sharpshoot_ranger", JobClass.RANGER, {StatName.DEX: 255, StatName.AGI: 180, StatName.LUK: 120, StatName.VIT: 100}, ("double_volley", "hawk_rush", "snare_trap"), "bow"),
    ),
    JobClass.CLERIC: (
        BuildTemplate("sanctuary_cleric", JobClass.CLERIC, {StatName.INT: 255, StatName.DEX: 150, StatName.VIT: 160, StatName.AGI: 70}, ("greater_heal", "blessing", "haste_aura", "sanctuary"), "staff"),
    ),
    JobClass.ROGUE: (
        BuildTemplate("shadowblade_rogue", JobClass.ROGUE, {StatName.STR: 255, StatName.AGI: 185, StatName.DEX: 130, StatName.VIT: 100}, ("sonic_flurry", "cloak", "venom_coat"), "dagger"),
    ),
    JobClass.ARTISAN: (
        BuildTemplate("battle_artisan", JobClass.ARTISAN, {StatName.STR: 255, StatName.VIT: 150, StatName.AGI: 150, StatName.DEX: 110}, ("coin_smash", "vending", "overcharge", "discount"), "axe"),
    ),
    JobClass.NOVICE: (
        BuildTemplate("starter_novice", JobClass.NOVICE, {StatName.STR: 30, StatName.AGI: 30, StatName.DEX: 20}, ("first_aid",), "dagger"),
    ),
}


def allocate_stats_for_character(
    base_level: int,
    ascended: bool,
    template: BuildTemplate,
    knowledge: float,
    rng: random.Random,
) -> Tuple[StatBlock, int]:
    """Allocate stat budget according to template, with realistic misallocation when knowledge is low."""
    budget = stat_budget_at_level(base_level, ascended=ascended)
    block = StatBlock()
    priorities: List[Tuple[StatName, int]] = list(template.targets_255.items())
    if knowledge < 0.35:
        # Clueless newcomer splashes points into sub-optimal hybrid stats.
        priorities = [(s, min(185, template.targets_255.get(s, 95))) for s in ALL_STATS]
        rng.shuffle(priorities)

    progressed = True
    while progressed:
        progressed = False
        for stat, cap_target in priorities:
            cur = block.get(stat)
            if cur >= min(STAT_CAP, cap_target):
                continue
            cost = step_stat_cost(cur)
            if block.points_spent() + cost <= budget:
                block.set(stat, cur + 1)
                progressed = True
    remaining = budget - block.points_spent()
    return block, remaining
