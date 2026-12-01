"""SQLite persistence layer for population, characters, presence censuses, and telemetry."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

from everfeld.hands import ReactionRecord
from everfeld.person import Person
from everfeld.world import VendorStall

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS persons (
    person_id TEXT PRIMARY KEY,
    handle TEXT NOT NULL,
    age INTEGER NOT NULL,
    occupation TEXT NOT NULL,
    tz_offset INTEGER NOT NULL,
    connection_kind TEXT NOT NULL,
    base_ping_ms INTEGER NOT NULL,
    temperament TEXT NOT NULL,
    mood REAL NOT NULL,
    engagement REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS characters (
    char_id TEXT PRIMARY KEY,
    person_id TEXT NOT NULL,
    name TEXT NOT NULL,
    job TEXT NOT NULL,
    base_level INTEGER NOT NULL,
    job_level INTEGER NOT NULL,
    ascended INTEGER NOT NULL,
    skill_count INTEGER NOT NULL,
    zeny INTEGER NOT NULL,
    is_vendor_alt INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS presence_samples (
    sample_id INTEGER PRIMARY KEY AUTOINCREMENT,
    tick INTEGER NOT NULL,
    char_id TEXT NOT NULL,
    person_id TEXT NOT NULL,
    map_id TEXT NOT NULL,
    x INTEGER NOT NULL,
    y INTEGER NOT NULL,
    activity TEXT NOT NULL,
    is_bot INTEGER NOT NULL,
    is_autotrade INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS vendor_listings (
    char_id TEXT NOT NULL,
    person_id TEXT NOT NULL,
    item_id TEXT NOT NULL,
    qty INTEGER NOT NULL,
    unit_price INTEGER NOT NULL,
    worth INTEGER NOT NULL,
    is_joke INTEGER NOT NULL,
    is_typo INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS reactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    person_id TEXT NOT NULL,
    char_id TEXT NOT NULL,
    stimulus_tick INTEGER NOT NULL,
    action_tick INTEGER NOT NULL,
    delay_ms INTEGER NOT NULL,
    ping_ms INTEGER NOT NULL,
    attention TEXT NOT NULL,
    reason TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS chat_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tick INTEGER NOT NULL,
    char_id TEXT NOT NULL,
    map_id TEXT NOT NULL,
    line TEXT NOT NULL
);
"""


class WorldDatabase:
    """Zero-dependency SQLite store backing observer queries and QA gate checks."""

    def __init__(self, path: str | Path = ":memory:") -> None:
        self.path = str(path)
        self.conn = sqlite3.connect(self.path)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA_SQL)
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    def sync_population(self, persons: Iterable[Person]) -> None:
        with self.conn:
            self.conn.execute("DELETE FROM persons")
            self.conn.execute("DELETE FROM characters")
            for p in persons:
                self.conn.execute(
                    "INSERT INTO persons VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        p.person_id, p.handle, p.age, p.occupation.name, p.tz_offset,
                        p.connection_kind, p.base_ping_ms, p.pricing_temperament,
                        p.mood, p.engagement,
                    ),
                )
                for c in p.characters:
                    self.conn.execute(
                        "INSERT INTO characters VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (
                            c.char_id, p.person_id, c.name, c.job.value, c.base_level,
                            c.job_level, int(c.ascended), len(c.skills), c.inventory.zeny,
                            int(c.is_vendor_alt),
                        ),
                    )

    def sync_stalls(self, stalls: Dict[str, VendorStall], worth_lookup: Dict[str, int]) -> None:
        with self.conn:
            self.conn.execute("DELETE FROM vendor_listings")
            for st in stalls.values():
                for lst in st.listings:
                    self.conn.execute(
                        "INSERT INTO vendor_listings VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                        (
                            st.char_id, st.person_id, lst.item_id, lst.qty,
                            lst.unit_price, worth_lookup[lst.item_id],
                            int(lst.is_joke), int(lst.is_typo),
                        ),
                    )

    def record_presence(
        self,
        tick: int,
        rows: List[Tuple[str, str, str, int, int, str, bool, bool]],
    ) -> None:
        with self.conn:
            self.conn.executemany(
                "INSERT INTO presence_samples (tick, char_id, person_id, map_id, x, y, activity, is_bot, is_autotrade) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [(tick, cid, pid, mid, x, y, act, int(bot), int(auto)) for cid, pid, mid, x, y, act, bot, auto in rows],
            )

    def record_reactions(self, records: List[ReactionRecord]) -> None:
        if not records:
            return
        with self.conn:
            self.conn.executemany(
                "INSERT INTO reactions (person_id, char_id, stimulus_tick, action_tick, delay_ms, ping_ms, attention, reason) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    (r.person_id, r.char_id, r.stimulus_tick, r.action_tick, r.delay_ms, r.ping_ms, r.attention.value, r.reason)
                    for r in records
                ],
            )

    def record_chats(self, rows: List[Tuple[int, str, str, str]]) -> None:
        if not rows:
            return
        with self.conn:
            self.conn.executemany(
                "INSERT INTO chat_log (tick, char_id, map_id, line) VALUES (?, ?, ?, ?)",
                rows,
            )

    def query_all(self, sql: str, params: Tuple = ()) -> List[sqlite3.Row]:
        cur = self.conn.execute(sql, params)
        return list(cur.fetchall())

    def query_scalar(self, sql: str, params: Tuple = (), default: Optional[int] = 0):
        row = self.conn.execute(sql, params).fetchone()
        return default if row is None or row[0] is None else row[0]
