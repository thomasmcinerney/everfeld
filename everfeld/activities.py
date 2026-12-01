"""Moment-to-moment character sessions and activities (Hunt, Restock, Vend, Browse, TownLife)."""

from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Dict, List, Optional, Set, Tuple

from everfeld.hands import (
    AttentionState,
    ReactionRecord,
    compose_chat_line,
    draw_reaction_ms,
    scatter_target_cell,
    should_overhit_corpse,
)
from everfeld.items import ITEM_CATALOG, EquipSlot, ItemCategory
from everfeld.knowledge import ask_price
from everfeld.person import CharacterRecord, ClassSkillState, Person
from everfeld.stats import (
    Element,
    JobClass,
    StatName,
    attack_interval_ms,
    calc_aspd,
    element_multiplier,
    hit_chance,
    size_multiplier,
)
from everfeld.world import (
    MOB_TEMPLATES,
    Coord,
    GameMap,
    GroundDrop,
    ScreenSnapshot,
    VendorListing,
    VendorStall,
)

CHAT_TEMPLATES: Tuple[str, ...] = (
    "anyone got spare amber draughts",
    "abyssal keep is packed tonight",
    "lag spike almost killed me there",
    "wtb frostward card pst",
    "brb coffee",
    "nice drop grats",
    "who took my cinderhound pull",
)


@dataclass
class OnlineSession:
    char: CharacterRecord
    person: Person
    map_id: str
    pos: Coord
    hp: int
    max_hp: int
    is_bot: bool = True
    is_autotrade: bool = False
    activity: str = "town_life"
    attention: AttentionState = AttentionState.RELAXED
    login_tick: int = 0
    planned_logout_tick: int = 600
    next_decision_tick: int = 0
    target_mob_id: Optional[str] = None
    stimulus_tick: Optional[int] = None
    fights_hits_counter: int = 0
    boredom: float = 0.0
    sitting: bool = False
    status_text: str = "hanging out"


def compute_max_hp(char: CharacterRecord) -> int:
    vit = char.stats.get(StatName.VIT)
    return int((120 + char.base_level * 38) * (1.0 + vit * 0.012))


def choose_hunting_map(person: Person, char: CharacterRecord, rng: random.Random) -> str:
    if char.base_level < 70:
        return "sunmeadow"
    if char.base_level < 185:
        if "cinder_cavern" in person.knowledge.visited_maps or person.traits.curiosity > 0.40:
            person.knowledge.record_map_visit("cinder_cavern")
            return "cinder_cavern"
        return "sunmeadow"
    if "abyssal_keep" in person.knowledge.visited_maps or person.traits.risk_appetite > 0.35:
        person.knowledge.record_map_visit("abyssal_keep")
        return "abyssal_keep" if rng.random() < 0.72 else "cinder_cavern"
    return "cinder_cavern"


def find_unshared_service_stand_cell(
    gmap: GameMap, occupied: Set[Coord], rng: random.Random
) -> Optional[Coord]:
    """Pick a walkable cell near town NPC services without sharing a tile (gate B05)."""
    cands = [
        (sx + dx, sy + dy)
        for sx, sy in gmap.service_cells
        for dy in range(-2, 3)
        for dx in range(-2, 3)
        if gmap.is_walkable((sx + dx, sy + dy))
        and (sx + dx, sy + dy) not in gmap.service_cells
        and (sx + dx, sy + dy) not in occupied
    ]
    return rng.choice(cands) if cands else None


def step_towards(current: Coord, goal: Coord, gmap: GameMap, skill: float, pressure: bool, rng: random.Random) -> Coord:
    scattered = scatter_target_cell(goal, gmap.is_walkable, skill, pressure, rng)
    return gmap.next_step_towards(current, scattered)


def maybe_equip_smart_element_weapon(session: OnlineSession, mob_id: str) -> None:
    """High-knowledge players swap off resisted weapons; low-knowledge players make element mistakes."""
    if not session.person.knowledge.knows_elements:
        return
    mob_elem = MOB_TEMPLATES[mob_id].element
    cur_w = session.char.inventory.equipped_item(EquipSlot.WEAPON)
    if cur_w is not None and element_multiplier(cur_w.definition.element, mob_elem) < 0.75:
        for st in session.char.inventory.stacks:
            if st.definition.equip_slot == EquipSlot.WEAPON and element_multiplier(st.definition.element, mob_elem) >= 1.0:
                session.char.inventory.equip(st.uid)
                return


def _place_away_from_services(gmap: GameMap, occupied: Set[Coord], preferred: Coord, rng: random.Random) -> Coord:
    def is_clear(c: Coord) -> bool:
        return (
            c not in occupied
            and c not in gmap.vending_cells
            and all(abs(c[0] - sx) > 2 or abs(c[1] - sy) > 2 for sx, sy in gmap.service_cells)
        )

    if gmap.is_walkable(preferred) and is_clear(preferred):
        return preferred
    safe = [c for c in gmap.floor_cells if is_clear(c)]
    return rng.choice(safe) if safe else preferred


def execute_bot_tick(
    session: OnlineSession,
    snap: ScreenSnapshot,
    maps: Dict[str, GameMap],
    stalls: Dict[str, VendorStall],
    occupied_by_map: Dict[str, Set[Coord]],
    current_day: int,
    drop_rate_mult: float,
    rng: random.Random,
    reactions_out: List[ReactionRecord],
    chat_out: List[Tuple[int, str, str, str]],
    zeny_ledger: Dict[str, int],
    events_out: Optional[List[Tuple[int, str, str]]] = None,
) -> None:
    """Advance one simulated player's moment-to-moment body & activity state by 1 tick (100ms)."""
    if not session.is_bot or session.is_autotrade or snap.tick < session.next_decision_tick:
        return

    person = session.person
    char = session.char
    gmap = maps[session.map_id]
    skill_now = person.effective_skill(char.job)
    session_mins = (snap.tick - session.login_tick) * 0.1 / 60.0

    def log_ev(msg: str) -> None:
        if events_out is not None:
            events_out.append((snap.tick, session.map_id, msg))

    # Real-life brief interruptions (phone/door -> temporary AWAY delay).
    if rng.random() < person.occupation.interruption_rate * 0.015:
        session.attention = AttentionState.AWAY
        session.status_text = "AFK briefly"
        delay_ms, _ = draw_reaction_ms(person, skill_now, session.attention, session_mins, rng)
        session.next_decision_tick = snap.tick + max(2, delay_ms // 100)
        return
    session.attention = (
        AttentionState.FOCUSED if session.activity == "hunting"
        else AttentionState.DISTRACTED if rng.random() < 0.12
        else AttentionState.RELAXED
    )

    # Observe visible stalls on screen to update personal PriceBeliefs.
    for stall in snap.stalls:
        if stall.person_id != person.person_id:
            for lst in stall.listings:
                person.knowledge.observe_stall_price(lst.item_id, lst.unit_price, ITEM_CATALOG[lst.item_id].npc_sell, current_day)

    # Potion reflex if wounded.
    if session.hp / max(1, session.max_hp) <= char.potion_threshold:
        for pot_id in ("amber_draught", "crimson_vial"):
            if char.inventory.remove_qty(pot_id, 1) > 0:
                session.hp = min(session.max_hp, session.hp + ITEM_CATALOG[pot_id].heal_hp)
                break
        else:
            if not gmap.noteleport:
                session.map_id = "haven"
                session.pos = _place_away_from_services(maps["haven"], occupied_by_map["haven"], maps["haven"].arrival_cell, rng)
            session.activity = "restocking"
            session.target_mob_id = None
            session.next_decision_tick = snap.tick + 4
            return

    if session.activity == "restocking":
        if session.map_id != "haven":
            # Walk to return portal when inside a noteleport zone.
            portal = next(iter(gmap.portals.values()), None)
            if portal and abs(session.pos[0] - portal.pos[0]) + abs(session.pos[1] - portal.pos[1]) > 1:
                session.pos = step_towards(session.pos, portal.pos, gmap, skill_now, False, rng)
                session.next_decision_tick = snap.tick + 2
                return
            session.map_id = "haven"
            session.pos = maps["haven"].arrival_cell

        dealer = maps["haven"].npcs.get("dealer")
        if dealer and abs(session.pos[0] - dealer.pos[0]) + abs(session.pos[1] - dealer.pos[1]) > 4:
            session.status_text = "walking to Dealer NPC"
            session.pos = step_towards(session.pos, (dealer.pos[0], dealer.pos[1] + 2), maps["haven"], skill_now, False, rng)
            session.next_decision_tick = snap.tick + 2
            return

        stand = find_unshared_service_stand_cell(maps["haven"], occupied_by_map["haven"] - {session.pos}, rng)
        if stand is not None:
            session.pos = stand
        sold_total = 0
        for st in list(char.inventory.stacks):
            if st.definition.category == ItemCategory.LOOT:
                qty = char.inventory.remove_qty(st.item_id, st.qty)
                earned = qty * st.definition.npc_sell
                char.inventory.zeny += earned
                zeny_ledger["npc_loot_sales"] += earned
                sold_total += earned
        pot_id = "amber_draught" if char.base_level >= 100 else "crimson_vial"
        pot_cost = ITEM_CATALOG[pot_id].npc_buy
        can_buy = min(max(0, 12 - char.inventory.count_item(pot_id)), char.inventory.zeny // pot_cost)
        if can_buy > 0:
            spent = can_buy * pot_cost
            char.inventory.zeny -= spent
            zeny_ledger["npc_shop_sinks"] += spent
            char.inventory.add(pot_id, qty=can_buy, uid_prefix=char.char_id)
        if sold_total > 0 or can_buy > 0:
            log_ev(f"{char.name} restocked at Dealer (+{sold_total:,}z loot, {can_buy} potions)")
        session.status_text = "restocked supplies"
        session.hp = session.max_hp
        session.boredom = 0.0
        session.activity = "travelling" if rng.random() < 0.65 else "browsing"
        session.next_decision_tick = snap.tick + 5
        return

    if session.activity == "travelling":
        dest_map = choose_hunting_map(person, char, rng)
        if session.map_id == dest_map:
            session.activity = "hunting"
            session.status_text = f"exploring {dest_map}"
            session.next_decision_tick = snap.tick + 2
            return
        # Walk to either a direct portal to dest_map or Haven's Warper NPC before warping.
        direct_portal = next((p for p in gmap.portals.values() if p.to_map == dest_map), None)
        warper = gmap.npcs.get("warper")
        way_goal = direct_portal.pos if direct_portal else (warper.pos if warper else next(iter(gmap.portals.values())).pos)
        if abs(session.pos[0] - way_goal[0]) + abs(session.pos[1] - way_goal[1]) > 2:
            session.status_text = f"walking to portal -> {dest_map}"
            session.pos = step_towards(session.pos, way_goal, gmap, skill_now, False, rng)
            session.next_decision_tick = snap.tick + 2
            return
        old_map = session.map_id
        session.map_id = dest_map
        session.pos = direct_portal.dest_pos if direct_portal else maps[dest_map].arrival_cell
        session.sitting = False
        session.activity = "hunting"
        session.status_text = f"arrived in {dest_map}"
        log_ev(f"{char.name} warped {old_map} -> {dest_map}")
        session.target_mob_id = None
        session.next_decision_tick = snap.tick + 4
        return

    if session.activity == "browsing":
        if session.map_id != "haven":
            session.map_id = "haven"
            session.pos = maps["haven"].arrival_cell
        session.status_text = "window-shopping Vending St."
        if maps["haven"].vending_cells:
            session.pos = step_towards(session.pos, rng.choice(maps["haven"].vending_cells), maps["haven"], skill_now, False, rng)
        for stall in snap.stalls:
            if stall.person_id == person.person_id or not stall.listings:
                continue
            lst = stall.listings[0]
            defn = ITEM_CATALOG[lst.item_id]
            belief = person.knowledge.belief_for_item(lst.item_id, defn.npc_sell, current_day, defn.worth)
            if lst.unit_price <= char.inventory.zeny and lst.unit_price <= belief.value * 1.15:
                stall.listings.pop(0)
                char.inventory.zeny -= lst.unit_price
                zeny_ledger["escrow_vendor_sales:" + stall.char_id] = zeny_ledger.get("escrow_vendor_sales:" + stall.char_id, 0) + lst.unit_price
                char.inventory.add(lst.item_id, qty=1, refine=lst.refine, uid_prefix=char.char_id)
                person.mood = min(1.0, round(person.mood + 0.20, 3))
                session.status_text = f"bought {defn.name}"
                log_ev(f"{char.name} bought {defn.name} from {stall.title} ({lst.unit_price:,}z)")
                break
        if rng.random() < 0.07:
            session.activity = "travelling" if rng.random() < 0.55 else "town_life"
        session.next_decision_tick = snap.tick + 6
        return

    if session.activity == "town_life":
        session.map_id = "haven"
        session.pos = _place_away_from_services(maps["haven"], occupied_by_map["haven"] - {session.pos}, person.fav_town_corner, rng)
        session.sitting = session.hp < session.max_hp or rng.random() < 0.22
        session.status_text = "resting in plaza" if session.sitting else "hanging out in plaza"
        if rng.random() < person.traits.sociability * 0.18:
            spoken, type_ticks, blocked = compose_chat_line(person, rng.choice(CHAT_TEMPLATES), rng)
            if not blocked and spoken:
                chat_out.append((snap.tick, char.char_id, session.map_id, spoken))
                session.status_text = f"saying: {spoken[:22]}"
                log_ev(f"[Chat] {char.name}: \"{spoken}\"")
                session.next_decision_tick = snap.tick + type_ticks
                return
        leave_prob = max(0.015, 0.035 + person.traits.competitiveness * 0.04 - person.traits.sociability * 0.025)
        if rng.random() < leave_prob:
            session.sitting = False
            session.activity = "travelling" if rng.random() < 0.65 else "browsing"
        session.next_decision_tick = snap.tick + rng.randint(6, 12)
        return

    # Active field play: "hunting" strictly from ScreenSnapshot.
    session.sitting = False
    session.boredom = min(1.0, session.boredom + 0.032 * (1.25 - person.traits.patience))
    if session.boredom >= 0.72 and rng.random() < 0.35:
        session.boredom = 0.0
        session.target_mob_id = None
        session.map_id = "haven"
        session.pos = _place_away_from_services(maps["haven"], occupied_by_map["haven"], person.fav_town_corner, rng)
        session.activity = "browsing" if rng.random() < 0.55 else "town_life"
        session.next_decision_tick = snap.tick + 5
        return

    for drop in snap.drops:
        can_take = drop.owner_char_id == char.char_id or snap.tick >= drop.unlock_tick or person.traits.honesty < 0.18
        if can_take and abs(drop.pos[0] - session.pos[0]) <= 2 and abs(drop.pos[1] - session.pos[1]) <= 2:
            popped = gmap.drops.pop(drop.drop_id, None)
            if popped is not None:
                char.inventory.add(popped.item_id, popped.qty, uid_prefix=char.char_id)
                if ITEM_CATALOG[popped.item_id].category == ItemCategory.CARD:
                    person.mood = min(1.0, round(person.mood + 0.35, 3))
                session.next_decision_tick = snap.tick + rng.randint(2, 5)
                return

    visible_by_id = {vm.instance_id: vm for vm in snap.mobs}
    if session.target_mob_id not in visible_by_id:
        session.target_mob_id = None
        session.stimulus_tick = None

    if session.target_mob_id is None:
        cands = [vm for vm in snap.mobs if not vm.engaged_others or (person.traits.honesty < 0.22 and person.traits.agreeableness < 0.30)]
        if not cands:
            session.status_text = "roaming for monsters"
            session.pos = step_towards(session.pos, rng.choice(gmap.floor_cells), gmap, skill_now, False, rng)
            session.next_decision_tick = snap.tick + rng.randint(3, 6)
            return
        chosen = min(cands, key=lambda m: abs(m.pos[0] - session.pos[0]) + abs(m.pos[1] - session.pos[1]))
        session.target_mob_id = chosen.instance_id
        session.stimulus_tick = snap.tick
        session.fights_hits_counter = 0
        session.status_text = f"spotted {MOB_TEMPLATES[chosen.mob_id].name}"
        delay_ms, ping_ms = draw_reaction_ms(person, skill_now, session.attention, session_mins, rng)
        session.next_decision_tick = snap.tick + max(2, (delay_ms + 99) // 100)
        reactions_out.append(ReactionRecord(person.person_id, char.char_id, snap.tick, session.next_decision_tick, delay_ms, ping_ms, session.attention, "acquire_mob"))
        return

    mob = gmap.mobs.get(session.target_mob_id)
    if mob is None or not mob.alive:
        session.target_mob_id = None
        session.next_decision_tick = snap.tick + 3
        return

    w_stack = char.inventory.equipped_item(EquipSlot.WEAPON)
    atk_range = 5 if (w_stack and w_stack.definition.weapon_type in {"bow", "staff"}) else 1
    if abs(mob.pos[0] - session.pos[0]) + abs(mob.pos[1] - session.pos[1]) > atk_range:
        session.status_text = f"approaching {mob.template.name}"
        session.pos = step_towards(session.pos, mob.pos, gmap, skill_now, True, rng)
        session.next_decision_tick = snap.tick + 2
        return

    maybe_equip_smart_element_weapon(session, mob.template.mob_id)
    w_stack = char.inventory.equipped_item(EquipSlot.WEAPON)
    mob.engaged_by.add(char.char_id)
    session.fights_hits_counter += 1
    session.status_text = f"fighting {mob.template.name} ({mob.health_band()})"

    w_atk = w_stack.definition.atk + w_stack.refine * 7 if w_stack else 20
    w_type = w_stack.definition.weapon_type if w_stack else "dagger"
    w_elem = w_stack.definition.element if w_stack else Element.NEUTRAL
    base_aspd = w_stack.definition.base_aspd if w_stack else 160
    prim = char.stats.get(StatName.INT if char.job in {JobClass.ARCANIST, JobClass.CLERIC} else StatName.DEX if char.job == JobClass.RANGER else StatName.STR)
    if rng.random() < hit_chance(255 + char.stats.get(StatName.DEX), mob.template.flee):
        mult = element_multiplier(w_elem, mob.template.element) * size_multiplier(w_type, mob.template.size)
        mob.hp -= max(1, int((prim * 3.8 + w_atk * 2.4 - mob.template.defense) * mult))

    if mob.hp <= 0:
        mob.alive = False
        mob.respawn_at_tick = snap.tick + mob.template.respawn_ticks
        dropped_id: Optional[str] = None
        for d_item_id, base_prob in mob.template.drops:
            if rng.random() < min(0.90, base_prob * drop_rate_mult):
                did = f"drop_{snap.tick}_{mob.instance_id}_{d_item_id}"
                gmap.drops[did] = GroundDrop(did, d_item_id, 1, mob.pos, char.char_id, snap.tick + 30)
                dropped_id = d_item_id
        drop_note = f" -> dropped {ITEM_CATALOG[dropped_id].name}!" if dropped_id else ""
        log_ev(f"{char.name} slew {mob.template.name}{drop_note}")
        session.status_text = f"slew {mob.template.name}"
        hard = mob.template.level >= max(80, char.base_level - 40)
        person.class_skills.setdefault(char.job, ClassSkillState()).practice(person.traits.game_skill_ceiling, person.traits.learning_rate, hard_resistance=hard)
        person.knowledge.record_fight(mob.template.mob_id, session.fights_hits_counter, True, dropped_id)
        extra = 2 if should_overhit_corpse(skill_now, session.attention, rng) else 0
        session.target_mob_id = None
        if char.inventory.count_item("amber_draught") < 3 and rng.random() < 0.35:
            session.activity = "restocking"
        session.next_decision_tick = snap.tick + 3 + extra
        return

    if rng.random() < hit_chance(mob.template.hit, 255 + char.stats.get(StatName.AGI)):
        arm = char.inventory.equipped_item(EquipSlot.ARMOR)
        session.hp -= max(1, mob.template.atk - (arm.definition.defense if arm else 10) - char.stats.get(StatName.VIT) // 2)
        if session.hp <= 0:
            person.knowledge.record_fight(mob.template.mob_id, session.fights_hits_counter, False)
            person.mood = max(-1.0, round(person.mood - 0.28, 3))
            log_ev(f"{char.name} was KO'd by {mob.template.name} -> respawned in Haven")
            session.status_text = "KO'd -> recovering in Haven"
            session.map_id = "haven"
            session.pos = _place_away_from_services(maps["haven"], occupied_by_map["haven"], person.fav_town_corner, rng)
            session.hp = max(1, session.max_hp // 2)
            session.target_mob_id = None
            session.activity = "restocking"
            session.next_decision_tick = snap.tick + 8
            return

    aspd = calc_aspd(base_aspd, char.stats.get(StatName.AGI), char.stats.get(StatName.DEX))
    session.next_decision_tick = snap.tick + max(2, attack_interval_ms(aspd) // 100)


def setup_vendor_stall(
    vendor_char: CharacterRecord,
    person: Person,
    haven_map: GameMap,
    existing_stalls: Dict[str, VendorStall],
    current_day: int,
    rng: random.Random,
) -> Optional[VendorStall]:
    taken = {st.pos for st in existing_stalls.values()}
    free_cells = [c for c in haven_map.vending_cells if c not in taken]
    if not free_cells:
        return None
    pos = rng.choice(free_cells)
    listings: List[VendorListing] = []
    for stack in vendor_char.inventory.stacks:
        if stack.definition.category in {ItemCategory.CARD, ItemCategory.EQUIPMENT}:
            belief = person.knowledge.belief_for_item(stack.item_id, stack.definition.npc_sell, current_day, initial_hint=stack.definition.worth)
            seen = [
                lst.unit_price
                for st in existing_stalls.values()
                if abs(st.pos[0] - pos[0]) <= 8
                for lst in st.listings
                if lst.item_id == stack.item_id
            ]
            quote = ask_price(
                belief, person.pricing_temperament, day=current_day, greed=person.traits.greed,
                npc_sell=stack.definition.npc_sell, lowest_seen=(min(seen) if seen else None), rng=rng,
            )
            listings.append(VendorListing(stack.uid, stack.item_id, stack.qty, quote.price, stack.refine, quote.joke, quote.typo))
    if not listings:
        return None
    stall = VendorStall(vendor_char.char_id, person.person_id, "haven", pos, f"{person.handle[:10]}'s Wares", listings, current_day)
    existing_stalls[vendor_char.char_id] = stall
    return stall
