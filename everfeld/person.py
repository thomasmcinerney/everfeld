"""Simulated human players (Persons), schedules, personality traits, and character sheets."""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Dict, List, Mapping, Optional, Sequence, Tuple

from everfeld.crafting import ProfessionBook, ProfessionType
from everfeld.items import (
    ITEM_CATALOG,
    WEARABLE_SLOTS,
    EquipSlot,
    Inventory,
)
from everfeld.knowledge import TEMPERAMENTS, ResidentKnowledge
from everfeld.quests import QuestJournal
from everfeld.skills import ActiveAuraSet, SkillBook
from everfeld.stats import (
    ARCHETYPES_BY_CLASS,
    BUILD_ARCHETYPES,
    LEVEL_CAP,
    MASTERY_CAP,
    SPECIALIZED_CLASSES,
    BuildArchetype,
    CharacterClass,
    DerivedCombatStats,
    StatBlock,
    allocate_stats_for_character,
    mastery_xp_for_next_rank,
    xp_for_next_level,
)
from everfeld.world import Coord


@dataclass(frozen=True)
class OccupationSpec:
    occupation_id: str
    label: str
    age_range: Tuple[int, int]
    is_minor_group: bool
    weekday_hourly_weights: Tuple[float, ...]  # length 24, local hour 0..23
    weekend_hourly_weights: Tuple[float, ...]  # length 24, local hour 0..23


OCCUPATION_CATALOG: Tuple[OccupationSpec, ...] = (
    OccupationSpec(
        occupation_id="highschool_student",
        label="Secondary Student",
        age_range=(14, 17),
        is_minor_group=True,
        weekday_hourly_weights=(
            0.03, 0.01, 0.01, 0.01, 0.01, 0.01, 0.02, 0.03,
            0.02, 0.02, 0.02, 0.02, 0.03, 0.04, 0.08, 0.22,
            0.38, 0.48, 0.56, 0.62, 0.58, 0.42, 0.18, 0.06,
        ),
        weekend_hourly_weights=(
            0.10, 0.05, 0.02, 0.01, 0.01, 0.01, 0.02, 0.05,
            0.14, 0.28, 0.42, 0.50, 0.54, 0.58, 0.62, 0.64,
            0.66, 0.68, 0.72, 0.76, 0.72, 0.58, 0.34, 0.18,
        ),
    ),
    OccupationSpec(
        occupation_id="university_student",
        label="University Student",
        age_range=(18, 24),
        is_minor_group=False,
        weekday_hourly_weights=(
            0.24, 0.16, 0.09, 0.04, 0.02, 0.02, 0.02, 0.03,
            0.05, 0.08, 0.12, 0.16, 0.20, 0.22, 0.26, 0.30,
            0.36, 0.44, 0.54, 0.64, 0.70, 0.68, 0.52, 0.36,
        ),
        weekend_hourly_weights=(
            0.34, 0.24, 0.14, 0.07, 0.03, 0.02, 0.02, 0.04,
            0.10, 0.20, 0.34, 0.46, 0.54, 0.60, 0.64, 0.66,
            0.68, 0.72, 0.76, 0.80, 0.82, 0.78, 0.64, 0.48,
        ),
    ),
    OccupationSpec(
        occupation_id="day_professional",
        label="Daytime Professional",
        age_range=(24, 52),
        is_minor_group=False,
        weekday_hourly_weights=(
            0.08, 0.03, 0.01, 0.01, 0.01, 0.01, 0.03, 0.04,
            0.03, 0.02, 0.02, 0.03, 0.06, 0.03, 0.03, 0.04,
            0.08, 0.18, 0.38, 0.56, 0.66, 0.62, 0.40, 0.18,
        ),
        weekend_hourly_weights=(
            0.18, 0.10, 0.04, 0.02, 0.01, 0.02, 0.04, 0.10,
            0.22, 0.36, 0.48, 0.54, 0.56, 0.58, 0.60, 0.62,
            0.64, 0.68, 0.74, 0.78, 0.76, 0.68, 0.48, 0.28,
        ),
    ),
    OccupationSpec(
        occupation_id="remote_freelancer",
        label="Remote Freelancer",
        age_range=(22, 44),
        is_minor_group=False,
        weekday_hourly_weights=(
            0.22, 0.15, 0.08, 0.04, 0.02, 0.02, 0.03, 0.06,
            0.12, 0.18, 0.22, 0.26, 0.32, 0.28, 0.26, 0.30,
            0.36, 0.44, 0.54, 0.62, 0.68, 0.64, 0.48, 0.34,
        ),
        weekend_hourly_weights=(
            0.28, 0.18, 0.10, 0.05, 0.02, 0.02, 0.04, 0.08,
            0.18, 0.30, 0.42, 0.50, 0.56, 0.60, 0.62, 0.65,
            0.68, 0.72, 0.76, 0.80, 0.78, 0.72, 0.56, 0.40,
        ),
    ),
    OccupationSpec(
        occupation_id="weekend_hobbyist",
        label="Weekend Hobbyist",
        age_range=(27, 58),
        is_minor_group=False,
        weekday_hourly_weights=(
            0.04, 0.02, 0.01, 0.01, 0.01, 0.01, 0.01, 0.02,
            0.02, 0.02, 0.02, 0.02, 0.03, 0.02, 0.02, 0.03,
            0.05, 0.10, 0.22, 0.34, 0.40, 0.36, 0.20, 0.08,
        ),
        weekend_hourly_weights=(
            0.14, 0.08, 0.03, 0.01, 0.01, 0.01, 0.03, 0.08,
            0.20, 0.34, 0.46, 0.54, 0.58, 0.60, 0.62, 0.64,
            0.66, 0.70, 0.74, 0.76, 0.72, 0.60, 0.38, 0.22,
        ),
    ),
)

PING_PROFILES: Tuple[Tuple[str, int, int, Tuple[int, ...]], ...] = (
    ("metro_fiber", 22, 5, (-1, 0, 0, 1)),
    ("regional_broadband", 44, 11, (-2, -1, 0, 1, 2)),
    ("coastal_cable", 68, 16, (-3, -2, 2, 3)),
    ("overseas_link", 128, 26, (-6, -5, 5, 7)),
)

HANDLE_PREFIXES: Tuple[str, ...] = (
    "Alder", "Bram", "Cael", "Doran", "Elira", "Fenn", "Garrick", "Halia",
    "Ivor", "Jora", "Kaelen", "Lyra", "Maren", "Nolan", "Orin", "Perrin",
    "Rowan", "Soren", "Talia", "Ulric", "Vael", "Wren", "Yara", "Zane",
)

HANDLE_SUFFIXES: Tuple[str, ...] = (
    "wind", "forge", "blade", "spark", "oak", "crest", "thorn", "brook",
    "stone", "frost", "vale", "watch", "hart", "helm", "strider", "weaver",
)


@dataclass
class PersonalityTraits:
    sociability: float
    risk_tolerance: float
    thrift: float
    craft_affinity: float
    explorer_drive: float
    competitiveness: float
    patience: float
    altruism: float
    chattiness: float
    perfectionism: float
    loyalty: float
    curiosity: float
    tilt_sensitivity: float
    bargain_hunger: float
    collection_drive: float
    dungeon_ambition: float

    @classmethod
    def sample(cls, rng: random.Random) -> PersonalityTraits:
        def b() -> float:
            return round(max(0.04, min(0.96, rng.betavariate(2.2, 2.2))), 3)

        return cls(
            sociability=b(),
            risk_tolerance=b(),
            thrift=b(),
            craft_affinity=b(),
            explorer_drive=b(),
            competitiveness=b(),
            patience=b(),
            altruism=b(),
            chattiness=b(),
            perfectionism=b(),
            loyalty=b(),
            curiosity=b(),
            tilt_sensitivity=b(),
            bargain_hunger=b(),
            collection_drive=b(),
            dungeon_ambition=b(),
        )


@dataclass
class CharacterRecord:
    """Complete persistent state of one in-world character belonging to a `Person`."""

    char_id: str
    person_id: str
    name: str
    char_class: CharacterClass
    archetype: BuildArchetype
    level: int
    mastery_rank: int
    veteran: bool
    stats: StatBlock
    unspent_stat_points: int
    skill_book: SkillBook
    professions: ProfessionBook
    quest_journal: QuestJournal
    inventory: Inventory
    auras: ActiveAuraSet = field(default_factory=ActiveAuraSet)
    base_xp: int = 0
    mastery_xp: int = 0
    gold: int = 0
    map_id: str = "haven"
    pos: Coord = (36, 22)
    hp: int = 200
    mana: int = 80
    stamina: int = 100
    kills: int = 0
    deaths: int = 0
    dungeons_cleared: int = 0
    items_crafted: int = 0
    nodes_harvested: int = 0

    def derived_stats(self, potion_haste_pct: float = 0.0) -> DerivedCombatStats:
        from everfeld.combat import compute_combatant_derived_stats

        return compute_combatant_derived_stats(
            char_class=self.char_class,
            level=self.level,
            mastery_rank=self.mastery_rank,
            base_stats=self.stats,
            inventory=self.inventory,
            auras=self.auras,
            potion_haste_pct=potion_haste_pct,
        )

    def clamp_resources_to_max(self) -> DerivedCombatStats:
        d = self.derived_stats()
        self.hp = min(max(1, self.hp), d.max_hp)
        self.mana = min(max(0, self.mana), d.max_mana)
        self.stamina = min(max(0, self.stamina), d.max_stamina)
        return d

    def full_restore(self) -> DerivedCombatStats:
        d = self.derived_stats()
        self.hp = d.max_hp
        self.mana = d.max_mana
        self.stamina = d.max_stamina
        return d

    def grant_experience(self, gained_base_xp: int, gained_mastery_xp: int, rng: random.Random) -> Tuple[int, int]:
        """Add base and mastery XP, advancing levels/ranks up to caps.

        Returns `(levels_gained, mastery_ranks_gained)`.
        """
        lv_gained = 0
        mr_gained = 0
        if gained_base_xp > 0 and self.level < LEVEL_CAP:
            self.base_xp += int(gained_base_xp)
            while self.level < LEVEL_CAP:
                needed = xp_for_next_level(self.level)
                if self.base_xp < needed:
                    break
                self.base_xp -= needed
                self.level += 1
                lv_gained += 1
                if self.char_class == CharacterClass.RECRUIT and self.level >= 10:
                    self.char_class = self.archetype.char_class

        if gained_mastery_xp > 0 and self.mastery_rank < MASTERY_CAP:
            self.mastery_xp += int(gained_mastery_xp)
            while self.mastery_rank < MASTERY_CAP:
                needed_m = mastery_xp_for_next_rank(self.mastery_rank)
                if self.mastery_xp < needed_m:
                    break
                self.mastery_xp -= needed_m
                self.mastery_rank += 1
                mr_gained += 1

        if lv_gained > 0:
            new_stats, unspent = allocate_stats_for_character(
                self.level,
                self.archetype,
                rng,
                veteran=self.veteran,
                imperfection=0.06,
            )
            self.stats = new_stats
            self.unspent_stat_points = unspent
            for slot in WEARABLE_SLOTS:
                self.inventory.equip_best_for_slot(slot, self.level)
            self.full_restore()

        if mr_gained > 0:
            self.skill_book.auto_populate_for_mastery(self.char_class, self.mastery_rank)

        return lv_gained, mr_gained


@dataclass
class Person:
    """Simulated human resident behind one or more `CharacterRecord` avatars."""

    person_id: str
    handle: str
    age: int
    is_minor: bool
    occupation: OccupationSpec
    tz_offset_hours: int
    network_region: str
    base_ping_ms: int
    ping_jitter_ms: int
    wpm: int
    typo_rate: float
    temperament: str
    traits: PersonalityTraits
    combat_skill: float
    economy_savvy: float
    knowledge: ResidentKnowledge
    characters: List[CharacterRecord] = field(default_factory=list)
    active_char_index: int = 0
    mood: float = 0.65
    tilt: float = 0.0
    is_human_controlled: bool = False

    def active_character(self) -> CharacterRecord:
        idx = max(0, min(len(self.characters) - 1, self.active_char_index))
        return self.characters[idx]

    def login_probability(self, utc_hour: int, is_weekend: bool) -> float:
        local_hour = (int(utc_hour) + self.tz_offset_hours) % 24
        curve = (
            self.occupation.weekend_hourly_weights
            if is_weekend
            else self.occupation.weekday_hourly_weights
        )
        base_p = curve[local_hour]
        mood_scale = 0.85 + max(0.0, min(1.0, self.mood)) * 0.25
        tilt_penalty = max(0.55, 1.0 - self.tilt * 0.45)
        return round(max(0.005, min(0.92, base_p * mood_scale * tilt_penalty)), 4)

    def wants_offline_stall(self) -> bool:
        if self.is_human_controlled:
            return False
        ch = self.active_character()
        if not ch.inventory.sellable_surplus_items():
            return False
        return (self.traits.thrift * 0.5 + self.economy_savvy * 0.5) >= 0.36

    def apply_absence_rust(self, hours_offline: int) -> None:
        if hours_offline >= 48:
            decay = min(0.08, (hours_offline / 24.0) * 0.006)
            self.combat_skill = round(max(0.15, self.combat_skill - decay), 4)
        self.tilt = round(max(0.0, self.tilt - hours_offline * 0.04), 4)


def _equip_initial_gear_and_supplies(char: CharacterRecord, traits: PersonalityTraits, rng: random.Random) -> None:
    pref_w = char.archetype.preferred_weapon
    lv = char.level

    # Starter + level-appropriate weapon
    weapon_choices = {
        "sword": ("bronze_shortsword", "steel_broadsword", "flamebrand_greatsword"),
        "greatsword": ("bronze_shortsword", "steel_broadsword", "flamebrand_greatsword"),
        "dagger": ("iron_dirk", "iron_dirk", "nightfall_stiletto"),
        "bow": ("ashwood_bow", "ashwood_bow", "windseeker_recurved"),
        "staff": ("apprentice_staff", "apprentice_staff", "solstice_scepter"),
        "mace": ("bronze_shortsword", "steel_broadsword", "solstice_scepter"),
        "axe": ("bronze_shortsword", "steel_broadsword", "forgefather_greataxe"),
    }.get(pref_w, ("bronze_shortsword", "steel_broadsword", "flamebrand_greatsword"))

    for wid in weapon_choices:
        if ITEM_CATALOG[wid].min_level <= lv:
            char.inventory.add(wid, 1)

    # Armor, offhand, helm, cloak, boots, ring
    armor_pool = ["quilted_jerkin", "traveler_cloak"]
    if lv >= 14:
        armor_pool.extend(["iron_sallet", "strider_boots"])
    if lv >= 24:
        armor_pool.append("warden_chainmail")
    if lv >= 38 and char.char_class in {CharacterClass.MAGE, CharacterClass.CLERIC}:
        armor_pool.append("scholar_vestments")
    if lv >= 40 and char.archetype.role == "tank":
        armor_pool.append("aegis_tower_shield")
    elif char.archetype.role == "tank":
        armor_pool.append("oak_buckler")
    if lv >= 32 and rng.random() < 0.65:
        armor_pool.append("signet_of_focus")
    if lv >= 66 and char.char_class in {CharacterClass.WARRIOR, CharacterClass.ARTISAN} and rng.random() < 0.55:
        armor_pool.append("sentinel_platemail")

    for iid in armor_pool:
        if ITEM_CATALOG[iid].min_level <= lv:
            char.inventory.add(iid, 1)

    for slot in WEARABLE_SLOTS:
        inst = char.inventory.equip_best_for_slot(slot, lv)
        if inst is not None and lv >= 25:
            # Give veterans tempered gear (+1..+6)
            max_up = min(6, 1 + lv // 16)
            inst.upgrade_level = rng.randint(1, max_up)

    # Clear unequipped duplicate starter weapons so bags stay clean
    char.inventory.gear_bag.clear()

    # Consumables & initial tradeable materials/trophies so early Market Row has natural liquidity
    vial_id = "sunspire_elixir" if lv >= 55 else ("amber_draught" if lv >= 24 else "crimson_vial")
    mana_id = "starlight_infusion" if lv >= 28 else "azure_tonic"
    char.inventory.add(vial_id, rng.randint(6, 14))
    char.inventory.add(mana_id, rng.randint(4, 10))
    char.inventory.add("hearth_stew", rng.randint(2, 5))

    if traits.craft_affinity >= 0.40 or rng.random() < 0.55:
        mat_choices = ["copper_ore", "sunleaf_herb", "linen_scrap", "meadow_pollen"]
        if lv >= 22:
            mat_choices.extend(["iron_ore", "moonpetal", "timber_fang", "blank_runestone", "obsidian_flux"])
        if lv >= 45:
            mat_choices.extend(["mythril_ore", "cinder_core", "frostbloom", "vigor_rune", "precision_rune"])
        for _ in range(rng.randint(2, 4)):
            pick_m = rng.choice(mat_choices)
            qty_m = 1 if ITEM_CATALOG[pick_m].category.value == "rune" else rng.randint(4, 14)
            char.inventory.add(pick_m, qty_m)

    char.inventory.socket_available_runes()


def _create_character_for_person(
    person_id: str,
    char_seq: int,
    base_handle: str,
    target_level: int,
    traits: PersonalityTraits,
    rng: random.Random,
) -> CharacterRecord:
    archetype = rng.choice(BUILD_ARCHETYPES)
    char_class = CharacterClass.RECRUIT if target_level < 10 else archetype.char_class
    mastery_rank = max(1, min(MASTERY_CAP, int(round(target_level * rng.uniform(0.42, 0.62)))))
    veteran = target_level >= 72 and rng.random() < 0.35

    imperfection = max(0.02, 0.16 - traits.perfectionism * 0.12)
    stats, unspent = allocate_stats_for_character(
        level=target_level,
        archetype=archetype,
        rng=rng,
        veteran=veteran,
        imperfection=imperfection,
    )

    skill_book = SkillBook()
    skill_book.auto_populate_for_mastery(char_class, mastery_rank)

    professions = ProfessionBook()
    for prof in ProfessionType:
        affinity_scale = 1.15 if char_class == CharacterClass.ARTISAN else (0.45 + traits.craft_affinity * 0.75)
        rank_est = int(round(1 + target_level * rng.uniform(0.25, 0.75) * affinity_scale))
        professions.set_rank(prof, rank_est)

    journal = QuestJournal()
    journal.auto_accept_eligible_quests(target_level, current_tick=0)

    inv = Inventory(max_weight=1200 + stats.strength * 12)
    seed_gold = int(round(280 + target_level * 85 * rng.uniform(0.70, 1.45)))

    cname = base_handle if char_seq == 0 else f"{base_handle}Alt"
    record = CharacterRecord(
        char_id=f"{person_id}_c{char_seq}",
        person_id=person_id,
        name=cname,
        char_class=char_class,
        archetype=archetype,
        level=target_level,
        mastery_rank=mastery_rank,
        veteran=veteran,
        stats=stats,
        unspent_stat_points=unspent,
        skill_book=skill_book,
        professions=professions,
        quest_journal=journal,
        inventory=inv,
        gold=seed_gold,
        map_id="haven",
        pos=(36 + rng.randint(-5, 5), 22 + rng.randint(-3, 3)),
    )
    _equip_initial_gear_and_supplies(record, traits, rng)
    record.full_restore()
    return record


def generate_person(person_index: int, rng: random.Random) -> Person:
    """Deterministically generate a diverse simulated person and their character roster."""
    occ_weights = (0.14, 0.24, 0.34, 0.16, 0.12)
    r_occ = rng.random()
    acc = 0.0
    occupation = OCCUPATION_CATALOG[2]
    for spec, w in zip(OCCUPATION_CATALOG, occ_weights):
        acc += w
        if r_occ <= acc:
            occupation = spec
            break

    age = rng.randint(occupation.age_range[0], occupation.age_range[1])
    is_minor = age < 18 or occupation.is_minor_group

    net_weights = (0.38, 0.38, 0.16, 0.08)
    r_net = rng.random()
    acc_n = 0.0
    net_profile = PING_PROFILES[0]
    for prof, wn in zip(PING_PROFILES, net_weights):
        acc_n += wn
        if r_net <= acc_n:
            net_profile = prof
            break

    region_name, base_ping, jitter, tz_choices = net_profile
    tz_offset = rng.choice(tz_choices)
    person_ping = max(10, base_ping + rng.randint(-6, 10))
    wpm = rng.randint(34, 98)
    typo_rate = round(max(0.01, min(0.18, 0.13 - (wpm / 1400.0) + rng.uniform(-0.02, 0.04))), 3)

    traits = PersonalityTraits.sample(rng)
    # Draw temperament across all 5 temperaments with healthy variety
    temp_weights = (0.28, 0.30, 0.20, 0.12, 0.10)
    r_t = rng.random()
    acc_t = 0.0
    temperament = TEMPERAMENTS[0]
    for tname, wt in zip(TEMPERAMENTS, temp_weights):
        acc_t += wt
        if r_t <= acc_t:
            temperament = tname
            break

    prefix = HANDLE_PREFIXES[person_index % len(HANDLE_PREFIXES)]
    suffix = HANDLE_SUFFIXES[(person_index * 7 + rng.randint(0, 15)) % len(HANDLE_SUFFIXES)]
    num_tag = f"{rng.randint(2, 99)}" if rng.random() < 0.28 else ""
    handle = f"{prefix}{suffix}{num_tag}"
    pid = f"p_{person_index:03d}"

    # Level distribution spanning new arrivals (lv 5..25), mid-core (26..65), and endgame veterans (66..96)
    tier_roll = rng.random()
    if tier_roll < 0.26:
        main_level = rng.randint(6, 26)
    elif tier_roll < 0.72:
        main_level = rng.randint(27, 66)
    else:
        main_level = rng.randint(67, 95)

    knowledge = ResidentKnowledge(thrift_trait=traits.thrift)
    main_char = _create_character_for_person(pid, 0, handle, main_level, traits, rng)
    chars = [main_char]

    if main_level >= 35 and rng.random() < 0.32:
        alt_level = max(8, int(main_level * rng.uniform(0.35, 0.65)))
        chars.append(_create_character_for_person(pid, 1, handle, alt_level, traits, rng))

    combat_skill = round(max(0.18, min(0.95, 0.32 + (main_level / 160.0) + rng.uniform(-0.12, 0.18))), 3)
    econ_savvy = round(max(0.15, min(0.95, traits.thrift * 0.55 + traits.patience * 0.30 + rng.uniform(0.0, 0.20))), 3)

    return Person(
        person_id=pid,
        handle=handle,
        age=age,
        is_minor=is_minor,
        occupation=occupation,
        tz_offset_hours=tz_offset,
        network_region=region_name,
        base_ping_ms=person_ping,
        ping_jitter_ms=jitter,
        wpm=wpm,
        typo_rate=typo_rate,
        temperament=temperament,
        traits=traits,
        combat_skill=combat_skill,
        economy_savvy=econ_savvy,
        knowledge=knowledge,
        characters=chars,
    )
