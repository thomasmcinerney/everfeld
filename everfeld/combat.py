"""Tactical tick-based combat engine: damage math, threat tables, status ticking, AoE, and monster AI."""

from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from everfeld.items import ITEM_CATALOG, Inventory
from everfeld.skills import (
    SKILL_CATALOG,
    ActiveAuraSet,
    ResourceKind,
    SkillBook,
    SkillCategory,
    SkillDef,
    TargetType,
    compute_aoe_footprint,
)
from everfeld.stats import (
    CROWD_CONTROL_EFFECTS,
    DAMAGE_OVER_TIME_EFFECTS,
    GLANCING_MULTIPLIER,
    CharacterClass,
    CreatureSize,
    DerivedCombatStats,
    Element,
    StatBlock,
    StatName,
    StatusEffect,
    armor_mitigation_factor,
    derive_combat_stats,
    elemental_multiplier,
    hit_probability,
    status_land_probability,
    swing_interval_ms,
    weapon_size_multiplier,
)
from everfeld.world import Coord, GameMap, MobBehavior, MobInstance


@dataclass(frozen=True)
class DamageEvent:
    tick: int
    attacker_id: str
    defender_id: str
    skill_id: str
    amount: int
    element: Element
    outcome: str  # "hit", "crit", "glancing", "miss", "heal"
    inflicted_status: Optional[StatusEffect] = None
    killed_target: bool = False


def compute_combatant_derived_stats(
    char_class: CharacterClass,
    level: int,
    mastery_rank: int,
    base_stats: StatBlock,
    inventory: Inventory,
    auras: Optional[ActiveAuraSet] = None,
    potion_haste_pct: float = 0.0,
) -> DerivedCombatStats:
    gear = inventory.aggregate_equipped_stats()
    aura_mods = auras.aggregate_modifiers() if auras is not None else {
        "armor_bonus": 0.0,
        "magic_resist_bonus": 0.0,
        "attack_power_pct": 0.0,
        "spell_power_pct": 0.0,
        "haste_pct": 0.0,
    }
    base_derived = derive_combat_stats(
        char_class=char_class,
        level=level,
        mastery_rank=mastery_rank,
        base_stats=base_stats,
        gear_bonuses=gear["stat_bonuses"],  # type: ignore[arg-type]
        weapon_power=int(gear["weapon_power"]),  # type: ignore[arg-type]
        spell_focus=int(gear["spell_focus"]),  # type: ignore[arg-type]
        gear_armor=int(gear["armor"] + aura_mods["armor_bonus"]),  # type: ignore[operator]
        gear_magic_resist=int(gear["magic_resist"] + aura_mods["magic_resist_bonus"]),  # type: ignore[operator]
        weapon_speed=int(gear["weapon_speed"]),  # type: ignore[arg-type]
        haste_pct=float(potion_haste_pct + aura_mods["haste_pct"]),
        is_ranged_weapon=bool(gear["is_ranged"]),
    )
    if aura_mods["attack_power_pct"] == 0.0 and aura_mods["spell_power_pct"] == 0.0:
        return base_derived

    return DerivedCombatStats(
        max_hp=base_derived.max_hp,
        max_mana=base_derived.max_mana,
        max_stamina=base_derived.max_stamina,
        attack_power=int(round(base_derived.attack_power * (1.0 + aura_mods["attack_power_pct"]))),
        spell_power=int(round(base_derived.spell_power * (1.0 + aura_mods["spell_power_pct"]))),
        armor=base_derived.armor,
        magic_resist=base_derived.magic_resist,
        accuracy=base_derived.accuracy,
        evasion=base_derived.evasion,
        crit_chance=base_derived.crit_chance,
        crit_multiplier=base_derived.crit_multiplier,
        attack_speed=base_derived.attack_speed,
        cast_time_scale=base_derived.cast_time_scale,
        cooldown_scale=base_derived.cooldown_scale,
        hp_regen_per_sec=base_derived.hp_regen_per_sec,
        mana_regen_per_sec=base_derived.mana_regen_per_sec,
    )


def resolve_attack_against_mob(
    tick: int,
    attacker_char_id: str,
    attacker_level: int,
    derived: DerivedCombatStats,
    weapon_type: str,
    attack_element: Element,
    mob: MobInstance,
    rng: random.Random,
    skill: Optional[SkillDef] = None,
    skill_book: Optional[SkillBook] = None,
    flanking_bonus: bool = False,
) -> DamageEvent:
    """Resolve one player auto-attack or offensive skill hit against `mob`."""
    tmpl = mob.template
    skill_id = skill.skill_id if skill is not None else "basic_attack"
    elem = skill.element if skill is not None else attack_element
    uses_magic = bool(skill.scales_with_spell_power) if skill is not None else False

    # Accuracy roll (spells have slight accuracy edge)
    eff_acc = derived.accuracy + (18 if uses_magic else 0) + (12 if flanking_bonus else 0)
    p_hit = hit_probability(eff_acc, tmpl.evasion)
    if rng.random() > p_hit:
        return DamageEvent(tick, attacker_char_id, f"mob:{mob.instance_id}", skill_id, 0, elem, "miss")

    if skill is not None and skill_book is not None:
        raw_power = float(skill_book.compute_skill_magnitude(skill, derived, now_ms=tick * 100))
    else:
        raw_power = float(derived.attack_power)

    if flanking_bonus:
        raw_power *= 1.12

    size_mult = 1.0 if uses_magic else weapon_size_multiplier(weapon_type, tmpl.size)
    elem_mult = elemental_multiplier(elem, tmpl.element)
    defense_stat = tmpl.magic_resist if uses_magic else tmpl.armor
    mit_mult = armor_mitigation_factor(defense_stat, attacker_level=attacker_level)

    # Outcome: crit vs glancing (when under-leveled) vs normal hit
    outcome = "hit"
    level_gap = tmpl.level - attacker_level
    glancing_prob = max(0.0, min(0.35, (level_gap - 8) * 0.025)) if not uses_magic else 0.0

    roll = rng.random()
    if roll < derived.crit_chance:
        outcome = "crit"
        raw_power *= derived.crit_multiplier
    elif roll < (derived.crit_chance + glancing_prob):
        outcome = "glancing"
        raw_power *= GLANCING_MULTIPLIER

    spread = rng.uniform(0.93, 1.07)
    final_dmg = max(1, int(round(raw_power * size_mult * elem_mult * mit_mult * spread)))

    mob.hp = max(0, mob.hp - final_dmg)
    threat_mult = skill.threat_multiplier if skill is not None else 1.0
    mob.threat_by_char[attacker_char_id] = mob.threat_by_char.get(attacker_char_id, 0.0) + final_dmg * threat_mult
    mob.target_char_id = select_highest_threat_target(mob)

    # World boss phase transitions at 60% and 25% HP
    if tmpl.is_world_boss and mob.hp > 0:
        hp_pct = mob.hp / float(tmpl.max_hp)
        if hp_pct <= 0.25 and mob.enraged_phase < 2:
            mob.enraged_phase = 2
        elif hp_pct <= 0.60 and mob.enraged_phase < 1:
            mob.enraged_phase = 1

    landed_status: Optional[StatusEffect] = None
    if mob.hp > 0 and skill is not None and skill.inflicts_status is not None and skill.status_base_chance > 0:
        eff = skill.inflicts_status
        dr_stacks = mob.diminishing_counts.get(eff, 0) if eff in CROWD_CONTROL_EFFECTS else 0
        boss_resist = 55 if tmpl.is_world_boss else (tmpl.level // 2)
        p_status = status_land_probability(
            eff,
            skill.status_base_chance,
            total_vitality=boss_resist,
            total_intellect=boss_resist,
            total_spirit=boss_resist,
            diminishing_stacks=dr_stacks,
        )
        if rng.random() < p_status:
            mob.active_statuses[eff] = (tick + max(10, skill.status_duration_ticks), attacker_char_id)
            if eff in CROWD_CONTROL_EFFECTS:
                mob.diminishing_counts[eff] = dr_stacks + 1
            landed_status = eff

    killed = mob.hp <= 0
    if killed:
        mob.alive = False
        mob.respawn_at_tick = tick + tmpl.respawn_ticks

    return DamageEvent(
        tick=tick,
        attacker_id=attacker_char_id,
        defender_id=f"mob:{mob.instance_id}",
        skill_id=skill_id,
        amount=final_dmg,
        element=elem,
        outcome=outcome,
        inflicted_status=landed_status,
        killed_target=killed,
    )


def select_highest_threat_target(mob: MobInstance) -> Optional[str]:
    if not mob.threat_by_char:
        return mob.target_char_id
    return max(mob.threat_by_char.items(), key=lambda kv: kv[1])[0]


def tick_mob_statuses(mob: MobInstance, current_tick: int) -> Tuple[bool, Optional[str], int]:
    """Process active DoTs and crowd-control on `mob`.

    Returns `(killed_by_dot, killer_char_id, dot_damage)`.
    """
    if not mob.alive or not mob.active_statuses:
        return False, None, 0

    expired: List[StatusEffect] = []
    dot_dmg = 0
    killer: Optional[str] = None

    for eff, (exp_tick, src_char) in list(mob.active_statuses.items()):
        if current_tick >= exp_tick:
            expired.append(eff)
            continue
        if eff in DAMAGE_OVER_TIME_EFFECTS and (current_tick % 10 == 0):
            base_tick_dmg = max(4, int(mob.template.max_hp * 0.018))
            if mob.template.is_world_boss:
                base_tick_dmg = min(base_tick_dmg, 420)
            mob.hp = max(0, mob.hp - base_tick_dmg)
            dot_dmg += base_tick_dmg
            mob.threat_by_char[src_char] = mob.threat_by_char.get(src_char, 0.0) + base_tick_dmg * 0.8
            if mob.hp <= 0:
                mob.alive = False
                mob.respawn_at_tick = current_tick + mob.template.respawn_ticks
                killer = src_char
                break

    for eff in expired:
        mob.active_statuses.pop(eff, None)

    return (not mob.alive and killer is not None), killer, dot_dmg


def is_mob_stunned_or_asleep(mob: MobInstance, current_tick: int) -> bool:
    for eff in (StatusEffect.STUN, StatusEffect.SLEEP):
        entry = mob.active_statuses.get(eff)
        if entry is not None and current_tick < entry[0]:
            return True
    return False


def resolve_mob_retaliation(
    tick: int,
    mob: MobInstance,
    defender_char_id: str,
    defender_level: int,
    defender_derived: DerivedCombatStats,
    defender_stats: StatBlock,
    chill_ward: bool,
    aura_damage_reduction_pct: float,
    rng: random.Random,
) -> Tuple[int, Optional[StatusEffect]]:
    """Compute damage & status inflicted by `mob` attacking `defender_char_id`."""
    if not mob.alive or tick < mob.next_attack_tick:
        return 0, None
    if is_mob_stunned_or_asleep(mob, tick):
        mob.next_attack_tick = tick + 8
        return 0, None

    tmpl = mob.template
    chilled = StatusEffect.CHILL in mob.active_statuses or StatusEffect.SLOW in mob.active_statuses
    interval_ticks = 14 if not chilled else 20
    if mob.enraged_phase >= 2:
        interval_ticks = max(8, interval_ticks - 4)
    mob.next_attack_tick = tick + interval_ticks

    blinded = StatusEffect.BLIND in mob.active_statuses
    eff_acc = tmpl.accuracy - (35 if blinded else 0)
    if rng.random() > hit_probability(eff_acc, defender_derived.evasion):
        return 0, None

    silenced = StatusEffect.SILENCE in mob.active_statuses
    uses_magic = (tmpl.spell_power > tmpl.attack_power) and not silenced
    raw = float(tmpl.spell_power if uses_magic else tmpl.attack_power)
    if mob.enraged_phase == 1:
        raw *= 1.18
    elif mob.enraged_phase >= 2:
        raw *= 1.35

    defense_val = defender_derived.magic_resist if uses_magic else defender_derived.armor
    mit = armor_mitigation_factor(defense_val, attacker_level=tmpl.level)
    dr_mult = max(0.35, 1.0 - max(0.0, min(0.60, aura_damage_reduction_pct)))
    dmg = max(1, int(round(raw * mit * dr_mult * rng.uniform(0.90, 1.10))))

    inflicted: Optional[StatusEffect] = None
    if tmpl.inflicts_status is not None and tmpl.status_chance > 0:
        p_land = status_land_probability(
            tmpl.inflicts_status,
            tmpl.status_chance,
            total_vitality=defender_stats.vitality,
            total_intellect=defender_stats.intellect,
            total_spirit=defender_stats.spirit,
            chill_ward_rune=chill_ward,
        )
        if rng.random() < p_land:
            inflicted = tmpl.inflicts_status

    return dmg, inflicted


def step_mob_ai_movement(
    current_tick: int,
    gmap: GameMap,
    mob: MobInstance,
    player_positions: Mapping[str, Coord],
    rng: random.Random,
) -> Optional[str]:
    """Advance `mob`'s aggro acquisition, leash check, and movement toward/away from target."""
    if not mob.alive or is_mob_stunned_or_asleep(mob, current_tick):
        return None

    tmpl = mob.template
    # Leash if pulled > 16 tiles from home spawn
    leash_dist = abs(mob.pos[0] - mob.home_pos[0]) + abs(mob.pos[1] - mob.home_pos[1])
    if leash_dist > 16:
        mob.target_char_id = None
        mob.threat_by_char.clear()
        step_path = gmap.find_path(mob.pos, mob.home_pos, max_expansions=80)
        if step_path:
            mob.pos = step_path[0]
        return None

    # Acquire aggro on nearby visible player if territorial / pack_assist / world_boss
    if mob.target_char_id not in player_positions:
        mob.target_char_id = None
        if tmpl.behavior in {MobBehavior.TERRITORIAL, MobBehavior.PACK_ASSIST, MobBehavior.WORLD_BOSS}:
            aggro_r = 7 if tmpl.is_world_boss else 4
            for cid, ppos in player_positions.items():
                dist = max(abs(ppos[0] - mob.pos[0]), abs(ppos[1] - mob.pos[1]))
                if dist <= aggro_r and gmap.has_line_of_sight(mob.pos, ppos):
                    mob.target_char_id = cid
                    mob.threat_by_char[cid] = max(mob.threat_by_char.get(cid, 0.0), 10.0)
                    break

    # Pack assist: alert nearby pack mates of same species within 4 tiles
    if mob.target_char_id and tmpl.behavior == MobBehavior.PACK_ASSIST:
        for other in gmap.mobs.values():
            if other.alive and other.instance_id != mob.instance_id and other.template.mob_id == tmpl.mob_id:
                if other.target_char_id is None:
                    d = max(abs(other.pos[0] - mob.pos[0]), abs(other.pos[1] - mob.pos[1]))
                    if d <= 4:
                        other.target_char_id = mob.target_char_id
                        other.threat_by_char[mob.target_char_id] = 5.0

    if mob.target_char_id is None:
        # Occasional idle wander within 3 tiles of home_pos
        if current_tick % 18 == (mob.instance_id % 18) and rng.random() < 0.35:
            dx, dy = rng.choice(((1, 0), (-1, 0), (0, 1), (0, -1)))
            cand = (mob.pos[0] + dx, mob.pos[1] + dy)
            if gmap.is_walkable(cand) and abs(cand[0] - mob.home_pos[0]) + abs(cand[1] - mob.home_pos[1]) <= 3:
                mob.pos = cand
        return None

    tpos = player_positions[mob.target_char_id]
    cheb_dist = max(abs(tpos[0] - mob.pos[0]), abs(tpos[1] - mob.pos[1]))

    # Ranged kite mobs step back if player is adjacent
    if tmpl.behavior == MobBehavior.RANGED_KITE and cheb_dist == 1 and current_tick % 4 == 0:
        best_step = mob.pos
        best_d = cheb_dist
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            cand = (mob.pos[0] + dx, mob.pos[1] + dy)
            if gmap.is_walkable(cand):
                nd = max(abs(tpos[0] - cand[0]), abs(tpos[1] - cand[1]))
                if nd > best_d:
                    best_d = nd
                    best_step = cand
        mob.pos = best_step
        return mob.target_char_id

    if cheb_dist > tmpl.attack_range and current_tick % 3 == 0:
        path = gmap.find_path(mob.pos, tpos, max_expansions=60)
        if path:
            mob.pos = path[0]

    return mob.target_char_id


def choose_offensive_skill_for_turn(
    char_class: CharacterClass,
    skill_book: SkillBook,
    current_mana: int,
    current_stamina: int,
    nearby_enemy_count: int,
    now_ms: int,
) -> Optional[SkillDef]:
    """Select the highest-priority ready offensive/buff skill given resources and crowd size."""
    learned = [
        SKILL_CATALOG[sid]
        for sid, rk in skill_book.ranks.items()
        if rk > 0 and sid in SKILL_CATALOG
    ]
    ready: List[SkillDef] = []
    for sk in learned:
        if not skill_book.is_ready(sk.skill_id, now_ms):
            continue
        if sk.resource_kind == ResourceKind.MANA and current_mana < sk.resource_cost:
            continue
        if sk.resource_kind == ResourceKind.STAMINA and current_stamina < sk.resource_cost:
            continue
        if sk.category in {SkillCategory.MELEE_STRIKE, SkillCategory.RANGED_SHOT, SkillCategory.OFFENSIVE_SPELL, SkillCategory.UTILITY_CONTROL}:
            ready.append(sk)

    if not ready:
        return None

    def priority(sk: SkillDef) -> float:
        is_aoe = sk.target_type in {TargetType.GROUND_AOE, TargetType.CONE_FRONT, TargetType.LINE_PIERCE}
        aoe_bonus = 2.0 if (is_aoe and nearby_enemy_count >= 2) else 0.0
        combo_bonus = 1.5 if (sk.combo_after and skill_book.last_skill_id == sk.combo_after) else 0.0
        return sk.power_ratio + aoe_bonus + combo_bonus + sk.unlock_mastery_rank * 0.02

    return max(ready, key=priority)


def distribute_kill_rewards(
    mob: MobInstance,
    killer_char_id: str,
    party_member_ids: Sequence[str],
    xp_multiplier: float,
    loot_multiplier: float,
    gmap: GameMap,
    current_tick: int,
    rng: random.Random,
) -> Tuple[Dict[str, Tuple[int, int]], int, List[GroundLoot]]:
    """Compute per-character `(base_xp, mastery_xp)` shares, gold bounty, and ground loot drops."""
    tmpl = mob.template
    participants = list(dict.fromkeys(party_member_ids)) if party_member_ids else [killer_char_id]
    n_share = len(participants)

    # Small party synergy bonus (+8% per extra party member up to 4)
    synergy = 1.0 + min(3, n_share - 1) * 0.08
    total_base_xp = max(1, int(round(tmpl.base_xp * xp_multiplier * synergy)))
    total_mast_xp = max(1, int(round(tmpl.mastery_xp * xp_multiplier * synergy)))

    per_base = max(1, total_base_xp // n_share)
    per_mast = max(1, total_mast_xp // n_share)
    xp_shares = {cid: (per_base, per_mast) for cid in participants}

    gold_bounty = max(1, int(round(tmpl.gold_bounty * rng.uniform(0.85, 1.15))))
    dropped: List[GroundLoot] = []
    for item_id, base_prob in tmpl.drops:
        eff_prob = min(0.92, base_prob * loot_multiplier)
        if rng.random() <= eff_prob:
            dropped.append(
                gmap.drop_loot(
                    item_id=item_id,
                    qty=1,
                    pos=mob.pos,
                    owner_char_id=killer_char_id,
                    current_tick=current_tick,
                )
            )

    return xp_shares, gold_bounty, dropped
