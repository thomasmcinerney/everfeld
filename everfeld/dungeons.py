"""Procedural instanced dungeons: room-corridor layouts, levers, traps, chests, and boss phases."""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List, Mapping, Optional, Sequence, Tuple

from everfeld.items import ITEM_CATALOG, Inventory
from everfeld.stats import CharacterClass, CreatureSize, Element, StatusEffect
from everfeld.world import (
    MOB_TEMPLATES,
    Coord,
    GameMap,
    MobBehavior,
    MobInstance,
    MobTemplate,
    TerrainType,
)


class DungeonTheme(str, Enum):
    EMBER_VAULT = "ember_vault"
    GLACIAL_SANCTUM = "glacial_sanctum"
    SUNKEN_CATACOMBS = "sunken_catacombs"
    ABYSSAL_SPIRE = "abyssal_spire"


class DungeonDifficulty(str, Enum):
    NORMAL = "normal"
    HEROIC = "heroic"
    MYTHIC = "mythic"


DIFFICULTY_SCALES: Dict[DungeonDifficulty, Tuple[float, float, float, float]] = {
    # (hp_mult, power_mult, reward_mult, chest_bonus_prob)
    DungeonDifficulty.NORMAL: (1.00, 1.00, 1.00, 0.00),
    DungeonDifficulty.HEROIC: (1.45, 1.25, 1.40, 0.12),
    DungeonDifficulty.MYTHIC: (2.10, 1.55, 2.00, 0.25),
}


class TrapType(str, Enum):
    DART_WALL = "dart_wall"
    FLAME_GRATE = "flame_grate"
    FROST_SIGIL = "frost_sigil"
    SHADOW_SNARE = "shadow_snare"


@dataclass(frozen=True)
class DungeonThemeSpec:
    theme: DungeonTheme
    name: str
    recommended_level: int
    guard_mob_ids: Tuple[str, ...]
    boss_template: MobTemplate
    trap_types: Tuple[TrapType, ...]
    chest_loot_table: Tuple[Tuple[str, float, int, int], ...]
    clear_gold_bounty: int
    clear_base_xp: int
    clear_mastery_xp: int


DUNGEON_SPECS: Dict[DungeonTheme, DungeonThemeSpec] = {
    spec.theme: spec
    for spec in (
        DungeonThemeSpec(
            theme=DungeonTheme.EMBER_VAULT,
            name="The Ember Vault",
            recommended_level=42,
            guard_mob_ids=("cinder_stalker", "magma_colossus"),
            boss_template=MobTemplate(
                mob_id="boss_pyrelord_kareth",
                name="Pyrelord Kareth",
                level=48,
                max_hp=19500,
                attack_power=265,
                spell_power=240,
                armor=68,
                magic_resist=58,
                accuracy=288,
                evasion=246,
                element=Element.FIRE,
                size=CreatureSize.LARGE,
                behavior=MobBehavior.TERRITORIAL,
                attack_range=2,
                base_xp=4800,
                mastery_xp=3000,
                gold_bounty=650,
                drops=(
                    ("flamebrand_greatsword", 0.18),
                    ("ember_crystal", 0.55),
                    ("cinder_core", 0.85),
                ),
                inflicts_status=StatusEffect.BURN,
                status_chance=0.35,
                respawn_ticks=999999,
            ),
            trap_types=(TrapType.FLAME_GRATE, TrapType.DART_WALL),
            chest_loot_table=(
                ("obsidian_flux", 0.80, 2, 4),
                ("ember_crystal", 0.35, 1, 2),
                ("amber_draught", 0.65, 2, 3),
                ("aegis_tower_shield", 0.12, 1, 1),
            ),
            clear_gold_bounty=520,
            clear_base_xp=3800,
            clear_mastery_xp=2200,
        ),
        DungeonThemeSpec(
            theme=DungeonTheme.GLACIAL_SANCTUM,
            name="Glacial Sanctum",
            recommended_level=58,
            guard_mob_ids=("rime_wyvern", "magma_colossus"),
            boss_template=MobTemplate(
                mob_id="boss_archon_velis",
                name="Frost Archon Velis",
                level=62,
                max_hp=32000,
                attack_power=310,
                spell_power=345,
                armor=78,
                magic_resist=88,
                accuracy=318,
                evasion=282,
                element=Element.FROST,
                size=CreatureSize.LARGE,
                behavior=MobBehavior.RANGED_KITE,
                attack_range=4,
                base_xp=8400,
                mastery_xp=5200,
                gold_bounty=980,
                drops=(
                    ("solstice_scepter", 0.16),
                    ("frostweave_mantle", 0.20),
                    ("frostward_rune", 0.22),
                    ("glacier_shard", 0.85),
                ),
                inflicts_status=StatusEffect.CHILL,
                status_chance=0.42,
                respawn_ticks=999999,
            ),
            trap_types=(TrapType.FROST_SIGIL, TrapType.DART_WALL),
            chest_loot_table=(
                ("glacier_shard", 0.75, 1, 3),
                ("starlight_infusion", 0.70, 2, 4),
                ("windseeker_recurved", 0.14, 1, 1),
                ("signet_of_focus", 0.15, 1, 1),
            ),
            clear_gold_bounty=840,
            clear_base_xp=6900,
            clear_mastery_xp=4200,
        ),
        DungeonThemeSpec(
            theme=DungeonTheme.SUNKEN_CATACOMBS,
            name="Sunken Catacombs",
            recommended_level=68,
            guard_mob_ids=("crypt_revenant", "briar_shaman"),
            boss_template=MobTemplate(
                mob_id="boss_high_lich_morvain",
                name="High Necrolord Morvain",
                level=72,
                max_hp=46000,
                attack_power=340,
                spell_power=410,
                armor=86,
                magic_resist=98,
                accuracy=342,
                evasion=304,
                element=Element.SHADOW,
                size=CreatureSize.MEDIUM,
                behavior=MobBehavior.TERRITORIAL,
                attack_range=3,
                base_xp=13200,
                mastery_xp=8100,
                gold_bounty=1420,
                drops=(
                    ("nightfall_stiletto", 0.18),
                    ("scholar_vestments", 0.20),
                    ("mindfire_rune", 0.26),
                    ("crypt_sigil", 0.90),
                ),
                inflicts_status=StatusEffect.HEX,
                status_chance=0.38,
                respawn_ticks=999999,
            ),
            trap_types=(TrapType.SHADOW_SNARE, TrapType.DART_WALL),
            chest_loot_table=(
                ("crypt_sigil", 0.80, 1, 3),
                ("sunspire_elixir", 0.55, 1, 3),
                ("blank_runestone", 0.75, 2, 4),
                ("mindfire_rune", 0.16, 1, 1),
            ),
            clear_gold_bounty=1180,
            clear_base_xp=10500,
            clear_mastery_xp=6500,
        ),
        DungeonThemeSpec(
            theme=DungeonTheme.ABYSSAL_SPIRE,
            name="The Abyssal Spire",
            recommended_level=82,
            guard_mob_ids=("abyssal_warden", "crypt_revenant"),
            boss_template=MobTemplate(
                mob_id="boss_dread_general_vorath",
                name="Dread General Vorath",
                level=88,
                max_hp=74000,
                attack_power=495,
                spell_power=440,
                armor=112,
                magic_resist=106,
                accuracy=382,
                evasion=338,
                element=Element.SHADOW,
                size=CreatureSize.LARGE,
                behavior=MobBehavior.TERRITORIAL,
                attack_range=2,
                base_xp=24000,
                mastery_xp=15000,
                gold_bounty=2250,
                drops=(
                    ("forgefather_greataxe", 0.15),
                    ("sentinel_platemail", 0.15),
                    ("abyssal_edge_rune", 0.22),
                    ("abyssal_essence", 0.90),
                ),
                inflicts_status=StatusEffect.SILENCE,
                status_chance=0.36,
                respawn_ticks=999999,
            ),
            trap_types=(TrapType.SHADOW_SNARE, TrapType.FLAME_GRATE),
            chest_loot_table=(
                ("abyssal_essence", 0.75, 1, 2),
                ("mythril_ore", 0.80, 2, 5),
                ("sunspire_elixir", 0.70, 2, 4),
                ("dreadlord_crown", 0.05, 1, 1),
            ),
            clear_gold_bounty=1950,
            clear_base_xp=19500,
            clear_mastery_xp=12200,
        ),
    )
}


@dataclass(frozen=True)
class DungeonRoom:
    room_id: int
    kind: str  # "entrance", "guard_room", "trap_hall", "shrine", "treasure_vault", "boss_chamber"
    x0: int
    y0: int
    x1: int
    y1: int

    @property
    def center(self) -> Coord:
        return ((self.x0 + self.x1) // 2, (self.y0 + self.y1) // 2)

    def contains(self, pos: Coord) -> bool:
        return self.x0 <= pos[0] <= self.x1 and self.y0 <= pos[1] <= self.y1


@dataclass
class DungeonTrap:
    trap_id: int
    trap_type: TrapType
    pos: Coord
    disarm_difficulty: int
    base_damage: int
    inflicts_status: Optional[StatusEffect]
    armed: bool = True
    triggered_count: int = 0


@dataclass
class DungeonChest:
    chest_id: int
    pos: Coord
    locked: bool
    loot_table: Tuple[Tuple[str, float, int, int], ...]
    opened: bool = False


@dataclass
class BossEncounterState:
    phase: int = 1
    summoned_wave_phase2: bool = False
    summoned_wave_phase3: bool = False
    ward_shield_until_tick: int = 0
    hazard_pulses: int = 0


def _scale_mob_template(base: MobTemplate, difficulty: DungeonDifficulty) -> MobTemplate:
    hp_m, pw_m, rw_m, _ = DIFFICULTY_SCALES[difficulty]
    if difficulty == DungeonDifficulty.NORMAL:
        return base
    return MobTemplate(
        mob_id=base.mob_id,
        name=f"{base.name} ({difficulty.value.title()})",
        level=min(100, base.level + (3 if difficulty == DungeonDifficulty.HEROIC else 6)),
        max_hp=max(50, int(round(base.max_hp * hp_m))),
        attack_power=max(10, int(round(base.attack_power * pw_m))),
        spell_power=max(10, int(round(base.spell_power * pw_m))),
        armor=int(round(base.armor * (1.0 + (pw_m - 1.0) * 0.5))),
        magic_resist=int(round(base.magic_resist * (1.0 + (pw_m - 1.0) * 0.5))),
        accuracy=base.accuracy + (14 if difficulty == DungeonDifficulty.HEROIC else 28),
        evasion=base.evasion + (10 if difficulty == DungeonDifficulty.HEROIC else 20),
        element=base.element,
        size=base.size,
        behavior=base.behavior,
        attack_range=base.attack_range,
        base_xp=int(round(base.base_xp * rw_m)),
        mastery_xp=int(round(base.mastery_xp * rw_m)),
        gold_bounty=int(round(base.gold_bounty * rw_m)),
        drops=base.drops,
        inflicts_status=base.inflicts_status,
        status_chance=min(0.75, base.status_chance + 0.06),
        is_world_boss=base.is_world_boss,
        respawn_ticks=999999,
    )


class DungeonInstance:
    """Self-contained procedural dungeon run with traps, lever-locked boss gate, chests, and boss phases."""

    def __init__(
        self,
        instance_uid: str,
        spec: DungeonThemeSpec,
        difficulty: DungeonDifficulty,
        seed: int,
        created_tick: int,
        party_char_ids: Sequence[str],
    ) -> None:
        self.instance_uid = instance_uid
        self.spec = spec
        self.difficulty = difficulty
        self.seed = int(seed)
        self.created_tick = int(created_tick)
        self.party_char_ids: List[str] = list(dict.fromkeys(party_char_ids))

        self.gmap = GameMap(
            map_id=f"dungeon:{instance_uid}",
            name=f"{spec.name} [{difficulty.value.title()}]",
            width=54,
            height=34,
            recommended_level=spec.recommended_level,
            is_safe_zone=False,
            default_terrain=TerrainType.WALL,
        )
        self.rooms: List[DungeonRoom] = []
        self.traps: Dict[int, DungeonTrap] = {}
        self.chests: Dict[int, DungeonChest] = {}
        self.shrine_pos: Optional[Coord] = None
        self.shrine_used: bool = False
        self.lever_pos: Coord = (10, 10)
        self.boss_gate_pos: Coord = (40, 17)
        self.gate_unlocked: bool = False
        self.boss_instance_id: int = -1
        self.boss_state = BossEncounterState()
        self.completed: bool = False
        self.completed_tick: Optional[int] = None
        self.deaths_in_run: int = 0

        self._build_layout()

    def _carve_corridor(self, a: Coord, b: Coord, terrain: TerrainType = TerrainType.STONE) -> None:
        ax, ay = a
        bx, by = b
        step_x = 1 if bx >= ax else -1
        for x in range(ax, bx + step_x, step_x):
            for dy in (-1, 0):
                cy = max(1, min(self.gmap.height - 2, ay + dy))
                self.gmap.terrain[cy][x] = terrain
        step_y = 1 if by >= ay else -1
        for y in range(ay, by + step_y, step_y):
            for dx in (-1, 0):
                cx = max(1, min(self.gmap.width - 2, bx + dx))
                self.gmap.terrain[y][cx] = terrain

    def _build_layout(self) -> None:
        rng = random.Random(self.seed)
        # 6 structured rooms arranged across 3 columns x 2 rows with slight jitter
        specs = [
            (0, "entrance", 3, 4, 11, 12),
            (1, "guard_room", 17, 3, 27, 12),
            (2, "trap_hall", 17, 19, 27, 29),
            (3, "shrine", 3, 19, 12, 28),
            (4, "treasure_vault", 31, 4, 40, 12),
            (5, "boss_chamber", 42, 11, 51, 24),
        ]
        for rid, kind, x0, y0, x1, y1 in specs:
            jx = rng.randint(-1, 1) if rid not in (0, 5) else 0
            jy = rng.randint(-1, 1) if rid not in (0, 5) else 0
            room = DungeonRoom(rid, kind, x0 + jx, y0 + jy, x1 + jx, y1 + jy)
            self.rooms.append(room)
            floor_t = TerrainType.HAZARD if (kind == "boss_chamber" and self.spec.theme == DungeonTheme.EMBER_VAULT) else TerrainType.STONE
            self.gmap.paint_rect(room.x0, room.y0, room.x1, room.y1, floor_t)

        # Connect rooms: entrance -> guard_room -> trap_hall -> shrine, guard_room -> treasure_vault -> boss_chamber
        edges = ((0, 1), (1, 2), (2, 3), (0, 3), (1, 4), (4, 5), (2, 5))
        for r_a, r_b in edges:
            self._carve_corridor(self.rooms[r_a].center, self.rooms[r_b].center)

        self.gmap.spawn_point = self.rooms[0].center
        self.shrine_pos = self.rooms[3].center
        self.lever_pos = self.rooms[2].center

        # Seal boss chamber entrance column (`x = boss_room.x0 - 1`) with WALL except single gate tile
        boss_room = self.rooms[5]
        gate_x = boss_room.x0 - 1
        gate_y = boss_room.center[1]
        for y in range(1, self.gmap.height - 1):
            self.gmap.terrain[y][gate_x] = TerrainType.WALL
        # Carve approach on both sides of gate_pos, keep gate tile WALL until lever is pulled
        self.boss_gate_pos = (gate_x, gate_y)
        self.gmap.terrain[gate_y][gate_x - 1] = TerrainType.ROAD
        self.gmap.terrain[gate_y][gate_x + 1] = TerrainType.ROAD
        self.gmap.terrain[gate_y][gate_x] = TerrainType.WALL

        # Populate guard mobs (non-respawning inside instance)
        mob_seq = 1
        for room_idx in (1, 2, 4):
            room = self.rooms[room_idx]
            pack_size = 2 + (1 if self.difficulty != DungeonDifficulty.NORMAL else 0)
            for _ in range(pack_size):
                base_tmpl = MOB_TEMPLATES[rng.choice(self.spec.guard_mob_ids)]
                scaled = _scale_mob_template(base_tmpl, self.difficulty)
                mx = rng.randint(room.x0 + 1, max(room.x0 + 1, room.x1 - 1))
                my = rng.randint(room.y0 + 1, max(room.y0 + 1, room.y1 - 1))
                self.gmap.mobs[mob_seq] = MobInstance(
                    instance_id=mob_seq,
                    template=scaled,
                    pos=(mx, my),
                    home_pos=(mx, my),
                    hp=scaled.max_hp,
                )
                mob_seq += 1

        # Populate boss in boss_chamber
        boss_scaled = _scale_mob_template(self.spec.boss_template, self.difficulty)
        bpos = boss_room.center
        self.boss_instance_id = mob_seq
        self.gmap.mobs[mob_seq] = MobInstance(
            instance_id=mob_seq,
            template=boss_scaled,
            pos=bpos,
            home_pos=bpos,
            hp=boss_scaled.max_hp,
        )

        # Populate traps in trap_hall and treasure_vault
        trap_status_map = {
            TrapType.DART_WALL: StatusEffect.POISON,
            TrapType.FLAME_GRATE: StatusEffect.BURN,
            TrapType.FROST_SIGIL: StatusEffect.CHILL,
            TrapType.SHADOW_SNARE: StatusEffect.SLOW,
        }
        tid = 1
        _, pw_m, _, _ = DIFFICULTY_SCALES[self.difficulty]
        for room_idx in (2, 4):
            room = self.rooms[room_idx]
            for _ in range(3):
                tt = rng.choice(self.spec.trap_types)
                tx = rng.randint(room.x0 + 1, max(room.x0 + 1, room.x1 - 1))
                ty = rng.randint(room.y0 + 1, max(room.y0 + 1, room.y1 - 1))
                if (tx, ty) == self.lever_pos:
                    continue
                dmg = int(round((75 + self.spec.recommended_level * 3.2) * pw_m))
                self.traps[tid] = DungeonTrap(
                    trap_id=tid,
                    trap_type=tt,
                    pos=(tx, ty),
                    disarm_difficulty=25 + self.spec.recommended_level // 2,
                    base_damage=dmg,
                    inflicts_status=trap_status_map[tt],
                )
                tid += 1

        # Populate 2 treasure chests (one unlocked in treasure_vault, one boss-locked in boss_chamber)
        self.chests[1] = DungeonChest(
            chest_id=1,
            pos=(self.rooms[4].center[0], self.rooms[4].center[1]),
            locked=False,
            loot_table=self.spec.chest_loot_table,
        )
        self.chests[2] = DungeonChest(
            chest_id=2,
            pos=(boss_room.x1 - 1, boss_room.center[1]),
            locked=True,
            loot_table=self.spec.chest_loot_table,
        )

    def pull_lever(self) -> bool:
        """Unlock the sealed gate leading into the boss chamber."""
        if self.gate_unlocked:
            return False
        self.gate_unlocked = True
        gx, gy = self.boss_gate_pos
        self.gmap.terrain[gy][gx] = TerrainType.ROAD
        return True

    def verify_connectivity(self) -> bool:
        """Confirm A* reachability from spawn -> lever and (once unlocked) spawn -> boss chamber."""
        path_to_lever = self.gmap.find_path(self.gmap.spawn_point, self.lever_pos, max_expansions=900)
        if not path_to_lever and self.gmap.spawn_point != self.lever_pos:
            return False
        was_unlocked = self.gate_unlocked
        gx, gy = self.boss_gate_pos
        if not was_unlocked:
            self.gmap.terrain[gy][gx] = TerrainType.ROAD
        boss_pos = self.rooms[5].center
        path_to_boss = self.gmap.find_path(self.gmap.spawn_point, boss_pos, max_expansions=1200)
        if not was_unlocked:
            self.gmap.terrain[gy][gx] = TerrainType.WALL
        return bool(path_to_boss)

    def attempt_disarm_trap(
        self,
        trap_id: int,
        char_class: CharacterClass,
        dexterity: int,
        agility: int,
        rng: random.Random,
    ) -> Tuple[bool, int]:
        """Attempt to disarm `trap_id`; returns `(disarmed, backfire_damage_if_failed)`."""
        trap = self.traps.get(trap_id)
        if trap is None or not trap.armed:
            return True, 0
        class_bonus = 28 if char_class == CharacterClass.ROGUE else (12 if char_class == CharacterClass.RANGER else 0)
        score = dexterity * 0.75 + agility * 0.45 + class_bonus
        prob = max(0.15, min(0.96, 0.45 + (score - trap.disarm_difficulty) * 0.012))
        if rng.random() <= prob:
            trap.armed = False
            return True, 0
        trap.armed = False
        trap.triggered_count += 1
        return False, max(1, int(trap.base_damage * 0.75))

    def step_on_tile(self, pos: Coord) -> Tuple[int, Optional[StatusEffect]]:
        """Trigger any armed trap at `pos`, returning `(damage, status_effect)`."""
        for trap in self.traps.values():
            if trap.armed and trap.pos == pos:
                trap.armed = False
                trap.triggered_count += 1
                return trap.base_damage, trap.inflicts_status
        return 0, None

    def activate_shrine(self) -> Tuple[int, int]:
        """Consume the dungeon restorative shrine once for `(heal_hp, restore_mana)`."""
        if self.shrine_used or self.shrine_pos is None:
            return 0, 0
        self.shrine_used = True
        return 1400 + self.spec.recommended_level * 25, 450 + self.spec.recommended_level * 8

    def open_chest(self, chest_id: int, inventory: Inventory, rng: random.Random) -> List[Tuple[str, int]]:
        chest = self.chests.get(chest_id)
        if chest is None or chest.opened or chest.locked:
            return []
        chest.opened = True
        _, _, _, bonus_p = DIFFICULTY_SCALES[self.difficulty]
        looted: List[Tuple[str, int]] = []
        for iid, base_p, min_q, max_q in chest.loot_table:
            if iid in ITEM_CATALOG and rng.random() <= min(0.98, base_p + bonus_p):
                qty = rng.randint(min_q, max_q)
                if inventory.add(iid, qty):
                    looted.append((iid, qty))
        if not looted:
            iid, _, min_q, _ = chest.loot_table[0]
            if inventory.add(iid, min_q):
                looted.append((iid, min_q))
        return looted

    def step_boss_mechanics(self, current_tick: int, rng: random.Random) -> int:
        """Update boss phase transitions, summon guard reinforcements, and unlock vault chest on kill.

        Returns number of newly summoned adds this tick.
        """
        boss = self.gmap.mobs.get(self.boss_instance_id)
        if boss is None:
            return 0

        if not boss.alive:
            if not self.completed:
                self.completed = True
                self.completed_tick = current_tick
                if 2 in self.chests:
                    self.chests[2].locked = False
            return 0

        hp_ratio = boss.hp / float(max(1, boss.template.max_hp))
        summoned = 0

        if hp_ratio <= 0.65 and self.boss_state.phase < 2:
            self.boss_state.phase = 2
            boss.enraged_phase = 1
            self.boss_state.ward_shield_until_tick = current_tick + 20
            if not self.boss_state.summoned_wave_phase2:
                self.boss_state.summoned_wave_phase2 = True
                summoned += self._spawn_boss_add(rng)

        if hp_ratio <= 0.30 and self.boss_state.phase < 3:
            self.boss_state.phase = 3
            boss.enraged_phase = 2
            self.boss_state.hazard_pulses += 1
            if not self.boss_state.summoned_wave_phase3:
                self.boss_state.summoned_wave_phase3 = True
                summoned += self._spawn_boss_add(rng)

        return summoned

    def _spawn_boss_add(self, rng: random.Random) -> int:
        boss_room = self.rooms[5]
        add_tmpl = _scale_mob_template(MOB_TEMPLATES[self.spec.guard_mob_ids[0]], self.difficulty)
        next_id = max(self.gmap.mobs.keys(), default=100) + 1
        ax = rng.randint(boss_room.x0 + 1, max(boss_room.x0 + 1, boss_room.x1 - 1))
        ay = rng.randint(boss_room.y0 + 1, max(boss_room.y0 + 1, boss_room.y1 - 1))
        self.gmap.mobs[next_id] = MobInstance(
            instance_id=next_id,
            template=add_tmpl,
            pos=(ax, ay),
            home_pos=(ax, ay),
            hp=max(40, add_tmpl.max_hp // 2),
        )
        return 1

    def completion_rewards(self) -> Tuple[int, int, int]:
        """Return `(gold_bounty, base_xp, mastery_xp)` per party member upon clearing the boss."""
        _, _, rw_m, _ = DIFFICULTY_SCALES[self.difficulty]
        return (
            int(round(self.spec.clear_gold_bounty * rw_m)),
            int(round(self.spec.clear_base_xp * rw_m)),
            int(round(self.spec.clear_mastery_xp * rw_m)),
        )


def generate_dungeon_instance(
    instance_uid: str,
    theme: DungeonTheme,
    difficulty: DungeonDifficulty,
    seed: int,
    created_tick: int,
    party_char_ids: Sequence[str],
) -> DungeonInstance:
    spec = DUNGEON_SPECS[theme]
    return DungeonInstance(
        instance_uid=instance_uid,
        spec=spec,
        difficulty=difficulty,
        seed=seed,
        created_tick=created_tick,
        party_char_ids=party_char_ids,
    )
