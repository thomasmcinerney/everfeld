"""Item catalog, equipment instances, durability, rune socketing, blacksmith forging, and inventory."""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, Iterable, List, Mapping, Optional, Tuple

from everfeld.stats import Element, StatName

MAX_UPGRADE_LEVEL = 10
SAFE_UPGRADE_CAP = 4


class ItemCategory(str, Enum):
    CONSUMABLE = "consumable"
    EQUIPMENT = "equipment"
    RUNE = "rune"
    MATERIAL = "material"
    TROPHY = "trophy"


class ItemRarity(str, Enum):
    COMMON = "common"
    UNCOMMON = "uncommon"
    RARE = "rare"
    EPIC = "epic"
    RELIC = "relic"


class EquipSlot(str, Enum):
    NONE = "none"
    WEAPON = "weapon"
    OFFHAND = "offhand"
    HELM = "helm"
    ARMOR = "armor"
    CLOAK = "cloak"
    BOOTS = "boots"
    RING = "ring"


WEARABLE_SLOTS: Tuple[EquipSlot, ...] = (
    EquipSlot.WEAPON,
    EquipSlot.OFFHAND,
    EquipSlot.HELM,
    EquipSlot.ARMOR,
    EquipSlot.CLOAK,
    EquipSlot.BOOTS,
    EquipSlot.RING,
)


@dataclass(frozen=True)
class ItemDef:
    item_id: str
    name: str
    category: ItemCategory
    rarity: ItemRarity
    npc_buy: int
    npc_sell: int
    reference_worth: int  # QA floor reference only; never exposed to simulated player pricing.
    weight: int
    equip_slot: EquipSlot = EquipSlot.NONE
    weapon_type: str = "sword"
    is_ranged: bool = False
    attack_power: int = 0
    spell_focus: int = 0
    armor: int = 0
    magic_resist: int = 0
    weapon_speed: int = 125
    element: Element = Element.PHYSICAL
    rune_sockets: int = 0
    max_durability: int = 100
    heal_hp: int = 0
    restore_mana: int = 0
    restore_stamina: int = 0
    haste_pct: float = 0.0
    stat_bonuses: Tuple[Tuple[StatName, int], ...] = ()
    chill_ward: bool = False
    min_level: int = 1


ITEM_CATALOG: Dict[str, ItemDef] = {
    it.item_id: it
    for it in (
        # Consumables & food
        ItemDef("crimson_vial", "Crimson Healing Vial", ItemCategory.CONSUMABLE, ItemRarity.COMMON, 45, 22, 40, 4, heal_hp=280),
        ItemDef("amber_draught", "Amber Draught", ItemCategory.CONSUMABLE, ItemRarity.UNCOMMON, 320, 160, 295, 7, heal_hp=1150, min_level=20),
        ItemDef("sunspire_elixir", "Sunspire Elixir", ItemCategory.CONSUMABLE, ItemRarity.RARE, 1100, 550, 1020, 9, heal_hp=3200, restore_mana=380, min_level=50),
        ItemDef("azure_tonic", "Azure Mana Tonic", ItemCategory.CONSUMABLE, ItemRarity.COMMON, 75, 35, 68, 4, restore_mana=190),
        ItemDef("starlight_infusion", "Starlight Mana Infusion", ItemCategory.CONSUMABLE, ItemRarity.UNCOMMON, 420, 210, 390, 6, restore_mana=680, min_level=25),
        ItemDef("swiftfoot_brew", "Swiftfoot Brew", ItemCategory.CONSUMABLE, ItemRarity.UNCOMMON, 680, 340, 640, 6, haste_pct=0.14, restore_stamina=60, min_level=15),
        ItemDef("hearth_stew", "Spiced Hearth Stew", ItemCategory.CONSUMABLE, ItemRarity.COMMON, 90, 45, 85, 5, heal_hp=420, restore_stamina=80),
        ItemDef("frostberry_tart", "Frostberry Tart", ItemCategory.CONSUMABLE, ItemRarity.UNCOMMON, 260, 130, 250, 4, restore_mana=420, haste_pct=0.06),
        # Gathering materials & crafting reagents
        ItemDef("copper_ore", "Copper Ore", ItemCategory.MATERIAL, ItemRarity.COMMON, 30, 15, 28, 3),
        ItemDef("iron_ore", "Iron Ore", ItemCategory.MATERIAL, ItemRarity.COMMON, 65, 32, 62, 4),
        ItemDef("mythril_ore", "Mythril Ore", ItemCategory.MATERIAL, ItemRarity.RARE, 380, 190, 440, 5),
        ItemDef("obsidian_flux", "Obsidian Forge Flux", ItemCategory.MATERIAL, ItemRarity.UNCOMMON, 240, 120, 230, 2),
        ItemDef("ember_crystal", "Ember Temper Crystal", ItemCategory.MATERIAL, ItemRarity.RARE, 900, 450, 950, 3),
        ItemDef("sunleaf_herb", "Sunleaf Herb", ItemCategory.MATERIAL, ItemRarity.COMMON, 26, 13, 24, 1),
        ItemDef("moonpetal", "Moonpetal Blossom", ItemCategory.MATERIAL, ItemRarity.UNCOMMON, 110, 55, 125, 1),
        ItemDef("frostbloom", "Glacial Frostbloom", ItemCategory.MATERIAL, ItemRarity.RARE, 340, 170, 390, 1),
        ItemDef("linen_scrap", "Woven Linen", ItemCategory.MATERIAL, ItemRarity.COMMON, 28, 14, 25, 2),
        ItemDef("thick_leather", "Cured Beast Leather", ItemCategory.MATERIAL, ItemRarity.UNCOMMON, 95, 47, 105, 3),
        ItemDef("blank_runestone", "Blank Runestone", ItemCategory.MATERIAL, ItemRarity.UNCOMMON, 180, 90, 175, 2),
        ItemDef("wild_venison", "Wild Venison Cut", ItemCategory.MATERIAL, ItemRarity.COMMON, 34, 17, 30, 3),
        # Monster trophies
        ItemDef("meadow_pollen", "Meadow Pollen", ItemCategory.TROPHY, ItemRarity.COMMON, 22, 11, 16, 1),
        ItemDef("timber_fang", "Timber Wolf Fang", ItemCategory.TROPHY, ItemRarity.COMMON, 58, 29, 48, 2),
        ItemDef("cinder_core", "Smoldering Cinder Core", ItemCategory.TROPHY, ItemRarity.UNCOMMON, 310, 155, 480, 4),
        ItemDef("glacier_shard", "Glacier Heart Shard", ItemCategory.TROPHY, ItemRarity.RARE, 540, 270, 790, 4),
        ItemDef("crypt_sigil", "Ancient Crypt Sigil", ItemCategory.TROPHY, ItemRarity.RARE, 690, 345, 980, 3),
        ItemDef("abyssal_essence", "Abyssal Essence", ItemCategory.TROPHY, ItemRarity.EPIC, 1400, 700, 2900, 5),
        # Socketable Runes
        ItemDef(
            "vigor_rune",
            "Rune of Vigor",
            ItemCategory.RUNE,
            ItemRarity.UNCOMMON,
            600,
            300,
            850,
            1,
            stat_bonuses=((StatName.VITALITY, 4), (StatName.STRENGTH, 2)),
        ),
        ItemDef(
            "precision_rune",
            "Rune of Precision",
            ItemCategory.RUNE,
            ItemRarity.UNCOMMON,
            650,
            325,
            920,
            1,
            stat_bonuses=((StatName.DEXTERITY, 5), (StatName.AGILITY, 2)),
        ),
        ItemDef(
            "mindfire_rune",
            "Rune of Mindfire",
            ItemCategory.RUNE,
            ItemRarity.RARE,
            1100,
            550,
            1650,
            1,
            stat_bonuses=((StatName.INTELLECT, 6), (StatName.SPIRIT, 3)),
        ),
        ItemDef(
            "frostward_rune",
            "Rune of the Hearthfire",
            ItemCategory.RUNE,
            ItemRarity.RARE,
            1400,
            700,
            2400,
            1,
            stat_bonuses=((StatName.VITALITY, 3), (StatName.SPIRIT, 4)),
            chill_ward=True,
        ),
        ItemDef(
            "abyssal_edge_rune",
            "Rune of the Abyss",
            ItemCategory.RUNE,
            ItemRarity.EPIC,
            2600,
            1300,
            4800,
            1,
            stat_bonuses=((StatName.STRENGTH, 7), (StatName.AGILITY, 5)),
        ),
        # Weapons
        ItemDef(
            "bronze_shortsword",
            "Bronze Shortsword",
            ItemCategory.EQUIPMENT,
            ItemRarity.COMMON,
            420,
            210,
            380,
            14,
            equip_slot=EquipSlot.WEAPON,
            weapon_type="sword",
            attack_power=26,
            weapon_speed=132,
            rune_sockets=1,
            max_durability=90,
            min_level=1,
        ),
        ItemDef(
            "iron_dirk",
            "Balanced Iron Dirk",
            ItemCategory.EQUIPMENT,
            ItemRarity.COMMON,
            480,
            240,
            440,
            9,
            equip_slot=EquipSlot.WEAPON,
            weapon_type="dagger",
            attack_power=22,
            weapon_speed=146,
            rune_sockets=1,
            max_durability=85,
            stat_bonuses=((StatName.AGILITY, 2),),
            min_level=1,
        ),
        ItemDef(
            "ashwood_bow",
            "Ashwood Longbow",
            ItemCategory.EQUIPMENT,
            ItemRarity.COMMON,
            520,
            260,
            480,
            12,
            equip_slot=EquipSlot.WEAPON,
            weapon_type="bow",
            is_ranged=True,
            attack_power=28,
            weapon_speed=130,
            rune_sockets=1,
            max_durability=85,
            stat_bonuses=((StatName.DEXTERITY, 2),),
            min_level=1,
        ),
        ItemDef(
            "apprentice_staff",
            "Rowan Apprentice Staff",
            ItemCategory.EQUIPMENT,
            ItemRarity.COMMON,
            500,
            250,
            460,
            11,
            equip_slot=EquipSlot.WEAPON,
            weapon_type="staff",
            attack_power=12,
            spell_focus=32,
            weapon_speed=118,
            rune_sockets=1,
            max_durability=85,
            stat_bonuses=((StatName.INTELLECT, 3),),
            min_level=1,
        ),
        ItemDef(
            "steel_broadsword",
            "Tempered Steel Broadsword",
            ItemCategory.EQUIPMENT,
            ItemRarity.UNCOMMON,
            1850,
            925,
            1950,
            18,
            equip_slot=EquipSlot.WEAPON,
            weapon_type="sword",
            attack_power=58,
            weapon_speed=130,
            rune_sockets=2,
            max_durability=120,
            stat_bonuses=((StatName.STRENGTH, 4), (StatName.VITALITY, 2)),
            min_level=22,
        ),
        ItemDef(
            "flamebrand_greatsword",
            "Flamebrand Greatsword",
            ItemCategory.EQUIPMENT,
            ItemRarity.RARE,
            4600,
            2300,
            5800,
            28,
            equip_slot=EquipSlot.WEAPON,
            weapon_type="greatsword",
            attack_power=108,
            weapon_speed=118,
            element=Element.FIRE,
            rune_sockets=2,
            max_durability=145,
            stat_bonuses=((StatName.STRENGTH, 8), (StatName.VITALITY, 4)),
            min_level=45,
        ),
        ItemDef(
            "windseeker_recurved",
            "Windseeker Recurved Bow",
            ItemCategory.EQUIPMENT,
            ItemRarity.RARE,
            4400,
            2200,
            5500,
            14,
            equip_slot=EquipSlot.WEAPON,
            weapon_type="bow",
            is_ranged=True,
            attack_power=96,
            weapon_speed=138,
            element=Element.STORM,
            rune_sockets=2,
            max_durability=130,
            stat_bonuses=((StatName.DEXTERITY, 8), (StatName.AGILITY, 5)),
            min_level=42,
        ),
        ItemDef(
            "solstice_scepter",
            "Solstice Archmage Scepter",
            ItemCategory.EQUIPMENT,
            ItemRarity.RARE,
            4800,
            2400,
            6100,
            13,
            equip_slot=EquipSlot.WEAPON,
            weapon_type="staff",
            attack_power=26,
            spell_focus=115,
            weapon_speed=122,
            element=Element.RADIANT,
            rune_sockets=2,
            max_durability=125,
            stat_bonuses=((StatName.INTELLECT, 9), (StatName.SPIRIT, 5)),
            min_level=45,
        ),
        ItemDef(
            "nightfall_stiletto",
            "Nightfall Stiletto",
            ItemCategory.EQUIPMENT,
            ItemRarity.RARE,
            4300,
            2150,
            5400,
            10,
            equip_slot=EquipSlot.WEAPON,
            weapon_type="dagger",
            attack_power=88,
            weapon_speed=152,
            element=Element.SHADOW,
            rune_sockets=2,
            max_durability=120,
            stat_bonuses=((StatName.AGILITY, 8), (StatName.STRENGTH, 5)),
            min_level=42,
        ),
        ItemDef(
            "forgefather_greataxe",
            "Forgefather Greataxe",
            ItemCategory.EQUIPMENT,
            ItemRarity.EPIC,
            8200,
            4100,
            11500,
            30,
            equip_slot=EquipSlot.WEAPON,
            weapon_type="axe",
            attack_power=145,
            weapon_speed=120,
            element=Element.FIRE,
            rune_sockets=3,
            max_durability=170,
            stat_bonuses=((StatName.STRENGTH, 11), (StatName.DEXTERITY, 5)),
            min_level=68,
        ),
        # Offhands, Helms, Armors, Cloaks, Boots, Rings
        ItemDef(
            "oak_buckler",
            "Reinforced Oak Buckler",
            ItemCategory.EQUIPMENT,
            ItemRarity.COMMON,
            360,
            180,
            340,
            12,
            equip_slot=EquipSlot.OFFHAND,
            armor=14,
            magic_resist=6,
            rune_sockets=1,
            max_durability=100,
        ),
        ItemDef(
            "aegis_tower_shield",
            "Bastion Tower Shield",
            ItemCategory.EQUIPMENT,
            ItemRarity.RARE,
            3900,
            1950,
            4900,
            26,
            equip_slot=EquipSlot.OFFHAND,
            armor=46,
            magic_resist=24,
            rune_sockets=1,
            max_durability=160,
            stat_bonuses=((StatName.VITALITY, 6), (StatName.SPIRIT, 3)),
            min_level=40,
        ),
        ItemDef(
            "quilted_jerkin",
            "Quilted Scout Jerkin",
            ItemCategory.EQUIPMENT,
            ItemRarity.COMMON,
            450,
            225,
            410,
            14,
            equip_slot=EquipSlot.ARMOR,
            armor=18,
            magic_resist=10,
            rune_sockets=1,
            max_durability=100,
        ),
        ItemDef(
            "warden_chainmail",
            "Warden Steel Chainmail",
            ItemCategory.EQUIPMENT,
            ItemRarity.UNCOMMON,
            2100,
            1050,
            2250,
            24,
            equip_slot=EquipSlot.ARMOR,
            armor=42,
            magic_resist=18,
            rune_sockets=1,
            max_durability=135,
            stat_bonuses=((StatName.VITALITY, 4),),
            min_level=24,
        ),
        ItemDef(
            "sentinel_platemail",
            "Sentinel Heavy Platemail",
            ItemCategory.EQUIPMENT,
            ItemRarity.EPIC,
            7800,
            3900,
            10800,
            36,
            equip_slot=EquipSlot.ARMOR,
            armor=84,
            magic_resist=38,
            rune_sockets=2,
            max_durability=180,
            stat_bonuses=((StatName.VITALITY, 9), (StatName.STRENGTH, 5)),
            min_level=65,
        ),
        ItemDef(
            "scholar_vestments",
            "Archivist Silk Vestments",
            ItemCategory.EQUIPMENT,
            ItemRarity.RARE,
            3800,
            1900,
            4700,
            10,
            equip_slot=EquipSlot.ARMOR,
            armor=28,
            magic_resist=52,
            spell_focus=18,
            rune_sockets=2,
            max_durability=115,
            stat_bonuses=((StatName.INTELLECT, 6), (StatName.SPIRIT, 5)),
            min_level=38,
        ),
        ItemDef(
            "iron_sallet",
            "Iron Sallet Helm",
            ItemCategory.EQUIPMENT,
            ItemRarity.UNCOMMON,
            1200,
            600,
            1250,
            10,
            equip_slot=EquipSlot.HELM,
            armor=18,
            magic_resist=8,
            rune_sockets=1,
            max_durability=110,
            stat_bonuses=((StatName.VITALITY, 3),),
            min_level=15,
        ),
        ItemDef(
            "dreadlord_crown",
            "Crown of the Sovereign",
            ItemCategory.EQUIPMENT,
            ItemRarity.RELIC,
            14000,
            7000,
            24000,
            12,
            equip_slot=EquipSlot.HELM,
            armor=36,
            magic_resist=44,
            spell_focus=24,
            attack_power=20,
            rune_sockets=2,
            max_durability=190,
            stat_bonuses=((StatName.STRENGTH, 6), (StatName.INTELLECT, 6), (StatName.SPIRIT, 6)),
            min_level=75,
        ),
        ItemDef(
            "traveler_cloak",
            "Weatherproof Traveler Cloak",
            ItemCategory.EQUIPMENT,
            ItemRarity.COMMON,
            380,
            190,
            350,
            7,
            equip_slot=EquipSlot.CLOAK,
            armor=9,
            magic_resist=12,
            rune_sockets=1,
            max_durability=95,
            stat_bonuses=((StatName.AGILITY, 2),),
        ),
        ItemDef(
            "frostweave_mantle",
            "Frostweave Mantle",
            ItemCategory.EQUIPMENT,
            ItemRarity.RARE,
            3200,
            1600,
            4100,
            8,
            equip_slot=EquipSlot.CLOAK,
            armor=20,
            magic_resist=34,
            rune_sockets=1,
            max_durability=125,
            stat_bonuses=((StatName.SPIRIT, 5), (StatName.AGILITY, 4)),
            min_level=35,
        ),
        ItemDef(
            "strider_boots",
            "Strider Leather Boots",
            ItemCategory.EQUIPMENT,
            ItemRarity.UNCOMMON,
            980,
            490,
            1040,
            8,
            equip_slot=EquipSlot.BOOTS,
            armor=14,
            magic_resist=10,
            max_durability=110,
            stat_bonuses=((StatName.AGILITY, 4), (StatName.DEXTERITY, 2)),
            min_level=12,
        ),
        ItemDef(
            "signet_of_focus",
            "Silver Signet of Focus",
            ItemCategory.EQUIPMENT,
            ItemRarity.RARE,
            2800,
            1400,
            3600,
            2,
            equip_slot=EquipSlot.RING,
            attack_power=10,
            spell_focus=14,
            rune_sockets=1,
            max_durability=150,
            stat_bonuses=((StatName.DEXTERITY, 5), (StatName.SPIRIT, 4)),
            min_level=28,
        ),
    )
}


@dataclass
class EquipmentInstance:
    item_id: str
    upgrade_level: int = 0
    durability: int = 100
    socketed_runes: List[str] = field(default_factory=list)
    crafter_tag: str = ""
    quality_bonus_pct: float = 0.0

    def definition(self) -> ItemDef:
        return ITEM_CATALOG[self.item_id]

    def is_broken(self) -> bool:
        return self.durability <= 0

    def durability_scale(self) -> float:
        if self.durability <= 0:
            return 0.15
        defn = self.definition()
        if self.durability < max(10, int(defn.max_durability * 0.2)):
            return 0.75
        return 1.0

    def effective_attack_power(self) -> int:
        defn = self.definition()
        if defn.attack_power <= 0:
            return 0
        up_bonus = self.upgrade_level * 6 + max(0, self.upgrade_level - SAFE_UPGRADE_CAP) ** 2 * 3
        raw = (defn.attack_power + up_bonus) * (1.0 + self.quality_bonus_pct) * self.durability_scale()
        return max(1, int(round(raw)))

    def effective_spell_focus(self) -> int:
        defn = self.definition()
        if defn.spell_focus <= 0:
            return 0
        up_bonus = self.upgrade_level * 6 + max(0, self.upgrade_level - SAFE_UPGRADE_CAP) ** 2 * 3
        raw = (defn.spell_focus + up_bonus) * (1.0 + self.quality_bonus_pct) * self.durability_scale()
        return max(1, int(round(raw)))

    def effective_armor(self) -> int:
        defn = self.definition()
        if defn.armor <= 0:
            return 0
        up_bonus = self.upgrade_level * 3 + max(0, self.upgrade_level - SAFE_UPGRADE_CAP) * 2
        raw = (defn.armor + up_bonus) * (1.0 + self.quality_bonus_pct) * self.durability_scale()
        return max(0, int(round(raw)))

    def effective_magic_resist(self) -> int:
        defn = self.definition()
        if defn.magic_resist <= 0:
            return 0
        up_bonus = self.upgrade_level * 2 + max(0, self.upgrade_level - SAFE_UPGRADE_CAP) * 2
        raw = (defn.magic_resist + up_bonus) * (1.0 + self.quality_bonus_pct) * self.durability_scale()
        return max(0, int(round(raw)))

    def combined_stat_bonuses(self) -> Dict[StatName, int]:
        out: Dict[StatName, int] = {}
        if self.is_broken():
            return out
        for st, val in self.definition().stat_bonuses:
            out[st] = out.get(st, 0) + int(val)
        for rune_id in self.socketed_runes:
            r_def = ITEM_CATALOG.get(rune_id)
            if r_def is not None:
                for st, val in r_def.stat_bonuses:
                    out[st] = out.get(st, 0) + int(val)
        return out

    def has_chill_ward(self) -> bool:
        if self.is_broken():
            return False
        if self.definition().chill_ward:
            return True
        return any(ITEM_CATALOG.get(rid) and ITEM_CATALOG[rid].chill_ward for rid in self.socketed_runes)

    def can_socket_rune(self, rune_id: str) -> bool:
        r_def = ITEM_CATALOG.get(rune_id)
        if r_def is None or r_def.category != ItemCategory.RUNE:
            return False
        return len(self.socketed_runes) < self.definition().rune_sockets

    def socket_rune(self, rune_id: str) -> bool:
        if not self.can_socket_rune(rune_id):
            return False
        self.socketed_runes.append(rune_id)
        return True

    def repair_cost_gold(self) -> int:
        defn = self.definition()
        missing = max(0, defn.max_durability - self.durability)
        if missing == 0:
            return 0
        per_point = max(1.0, defn.npc_buy * 0.0035 * (1.0 + self.upgrade_level * 0.12))
        return max(1, int(round(missing * per_point)))

    def apply_wear(self, points: int = 1) -> None:
        self.durability = max(0, self.durability - max(0, int(points)))

    def repair_full(self) -> int:
        cost = self.repair_cost_gold()
        self.durability = self.definition().max_durability
        return cost


FORGE_SUCCESS_RATES: Dict[int, float] = {
    0: 1.00,  # +0 -> +1
    1: 1.00,  # +1 -> +2
    2: 1.00,  # +2 -> +3
    3: 1.00,  # +3 -> +4 (SAFE_UPGRADE_CAP)
    4: 0.72,  # +4 -> +5
    5: 0.56,  # +5 -> +6
    6: 0.42,  # +6 -> +7
    7: 0.28,  # +7 -> +8
    8: 0.18,  # +8 -> +9
    9: 0.10,  # +9 -> +10
}


def forge_upgrade_fee_and_reagent(inst: EquipmentInstance) -> Tuple[int, str]:
    """Return `(gold_fee, required_material_id)` to attempt upgrading `inst` by +1."""
    cur = inst.upgrade_level
    defn = inst.definition()
    reagent = "obsidian_flux" if cur < SAFE_UPGRADE_CAP else "ember_crystal"
    fee = int(120 + defn.npc_buy * 0.08 + (cur + 1) ** 2 * 55)
    return fee, reagent


def attempt_forge_upgrade(
    inst: EquipmentInstance,
    rng: random.Random,
    artisan_bonus: float = 0.0,
) -> Tuple[bool, bool]:
    """Attempt to temper `inst` by +1.

    Returns `(succeeded, destroyed_on_failure)`. Failures above `SAFE_UPGRADE_CAP` can shatter the item.
    """
    if inst.upgrade_level >= MAX_UPGRADE_LEVEL:
        return False, False
    base_prob = FORGE_SUCCESS_RATES.get(inst.upgrade_level, 0.05)
    prob = min(0.98, base_prob + max(0.0, min(0.15, artisan_bonus)))
    if rng.random() < prob:
        inst.upgrade_level += 1
        return True, False

    if inst.upgrade_level >= SAFE_UPGRADE_CAP:
        # Higher tiers risk shattering; mid tiers step down by 1 if not shattered
        shatter_prob = 0.35 + (inst.upgrade_level - SAFE_UPGRADE_CAP) * 0.12
        if rng.random() < shatter_prob:
            return False, True
        inst.upgrade_level = max(SAFE_UPGRADE_CAP, inst.upgrade_level - 1)
    return False, False


class Inventory:
    """Stackable bag items, individual equipment instances, and equipped loadout."""

    def __init__(self, max_weight: int = 1200) -> None:
        self.max_weight: int = int(max_weight)
        self.stacks: Dict[str, int] = {}
        self.gear_bag: List[EquipmentInstance] = []
        self.equipped: Dict[EquipSlot, EquipmentInstance] = {}

    def count(self, item_id: str) -> int:
        if item_id in self.stacks:
            return int(self.stacks[item_id])
        return sum(1 for g in self.gear_bag if g.item_id == item_id)

    def current_weight(self) -> int:
        w = 0
        for iid, qty in self.stacks.items():
            defn = ITEM_CATALOG.get(iid)
            if defn:
                w += defn.weight * int(qty)
        for g in self.gear_bag:
            w += g.definition().weight
        for g in self.equipped.values():
            w += g.definition().weight
        return w

    def can_carry(self, item_id: str, qty: int = 1) -> bool:
        defn = ITEM_CATALOG.get(item_id)
        if defn is None or qty <= 0:
            return False
        return (self.current_weight() + defn.weight * qty) <= self.max_weight

    def add(self, item_id: str, qty: int = 1) -> bool:
        defn = ITEM_CATALOG.get(item_id)
        if defn is None or qty <= 0:
            return False
        if not self.can_carry(item_id, qty):
            return False
        if defn.category == ItemCategory.EQUIPMENT:
            for _ in range(qty):
                self.gear_bag.append(
                    EquipmentInstance(item_id=item_id, durability=defn.max_durability)
                )
        else:
            self.stacks[item_id] = self.stacks.get(item_id, 0) + int(qty)
        return True

    def add_instance(self, inst: EquipmentInstance) -> bool:
        if (self.current_weight() + inst.definition().weight) > self.max_weight:
            return False
        self.gear_bag.append(inst)
        return True

    def remove(self, item_id: str, qty: int = 1) -> bool:
        if qty <= 0:
            return True
        if item_id in self.stacks:
            cur = self.stacks[item_id]
            if cur < qty:
                return False
            if cur == qty:
                del self.stacks[item_id]
            else:
                self.stacks[item_id] = cur - qty
            return True

        matching = [i for i, g in enumerate(self.gear_bag) if g.item_id == item_id]
        if len(matching) < qty:
            return False
        for idx in reversed(matching[:qty]):
            self.gear_bag.pop(idx)
        return True

    def equip_best_for_slot(self, slot: EquipSlot, level: int) -> Optional[EquipmentInstance]:
        candidates = [
            (idx, g)
            for idx, g in enumerate(self.gear_bag)
            if g.definition().equip_slot == slot and g.definition().min_level <= level
        ]
        if not candidates:
            return self.equipped.get(slot)

        def score(inst: EquipmentInstance) -> int:
            d = inst.definition()
            return (
                inst.effective_attack_power() * 3
                + inst.effective_spell_focus() * 3
                + inst.effective_armor() * 2
                + inst.effective_magic_resist() * 2
                + d.npc_buy // 40
            )

        best_idx, best_inst = max(candidates, key=lambda pair: score(pair[1]))
        current = self.equipped.get(slot)
        if current is not None and score(current) >= score(best_inst):
            return current

        self.gear_bag.pop(best_idx)
        if current is not None:
            self.gear_bag.append(current)
        self.equipped[slot] = best_inst
        return best_inst

    def equip_instance(self, bag_index: int, level: int) -> bool:
        if bag_index < 0 or bag_index >= len(self.gear_bag):
            return False
        inst = self.gear_bag[bag_index]
        slot = inst.definition().equip_slot
        if slot == EquipSlot.NONE or inst.definition().min_level > level:
            return False
        self.gear_bag.pop(bag_index)
        prev = self.equipped.get(slot)
        if prev is not None:
            self.gear_bag.append(prev)
        self.equipped[slot] = inst
        return True

    def socket_available_runes(self) -> int:
        """Socket any loose runes in `stacks` into open sockets on equipped items."""
        socketed_count = 0
        rune_ids = [iid for iid in list(self.stacks.keys()) if ITEM_CATALOG[iid].category == ItemCategory.RUNE]
        for rid in rune_ids:
            while self.stacks.get(rid, 0) > 0:
                placed = False
                for slot in WEARABLE_SLOTS:
                    eq = self.equipped.get(slot)
                    if eq is not None and eq.can_socket_rune(rid):
                        eq.socket_rune(rid)
                        self.remove(rid, 1)
                        socketed_count += 1
                        placed = True
                        break
                if not placed:
                    break
        return socketed_count

    def aggregate_equipped_stats(self) -> Dict[str, object]:
        bonuses: Dict[StatName, int] = {}
        weapon_power = 14
        spell_focus = 8
        armor = 4
        magic_resist = 3
        weapon_speed = 126
        weapon_type = "sword"
        weapon_element = Element.PHYSICAL
        is_ranged = False
        chill_ward = False

        for slot, inst in self.equipped.items():
            for st, val in inst.combined_stat_bonuses().items():
                bonuses[st] = bonuses.get(st, 0) + val
            armor += inst.effective_armor()
            magic_resist += inst.effective_magic_resist()
            if inst.has_chill_ward():
                chill_ward = True
            if slot == EquipSlot.WEAPON:
                d = inst.definition()
                weapon_power = max(8, inst.effective_attack_power())
                spell_focus += inst.effective_spell_focus()
                weapon_speed = d.weapon_speed
                weapon_type = d.weapon_type
                weapon_element = d.element
                is_ranged = d.is_ranged
            else:
                weapon_power += inst.effective_attack_power()
                spell_focus += inst.effective_spell_focus()

        return {
            "stat_bonuses": bonuses,
            "weapon_power": weapon_power,
            "spell_focus": spell_focus,
            "armor": armor,
            "magic_resist": magic_resist,
            "weapon_speed": weapon_speed,
            "weapon_type": weapon_type,
            "weapon_element": weapon_element,
            "is_ranged": is_ranged,
            "chill_ward": chill_ward,
        }

    def total_repair_cost(self) -> int:
        return sum(inst.repair_cost_gold() for inst in self.equipped.values())

    def repair_all_equipped(self) -> int:
        return sum(inst.repair_full() for inst in self.equipped.values())

    def sellable_surplus_items(self) -> List[Tuple[str, int]]:
        """Return `(item_id, qty)` of trophies and excess materials suitable for selling or stalls."""
        out: List[Tuple[str, int]] = []
        for iid, qty in self.stacks.items():
            defn = ITEM_CATALOG.get(iid)
            if defn is None or qty <= 0:
                continue
            if defn.category == ItemCategory.TROPHY:
                out.append((iid, qty))
            elif defn.category == ItemCategory.RUNE and qty >= 1:
                out.append((iid, qty))
            elif defn.category == ItemCategory.MATERIAL and qty > 6:
                out.append((iid, qty - 6))
        return out
