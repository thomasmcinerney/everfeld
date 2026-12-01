"""Original item, equipment, card, and street-worth catalog plus inventory management."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List, Optional, Tuple

from everfeld.stats import Element, StatName


class ItemCategory(str, Enum):
    CONSUMABLE = "consumable"
    EQUIPMENT = "equipment"
    CARD = "card"
    LOOT = "loot"


class EquipSlot(str, Enum):
    NONE = "none"
    WEAPON = "weapon"
    ARMOR = "armor"
    GARMENT = "garment"
    HEADGEAR = "headgear"


@dataclass(frozen=True)
class ItemDef:
    item_id: str
    name: str
    category: ItemCategory
    npc_buy: int
    npc_sell: int
    worth: int  # QA street-value floor reference; never readable by simulated players.
    weight: int
    slots: int = 0
    equip_slot: EquipSlot = EquipSlot.NONE
    weapon_type: str = "dagger"
    atk: int = 0
    matk: int = 0
    defense: int = 0
    base_aspd: int = 160
    element: Element = Element.NEUTRAL
    heal_hp: int = 0
    haste_pct: float = 0.0
    stat_bonuses: Tuple[Tuple[StatName, int], ...] = ()
    unfrozen: bool = False


ITEM_CATALOG: Dict[str, ItemDef] = {
    item.item_id: item
    for item in (
        # Consumables
        ItemDef("crimson_vial", "Crimson Vial", ItemCategory.CONSUMABLE, 50, 25, 45, 7, heal_hp=320),
        ItemDef("amber_draught", "Amber Draught", ItemCategory.CONSUMABLE, 550, 275, 500, 15, heal_hp=1450),
        ItemDef("celerity_tonic", "Celerity Tonic", ItemCategory.CONSUMABLE, 1500, 750, 1400, 10, haste_pct=0.15),
        # Loot drops
        ItemDef("meadow_fluff", "Meadow Fluff", ItemCategory.LOOT, 20, 10, 12, 1),
        ItemDef("cinder_core", "Cinder Core", ItemCategory.LOOT, 400, 200, 650, 4),
        ItemDef("abyssal_shard", "Abyssal Shard", ItemCategory.LOOT, 1200, 600, 3500, 5),
        # Weapons
        ItemDef("iron_dirk", "Iron Dirk", ItemCategory.EQUIPMENT, 800, 400, 700, 40, slots=2, equip_slot=EquipSlot.WEAPON, weapon_type="dagger", atk=65, base_aspd=168),
        ItemDef("flamebrand", "Flamebrand", ItemCategory.EQUIPMENT, 8500, 4250, 18000, 90, slots=2, equip_slot=EquipSlot.WEAPON, weapon_type="sword", atk=145, base_aspd=162, element=Element.FIRE),
        ItemDef("tideblade", "Tideblade", ItemCategory.EQUIPMENT, 8500, 4250, 19500, 90, slots=2, equip_slot=EquipSlot.WEAPON, weapon_type="sword", atk=145, base_aspd=162, element=Element.WATER),
        ItemDef("halberd_prime", "Halberd Prime", ItemCategory.EQUIPMENT, 12000, 6000, 28000, 150, slots=2, equip_slot=EquipSlot.WEAPON, weapon_type="spear", atk=185, base_aspd=156),
        ItemDef("ashwood_bow", "Ashwood Bow", ItemCategory.EQUIPMENT, 6000, 3000, 14000, 60, slots=2, equip_slot=EquipSlot.WEAPON, weapon_type="bow", atk=130, base_aspd=164, stat_bonuses=((StatName.DEX, 5),)),
        ItemDef("aether_rod", "Aether Rod", ItemCategory.EQUIPMENT, 7500, 3750, 16000, 50, slots=2, equip_slot=EquipSlot.WEAPON, weapon_type="staff", atk=40, matk=175, base_aspd=154, stat_bonuses=((StatName.INT, 6), (StatName.DEX, 4))),
        ItemDef("forge_cleaver", "Forge Cleaver", ItemCategory.EQUIPMENT, 9000, 4500, 20000, 140, slots=2, equip_slot=EquipSlot.WEAPON, weapon_type="axe", atk=170, base_aspd=155),
        # Armor & Headgears
        ItemDef("linen_tunic", "Linen Tunic", ItemCategory.EQUIPMENT, 600, 300, 500, 30, slots=1, equip_slot=EquipSlot.ARMOR, defense=20),
        ItemDef("templar_mail", "Templar Mail", ItemCategory.EQUIPMENT, 14000, 7000, 42000, 120, slots=1, equip_slot=EquipSlot.ARMOR, defense=68, stat_bonuses=((StatName.VIT, 6),)),
        ItemDef("wool_muffler", "Wool Muffler", ItemCategory.EQUIPMENT, 5000, 2500, 25000, 40, slots=1, equip_slot=EquipSlot.GARMENT, defense=28, stat_bonuses=((StatName.AGI, 4),)),
        ItemDef("dreadlord_crown", "Dreadlord Crown", ItemCategory.EQUIPMENT, 50000, 25000, 450000, 50, slots=1, equip_slot=EquipSlot.HEADGEAR, defense=40, stat_bonuses=((StatName.STR, 10), (StatName.INT, 10), (StatName.DEX, 8))),
        # Monster Cards (tiered / high-worth tradeable endgame goods)
        ItemDef("sprout_card", "Sproutling Card", ItemCategory.CARD, 100, 50, 4500, 1, equip_slot=EquipSlot.ARMOR, stat_bonuses=((StatName.VIT, 3),)),
        ItemDef("cinderhound_card", "Cinderhound Card", ItemCategory.CARD, 100, 50, 38000, 1, equip_slot=EquipSlot.WEAPON, atk=25, stat_bonuses=((StatName.STR, 4),)),
        ItemDef("frostward_card", "Frostward Card", ItemCategory.CARD, 100, 50, 95000, 1, equip_slot=EquipSlot.ARMOR, unfrozen=True),
        ItemDef("abyssal_knight_card", "Abyssal Knight Card", ItemCategory.CARD, 100, 50, 180000, 1, equip_slot=EquipSlot.WEAPON, atk=45),
    )
}


@dataclass
class ItemStack:
    uid: str
    item_id: str
    qty: int = 1
    refine: int = 0
    cards: Tuple[str, ...] = ()

    @property
    def definition(self) -> ItemDef:
        return ITEM_CATALOG[self.item_id]

    def display_name(self) -> str:
        prefix = f"+{self.refine} " if self.refine > 0 else ""
        suffix = f" [{len(self.cards)}/{self.definition.slots}]" if self.definition.slots > 0 else ""
        return f"{prefix}{self.definition.name}{suffix}"


@dataclass
class Inventory:
    zeny: int = 0
    stacks: List[ItemStack] = field(default_factory=list)
    equipped: Dict[EquipSlot, str] = field(default_factory=dict)  # slot -> stack uid
    _seq: int = 0

    def _next_uid(self, prefix: str) -> str:
        self._seq += 1
        return f"{prefix}_{self._seq}"

    def total_weight(self) -> int:
        return sum(st.definition.weight * st.qty for st in self.stacks)

    def count_item(self, item_id: str) -> int:
        return sum(st.qty for st in self.stacks if st.item_id == item_id)

    def add(self, item_id: str, qty: int = 1, refine: int = 0, cards: Tuple[str, ...] = (), uid_prefix: str = "itm") -> ItemStack:
        defn = ITEM_CATALOG[item_id]
        if defn.category in {ItemCategory.CONSUMABLE, ItemCategory.LOOT} and refine == 0 and not cards:
            for st in self.stacks:
                if st.item_id == item_id:
                    st.qty += qty
                    return st
        stack = ItemStack(self._next_uid(uid_prefix), item_id, qty=qty, refine=refine, cards=cards)
        self.stacks.append(stack)
        return stack

    def remove_qty(self, item_id: str, qty: int = 1) -> int:
        removed = 0
        kept: List[ItemStack] = []
        for st in self.stacks:
            if st.item_id == item_id and removed < qty and st.uid not in self.equipped.values():
                take = min(st.qty, qty - removed)
                st.qty -= take
                removed += take
            if st.qty > 0:
                kept.append(st)
        self.stacks = kept
        return removed

    def remove_uid(self, uid: str) -> Optional[ItemStack]:
        for idx, st in enumerate(self.stacks):
            if st.uid == uid:
                for slot, eq_uid in list(self.equipped.items()):
                    if eq_uid == uid:
                        self.equipped.pop(slot, None)
                return self.stacks.pop(idx)
        return None

    def equip(self, uid: str) -> bool:
        target = next((s for s in self.stacks if s.uid == uid), None)
        if target is None or target.definition.equip_slot == EquipSlot.NONE:
            return False
        self.equipped[target.definition.equip_slot] = uid
        return True

    def equipped_item(self, slot: EquipSlot) -> Optional[ItemStack]:
        uid = self.equipped.get(slot)
        if uid is None:
            return None
        return next((s for s in self.stacks if s.uid == uid), None)

    def slot_card(self, equip_uid: str, card_uid: str) -> bool:
        eq = next((s for s in self.stacks if s.uid == equip_uid), None)
        card = next((s for s in self.stacks if s.uid == card_uid), None)
        if eq is None or card is None or card.definition.category != ItemCategory.CARD:
            return False
        if len(eq.cards) >= eq.definition.slots:
            return False
        if card.definition.equip_slot not in {EquipSlot.NONE, eq.definition.equip_slot}:
            return False
        eq.cards = eq.cards + (card.item_id,)
        card.qty -= 1
        if card.qty <= 0:
            self.remove_uid(card.uid)
        return True
