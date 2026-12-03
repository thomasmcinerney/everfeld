"""Top-level Everfeld world simulation coordinator, schedules, mob ecology, and human hooks."""

from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Dict, List, Mapping, Optional, Sequence, Tuple

from everfeld.activities import (
    STALL_TITLES_BY_TEMPERAMENT,
    ActivityKind,
    ChatEventRecord,
    OnlineSession,
    build_stall_listings_for_resident,
    choose_next_activity,
    step_resident_session,
)
from everfeld.combat import (
    distribute_kill_rewards,
    resolve_mob_retaliation,
    step_mob_ai_movement,
    tick_mob_statuses,
)
from everfeld.dungeons import DungeonInstance
from everfeld.economy import GoldLedger, MarketController, TownBank
from everfeld.guilds import (
    GuildRank,
    GuildRegistry,
    PartyRegistry,
    default_party_role_for_class,
)
from everfeld.hands import HandController
from everfeld.items import WEARABLE_SLOTS, EquipSlot
from everfeld.person import (
    OCCUPATION_CATALOG,
    CharacterRecord,
    PersonalityTraits,
    Person,
    _create_character_for_person,
    generate_person,
)
from everfeld.knowledge import ResidentKnowledge
from everfeld.stats import BUILD_ARCHETYPES, CharacterClass
from everfeld.store import WorldDatabase
from everfeld.world import Coord, GameMap, build_default_maps


FOUNDING_GUILD_SPECS: Tuple[Tuple[str, str, str], ...] = (
    ("g_vanguard", "Ironbound Vanguard", "IRON"),
    ("g_concord", "Silverleaf Concord", "LEAF"),
    ("g_delvers", "Ashen Delvers", "ASH"),
)


@dataclass(frozen=True)
class WorldConfig:
    seed: int = 42
    population_size: int = 48
    ticks_per_simulated_hour: int = 60
    market_tax_rate: float = 0.03
    bank_fee_rate: float = 0.01
    db_path: str = ":memory:"


class WorldSimulation:
    """Deterministic multi-zone RPG world simulation with autonomous human-like residents."""

    def __init__(self, config: Optional[WorldConfig] = None) -> None:
        self.config = config or WorldConfig()
        self.rng = random.Random(self.config.seed)
        self.tick: int = 0
        self.sim_hours_elapsed: int = 0

        self.db = WorldDatabase(self.config.db_path)
        self.ledger = GoldLedger()
        self.bank = TownBank(withdrawal_fee_rate=self.config.bank_fee_rate)
        self.market = MarketController(market_tax_rate=self.config.market_tax_rate)
        self.parties = PartyRegistry()
        self.guilds = GuildRegistry()
        self.maps: Dict[str, GameMap] = build_default_maps(self.rng)
        self.dungeons: Dict[str, DungeonInstance] = {}

        self.persons: List[Person] = []
        self.persons_by_id: Dict[str, Person] = {}
        self.chars_by_id: Dict[str, Tuple[Person, CharacterRecord]] = {}
        self.online_sessions: Dict[str, OnlineSession] = {}  # keyed by char_id
        self.online_person_ids: Dict[str, str] = {}  # person_id -> active char_id
        self._flushed_sales_index: int = 0

        self._bootstrap_population_and_guilds()
        self._advance_hour_schedule()

    def _bootstrap_population_and_guilds(self) -> None:
        for idx in range(self.config.population_size):
            person = generate_person(idx, self.rng)
            self._register_person(person)

        # Found initial player guilds led by high-level sociable residents
        candidates = sorted(
            [p.active_character() for p in self.persons],
            key=lambda c: (c.level, c.char_id),
            reverse=True,
        )
        leaders = candidates[: len(FOUNDING_GUILD_SPECS)]
        for (gid, gname, gtag), leader_char in zip(FOUNDING_GUILD_SPECS, leaders):
            guild = self.guilds.create_guild(gid, gname, gtag, leader_char.char_id, tick=0)
            if guild is not None and leader_char.gold >= 400:
                seed_tithe = 300
                leader_char.gold -= seed_tithe
                guild.deposit_gold(leader_char.char_id, seed_tithe, tick=0)

        # Enroll loyal/sociable residents across the founding guilds
        guild_list = list(self.guilds.guilds.values())
        if guild_list:
            for idx, p in enumerate(self.persons):
                ch = p.active_character()
                if ch.char_id in self.guilds.char_to_guild:
                    continue
                if p.traits.loyalty >= 0.38 or p.traits.sociability >= 0.42:
                    target_g = guild_list[idx % len(guild_list)]
                    leader_id = next(iter(target_g.roster.keys()))
                    rank = GuildRank.OFFICER if ch.level >= 65 else GuildRank.MEMBER
                    self.guilds.enroll_member(target_g.guild_id, leader_id, ch.char_id, tick=0, rank=rank)

        # Seed initial offline Market Row stalls from thrifty residents so Haven starts alive
        haven = self.maps["haven"]
        for p in self.persons:
            if len(self.market.stalls_by_char) >= 12:
                break
            if p.wants_offline_stall():
                ch = p.active_character()
                cell = self.market.find_open_stall_cell(haven)
                if cell is not None:
                    listings = build_stall_listings_for_resident(p, ch, self.rng)
                    title = self.rng.choice(STALL_TITLES_BY_TEMPERAMENT.get(p.temperament, ("Supply Stall",)))
                    self.market.open_stall(
                        char_id=ch.char_id,
                        owner_name=ch.name,
                        title=title,
                        map_id="haven",
                        pos=cell,
                        listings=listings,
                        inventory=ch.inventory,
                        current_tick=0,
                    )

        self.db.sync_population(self.persons)

    def _register_person(self, person: Person) -> None:
        self.persons.append(person)
        self.persons_by_id[person.person_id] = person
        for ch in person.characters:
            self.chars_by_id[ch.char_id] = (person, ch)
            if ch.gold > 0:
                self.ledger.record_mint("initial_seed", ch.gold)

    def spawn_human_resident(
        self,
        handle: str,
        char_class: CharacterClass = CharacterClass.WARRIOR,
        level: int = 20,
    ) -> Tuple[Person, CharacterRecord]:
        """Spawn a human-controlled character that autonomous bot schedulers will NEVER touch."""
        pid = f"human_{len(self.persons):03d}"
        traits = PersonalityTraits.sample(self.rng)
        person = Person(
            person_id=pid,
            handle=handle,
            age=26,
            is_minor=False,
            occupation=OCCUPATION_CATALOG[2],
            tz_offset_hours=0,
            network_region="metro_fiber",
            base_ping_ms=24,
            ping_jitter_ms=4,
            wpm=68,
            typo_rate=0.0,
            temperament="round",
            traits=traits,
            combat_skill=0.75,
            economy_savvy=0.75,
            knowledge=ResidentKnowledge(thrift_trait=0.5),
            characters=[],
            is_human_controlled=True,
        )
        char = _create_character_for_person(pid, 0, handle, level, traits, self.rng)
        char.char_class = char_class
        person.characters.append(char)
        self._register_person(person)

        hands = HandController(base_ping_ms=24, ping_jitter_ms=4, reaction_skill=0.75, wpm=68, typo_rate=0.0)
        sess = OnlineSession(
            person=person,
            char=char,
            hands=hands,
            login_tick=self.tick,
            planned_logout_tick=999_999_999,
            activity=ActivityKind.SOCIAL_IDLE,
        )
        self.online_sessions[char.char_id] = sess
        self.online_person_ids[person.person_id] = char.char_id
        self.db.sync_population([person])
        return person, char

    def execute_human_move(self, char_id: str, dst_pos: Coord) -> bool:
        """Explicitly move a human-controlled character to an adjacent walkable tile."""
        sess = self.online_sessions.get(char_id)
        if sess is None or not sess.person.is_human_controlled:
            return False
        gmap = self.maps.get(sess.char.map_id)
        if gmap is None or not gmap.is_walkable(dst_pos):
            return False
        if max(abs(dst_pos[0] - sess.char.pos[0]), abs(dst_pos[1] - sess.char.pos[1])) > 1:
            return False
        sess.char.pos = dst_pos
        return True

    def _login_person(self, person: Person) -> None:
        if person.person_id in self.online_person_ids or person.is_human_controlled:
            return
        # Occasional alt selection if person has multiple characters
        if len(person.characters) > 1 and self.rng.random() < 0.22:
            person.active_char_index = 1
        else:
            person.active_char_index = 0

        ch = person.active_character()
        if ch.char_id in self.market.stalls_by_char:
            self.market.close_stall(ch.char_id, ch.inventory)

        hands = HandController(
            base_ping_ms=person.base_ping_ms,
            ping_jitter_ms=person.ping_jitter_ms,
            reaction_skill=person.combat_skill,
            wpm=person.wpm,
            typo_rate=person.typo_rate,
        )
        duration_hours = self.rng.randint(1, 4)
        sess = OnlineSession(
            person=person,
            char=ch,
            hands=hands,
            login_tick=self.tick,
            planned_logout_tick=self.tick + duration_hours * self.config.ticks_per_simulated_hour,
        )
        sess.activity = choose_next_activity(sess, self.tick, self.rng)
        self.online_sessions[ch.char_id] = sess
        self.online_person_ids[person.person_id] = ch.char_id

    def _logout_session(self, char_id: str) -> None:
        sess = self.online_sessions.get(char_id)
        if sess is None or sess.person.is_human_controlled:
            return
        person = sess.person
        ch = sess.char

        self.parties.leave_party(ch.char_id)
        del self.online_sessions[char_id]
        self.online_person_ids.pop(person.person_id, None)

        # Return dungeon delvers cleanly to Haven on logout
        if sess.active_dungeon_uid is not None or ch.map_id not in self.maps:
            ch.map_id = "haven"
            ch.pos = self.maps["haven"].spawn_point

        if person.wants_offline_stall():
            haven = self.maps["haven"]
            ch.map_id = "haven"
            cell = self.market.find_open_stall_cell(haven)
            if cell is not None and len(self.market.stalls_by_char) < 18:
                ch.pos = cell
                listings = build_stall_listings_for_resident(person, ch, self.rng)
                title = self.rng.choice(STALL_TITLES_BY_TEMPERAMENT.get(person.temperament, ("Supply Stall",)))
                self.market.open_stall(
                    char_id=ch.char_id,
                    owner_name=ch.name,
                    title=title,
                    map_id="haven",
                    pos=cell,
                    listings=listings,
                    inventory=ch.inventory,
                    current_tick=self.tick,
                )
        else:
            if ch.char_id in self.market.stalls_by_char:
                self.market.close_stall(ch.char_id, ch.inventory)

    def _matchmake_cooperative_parties(self) -> None:
        """Group sociable online peers in the same zone or guild into 2..5 member parties."""
        self.parties.disband_singletons()
        unpartied = [
            s
            for s in self.online_sessions.values()
            if not s.person.is_human_controlled
            and s.person.traits.sociability >= 0.42
            and self.parties.party_for(s.char.char_id) is None
            and s.activity in {ActivityKind.HUNTING, ActivityKind.DUNGEON_DELVE}
        ]
        unpartied.sort(key=lambda s: (s.char.level, s.char.char_id))

        idx = 0
        while idx + 1 < len(unpartied):
            leader_s = unpartied[idx]
            partner_s = unpartied[idx + 1]
            if abs(leader_s.char.level - partner_s.char.level) <= 16:
                same_guild = (
                    self.guilds.char_to_guild.get(leader_s.char.char_id) is not None
                    and self.guilds.char_to_guild.get(leader_s.char.char_id)
                    == self.guilds.char_to_guild.get(partner_s.char.char_id)
                )
                same_dest = leader_s.destination_map == partner_s.destination_map
                if same_guild or same_dest:
                    l_role = default_party_role_for_class(leader_s.char.char_class, leader_s.char.archetype.role)
                    p_role = default_party_role_for_class(partner_s.char.char_class, partner_s.char.archetype.role)
                    party = self.parties.create_party(leader_s.char.char_id, l_role, self.tick)
                    if party is not None:
                        self.parties.join_party(party.party_id, partner_s.char.char_id, p_role)
                        partner_s.destination_map = leader_s.destination_map
                        idx += 2
                        continue
            idx += 1

    def _advance_hour_schedule(self) -> None:
        utc_hour = self.sim_hours_elapsed % 24
        day_of_week = (self.sim_hours_elapsed // 24) % 7
        is_weekend = day_of_week in (5, 6)

        # Expire finished sessions
        for cid in list(self.online_sessions.keys()):
            sess = self.online_sessions[cid]
            if not sess.person.is_human_controlled and self.tick >= sess.planned_logout_tick:
                self._logout_session(cid)

        # Evaluate logins for offline simulated residents
        for person in self.persons:
            if person.is_human_controlled or person.person_id in self.online_person_ids:
                continue
            p_login = person.login_probability(utc_hour=utc_hour, is_weekend=is_weekend)
            if self.rng.random() < p_login:
                self._login_person(person)

        # Decay unsold stall beliefs gently every few hours so stubborn/high asks adjust organically
        if self.sim_hours_elapsed > 0 and self.sim_hours_elapsed % 4 == 0:
            for cid, stall in list(self.market.stalls_by_char.items()):
                if cid in self.chars_by_id:
                    sp, sc = self.chars_by_id[cid]
                    for lst in stall.listings:
                        sp.knowledge.belief_for(lst.item_id, self.rng).record_unsold()

        # Daily guild hall upkeep cycle
        if self.sim_hours_elapsed > 0 and utc_hour == 0:
            for guild in self.guilds.guilds.values():
                paid = guild.process_daily_cycle(self.tick)
                if paid > 0:
                    self.ledger.record_sink("guild_upkeep", paid)

        self._matchmake_cooperative_parties()

        ai_online = sum(1 for s in self.online_sessions.values() if not s.person.is_human_controlled)
        self.db.record_presence_sample(
            tick=self.tick,
            sim_hour=self.sim_hours_elapsed,
            utc_hour=utc_hour,
            day_of_week=day_of_week,
            is_weekend=is_weekend,
            online_count=ai_online,
            active_stalls=self.market.active_stall_count(),
        )
        self.db.record_stall_snapshot(self.tick, self.market.stalls_by_char.values())

    def _step_zone_monsters_and_hazards(
        self,
        gmap: GameMap,
        players_in_zone: Mapping[str, OnlineSession],
        combat_events_sink: List[Tuple[int, str, str, str, int, bool]],
    ) -> None:
        gmap.step_environment_tick(self.tick, self.rng)
        if not players_in_zone and not any(m.active_statuses for m in gmap.mobs.values()):
            return

        player_positions = {cid: s.char.pos for cid, s in players_in_zone.items()}

        for mob in gmap.mobs.values():
            if not mob.alive:
                continue
            killed_by_dot, dot_killer, dot_dmg = tick_mob_statuses(mob, self.tick)
            if dot_dmg > 0 and dot_killer is not None:
                combat_events_sink.append(
                    (self.tick, dot_killer, f"mob:{mob.instance_id}", "status_dot", dot_dmg, killed_by_dot)
                )
            if killed_by_dot and dot_killer is not None:
                _, bounty_g, _ = distribute_kill_rewards(
                    mob=mob,
                    killer_char_id=dot_killer,
                    party_member_ids=[dot_killer],
                    xp_multiplier=1.0,
                    loot_multiplier=1.0,
                    gmap=gmap,
                    current_tick=self.tick,
                    rng=self.rng,
                )
                if dot_killer in self.chars_by_id:
                    kp, kc = self.chars_by_id[dot_killer]
                    kc.gold += bounty_g
                    self.ledger.record_mint("mob_bounties", bounty_g)
                    kc.kills += 1
                    kc.grant_experience(mob.template.base_xp, mob.template.mastery_xp, self.rng)
                    kc.quest_journal.record_kill(mob.template.mob_id, 1)
                    kp.knowledge.record_zone_combat_outcome(gmap.map_id, killed_mob=True, died=False)
                continue

            if not players_in_zone:
                continue

            target_cid = step_mob_ai_movement(self.tick, gmap, mob, player_positions, self.rng)
            if target_cid is not None and target_cid in players_in_zone:
                def_sess = players_in_zone[target_cid]
                def_ch = def_sess.char
                dist = max(abs(def_ch.pos[0] - mob.pos[0]), abs(def_ch.pos[1] - mob.pos[1]))
                if dist <= mob.template.attack_range:
                    gear_info = def_ch.inventory.aggregate_equipped_stats()
                    aura_mods = def_ch.auras.aggregate_modifiers()
                    dmg, _ = resolve_mob_retaliation(
                        tick=self.tick,
                        mob=mob,
                        defender_char_id=def_ch.char_id,
                        defender_level=def_ch.level,
                        defender_derived=def_ch.derived_stats(),
                        defender_stats=def_ch.stats,
                        chill_ward=bool(gear_info["chill_ward"]),
                        aura_damage_reduction_pct=aura_mods["damage_reduction_pct"],
                        rng=self.rng,
                    )
                    if dmg > 0:
                        def_ch.hp -= dmg
                        if EquipSlot.ARMOR in def_ch.inventory.equipped and self.rng.random() < 0.12:
                            def_ch.inventory.equipped[EquipSlot.ARMOR].apply_wear(1)
                        if def_ch.hp <= 0:
                            self._handle_character_defeat(def_sess, gmap.map_id)
                            player_positions.pop(def_ch.char_id, None)

    def _handle_character_defeat(self, session: OnlineSession, defeated_map_id: str) -> None:
        ch = session.char
        person = session.person
        ch.deaths += 1
        person.tilt = min(1.0, person.tilt + 0.18 * (0.5 + person.traits.tilt_sensitivity))
        person.knowledge.record_zone_combat_outcome(defeated_map_id, killed_mob=False, died=True)

        for eq in ch.inventory.equipped.values():
            eq.apply_wear(4)

        session.active_dungeon_uid = None
        session.locked_mob_instance_id = None
        session.waypoint_queue.clear()
        ch.map_id = "haven"
        ch.pos = self.maps["haven"].spawn_point
        ch.full_restore()
        session.activity = ActivityKind.TOWN_UPKEEP
        session.activity_until_tick = self.tick + 180

    def step_tick(self) -> None:
        """Advance the entire Everfeld world by one 100ms simulation tick."""
        self.tick += 1

        reactions_batch: List[int] = []
        combat_batch: List[Tuple[int, str, str, str, int, bool]] = []
        quest_batch: List[Tuple[int, str, str, int]] = []
        dungeon_batch: List[Tuple[int, str, str, str, bool]] = []
        chat_batch: List[ChatEventRecord] = []

        # 1. Group online sessions by map / dungeon for monster AI & retaliation
        by_map: Dict[str, Dict[str, OnlineSession]] = {mid: {} for mid in self.maps}
        by_dungeon: Dict[str, Dict[str, OnlineSession]] = {}
        for cid, sess in self.online_sessions.items():
            if sess.active_dungeon_uid and sess.active_dungeon_uid in self.dungeons:
                by_dungeon.setdefault(sess.active_dungeon_uid, {})[cid] = sess
            elif sess.char.map_id in by_map:
                by_map[sess.char.map_id][cid] = sess

        for mid, gmap in self.maps.items():
            self._step_zone_monsters_and_hazards(gmap, by_map[mid], combat_batch)

        for duid, dinst in list(self.dungeons.items()):
            d_players = by_dungeon.get(duid, {})
            if d_players:
                self._step_zone_monsters_and_hazards(dinst.gmap, d_players, combat_batch)
            elif dinst.completed or (self.tick - dinst.created_tick) > 900:
                del self.dungeons[duid]

        # 2. Step each online resident session in deterministic char_id order
        for cid in sorted(self.online_sessions.keys()):
            sess = self.online_sessions.get(cid)
            if sess is not None:
                step_resident_session(
                    session=sess,
                    maps=self.maps,
                    dungeons=self.dungeons,
                    market=self.market,
                    bank=self.bank,
                    parties=self.parties,
                    guilds=self.guilds,
                    online_by_char=self.online_sessions,
                    chars_by_id=self.chars_by_id,
                    ledger=self.ledger,
                    current_tick=self.tick,
                    rng=self.rng,
                    reaction_sink=reactions_batch,
                    combat_events_sink=combat_batch,
                    quest_events_sink=quest_batch,
                    dungeon_events_sink=dungeon_batch,
                    chat_events_sink=chat_batch,
                )

        # 3. Flush new sales & telemetry to SQLite
        if len(self.market.sales_history) > self._flushed_sales_index:
            new_sales = self.market.sales_history[self._flushed_sales_index :]
            self._flushed_sales_index = len(self.market.sales_history)
            self.db.record_sales(new_sales)

        self.db.record_telemetry_batch(
            tick=self.tick,
            reactions_ms=reactions_batch,
            combat_events=combat_batch,
            quest_events=quest_batch,
            dungeon_events=dungeon_batch,
            chat_events=chat_batch,
        )

        # 4. Hourly schedule boundary
        if self.tick % self.config.ticks_per_simulated_hour == 0:
            self.sim_hours_elapsed += 1
            self._advance_hour_schedule()

    def run_ticks(self, count: int) -> None:
        for _ in range(max(0, int(count))):
            self.step_tick()
        self.db.sync_population(self.persons)

    def run_hours(self, hours: int) -> None:
        self.run_ticks(max(0, int(hours)) * self.config.ticks_per_simulated_hour)

    def run_days(self, days: int) -> None:
        self.run_hours(max(0, int(days)) * 24)

    def total_circulating_gold(self) -> int:
        wallet_sum = sum(ch.gold for p in self.persons for ch in p.characters)
        vault_sum = self.bank.total_vault_gold()
        guild_sum = self.guilds.total_treasury_gold()
        return wallet_sum + vault_sum + guild_sum

    def summary(self) -> Dict[str, object]:
        all_chars = [ch for p in self.persons for ch in p.characters]
        total_gold = self.total_circulating_gold()
        return {
            "seed": self.config.seed,
            "tick": self.tick,
            "sim_hours": self.sim_hours_elapsed,
            "persons_total": len(self.persons),
            "characters_total": len(all_chars),
            "online_now": len(self.online_sessions),
            "active_parties": len(self.parties.parties),
            "guilds_total": len(self.guilds.guilds),
            "active_stalls": self.market.active_stall_count(),
            "market_sales_count": len(self.market.sales_history),
            "total_kills": sum(c.kills for c in all_chars),
            "total_deaths": sum(c.deaths for c in all_chars),
            "dungeons_cleared": sum(c.dungeons_cleared for c in all_chars),
            "items_crafted": sum(c.items_crafted for c in all_chars),
            "nodes_harvested": sum(c.nodes_harvested for c in all_chars),
            "quests_completed": sum(c.quest_journal.total_completed() for c in all_chars),
            "circulating_gold": total_gold,
            "gold_conserved": self.ledger.is_conserved(total_gold),
            "presence_stats": self.db.query_presence_stats(),
            "price_dispersion": self.db.query_price_dispersion(),
            "reaction_stats": self.db.query_reaction_distribution(),
        }
