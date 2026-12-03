"""Autonomous resident activity state machines acting strictly through ScreenSnapshot and Hands."""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List, Mapping, Optional, Sequence, Tuple

from everfeld.combat import (
    choose_offensive_skill_for_turn,
    distribute_kill_rewards,
    resolve_attack_against_mob,
)
from everfeld.crafting import (
    RECIPE_CATALOG,
    RESOURCE_NODE_TEMPLATES,
    execute_craft,
    harvest_resource_node,
)
from everfeld.dungeons import (
    DUNGEON_SPECS,
    DungeonDifficulty,
    DungeonInstance,
    DungeonTheme,
)
from everfeld.economy import GoldLedger, MarketController, TownBank
from everfeld.guilds import GuildRegistry, PartyRegistry
from everfeld.hands import ChatUtterance, HandController
from everfeld.items import (
    ITEM_CATALOG,
    SAFE_UPGRADE_CAP,
    WEARABLE_SLOTS,
    EquipSlot,
    ItemCategory,
    attempt_forge_upgrade,
    forge_upgrade_fee_and_reagent,
)
from everfeld.knowledge import ask_price
from everfeld.person import CharacterRecord, Person
from everfeld.skills import (
    SKILL_CATALOG,
    ResourceKind,
    SkillCategory,
)
from everfeld.stats import CharacterClass, swing_interval_ms
from everfeld.world import (
    Coord,
    GameMap,
    ScreenSnapshot,
    StallListing,
    VisibleMob,
)


class ActivityKind(str, Enum):
    HUNTING = "hunting"
    GATHERING = "gathering"
    CRAFTING_RUN = "crafting_run"
    MARKET_BROWSING = "market_browsing"
    TOWN_UPKEEP = "town_upkeep"
    DUNGEON_DELVE = "dungeon_delve"
    SOCIAL_IDLE = "social_idle"


ZONE_GRAPH_NEIGHBORS: Dict[str, Tuple[str, ...]] = {
    "haven": ("sunmeadow", "cinder_cavern", "training_grounds"),
    "sunmeadow": ("haven", "whisperwood"),
    "whisperwood": ("sunmeadow",),
    "cinder_cavern": ("haven", "frostpeak_pass"),
    "frostpeak_pass": ("cinder_cavern", "sunken_crypt"),
    "sunken_crypt": ("frostpeak_pass", "abyssal_keep"),
    "abyssal_keep": ("sunken_crypt",),
    "training_grounds": ("haven",),
}

SAFE_LOCAL_CHAT_PHRASES: Dict[ActivityKind, Tuple[str, ...]] = {
    ActivityKind.HUNTING: (
        "watch the pack pulls near the ridge",
        "good spawn pace over here today",
        "need a breather for mana in a sec",
        "nice crit on that pull",
        "heading back to haven soon to repair",
    ),
    ActivityKind.GATHERING: (
        "found a fresh ore seam by the wall",
        "herbs are respawning fast along the road",
        "bags nearly full of ore already",
        "saving up mythril for a new blade",
    ),
    ActivityKind.CRAFTING_RUN: (
        "hoping for a fine roll at the anvil",
        "stocking up healing vials before the next run",
        "etching a batch of runes at the altar",
        "blacksmith fees add up quick",
    ),
    ActivityKind.MARKET_BROWSING: (
        "checking market row for cheap flux",
        "listed extra materials on my stall",
        "prices on runes vary wildly today",
        "found a solid deal on potions",
    ),
    ActivityKind.TOWN_UPKEEP: (
        "turning in bounties at the quartermaster",
        "dropping spare coin in the vault",
        "getting armor repaired before heading out",
    ),
    ActivityKind.DUNGEON_DELVE: (
        "pull the hall lever before the boss gate",
        "watch the floor traps in this room",
        "focus adds first when boss shifts phase",
        "solid clear everyone",
    ),
    ActivityKind.SOCIAL_IDLE: (
        "taking five by the waystone",
        "sorting out my inventory weights",
        "anyone running ember vault later",
    ),
}

STALL_TITLES_BY_TEMPERAMENT: Dict[str, Tuple[str, ...]] = {
    "undercut": ("Quick Clearance", "Fast Deals", "Fair Field Loot"),
    "round": ("Supply Post", "Clean Stack Shop", "Haven Goods"),
    "stubborn": ("Select Reserves", "Artisan Stock", "Rare Curios"),
    "panic": ("Need Bag Space!", "Everything Must Go", "Cheap Mats"),
    "joke": ("Museum Showcase", "Trophy Cabinet", "Look & Offer"),
}


def next_zone_hop_toward(current_map: str, goal_map: str) -> Optional[str]:
    """Shortest zone-graph hop from `current_map` toward `goal_map`."""
    if current_map == goal_map:
        return None
    queue: List[Tuple[str, List[str]]] = [(current_map, [])]
    visited = {current_map}
    while queue:
        node, path = queue.pop(0)
        for nb in ZONE_GRAPH_NEIGHBORS.get(node, ()):
            if nb == goal_map:
                return (path + [nb])[0]
            if nb not in visited:
                visited.add(nb)
                queue.append((nb, path + [nb]))
    return None


def select_hunting_zone_for_resident(person: Person, char: CharacterRecord, rng: random.Random) -> str:
    quest_hint = char.quest_journal.preferred_hunting_zone_hint()
    if quest_hint and quest_hint in ZONE_GRAPH_NEIGHBORS:
        # Respect personal danger memory if resident died repeatedly there
        if person.knowledge.zone_impression(quest_hint).danger_score() < 0.75:
            return quest_hint

    lv = char.level + int((person.traits.risk_tolerance - 0.5) * 14)
    if lv < 18:
        candidates = ("sunmeadow",)
    elif lv < 38:
        candidates = ("whisperwood", "sunmeadow")
    elif lv < 55:
        candidates = ("cinder_cavern", "whisperwood")
    elif lv < 67:
        candidates = ("frostpeak_pass", "cinder_cavern")
    elif lv < 80:
        candidates = ("sunken_crypt", "frostpeak_pass")
    else:
        candidates = ("abyssal_keep", "sunken_crypt")

    # Prefer less dangerous / higher perceived XP zone from subjective memory
    scored: List[Tuple[float, str]] = []
    for zid in candidates:
        imp = person.knowledge.zone_impression(zid)
        safety_score = 1.0 - imp.danger_score() * 0.65
        crowd_pen = min(0.25, imp.crowded_sightings * 0.03)
        scored.append((safety_score - crowd_pen + rng.uniform(-0.08, 0.08), zid))
    scored.sort(reverse=True)
    return scored[0][1]


def select_dungeon_theme_for_level(level: int) -> Optional[DungeonTheme]:
    if level >= 80:
        return DungeonTheme.ABYSSAL_SPIRE
    if level >= 66:
        return DungeonTheme.SUNKEN_CATACOMBS
    if level >= 55:
        return DungeonTheme.GLACIAL_SANCTUM
    if level >= 40:
        return DungeonTheme.EMBER_VAULT
    return None


@dataclass
class ChatEventRecord:
    tick: int
    map_id: str
    sender_char_id: str
    sender_is_minor: bool
    audience_has_minor: bool
    text: str
    typing_ms: int


@dataclass
class OnlineSession:
    """Live runtime state of an online simulated resident."""

    person: Person
    char: CharacterRecord
    hands: HandController
    login_tick: int
    planned_logout_tick: int
    activity: ActivityKind = ActivityKind.TOWN_UPKEEP
    activity_until_tick: int = 0
    destination_map: str = "haven"
    waypoint_queue: List[Coord] = field(default_factory=list)
    locked_mob_instance_id: Optional[int] = None
    next_swing_tick: int = 0
    potion_haste_until_tick: int = 0
    active_dungeon_uid: Optional[str] = None
    extra_swings_after_kill: int = 0
    post_kill_loot_pauses: int = 0
    pending_loot_ready_tick: int = 0
    next_chat_eligible_tick: int = 120


def choose_next_activity(session: OnlineSession, current_tick: int, rng: random.Random) -> ActivityKind:
    p = session.person
    ch = session.char

    # Check urgent upkeep needs first
    repair_needed = any(eq.durability <= max(18, int(eq.definition().max_durability * 0.28)) for eq in ch.inventory.equipped.values())
    ready_quests = ch.quest_journal.ready_quest_ids(inventory=ch.inventory)
    weight_ratio = ch.inventory.current_weight() / float(max(1, ch.inventory.max_weight))
    healing_pots = (
        ch.inventory.count("crimson_vial")
        + ch.inventory.count("amber_draught")
        + ch.inventory.count("sunspire_elixir")
    )

    if repair_needed or ready_quests or healing_pots <= 1 or weight_ratio >= 0.85:
        session.destination_map = "haven"
        session.activity_until_tick = current_tick + rng.randint(140, 260)
        return ActivityKind.TOWN_UPKEEP

    # Weighted choice driven by personal traits
    weights: List[Tuple[ActivityKind, float]] = [
        (ActivityKind.HUNTING, 0.36 + p.traits.competitiveness * 0.25),
        (ActivityKind.GATHERING, 0.14 + p.traits.craft_affinity * 0.26),
        (ActivityKind.CRAFTING_RUN, 0.10 + p.traits.craft_affinity * 0.22),
        (ActivityKind.MARKET_BROWSING, 0.12 + p.traits.bargain_hunger * 0.24 + p.economy_savvy * 0.12),
        (ActivityKind.SOCIAL_IDLE, 0.05 + p.traits.sociability * 0.08),
    ]
    if ch.level >= 40 and select_dungeon_theme_for_level(ch.level) is not None:
        weights.append((ActivityKind.DUNGEON_DELVE, 0.10 + p.traits.dungeon_ambition * 0.24))

    total_w = sum(w for _, w in weights)
    pick_r = rng.uniform(0.0, total_w)
    acc = 0.0
    chosen = ActivityKind.HUNTING
    for kind, w in weights:
        acc += w
        if pick_r <= acc:
            chosen = kind
            break

    if chosen in {ActivityKind.CRAFTING_RUN, ActivityKind.MARKET_BROWSING, ActivityKind.SOCIAL_IDLE}:
        session.destination_map = "haven"
    elif chosen in {ActivityKind.HUNTING, ActivityKind.GATHERING}:
        session.destination_map = select_hunting_zone_for_resident(p, ch, rng)

    dwell = rng.randint(240, 620)
    session.activity_until_tick = current_tick + dwell
    session.waypoint_queue.clear()
    session.locked_mob_instance_id = None
    return chosen


def _consume_recovery_item_if_needed(
    session: OnlineSession,
    current_tick: int,
    rng: random.Random,
    reaction_sink: List[int],
) -> bool:
    ch = session.char
    derived = ch.derived_stats(potion_haste_pct=0.14 if current_tick < session.potion_haste_until_tick else 0.0)
    hp_ratio = ch.hp / float(max(1, derived.max_hp))
    mp_ratio = ch.mana / float(max(1, derived.max_mana))

    # Panic or normal healing threshold
    threshold = 0.52 + (1.0 - session.person.traits.risk_tolerance) * 0.15
    if hp_ratio <= threshold:
        for pot_id in ("sunspire_elixir", "amber_draught", "hearth_stew", "crimson_vial"):
            if ch.inventory.count(pot_id) > 0:
                defn = ITEM_CATALOG[pot_id]
                ch.inventory.remove(pot_id, 1)
                ch.hp = min(derived.max_hp, ch.hp + defn.heal_hp)
                ch.mana = min(derived.max_mana, ch.mana + defn.restore_mana)
                ch.stamina = min(derived.max_stamina, ch.stamina + defn.restore_stamina)
                ms = session.hands.schedule_action_cooldown(current_tick, rng, complexity=0.85)
                reaction_sink.append(ms)
                return True

    if mp_ratio <= 0.30:
        for mana_id in ("starlight_infusion", "frostberry_tart", "azure_tonic"):
            if ch.inventory.count(mana_id) > 0:
                defn = ITEM_CATALOG[mana_id]
                ch.inventory.remove(mana_id, 1)
                ch.mana = min(derived.max_mana, ch.mana + defn.restore_mana)
                ms = session.hands.schedule_action_cooldown(current_tick, rng, complexity=0.85)
                reaction_sink.append(ms)
                return True

    if current_tick >= session.potion_haste_until_tick and ch.inventory.count("swiftfoot_brew") > 0:
        if session.activity in {ActivityKind.HUNTING, ActivityKind.DUNGEON_DELVE} and rng.random() < 0.08:
            ch.inventory.remove("swiftfoot_brew", 1)
            session.potion_haste_until_tick = current_tick + 300
            ch.stamina = min(derived.max_stamina, ch.stamina + 60)
            ms = session.hands.schedule_action_cooldown(current_tick, rng, complexity=0.9)
            reaction_sink.append(ms)
            return True

    return False


def _step_movement_along_waypoints(
    session: OnlineSession,
    gmap: GameMap,
    goal: Coord,
    rng: random.Random,
) -> bool:
    """Move 1 tile along A* path toward `goal`; returns True if already within 1 tile of `goal`."""
    ch = session.char
    if max(abs(ch.pos[0] - goal[0]), abs(ch.pos[1] - goal[1])) <= 1:
        session.waypoint_queue.clear()
        return True

    if not session.waypoint_queue or session.waypoint_queue[-1] != goal:
        clicked_goal = session.hands.click_tile_with_scatter(goal, gmap.is_walkable, rng)
        session.waypoint_queue = gmap.find_path(ch.pos, clicked_goal, max_expansions=260)

    if session.waypoint_queue:
        nxt = session.waypoint_queue.pop(0)
        if gmap.is_walkable(nxt):
            ch.pos = nxt
        else:
            session.waypoint_queue.clear()
    return max(abs(ch.pos[0] - goal[0]), abs(ch.pos[1] - goal[1])) <= 1


def _travel_toward_zone(
    session: OnlineSession,
    maps: Mapping[str, GameMap],
    ledger: GoldLedger,
    current_tick: int,
    rng: random.Random,
    reaction_sink: List[int],
) -> bool:
    """Advance toward `session.destination_map` via portals. Returns True once inside destination."""
    ch = session.char
    if ch.map_id == session.destination_map:
        return True

    next_hop = next_zone_hop_toward(ch.map_id, session.destination_map)
    if next_hop is None:
        session.destination_map = ch.map_id
        return True

    cur_map = maps[ch.map_id]
    target_portal = None
    for portal in cur_map.portals.values():
        if portal.dst_map == next_hop:
            target_portal = portal
            break

    if target_portal is None:
        session.destination_map = ch.map_id
        return True

    reached = _step_movement_along_waypoints(session, cur_map, target_portal.src_pos, rng)
    if reached or ch.pos == target_portal.src_pos:
        if target_portal.toll_gold > 0:
            if ch.gold < target_portal.toll_gold:
                # Fall back to toll-free Sunmeadow route
                session.destination_map = "sunmeadow"
                return False
            ch.gold -= target_portal.toll_gold
            ledger.record_sink("waystone_tolls", target_portal.toll_gold)
        ch.map_id = target_portal.dst_map
        ch.pos = target_portal.dst_pos
        session.waypoint_queue.clear()
        session.locked_mob_instance_id = None
        ch.quest_journal.record_zone_visit(ch.map_id)
        ms = session.hands.schedule_action_cooldown(current_tick, rng, complexity=1.05)
        reaction_sink.append(ms)
    return ch.map_id == session.destination_map


def _cast_self_or_ally_support_skill(
    session: OnlineSession,
    screen: ScreenSnapshot,
    online_by_char: Mapping[str, OnlineSession],
    parties: PartyRegistry,
    current_tick: int,
    rng: random.Random,
) -> bool:
    ch = session.char
    now_ms = current_tick * 100
    derived = ch.derived_stats()

    # Cleric party healing on visible injured party members
    if ch.char_class == CharacterClass.CLERIC and ch.skill_book.is_ready("mending_light", now_ms):
        sk_heal = SKILL_CATALOG["mending_light"]
        if ch.mana >= sk_heal.resource_cost:
            party = parties.party_for(ch.char_id)
            candidates = [ch]
            if party is not None:
                vis_ids = {vp.char_id for vp in screen.visible_players}
                for mid in party.member_ids:
                    if mid in vis_ids and mid in online_by_char:
                        candidates.append(online_by_char[mid].char)
            injured = [
                ally
                for ally in candidates
                if ally.hp < int(ally.derived_stats().max_hp * 0.72)
            ]
            if injured:
                target_ally = min(injured, key=lambda a: a.hp / float(max(1, a.derived_stats().max_hp)))
                heal_amt = ch.skill_book.compute_skill_magnitude(sk_heal, derived, now_ms)
                ally_max = target_ally.derived_stats().max_hp
                target_ally.hp = min(ally_max, target_ally.hp + heal_amt)
                ch.mana -= sk_heal.resource_cost
                ch.skill_book.trigger_cooldown(sk_heal, derived, now_ms)
                if target_ally.char_id != ch.char_id and target_ally.char_id in online_by_char:
                    online_by_char[target_ally.char_id].person.knowledge.adjust_peer_trust(ch.char_id, 0.08)
                return True

    # Self defensive buffs before or during combat
    for buff_id in ("iron_bastion", "arcane_barrier", "windrunner_focus", "tempering_chant", "sanctuary_hymn"):
        if not ch.skill_book.is_ready(buff_id, now_ms):
            continue
        sk = SKILL_CATALOG[buff_id]
        if sk.grants_aura is None or ch.auras.has(sk.grants_aura.aura_id):
            continue
        if sk.resource_kind == ResourceKind.MANA and ch.mana < sk.resource_cost:
            continue
        if sk.resource_kind == ResourceKind.STAMINA and ch.stamina < sk.resource_cost:
            continue
        if sk.resource_kind == ResourceKind.MANA:
            ch.mana -= sk.resource_cost
        else:
            ch.stamina -= sk.resource_cost
        ch.auras.apply(sk.grants_aura, source_id=ch.char_id)
        ch.skill_book.trigger_cooldown(sk, derived, now_ms)
        return True

    return False


def _step_hunting_in_map(
    session: OnlineSession,
    gmap: GameMap,
    screen: ScreenSnapshot,
    online_by_char: Mapping[str, OnlineSession],
    parties: PartyRegistry,
    guilds: GuildRegistry,
    ledger: GoldLedger,
    current_tick: int,
    rng: random.Random,
    reaction_sink: List[int],
    combat_events_sink: List[Tuple[int, str, str, str, int, bool]],
) -> None:
    ch = session.char
    person = session.person

    # 1. Pick up nearby unlocked visible loot after human post-kill recognition pause
    if current_tick >= session.pending_loot_ready_tick:
        for gl in screen.visible_loot:
            if gl.owner_char_id is not None and gl.owner_char_id != ch.char_id and current_tick < gl.owner_unlock_tick:
                continue
            if not ch.inventory.can_carry(gl.item_id, gl.qty):
                continue
            if _step_movement_along_waypoints(session, gmap, gl.pos, rng):
                claimed = gmap.claim_ground_loot(gl.loot_id, ch.char_id, ch.pos, current_tick)
                if claimed is not None:
                    ch.inventory.add(claimed.item_id, claimed.qty)
                    ms = session.hands.schedule_action_cooldown(current_tick, rng, complexity=0.9)
                    reaction_sink.append(ms)
                return
            return

    # 2. Cast healing or defensive aura if appropriate
    if screen.visible_mobs and _cast_self_or_ally_support_skill(
        session, screen, online_by_char, parties, current_tick, rng
    ):
        ms = session.hands.schedule_action_cooldown(current_tick, rng, complexity=1.0)
        reaction_sink.append(ms)
        return

    # 3. Select a visible mob from ScreenSnapshot
    chosen_vis: Optional[VisibleMob] = None
    if session.locked_mob_instance_id is not None:
        for vm in screen.visible_mobs:
            if vm.instance_id == session.locked_mob_instance_id:
                chosen_vis = vm
                break

    if chosen_vis is None:
        affordable_mobs = [
            vm
            for vm in screen.visible_mobs
            if (not vm.is_world_boss or ch.level >= 85)
            and vm.level <= ch.level + int(8 + person.traits.risk_tolerance * 12)
        ]
        pool = affordable_mobs if affordable_mobs else [vm for vm in screen.visible_mobs if not vm.is_world_boss]
        if pool:
            chosen_vis = min(
                pool,
                key=lambda vm: abs(vm.pos[0] - ch.pos[0]) + abs(vm.pos[1] - ch.pos[1]),
            )
            session.locked_mob_instance_id = chosen_vis.instance_id

    if chosen_vis is None:
        # Explore map toward an unvisited quadrant
        roam_goal = gmap.random_walkable_cell(rng)
        _step_movement_along_waypoints(session, gmap, roam_goal, rng)
        return

    gear_info = ch.inventory.aggregate_equipped_stats()
    haste_b = 0.14 if current_tick < session.potion_haste_until_tick else 0.0
    derived = ch.derived_stats(potion_haste_pct=haste_b)
    now_ms = current_tick * 100

    sk_off = choose_offensive_skill_for_turn(
        char_class=ch.char_class,
        skill_book=ch.skill_book,
        current_mana=ch.mana,
        current_stamina=ch.stamina,
        nearby_enemy_count=len(screen.visible_mobs),
        now_ms=now_ms,
    )
    desired_range = sk_off.max_range if sk_off is not None else (7 if bool(gear_info["is_ranged"]) else 1)
    dist = max(abs(chosen_vis.pos[0] - ch.pos[0]), abs(chosen_vis.pos[1] - ch.pos[1]))

    if dist > max(1, desired_range):
        _step_movement_along_waypoints(session, gmap, chosen_vis.pos, rng)
        return

    if current_tick < session.next_swing_tick:
        return

    mob_inst = gmap.get_visible_mob_for_combat(chosen_vis.instance_id, ch.pos, radius=screen.radius)
    if mob_inst is None:
        session.locked_mob_instance_id = None
        return

    if sk_off is not None:
        if sk_off.resource_kind == ResourceKind.MANA:
            ch.mana = max(0, ch.mana - sk_off.resource_cost)
        else:
            ch.stamina = max(0, ch.stamina - sk_off.resource_cost)
        ch.skill_book.trigger_cooldown(sk_off, derived, now_ms)

    party = parties.party_for(ch.char_id)
    char_locs = {s.char.char_id: (s.char.map_id, s.char.pos) for s in online_by_char.values()}
    nearby_party = (
        party.members_within_range(gmap.map_id, ch.pos, char_locs)
        if party is not None
        else [ch.char_id]
    )

    dmg_event = resolve_attack_against_mob(
        tick=current_tick,
        attacker_char_id=ch.char_id,
        attacker_level=ch.level,
        derived=derived,
        weapon_type=str(gear_info["weapon_type"]),
        attack_element=gear_info["weapon_element"],  # type: ignore[arg-type]
        mob=mob_inst,
        rng=rng,
        skill=sk_off,
        skill_book=ch.skill_book,
        flanking_bonus=(len(nearby_party) >= 2),
    )
    combat_events_sink.append(
        (current_tick, dmg_event.attacker_id, dmg_event.defender_id, dmg_event.skill_id, dmg_event.amount, dmg_event.killed_target)
    )

    # Weapon durability wear occasionally
    if EquipSlot.WEAPON in ch.inventory.equipped and rng.random() < 0.08:
        ch.inventory.equipped[EquipSlot.WEAPON].apply_wear(1)

    swing_ticks = max(2, swing_interval_ms(derived.attack_speed) // 100)
    session.next_swing_tick = current_tick + swing_ticks
    ms = session.hands.schedule_action_cooldown(current_tick, rng, complexity=0.95)
    reaction_sink.append(ms)

    if dmg_event.killed_target:
        session.locked_mob_instance_id = None
        if session.hands.rolls_post_kill_extra_swing(rng):
            session.extra_swings_after_kill += 1
            session.next_swing_tick += 2

        # Human recognition pause before looting ground drop
        loot_ms, loot_delay = session.hands.reaction_delay_ticks(rng, complexity=1.1)
        reaction_sink.append(loot_ms)
        session.pending_loot_ready_tick = current_tick + loot_delay
        session.post_kill_loot_pauses += 1

        guild = guilds.guild_for(ch.char_id)
        guild_xp_pct = guild.active_bonuses()[0] if guild is not None else 0.0
        xp_shares, bounty_gold, _ = distribute_kill_rewards(
            mob=mob_inst,
            killer_char_id=ch.char_id,
            party_member_ids=nearby_party,
            xp_multiplier=1.0 + guild_xp_pct,
            loot_multiplier=1.0,
            gmap=gmap,
            current_tick=current_tick,
            rng=rng,
        )
        ch.gold += bounty_gold
        ledger.record_mint("mob_bounties", bounty_gold)

        for member_cid, (bxp, mxp) in xp_shares.items():
            target_sess = online_by_char.get(member_cid)
            if target_sess is not None:
                target_sess.char.kills += 1
                target_sess.char.grant_experience(bxp, mxp, rng)
                target_sess.char.quest_journal.record_kill(mob_inst.template.mob_id, 1)
                target_sess.person.knowledge.record_zone_combat_outcome(
                    gmap.map_id, killed_mob=True, died=False, xp_gained=bxp
                )
                if member_cid != ch.char_id:
                    target_sess.person.knowledge.adjust_peer_trust(ch.char_id, 0.03)
                    person.knowledge.adjust_peer_trust(member_cid, 0.03)


def _step_gathering(
    session: OnlineSession,
    gmap: GameMap,
    screen: ScreenSnapshot,
    current_tick: int,
    rng: random.Random,
    reaction_sink: List[int],
) -> None:
    ch = session.char
    person = session.person

    harvestable = [
        (nid, ntype, npos)
        for nid, ntype, npos in screen.visible_nodes
        if ntype in RESOURCE_NODE_TEMPLATES
        and ch.professions.rank(RESOURCE_NODE_TEMPLATES[ntype].profession) >= RESOURCE_NODE_TEMPLATES[ntype].min_skill
    ]

    if harvestable:
        nid, ntype, npos = min(
            harvestable,
            key=lambda item: abs(item[2][0] - ch.pos[0]) + abs(item[2][1] - ch.pos[1]),
        )
        if _step_movement_along_waypoints(session, gmap, npos, rng):
            tmpl = gmap.consume_resource_node_charge(nid, ch.pos, current_tick)
            if tmpl is not None:
                gained, _ = harvest_resource_node(tmpl, ch.inventory, ch.professions, rng)
                ch.nodes_harvested += 1
                for iid, qty in gained:
                    ch.quest_journal.record_gather(iid, qty)
                person.knowledge.remember_resource_node(gmap.map_id, ntype, npos, harvested=bool(gained))
                ms = session.hands.schedule_action_cooldown(current_tick, rng, complexity=1.0)
                reaction_sink.append(ms)
        return

    remembered = person.knowledge.best_remembered_spot(gmap.map_id)
    goal = remembered if remembered is not None else gmap.random_walkable_cell(rng)
    _step_movement_along_waypoints(session, gmap, goal, rng)


def _step_town_upkeep_and_crafting(
    session: OnlineSession,
    haven: GameMap,
    screen: ScreenSnapshot,
    bank: TownBank,
    guilds: GuildRegistry,
    ledger: GoldLedger,
    current_tick: int,
    rng: random.Random,
    reaction_sink: List[int],
    quest_events_sink: List[Tuple[int, str, str, int]],
) -> None:
    ch = session.char
    person = session.person

    # Walk toward central plaza if far from Haven NPCs
    plaza = haven.spawn_point
    if max(abs(ch.pos[0] - plaza[0]), abs(ch.pos[1] - plaza[1])) > 10:
        _step_movement_along_waypoints(session, haven, plaza, rng)
        return

    # 1. Full heal at Healer Maren
    ch.full_restore()

    # 2. Repair worn equipment at Master Smith Torvak
    rep_cost = ch.inventory.total_repair_cost()
    if rep_cost > 0 and ch.gold >= rep_cost:
        paid = ch.inventory.repair_all_equipped()
        ch.gold -= paid
        ledger.record_sink("repair_fees", paid)

    # 3. Turn in completed quests & pick up new ones
    for qid in list(ch.quest_journal.ready_quest_ids(inventory=ch.inventory)):
        reward = ch.quest_journal.turn_in_quest(qid, ch.inventory, current_tick)
        if reward is not None:
            ch.gold += reward.gold_gained
            ledger.record_mint("quest_rewards", reward.gold_gained)
            ch.grant_experience(reward.base_xp_gained, reward.mastery_xp_gained, rng)
            quest_events_sink.append((current_tick, ch.char_id, qid, reward.gold_gained))
    ch.quest_journal.auto_accept_eligible_quests(ch.level, current_tick)

    # 4. Craft recipes if in CRAFTING_RUN or holding ingredients
    stations = ("forge", "alchemy_table", "rune_altar", "hearth")
    for recipe in RECIPE_CATALOG.values():
        res = execute_craft(
            recipe=recipe,
            inventory=ch.inventory,
            prof_book=ch.professions,
            available_gold=ch.gold,
            crafter_name=ch.name,
            spirit_stat=ch.stats.spirit,
            rng=rng,
            available_stations=stations,
        )
        if res.succeeded:
            ch.gold -= res.gold_spent
            if res.gold_spent > 0:
                ledger.record_sink("crafting_fees", res.gold_spent)
            ch.items_crafted += res.quantity
            ch.quest_journal.record_craft(res.item_id, res.quantity)
            for slot in WEARABLE_SLOTS:
                ch.inventory.equip_best_for_slot(slot, ch.level)
            ch.inventory.socket_available_runes()
            ms = session.hands.schedule_action_cooldown(current_tick, rng, complexity=1.15)
            reaction_sink.append(ms)
            return

    # 5. Restock healing & mana potions at Provisioner Orin (with faction discount)
    discount = ch.quest_journal.factions.best_merchant_discount()
    pot_id = "amber_draught" if ch.level >= 25 and ch.gold >= 1600 else "crimson_vial"
    if ch.inventory.count(pot_id) < 6:
        unit_cost = max(5, int(round(ITEM_CATALOG[pot_id].npc_buy * (1.0 - discount))))
        buy_n = min(6, ch.gold // max(1, unit_cost))
        if buy_n > 0 and ch.inventory.can_carry(pot_id, buy_n):
            total_cost = buy_n * unit_cost
            ch.gold -= total_cost
            ledger.record_sink("npc_shop_purchases", total_cost)
            ch.inventory.add(pot_id, buy_n)

    # 6. Impatient residents sell low-tier surplus trophies to NPC merchant; thrifty ones save for Market Row
    if person.traits.patience < 0.32:
        for iid, qty in ch.inventory.sellable_surplus_items():
            defn = ITEM_CATALOG[iid]
            if defn.category == ItemCategory.TROPHY and defn.npc_sell <= 60:
                sell_q = min(qty, 6)
                if ch.inventory.remove(iid, sell_q):
                    proceeds = sell_q * defn.npc_sell
                    ch.gold += proceeds
                    ledger.record_mint("npc_item_sales", proceeds)

    # 7. Attempt safe or ambitious weapon forging when carrying flux/crystals
    weapon = ch.inventory.equipped.get(EquipSlot.WEAPON)
    if weapon is not None and weapon.upgrade_level < (SAFE_UPGRADE_CAP + int(person.traits.risk_tolerance * 4)):
        fee, reagent = forge_upgrade_fee_and_reagent(weapon)
        eff_fee = max(10, int(round(fee * (1.0 - ch.quest_journal.factions.forge_fee_discount()))))
        if ch.gold >= eff_fee * 3 and ch.inventory.count(reagent) >= 1:
            ch.gold -= eff_fee
            ledger.record_sink("forge_fees", eff_fee)
            ch.inventory.remove(reagent, 1)
            art_bonus = 0.08 if ch.char_class == CharacterClass.ARTISAN else 0.0
            ok, shattered = attempt_forge_upgrade(weapon, rng, artisan_bonus=art_bonus)
            if shattered:
                del ch.inventory.equipped[EquipSlot.WEAPON]
                ch.inventory.equip_best_for_slot(EquipSlot.WEAPON, ch.level)

    # 8. Contribute surplus ore/herbs to Guild projects & deposit excess gold in Vault
    guild = guilds.guild_for(ch.char_id)
    if guild is not None:
        for proj_id in guild.projects:
            for mat_id in ("iron_ore", "copper_ore", "linen_scrap", "sunleaf_herb"):
                if ch.inventory.count(mat_id) > 8:
                    guild.contribute_from_inventory(ch.char_id, ch.inventory, proj_id, mat_id, 3, current_tick)
        if ch.gold > 3500 and person.traits.altruism >= 0.55:
            tithe = min(250, ch.gold // 20)
            if guild.deposit_gold(ch.char_id, tithe, current_tick):
                ch.gold -= tithe

    if ch.gold > 9000 and person.traits.thrift >= 0.50:
        ch.gold, _ = bank.deposit_gold(person.person_id, ch.gold, ch.gold // 4)

    session.hands.schedule_action_cooldown(current_tick, rng, complexity=1.0)
    # Finished upkeep early — pivot to active play
    session.activity = choose_next_activity(session, current_tick, rng)


def build_stall_listings_for_resident(person: Person, char: CharacterRecord, rng: random.Random) -> List[StallListing]:
    """Price surplus items strictly via `ask_price(belief, temperament, rng)` (zero global market leaks)."""
    listings: List[StallListing] = []
    for iid, qty in char.inventory.sellable_surplus_items()[:5]:
        belief = person.knowledge.belief_for(iid, rng)
        unit_p, is_joke, is_typo = ask_price(belief, person.temperament, rng, allow_typo=True)
        listings.append(
            StallListing(
                item_id=iid,
                qty=qty,
                unit_price=unit_p,
                reference_worth=ITEM_CATALOG[iid].reference_worth,
                is_joke=is_joke,
                is_typo=is_typo,
            )
        )
    return listings


def _step_market_browsing(
    session: OnlineSession,
    haven: GameMap,
    screen: ScreenSnapshot,
    market: MarketController,
    chars_by_id: Mapping[str, Tuple[Person, CharacterRecord]],
    ledger: GoldLedger,
    current_tick: int,
    rng: random.Random,
    reaction_sink: List[int],
) -> None:
    person = session.person
    ch = session.char

    # Walk along Market Row to see stalls via ScreenSnapshot
    if haven.market_row_cells:
        browse_spot = rng.choice(haven.market_row_cells)
        if max(abs(ch.pos[0] - browse_spot[0]), abs(ch.pos[1] - browse_spot[1])) > 6:
            _step_movement_along_waypoints(session, haven, browse_spot, rng)

    # Assimilate visible stall prices into subjective PriceBeliefs
    person.knowledge.observe_visible_stalls(screen.visible_stalls, rng)

    # Evaluate bargains on visible stalls strictly from personal subjective belief
    for stall in screen.visible_stalls:
        if stall.char_id == ch.char_id or stall.char_id not in chars_by_id:
            continue
        seller_person, seller_char = chars_by_id[stall.char_id]
        for lst in list(stall.listings):
            if lst.qty <= 0 or lst.unit_price > ch.gold:
                continue
            bargain_score = person.knowledge.evaluate_bargain_score(lst.item_id, lst.unit_price, rng)
            min_score = max(1.02, 1.24 - person.traits.bargain_hunger * 0.22)
            if bargain_score >= min_score:
                want_qty = min(lst.qty, max(1, (ch.gold // 2) // max(1, lst.unit_price)))
                rec, new_sgold, new_bgold = market.purchase_from_stall(
                    seller_char_id=seller_char.char_id,
                    seller_inventory=seller_char.inventory,
                    seller_gold=seller_char.gold,
                    buyer_char_id=ch.char_id,
                    buyer_inventory=ch.inventory,
                    buyer_gold=ch.gold,
                    item_id=lst.item_id,
                    qty=want_qty,
                    current_tick=current_tick,
                    ledger=ledger,
                )
                if rec is not None:
                    seller_char.gold = new_sgold
                    ch.gold = new_bgold
                    seller_person.knowledge.belief_for(rec.item_id, rng).record_sale(rec.unit_price)
                    person.knowledge.adjust_peer_trust(seller_char.char_id, 0.05)
                    ch.inventory.socket_available_runes()
                    ms = session.hands.schedule_action_cooldown(current_tick, rng, complexity=1.25)
                    reaction_sink.append(ms)
                    return

    # Optionally open a brief live stall if holding plenty of surplus goods
    if ch.char_id not in market.stalls_by_char and len(ch.inventory.sellable_surplus_items()) >= 2:
        open_cell = market.find_open_stall_cell(haven)
        if open_cell is not None and _step_movement_along_waypoints(session, haven, open_cell, rng):
            listings = build_stall_listings_for_resident(person, ch, rng)
            title = rng.choice(STALL_TITLES_BY_TEMPERAMENT.get(person.temperament, ("Supply Stall",)))
            market.open_stall(
                char_id=ch.char_id,
                owner_name=ch.name,
                title=title,
                map_id=haven.map_id,
                pos=open_cell,
                listings=listings,
                inventory=ch.inventory,
                current_tick=current_tick,
            )
            ms = session.hands.schedule_action_cooldown(current_tick, rng, complexity=1.3)
            reaction_sink.append(ms)


def _step_dungeon_delve(
    session: OnlineSession,
    dungeons: Dict[str, DungeonInstance],
    online_by_char: Mapping[str, OnlineSession],
    parties: PartyRegistry,
    guilds: GuildRegistry,
    ledger: GoldLedger,
    current_tick: int,
    rng: random.Random,
    reaction_sink: List[int],
    combat_events_sink: List[Tuple[int, str, str, str, int, bool]],
    dungeon_events_sink: List[Tuple[int, str, str, str, bool]],
) -> None:
    ch = session.char
    person = session.person

    # Create or attach to party's active dungeon instance
    inst = dungeons.get(session.active_dungeon_uid) if session.active_dungeon_uid else None
    if inst is None or inst.completed:
        theme = select_dungeon_theme_for_level(ch.level)
        if theme is None:
            session.activity = ActivityKind.HUNTING
            return
        party = parties.party_for(ch.char_id)
        members = party.member_ids if party is not None else [ch.char_id]
        diff = DungeonDifficulty.HEROIC if (ch.level >= DUNGEON_SPECS[theme].recommended_level + 12 and person.traits.risk_tolerance > 0.6) else DungeonDifficulty.NORMAL
        uid = f"dng_{current_tick}_{ch.char_id}"
        inst = DungeonInstance(
            instance_uid=uid,
            spec=DUNGEON_SPECS[theme],
            difficulty=diff,
            seed=rng.randint(1, 2_000_000_000),
            created_tick=current_tick,
            party_char_ids=members,
        )
        dungeons[uid] = inst
        session.active_dungeon_uid = uid
        ch.pos = inst.gmap.spawn_point

    dmap = inst.gmap
    # Trap check on current tile
    for trap_id, trap in list(inst.traps.items()):
        if trap.armed and max(abs(trap.pos[0] - ch.pos[0]), abs(trap.pos[1] - ch.pos[1])) <= 1:
            disarmed, backfire = inst.attempt_disarm_trap(
                trap_id, ch.char_class, ch.stats.dexterity, ch.stats.agility, rng
            )
            if not disarmed and backfire > 0:
                ch.hp = max(1, ch.hp - backfire)

    # Use restorative shrine if wounded
    if not inst.shrine_used and inst.shrine_pos is not None and ch.hp < int(ch.derived_stats().max_hp * 0.65):
        if _step_movement_along_waypoints(session, dmap, inst.shrine_pos, rng):
            heal_hp, rest_mp = inst.activate_shrine()
            d = ch.derived_stats()
            ch.hp = min(d.max_hp, ch.hp + heal_hp)
            ch.mana = min(d.max_mana, ch.mana + rest_mp)
            return

    # Pull gate lever before attempting boss chamber
    if not inst.gate_unlocked:
        if _step_movement_along_waypoints(session, dmap, inst.lever_pos, rng):
            inst.pull_lever()
            ms = session.hands.schedule_action_cooldown(current_tick, rng, complexity=1.0)
            reaction_sink.append(ms)
        return

    # Capture ScreenSnapshot inside the dungeon map
    d_screen = dmap.capture_screen(ch.char_id, ch.pos, current_tick)
    if d_screen.visible_mobs:
        _step_hunting_in_map(
            session, dmap, d_screen, online_by_char, parties, guilds, ledger, current_tick, rng, reaction_sink, combat_events_sink
        )
    else:
        boss_goal = inst.rooms[5].center
        _step_movement_along_waypoints(session, dmap, boss_goal, rng)

    inst.step_boss_mechanics(current_tick, rng)
    if inst.completed:
        for cid_chest in (1, 2):
            inst.open_chest(cid_chest, ch.inventory, rng)
        bounty_g, clear_bxp, clear_mxp = inst.completion_rewards()
        ch.gold += bounty_g
        ledger.record_mint("dungeon_clears", bounty_g)
        ch.dungeons_cleared += 1
        ch.grant_experience(clear_bxp, clear_mxp, rng)
        ch.quest_journal.record_dungeon_clear(inst.spec.theme.value)
        dungeon_events_sink.append((current_tick, inst.instance_uid, inst.spec.theme.value, ch.char_id, True))
        session.active_dungeon_uid = None
        ch.map_id = "haven"
        ch.pos = (36, 22)
        session.activity = ActivityKind.TOWN_UPKEEP


def maybe_emit_contextual_chat(
    session: OnlineSession,
    screen: ScreenSnapshot,
    online_by_char: Mapping[str, OnlineSession],
    current_tick: int,
    rng: random.Random,
) -> Optional[ChatEventRecord]:
    """Emit brief contextual local chat only when peers are visible and minor safety passes."""
    if current_tick < session.next_chat_eligible_tick or not screen.visible_players:
        return None
    person = session.person
    chat_prob = 0.008 + person.traits.chattiness * 0.024
    if rng.random() > chat_prob:
        return None

    audience_has_minor = any(
        online_by_char[vp.char_id].person.is_minor
        for vp in screen.visible_players
        if vp.char_id in online_by_char
    )
    phrases = SAFE_LOCAL_CHAT_PHRASES.get(session.activity, SAFE_LOCAL_CHAT_PHRASES[ActivityKind.SOCIAL_IDLE])
    utterance: Optional[ChatUtterance] = session.hands.compose_chat(
        base_phrase=rng.choice(phrases),
        sender_is_minor=person.is_minor,
        audience_contains_minor=audience_has_minor,
        rng=rng,
    )
    session.next_chat_eligible_tick = current_tick + rng.randint(180, 520)
    if utterance is None:
        return None

    return ChatEventRecord(
        tick=current_tick,
        map_id=session.char.map_id,
        sender_char_id=session.char.char_id,
        sender_is_minor=person.is_minor,
        audience_has_minor=audience_has_minor,
        text=utterance.text,
        typing_ms=utterance.typing_duration_ms,
    )


def step_resident_session(
    session: OnlineSession,
    maps: Mapping[str, GameMap],
    dungeons: Dict[str, DungeonInstance],
    market: MarketController,
    bank: TownBank,
    parties: PartyRegistry,
    guilds: GuildRegistry,
    online_by_char: Mapping[str, OnlineSession],
    chars_by_id: Mapping[str, Tuple[Person, CharacterRecord]],
    ledger: GoldLedger,
    current_tick: int,
    rng: random.Random,
    reaction_sink: List[int],
    combat_events_sink: List[Tuple[int, str, str, str, int, bool]],
    quest_events_sink: List[Tuple[int, str, str, int]],
    dungeon_events_sink: List[Tuple[int, str, str, str, bool]],
    chat_events_sink: List[ChatEventRecord],
) -> None:
    """Advance one simulated online resident by one 100ms world tick."""
    if session.person.is_human_controlled:
        return

    ch = session.char
    # Tick active auras & natural 1-second regen
    heal_tick, dmg_tick = ch.auras.step_tick()
    if heal_tick > 0 or dmg_tick > 0 or current_tick % 10 == 0:
        d = ch.derived_stats()
        if current_tick % 10 == 0:
            ch.hp = min(d.max_hp, ch.hp + d.hp_regen_per_sec)
            ch.mana = min(d.max_mana, ch.mana + d.mana_regen_per_sec)
            ch.stamina = min(d.max_stamina, ch.stamina + 4)
        if heal_tick > 0:
            ch.hp = min(d.max_hp, ch.hp + heal_tick)
        if dmg_tick > 0:
            ch.hp = max(1, ch.hp - dmg_tick)

    session.hands.step_session_tick(current_tick, rng)
    if not session.hands.is_input_ready(current_tick):
        return

    if _consume_recovery_item_if_needed(session, current_tick, rng, reaction_sink):
        return

    if current_tick >= session.activity_until_tick:
        if ch.char_id in market.stalls_by_char and session.activity == ActivityKind.MARKET_BROWSING:
            market.close_stall(ch.char_id, ch.inventory)
        session.activity = choose_next_activity(session, current_tick, rng)

    if session.activity == ActivityKind.DUNGEON_DELVE:
        _step_dungeon_delve(
            session, dungeons, online_by_char, parties, guilds, ledger,
            current_tick, rng, reaction_sink, combat_events_sink, dungeon_events_sink,
        )
        return

    if not _travel_toward_zone(session, maps, ledger, current_tick, rng, reaction_sink):
        return

    cur_map = maps[ch.map_id]
    from everfeld.world import VisiblePlayer

    zone_players = [
        VisiblePlayer(
            char_id=s.char.char_id,
            name=s.char.name,
            char_class=s.char.char_class.value,
            pos=s.char.pos,
            activity=s.activity.value,
        )
        for s in online_by_char.values()
        if s.char.map_id == cur_map.map_id
    ]
    stalls_here = [st for st in market.stalls_by_char.values() if st.map_id == cur_map.map_id]
    screen = cur_map.capture_screen(
        observer_char_id=ch.char_id,
        observer_pos=ch.pos,
        current_tick=current_tick,
        online_players=zone_players,
        active_stalls=stalls_here,
    )

    chat_ev = maybe_emit_contextual_chat(session, screen, online_by_char, current_tick, rng)
    if chat_ev is not None:
        chat_events_sink.append(chat_ev)

    if session.activity == ActivityKind.HUNTING:
        _step_hunting_in_map(
            session, cur_map, screen, online_by_char, parties, guilds, ledger,
            current_tick, rng, reaction_sink, combat_events_sink,
        )
    elif session.activity == ActivityKind.GATHERING:
        _step_gathering(session, cur_map, screen, current_tick, rng, reaction_sink)
    elif session.activity in {ActivityKind.TOWN_UPKEEP, ActivityKind.CRAFTING_RUN}:
        _step_town_upkeep_and_crafting(
            session, cur_map, screen, bank, guilds, ledger,
            current_tick, rng, reaction_sink, quest_events_sink,
        )
    elif session.activity == ActivityKind.MARKET_BROWSING:
        _step_market_browsing(
            session, cur_map, screen, market, chars_by_id, ledger,
            current_tick, rng, reaction_sink,
        )
    else:
        # SOCIAL_IDLE: casual stroll around Haven plaza
        goal = (cur_map.spawn_point[0] + rng.randint(-6, 6), cur_map.spawn_point[1] + rng.randint(-4, 4))
        _step_movement_along_waypoints(session, cur_map, goal, rng)
        session.hands.schedule_action_cooldown(current_tick, rng, complexity=1.2)
