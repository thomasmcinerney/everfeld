"""Character attributes, combat ratings, elemental resistances, status math, and build archetypes."""

from __future__ import annotations

import math
import random
from dataclasses import dataclass
from enum import Enum
from typing import Dict, List, Mapping, Optional, Tuple

LEVEL_CAP = 100
MASTERY_CAP = 50
STAT_CAP = 120
BASE_STAT_FLOOR = 1
ATTACK_SPEED_CAP = 200
BASE_ATTACK_SPEED = 100
INSTANT_CAST_DEXTERITY = 95
CRIT_MULTIPLIER_BASE = 1.55
GLANCING_MULTIPLIER = 0.65


class StatName(str, Enum):
    STRENGTH = "strength"
    AGILITY = "agility"
    VITALITY = "vitality"
    INTELLECT = "intellect"
    DEXTERITY = "dexterity"
    SPIRIT = "spirit"


ALL_STATS: Tuple[StatName, ...] = (
    StatName.STRENGTH,
    StatName.AGILITY,
    StatName.VITALITY,
    StatName.INTELLECT,
    StatName.DEXTERITY,
    StatName.SPIRIT,
)


class Element(str, Enum):
    PHYSICAL = "physical"
    FIRE = "fire"
    FROST = "frost"
    EARTH = "earth"
    STORM = "storm"
    SHADOW = "shadow"
    RADIANT = "radiant"


ALL_ELEMENTS: Tuple[Element, ...] = tuple(Element)


class CreatureSize(str, Enum):
    SMALL = "small"
    MEDIUM = "medium"
    LARGE = "large"


class CharacterClass(str, Enum):
    RECRUIT = "recruit"
    WARRIOR = "warrior"
    MAGE = "mage"
    RANGER = "ranger"
    CLERIC = "cleric"
    ROGUE = "rogue"
    ARTISAN = "artisan"


SPECIALIZED_CLASSES: frozenset[CharacterClass] = frozenset(
    cls for cls in CharacterClass if cls != CharacterClass.RECRUIT
)


class StatusEffect(str, Enum):
    STUN = "stun"
    POISON = "poison"
    SILENCE = "silence"
    BLEED = "bleed"
    SLEEP = "sleep"
    HEX = "hex"
    BLIND = "blind"
    CHILL = "chill"
    BURN = "burn"
    SLOW = "slow"


CROWD_CONTROL_EFFECTS: frozenset[StatusEffect] = frozenset(
    {
        StatusEffect.STUN,
        StatusEffect.SILENCE,
        StatusEffect.SLEEP,
        StatusEffect.BLIND,
        StatusEffect.CHILL,
    }
)

DAMAGE_OVER_TIME_EFFECTS: frozenset[StatusEffect] = frozenset(
    {
        StatusEffect.POISON,
        StatusEffect.BLEED,
        StatusEffect.BURN,
    }
)


CLASS_BASE_HP: Dict[CharacterClass, Tuple[int, int]] = {
    CharacterClass.RECRUIT: (140, 22),
    CharacterClass.WARRIOR: (260, 48),
    CharacterClass.MAGE: (155, 24),
    CharacterClass.RANGER: (195, 34),
    CharacterClass.CLERIC: (205, 35),
    CharacterClass.ROGUE: (190, 33),
    CharacterClass.ARTISAN: (215, 37),
}

CLASS_BASE_MANA: Dict[CharacterClass, Tuple[int, int]] = {
    CharacterClass.RECRUIT: (60, 8),
    CharacterClass.WARRIOR: (55, 7),
    CharacterClass.MAGE: (150, 26),
    CharacterClass.RANGER: (85, 13),
    CharacterClass.CLERIC: (140, 24),
    CharacterClass.ROGUE: (75, 11),
    CharacterClass.ARTISAN: (80, 12),
}

CLASS_BASE_STAMINA: Dict[CharacterClass, Tuple[int, int]] = {
    CharacterClass.RECRUIT: (100, 2),
    CharacterClass.WARRIOR: (130, 4),
    CharacterClass.MAGE: (85, 2),
    CharacterClass.RANGER: (125, 4),
    CharacterClass.CLERIC: (95, 2),
    CharacterClass.ROGUE: (140, 5),
    CharacterClass.ARTISAN: (120, 3),
}

CLASS_MASTERY_BONUSES: Dict[CharacterClass, Dict[StatName, int]] = {
    CharacterClass.RECRUIT: {s: 0 for s in ALL_STATS},
    CharacterClass.WARRIOR: {
        StatName.STRENGTH: 8,
        StatName.AGILITY: 3,
        StatName.VITALITY: 9,
        StatName.INTELLECT: 1,
        StatName.DEXTERITY: 4,
        StatName.SPIRIT: 3,
    },
    CharacterClass.MAGE: {
        StatName.STRENGTH: 1,
        StatName.AGILITY: 3,
        StatName.VITALITY: 3,
        StatName.INTELLECT: 10,
        StatName.DEXTERITY: 7,
        StatName.SPIRIT: 4,
    },
    CharacterClass.RANGER: {
        StatName.STRENGTH: 4,
        StatName.AGILITY: 8,
        StatName.VITALITY: 3,
        StatName.INTELLECT: 2,
        StatName.DEXTERITY: 9,
        StatName.SPIRIT: 2,
    },
    CharacterClass.CLERIC: {
        StatName.STRENGTH: 2,
        StatName.AGILITY: 2,
        StatName.VITALITY: 6,
        StatName.INTELLECT: 8,
        StatName.DEXTERITY: 4,
        StatName.SPIRIT: 6,
    },
    CharacterClass.ROGUE: {
        StatName.STRENGTH: 6,
        StatName.AGILITY: 10,
        StatName.VITALITY: 3,
        StatName.INTELLECT: 1,
        StatName.DEXTERITY: 5,
        StatName.SPIRIT: 3,
    },
    CharacterClass.ARTISAN: {
        StatName.STRENGTH: 7,
        StatName.AGILITY: 3,
        StatName.VITALITY: 6,
        StatName.INTELLECT: 2,
        StatName.DEXTERITY: 6,
        StatName.SPIRIT: 4,
    },
}

ELEMENT_MATRIX: Dict[Element, Dict[Element, float]] = {
    Element.PHYSICAL: {
        Element.PHYSICAL: 1.00,
        Element.FIRE: 1.00,
        Element.FROST: 1.00,
        Element.EARTH: 0.95,
        Element.STORM: 1.00,
        Element.SHADOW: 0.90,
        Element.RADIANT: 0.95,
    },
    Element.FIRE: {
        Element.PHYSICAL: 1.05,
        Element.FIRE: 0.45,
        Element.FROST: 1.45,
        Element.EARTH: 1.35,
        Element.STORM: 1.00,
        Element.SHADOW: 1.10,
        Element.RADIANT: 0.85,
    },
    Element.FROST: {
        Element.PHYSICAL: 1.05,
        Element.FIRE: 1.45,
        Element.FROST: 0.45,
        Element.EARTH: 0.85,
        Element.STORM: 1.25,
        Element.SHADOW: 1.00,
        Element.RADIANT: 0.90,
    },
    Element.EARTH: {
        Element.PHYSICAL: 1.05,
        Element.FIRE: 0.80,
        Element.FROST: 1.10,
        Element.EARTH: 0.45,
        Element.STORM: 1.45,
        Element.SHADOW: 1.00,
        Element.RADIANT: 0.95,
    },
    Element.STORM: {
        Element.PHYSICAL: 1.05,
        Element.FIRE: 1.00,
        Element.FROST: 1.35,
        Element.EARTH: 0.65,
        Element.STORM: 0.45,
        Element.SHADOW: 1.05,
        Element.RADIANT: 0.95,
    },
    Element.SHADOW: {
        Element.PHYSICAL: 1.05,
        Element.FIRE: 1.00,
        Element.FROST: 1.00,
        Element.EARTH: 1.00,
        Element.STORM: 1.00,
        Element.SHADOW: 0.40,
        Element.RADIANT: 1.50,
    },
    Element.RADIANT: {
        Element.PHYSICAL: 1.00,
        Element.FIRE: 1.00,
        Element.FROST: 1.00,
        Element.EARTH: 1.00,
        Element.STORM: 1.00,
        Element.SHADOW: 1.55,
        Element.RADIANT: 0.40,
    },
}

WEAPON_SIZE_MODIFIERS: Dict[str, Dict[CreatureSize, float]] = {
    "dagger": {CreatureSize.SMALL: 1.10, CreatureSize.MEDIUM: 0.90, CreatureSize.LARGE: 0.75},
    "sword": {CreatureSize.SMALL: 0.95, CreatureSize.MEDIUM: 1.05, CreatureSize.LARGE: 0.90},
    "greatsword": {CreatureSize.SMALL: 0.80, CreatureSize.MEDIUM: 1.00, CreatureSize.LARGE: 1.15},
    "spear": {CreatureSize.SMALL: 0.85, CreatureSize.MEDIUM: 0.95, CreatureSize.LARGE: 1.20},
    "mace": {CreatureSize.SMALL: 0.95, CreatureSize.MEDIUM: 1.05, CreatureSize.LARGE: 1.05},
    "axe": {CreatureSize.SMALL: 0.75, CreatureSize.MEDIUM: 0.95, CreatureSize.LARGE: 1.20},
    "bow": {CreatureSize.SMALL: 1.05, CreatureSize.MEDIUM: 1.05, CreatureSize.LARGE: 0.90},
    "staff": {CreatureSize.SMALL: 1.00, CreatureSize.MEDIUM: 1.00, CreatureSize.LARGE: 1.00},
}


def xp_for_next_level(level: int) -> int:
    """Experience required to advance from `level` to `level + 1`."""
    clamped = max(1, min(LEVEL_CAP, int(level)))
    return int(120 + (clamped ** 2) * 38 + (clamped ** 3) * 1.4)


def mastery_xp_for_next_rank(rank: int) -> int:
    """Mastery experience required to advance from `rank` to `rank + 1`."""
    clamped = max(1, min(MASTERY_CAP, int(rank)))
    return int(90 + (clamped ** 2) * 44)


def step_stat_cost(current_value: int) -> int:
    """Attribute point cost to increment one base stat from `current_value` to `current_value + 1`."""
    if current_value < BASE_STAT_FLOOR or current_value >= STAT_CAP:
        raise ValueError(f"Stat value {current_value} outside raising range {BASE_STAT_FLOOR}..{STAT_CAP - 1}")
    return ((current_value - 1) // 12) + 2


def total_cost_for_stat(target_value: int) -> int:
    """Cumulative attribute points needed to raise a single stat from 1 to `target_value`."""
    if target_value < BASE_STAT_FLOOR or target_value > STAT_CAP:
        raise ValueError(f"Target stat {target_value} outside {BASE_STAT_FLOOR}..{STAT_CAP}")
    return sum(step_stat_cost(v) for v in range(BASE_STAT_FLOOR, target_value))


def stat_budget_at_level(level: int, veteran: bool = False) -> int:
    """Total attribute points granted between level 1 and `level`."""
    clamped = max(1, min(LEVEL_CAP, int(level)))
    points = 36 + (48 if veteran else 0)
    for lv in range(2, clamped + 1):
        points += 7 + (lv // 10) * 2
    return points


@dataclass
class StatBlock:
    strength: int = 1
    agility: int = 1
    vitality: int = 1
    intellect: int = 1
    dexterity: int = 1
    spirit: int = 1

    def get(self, stat: StatName) -> int:
        return int(getattr(self, stat.value))

    def set(self, stat: StatName, value: int) -> None:
        clamped = max(BASE_STAT_FLOOR, min(STAT_CAP, int(value)))
        setattr(self, stat.value, clamped)

    def copy(self) -> StatBlock:
        return StatBlock(
            strength=self.strength,
            agility=self.agility,
            vitality=self.vitality,
            intellect=self.intellect,
            dexterity=self.dexterity,
            spirit=self.spirit,
        )

    def with_bonuses(self, bonuses: Mapping[StatName, int]) -> Dict[StatName, int]:
        return {
            s: max(1, self.get(s) + int(bonuses.get(s, 0)))
            for s in ALL_STATS
        }

    def spent_points(self) -> int:
        return sum(total_cost_for_stat(self.get(s)) for s in ALL_STATS)

    def as_dict(self) -> Dict[str, int]:
        return {s.value: self.get(s) for s in ALL_STATS}

    @classmethod
    def from_dict(cls, raw: Mapping[str, int]) -> StatBlock:
        return cls(
            strength=int(raw.get("strength", 1)),
            agility=int(raw.get("agility", 1)),
            vitality=int(raw.get("vitality", 1)),
            intellect=int(raw.get("intellect", 1)),
            dexterity=int(raw.get("dexterity", 1)),
            spirit=int(raw.get("spirit", 1)),
        )


@dataclass(frozen=True)
class DerivedCombatStats:
    max_hp: int
    max_mana: int
    max_stamina: int
    attack_power: int
    spell_power: int
    armor: int
    magic_resist: int
    accuracy: int
    evasion: int
    crit_chance: float
    crit_multiplier: float
    attack_speed: int
    cast_time_scale: float
    cooldown_scale: float
    hp_regen_per_sec: int
    mana_regen_per_sec: int


def mastery_stat_bonuses(char_class: CharacterClass, mastery_rank: int) -> Dict[StatName, int]:
    """Scale full mastery bonuses proportionally by `mastery_rank / MASTERY_CAP`."""
    ratio = max(0.0, min(1.0, float(mastery_rank) / float(MASTERY_CAP)))
    full = CLASS_MASTERY_BONUSES.get(char_class, CLASS_MASTERY_BONUSES[CharacterClass.RECRUIT])
    return {stat: int(round(val * ratio)) for stat, val in full.items()}


def compute_max_hp(char_class: CharacterClass, level: int, total_vitality: int, bonus_hp: int = 0) -> int:
    base_hp, per_lv = CLASS_BASE_HP.get(char_class, CLASS_BASE_HP[CharacterClass.RECRUIT])
    lv = max(1, min(LEVEL_CAP, int(level)))
    raw = base_hp + (lv - 1) * per_lv + int(lv * 1.35 * max(0, total_vitality))
    vit_scale = 1.0 + max(0, total_vitality) * 0.0085
    return max(50, int(raw * vit_scale) + int(bonus_hp))


def compute_max_mana(char_class: CharacterClass, level: int, total_intellect: int, total_spirit: int, bonus_mana: int = 0) -> int:
    base_mp, per_lv = CLASS_BASE_MANA.get(char_class, CLASS_BASE_MANA[CharacterClass.RECRUIT])
    lv = max(1, min(LEVEL_CAP, int(level)))
    raw = base_mp + (lv - 1) * per_lv + total_intellect * 6 + total_spirit * 3
    return max(20, int(raw) + int(bonus_mana))


def compute_max_stamina(char_class: CharacterClass, level: int, total_vitality: int, total_agility: int) -> int:
    base_st, per_lv = CLASS_BASE_STAMINA.get(char_class, CLASS_BASE_STAMINA[CharacterClass.RECRUIT])
    lv = max(1, min(LEVEL_CAP, int(level)))
    return max(50, int(base_st + (lv - 1) * per_lv + total_vitality * 0.8 + total_agility * 0.6))


def compute_attack_speed(base_weapon_speed: int, total_agility: int, total_dexterity: int, haste_pct: float = 0.0) -> int:
    raw = float(base_weapon_speed) + total_agility * 0.55 + total_dexterity * 0.18
    boosted = raw * (1.0 + max(-0.5, min(1.0, haste_pct)))
    return max(60, min(ATTACK_SPEED_CAP, int(round(boosted))))


def swing_interval_ms(attack_speed: int) -> int:
    """Convert `attack_speed` rating (60..200) into melee/ranged swing period in milliseconds."""
    clamped = max(60, min(ATTACK_SPEED_CAP, int(attack_speed)))
    span = ATTACK_SPEED_CAP + 40 - clamped
    return max(240, int(span * 11.5))


def cast_time_multiplier(total_dexterity: int, total_intellect: int) -> float:
    """Fraction of variable cast time remaining; reaches 0.0 (instant cast) at `INSTANT_CAST_DEXTERITY`."""
    effective = float(total_dexterity) + float(total_intellect) * 0.25
    if effective >= float(INSTANT_CAST_DEXTERITY):
        return 0.0
    return round(max(0.0, 1.0 - (effective / float(INSTANT_CAST_DEXTERITY))), 4)


def derive_combat_stats(
    char_class: CharacterClass,
    level: int,
    mastery_rank: int,
    base_stats: StatBlock,
    gear_bonuses: Optional[Mapping[StatName, int]] = None,
    weapon_power: int = 18,
    spell_focus: int = 10,
    gear_armor: int = 6,
    gear_magic_resist: int = 4,
    weapon_speed: int = 125,
    haste_pct: float = 0.0,
    bonus_hp: int = 0,
    bonus_mana: int = 0,
    is_ranged_weapon: bool = False,
) -> DerivedCombatStats:
    m_bonuses = mastery_stat_bonuses(char_class, mastery_rank)
    merged_bonuses: Dict[StatName, int] = dict(m_bonuses)
    if gear_bonuses:
        for st, val in gear_bonuses.items():
            merged_bonuses[st] = merged_bonuses.get(st, 0) + int(val)

    totals = base_stats.with_bonuses(merged_bonuses)
    str_v = totals[StatName.STRENGTH]
    agi_v = totals[StatName.AGILITY]
    vit_v = totals[StatName.VITALITY]
    int_v = totals[StatName.INTELLECT]
    dex_v = totals[StatName.DEXTERITY]
    spi_v = totals[StatName.SPIRIT]

    if is_ranged_weapon:
        primary_phys = int(dex_v * 2.3 + str_v * 0.65 + (dex_v // 10) ** 2 * 2)
    else:
        primary_phys = int(str_v * 2.35 + dex_v * 0.60 + (str_v // 10) ** 2 * 2)

    attack_power = max(5, weapon_power + primary_phys + level // 2)
    spell_power = max(5, spell_focus + int(int_v * 2.55 + spi_v * 0.70 + (int_v // 10) ** 2 * 2.4) + level // 2)
    armor = max(0, gear_armor + int(vit_v * 0.85 + str_v * 0.20 + level * 0.35))
    magic_resist = max(0, gear_magic_resist + int(spi_v * 0.95 + int_v * 0.45 + level * 0.30))
    accuracy = 160 + level * 2 + int(dex_v * 1.85 + spi_v * 0.35)
    evasion = 140 + level * 2 + int(agi_v * 1.90 + spi_v * 0.30)

    crit_chance = min(0.65, round(0.04 + dex_v * 0.0022 + spi_v * 0.0028 + agi_v * 0.0012, 4))
    crit_mult = round(CRIT_MULTIPLIER_BASE + min(0.45, str_v * 0.0015 + dex_v * 0.0015), 3)
    atk_speed = compute_attack_speed(weapon_speed, agi_v, dex_v, haste_pct=haste_pct)
    cast_scale = cast_time_multiplier(dex_v, int_v)
    cd_scale = round(max(0.65, 1.0 - (spi_v * 0.0018 + int_v * 0.0010)), 4)

    max_hp = compute_max_hp(char_class, level, vit_v, bonus_hp=bonus_hp)
    max_mp = compute_max_mana(char_class, level, int_v, spi_v, bonus_mana=bonus_mana)
    max_st = compute_max_stamina(char_class, level, vit_v, agi_v)

    hp_regen = max(2, int(max_hp * 0.012 + vit_v * 0.6))
    mp_regen = max(2, int(max_mp * 0.018 + spi_v * 0.8 + int_v * 0.4))

    return DerivedCombatStats(
        max_hp=max_hp,
        max_mana=max_mp,
        max_stamina=max_st,
        attack_power=attack_power,
        spell_power=spell_power,
        armor=armor,
        magic_resist=magic_resist,
        accuracy=accuracy,
        evasion=evasion,
        crit_chance=crit_chance,
        crit_multiplier=crit_mult,
        attack_speed=atk_speed,
        cast_time_scale=cast_scale,
        cooldown_scale=cd_scale,
        hp_regen_per_sec=hp_regen,
        mana_regen_per_sec=mp_regen,
    )


def hit_probability(attacker_accuracy: int, defender_evasion: int) -> float:
    """Clamped hit probability in `[0.08, 0.98]` from accuracy vs evasion delta."""
    delta = int(attacker_accuracy) - int(defender_evasion)
    raw = 0.80 + delta * 0.0035
    return round(max(0.08, min(0.98, raw)), 4)


def armor_mitigation_factor(defense_rating: int, attacker_level: int = 50) -> float:
    """Hyperbolic mitigation returning damage-taken multiplier in `[0.20, 1.00]`."""
    denom = max(40.0, 120.0 + attacker_level * 2.8)
    mitigated = max(0.0, float(defense_rating)) / (max(0.0, float(defense_rating)) + denom)
    return round(max(0.20, 1.0 - mitigated * 0.82), 4)


def elemental_multiplier(attack_element: Element, target_element: Element) -> float:
    return float(ELEMENT_MATRIX.get(attack_element, {}).get(target_element, 1.0))


def weapon_size_multiplier(weapon_type: str, target_size: CreatureSize) -> float:
    row = WEAPON_SIZE_MODIFIERS.get(weapon_type, WEAPON_SIZE_MODIFIERS["sword"])
    return float(row.get(target_size, 1.0))


def status_land_probability(
    effect: StatusEffect,
    base_chance: float,
    total_vitality: int,
    total_intellect: int,
    total_spirit: int,
    chill_ward_rune: bool = False,
    diminishing_stacks: int = 0,
) -> float:
    """Probability `[0.0, 0.95]` that `effect` lands after attribute resistance & DR."""
    if base_chance <= 0.0:
        return 0.0
    if effect == StatusEffect.CHILL and chill_ward_rune:
        return 0.0

    if effect in {StatusEffect.STUN, StatusEffect.POISON, StatusEffect.BLEED}:
        if total_vitality >= 90:
            return 0.0
        resist = total_vitality / 90.0
    elif effect in {StatusEffect.SLEEP, StatusEffect.SILENCE}:
        if total_intellect >= 90:
            return 0.0
        resist = total_intellect / 90.0
    elif effect == StatusEffect.HEX:
        if total_spirit >= 105:
            return 0.0
        resist = total_spirit / 105.0
    elif effect == StatusEffect.BLIND:
        if (total_vitality + total_intellect) >= 150:
            return 0.0
        resist = (total_vitality + total_intellect) / 150.0
    elif effect == StatusEffect.BURN:
        resist = min(0.85, (total_vitality * 0.5 + total_spirit * 0.5) / 110.0)
    else:
        resist = min(0.80, (total_spirit + total_agility_hint(total_vitality, total_spirit)) / 180.0)

    dr_scale = 0.5 ** max(0, int(diminishing_stacks))
    prob = float(base_chance) * max(0.0, 1.0 - resist) * dr_scale
    return round(max(0.0, min(0.95, prob)), 4)


def total_agility_hint(vit_v: int, spi_v: int) -> float:
    return (vit_v + spi_v) * 0.35


@dataclass(frozen=True)
class BuildArchetype:
    archetype_id: str
    name: str
    char_class: CharacterClass
    weights: Tuple[Tuple[StatName, float], ...]
    preferred_weapon: str
    role: str  # "tank", "melee_dps", "ranged_dps", "caster", "healer", "crafter"


BUILD_ARCHETYPES: Tuple[BuildArchetype, ...] = (
    BuildArchetype(
        "vanguard_bulwark",
        "Bulwark Vanguard",
        CharacterClass.WARRIOR,
        ((StatName.VITALITY, 0.38), (StatName.STRENGTH, 0.32), (StatName.DEXTERITY, 0.16), (StatName.SPIRIT, 0.14)),
        "sword",
        "tank",
    ),
    BuildArchetype(
        "berserker_cleaver",
        "Cleaver Warrior",
        CharacterClass.WARRIOR,
        ((StatName.STRENGTH, 0.44), (StatName.AGILITY, 0.26), (StatName.VITALITY, 0.18), (StatName.DEXTERITY, 0.12)),
        "greatsword",
        "melee_dps",
    ),
    BuildArchetype(
        "pyromancer_scholar",
        "Pyromancer Mage",
        CharacterClass.MAGE,
        ((StatName.INTELLECT, 0.46), (StatName.DEXTERITY, 0.32), (StatName.VITALITY, 0.12), (StatName.SPIRIT, 0.10)),
        "staff",
        "caster",
    ),
    BuildArchetype(
        "frostweaver_control",
        "Frostweaver Mage",
        CharacterClass.MAGE,
        ((StatName.INTELLECT, 0.38), (StatName.DEXTERITY, 0.30), (StatName.SPIRIT, 0.20), (StatName.VITALITY, 0.12)),
        "staff",
        "caster",
    ),
    BuildArchetype(
        "windstrider_marksman",
        "Marksman Ranger",
        CharacterClass.RANGER,
        ((StatName.DEXTERITY, 0.44), (StatName.AGILITY, 0.34), (StatName.VITALITY, 0.12), (StatName.SPIRIT, 0.10)),
        "bow",
        "ranged_dps",
    ),
    BuildArchetype(
        "sunlight_warden",
        "Radiant Cleric",
        CharacterClass.CLERIC,
        ((StatName.INTELLECT, 0.34), (StatName.SPIRIT, 0.32), (StatName.VITALITY, 0.22), (StatName.DEXTERITY, 0.12)),
        "mace",
        "healer",
    ),
    BuildArchetype(
        "nightblade_duelist",
        "Nightblade Rogue",
        CharacterClass.ROGUE,
        ((StatName.AGILITY, 0.40), (StatName.STRENGTH, 0.30), (StatName.DEXTERITY, 0.18), (StatName.SPIRIT, 0.12)),
        "dagger",
        "melee_dps",
    ),
    BuildArchetype(
        "ironwright_forger",
        "Ironwright Artisan",
        CharacterClass.ARTISAN,
        ((StatName.STRENGTH, 0.34), (StatName.DEXTERITY, 0.28), (StatName.VITALITY, 0.22), (StatName.SPIRIT, 0.16)),
        "axe",
        "crafter",
    ),
)

ARCHETYPES_BY_CLASS: Dict[CharacterClass, List[BuildArchetype]] = {}
for _arch in BUILD_ARCHETYPES:
    ARCHETYPES_BY_CLASS.setdefault(_arch.char_class, []).append(_arch)


def allocate_stats_for_character(
    level: int,
    archetype: BuildArchetype,
    rng: random.Random,
    veteran: bool = False,
    imperfection: float = 0.08,
) -> Tuple[StatBlock, int]:
    """Deterministically spend attribute budget according to `archetype` with human-like variance."""
    budget = stat_budget_at_level(level, veteran=veteran)
    block = StatBlock()
    remaining = budget

    # Reserve a small human unspent pocket occasionally when imperfection > 0
    holdback = int(budget * rng.uniform(0.0, min(0.06, imperfection))) if level >= 20 else 0
    spend_limit = max(0, budget - holdback)

    weight_map = {st: w for st, w in archetype.weights}
    for st in ALL_STATS:
        weight_map.setdefault(st, 0.02)

    safety = 0
    while safety < 2000:
        safety += 1
        affordable: List[Tuple[StatName, float]] = []
        for st, w in weight_map.items():
            cur = block.get(st)
            if cur >= STAT_CAP:
                continue
            cost = step_stat_cost(cur)
            if (budget - remaining + cost) <= spend_limit and cost <= remaining:
                # Favor stats lagging behind their target share
                desired_ratio = w
                current_ratio = (cur / max(6.0, sum(block.get(x) for x in ALL_STATS)))
                priority = max(0.005, desired_ratio * 1.4 - current_ratio * 0.6)
                if imperfection > 0:
                    priority *= rng.uniform(1.0 - imperfection, 1.0 + imperfection)
                affordable.append((st, priority))

        if not affordable:
            break

        total_p = sum(p for _, p in affordable)
        pick_r = rng.uniform(0.0, total_p)
        acc = 0.0
        chosen = affordable[-1][0]
        for st, p in affordable:
            acc += p
            if pick_r <= acc:
                chosen = st
                break

        cur_val = block.get(chosen)
        cost = step_stat_cost(cur_val)
        block.set(chosen, cur_val + 1)
        remaining -= cost

    return block, remaining
