"""2D map server state: full-scale maps, portals, NPCs, spawns, stalls, and screen snapshots."""

from __future__ import annotations

import random
from collections import deque
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Set, Tuple

from everfeld.stats import Element, Size

Coord = Tuple[int, int]


@dataclass(frozen=True)
class MobTemplate:
    mob_id: str
    name: str
    level: int
    max_hp: int
    atk: int
    defense: int
    hit: int
    flee: int
    element: Element
    size: Size
    base_xp: int
    job_xp: int
    drops: Tuple[Tuple[str, float], ...]
    is_mvp: bool = False
    respawn_ticks: int = 30


MOB_TEMPLATES: Dict[str, MobTemplate] = {
    m.mob_id: m
    for m in (
        MobTemplate("sproutling", "Sproutling", 12, 260, 28, 5, 220, 210, Element.EARTH, Size.SMALL, 45, 30, (("meadow_fluff", 0.045), ("crimson_vial", 0.015), ("sprout_card", 0.002))),
        MobTemplate("sun_beetle", "Sun Beetle", 42, 1450, 95, 18, 265, 245, Element.WIND, Size.MEDIUM, 240, 160, (("crimson_vial", 0.025), ("wool_muffler", 0.004))),
        MobTemplate("cinderhound", "Cinderhound", 135, 9200, 340, 35, 355, 330, Element.FIRE, Size.MEDIUM, 1800, 1200, (("cinder_core", 0.035), ("flamebrand", 0.003), ("cinderhound_card", 0.0015))),
        MobTemplate("magma_golem", "Magma Golem", 165, 16500, 460, 58, 370, 310, Element.FIRE, Size.LARGE, 3100, 2100, (("cinder_core", 0.040), ("amber_draught", 0.020), ("frostward_card", 0.001))),
        MobTemplate("abyssal_knight", "Abyssal Knight", 225, 38000, 720, 65, 455, 420, Element.SHADOW, Size.LARGE, 8500, 5500, (("abyssal_shard", 0.035), ("templar_mail", 0.0025), ("abyssal_knight_card", 0.0012))),
        MobTemplate("dreadlord_mvp", "Dreadlord", 255, 185000, 1180, 75, 505, 465, Element.SHADOW, Size.LARGE, 65000, 40000, (("dreadlord_crown", 0.025), ("abyssal_knight_card", 0.010)), is_mvp=True, respawn_ticks=600),
    )
}


@dataclass(frozen=True)
class ServiceNpc:
    npc_id: str
    name: str
    role: str  # "warper", "healer", "dealer", "refiner", "arena"
    pos: Coord


@dataclass(frozen=True)
class Portal:
    pos: Coord
    to_map: str
    dest_pos: Coord


@dataclass
class MobInstance:
    instance_id: str
    template: MobTemplate
    pos: Coord
    hp: int
    alive: bool = True
    respawn_at_tick: int = 0
    engaged_by: Set[str] = field(default_factory=set)

    def health_band(self) -> str:
        ratio = self.hp / max(1, self.template.max_hp)
        return "healthy" if ratio > 0.65 else "wounded" if ratio > 0.25 else "critical"


@dataclass(frozen=True)
class VisibleMob:
    instance_id: str
    mob_id: str
    pos: Coord
    health_band: str
    engaged_others: bool


@dataclass
class GroundDrop:
    drop_id: str
    item_id: str
    qty: int
    pos: Coord
    owner_char_id: str
    unlock_tick: int


@dataclass
class VendorListing:
    stack_uid: str
    item_id: str
    qty: int
    unit_price: int
    refine: int = 0
    is_joke: bool = False
    is_typo: bool = False


@dataclass
class VendorStall:
    char_id: str
    person_id: str
    map_id: str
    pos: Coord
    title: str
    listings: List[VendorListing] = field(default_factory=list)
    opened_day: int = 0


@dataclass(frozen=True)
class ScreenSnapshot:
    tick: int
    map_id: str
    self_pos: Coord
    visible_cells: Tuple[Coord, ...]
    mobs: Tuple[VisibleMob, ...]
    drops: Tuple[GroundDrop, ...]
    stalls: Tuple[VendorStall, ...]
    other_chars: Tuple[Tuple[str, Coord, str, bool], ...]  # (char_id, pos, activity, sitting)


def _bresenham(a: Coord, b: Coord) -> List[Coord]:
    x0, y0, x1, y1 = a[0], a[1], b[0], b[1]
    pts: List[Coord] = []
    dx, dy = abs(x1 - x0), -abs(y1 - y0)
    sx, sy = (1 if x0 < x1 else -1), (1 if y0 < y1 else -1)
    err = dx + dy
    while True:
        pts.append((x0, y0))
        if x0 == x1 and y0 == y1:
            break
        e2 = 2 * err
        if e2 >= dy:
            err += dy
            x0 += sx
        if e2 <= dx:
            err += dx
            y0 += sy
    return pts


class GameMap:
    """2D server map with walls (#), floors (.), services (S), vending lanes (V), and portals (W)."""

    def __init__(
        self,
        map_id: str,
        rows: Sequence[str],
        spawns: Sequence[Tuple[str, int]] = (),
        npcs: Sequence[ServiceNpc] = (),
        portals: Sequence[Portal] = (),
        arrival_cell: Optional[Coord] = None,
        noteleport: bool = False,
        pvp_enabled: bool = False,
    ) -> None:
        self.map_id = map_id
        self.height = len(rows)
        self.width = len(rows[0])
        self.grid: List[str] = list(rows)
        self.spawn_specs: List[Tuple[str, int]] = list(spawns)
        self.npcs: Dict[str, ServiceNpc] = {n.npc_id: n for n in npcs}
        self.portals: Dict[Coord, Portal] = {p.pos: p for p in portals}
        self.noteleport = noteleport
        self.pvp_enabled = pvp_enabled
        self.mobs: Dict[str, MobInstance] = {}
        self.drops: Dict[str, GroundDrop] = {}
        self.service_cells: List[Coord] = [n.pos for n in npcs]
        self.vending_cells: List[Coord] = []
        self.floor_cells: List[Coord] = []
        for y, row in enumerate(rows):
            for x, ch in enumerate(row):
                if ch != "#":
                    self.floor_cells.append((x, y))
                if ch == "S" and (x, y) not in self.service_cells:
                    self.service_cells.append((x, y))
                elif ch == "V":
                    self.vending_cells.append((x, y))
        self.arrival_cell: Coord = arrival_cell or (self.width // 2, self.height // 2)

    def in_bounds(self, c: Coord) -> bool:
        return 0 <= c[0] < self.width and 0 <= c[1] < self.height

    def glyph_at(self, c: Coord) -> str:
        if not self.in_bounds(c):
            return "#"
        return self.grid[c[1]][c[0]]

    def is_walkable(self, c: Coord) -> bool:
        return self.in_bounds(c) and self.glyph_at(c) != "#" and c not in self.service_cells

    def next_step_towards(self, start: Coord, goal: Coord, max_visit: int = 1600) -> Coord:
        """Bounded BFS step around building walls toward `goal`."""
        if start == goal:
            return start
        # Direct diagonal/cardinal step fast-path when unobstructed.
        dx = 0 if goal[0] == start[0] else (1 if goal[0] > start[0] else -1)
        dy = 0 if goal[1] == start[1] else (1 if goal[1] > start[1] else -1)
        direct = (start[0] + dx, start[1] + dy)
        if self.is_walkable(direct) and abs(goal[0] - start[0]) + abs(goal[1] - start[1]) <= 6:
            return direct

        q: deque[Coord] = deque([start])
        first_step: Dict[Coord, Coord] = {start: start}
        visited = 0
        while q and visited < max_visit:
            cur = q.popleft()
            visited += 1
            if cur == goal or (not self.is_walkable(goal) and abs(cur[0] - goal[0]) <= 1 and abs(cur[1] - goal[1]) <= 1):
                return first_step[cur]
            for ox, oy in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)):
                nxt = (cur[0] + ox, cur[1] + oy)
                if nxt not in first_step and self.is_walkable(nxt):
                    first_step[nxt] = nxt if cur == start else first_step[cur]
                    q.append(nxt)
        for cand in (direct, (start[0] + dx, start[1]), (start[0], start[1] + dy)):
            if cand != start and self.is_walkable(cand):
                return cand
        return start

    def populate_spawns(self, rng: random.Random) -> None:
        seq = 0
        for mob_id, count in self.spawn_specs:
            tmpl = MOB_TEMPLATES[mob_id]
            for _ in range(count):
                seq += 1
                pos = rng.choice(self.floor_cells)
                iid = f"{self.map_id}_{mob_id}_{seq}"
                self.mobs[iid] = MobInstance(iid, tmpl, pos, tmpl.max_hp)

    def visible_from(self, origin: Coord, radius: int = 11) -> Set[Coord]:
        vis: Set[Coord] = {origin}
        r2 = radius * radius
        for dy in range(-radius, radius + 1):
            for dx in range(-radius, radius + 1):
                if dx * dx + dy * dy > r2:
                    continue
                cand = (origin[0] + dx, origin[1] + dy)
                if not self.in_bounds(cand):
                    continue
                ray = _bresenham(origin, cand)
                if not any(self.glyph_at(mid) == "#" for mid in ray[1:-1]):
                    vis.add(cand)
        return vis

    def tick_respawns(self, current_tick: int, rng: random.Random) -> None:
        for mob in self.mobs.values():
            if not mob.alive and current_tick >= mob.respawn_at_tick:
                mob.pos = rng.choice(self.floor_cells)
                mob.hp = mob.template.max_hp
                mob.alive = True
                mob.engaged_by.clear()


def _make_canvas(w: int, h: int) -> List[List[str]]:
    canvas = [["." for _ in range(w)] for _ in range(h)]
    for x in range(w):
        canvas[0][x] = "#"
        canvas[h - 1][x] = "#"
    for y in range(h):
        canvas[y][0] = "#"
        canvas[y][w - 1] = "#"
    return canvas


def _rect_wall(canvas: List[List[str]], x0: int, y0: int, x1: int, y1: int) -> None:
    for y in range(y0, y1 + 1):
        for x in range(x0, x1 + 1):
            canvas[y][x] = "#"


def build_default_maps(rng: random.Random) -> Dict[str, GameMap]:
    # 1. Haven (72x44 capital): central plaza + fountain arrival pad (36, 22), city blocks,
    #    named service NPCs around the square, 2-lane Vending Street south boulevard, and gates.
    hw, hh = 72, 44
    haven_c = _make_canvas(hw, hh)
    for bx0, by0, bx1, by1 in (
        (6, 5, 22, 13), (49, 5, 65, 13),
        (6, 17, 18, 26), (53, 17, 65, 26),
        (6, 33, 20, 39), (51, 33, 65, 39),
        (34, 20, 38, 20),  # ornamental fountain rim north of arrival pad
    ):
        _rect_wall(haven_c, bx0, by0, bx1, by1)
    for x in range(22, 50):
        haven_c[29][x] = "V"
        haven_c[32][x] = "V"
    haven_npcs = (
        ServiceNpc("warper", "Gatekeeper Lyra", "warper", (36, 18)),
        ServiceNpc("healer", "Sister Maren", "healer", (31, 19)),
        ServiceNpc("dealer", "Provisioner Bram", "dealer", (41, 19)),
        ServiceNpc("refiner", "Master Smith Orin", "refiner", (26, 22)),
        ServiceNpc("arena_keeper", "Marshal Kael", "arena", (46, 22)),
    )
    for npc in haven_npcs:
        haven_c[npc.pos[1]][npc.pos[0]] = "S"
    haven_portals = (
        Portal((36, 2), "sunmeadow", (24, 30)),
        Portal((69, 22), "cinder_cavern", (3, 17)),
        Portal((2, 22), "abyssal_keep", (48, 18)),
        Portal((46, 23), "pvp_arena", (18, 12)),
    )
    for p in haven_portals:
        haven_c[p.pos[1]][p.pos[0]] = "W"

    # 2. Sunmeadow (48x34 starter field)
    mw, mh = 48, 34
    meadow_c = _make_canvas(mw, mh)
    for bx0, by0, bx1, by1 in ((10, 8, 15, 12), (30, 10, 36, 15), (18, 21, 24, 24)):
        _rect_wall(meadow_c, bx0, by0, bx1, by1)
    meadow_portals = (
        Portal((24, 32), "haven", (36, 4)),
        Portal((45, 17), "cinder_cavern", (3, 17)),
    )
    for p in meadow_portals:
        meadow_c[p.pos[1]][p.pos[0]] = "W"

    # 3. Cinder Cavern (50x34 mid/high fire dungeon)
    cw, ch = 50, 34
    cinder_c = _make_canvas(cw, ch)
    for bx0, by0, bx1, by1 in ((12, 6, 16, 22), (28, 11, 33, 27), (39, 6, 43, 14)):
        _rect_wall(cinder_c, bx0, by0, bx1, by1)
    cinder_portals = (
        Portal((2, 17), "haven", (67, 22)),
        Portal((47, 17), "abyssal_keep", (3, 18)),
    )
    for p in cinder_portals:
        cinder_c[p.pos[1]][p.pos[0]] = "W"

    # 4. Abyssal Keep (52x36 capped card/MVP hotspot)
    aw, ah = 52, 36
    abyss_c = _make_canvas(aw, ah)
    for bx0, by0, bx1, by1 in ((14, 8, 20, 14), (31, 8, 37, 14), (14, 21, 20, 27), (31, 21, 37, 27)):
        _rect_wall(abyss_c, bx0, by0, bx1, by1)
    abyss_portals = (Portal((49, 18), "haven", (4, 22)),)
    for p in abyss_portals:
        abyss_c[p.pos[1]][p.pos[0]] = "W"

    # 5. PvP Arena (36x24 noteleport combat room entered from middle of town)
    pw, ph = 36, 24
    pvp_c = _make_canvas(pw, ph)
    for bx0, by0, bx1, by1 in ((9, 6, 12, 9), (23, 6, 26, 9), (9, 14, 12, 17), (23, 14, 26, 17)):
        _rect_wall(pvp_c, bx0, by0, bx1, by1)
    pvp_portals = (Portal((18, 2), "haven", (36, 22)),)
    for p in pvp_portals:
        pvp_c[p.pos[1]][p.pos[0]] = "W"

    maps = {
        "haven": GameMap(
            "haven", ["".join(r) for r in haven_c], npcs=haven_npcs, portals=haven_portals, arrival_cell=(36, 22)
        ),
        "sunmeadow": GameMap(
            "sunmeadow", ["".join(r) for r in meadow_c], [("sproutling", 18), ("sun_beetle", 12)], portals=meadow_portals, arrival_cell=(24, 30)
        ),
        "cinder_cavern": GameMap(
            "cinder_cavern", ["".join(r) for r in cinder_c], [("cinderhound", 16), ("magma_golem", 10)], portals=cinder_portals, arrival_cell=(4, 17)
        ),
        "abyssal_keep": GameMap(
            "abyssal_keep", ["".join(r) for r in abyss_c], [("abyssal_knight", 18), ("dreadlord_mvp", 1)], portals=abyss_portals, arrival_cell=(47, 18)
        ),
        "pvp_arena": GameMap(
            "pvp_arena", ["".join(r) for r in pvp_c], portals=pvp_portals, arrival_cell=(18, 12), noteleport=True, pvp_enabled=True
        ),
    }
    for gm in maps.values():
        gm.populate_spawns(rng)
    return maps
