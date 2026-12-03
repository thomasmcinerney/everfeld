"""SQLite persistence, telemetry tables, analytical queries, and JSON world checkpoints."""

from __future__ import annotations

import json
import sqlite3
import statistics
from typing import Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from everfeld.activities import ChatEventRecord
from everfeld.economy import SaleRecord
from everfeld.person import CharacterRecord, Person
from everfeld.world import MarketStall


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS persons (
    person_id TEXT PRIMARY KEY,
    handle TEXT NOT NULL,
    age INTEGER NOT NULL,
    is_minor INTEGER NOT NULL,
    occupation TEXT NOT NULL,
    tz_offset INTEGER NOT NULL,
    network_region TEXT NOT NULL,
    base_ping_ms INTEGER NOT NULL,
    temperament TEXT NOT NULL,
    combat_skill REAL NOT NULL,
    economy_savvy REAL NOT NULL,
    is_human INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS characters (
    char_id TEXT PRIMARY KEY,
    person_id TEXT NOT NULL,
    name TEXT NOT NULL,
    char_class TEXT NOT NULL,
    archetype_id TEXT NOT NULL,
    level INTEGER NOT NULL,
    mastery_rank INTEGER NOT NULL,
    gold INTEGER NOT NULL,
    map_id TEXT NOT NULL,
    pos_x INTEGER NOT NULL,
    pos_y INTEGER NOT NULL,
    kills INTEGER NOT NULL,
    deaths INTEGER NOT NULL,
    dungeons_cleared INTEGER NOT NULL,
    items_crafted INTEGER NOT NULL,
    nodes_harvested INTEGER NOT NULL,
    stats_json TEXT NOT NULL,
    professions_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS presence_samples (
    sample_id INTEGER PRIMARY KEY AUTOINCREMENT,
    tick INTEGER NOT NULL,
    sim_hour INTEGER NOT NULL,
    utc_hour INTEGER NOT NULL,
    day_of_week INTEGER NOT NULL,
    is_weekend INTEGER NOT NULL,
    online_count INTEGER NOT NULL,
    active_stalls INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS stall_listings (
    snapshot_id INTEGER PRIMARY KEY AUTOINCREMENT,
    tick INTEGER NOT NULL,
    seller_char_id TEXT NOT NULL,
    item_id TEXT NOT NULL,
    qty INTEGER NOT NULL,
    unit_price INTEGER NOT NULL,
    reference_worth INTEGER NOT NULL,
    is_joke INTEGER NOT NULL,
    is_typo INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS sales_history (
    sale_id INTEGER PRIMARY KEY AUTOINCREMENT,
    tick INTEGER NOT NULL,
    seller_char_id TEXT NOT NULL,
    buyer_char_id TEXT NOT NULL,
    item_id TEXT NOT NULL,
    qty INTEGER NOT NULL,
    unit_price INTEGER NOT NULL,
    gross_gold INTEGER NOT NULL,
    tax_gold INTEGER NOT NULL,
    net_seller_gold INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS combat_events (
    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
    tick INTEGER NOT NULL,
    attacker_id TEXT NOT NULL,
    defender_id TEXT NOT NULL,
    skill_id TEXT NOT NULL,
    amount INTEGER NOT NULL,
    killed INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS quest_events (
    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
    tick INTEGER NOT NULL,
    char_id TEXT NOT NULL,
    quest_id TEXT NOT NULL,
    gold_reward INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS dungeon_runs (
    run_id INTEGER PRIMARY KEY AUTOINCREMENT,
    tick INTEGER NOT NULL,
    instance_uid TEXT NOT NULL,
    theme TEXT NOT NULL,
    char_id TEXT NOT NULL,
    completed INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS reactions (
    reaction_id INTEGER PRIMARY KEY AUTOINCREMENT,
    tick INTEGER NOT NULL,
    latency_ms INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS chat_log (
    chat_id INTEGER PRIMARY KEY AUTOINCREMENT,
    tick INTEGER NOT NULL,
    map_id TEXT NOT NULL,
    sender_char_id TEXT NOT NULL,
    sender_is_minor INTEGER NOT NULL,
    audience_has_minor INTEGER NOT NULL,
    text TEXT NOT NULL,
    typing_ms INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS world_checkpoints (
    checkpoint_name TEXT PRIMARY KEY,
    tick INTEGER NOT NULL,
    payload_json TEXT NOT NULL
);
"""


class WorldDatabase:
    """SQLite telemetry & persistence store for Everfeld simulation runs."""

    def __init__(self, db_path: str = ":memory:") -> None:
        self.db_path = db_path
        self.conn = sqlite3.connect(db_path)
        self.conn.row_factory = sqlite3.Row
        if db_path != ":memory:":
            self.conn.execute("PRAGMA journal_mode=WAL;")
        self.conn.executescript(SCHEMA_SQL)
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    def sync_population(self, persons: Sequence[Person]) -> None:
        person_rows = []
        char_rows = []
        for p in persons:
            person_rows.append(
                (
                    p.person_id,
                    p.handle,
                    p.age,
                    1 if p.is_minor else 0,
                    p.occupation.occupation_id,
                    p.tz_offset_hours,
                    p.network_region,
                    p.base_ping_ms,
                    p.temperament,
                    p.combat_skill,
                    p.economy_savvy,
                    1 if p.is_human_controlled else 0,
                )
            )
            for ch in p.characters:
                char_rows.append(
                    (
                        ch.char_id,
                        ch.person_id,
                        ch.name,
                        ch.char_class.value,
                        ch.archetype.archetype_id,
                        ch.level,
                        ch.mastery_rank,
                        ch.gold,
                        ch.map_id,
                        ch.pos[0],
                        ch.pos[1],
                        ch.kills,
                        ch.deaths,
                        ch.dungeons_cleared,
                        ch.items_crafted,
                        ch.nodes_harvested,
                        json.dumps(ch.stats.as_dict(), sort_keys=True),
                        json.dumps(ch.professions.as_dict(), sort_keys=True),
                    )
                )

        with self.conn:
            self.conn.executemany(
                """
                INSERT OR REPLACE INTO persons (
                    person_id, handle, age, is_minor, occupation, tz_offset,
                    network_region, base_ping_ms, temperament, combat_skill, economy_savvy, is_human
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                person_rows,
            )
            self.conn.executemany(
                """
                INSERT OR REPLACE INTO characters (
                    char_id, person_id, name, char_class, archetype_id, level, mastery_rank,
                    gold, map_id, pos_x, pos_y, kills, deaths, dungeons_cleared,
                    items_crafted, nodes_harvested, stats_json, professions_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                char_rows,
            )

    def record_presence_sample(
        self,
        tick: int,
        sim_hour: int,
        utc_hour: int,
        day_of_week: int,
        is_weekend: bool,
        online_count: int,
        active_stalls: int,
    ) -> None:
        with self.conn:
            self.conn.execute(
                """
                INSERT INTO presence_samples (
                    tick, sim_hour, utc_hour, day_of_week, is_weekend, online_count, active_stalls
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (tick, sim_hour, utc_hour, day_of_week, 1 if is_weekend else 0, online_count, active_stalls),
            )

    def record_stall_snapshot(self, tick: int, stalls: Iterable[MarketStall]) -> None:
        rows = []
        for st in stalls:
            for lst in st.listings:
                if lst.qty > 0:
                    rows.append(
                        (
                            tick,
                            st.char_id,
                            lst.item_id,
                            lst.qty,
                            lst.unit_price,
                            lst.reference_worth,
                            1 if lst.is_joke else 0,
                            1 if lst.is_typo else 0,
                        )
                    )
        if rows:
            with self.conn:
                self.conn.executemany(
                    """
                    INSERT INTO stall_listings (
                        tick, seller_char_id, item_id, qty, unit_price, reference_worth, is_joke, is_typo
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    rows,
                )

    def record_sales(self, sales: Sequence[SaleRecord]) -> None:
        if not sales:
            return
        rows = [
            (
                s.tick,
                s.seller_char_id,
                s.buyer_char_id,
                s.item_id,
                s.qty,
                s.unit_price,
                s.gross_gold,
                s.tax_gold,
                s.net_seller_gold,
            )
            for s in sales
        ]
        with self.conn:
            self.conn.executemany(
                """
                INSERT INTO sales_history (
                    tick, seller_char_id, buyer_char_id, item_id, qty,
                    unit_price, gross_gold, tax_gold, net_seller_gold
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                rows,
            )

    def record_telemetry_batch(
        self,
        tick: int,
        reactions_ms: Sequence[int],
        combat_events: Sequence[Tuple[int, str, str, str, int, bool]],
        quest_events: Sequence[Tuple[int, str, str, int]],
        dungeon_events: Sequence[Tuple[int, str, str, str, bool]],
        chat_events: Sequence[ChatEventRecord],
    ) -> None:
        if not (reactions_ms or combat_events or quest_events or dungeon_events or chat_events):
            return
        with self.conn:
            if reactions_ms:
                self.conn.executemany(
                    "INSERT INTO reactions (tick, latency_ms) VALUES (?, ?)",
                    [(tick, int(ms)) for ms in reactions_ms],
                )
            if combat_events:
                self.conn.executemany(
                    """
                    INSERT INTO combat_events (tick, attacker_id, defender_id, skill_id, amount, killed)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    [(t, a, d, sk, amt, 1 if k else 0) for t, a, d, sk, amt, k in combat_events],
                )
            if quest_events:
                self.conn.executemany(
                    "INSERT INTO quest_events (tick, char_id, quest_id, gold_reward) VALUES (?, ?, ?, ?)",
                    quest_events,
                )
            if dungeon_events:
                self.conn.executemany(
                    """
                    INSERT INTO dungeon_runs (tick, instance_uid, theme, char_id, completed)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    [(t, uid, th, cid, 1 if c else 0) for t, uid, th, cid, c in dungeon_events],
                )
            if chat_events:
                self.conn.executemany(
                    """
                    INSERT INTO chat_log (
                        tick, map_id, sender_char_id, sender_is_minor, audience_has_minor, text, typing_ms
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    [
                        (
                            ev.tick,
                            ev.map_id,
                            ev.sender_char_id,
                            1 if ev.sender_is_minor else 0,
                            1 if ev.audience_has_minor else 0,
                            ev.text,
                            ev.typing_ms,
                        )
                        for ev in chat_events
                    ],
                )

    def save_checkpoint(self, name: str, tick: int, payload: Mapping[str, object]) -> None:
        encoded = json.dumps(payload, sort_keys=True)
        with self.conn:
            self.conn.execute(
                "INSERT OR REPLACE INTO world_checkpoints (checkpoint_name, tick, payload_json) VALUES (?, ?, ?)",
                (name, int(tick), encoded),
            )

    def load_checkpoint(self, name: str) -> Optional[Tuple[int, Dict[str, object]]]:
        row = self.conn.execute(
            "SELECT tick, payload_json FROM world_checkpoints WHERE checkpoint_name = ?",
            (name,),
        ).fetchone()
        if row is None:
            return None
        return int(row["tick"]), json.loads(str(row["payload_json"]))

    def query_presence_stats(self) -> Dict[str, float]:
        rows = self.conn.execute(
            "SELECT utc_hour, is_weekend, online_count FROM presence_samples"
        ).fetchall()
        if not rows:
            return {"peak_to_trough": 1.0, "weekday_mean": 0.0, "weekend_mean": 0.0}

        by_hour: Dict[int, List[int]] = {}
        weekday_vals: List[int] = []
        weekend_vals: List[int] = []
        for r in rows:
            cnt = int(r["online_count"])
            by_hour.setdefault(int(r["utc_hour"]), []).append(cnt)
            if int(r["is_weekend"]) == 1:
                weekend_vals.append(cnt)
            else:
                weekday_vals.append(cnt)

        hour_means = [sum(v) / float(len(v)) for v in by_hour.values() if v]
        peak = max(hour_means) if hour_means else 1.0
        trough = max(0.5, min(hour_means)) if hour_means else 1.0
        wd_mean = sum(weekday_vals) / float(len(weekday_vals)) if weekday_vals else 0.0
        we_mean = sum(weekend_vals) / float(len(weekend_vals)) if weekend_vals else wd_mean
        return {
            "peak_to_trough": round(peak / trough, 4),
            "weekday_mean": round(wd_mean, 3),
            "weekend_mean": round(we_mean, 3),
        }

    def query_price_dispersion(self) -> Dict[str, float]:
        rows = self.conn.execute(
            """
            SELECT item_id, unit_price, reference_worth, is_joke, is_typo
            FROM stall_listings
            """
        ).fetchall()
        if not rows:
            return {"mean_cv": 0.0, "bargain_count": 0.0, "total_listings": 0.0}

        by_item: Dict[str, List[int]] = {}
        bargains = 0
        for r in rows:
            price = int(r["unit_price"])
            worth = int(r["reference_worth"])
            if price < worth:
                bargains += 1
            if int(r["is_joke"]) == 0:
                by_item.setdefault(str(r["item_id"]), []).append(price)

        cvs: List[float] = []
        for prices in by_item.values():
            if len(prices) >= 2:
                mean_p = statistics.mean(prices)
                if mean_p > 0:
                    cvs.append(statistics.pstdev(prices) / mean_p)

        return {
            "mean_cv": round(statistics.mean(cvs), 4) if cvs else 0.0,
            "bargain_count": float(bargains),
            "total_listings": float(len(rows)),
        }

    def query_reaction_distribution(self) -> Dict[str, float]:
        rows = self.conn.execute("SELECT latency_ms FROM reactions").fetchall()
        vals = sorted(int(r["latency_ms"]) for r in rows)
        if not vals:
            return {"count": 0.0, "min_ms": 0.0, "median_ms": 0.0, "mean_ms": 0.0, "p95_ms": 0.0}
        n = len(vals)
        p95_idx = min(n - 1, int(n * 0.95))
        return {
            "count": float(n),
            "min_ms": float(vals[0]),
            "median_ms": float(statistics.median(vals)),
            "mean_ms": round(statistics.mean(vals), 2),
            "p95_ms": float(vals[p95_idx]),
        }

    def query_all_chat_involving_minors(self) -> List[str]:
        rows = self.conn.execute(
            "SELECT text FROM chat_log WHERE sender_is_minor = 1 OR audience_has_minor = 1"
        ).fetchall()
        return [str(r["text"]) for r in rows]

    def top_characters(self, limit: int = 10) -> List[Dict[str, object]]:
        rows = self.conn.execute(
            """
            SELECT char_id, name, char_class, level, mastery_rank, gold, kills, deaths, dungeons_cleared
            FROM characters
            ORDER BY level DESC, kills DESC, char_id ASC
            LIMIT ?
            """,
            (int(limit),),
        ).fetchall()
        return [dict(r) for r in rows]
