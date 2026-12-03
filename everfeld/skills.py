"""Class skill trees, spells, cooldowns, resource costs, area shapes, and active buffs."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, Iterable, List, Mapping, Optional, Sequence, Set, Tuple

from everfeld.stats import (
    CharacterClass,
    DerivedCombatStats,
    Element,
    StatName,
    StatusEffect,
)

Coord = Tuple[int, int]


class SkillCategory(str, Enum):
    MELEE_STRIKE = "melee_strike"
    RANGED_SHOT = "ranged_shot"
    OFFENSIVE_SPELL = "offensive_spell"
    HEAL_RESTORE = "heal_restore"
    DEFENSIVE_BUFF = "defensive_buff"
    UTILITY_CONTROL = "utility_control"
    CRAFT_PASSIVE = "craft_passive"


class TargetType(str, Enum):
    SELF = "self"
    SINGLE_ENEMY = "single_enemy"
    SINGLE_ALLY = "single_ally"
    GROUND_AOE = "ground_aoe"
    CONE_FRONT = "cone_front"
    LINE_PIERCE = "line_pierce"


class ResourceKind(str, Enum):
    MANA = "mana"
    STAMINA = "stamina"


@dataclass(frozen=True)
class AuraSpec:
    aura_id: str
    name: str
    duration_ticks: int
    is_beneficial: bool = True
    armor_bonus: int = 0
    magic_resist_bonus: int = 0
    attack_power_pct: float = 0.0
    spell_power_pct: float = 0.0
    haste_pct: float = 0.0
    move_speed_pct: float = 0.0
    periodic_heal: int = 0
    periodic_damage: int = 0
    damage_reduction_pct: float = 0.0


@dataclass(frozen=True)
class SkillDef:
    skill_id: str
    name: str
    char_class: CharacterClass
    category: SkillCategory
    target_type: TargetType
    element: Element
    resource_kind: ResourceKind
    resource_cost: int
    cooldown_ms: int
    base_cast_ms: int
    max_range: int
    aoe_radius: int = 0
    max_rank: int = 5
    unlock_mastery_rank: int = 1
    prerequisite_skill: Optional[str] = None
    power_ratio: float = 1.25
    flat_power_per_rank: int = 14
    scales_with_spell_power: bool = False
    threat_multiplier: float = 1.0
    inflicts_status: Optional[StatusEffect] = None
    status_base_chance: float = 0.0
    status_duration_ticks: int = 0
    grants_aura: Optional[AuraSpec] = None
    combo_after: Optional[str] = None
    combo_bonus_mult: float = 1.25


SKILL_CATALOG: Dict[str, SkillDef] = {
    sk.skill_id: sk
    for sk in (
        # Recruit baseline skill
        SkillDef(
            skill_id="quick_slash",
            name="Quick Slash",
            char_class=CharacterClass.RECRUIT,
            category=SkillCategory.MELEE_STRIKE,
            target_type=TargetType.SINGLE_ENEMY,
            element=Element.PHYSICAL,
            resource_kind=ResourceKind.STAMINA,
            resource_cost=12,
            cooldown_ms=2200,
            base_cast_ms=0,
            max_range=1,
            max_rank=5,
            unlock_mastery_rank=1,
            power_ratio=1.20,
            flat_power_per_rank=10,
        ),
        SkillDef(
            skill_id="first_aid",
            name="Field Bandage",
            char_class=CharacterClass.RECRUIT,
            category=SkillCategory.HEAL_RESTORE,
            target_type=TargetType.SELF,
            element=Element.RADIANT,
            resource_kind=ResourceKind.STAMINA,
            resource_cost=20,
            cooldown_ms=8000,
            base_cast_ms=800,
            max_range=0,
            max_rank=3,
            unlock_mastery_rank=1,
            power_ratio=0.55,
            flat_power_per_rank=28,
            scales_with_spell_power=False,
        ),
        # Warrior skills
        SkillDef(
            skill_id="shield_bash",
            name="Shield Bash",
            char_class=CharacterClass.WARRIOR,
            category=SkillCategory.MELEE_STRIKE,
            target_type=TargetType.SINGLE_ENEMY,
            element=Element.PHYSICAL,
            resource_kind=ResourceKind.STAMINA,
            resource_cost=18,
            cooldown_ms=5500,
            base_cast_ms=0,
            max_range=1,
            unlock_mastery_rank=1,
            power_ratio=1.35,
            flat_power_per_rank=18,
            threat_multiplier=2.2,
            inflicts_status=StatusEffect.STUN,
            status_base_chance=0.38,
            status_duration_ticks=25,
        ),
        SkillDef(
            skill_id="sweeping_cleave",
            name="Sweeping Cleave",
            char_class=CharacterClass.WARRIOR,
            category=SkillCategory.MELEE_STRIKE,
            target_type=TargetType.CONE_FRONT,
            element=Element.PHYSICAL,
            resource_kind=ResourceKind.STAMINA,
            resource_cost=26,
            cooldown_ms=4800,
            base_cast_ms=0,
            max_range=2,
            aoe_radius=2,
            unlock_mastery_rank=6,
            prerequisite_skill="shield_bash",
            power_ratio=1.45,
            flat_power_per_rank=22,
            threat_multiplier=1.6,
            combo_after="shield_bash",
            combo_bonus_mult=1.30,
        ),
        SkillDef(
            skill_id="iron_bastion",
            name="Iron Bastion",
            char_class=CharacterClass.WARRIOR,
            category=SkillCategory.DEFENSIVE_BUFF,
            target_type=TargetType.SELF,
            element=Element.EARTH,
            resource_kind=ResourceKind.STAMINA,
            resource_cost=24,
            cooldown_ms=16000,
            base_cast_ms=0,
            max_range=0,
            unlock_mastery_rank=12,
            power_ratio=0.0,
            flat_power_per_rank=0,
            threat_multiplier=1.8,
            grants_aura=AuraSpec(
                aura_id="iron_bastion_aura",
                name="Iron Bastion",
                duration_ticks=100,
                armor_bonus=45,
                magic_resist_bonus=25,
                damage_reduction_pct=0.18,
            ),
        ),
        SkillDef(
            skill_id="earthshatter",
            name="Earthshatter",
            char_class=CharacterClass.WARRIOR,
            category=SkillCategory.MELEE_STRIKE,
            target_type=TargetType.GROUND_AOE,
            element=Element.EARTH,
            resource_kind=ResourceKind.STAMINA,
            resource_cost=35,
            cooldown_ms=9500,
            base_cast_ms=300,
            max_range=2,
            aoe_radius=2,
            unlock_mastery_rank=22,
            prerequisite_skill="sweeping_cleave",
            power_ratio=1.75,
            flat_power_per_rank=32,
            threat_multiplier=2.4,
            inflicts_status=StatusEffect.SLOW,
            status_base_chance=0.50,
            status_duration_ticks=40,
        ),
        # Mage skills
        SkillDef(
            skill_id="cinder_bolt",
            name="Cinder Bolt",
            char_class=CharacterClass.MAGE,
            category=SkillCategory.OFFENSIVE_SPELL,
            target_type=TargetType.SINGLE_ENEMY,
            element=Element.FIRE,
            resource_kind=ResourceKind.MANA,
            resource_cost=18,
            cooldown_ms=1800,
            base_cast_ms=1100,
            max_range=7,
            unlock_mastery_rank=1,
            power_ratio=1.55,
            flat_power_per_rank=24,
            scales_with_spell_power=True,
            inflicts_status=StatusEffect.BURN,
            status_base_chance=0.28,
            status_duration_ticks=40,
        ),
        SkillDef(
            skill_id="glacial_nova",
            name="Glacial Nova",
            char_class=CharacterClass.MAGE,
            category=SkillCategory.OFFENSIVE_SPELL,
            target_type=TargetType.GROUND_AOE,
            element=Element.FROST,
            resource_kind=ResourceKind.MANA,
            resource_cost=32,
            cooldown_ms=7500,
            base_cast_ms=900,
            max_range=6,
            aoe_radius=2,
            unlock_mastery_rank=8,
            prerequisite_skill="cinder_bolt",
            power_ratio=1.40,
            flat_power_per_rank=20,
            scales_with_spell_power=True,
            inflicts_status=StatusEffect.CHILL,
            status_base_chance=0.45,
            status_duration_ticks=35,
        ),
        SkillDef(
            skill_id="storm_lance",
            name="Storm Lance",
            char_class=CharacterClass.MAGE,
            category=SkillCategory.OFFENSIVE_SPELL,
            target_type=TargetType.LINE_PIERCE,
            element=Element.STORM,
            resource_kind=ResourceKind.MANA,
            resource_cost=38,
            cooldown_ms=6200,
            base_cast_ms=1400,
            max_range=8,
            aoe_radius=1,
            unlock_mastery_rank=18,
            prerequisite_skill="glacial_nova",
            power_ratio=1.95,
            flat_power_per_rank=34,
            scales_with_spell_power=True,
            combo_after="glacial_nova",
            combo_bonus_mult=1.35,
        ),
        SkillDef(
            skill_id="arcane_barrier",
            name="Arcane Barrier",
            char_class=CharacterClass.MAGE,
            category=SkillCategory.DEFENSIVE_BUFF,
            target_type=TargetType.SELF,
            element=Element.RADIANT,
            resource_kind=ResourceKind.MANA,
            resource_cost=28,
            cooldown_ms=18000,
            base_cast_ms=0,
            max_range=0,
            unlock_mastery_rank=12,
            power_ratio=0.0,
            flat_power_per_rank=0,
            scales_with_spell_power=True,
            grants_aura=AuraSpec(
                aura_id="arcane_barrier_aura",
                name="Arcane Barrier",
                duration_ticks=110,
                armor_bonus=20,
                magic_resist_bonus=40,
                spell_power_pct=0.10,
            ),
        ),
        # Ranger skills
        SkillDef(
            skill_id="twin_shot",
            name="Twin Shot",
            char_class=CharacterClass.RANGER,
            category=SkillCategory.RANGED_SHOT,
            target_type=TargetType.SINGLE_ENEMY,
            element=Element.PHYSICAL,
            resource_kind=ResourceKind.STAMINA,
            resource_cost=16,
            cooldown_ms=2600,
            base_cast_ms=0,
            max_range=8,
            unlock_mastery_rank=1,
            power_ratio=1.48,
            flat_power_per_rank=19,
        ),
        SkillDef(
            skill_id="barbed_volley",
            name="Barbed Volley",
            char_class=CharacterClass.RANGER,
            category=SkillCategory.RANGED_SHOT,
            target_type=TargetType.GROUND_AOE,
            element=Element.PHYSICAL,
            resource_kind=ResourceKind.STAMINA,
            resource_cost=28,
            cooldown_ms=6500,
            base_cast_ms=400,
            max_range=8,
            aoe_radius=2,
            unlock_mastery_rank=9,
            prerequisite_skill="twin_shot",
            power_ratio=1.35,
            flat_power_per_rank=18,
            inflicts_status=StatusEffect.BLEED,
            status_base_chance=0.42,
            status_duration_ticks=45,
        ),
        SkillDef(
            skill_id="windrunner_focus",
            name="Windrunner Focus",
            char_class=CharacterClass.RANGER,
            category=SkillCategory.DEFENSIVE_BUFF,
            target_type=TargetType.SELF,
            element=Element.STORM,
            resource_kind=ResourceKind.STAMINA,
            resource_cost=22,
            cooldown_ms=15000,
            base_cast_ms=0,
            max_range=0,
            unlock_mastery_rank=14,
            power_ratio=0.0,
            flat_power_per_rank=0,
            grants_aura=AuraSpec(
                aura_id="windrunner_aura",
                name="Windrunner Focus",
                duration_ticks=120,
                attack_power_pct=0.14,
                haste_pct=0.15,
                move_speed_pct=0.20,
            ),
        ),
        # Cleric skills
        SkillDef(
            skill_id="mending_light",
            name="Mending Light",
            char_class=CharacterClass.CLERIC,
            category=SkillCategory.HEAL_RESTORE,
            target_type=TargetType.SINGLE_ALLY,
            element=Element.RADIANT,
            resource_kind=ResourceKind.MANA,
            resource_cost=22,
            cooldown_ms=2400,
            base_cast_ms=700,
            max_range=7,
            unlock_mastery_rank=1,
            power_ratio=1.65,
            flat_power_per_rank=32,
            scales_with_spell_power=True,
            threat_multiplier=0.55,
        ),
        SkillDef(
            skill_id="radiant_smite",
            name="Radiant Smite",
            char_class=CharacterClass.CLERIC,
            category=SkillCategory.OFFENSIVE_SPELL,
            target_type=TargetType.SINGLE_ENEMY,
            element=Element.RADIANT,
            resource_kind=ResourceKind.MANA,
            resource_cost=20,
            cooldown_ms=3000,
            base_cast_ms=650,
            max_range=6,
            unlock_mastery_rank=4,
            power_ratio=1.45,
            flat_power_per_rank=22,
            scales_with_spell_power=True,
            inflicts_status=StatusEffect.BLIND,
            status_base_chance=0.30,
            status_duration_ticks=30,
        ),
        SkillDef(
            skill_id="sanctuary_hymn",
            name="Sanctuary Hymn",
            char_class=CharacterClass.CLERIC,
            category=SkillCategory.DEFENSIVE_BUFF,
            target_type=TargetType.SINGLE_ALLY,
            element=Element.RADIANT,
            resource_kind=ResourceKind.MANA,
            resource_cost=34,
            cooldown_ms=14000,
            base_cast_ms=500,
            max_range=6,
            unlock_mastery_rank=12,
            prerequisite_skill="mending_light",
            power_ratio=0.0,
            flat_power_per_rank=0,
            scales_with_spell_power=True,
            grants_aura=AuraSpec(
                aura_id="sanctuary_aura",
                name="Sanctuary Hymn",
                duration_ticks=120,
                armor_bonus=28,
                magic_resist_bonus=32,
                periodic_heal=26,
            ),
        ),
        # Rogue skills
        SkillDef(
            skill_id="viper_fang",
            name="Viper Fang",
            char_class=CharacterClass.ROGUE,
            category=SkillCategory.MELEE_STRIKE,
            target_type=TargetType.SINGLE_ENEMY,
            element=Element.SHADOW,
            resource_kind=ResourceKind.STAMINA,
            resource_cost=15,
            cooldown_ms=2300,
            base_cast_ms=0,
            max_range=1,
            unlock_mastery_rank=1,
            power_ratio=1.42,
            flat_power_per_rank=18,
            inflicts_status=StatusEffect.POISON,
            status_base_chance=0.45,
            status_duration_ticks=50,
        ),
        SkillDef(
            skill_id="shadow_lunge",
            name="Shadow Lunge",
            char_class=CharacterClass.ROGUE,
            category=SkillCategory.MELEE_STRIKE,
            target_type=TargetType.SINGLE_ENEMY,
            element=Element.SHADOW,
            resource_kind=ResourceKind.STAMINA,
            resource_cost=24,
            cooldown_ms=5200,
            base_cast_ms=0,
            max_range=3,
            unlock_mastery_rank=8,
            prerequisite_skill="viper_fang",
            power_ratio=1.78,
            flat_power_per_rank=26,
            combo_after="viper_fang",
            combo_bonus_mult=1.35,
        ),
        SkillDef(
            skill_id="throat_cut",
            name="Silencing Cut",
            char_class=CharacterClass.ROGUE,
            category=SkillCategory.UTILITY_CONTROL,
            target_type=TargetType.SINGLE_ENEMY,
            element=Element.PHYSICAL,
            resource_kind=ResourceKind.STAMINA,
            resource_cost=22,
            cooldown_ms=9000,
            base_cast_ms=0,
            max_range=1,
            unlock_mastery_rank=15,
            prerequisite_skill="shadow_lunge",
            power_ratio=1.25,
            flat_power_per_rank=15,
            inflicts_status=StatusEffect.SILENCE,
            status_base_chance=0.48,
            status_duration_ticks=35,
        ),
        # Artisan skills
        SkillDef(
            skill_id="forge_hammer",
            name="Forge Hammer",
            char_class=CharacterClass.ARTISAN,
            category=SkillCategory.MELEE_STRIKE,
            target_type=TargetType.SINGLE_ENEMY,
            element=Element.FIRE,
            resource_kind=ResourceKind.STAMINA,
            resource_cost=18,
            cooldown_ms=3200,
            base_cast_ms=0,
            max_range=1,
            unlock_mastery_rank=1,
            power_ratio=1.48,
            flat_power_per_rank=20,
            inflicts_status=StatusEffect.STUN,
            status_base_chance=0.25,
            status_duration_ticks=20,
        ),
        SkillDef(
            skill_id="tempering_chant",
            name="Tempering Chant",
            char_class=CharacterClass.ARTISAN,
            category=SkillCategory.DEFENSIVE_BUFF,
            target_type=TargetType.SELF,
            element=Element.FIRE,
            resource_kind=ResourceKind.STAMINA,
            resource_cost=24,
            cooldown_ms=16000,
            base_cast_ms=0,
            max_range=0,
            unlock_mastery_rank=7,
            power_ratio=0.0,
            flat_power_per_rank=0,
            grants_aura=AuraSpec(
                aura_id="tempering_aura",
                name="Tempering Chant",
                duration_ticks=130,
                armor_bonus=22,
                attack_power_pct=0.16,
            ),
        ),
        SkillDef(
            skill_id="slag_wave",
            name="Molten Slag Wave",
            char_class=CharacterClass.ARTISAN,
            category=SkillCategory.MELEE_STRIKE,
            target_type=TargetType.CONE_FRONT,
            element=Element.FIRE,
            resource_kind=ResourceKind.STAMINA,
            resource_cost=30,
            cooldown_ms=6800,
            base_cast_ms=200,
            max_range=2,
            aoe_radius=2,
            unlock_mastery_rank=14,
            prerequisite_skill="forge_hammer",
            power_ratio=1.62,
            flat_power_per_rank=24,
            inflicts_status=StatusEffect.BURN,
            status_base_chance=0.36,
            status_duration_ticks=40,
        ),
    )
}

SKILLS_BY_CLASS: Dict[CharacterClass, List[SkillDef]] = {}
for _sk in SKILL_CATALOG.values():
    SKILLS_BY_CLASS.setdefault(_sk.char_class, []).append(_sk)


@dataclass
class ActiveAura:
    spec: AuraSpec
    remaining_ticks: int
    source_id: str


class ActiveAuraSet:
    """Tracks active beneficial and harmful auras on a combatant."""

    def __init__(self) -> None:
        self._auras: Dict[str, ActiveAura] = {}

    def apply(self, spec: AuraSpec, source_id: str) -> None:
        self._auras[spec.aura_id] = ActiveAura(
            spec=spec,
            remaining_ticks=int(spec.duration_ticks),
            source_id=source_id,
        )

    def has(self, aura_id: str) -> bool:
        a = self._auras.get(aura_id)
        return a is not None and a.remaining_ticks > 0

    def active_list(self) -> List[ActiveAura]:
        return [a for a in self._auras.values() if a.remaining_ticks > 0]

    def step_tick(self) -> Tuple[int, int]:
        """Advance all auras by 1 tick (100ms) and return `(periodic_heal, periodic_damage)`."""
        heal_total = 0
        dmg_total = 0
        expired: List[str] = []
        for aid, inst in self._auras.items():
            inst.remaining_ticks -= 1
            if inst.remaining_ticks % 10 == 0 and inst.remaining_ticks >= 0:
                heal_total += inst.spec.periodic_heal
                dmg_total += inst.spec.periodic_damage
            if inst.remaining_ticks <= 0:
                expired.append(aid)
        for aid in expired:
            self._auras.pop(aid, None)
        return heal_total, dmg_total

    def aggregate_modifiers(self) -> Dict[str, float]:
        armor_b = 0.0
        mr_b = 0.0
        ap_pct = 0.0
        sp_pct = 0.0
        haste_pct = 0.0
        dr_pct = 0.0
        move_pct = 0.0
        for inst in self._auras.values():
            if inst.remaining_ticks <= 0:
                continue
            armor_b += inst.spec.armor_bonus
            mr_b += inst.spec.magic_resist_bonus
            ap_pct += inst.spec.attack_power_pct
            sp_pct += inst.spec.spell_power_pct
            haste_pct += inst.spec.haste_pct
            dr_pct = min(0.60, dr_pct + inst.spec.damage_reduction_pct)
            move_pct += inst.spec.move_speed_pct
        return {
            "armor_bonus": armor_b,
            "magic_resist_bonus": mr_b,
            "attack_power_pct": ap_pct,
            "spell_power_pct": sp_pct,
            "haste_pct": haste_pct,
            "damage_reduction_pct": dr_pct,
            "move_speed_pct": move_pct,
        }


class SkillBook:
    """Learned skills, ranks, cooldown ready-ticks, and combo window state for one character."""

    def __init__(self, ranks: Optional[Mapping[str, int]] = None) -> None:
        self.ranks: Dict[str, int] = {str(k): int(v) for k, v in (ranks or {}).items() if int(v) > 0}
        self.ready_at_ms: Dict[str, int] = {}
        self.last_skill_id: Optional[str] = None
        self.last_skill_ms: int = -999_999

    def total_points_spent(self) -> int:
        return sum(self.ranks.values())

    def skill_count(self) -> int:
        return len(self.ranks)

    def rank_of(self, skill_id: str) -> int:
        return int(self.ranks.get(skill_id, 0))

    def can_learn(self, skill: SkillDef, char_class: CharacterClass, mastery_rank: int) -> bool:
        if skill.char_class not in {CharacterClass.RECRUIT, char_class}:
            return False
        if mastery_rank < skill.unlock_mastery_rank:
            return False
        cur = self.rank_of(skill.skill_id)
        if cur >= skill.max_rank:
            return False
        if skill.prerequisite_skill and self.rank_of(skill.prerequisite_skill) < 1:
            return False
        return True

    def learn(self, skill_id: str, char_class: CharacterClass, mastery_rank: int) -> bool:
        sk = SKILL_CATALOG.get(skill_id)
        if sk is None or not self.can_learn(sk, char_class, mastery_rank):
            return False
        self.ranks[skill_id] = self.rank_of(skill_id) + 1
        return True

    def auto_populate_for_mastery(self, char_class: CharacterClass, mastery_rank: int) -> None:
        """Deterministically allocate mastery skill points across class abilities."""
        budget = max(1, mastery_rank)
        candidates = (
            SKILLS_BY_CLASS.get(char_class, [])
            + SKILLS_BY_CLASS.get(CharacterClass.RECRUIT, [])
        )
        candidates_sorted = sorted(candidates, key=lambda s: (s.char_class == CharacterClass.RECRUIT, s.unlock_mastery_rank, s.skill_id))
        safety = 0
        while self.total_points_spent() < budget and safety < 300:
            safety += 1
            progressed = False
            for sk in candidates_sorted:
                if self.total_points_spent() >= budget:
                    break
                if self.can_learn(sk, char_class, mastery_rank):
                    self.ranks[sk.skill_id] = self.rank_of(sk.skill_id) + 1
                    progressed = True
            if not progressed:
                break

    def is_ready(self, skill_id: str, now_ms: int) -> bool:
        if self.rank_of(skill_id) <= 0:
            return False
        return now_ms >= int(self.ready_at_ms.get(skill_id, 0))

    def effective_cast_and_cooldown_ms(self, skill: SkillDef, derived: DerivedCombatStats) -> Tuple[int, int]:
        cast_ms = int(round(skill.base_cast_ms * derived.cast_time_scale))
        cd_ms = max(600, int(round(skill.cooldown_ms * derived.cooldown_scale)))
        return cast_ms, cd_ms

    def trigger_cooldown(self, skill: SkillDef, derived: DerivedCombatStats, now_ms: int) -> int:
        _, cd_ms = self.effective_cast_and_cooldown_ms(skill, derived)
        self.ready_at_ms[skill.skill_id] = now_ms + cd_ms
        self.last_skill_id = skill.skill_id
        self.last_skill_ms = now_ms
        return cd_ms

    def compute_skill_magnitude(
        self,
        skill: SkillDef,
        derived: DerivedCombatStats,
        now_ms: int,
    ) -> int:
        """Compute raw unmitigated damage or healing magnitude for `skill` at its learned rank."""
        rank = max(1, self.rank_of(skill.skill_id))
        base_stat = derived.spell_power if skill.scales_with_spell_power else derived.attack_power
        rank_scale = skill.power_ratio + (rank - 1) * 0.12
        raw = base_stat * rank_scale + rank * skill.flat_power_per_rank
        if (
            skill.combo_after
            and self.last_skill_id == skill.combo_after
            and (now_ms - self.last_skill_ms) <= 6500
        ):
            raw *= skill.combo_bonus_mult
        return max(1, int(round(raw)))


def compute_aoe_footprint(
    origin: Coord,
    target: Coord,
    target_type: TargetType,
    radius: int,
    max_range: int,
) -> List[Coord]:
    """Return all map tile coordinates affected by `target_type` cast from `origin` toward `target`."""
    ox, oy = origin
    tx, ty = target
    if target_type in {TargetType.SELF}:
        return [origin]
    if target_type in {TargetType.SINGLE_ENEMY, TargetType.SINGLE_ALLY}:
        return [target]

    tiles: List[Coord] = []
    if target_type == TargetType.GROUND_AOE:
        r = max(1, int(radius))
        for dy in range(-r, r + 1):
            for dx in range(-r, r + 1):
                if dx * dx + dy * dy <= r * r + 1:
                    tiles.append((tx + dx, ty + dy))
        return tiles

    dx_f = float(tx - ox)
    dy_f = float(ty - oy)
    norm = math.hypot(dx_f, dy_f)
    if norm < 1e-6:
        dx_f, dy_f, norm = 1.0, 0.0, 1.0
    ux, uy = dx_f / norm, dy_f / norm

    if target_type == TargetType.LINE_PIERCE:
        seen: Set[Coord] = set()
        steps = max(1, int(max_range))
        for step in range(1, steps + 1):
            cx = int(round(ox + ux * step))
            cy = int(round(oy + uy * step))
            if (cx, cy) not in seen:
                seen.add((cx, cy))
                tiles.append((cx, cy))
        return tiles

    if target_type == TargetType.CONE_FRONT:
        reach = max(2, int(radius) + 1)
        for dy in range(-reach, reach + 1):
            for dx in range(-reach, reach + 1):
                if dx == 0 and dy == 0:
                    continue
                dist = math.hypot(dx, dy)
                if dist > reach + 0.25:
                    continue
                dot = (dx * ux + dy * uy) / dist
                if dot >= 0.45:
                    tiles.append((ox + dx, oy + dy))
        return tiles

    return [target]
