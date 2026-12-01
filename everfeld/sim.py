"""World simulation coordinator: schedules, logins, screen snapshots, and tick loop."""

from __future__ import annotations

import random
from collections import deque
from dataclasses import dataclass
from typing import Any, Deque, Dict, List, Optional, Set, Tuple

from everfeld.activities import (
    OnlineSession,
    choose_hunting_map,
    compute_max_hp,
    execute_bot_tick,
    setup_vendor_stall,
)
from everfeld.hands import ReactionRecord
from everfeld.items import ITEM_CATALOG
from everfeld.person import CharacterRecord, Person, generate_person
from everfeld.stats import JobClass
from everfeld.store import WorldDatabase
from everfeld.world import (
    Coord,
    GameMap,
    ScreenSnapshot,
    VendorStall,
    VisibleMob,
    build_default_maps,
)


@dataclass(frozen=True)
class WorldConfig:
    seed: int = 42
    population_size: int = 60
    xp_rate: float = 100.0
    drop_rate: float = 20.0
    screen_radius: int = 9
    utc_hour: int = 20
    is_weekend: bool = False
    current_day: int = 12


class WorldSimulation:
    """Runs both the slow Society/Director schedule layer and fast 100ms Map/Body ticks."""

    def __init__(self, config: Optional[WorldConfig] = None, db: Optional[WorldDatabase] = None) -> None:
        self.config = config or WorldConfig()
        self.rng = random.Random(self.config.seed)
        self.db = db or WorldDatabase(":memory:")
        self.maps: Dict[str, GameMap] = build_default_maps(self.rng)
        self.persons: Dict[str, Person] = {}
        self.characters: Dict[str, CharacterRecord] = {}
        self.sessions: Dict[str, OnlineSession] = {}
        self.stalls: Dict[str, VendorStall] = {}
        self.tick: int = 0
        self.bot_actions_on_human: int = 0
        self.offscreen_acquisitions: int = 0
        self.event_feed: Deque[Tuple[int, str, str]] = deque(maxlen=40)
        self.zeny_ledger: Dict[str, int] = {
            "initial_seed": 0,
            "npc_loot_sales": 0,
            "npc_shop_sinks": 0,
        }

        self._seed_world()

    def _seed_world(self) -> None:
        for idx in range(self.config.population_size):
            p = generate_person(idx, self.rng)
            self.persons[p.person_id] = p
            for c in p.characters:
                # Starter earned-equivalent coin purse for consumables; tracked in ledger.
                starter_coin = 2500 if not c.is_vendor_alt else 500
                c.inventory.zeny += starter_coin
                self.zeny_ledger["initial_seed"] += starter_coin
                self.characters[c.char_id] = c

        # Place autotrade merchant stalls on Haven Vending Street first (online 24/7).
        for p in self.persons.values():
            for c in p.characters:
                if c.is_vendor_alt and self.rng.random() < 0.75:
                    stall = setup_vendor_stall(c, p, self.maps["haven"], self.stalls, self.config.current_day, self.rng)
                    if stall is not None:
                        m_hp = compute_max_hp(c)
                        self.sessions[c.char_id] = OnlineSession(
                            char=c,
                            person=p,
                            map_id="haven",
                            pos=stall.pos,
                            hp=m_hp,
                            max_hp=m_hp,
                            is_bot=True,
                            is_autotrade=True,
                            activity="vending",
                        )

        self._sync_schedule_logins()
        self.db.sync_population(self.persons.values())
        self.db.sync_stalls(self.stalls, {k: v.worth for k, v in ITEM_CATALOG.items()})

    def spawn_human_resident(self, name: str = "Resident", map_id: str = "haven", pos: Optional[Coord] = None) -> OnlineSession:
        """Connect a real client session (`is_bot=False`); simulated players must never act for it."""
        spawn_pos = pos or self.maps[map_id].arrival_cell
        sample_p = next(iter(self.persons.values()))
        owner = Person(
            person_id="p_human",
            handle="resident_owner",
            age=28,
            occupation=sample_p.occupation,
            tz_offset=-5,
            connection_kind="metro_fiber",
            base_ping_ms=20,
            ping_jitter_ms=4,
            traits=sample_p.traits,
            pricing_temperament="round",
            typing_wpm=70,
            typo_rate=0.01,
            fav_town_corner=spawn_pos,
            multi_clienter=False,
            knowledge=sample_p.knowledge,
        )
        rec = CharacterRecord(char_id="c_human_1", person_id="p_human", name=name, job=JobClass.VANGUARD, base_level=200, job_level=90)
        self.persons[owner.person_id] = owner
        self.characters[rec.char_id] = rec
        sess = OnlineSession(
            char=rec, person=owner, map_id=map_id, pos=spawn_pos,
            hp=12000, max_hp=12000, is_bot=False, is_autotrade=False, activity="client_controlled",
        )
        self.sessions[rec.char_id] = sess
        return sess

    def _sync_schedule_logins(self) -> None:
        for p in self.persons.values():
            if p.person_id == "p_human":
                continue
            main_char = p.characters[0]
            already_on = main_char.char_id in self.sessions
            avail = p.is_available_at_hour(self.config.utc_hour, self.config.is_weekend)
            if not already_on and avail and self.rng.random() < (0.55 * p.engagement + 0.18):
                # Enforce single active character per non-multi-client person (autotrade vendor excepted).
                active_non_vend = [
                    s for s in self.sessions.values()
                    if s.person.person_id == p.person_id and not s.is_autotrade
                ]
                if active_non_vend and not p.multi_clienter:
                    continue
                m_hp = compute_max_hp(main_char)
                start_hunt = self.rng.random() < (0.62 + p.traits.competitiveness * 0.22)
                start_map = choose_hunting_map(p, main_char, self.rng) if start_hunt else "haven"
                start_pos = (
                    self.rng.choice(self.maps[start_map].floor_cells)
                    if start_map != "haven"
                    else p.fav_town_corner
                )
                init_act = "hunting" if start_hunt else ("browsing" if self.rng.random() < 0.45 else "town_life")
                # Non-round session durations (Section 3.5 anti-tell).
                dur_ticks = self.rng.randint(183, 947)
                self.sessions[main_char.char_id] = OnlineSession(
                    char=main_char,
                    person=p,
                    map_id=start_map,
                    pos=start_pos,
                    hp=m_hp,
                    max_hp=m_hp,
                    is_bot=True,
                    is_autotrade=False,
                    activity=init_act,
                    login_tick=self.tick,
                    planned_logout_tick=self.tick + dur_ticks,
                )

    def build_screen_snapshot(self, session: OnlineSession) -> ScreenSnapshot:
        gmap = self.maps[session.map_id]
        vis_cells = gmap.visible_from(session.pos, radius=self.config.screen_radius)
        vis_mobs = tuple(
            VisibleMob(
                instance_id=m.instance_id,
                mob_id=m.template.mob_id,
                pos=m.pos,
                health_band=m.health_band(),
                engaged_others=bool(m.engaged_by - {session.char.char_id}),
            )
            for m in gmap.mobs.values()
            if m.alive and m.pos in vis_cells
        )
        vis_drops = tuple(d for d in gmap.drops.values() if d.pos in vis_cells)
        vis_stalls = tuple(
            st for st in self.stalls.values()
            if st.map_id == session.map_id and st.pos in vis_cells
        )
        others = tuple(
            (s.char.char_id, s.pos, s.activity, s.sitting)
            for cid, s in self.sessions.items()
            if cid != session.char.char_id and s.map_id == session.map_id and s.pos in vis_cells
        )
        return ScreenSnapshot(
            tick=self.tick,
            map_id=session.map_id,
            self_pos=session.pos,
            visible_cells=tuple(sorted(vis_cells)),
            mobs=vis_mobs,
            drops=vis_drops,
            stalls=vis_stalls,
            other_chars=others,
        )

    def _settle_vendor_escrow(self) -> None:
        for key in [k for k in self.zeny_ledger if k.startswith("escrow_vendor_sales:")]:
            amount = self.zeny_ledger.pop(key)
            cid = key.split(":", 1)[1]
            if cid in self.characters:
                self.characters[cid].inventory.zeny += amount

    def step_tick(self) -> None:
        for gm in self.maps.values():
            gm.tick_respawns(self.tick, self.rng)

        if self.tick > 0 and self.tick % 60 == 0:
            # Logout expired sessions and admit newly available people.
            expired = [
                cid for cid, s in self.sessions.items()
                if s.is_bot and not s.is_autotrade and self.tick >= s.planned_logout_tick
            ]
            for cid in expired:
                self.sessions.pop(cid, None)
            self._sync_schedule_logins()

        occupied_by_map: Dict[str, Set[Coord]] = {mid: set() for mid in self.maps}
        for s in self.sessions.values():
            occupied_by_map[s.map_id].add(s.pos)

        tick_reactions: List[ReactionRecord] = []
        tick_chats: List[Tuple[int, str, str, str]] = []
        tick_events: List[Tuple[int, str, str]] = []

        for cid in sorted(self.sessions):
            sess = self.sessions[cid]
            if not sess.is_bot:
                # Real human resident: verify scheduler never modifies its position or activity.
                continue
            prev_pos = sess.pos
            prev_map = sess.map_id
            snap = self.build_screen_snapshot(sess)
            vis_mob_ids = {vm.instance_id for vm in snap.mobs}
            execute_bot_tick(
                session=sess,
                snap=snap,
                maps=self.maps,
                stalls=self.stalls,
                occupied_by_map=occupied_by_map,
                current_day=self.config.current_day,
                drop_rate_mult=self.config.drop_rate,
                rng=self.rng,
                reactions_out=tick_reactions,
                chat_out=tick_chats,
                zeny_ledger=self.zeny_ledger,
                events_out=tick_events,
            )
            if sess.target_mob_id is not None and sess.stimulus_tick == self.tick:
                if sess.target_mob_id not in vis_mob_ids:
                    self.offscreen_acquisitions += 1
            occupied_by_map[prev_map].discard(prev_pos)
            occupied_by_map[sess.map_id].add(sess.pos)

        self._settle_vendor_escrow()
        self.event_feed.extend(tick_events)
        self.db.record_reactions(tick_reactions)
        self.db.record_chats(tick_chats)
        self.tick += 1

    def run(self, ticks: int = 180, census_interval: int = 30) -> Dict[str, Any]:
        for _ in range(ticks):
            self.step_tick()
            if self.tick % census_interval == 0 or self.tick == ticks:
                rows = [
                    (s.char.char_id, s.person.person_id, s.map_id, s.pos[0], s.pos[1], s.activity, s.is_bot, s.is_autotrade)
                    for s in sorted(self.sessions.values(), key=lambda x: x.char.char_id)
                ]
                self.db.record_presence(self.tick, rows)

        self.db.sync_population(self.persons.values())
        self.db.sync_stalls(self.stalls, {k: v.worth for k, v in ITEM_CATALOG.items()})
        return self.summary()

    def total_character_zeny(self) -> int:
        return sum(c.inventory.zeny for p in self.persons.values() if p.person_id != "p_human" for c in p.characters)

    def summary(self) -> Dict[str, Any]:
        active_play = [s for s in self.sessions.values() if s.is_bot and not s.is_autotrade]
        by_act: Dict[str, int] = {}
        for s in active_play:
            by_act[s.activity] = by_act.get(s.activity, 0) + 1
        return {
            "seed": self.config.seed,
            "tick": self.tick,
            "population": len([p for p in self.persons if p != "p_human"]),
            "online_active": len(active_play),
            "autotrade_stalls": len(self.stalls),
            "activities": by_act,
            "total_zeny": self.total_character_zeny(),
            "reactions_logged": int(self.db.query_scalar("SELECT COUNT(*) FROM reactions")),
            "chat_lines": int(self.db.query_scalar("SELECT COUNT(*) FROM chat_log")),
        }
