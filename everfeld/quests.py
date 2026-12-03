"""Quest chains, repeatable contracts, objective tracking, and faction reputation standings."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from everfeld.items import ITEM_CATALOG, Inventory


class FactionId(str, Enum):
    HAVEN_GUARD = "haven_guard"
    MERCHANT_LEAGUE = "merchant_league"
    IRON_FORGE = "iron_forge"
    WARDENS_CIRCLE = "wardens_circle"


ALL_FACTIONS: Tuple[FactionId, ...] = tuple(FactionId)


class ReputationTier(str, Enum):
    NEUTRAL = "neutral"
    FRIENDLY = "friendly"
    HONORED = "honored"
    REVERED = "revered"
    EXALTED = "exalted"


REPUTATION_THRESHOLDS: Tuple[Tuple[ReputationTier, int], ...] = (
    (ReputationTier.EXALTED, 14000),
    (ReputationTier.REVERED, 7000),
    (ReputationTier.HONORED, 3000),
    (ReputationTier.FRIENDLY, 1000),
    (ReputationTier.NEUTRAL, 0),
)

TIER_MERCHANT_DISCOUNT: Dict[ReputationTier, float] = {
    ReputationTier.NEUTRAL: 0.00,
    ReputationTier.FRIENDLY: 0.03,
    ReputationTier.HONORED: 0.06,
    ReputationTier.REVERED: 0.10,
    ReputationTier.EXALTED: 0.15,
}


def reputation_tier_for_points(points: int) -> ReputationTier:
    pts = max(0, int(points))
    for tier, threshold in REPUTATION_THRESHOLDS:
        if pts >= threshold:
            return tier
    return ReputationTier.NEUTRAL


@dataclass
class FactionLedger:
    """Tracks standing points across all major Everfeld factions for one character."""

    standings: Dict[FactionId, int] = field(
        default_factory=lambda: {f: 0 for f in ALL_FACTIONS}
    )

    def points(self, faction: FactionId) -> int:
        return int(self.standings.get(faction, 0))

    def tier(self, faction: FactionId) -> ReputationTier:
        return reputation_tier_for_points(self.points(faction))

    def add_standing(self, faction: FactionId, delta: int) -> Tuple[ReputationTier, ReputationTier]:
        before = self.tier(faction)
        updated = max(0, min(25000, self.points(faction) + int(delta)))
        self.standings[faction] = updated
        after = self.tier(faction)
        return before, after

    def best_merchant_discount(self) -> float:
        league_tier = self.tier(FactionId.MERCHANT_LEAGUE)
        guard_tier = self.tier(FactionId.HAVEN_GUARD)
        return max(TIER_MERCHANT_DISCOUNT[league_tier], TIER_MERCHANT_DISCOUNT[guard_tier] * 0.5)

    def forge_fee_discount(self) -> float:
        forge_tier = self.tier(FactionId.IRON_FORGE)
        return TIER_MERCHANT_DISCOUNT[forge_tier]

    def as_dict(self) -> Dict[str, int]:
        return {f.value: self.points(f) for f in ALL_FACTIONS}

    @classmethod
    def from_dict(cls, raw: Mapping[str, int]) -> FactionLedger:
        ledger = cls()
        for f in ALL_FACTIONS:
            if f.value in raw:
                ledger.standings[f] = max(0, int(raw[f.value]))
        return ledger


class ObjectiveType(str, Enum):
    SLAY = "slay"
    GATHER = "gather"
    CRAFT = "craft"
    VISIT_ZONE = "visit_zone"
    DELIVER_ITEM = "deliver_item"
    CLEAR_DUNGEON = "clear_dungeon"


@dataclass(frozen=True)
class QuestObjective:
    objective_id: str
    kind: ObjectiveType
    target_id: str
    required_count: int
    description: str


@dataclass(frozen=True)
class QuestDef:
    quest_id: str
    title: str
    giver_npc_id: str
    min_level: int
    faction: FactionId
    reputation_reward: int
    gold_reward: int
    base_xp_reward: int
    mastery_xp_reward: int
    objectives: Tuple[QuestObjective, ...]
    item_rewards: Tuple[Tuple[str, int], ...] = ()
    prerequisite_quest_id: Optional[str] = None
    is_repeatable: bool = False
    cooldown_ticks: int = 0


QUEST_CATALOG: Dict[str, QuestDef] = {
    q.quest_id: q
    for q in (
        QuestDef(
            quest_id="meadow_patrol_1",
            title="Clearing the Sunmeadow",
            giver_npc_id="npc_quartermaster",
            min_level=1,
            faction=FactionId.HAVEN_GUARD,
            reputation_reward=250,
            gold_reward=140,
            base_xp_reward=240,
            mastery_xp_reward=130,
            objectives=(
                QuestObjective("slay_sprites", ObjectiveType.SLAY, "meadow_sprite", 5, "Defeat 5 Meadow Sprites"),
                QuestObjective("visit_sunmeadow", ObjectiveType.VISIT_ZONE, "sunmeadow", 1, "Patrol Sunmeadow Plains"),
            ),
            item_rewards=(("crimson_vial", 4), ("hearth_stew", 2)),
        ),
        QuestDef(
            quest_id="meadow_patrol_2",
            title="Horns on the Horizon",
            giver_npc_id="npc_quartermaster",
            min_level=8,
            prerequisite_quest_id="meadow_patrol_1",
            faction=FactionId.HAVEN_GUARD,
            reputation_reward=350,
            gold_reward=280,
            base_xp_reward=540,
            mastery_xp_reward=310,
            objectives=(
                QuestObjective("slay_stags", ObjectiveType.SLAY, "sun_stag", 6, "Cull 6 Sunhorn Stags"),
                QuestObjective("deliver_venison", ObjectiveType.DELIVER_ITEM, "wild_venison", 2, "Bring 2 Wild Venison Cuts"),
            ),
            item_rewards=(("oak_buckler", 1), ("azure_tonic", 3)),
        ),
        QuestDef(
            quest_id="herbalist_primer",
            title="Remedies for the Infirmary",
            giver_npc_id="npc_healer",
            min_level=3,
            faction=FactionId.WARDENS_CIRCLE,
            reputation_reward=260,
            gold_reward=160,
            base_xp_reward=290,
            mastery_xp_reward=160,
            objectives=(
                QuestObjective("gather_sunleaf", ObjectiveType.GATHER, "sunleaf_herb", 4, "Harvest 4 Sunleaf Herbs"),
                QuestObjective("brew_vials", ObjectiveType.CRAFT, "crimson_vial", 2, "Brew 2 Crimson Healing Vials"),
            ),
            item_rewards=(("azure_tonic", 4),),
        ),
        QuestDef(
            quest_id="apprentice_anvil",
            title="Sparks at the Anvil",
            giver_npc_id="npc_smith",
            min_level=5,
            faction=FactionId.IRON_FORGE,
            reputation_reward=300,
            gold_reward=210,
            base_xp_reward=360,
            mastery_xp_reward=200,
            objectives=(
                QuestObjective("mine_copper", ObjectiveType.GATHER, "copper_ore", 4, "Mine 4 Copper Ore"),
                QuestObjective("forge_blade", ObjectiveType.CRAFT, "bronze_shortsword", 1, "Forge a Bronze Shortsword"),
            ),
            item_rewards=(("iron_sallet", 1), ("obsidian_flux", 2)),
        ),
        QuestDef(
            quest_id="whisperwood_scouts",
            title="Shadows in Whisperwood",
            giver_npc_id="npc_quartermaster",
            min_level=18,
            prerequisite_quest_id="meadow_patrol_2",
            faction=FactionId.WARDENS_CIRCLE,
            reputation_reward=480,
            gold_reward=520,
            base_xp_reward=1350,
            mastery_xp_reward=820,
            objectives=(
                QuestObjective("visit_whisperwood", ObjectiveType.VISIT_ZONE, "whisperwood", 1, "Scout Whisperwood Thicket"),
                QuestObjective("slay_prowlers", ObjectiveType.SLAY, "timber_prowler", 7, "Slay 7 Timber Prowlers"),
                QuestObjective("slay_shamans", ObjectiveType.SLAY, "briar_shaman", 4, "Defeat 4 Briar Thornweavers"),
            ),
            item_rewards=(("strider_boots", 1), ("amber_draught", 3)),
        ),
        QuestDef(
            quest_id="runescribe_initiation",
            title="Inscribing the First Stone",
            giver_npc_id="npc_runes",
            min_level=16,
            faction=FactionId.MERCHANT_LEAGUE,
            reputation_reward=420,
            gold_reward=440,
            base_xp_reward=1100,
            mastery_xp_reward=680,
            objectives=(
                QuestObjective("deliver_fangs", ObjectiveType.DELIVER_ITEM, "timber_fang", 2, "Deliver 2 Timber Wolf Fangs"),
                QuestObjective("etch_vigor", ObjectiveType.CRAFT, "vigor_rune", 1, "Etch 1 Rune of Vigor"),
            ),
            item_rewards=(("blank_runestone", 3), ("starlight_infusion", 2)),
        ),
        QuestDef(
            quest_id="cinder_expedition",
            title="Into the Cinder Cavern",
            giver_npc_id="npc_smith",
            min_level=38,
            prerequisite_quest_id="apprentice_anvil",
            faction=FactionId.IRON_FORGE,
            reputation_reward=700,
            gold_reward=1150,
            base_xp_reward=4200,
            mastery_xp_reward=2500,
            objectives=(
                QuestObjective("visit_cinder", ObjectiveType.VISIT_ZONE, "cinder_cavern", 1, "Enter Cinder Cavern"),
                QuestObjective("slay_stalkers", ObjectiveType.SLAY, "cinder_stalker", 8, "Slay 8 Cinder Stalkers"),
                QuestObjective("mine_iron", ObjectiveType.GATHER, "iron_ore", 6, "Mine 6 Iron Ore"),
            ),
            item_rewards=(("steel_broadsword", 1), ("ember_crystal", 2)),
        ),
        QuestDef(
            quest_id="ember_vault_delve",
            title="Sealing the Ember Vault",
            giver_npc_id="npc_quartermaster",
            min_level=40,
            prerequisite_quest_id="cinder_expedition",
            faction=FactionId.HAVEN_GUARD,
            reputation_reward=950,
            gold_reward=1850,
            base_xp_reward=6800,
            mastery_xp_reward=4100,
            objectives=(
                QuestObjective("clear_ember", ObjectiveType.CLEAR_DUNGEON, "ember_vault", 1, "Clear the Ember Vault dungeon"),
            ),
            item_rewards=(("signet_of_focus", 1), ("sunspire_elixir", 2)),
        ),
        QuestDef(
            quest_id="frostpeak_watch",
            title="Wings Over Frostpeak",
            giver_npc_id="npc_waystone",
            min_level=54,
            prerequisite_quest_id="whisperwood_scouts",
            faction=FactionId.WARDENS_CIRCLE,
            reputation_reward=900,
            gold_reward=2100,
            base_xp_reward=9200,
            mastery_xp_reward=5600,
            objectives=(
                QuestObjective("visit_frostpeak", ObjectiveType.VISIT_ZONE, "frostpeak_pass", 1, "Reach Frostpeak Pass"),
                QuestObjective("slay_wyverns", ObjectiveType.SLAY, "rime_wyvern", 6, "Slay 6 Rime Wyverns"),
                QuestObjective("gather_frostbloom", ObjectiveType.GATHER, "frostbloom", 3, "Gather 3 Glacial Frostblooms"),
            ),
            item_rewards=(("frostweave_mantle", 1), ("frostward_rune", 1)),
        ),
        QuestDef(
            quest_id="crypt_reclamation",
            title="Relics of the Sunken Crypt",
            giver_npc_id="npc_healer",
            min_level=64,
            prerequisite_quest_id="frostpeak_watch",
            faction=FactionId.WARDENS_CIRCLE,
            reputation_reward=1150,
            gold_reward=2900,
            base_xp_reward=14500,
            mastery_xp_reward=8800,
            objectives=(
                QuestObjective("slay_revenants", ObjectiveType.SLAY, "crypt_revenant", 8, "Banish 8 Crypt Revenants"),
                QuestObjective("deliver_sigils", ObjectiveType.DELIVER_ITEM, "crypt_sigil", 2, "Recover 2 Ancient Crypt Sigils"),
            ),
            item_rewards=(("scholar_vestments", 1), ("mindfire_rune", 1)),
        ),
        QuestDef(
            quest_id="abyssal_vanguard",
            title="Assault on Abyssal Keep",
            giver_npc_id="npc_quartermaster",
            min_level=78,
            prerequisite_quest_id="crypt_reclamation",
            faction=FactionId.HAVEN_GUARD,
            reputation_reward=1600,
            gold_reward=4800,
            base_xp_reward=26000,
            mastery_xp_reward=16000,
            objectives=(
                QuestObjective("visit_abyss", ObjectiveType.VISIT_ZONE, "abyssal_keep", 1, "Breach Abyssal Keep"),
                QuestObjective("slay_wardens", ObjectiveType.SLAY, "abyssal_warden", 8, "Defeat 8 Abyssal Wardens"),
                QuestObjective("clear_spire", ObjectiveType.CLEAR_DUNGEON, "abyssal_spire", 1, "Conquer the Abyssal Spire"),
            ),
            item_rewards=(("abyssal_edge_rune", 1), ("sunspire_elixir", 4)),
        ),
        # Repeatable commission contracts
        QuestDef(
            quest_id="contract_ore_supply",
            title="League Ore Commission",
            giver_npc_id="npc_merchant",
            min_level=12,
            faction=FactionId.MERCHANT_LEAGUE,
            reputation_reward=180,
            gold_reward=320,
            base_xp_reward=420,
            mastery_xp_reward=240,
            objectives=(
                QuestObjective("gather_any_ore", ObjectiveType.GATHER, "copper_ore", 5, "Mine 5 Copper Ore"),
            ),
            item_rewards=(("swiftfoot_brew", 1),),
            is_repeatable=True,
            cooldown_ticks=1200,
        ),
        QuestDef(
            quest_id="contract_cinder_cull",
            title="Guard Bounty: Cinder Cavern",
            giver_npc_id="npc_quartermaster",
            min_level=42,
            faction=FactionId.HAVEN_GUARD,
            reputation_reward=260,
            gold_reward=780,
            base_xp_reward=2400,
            mastery_xp_reward=1400,
            objectives=(
                QuestObjective("bounty_colossus", ObjectiveType.SLAY, "magma_colossus", 4, "Destroy 4 Magma Colossi"),
            ),
            item_rewards=(("amber_draught", 2),),
            is_repeatable=True,
            cooldown_ticks=1500,
        ),
        QuestDef(
            quest_id="contract_sanctum_sweep",
            title="Warden Expedition: Glacial Sanctum",
            giver_npc_id="npc_waystone",
            min_level=56,
            faction=FactionId.WARDENS_CIRCLE,
            reputation_reward=380,
            gold_reward=1350,
            base_xp_reward=5200,
            mastery_xp_reward=3100,
            objectives=(
                QuestObjective("bounty_sanctum", ObjectiveType.CLEAR_DUNGEON, "glacial_sanctum", 1, "Clear Glacial Sanctum"),
            ),
            item_rewards=(("starlight_infusion", 3),),
            is_repeatable=True,
            cooldown_ticks=1800,
        ),
    )
}


@dataclass
class ActiveQuestProgress:
    quest_id: str
    accepted_tick: int
    counts: Dict[str, int] = field(default_factory=dict)

    def definition(self) -> QuestDef:
        return QUEST_CATALOG[self.quest_id]

    def is_ready_to_turn_in(self, inventory: Optional[Inventory] = None) -> bool:
        qdef = self.definition()
        for obj in qdef.objectives:
            if obj.kind == ObjectiveType.DELIVER_ITEM:
                have = inventory.count(obj.target_id) if inventory is not None else self.counts.get(obj.objective_id, 0)
                if have < obj.required_count:
                    return False
            else:
                if self.counts.get(obj.objective_id, 0) < obj.required_count:
                    return False
        return True

    def completion_ratio(self, inventory: Optional[Inventory] = None) -> float:
        qdef = self.definition()
        if not qdef.objectives:
            return 1.0
        acc = 0.0
        for obj in qdef.objectives:
            if obj.kind == ObjectiveType.DELIVER_ITEM and inventory is not None:
                cur = min(obj.required_count, inventory.count(obj.target_id))
            else:
                cur = min(obj.required_count, self.counts.get(obj.objective_id, 0))
            acc += cur / float(max(1, obj.required_count))
        return round(acc / float(len(qdef.objectives)), 4)


@dataclass(frozen=True)
class QuestRewardSummary:
    quest_id: str
    gold_gained: int
    base_xp_gained: int
    mastery_xp_gained: int
    faction: FactionId
    reputation_gained: int
    new_tier: ReputationTier
    items_granted: Tuple[Tuple[str, int], ...]


class QuestJournal:
    """Manages active quests, completed quest history, repeatable cooldowns, and reputation."""

    MAX_ACTIVE_QUESTS = 6

    def __init__(self) -> None:
        self.active: Dict[str, ActiveQuestProgress] = {}
        self.completed_counts: Dict[str, int] = {}
        self.repeatable_ready_tick: Dict[str, int] = {}
        self.factions: FactionLedger = FactionLedger()

    def has_completed(self, quest_id: str) -> bool:
        return self.completed_counts.get(quest_id, 0) > 0

    def total_completed(self) -> int:
        return sum(self.completed_counts.values())

    def can_accept(self, quest: QuestDef, level: int, current_tick: int) -> bool:
        if quest.quest_id in self.active:
            return False
        if len(self.active) >= self.MAX_ACTIVE_QUESTS:
            return False
        if level < quest.min_level:
            return False
        if not quest.is_repeatable and self.has_completed(quest.quest_id):
            return False
        if quest.is_repeatable and current_tick < self.repeatable_ready_tick.get(quest.quest_id, 0):
            return False
        if quest.prerequisite_quest_id and not self.has_completed(quest.prerequisite_quest_id):
            return False
        return True

    def accept_quest(self, quest_id: str, level: int, current_tick: int) -> bool:
        quest = QUEST_CATALOG.get(quest_id)
        if quest is None or not self.can_accept(quest, level, current_tick):
            return False
        self.active[quest_id] = ActiveQuestProgress(
            quest_id=quest_id,
            accepted_tick=current_tick,
            counts={obj.objective_id: 0 for obj in quest.objectives},
        )
        return True

    def available_quests_for(self, level: int, current_tick: int, giver_npc_id: Optional[str] = None) -> List[QuestDef]:
        eligible: List[QuestDef] = []
        for quest in QUEST_CATALOG.values():
            if giver_npc_id is not None and quest.giver_npc_id != giver_npc_id:
                continue
            if self.can_accept(quest, level, current_tick):
                eligible.append(quest)
        eligible.sort(key=lambda q: (q.is_repeatable, q.min_level, q.quest_id))
        return eligible

    def auto_accept_eligible_quests(self, level: int, current_tick: int) -> List[str]:
        accepted: List[str] = []
        for quest in self.available_quests_for(level, current_tick):
            if len(self.active) >= self.MAX_ACTIVE_QUESTS:
                break
            if self.accept_quest(quest.quest_id, level, current_tick):
                accepted.append(quest.quest_id)
        return accepted

    def _increment_matching(self, kind: ObjectiveType, target_id: str, amount: int = 1) -> int:
        if amount <= 0:
            return 0
        progressed = 0
        for prog in self.active.values():
            qdef = prog.definition()
            for obj in qdef.objectives:
                if obj.kind == kind and obj.target_id == target_id:
                    before = prog.counts.get(obj.objective_id, 0)
                    if before < obj.required_count:
                        prog.counts[obj.objective_id] = min(obj.required_count, before + amount)
                        progressed += 1
        return progressed

    def record_kill(self, mob_id: str, count: int = 1) -> int:
        return self._increment_matching(ObjectiveType.SLAY, mob_id, count)

    def record_gather(self, item_id: str, count: int = 1) -> int:
        return self._increment_matching(ObjectiveType.GATHER, item_id, count)

    def record_craft(self, item_id: str, count: int = 1) -> int:
        return self._increment_matching(ObjectiveType.CRAFT, item_id, count)

    def record_zone_visit(self, map_id: str) -> int:
        return self._increment_matching(ObjectiveType.VISIT_ZONE, map_id, 1)

    def record_dungeon_clear(self, theme_id: str) -> int:
        return self._increment_matching(ObjectiveType.CLEAR_DUNGEON, theme_id, 1)

    def ready_quest_ids(self, inventory: Optional[Inventory] = None) -> List[str]:
        return [
            qid
            for qid, prog in self.active.items()
            if prog.is_ready_to_turn_in(inventory=inventory)
        ]

    def turn_in_quest(
        self,
        quest_id: str,
        inventory: Inventory,
        current_tick: int,
    ) -> Optional[QuestRewardSummary]:
        prog = self.active.get(quest_id)
        if prog is None or not prog.is_ready_to_turn_in(inventory=inventory):
            return None

        qdef = prog.definition()
        # Consume required delivery items first
        for obj in qdef.objectives:
            if obj.kind == ObjectiveType.DELIVER_ITEM:
                if not inventory.remove(obj.target_id, obj.required_count):
                    return None

        del self.active[quest_id]
        self.completed_counts[quest_id] = self.completed_counts.get(quest_id, 0) + 1
        if qdef.is_repeatable and qdef.cooldown_ticks > 0:
            self.repeatable_ready_tick[quest_id] = current_tick + qdef.cooldown_ticks

        _, new_tier = self.factions.add_standing(qdef.faction, qdef.reputation_reward)

        granted: List[Tuple[str, int]] = []
        for iid, qty in qdef.item_rewards:
            if iid in ITEM_CATALOG and inventory.add(iid, qty):
                granted.append((iid, qty))

        return QuestRewardSummary(
            quest_id=quest_id,
            gold_gained=qdef.gold_reward,
            base_xp_gained=qdef.base_xp_reward,
            mastery_xp_gained=qdef.mastery_xp_reward,
            faction=qdef.faction,
            reputation_gained=qdef.reputation_reward,
            new_tier=new_tier,
            items_granted=tuple(granted),
        )

    def preferred_hunting_zone_hint(self) -> Optional[str]:
        """Return a zone ID where an active quest objective can be progressed, if any."""
        mob_to_zone = {
            "meadow_sprite": "sunmeadow",
            "sun_stag": "sunmeadow",
            "timber_prowler": "whisperwood",
            "briar_shaman": "whisperwood",
            "cinder_stalker": "cinder_cavern",
            "magma_colossus": "cinder_cavern",
            "rime_wyvern": "frostpeak_pass",
            "crypt_revenant": "sunken_crypt",
            "abyssal_warden": "abyssal_keep",
        }
        item_to_zone = {
            "sunleaf_herb": "sunmeadow",
            "copper_ore": "sunmeadow",
            "iron_ore": "cinder_cavern",
            "frostbloom": "frostpeak_pass",
        }
        for prog in self.active.values():
            qdef = prog.definition()
            for obj in qdef.objectives:
                if prog.counts.get(obj.objective_id, 0) >= obj.required_count:
                    continue
                if obj.kind == ObjectiveType.VISIT_ZONE:
                    return obj.target_id
                if obj.kind == ObjectiveType.SLAY and obj.target_id in mob_to_zone:
                    return mob_to_zone[obj.target_id]
                if obj.kind == ObjectiveType.GATHER and obj.target_id in item_to_zone:
                    return item_to_zone[obj.target_id]
        return None

    def as_dict(self) -> Dict[str, object]:
        return {
            "active": {
                qid: {"accepted_tick": p.accepted_tick, "counts": dict(p.counts)}
                for qid, p in self.active.items()
            },
            "completed_counts": dict(self.completed_counts),
            "repeatable_ready_tick": dict(self.repeatable_ready_tick),
            "factions": self.factions.as_dict(),
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> QuestJournal:
        journal = cls()
        act_raw = raw.get("active", {})
        if isinstance(act_raw, Mapping):
            for qid, pdata in act_raw.items():
                if qid in QUEST_CATALOG and isinstance(pdata, Mapping):
                    cnts = pdata.get("counts", {})
                    journal.active[str(qid)] = ActiveQuestProgress(
                        quest_id=str(qid),
                        accepted_tick=int(pdata.get("accepted_tick", 0)),
                        counts={str(k): int(v) for k, v in cnts.items()} if isinstance(cnts, Mapping) else {},
                    )
        comp_raw = raw.get("completed_counts", {})
        if isinstance(comp_raw, Mapping):
            journal.completed_counts = {str(k): int(v) for k, v in comp_raw.items()}
        rep_raw = raw.get("repeatable_ready_tick", {})
        if isinstance(rep_raw, Mapping):
            journal.repeatable_ready_tick = {str(k): int(v) for k, v in rep_raw.items()}
        fac_raw = raw.get("factions", {})
        if isinstance(fac_raw, Mapping):
            journal.factions = FactionLedger.from_dict({str(k): int(v) for k, v in fac_raw.items()})
        return journal
