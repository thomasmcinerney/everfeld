"""Gathering nodes, crafting professions, recipe catalog, quality rolls, and item salvage."""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List, Mapping, Optional, Sequence, Tuple

from everfeld.items import (
    ITEM_CATALOG,
    EquipmentInstance,
    Inventory,
    ItemCategory,
)


class ProfessionType(str, Enum):
    MINING = "mining"
    HERBALISM = "herbalism"
    BLACKSMITHING = "blacksmithing"
    ALCHEMY = "alchemy"
    RUNECRAFT = "runecraft"
    COOKING = "cooking"


GATHERING_PROFESSIONS: frozenset[ProfessionType] = frozenset(
    {ProfessionType.MINING, ProfessionType.HERBALISM}
)

CRAFTING_PROFESSIONS: frozenset[ProfessionType] = frozenset(
    {
        ProfessionType.BLACKSMITHING,
        ProfessionType.ALCHEMY,
        ProfessionType.RUNECRAFT,
        ProfessionType.COOKING,
    }
)

MAX_PROFESSION_SKILL = 100


class CraftQuality(str, Enum):
    STANDARD = "standard"
    FINE = "fine"
    MASTERWORK = "masterwork"


QUALITY_BONUS_PCT: Dict[CraftQuality, float] = {
    CraftQuality.STANDARD: 0.00,
    CraftQuality.FINE: 0.08,
    CraftQuality.MASTERWORK: 0.18,
}


@dataclass(frozen=True)
class ResourceNodeTemplate:
    node_type: str
    name: str
    profession: ProfessionType
    min_skill: int
    respawn_ticks: int
    max_charges: int
    yields: Tuple[Tuple[str, float, int, int], ...]  # (item_id, prob, min_qty, max_qty)


RESOURCE_NODE_TEMPLATES: Dict[str, ResourceNodeTemplate] = {
    nt.node_type: nt
    for nt in (
        ResourceNodeTemplate(
            node_type="copper_vein",
            name="Copper Vein",
            profession=ProfessionType.MINING,
            min_skill=1,
            respawn_ticks=90,
            max_charges=3,
            yields=(("copper_ore", 0.92, 1, 3), ("blank_runestone", 0.12, 1, 1)),
        ),
        ResourceNodeTemplate(
            node_type="iron_seam",
            name="Iron Rock Seam",
            profession=ProfessionType.MINING,
            min_skill=20,
            respawn_ticks=130,
            max_charges=3,
            yields=(("iron_ore", 0.88, 1, 3), ("obsidian_flux", 0.22, 1, 2)),
        ),
        ResourceNodeTemplate(
            node_type="mythril_outcrop",
            name="Mythril Outcrop",
            profession=ProfessionType.MINING,
            min_skill=55,
            respawn_ticks=260,
            max_charges=2,
            yields=(("mythril_ore", 0.80, 1, 2), ("ember_crystal", 0.18, 1, 1)),
        ),
        ResourceNodeTemplate(
            node_type="sunleaf_patch",
            name="Sunleaf Patch",
            profession=ProfessionType.HERBALISM,
            min_skill=1,
            respawn_ticks=75,
            max_charges=3,
            yields=(("sunleaf_herb", 0.95, 1, 3), ("linen_scrap", 0.15, 1, 2)),
        ),
        ResourceNodeTemplate(
            node_type="moonpetal_grove",
            name="Moonpetal Grove",
            profession=ProfessionType.HERBALISM,
            min_skill=25,
            respawn_ticks=140,
            max_charges=2,
            yields=(("moonpetal", 0.86, 1, 2), ("sunleaf_herb", 0.35, 1, 2)),
        ),
        ResourceNodeTemplate(
            node_type="frostbloom_cluster",
            name="Frostbloom Cluster",
            profession=ProfessionType.HERBALISM,
            min_skill=50,
            respawn_ticks=220,
            max_charges=2,
            yields=(("frostbloom", 0.82, 1, 2), ("moonpetal", 0.25, 1, 1)),
        ),
    )
}


@dataclass(frozen=True)
class RecipeDef:
    recipe_id: str
    name: str
    profession: ProfessionType
    min_skill: int
    station: str  # "forge", "alchemy_table", "rune_altar", "hearth", "none"
    ingredients: Tuple[Tuple[str, int], ...]
    output_item_id: str
    output_qty: int = 1
    gold_fee: int = 0
    skill_gain_chance: float = 0.65


RECIPE_CATALOG: Dict[str, RecipeDef] = {
    r.recipe_id: r
    for r in (
        # Blacksmithing
        RecipeDef(
            recipe_id="forge_bronze_shortsword",
            name="Forge Bronze Shortsword",
            profession=ProfessionType.BLACKSMITHING,
            min_skill=1,
            station="forge",
            ingredients=(("copper_ore", 4), ("linen_scrap", 1)),
            output_item_id="bronze_shortsword",
            gold_fee=15,
        ),
        RecipeDef(
            recipe_id="forge_steel_broadsword",
            name="Forge Steel Broadsword",
            profession=ProfessionType.BLACKSMITHING,
            min_skill=25,
            station="forge",
            ingredients=(("iron_ore", 5), ("obsidian_flux", 2)),
            output_item_id="steel_broadsword",
            gold_fee=60,
        ),
        RecipeDef(
            recipe_id="forge_warden_chainmail",
            name="Forge Warden Chainmail",
            profession=ProfessionType.BLACKSMITHING,
            min_skill=28,
            station="forge",
            ingredients=(("iron_ore", 6), ("thick_leather", 2)),
            output_item_id="warden_chainmail",
            gold_fee=75,
        ),
        RecipeDef(
            recipe_id="forge_flamebrand",
            name="Forge Flamebrand Greatsword",
            profession=ProfessionType.BLACKSMITHING,
            min_skill=52,
            station="forge",
            ingredients=(("mythril_ore", 4), ("cinder_core", 3), ("obsidian_flux", 2)),
            output_item_id="flamebrand_greatsword",
            gold_fee=220,
        ),
        RecipeDef(
            recipe_id="forge_sentinel_plate",
            name="Forge Sentinel Platemail",
            profession=ProfessionType.BLACKSMITHING,
            min_skill=68,
            station="forge",
            ingredients=(("mythril_ore", 6), ("ember_crystal", 2), ("thick_leather", 3)),
            output_item_id="sentinel_platemail",
            gold_fee=380,
        ),
        # Alchemy
        RecipeDef(
            recipe_id="brew_crimson_vial",
            name="Brew Crimson Healing Vial",
            profession=ProfessionType.ALCHEMY,
            min_skill=1,
            station="alchemy_table",
            ingredients=(("sunleaf_herb", 2), ("meadow_pollen", 1)),
            output_item_id="crimson_vial",
            output_qty=2,
            gold_fee=5,
        ),
        RecipeDef(
            recipe_id="brew_amber_draught",
            name="Brew Amber Draught",
            profession=ProfessionType.ALCHEMY,
            min_skill=24,
            station="alchemy_table",
            ingredients=(("moonpetal", 2), ("sunleaf_herb", 2)),
            output_item_id="amber_draught",
            output_qty=2,
            gold_fee=25,
        ),
        RecipeDef(
            recipe_id="brew_starlight_infusion",
            name="Brew Starlight Mana Infusion",
            profession=ProfessionType.ALCHEMY,
            min_skill=30,
            station="alchemy_table",
            ingredients=(("moonpetal", 2), ("frostbloom", 1)),
            output_item_id="starlight_infusion",
            output_qty=2,
            gold_fee=35,
        ),
        RecipeDef(
            recipe_id="brew_sunspire_elixir",
            name="Brew Sunspire Elixir",
            profession=ProfessionType.ALCHEMY,
            min_skill=58,
            station="alchemy_table",
            ingredients=(("frostbloom", 2), ("cinder_core", 1), ("moonpetal", 2)),
            output_item_id="sunspire_elixir",
            output_qty=1,
            gold_fee=120,
        ),
        # Runecraft
        RecipeDef(
            recipe_id="etch_vigor_rune",
            name="Etch Rune of Vigor",
            profession=ProfessionType.RUNECRAFT,
            min_skill=12,
            station="rune_altar",
            ingredients=(("blank_runestone", 1), ("timber_fang", 2), ("copper_ore", 2)),
            output_item_id="vigor_rune",
            gold_fee=40,
        ),
        RecipeDef(
            recipe_id="etch_precision_rune",
            name="Etch Rune of Precision",
            profession=ProfessionType.RUNECRAFT,
            min_skill=18,
            station="rune_altar",
            ingredients=(("blank_runestone", 1), ("timber_fang", 2), ("iron_ore", 2)),
            output_item_id="precision_rune",
            gold_fee=50,
        ),
        RecipeDef(
            recipe_id="etch_mindfire_rune",
            name="Etch Rune of Mindfire",
            profession=ProfessionType.RUNECRAFT,
            min_skill=40,
            station="rune_altar",
            ingredients=(("blank_runestone", 2), ("cinder_core", 2), ("moonpetal", 2)),
            output_item_id="mindfire_rune",
            gold_fee=110,
        ),
        RecipeDef(
            recipe_id="etch_frostward_rune",
            name="Etch Rune of the Hearthfire",
            profession=ProfessionType.RUNECRAFT,
            min_skill=48,
            station="rune_altar",
            ingredients=(("blank_runestone", 2), ("glacier_shard", 2), ("ember_crystal", 1)),
            output_item_id="frostward_rune",
            gold_fee=160,
        ),
        # Cooking
        RecipeDef(
            recipe_id="cook_hearth_stew",
            name="Cook Spiced Hearth Stew",
            profession=ProfessionType.COOKING,
            min_skill=1,
            station="hearth",
            ingredients=(("wild_venison", 2), ("sunleaf_herb", 1)),
            output_item_id="hearth_stew",
            output_qty=2,
            gold_fee=4,
        ),
        RecipeDef(
            recipe_id="bake_frostberry_tart",
            name="Bake Frostberry Tart",
            profession=ProfessionType.COOKING,
            min_skill=22,
            station="hearth",
            ingredients=(("frostbloom", 1), ("meadow_pollen", 2)),
            output_item_id="frostberry_tart",
            output_qty=2,
            gold_fee=12,
        ),
    )
}


@dataclass
class ProfessionBook:
    """Per-character skill ranks in gathering and crafting disciplines."""

    skills: Dict[ProfessionType, int] = field(
        default_factory=lambda: {p: 1 for p in ProfessionType}
    )

    def rank(self, prof: ProfessionType) -> int:
        return int(self.skills.get(prof, 1))

    def set_rank(self, prof: ProfessionType, value: int) -> None:
        self.skills[prof] = max(1, min(MAX_PROFESSION_SKILL, int(value)))

    def try_advance(self, prof: ProfessionType, difficulty_min: int, base_chance: float, rng: random.Random) -> bool:
        cur = self.rank(prof)
        if cur >= MAX_PROFESSION_SKILL:
            return False
        over_skill = max(0, cur - difficulty_min)
        fade = max(0.08, 1.0 - over_skill / 45.0)
        if rng.random() < (base_chance * fade):
            self.skills[prof] = cur + 1
            return True
        return False

    def as_dict(self) -> Dict[str, int]:
        return {p.value: self.rank(p) for p in ProfessionType}


@dataclass(frozen=True)
class CraftResult:
    succeeded: bool
    recipe_id: str
    item_id: str
    quantity: int
    quality: CraftQuality
    gold_spent: int
    skill_advanced: bool
    reason: str = ""


def can_craft_recipe(
    recipe: RecipeDef,
    inventory: Inventory,
    prof_book: ProfessionBook,
    available_gold: int,
    available_stations: Optional[Sequence[str]] = None,
) -> Tuple[bool, str]:
    if prof_book.rank(recipe.profession) < recipe.min_skill:
        return False, "insufficient_skill"
    if available_gold < recipe.gold_fee:
        return False, "insufficient_gold"
    if available_stations is not None and recipe.station != "none" and recipe.station not in available_stations:
        return False, "missing_station"
    for iid, req_qty in recipe.ingredients:
        if inventory.count(iid) < req_qty:
            return False, f"missing_{iid}"
    if not inventory.can_carry(recipe.output_item_id, recipe.output_qty):
        return False, "overweight"
    return True, "ok"


def roll_craft_quality(skill_rank: int, min_skill: int, spirit_stat: int, rng: random.Random) -> CraftQuality:
    surplus = max(0, skill_rank - min_skill)
    masterwork_p = min(0.28, 0.02 + surplus * 0.0035 + spirit_stat * 0.0012)
    fine_p = min(0.55, 0.14 + surplus * 0.0065 + spirit_stat * 0.0020)
    r = rng.random()
    if r < masterwork_p:
        return CraftQuality.MASTERWORK
    if r < masterwork_p + fine_p:
        return CraftQuality.FINE
    return CraftQuality.STANDARD


def execute_craft(
    recipe: RecipeDef,
    inventory: Inventory,
    prof_book: ProfessionBook,
    available_gold: int,
    crafter_name: str,
    spirit_stat: int,
    rng: random.Random,
    available_stations: Optional[Sequence[str]] = None,
) -> CraftResult:
    ok, reason = can_craft_recipe(recipe, inventory, prof_book, available_gold, available_stations)
    if not ok:
        return CraftResult(False, recipe.recipe_id, recipe.output_item_id, 0, CraftQuality.STANDARD, 0, False, reason)

    for iid, req_qty in recipe.ingredients:
        inventory.remove(iid, req_qty)

    skill_now = prof_book.rank(recipe.profession)
    quality = roll_craft_quality(skill_now, recipe.min_skill, spirit_stat, rng)
    out_def = ITEM_CATALOG[recipe.output_item_id]

    if out_def.category == ItemCategory.EQUIPMENT:
        for _ in range(recipe.output_qty):
            inst = EquipmentInstance(
                item_id=recipe.output_item_id,
                durability=out_def.max_durability,
                crafter_tag=crafter_name,
                quality_bonus_pct=QUALITY_BONUS_PCT[quality],
            )
            inventory.add_instance(inst)
    else:
        inventory.add(recipe.output_item_id, recipe.output_qty)

    advanced = prof_book.try_advance(recipe.profession, recipe.min_skill, recipe.skill_gain_chance, rng)
    return CraftResult(
        succeeded=True,
        recipe_id=recipe.recipe_id,
        item_id=recipe.output_item_id,
        quantity=recipe.output_qty,
        quality=quality,
        gold_spent=recipe.gold_fee,
        skill_advanced=advanced,
        reason="crafted",
    )


def harvest_resource_node(
    template: ResourceNodeTemplate,
    inventory: Inventory,
    prof_book: ProfessionBook,
    rng: random.Random,
) -> Tuple[List[Tuple[str, int]], bool]:
    """Harvest one charge from a gathering node, returning `(items_gained, skill_advanced)`."""
    if prof_book.rank(template.profession) < template.min_skill:
        return [], False

    gained: List[Tuple[str, int]] = []
    skill_bonus = max(0, prof_book.rank(template.profession) - template.min_skill) * 0.003
    for iid, base_prob, min_q, max_q in template.yields:
        if rng.random() <= min(0.99, base_prob + skill_bonus):
            qty = rng.randint(min_q, max_q)
            if inventory.add(iid, qty):
                gained.append((iid, qty))

    if not gained:
        fallback_iid = template.yields[0][0]
        if inventory.add(fallback_iid, 1):
            gained.append((fallback_iid, 1))

    advanced = prof_book.try_advance(template.profession, template.min_skill, 0.45, rng)
    return gained, advanced


def salvage_equipment(inst: EquipmentInstance, inventory: Inventory, rng: random.Random) -> List[Tuple[str, int]]:
    """Break down an unwanted equipment piece into crafting materials."""
    defn = inst.definition()
    yields: List[Tuple[str, int]] = []
    if defn.npc_buy >= 4000:
        primary = "mythril_ore"
    elif defn.npc_buy >= 1200:
        primary = "iron_ore"
    else:
        primary = "copper_ore"

    qty = 1 + (1 if inst.upgrade_level >= 3 else 0) + (1 if rng.random() < 0.35 else 0)
    if inventory.add(primary, qty):
        yields.append((primary, qty))

    if inst.upgrade_level >= 5 and rng.random() < 0.40:
        if inventory.add("obsidian_flux", 1):
            yields.append(("obsidian_flux", 1))
    return yields
