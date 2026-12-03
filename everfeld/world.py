"""2D zone maps, terrain costs, line-of-sight, A* pathfinding, spawns, resource nodes, and screen vision."""

from __future__ import annotations

import heapq
import random
from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple

from everfeld.crafting import RESOURCE_NODE_TEMPLATES, ResourceNodeTemplate
from everfeld.stats import CreatureSize, Element, StatusEffect

Coord = Tuple[int, int]


class TerrainType(str, Enum):
    ROAD = "road"
    GRASS = "grass"
    STONE = "stone"
    MUD = "mud"
    SHALLOW_WATER = "shallow_water"
    HAZARD = "hazard"
    WALL = "wall"


TERRAIN_MOVE_COST: Dict[TerrainType, float] = {
    TerrainType.ROAD: 0.80,
    TerrainType.STONE: 1.00,
    TerrainType.GRASS: 1.00,
    TerrainType.MUD: 1.45,
    TerrainType.SHALLOW_WATER: 1.65,
    TerrainType.HAZARD: 1.80,
    TerrainType.WALL: 999999.0,
}


class MobBehavior(str, Enum):
    PASSIVE = "passive"
    TERRITORIAL = "territorial"
    PACK_ASSIST = "pack_assist"
    RANGED_KITE = "ranged_kite"
    WORLD_BOSS = "world_boss"


@dataclass(frozen=True)
class MobTemplate:
    mob_id: str
    name: str
    level: int
    max_hp: int
    attack_power: int
    spell_power: int
    armor: int
    magic_resist: int
    accuracy: int
    evasion: int
    element: Element
    size: CreatureSize
    behavior: MobBehavior
    attack_range: int
    base_xp: int
    mastery_xp: int
    gold_bounty: int
    drops: Tuple[Tuple[str, float], ...]
    inflicts_status: Optional[StatusEffect] = None
    status_chance: float = 0.0
    is_world_boss: bool = False
    respawn_ticks: int = 35


MOB_TEMPLATES: Dict[str, MobTemplate] = {
    m.mob_id: m
    for m in (
        MobTemplate(
            "meadow_sprite",
            "Meadow Sprite",
            6,
            240,
            24,
            12,
            6,
            8,
            175,
            162,
            Element.EARTH,
            CreatureSize.SMALL,
            MobBehavior.PASSIVE,
            1,
            38,
            22,
            14,
            (("meadow_pollen", 0.08), ("crimson_vial", 0.03), ("sunleaf_herb", 0.05)),
        ),
        MobTemplate(
            "sun_stag",
            "Sunhorn Stag",
            14,
            640,
            52,
            10,
            14,
            10,
            196,
            182,
            Element.PHYSICAL,
            CreatureSize.MEDIUM,
            MobBehavior.PASSIVE,
            1,
            95,
            55,
            28,
            (("wild_venison", 0.12), ("thick_leather", 0.05), ("vigor_rune", 0.004)),
        ),
        MobTemplate(
            "timber_prowler",
            "Timber Prowler",
            24,
            1420,
            96,
            18,
            22,
            16,
            218,
            208,
            Element.PHYSICAL,
            CreatureSize.MEDIUM,
            MobBehavior.PACK_ASSIST,
            1,
            210,
            125,
            46,
            (("timber_fang", 0.09), ("thick_leather", 0.06), ("precision_rune", 0.005)),
            inflicts_status=StatusEffect.BLEED,
            status_chance=0.22,
        ),
        MobTemplate(
            "briar_shaman",
            "Briar Thornweaver",
            28,
            1280,
            48,
            115,
            18,
            32,
            226,
            204,
            Element.EARTH,
            CreatureSize.MEDIUM,
            MobBehavior.RANGED_KITE,
            5,
            260,
            165,
            55,
            (("moonpetal", 0.08), ("azure_tonic", 0.04), ("blank_runestone", 0.03)),
            inflicts_status=StatusEffect.POISON,
            status_chance=0.26,
        ),
        MobTemplate(
            "cinder_stalker",
            "Cinder Stalker",
            44,
            4200,
            185,
            95,
            42,
            36,
            268,
            248,
            Element.FIRE,
            CreatureSize.MEDIUM,
            MobBehavior.TERRITORIAL,
            1,
            680,
            420,
            115,
            (("cinder_core", 0.06), ("obsidian_flux", 0.04), ("flamebrand_greatsword", 0.003), ("mindfire_rune", 0.004)),
            inflicts_status=StatusEffect.BURN,
            status_chance=0.28,
        ),
        MobTemplate(
            "magma_colossus",
            "Magma Colossus",
            52,
            7800,
            245,
            110,
            74,
            48,
            280,
            232,
            Element.FIRE,
            CreatureSize.LARGE,
            MobBehavior.TERRITORIAL,
            2,
            1150,
            710,
            168,
            (("cinder_core", 0.08), ("iron_ore", 0.09), ("amber_draught", 0.04), ("ember_crystal", 0.015)),
            inflicts_status=StatusEffect.STUN,
            status_chance=0.20,
        ),
        MobTemplate(
            "rime_wyvern",
            "Rime Wyvern",
            60,
            9600,
            265,
            240,
            62,
            68,
            304,
            276,
            Element.FROST,
            CreatureSize.LARGE,
            MobBehavior.RANGED_KITE,
            4,
            1620,
            980,
            210,
            (("glacier_shard", 0.07), ("frostbloom", 0.06), ("frostweave_mantle", 0.004), ("frostward_rune", 0.005)),
            inflicts_status=StatusEffect.CHILL,
            status_chance=0.32,
        ),
        MobTemplate(
            "crypt_revenant",
            "Crypt Revenant",
            68,
            12400,
            310,
            220,
            72,
            76,
            322,
            290,
            Element.SHADOW,
            CreatureSize.MEDIUM,
            MobBehavior.PACK_ASSIST,
            1,
            2250,
            1350,
            260,
            (("crypt_sigil", 0.07), ("starlight_infusion", 0.04), ("nightfall_stiletto", 0.003)),
            inflicts_status=StatusEffect.HEX,
            status_chance=0.24,
        ),
        MobTemplate(
            "abyssal_warden",
            "Abyssal Warden",
            82,
            21500,
            420,
            310,
            96,
            88,
            358,
            324,
            Element.SHADOW,
            CreatureSize.LARGE,
            MobBehavior.TERRITORIAL,
            2,
            4200,
            2600,
            410,
            (("abyssal_essence", 0.055), ("sentinel_platemail", 0.0025), ("abyssal_edge_rune", 0.004)),
            inflicts_status=StatusEffect.SILENCE,
            status_chance=0.25,
        ),
        MobTemplate(
            "sovereign_world_boss",
            "Sovereign Malakor",
            98,
            145000,
            690,
            620,
            128,
            124,
            415,
            368,
            Element.SHADOW,
            CreatureSize.LARGE,
            MobBehavior.WORLD_BOSS,
            3,
            32000,
            19500,
            2800,
            (("dreadlord_crown", 0.06), ("abyssal_edge_rune", 0.03), ("forgefather_greataxe", 0.025)),
            inflicts_status=StatusEffect.STUN,
            status_chance=0.35,
            is_world_boss=True,
            respawn_ticks=540,
        ),
    )
}


@dataclass(frozen=True)
class ServiceNpc:
    npc_id: str
    name: str
    role: str  # "waystone", "healer", "merchant", "blacksmith", "banker", "quartermaster", "trainer"
    pos: Coord
    station_provided: str = "none"


@dataclass(frozen=True)
class PortalLink:
    src_pos: Coord
    dst_map: str
    dst_pos: Coord
    toll_gold: int = 0


@dataclass
class MobInstance:
    instance_id: int
    template: MobTemplate
    pos: Coord
    home_pos: Coord
    hp: int
    alive: bool = True
    respawn_at_tick: int = 0
    target_char_id: Optional[str] = None
    threat_by_char: Dict[str, float] = field(default_factory=dict)
    active_statuses: Dict[StatusEffect, Tuple[int, str]] = field(default_factory=dict)  # effect -> (expire_tick, source_char)
    diminishing_counts: Dict[StatusEffect, int] = field(default_factory=dict)
    next_attack_tick: int = 0
    enraged_phase: int = 0


@dataclass
class GroundLoot:
    loot_id: int
    item_id: str
    qty: int
    pos: Coord
    owner_char_id: Optional[str]
    owner_unlock_tick: int
    expire_tick: int


@dataclass
class ResourceNodeInstance:
    node_id: int
    template: ResourceNodeTemplate
    pos: Coord
    charges_remaining: int
    respawn_at_tick: int = 0

    def is_available(self, tick: int) -> bool:
        return self.charges_remaining > 0 and tick >= self.respawn_at_tick


@dataclass
class StallListing:
    item_id: str
    qty: int
    unit_price: int
    reference_worth: int
    is_joke: bool = False
    is_typo: bool = False


@dataclass
class MarketStall:
    char_id: str
    owner_name: str
    title: str
    map_id: str
    pos: Coord
    listings: List[StallListing] = field(default_factory=list)
    opened_tick: int = 0


@dataclass(frozen=True)
class VisibleMob:
    instance_id: int
    mob_id: str
    name: str
    level: int
    pos: Coord
    hp_ratio_band: str  # "healthy", "wounded", "critical" — no exact hidden HP number!
    is_world_boss: bool


@dataclass(frozen=True)
class VisiblePlayer:
    char_id: str
    name: str
    char_class: str
    pos: Coord
    activity: str


@dataclass(frozen=True)
class ScreenSnapshot:
    """Epistemic viewport of a resident: strictly line-of-sight bounded within `radius` tiles."""

    tick: int
    map_id: str
    observer_pos: Coord
    radius: int
    visible_mobs: Tuple[VisibleMob, ...]
    visible_players: Tuple[VisiblePlayer, ...]
    visible_loot: Tuple[GroundLoot, ...]
    visible_nodes: Tuple[Tuple[int, str, Coord], ...]
    visible_stalls: Tuple[MarketStall, ...]
    nearby_npcs: Tuple[ServiceNpc, ...]


def hp_ratio_to_band(hp: int, max_hp: int) -> str:
    ratio = float(hp) / float(max(1, max_hp))
    if ratio >= 0.65:
        return "healthy"
    if ratio >= 0.25:
        return "wounded"
    return "critical"


class GameMap:
    """2D tile map with terrain costs, wall occlusion, portals, NPCs, spawns, nodes, and loot."""

    def __init__(
        self,
        map_id: str,
        name: str,
        width: int,
        height: int,
        recommended_level: int = 1,
        is_safe_zone: bool = False,
        default_terrain: TerrainType = TerrainType.GRASS,
    ) -> None:
        self.map_id = map_id
        self.name = name
        self.width = int(width)
        self.height = int(height)
        self.recommended_level = int(recommended_level)
        self.is_safe_zone = bool(is_safe_zone)

        self.terrain: List[List[TerrainType]] = [
            [default_terrain for _ in range(self.width)] for _ in range(self.height)
        ]
        # Border walls
        for x in range(self.width):
            self.terrain[0][x] = TerrainType.WALL
            self.terrain[self.height - 1][x] = TerrainType.WALL
        for y in range(self.height):
            self.terrain[y][0] = TerrainType.WALL
            self.terrain[y][self.width - 1] = TerrainType.WALL

        self.spawn_point: Coord = (self.width // 2, self.height // 2)
        self.market_row_cells: List[Coord] = []
        self.npcs: List[ServiceNpc] = []
        self.service_cells: Set[Coord] = set()
        self.portals: Dict[Coord, PortalLink] = {}
        self.mobs: Dict[int, MobInstance] = {}
        self.resource_nodes: Dict[int, ResourceNodeInstance] = {}
        self.ground_loot: Dict[int, GroundLoot] = {}
        self._next_loot_id: int = 1

    def in_bounds(self, pos: Coord) -> bool:
        x, y = pos
        return 0 <= x < self.width and 0 <= y < self.height

    def terrain_at(self, pos: Coord) -> TerrainType:
        if not self.in_bounds(pos):
            return TerrainType.WALL
        return self.terrain[pos[1]][pos[0]]

    def is_walkable(self, pos: Coord) -> bool:
        return self.in_bounds(pos) and self.terrain[pos[1]][pos[0]] != TerrainType.WALL

    def paint_rect(self, x0: int, y0: int, x1: int, y1: int, terrain: TerrainType) -> None:
        for y in range(max(1, y0), min(self.height - 1, y1 + 1)):
            for x in range(max(1, x0), min(self.width - 1, x1 + 1)):
                self.terrain[y][x] = terrain

    def add_wall_line(self, start: Coord, end: Coord, gap_at: Optional[Coord] = None) -> None:
        for cell in bresenham_line(start, end):
            if self.in_bounds(cell) and cell != gap_at and cell != self.spawn_point:
                self.terrain[cell[1]][cell[0]] = TerrainType.WALL

    def add_npc(self, npc: ServiceNpc) -> None:
        self.terrain[npc.pos[1]][npc.pos[0]] = TerrainType.STONE
        self.npcs.append(npc)
        self.service_cells.add(npc.pos)

    def add_portal(self, portal: PortalLink) -> None:
        self.terrain[portal.src_pos[1]][portal.src_pos[0]] = TerrainType.ROAD
        self.portals[portal.src_pos] = portal

    def random_walkable_cell(self, rng: random.Random, margin: int = 3) -> Coord:
        for _ in range(120):
            x = rng.randint(margin, max(margin, self.width - 1 - margin))
            y = rng.randint(margin, max(margin, self.height - 1 - margin))
            if self.is_walkable((x, y)) and (x, y) not in self.portals and (x, y) not in self.service_cells:
                return (x, y)
        return self.spawn_point

    def has_line_of_sight(self, src: Coord, dst: Coord) -> bool:
        """True if no `WALL` tile blocks the Bresenham ray between `src` and `dst`."""
        for cell in bresenham_line(src, dst)[1:-1]:
            if not self.is_walkable(cell):
                return False
        return True

    def drop_loot(
        self,
        item_id: str,
        qty: int,
        pos: Coord,
        owner_char_id: Optional[str],
        current_tick: int,
        owner_lock_ticks: int = 80,
        ttl_ticks: int = 450,
    ) -> GroundLoot:
        lid = self._next_loot_id
        self._next_loot_id += 1
        entry = GroundLoot(
            loot_id=lid,
            item_id=item_id,
            qty=int(qty),
            pos=pos,
            owner_char_id=owner_char_id,
            owner_unlock_tick=current_tick + owner_lock_ticks,
            expire_tick=current_tick + ttl_ticks,
        )
        self.ground_loot[lid] = entry
        return entry

    def step_environment_tick(self, current_tick: int, rng: random.Random) -> None:
        """Respawn defeated monsters, replenish resource nodes, and expire stale ground loot."""
        for mob in self.mobs.values():
            if not mob.alive and current_tick >= mob.respawn_at_tick:
                mob.pos = self.random_walkable_cell(rng)
                mob.home_pos = mob.pos
                mob.hp = mob.template.max_hp
                mob.alive = True
                mob.target_char_id = None
                mob.threat_by_char.clear()
                mob.active_statuses.clear()
                mob.diminishing_counts.clear()
                mob.enraged_phase = 0

        for node in self.resource_nodes.values():
            if node.charges_remaining <= 0 and current_tick >= node.respawn_at_tick:
                node.charges_remaining = node.template.max_charges

        expired_ids = [lid for lid, g in self.ground_loot.items() if current_tick >= g.expire_tick]
        for lid in expired_ids:
            self.ground_loot.pop(lid, None)

    def find_path(self, start: Coord, goal: Coord, max_expansions: int = 320) -> List[Coord]:
        """Terrain-weighted A* pathfinder returning next steps `[step1, ..., goal]` (excluding `start`)."""
        if start == goal:
            return []
        if not self.is_walkable(goal):
            # Pick nearest walkable neighbor around goal
            neighbors = [
                (goal[0] + dx, goal[1] + dy)
                for dx, dy in ((0, 1), (0, -1), (1, 0), (-1, 0), (1, 1), (-1, -1), (1, -1), (-1, 1))
                if self.is_walkable((goal[0] + dx, goal[1] + dy))
            ]
            if not neighbors:
                return []
            goal = min(neighbors, key=lambda c: abs(c[0] - start[0]) + abs(c[1] - start[1]))
            if start == goal:
                return []

        open_heap: List[Tuple[float, int, Coord]] = []
        counter = 0
        heapq.heappush(open_heap, (0.0, counter, start))
        came_from: Dict[Coord, Coord] = {}
        g_score: Dict[Coord, float] = {start: 0.0}
        expansions = 0
        best_node = start
        best_h = float(abs(goal[0] - start[0]) + abs(goal[1] - start[1]))

        while open_heap and expansions < max_expansions:
            _, _, current = heapq.heappop(open_heap)
            if current == goal:
                best_node = goal
                break
            expansions += 1
            cx, cy = current
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nb = (cx + dx, cy + dy)
                if not self.is_walkable(nb):
                    continue
                step_cost = TERRAIN_MOVE_COST.get(self.terrain[nb[1]][nb[0]], 1.0)
                tentative = g_score[current] + step_cost
                if tentative < g_score.get(nb, 1e12):
                    came_from[nb] = current
                    g_score[nb] = tentative
                    h = float(abs(goal[0] - nb[0]) + abs(goal[1] - nb[1]))
                    if h < best_h:
                        best_h = h
                        best_node = nb
                    counter += 1
                    heapq.heappush(open_heap, (tentative + h, counter, nb))

        target_end = goal if goal in came_from else best_node
        if target_end == start:
            return []
        path: List[Coord] = []
        cur = target_end
        while cur != start:
            path.append(cur)
            cur = came_from[cur]
        path.reverse()
        return path

    def nearby_stations(self, pos: Coord, max_dist: int = 4) -> List[str]:
        out: List[str] = []
        for npc in self.npcs:
            if npc.station_provided != "none":
                if abs(npc.pos[0] - pos[0]) + abs(npc.pos[1] - pos[1]) <= max_dist:
                    out.append(npc.station_provided)
        return out

    def capture_screen(
        self,
        observer_char_id: str,
        observer_pos: Coord,
        current_tick: int,
        online_players: Sequence[VisiblePlayer] = (),
        active_stalls: Sequence[MarketStall] = (),
        radius: int = 13,
    ) -> ScreenSnapshot:
        """Build a line-of-sight bounded `ScreenSnapshot` from `observer_pos`."""
        ox, oy = observer_pos
        vis_mobs: List[VisibleMob] = []
        for mob in self.mobs.values():
            if not mob.alive:
                continue
            if max(abs(mob.pos[0] - ox), abs(mob.pos[1] - oy)) <= radius:
                if self.has_line_of_sight(observer_pos, mob.pos):
                    vis_mobs.append(
                        VisibleMob(
                            instance_id=mob.instance_id,
                            mob_id=mob.template.mob_id,
                            name=mob.template.name,
                            level=mob.template.level,
                            pos=mob.pos,
                            hp_ratio_band=hp_ratio_to_band(mob.hp, mob.template.max_hp),
                            is_world_boss=mob.template.is_world_boss,
                        )
                    )

        vis_players: List[VisiblePlayer] = []
        for vp in online_players:
            if vp.char_id == observer_char_id:
                continue
            if max(abs(vp.pos[0] - ox), abs(vp.pos[1] - oy)) <= radius:
                if self.has_line_of_sight(observer_pos, vp.pos):
                    vis_players.append(vp)

        vis_loot: List[GroundLoot] = []
        for gl in self.ground_loot.values():
            if current_tick < gl.expire_tick:
                if max(abs(gl.pos[0] - ox), abs(gl.pos[1] - oy)) <= radius:
                    if self.has_line_of_sight(observer_pos, gl.pos):
                        vis_loot.append(gl)

        vis_nodes: List[Tuple[int, str, Coord]] = []
        for nd in self.resource_nodes.values():
            if nd.is_available(current_tick):
                if max(abs(nd.pos[0] - ox), abs(nd.pos[1] - oy)) <= radius:
                    if self.has_line_of_sight(observer_pos, nd.pos):
                        vis_nodes.append((nd.node_id, nd.template.node_type, nd.pos))

        vis_stalls: List[MarketStall] = []
        for st in active_stalls:
            if st.map_id == self.map_id and max(abs(st.pos[0] - ox), abs(st.pos[1] - oy)) <= radius:
                if self.has_line_of_sight(observer_pos, st.pos):
                    vis_stalls.append(st)

        near_npcs: List[ServiceNpc] = [
            npc
            for npc in self.npcs
            if max(abs(npc.pos[0] - ox), abs(npc.pos[1] - oy)) <= radius
            and self.has_line_of_sight(observer_pos, npc.pos)
        ]

        return ScreenSnapshot(
            tick=current_tick,
            map_id=self.map_id,
            observer_pos=observer_pos,
            radius=radius,
            visible_mobs=tuple(vis_mobs),
            visible_players=tuple(vis_players),
            visible_loot=tuple(vis_loot),
            visible_nodes=tuple(vis_nodes),
            visible_stalls=tuple(vis_stalls),
            nearby_npcs=tuple(near_npcs),
        )

    def get_visible_mob_for_combat(self, instance_id: int, observer_pos: Coord, radius: int = 13) -> Optional[MobInstance]:
        mob = self.mobs.get(instance_id)
        if mob is None or not mob.alive:
            return None
        if max(abs(mob.pos[0] - observer_pos[0]), abs(mob.pos[1] - observer_pos[1])) > radius:
            return None
        if not self.has_line_of_sight(observer_pos, mob.pos):
            return None
        return mob

    def claim_ground_loot(
        self,
        loot_id: int,
        claimer_char_id: str,
        claimer_pos: Coord,
        current_tick: int,
    ) -> Optional[GroundLoot]:
        """Claim ground loot if within 2 tiles and either owned by claimer or unlocked."""
        entry = self.ground_loot.get(loot_id)
        if entry is None or current_tick >= entry.expire_tick:
            return None
        if max(abs(entry.pos[0] - claimer_pos[0]), abs(entry.pos[1] - claimer_pos[1])) > 2:
            return None
        if entry.owner_char_id is not None and entry.owner_char_id != claimer_char_id:
            if current_tick < entry.owner_unlock_tick:
                return None
        return self.ground_loot.pop(loot_id)

    def consume_resource_node_charge(
        self,
        node_id: int,
        harvester_pos: Coord,
        current_tick: int,
    ) -> Optional[ResourceNodeTemplate]:
        node = self.resource_nodes.get(node_id)
        if node is None or not node.is_available(current_tick):
            return None
        if max(abs(node.pos[0] - harvester_pos[0]), abs(node.pos[1] - harvester_pos[1])) > 2:
            return None
        node.charges_remaining -= 1
        if node.charges_remaining <= 0:
            node.respawn_at_tick = current_tick + node.template.respawn_ticks
        return node.template


def bresenham_line(start: Coord, end: Coord) -> List[Coord]:
    """Discrete grid ray from `start` to `end` inclusive."""
    x0, y0 = start
    x1, y1 = end
    points: List[Coord] = []
    dx = abs(x1 - x0)
    dy = -abs(y1 - y0)
    sx = 1 if x0 < x1 else -1
    sy = 1 if y0 < y1 else -1
    err = dx + dy
    while True:
        points.append((x0, y0))
        if x0 == x1 and y0 == y1:
            break
        e2 = 2 * err
        if e2 >= dy:
            err += dy
            x0 += sx
        if e2 <= dx:
            err += dx
            y0 += sy
    return points


def _populate_zone_mobs_and_nodes(
    gmap: GameMap,
    mob_counts: Sequence[Tuple[str, int]],
    node_counts: Sequence[Tuple[str, int]],
    rng: random.Random,
    next_mob_id_start: int,
    next_node_id_start: int,
) -> Tuple[int, int]:
    mid = next_mob_id_start
    for mob_id, cnt in mob_counts:
        tmpl = MOB_TEMPLATES[mob_id]
        for _ in range(cnt):
            pos = gmap.random_walkable_cell(rng)
            gmap.mobs[mid] = MobInstance(
                instance_id=mid,
                template=tmpl,
                pos=pos,
                home_pos=pos,
                hp=tmpl.max_hp,
            )
            mid += 1

    nid = next_node_id_start
    for node_type, cnt in node_counts:
        ntmpl = RESOURCE_NODE_TEMPLATES[node_type]
        for _ in range(cnt):
            pos = gmap.random_walkable_cell(rng)
            gmap.resource_nodes[nid] = ResourceNodeInstance(
                node_id=nid,
                template=ntmpl,
                pos=pos,
                charges_remaining=ntmpl.max_charges,
            )
            nid += 1

    return mid, nid


def build_default_maps(rng: random.Random) -> Dict[str, GameMap]:
    """Construct the 8 interconnected zones of Everfeld."""
    maps: Dict[str, GameMap] = {}
    mob_seq = 1
    node_seq = 1

    # 1. Haven (72x44 safe capital city)
    haven = GameMap("haven", "Haven Citadel", 72, 44, recommended_level=1, is_safe_zone=True, default_terrain=TerrainType.STONE)
    haven.spawn_point = (36, 22)
    haven.paint_rect(10, 18, 62, 25, TerrainType.ROAD)
    haven.paint_rect(33, 6, 39, 38, TerrainType.ROAD)
    # Market Row stall coordinates (spaced cleanly along north & south avenue)
    for mx in range(14, 58, 2):
        if mx not in (34, 36, 38):
            haven.market_row_cells.append((mx, 17))
            haven.market_row_cells.append((mx, 26))

    haven.add_npc(ServiceNpc("npc_waystone", "Waystone Keeper Elira", "waystone", (36, 19)))
    haven.add_npc(ServiceNpc("npc_healer", "Cleric Maren", "healer", (31, 21), station_provided="hearth"))
    haven.add_npc(ServiceNpc("npc_merchant", "Provisioner Orin", "merchant", (41, 21), station_provided="alchemy_table"))
    haven.add_npc(ServiceNpc("npc_smith", "Master Smith Torvak", "blacksmith", (26, 14), station_provided="forge"))
    haven.add_npc(ServiceNpc("npc_runes", "Runescribe Vael", "trainer", (46, 14), station_provided="rune_altar"))
    haven.add_npc(ServiceNpc("npc_banker", "Vaultkeeper Harlan", "banker", (36, 12)))
    haven.add_npc(ServiceNpc("npc_quartermaster", "Captain Bram", "quartermaster", (36, 29)))

    # 2. Sunmeadow (56x38 beginner hunting & herb plains)
    sunmeadow = GameMap("sunmeadow", "Sunmeadow Plains", 56, 38, recommended_level=6, default_terrain=TerrainType.GRASS)
    sunmeadow.spawn_point = (6, 19)
    sunmeadow.paint_rect(4, 18, 50, 20, TerrainType.ROAD)
    sunmeadow.add_wall_line((24, 6), (24, 16), gap_at=(24, 12))
    mob_seq, node_seq = _populate_zone_mobs_and_nodes(
        sunmeadow,
        (("meadow_sprite", 18), ("sun_stag", 12)),
        (("sunleaf_patch", 8), ("copper_vein", 6)),
        rng,
        mob_seq,
        node_seq,
    )

    # 3. Whisperwood (58x40 mid-low forest)
    whisperwood = GameMap("whisperwood", "Whisperwood Thicket", 58, 40, recommended_level=22, default_terrain=TerrainType.GRASS)
    whisperwood.spawn_point = (6, 20)
    whisperwood.paint_rect(18, 12, 34, 28, TerrainType.MUD)
    whisperwood.add_wall_line((28, 8), (28, 30), gap_at=(28, 20))
    mob_seq, node_seq = _populate_zone_mobs_and_nodes(
        whisperwood,
        (("timber_prowler", 16), ("briar_shaman", 12), ("sun_stag", 6)),
        (("moonpetal_grove", 7), ("sunleaf_patch", 5)),
        rng,
        mob_seq,
        node_seq,
    )

    # 4. Cinder Cavern (60x40 mid-tier volcanic mines)
    cinder = GameMap("cinder_cavern", "Cinder Cavern", 60, 40, recommended_level=45, default_terrain=TerrainType.STONE)
    cinder.spawn_point = (7, 20)
    cinder.paint_rect(22, 15, 38, 24, TerrainType.HAZARD)
    cinder.add_wall_line((20, 6), (20, 32), gap_at=(20, 19))
    cinder.add_wall_line((40, 8), (40, 34), gap_at=(40, 21))
    mob_seq, node_seq = _populate_zone_mobs_and_nodes(
        cinder,
        (("cinder_stalker", 16), ("magma_colossus", 11)),
        (("iron_seam", 8), ("mythril_outcrop", 4)),
        rng,
        mob_seq,
        node_seq,
    )

    # 5. Frostpeak Pass (58x38 upper-mid alpine pass)
    frostpeak = GameMap("frostpeak_pass", "Frostpeak Pass", 58, 38, recommended_level=58, default_terrain=TerrainType.STONE)
    frostpeak.spawn_point = (6, 19)
    frostpeak.paint_rect(16, 10, 42, 26, TerrainType.SHALLOW_WATER)
    frostpeak.add_wall_line((30, 5), (30, 32), gap_at=(30, 18))
    mob_seq, node_seq = _populate_zone_mobs_and_nodes(
        frostpeak,
        (("rime_wyvern", 15), ("magma_colossus", 5)),
        (("frostbloom_cluster", 7), ("mythril_outcrop", 5)),
        rng,
        mob_seq,
        node_seq,
    )

    # 6. Sunken Crypt (56x38 high-tier undead ruins)
    crypt = GameMap("sunken_crypt", "Sunken Crypt", 56, 38, recommended_level=68, default_terrain=TerrainType.STONE)
    crypt.spawn_point = (6, 19)
    crypt.add_wall_line((18, 6), (18, 32), gap_at=(18, 19))
    crypt.add_wall_line((36, 6), (36, 32), gap_at=(36, 19))
    mob_seq, node_seq = _populate_zone_mobs_and_nodes(
        crypt,
        (("crypt_revenant", 18), ("abyssal_warden", 6)),
        (("iron_seam", 4), ("moonpetal_grove", 4)),
        rng,
        mob_seq,
        node_seq,
    )

    # 7. Abyssal Keep (62x42 endgame fortress + World Boss)
    abyss = GameMap("abyssal_keep", "Abyssal Keep", 62, 42, recommended_level=84, default_terrain=TerrainType.STONE)
    abyss.spawn_point = (7, 21)
    abyss.add_wall_line((24, 6), (24, 36), gap_at=(24, 21))
    abyss.add_wall_line((44, 8), (44, 34), gap_at=(44, 21))
    mob_seq, node_seq = _populate_zone_mobs_and_nodes(
        abyss,
        (("abyssal_warden", 18), ("crypt_revenant", 8), ("sovereign_world_boss", 1)),
        (("mythril_outcrop", 6), ("frostbloom_cluster", 4)),
        rng,
        mob_seq,
        node_seq,
    )

    # 8. Training Grounds (38x28 sparring yard off Haven)
    grounds = GameMap("training_grounds", "Haven Sparring Grounds", 38, 28, recommended_level=30, is_safe_zone=False, default_terrain=TerrainType.STONE)
    grounds.spawn_point = (6, 14)
    grounds.paint_rect(10, 8, 28, 20, TerrainType.ROAD)

    # Wire two-way portals
    haven.add_portal(PortalLink((69, 22), "sunmeadow", (4, 19)))
    sunmeadow.add_portal(PortalLink((2, 19), "haven", (66, 22)))

    sunmeadow.add_portal(PortalLink((53, 19), "whisperwood", (4, 20)))
    whisperwood.add_portal(PortalLink((2, 20), "sunmeadow", (51, 19)))

    haven.add_portal(PortalLink((36, 3), "cinder_cavern", (7, 20), toll_gold=25))
    cinder.add_portal(PortalLink((3, 20), "haven", (36, 6)))

    cinder.add_portal(PortalLink((57, 20), "frostpeak_pass", (6, 19)))
    frostpeak.add_portal(PortalLink((3, 19), "cinder_cavern", (54, 20)))

    frostpeak.add_portal(PortalLink((55, 19), "sunken_crypt", (6, 19)))
    crypt.add_portal(PortalLink((3, 19), "frostpeak_pass", (52, 19)))

    crypt.add_portal(PortalLink((53, 19), "abyssal_keep", (7, 21)))
    abyss.add_portal(PortalLink((3, 21), "sunken_crypt", (50, 19)))

    haven.add_portal(PortalLink((4, 22), "training_grounds", (6, 14)))
    grounds.add_portal(PortalLink((2, 14), "haven", (7, 22)))

    for gm in (haven, sunmeadow, whisperwood, cinder, frostpeak, crypt, abyss, grounds):
        maps[gm.map_id] = gm

    return maps
