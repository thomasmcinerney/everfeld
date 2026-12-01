"""Simulated people: occupations, schedules, traits, skill curves, and characters."""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Dict, List, Tuple

from everfeld.items import ITEM_CATALOG, EquipSlot, Inventory
from everfeld.knowledge import TEMPERAMENTS, KnowledgeStore
from everfeld.stats import (
    BUILD_TEMPLATES,
    SECOND_JOBS,
    BuildTemplate,
    JobClass,
    StatBlock,
    allocate_stats_for_character,
)


def _clamp01(val: float) -> float:
    return round(max(0.0, min(1.0, val)), 4)


@dataclass(frozen=True)
class OccupationSpec:
    name: str
    weekday_hours: Tuple[int, ...]
    weekend_hours: Tuple[int, ...]
    interruption_rate: float


OCCUPATIONS: Tuple[OccupationSpec, ...] = (
    OccupationSpec("night_nurse", (7, 8, 9, 19, 20), (10, 11, 12, 20, 21, 22), 0.04),
    OccupationSpec("weekend_bartender", (13, 14, 15, 16, 23, 0), (12, 13, 3), 0.03),
    OccupationSpec("school_teacher", (17, 18, 19, 21), (9, 10, 14, 15, 16, 20, 21), 0.03),
    OccupationSpec("remote_developer", (12, 13, 18, 19, 20, 21, 22, 23), (11, 12, 15, 16, 20, 21, 22, 23), 0.05),
    OccupationSpec("uni_student", (14, 15, 21, 22, 23, 0, 1, 2), (13, 14, 15, 21, 22, 23, 0, 1, 2), 0.04),
    OccupationSpec("split_shift_cook", (10, 11, 15, 16, 23, 0, 1), (10, 11, 0, 1), 0.03),
    OccupationSpec("stay_home_parent", (13, 14, 21, 22), (13, 21, 22), 0.11),
    OccupationSpec("between_jobs", (11, 12, 13, 14, 15, 19, 20, 21, 22, 23, 0, 1, 2), (12, 13, 14, 18, 19, 20, 21, 22, 23, 0, 1), 0.02),
)

PING_PROFILES: Tuple[Tuple[str, int, int], ...] = (
    ("metro_fiber", 32, 8),
    ("continental_cable", 85, 18),
    ("overseas_link", 215, 35),
    ("rural_wireless", 155, 75),
)

HANDLE_STEMS: Tuple[str, ...] = (
    "kestrel", "bram", "sora", "mira", "thane", "vesper", "tomas", "lin",
    "corvus", "ash", "nori", "dusk", "fenn", "lyra", "garett", "pip",
    "rune", "ziv", "kael", "tess", "orin", "bex", "maren", "sol",
)


@dataclass
class Traits:
    game_skill_ceiling: float
    learning_rate: float
    game_knowledge: float
    patience: float
    sociability: float
    greed: float
    competitiveness: float
    honesty: float
    agreeableness: float
    leadership: float
    risk_appetite: float
    curiosity: float
    loyalty: float
    drama: float
    generosity: float
    vanity: float


@dataclass
class ClassSkillState:
    pve_exec: float = 0.25
    pve_sense: float = 0.25
    pvp_exec: float = 0.20
    pvp_sense: float = 0.20

    def practice(self, ceiling: float, rate: float, hard_resistance: bool, pvp: bool = False) -> None:
        if not hard_resistance:
            return
        step = 0.018 * (0.35 + rate)
        if pvp:
            self.pvp_exec = _clamp01(self.pvp_exec + step * (ceiling - self.pvp_exec))
            self.pvp_sense = _clamp01(self.pvp_sense + step * 0.8 * (ceiling - self.pvp_sense))
        else:
            self.pve_exec = _clamp01(self.pve_exec + step * (ceiling - self.pve_exec))
            self.pve_sense = _clamp01(self.pve_sense + step * 0.8 * (ceiling - self.pve_sense))

    def apply_rust(self, days_away: int) -> None:
        if days_away <= 2:
            return
        exec_drop = min(0.18, days_away * 0.008)
        sense_drop = min(0.08, days_away * 0.003)
        self.pve_exec = _clamp01(self.pve_exec - exec_drop)
        self.pvp_exec = _clamp01(self.pvp_exec - exec_drop)
        self.pve_sense = _clamp01(self.pve_sense - sense_drop)


@dataclass
class CharacterRecord:
    char_id: str
    person_id: str
    name: str
    job: JobClass
    base_level: int = 1
    job_level: int = 1
    ascended: bool = False
    template: BuildTemplate = field(default_factory=lambda: BUILD_TEMPLATES[JobClass.NOVICE][0])
    stats: StatBlock = field(default_factory=StatBlock)
    unspent_stat_points: int = 48
    skills: Tuple[str, ...] = ("first_aid",)
    inventory: Inventory = field(default_factory=Inventory)
    is_vendor_alt: bool = False
    potion_threshold: float = 0.45


@dataclass
class Person:
    person_id: str
    handle: str
    age: int
    occupation: OccupationSpec
    tz_offset: int
    connection_kind: str
    base_ping_ms: int
    ping_jitter_ms: int
    traits: Traits
    pricing_temperament: str
    typing_wpm: int
    typo_rate: float
    fav_town_corner: Tuple[int, int]
    multi_clienter: bool
    knowledge: KnowledgeStore
    class_skills: Dict[JobClass, ClassSkillState] = field(default_factory=dict)
    characters: List[CharacterRecord] = field(default_factory=list)
    mood: float = 0.0
    engagement: float = 0.72

    @property
    def is_minor(self) -> bool:
        return self.age < 18

    def current_ping_ms(self, rng: random.Random) -> int:
        jitter = abs(int(rng.gauss(0, self.ping_jitter_ms)))
        return max(18, self.base_ping_ms + jitter)

    def effective_skill(self, job: JobClass, pvp: bool = False) -> float:
        state = self.class_skills.setdefault(job, ClassSkillState())
        raw = (state.pvp_exec * 0.6 + state.pvp_sense * 0.4) if pvp else (state.pve_exec * 0.6 + state.pve_sense * 0.4)
        mood_tilt = -0.08 if self.mood < -0.45 else (0.03 if self.mood > 0.5 else 0.0)
        return _clamp01(raw + mood_tilt)

    def is_available_at_hour(self, utc_hour: int, is_weekend: bool) -> bool:
        local_hr = (utc_hour + self.tz_offset) % 24
        allowed = self.occupation.weekend_hours if is_weekend else self.occupation.weekday_hours
        return local_hr in allowed


def _decorate_name(stem: str, idx: int, style_roll: float) -> str:
    if style_roll < 0.22:
        return f"xX{stem.capitalize()}Xx"
    if style_roll < 0.50:
        return f"{stem}{10 + (idx % 89)}"
    if style_roll < 0.78:
        return stem.capitalize()
    return f"{stem}_ef" if idx % 2 == 0 else f"Lil{stem.capitalize()}"


def generate_person(index: int, rng: random.Random, veteran_share: float = 0.65) -> Person:
    stem = HANDLE_STEMS[index % len(HANDLE_STEMS)]
    handle = f"{stem}_{index:03d}"
    age = rng.choice([15, 16, 19, 21, 23, 25, 27, 29, 32, 36, 41, 48])
    occ = rng.choice(OCCUPATIONS)
    tz_offset = rng.choice([-8, -5, -3, 0, 1, 2, 8, 9, 10])
    conn_name, ping_base, ping_jit = rng.choices(PING_PROFILES, weights=[40, 35, 15, 10], k=1)[0]

    is_vet = rng.random() < veteran_share
    know = _clamp01(rng.gauss(0.74 if is_vet else 0.26, 0.16))
    ceil = _clamp01(rng.betavariate(2.5, 2.0))
    traits = Traits(
        game_skill_ceiling=max(0.22, ceil),
        learning_rate=_clamp01(rng.betavariate(2.0, 2.2)),
        game_knowledge=know,
        patience=_clamp01(rng.betavariate(2.0, 2.0)),
        sociability=_clamp01(rng.betavariate(1.8, 1.8)),
        greed=_clamp01(rng.betavariate(2.0, 2.2)),
        competitiveness=_clamp01(rng.betavariate(2.1, 1.9)),
        honesty=_clamp01(rng.betavariate(2.6, 1.6)),
        agreeableness=_clamp01(rng.betavariate(2.2, 2.0)),
        leadership=_clamp01(rng.betavariate(1.6, 2.8)),
        risk_appetite=_clamp01(rng.betavariate(2.0, 2.0)),
        curiosity=_clamp01(rng.betavariate(2.0, 2.0)),
        loyalty=_clamp01(rng.betavariate(2.3, 1.9)),
        drama=_clamp01(rng.betavariate(1.5, 2.8)),
        generosity=_clamp01(rng.betavariate(2.0, 2.2)),
        vanity=_clamp01(rng.betavariate(2.0, 2.0)),
    )

    temp = rng.choices(TEMPERAMENTS, weights=[34, 28, 20, 13, 5], k=1)[0]
    wpm = max(24, min(105, int(rng.gauss(56, 18))))
    typo_rate = round(max(0.004, min(0.09, rng.gauss(0.026, 0.015))), 4)
    corners = (
        (25, 16), (28, 15), (44, 15), (47, 16),
        (24, 26), (30, 25), (42, 25), (48, 26),
        (33, 35), (39, 35),
    )
    person = Person(
        person_id=f"p_{index:04d}",
        handle=handle,
        age=age,
        occupation=occ,
        tz_offset=tz_offset,
        connection_kind=conn_name,
        base_ping_ms=ping_base,
        ping_jitter_ms=ping_jit,
        traits=traits,
        pricing_temperament=temp,
        typing_wpm=wpm,
        typo_rate=typo_rate,
        fav_town_corner=rng.choice(corners),
        multi_clienter=(not age < 18 and rng.random() < 0.14),
        knowledge=KnowledgeStore(knows_elements=(know >= 0.48)),
    )

    # Create main character (high-rate server: veterans have progressed second jobs, newcomers may still be novices/low).
    if is_vet or rng.random() < 0.82:
        job = rng.choice(tuple(sorted(SECOND_JOBS, key=lambda j: j.value)))
        base_lv = rng.choice([140, 185, 220, 255, 255])
        job_lv = rng.choice([70, 95, 120])
        ascended = base_lv == 255 and rng.random() < 0.55
    else:
        job = JobClass.NOVICE
        base_lv = rng.randint(5, 35)
        job_lv = min(10, max(1, base_lv // 3))
        ascended = False

    tmpl = rng.choice(BUILD_TEMPLATES[job])
    stats, unspent = allocate_stats_for_character(base_lv, ascended, tmpl, know, rng)
    init_skill = _clamp01((0.52 if is_vet else 0.22) + 0.25 * traits.game_skill_ceiling)
    person.class_skills[job] = ClassSkillState(
        pve_exec=init_skill, pve_sense=_clamp01(init_skill * 0.95),
        pvp_exec=_clamp01(init_skill * 0.80), pvp_sense=_clamp01(init_skill * 0.78),
    )
    if is_vet:
        for mp in ("haven", "sunmeadow", "cinder_cavern", "abyssal_keep"):
            person.knowledge.record_map_visit(mp)

    main_inv = Inventory(zeny=0)
    weapon_by_pref = {
        "sword": "tideblade" if know >= 0.48 else "flamebrand",
        "spear": "halberd_prime",
        "bow": "ashwood_bow",
        "staff": "aether_rod",
        "dagger": "iron_dirk",
        "axe": "forge_cleaver",
    }
    w_id = "iron_dirk" if job == JobClass.NOVICE else weapon_by_pref.get(tmpl.preferred_weapon, "iron_dirk")
    w_stack = main_inv.add(w_id, 1, refine=(4 if is_vet else 0), uid_prefix=f"c{index}m")
    main_inv.equip(w_stack.uid)
    arm_stack = main_inv.add("templar_mail" if base_lv >= 180 else "linen_tunic", 1, uid_prefix=f"c{index}a")
    main_inv.equip(arm_stack.uid)
    main_inv.add("crimson_vial" if base_lv < 100 else "amber_draught", qty=15, uid_prefix=f"c{index}p")

    main_char = CharacterRecord(
        char_id=f"c_{index:04d}_main",
        person_id=person.person_id,
        name=_decorate_name(stem, index, rng.random()),
        job=job,
        base_level=base_lv,
        job_level=job_lv,
        ascended=ascended,
        template=tmpl,
        stats=stats,
        unspent_stat_points=unspent,
        skills=tmpl.core_skills,
        inventory=main_inv,
        potion_threshold=round(0.30 + (1.0 - traits.risk_appetite) * 0.35, 2),
    )
    person.characters.append(main_char)

    # Many high-rate players keep a dedicated Artisan vendor alt for Vending Street.
    if is_vet and rng.random() < 0.42:
        v_tmpl = BUILD_TEMPLATES[JobClass.ARTISAN][0]
        v_stats, v_unspent = allocate_stats_for_character(90, False, v_tmpl, know, rng)
        v_inv = Inventory(zeny=0)
        # Seed vendor alt with earned-equivalent starter card/gear stock tracked in world mint ledger.
        stock_choice = rng.choice(["sprout_card", "cinderhound_card", "wool_muffler", "tideblade", "frostward_card"])
        v_inv.add(stock_choice, qty=1, uid_prefix=f"c{index}v")
        v_inv.add("amber_draught", qty=5, uid_prefix=f"c{index}vp")
        defn = ITEM_CATALOG[stock_choice]
        person.knowledge.belief_for_item(stock_choice, defn.npc_sell, day=0, initial_hint=defn.worth)
        person.characters.append(
            CharacterRecord(
                char_id=f"c_{index:04d}_vend",
                person_id=person.person_id,
                name=f"{stem.capitalize()}Shop{index % 99}",
                job=JobClass.ARTISAN,
                base_level=90,
                job_level=60,
                template=v_tmpl,
                stats=v_stats,
                unspent_stat_points=v_unspent,
                skills=v_tmpl.core_skills,
                inventory=v_inv,
                is_vendor_alt=True,
            )
        )

    return person
