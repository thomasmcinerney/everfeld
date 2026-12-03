"""Cooperative party formation, role balance, loot distribution, and persistent player guilds."""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from everfeld.items import ITEM_CATALOG, EquipSlot, Inventory, ItemCategory
from everfeld.stats import CharacterClass
from everfeld.world import Coord


class PartyLootMode(str, Enum):
    ROUND_ROBIN = "round_robin"
    NEED_BEFORE_GREED = "need_before_greed"
    FREE_FOR_ALL = "free_for_all"


class PartyRole(str, Enum):
    TANK = "tank"
    HEALER = "healer"
    DPS = "dps"


def default_party_role_for_class(char_class: CharacterClass, archetype_role: str = "") -> PartyRole:
    if archetype_role == "tank":
        return PartyRole.TANK
    if archetype_role == "healer" or char_class == CharacterClass.CLERIC:
        return PartyRole.HEALER
    if char_class == CharacterClass.WARRIOR and archetype_role != "melee_dps":
        return PartyRole.TANK
    return PartyRole.DPS


@dataclass
class Party:
    """Up to 5 characters adventuring together with proximity XP sharing and loot rules."""

    party_id: str
    leader_char_id: str
    loot_mode: PartyLootMode = PartyLootMode.ROUND_ROBIN
    created_tick: int = 0
    member_roles: Dict[str, PartyRole] = field(default_factory=dict)
    _rr_index: int = 0

    MAX_MEMBERS = 5

    @property
    def member_ids(self) -> List[str]:
        return list(self.member_roles.keys())

    def size(self) -> int:
        return len(self.member_roles)

    def is_full(self) -> bool:
        return len(self.member_roles) >= self.MAX_MEMBERS

    def add_member(self, char_id: str, role: PartyRole) -> bool:
        if char_id in self.member_roles:
            return True
        if self.is_full():
            return False
        self.member_roles[char_id] = role
        return True

    def remove_member(self, char_id: str) -> bool:
        if char_id not in self.member_roles:
            return False
        del self.member_roles[char_id]
        if self.leader_char_id == char_id and self.member_roles:
            self.leader_char_id = next(iter(self.member_roles.keys()))
        return True

    def has_trinity_roles(self) -> bool:
        roles = set(self.member_roles.values())
        return PartyRole.TANK in roles and PartyRole.HEALER in roles and PartyRole.DPS in roles

    def members_within_range(
        self,
        origin_map: str,
        origin_pos: Coord,
        char_locations: Mapping[str, Tuple[str, Coord]],
        max_distance: int = 18,
    ) -> List[str]:
        nearby: List[str] = []
        for cid in self.member_roles:
            loc = char_locations.get(cid)
            if loc is None:
                continue
            cmap, cpos = loc
            if cmap != origin_map:
                continue
            if abs(cpos[0] - origin_pos[0]) + abs(cpos[1] - origin_pos[1]) <= max_distance:
                nearby.append(cid)
        return nearby

    def choose_loot_recipient(
        self,
        item_id: str,
        eligible_char_ids: Sequence[str],
        char_classes: Mapping[str, CharacterClass],
        rng: random.Random,
    ) -> str:
        if not eligible_char_ids:
            return self.leader_char_id
        if len(eligible_char_ids) == 1 or self.loot_mode == PartyLootMode.FREE_FOR_ALL:
            return eligible_char_ids[0]

        if self.loot_mode == PartyLootMode.ROUND_ROBIN:
            pick = eligible_char_ids[self._rr_index % len(eligible_char_ids)]
            self._rr_index += 1
            return pick

        # NEED_BEFORE_GREED: check weapon/armor affinity for classes
        defn = ITEM_CATALOG.get(item_id)
        if defn is not None and defn.category == ItemCategory.EQUIPMENT:
            needers: List[str] = []
            for cid in eligible_char_ids:
                ccls = char_classes.get(cid, CharacterClass.RECRUIT)
                if _class_needs_equipment(ccls, defn.equip_slot, defn.weapon_type, defn.spell_focus):
                    needers.append(cid)
            if needers:
                return rng.choice(needers)

        return rng.choice(list(eligible_char_ids))


def _class_needs_equipment(
    char_class: CharacterClass,
    slot: EquipSlot,
    weapon_type: str,
    spell_focus: int,
) -> bool:
    if slot != EquipSlot.WEAPON:
        if spell_focus > 0:
            return char_class in {CharacterClass.MAGE, CharacterClass.CLERIC}
        return True
    affinity = {
        CharacterClass.WARRIOR: {"sword", "greatsword", "spear", "axe"},
        CharacterClass.MAGE: {"staff"},
        CharacterClass.RANGER: {"bow", "dagger"},
        CharacterClass.CLERIC: {"mace", "staff"},
        CharacterClass.ROGUE: {"dagger", "sword"},
        CharacterClass.ARTISAN: {"axe", "mace", "sword"},
        CharacterClass.RECRUIT: {"sword", "dagger"},
    }
    return weapon_type in affinity.get(char_class, {"sword"})


class PartyRegistry:
    """Tracks active parties across the world and prevents multi-party membership."""

    def __init__(self) -> None:
        self.parties: Dict[str, Party] = {}
        self.char_to_party: Dict[str, str] = {}
        self._seq: int = 1

    def party_for(self, char_id: str) -> Optional[Party]:
        pid = self.char_to_party.get(char_id)
        return self.parties.get(pid) if pid else None

    def create_party(
        self,
        leader_char_id: str,
        leader_role: PartyRole,
        current_tick: int,
        loot_mode: PartyLootMode = PartyLootMode.ROUND_ROBIN,
    ) -> Optional[Party]:
        if leader_char_id in self.char_to_party:
            return self.party_for(leader_char_id)
        pid = f"party_{self._seq:04d}"
        self._seq += 1
        party = Party(
            party_id=pid,
            leader_char_id=leader_char_id,
            loot_mode=loot_mode,
            created_tick=current_tick,
            member_roles={leader_char_id: leader_role},
        )
        self.parties[pid] = party
        self.char_to_party[leader_char_id] = pid
        return party

    def join_party(self, party_id: str, char_id: str, role: PartyRole) -> bool:
        if char_id in self.char_to_party:
            return False
        party = self.parties.get(party_id)
        if party is None or party.is_full():
            return False
        if party.add_member(char_id, role):
            self.char_to_party[char_id] = party_id
            return True
        return False

    def leave_party(self, char_id: str) -> bool:
        pid = self.char_to_party.pop(char_id, None)
        if pid is None:
            return False
        party = self.parties.get(pid)
        if party is not None:
            party.remove_member(char_id)
            if party.size() == 0:
                del self.parties[pid]
        return True

    def disband_singletons(self) -> int:
        disbanded = 0
        for pid in list(self.parties.keys()):
            p = self.parties[pid]
            if p.size() <= 1:
                for cid in list(p.member_ids):
                    self.char_to_party.pop(cid, None)
                del self.parties[pid]
                disbanded += 1
        return disbanded


class GuildRank(str, Enum):
    INITIATE = "initiate"
    MEMBER = "member"
    OFFICER = "officer"
    LEADER = "leader"


RANK_PRIORITY: Dict[GuildRank, int] = {
    GuildRank.INITIATE: 1,
    GuildRank.MEMBER: 2,
    GuildRank.OFFICER: 3,
    GuildRank.LEADER: 4,
}

DAILY_GOLD_WITHDRAW_CAP: Dict[GuildRank, int] = {
    GuildRank.INITIATE: 0,
    GuildRank.MEMBER: 500,
    GuildRank.OFFICER: 3500,
    GuildRank.LEADER: 999_999,
}

DAILY_ITEM_WITHDRAW_CAP: Dict[GuildRank, int] = {
    GuildRank.INITIATE: 2,
    GuildRank.MEMBER: 8,
    GuildRank.OFFICER: 30,
    GuildRank.LEADER: 999,
}


@dataclass(frozen=True)
class GuildAuditEntry:
    tick: int
    actor_char_id: str
    action: str
    detail: str


@dataclass
class GuildSupplyProject:
    project_id: str
    name: str
    required_items: Dict[str, int]
    contributed_items: Dict[str, int] = field(default_factory=dict)
    completed: bool = False
    xp_bonus_pct: float = 0.0
    craft_skill_bonus: int = 0

    def contribute(self, item_id: str, qty: int) -> int:
        if self.completed or item_id not in self.required_items or qty <= 0:
            return 0
        req = self.required_items[item_id]
        cur = self.contributed_items.get(item_id, 0)
        accepted = min(qty, max(0, req - cur))
        if accepted > 0:
            self.contributed_items[item_id] = cur + accepted
            if all(self.contributed_items.get(k, 0) >= v for k, v in self.required_items.items()):
                self.completed = True
        return accepted


def default_guild_projects() -> Dict[str, GuildSupplyProject]:
    return {
        "armory_expansion": GuildSupplyProject(
            project_id="armory_expansion",
            name="Armory Forge Expansion",
            required_items={"iron_ore": 16, "copper_ore": 20},
            craft_skill_bonus=4,
        ),
        "expedition_banners": GuildSupplyProject(
            project_id="expedition_banners",
            name="Warden Expedition Banners",
            required_items={"linen_scrap": 14, "sunleaf_herb": 16},
            xp_bonus_pct=0.05,
        ),
    }


class Guild:
    """Persistent resident guild with ranks, treasury, shared item vault, upkeep, and projects."""

    MAX_AUDIT_ENTRIES = 250

    def __init__(
        self,
        guild_id: str,
        name: str,
        tag: str,
        leader_char_id: str,
        founded_tick: int = 0,
    ) -> None:
        self.guild_id = guild_id
        self.name = name
        self.tag = tag
        self.founded_tick = int(founded_tick)
        self.roster: Dict[str, GuildRank] = {leader_char_id: GuildRank.LEADER}
        self.treasury_gold: int = 0
        self.vault_stacks: Dict[str, int] = {}
        self.hall_tier: int = 1
        self.daily_upkeep_gold: int = 180
        self.upkeep_arrears: int = 0
        self.daily_gold_withdrawn: Dict[str, int] = {}
        self.daily_items_withdrawn: Dict[str, int] = {}
        self.projects: Dict[str, GuildSupplyProject] = default_guild_projects()
        self.audit_log: List[GuildAuditEntry] = []
        self._record(founded_tick, leader_char_id, "founded", f"Founded {name} [{tag}]")

    def _record(self, tick: int, actor: str, action: str, detail: str) -> None:
        self.audit_log.append(GuildAuditEntry(tick=tick, actor_char_id=actor, action=action, detail=detail))
        if len(self.audit_log) > self.MAX_AUDIT_ENTRIES:
            self.audit_log = self.audit_log[-self.MAX_AUDIT_ENTRIES :]

    def member_count(self) -> int:
        return len(self.roster)

    def rank_of(self, char_id: str) -> Optional[GuildRank]:
        return self.roster.get(char_id)

    def add_member(self, inviter_id: str, new_char_id: str, tick: int, initial_rank: GuildRank = GuildRank.INITIATE) -> bool:
        inv_rank = self.roster.get(inviter_id)
        if inv_rank is None or RANK_PRIORITY[inv_rank] < RANK_PRIORITY[GuildRank.OFFICER]:
            return False
        if new_char_id in self.roster:
            return False
        self.roster[new_char_id] = initial_rank
        self._record(tick, inviter_id, "invited", f"Added {new_char_id} as {initial_rank.value}")
        return True

    def promote_member(self, actor_id: str, target_id: str, new_rank: GuildRank, tick: int) -> bool:
        actor_rank = self.roster.get(actor_id)
        cur_rank = self.roster.get(target_id)
        if actor_rank is None or cur_rank is None:
            return False
        if RANK_PRIORITY[actor_rank] <= RANK_PRIORITY[new_rank]:
            return False
        if RANK_PRIORITY[actor_rank] <= RANK_PRIORITY[cur_rank]:
            return False
        self.roster[target_id] = new_rank
        self._record(tick, actor_id, "promoted", f"{target_id} -> {new_rank.value}")
        return True

    def remove_member(self, actor_id: str, target_id: str, tick: int) -> bool:
        if target_id not in self.roster:
            return False
        if actor_id != target_id:
            actor_rank = self.roster.get(actor_id)
            target_rank = self.roster[target_id]
            if actor_rank is None or RANK_PRIORITY[actor_rank] <= RANK_PRIORITY[target_rank]:
                return False
        was_leader = self.roster[target_id] == GuildRank.LEADER
        del self.roster[target_id]
        self._record(tick, actor_id, "removed", f"{target_id} left guild")
        if was_leader and self.roster:
            next_leader = max(self.roster.items(), key=lambda kv: RANK_PRIORITY[kv[1]])[0]
            self.roster[next_leader] = GuildRank.LEADER
        return True

    def deposit_gold(self, char_id: str, amount: int, tick: int) -> bool:
        if char_id not in self.roster or amount <= 0:
            return False
        self.treasury_gold += int(amount)
        self._record(tick, char_id, "deposit_gold", f"+{amount}g")
        return True

    def withdraw_gold(self, char_id: str, amount: int, tick: int) -> int:
        rank = self.roster.get(char_id)
        if rank is None or amount <= 0 or self.treasury_gold <= 0:
            return 0
        cap = DAILY_GOLD_WITHDRAW_CAP[rank]
        used = self.daily_gold_withdrawn.get(char_id, 0)
        allowed = min(int(amount), self.treasury_gold, max(0, cap - used))
        if allowed <= 0:
            return 0
        self.treasury_gold -= allowed
        self.daily_gold_withdrawn[char_id] = used + allowed
        self._record(tick, char_id, "withdraw_gold", f"-{allowed}g")
        return allowed

    def deposit_item(self, char_id: str, inventory: Inventory, item_id: str, qty: int, tick: int) -> bool:
        if char_id not in self.roster or qty <= 0:
            return False
        defn = ITEM_CATALOG.get(item_id)
        if defn is None or defn.category == ItemCategory.EQUIPMENT:
            return False
        if not inventory.remove(item_id, qty):
            return False
        self.vault_stacks[item_id] = self.vault_stacks.get(item_id, 0) + int(qty)
        self._record(tick, char_id, "deposit_item", f"{item_id} x{qty}")
        return True

    def withdraw_item(self, char_id: str, inventory: Inventory, item_id: str, qty: int, tick: int) -> int:
        rank = self.roster.get(char_id)
        if rank is None or qty <= 0:
            return 0
        have = self.vault_stacks.get(item_id, 0)
        if have <= 0:
            return 0
        cap = DAILY_ITEM_WITHDRAW_CAP[rank]
        used = self.daily_items_withdrawn.get(char_id, 0)
        take = min(int(qty), have, max(0, cap - used))
        while take > 0 and not inventory.can_carry(item_id, take):
            take -= 1
        if take <= 0:
            return 0
        if take == have:
            del self.vault_stacks[item_id]
        else:
            self.vault_stacks[item_id] = have - take
        inventory.add(item_id, take)
        self.daily_items_withdrawn[char_id] = used + take
        self._record(tick, char_id, "withdraw_item", f"{item_id} x{take}")
        return take

    def contribute_from_inventory(
        self,
        char_id: str,
        inventory: Inventory,
        project_id: str,
        item_id: str,
        qty: int,
        tick: int,
    ) -> int:
        if char_id not in self.roster:
            return 0
        proj = self.projects.get(project_id)
        if proj is None or proj.completed:
            return 0
        have = inventory.count(item_id)
        offer = min(have, int(qty))
        if offer <= 0:
            return 0
        accepted = proj.contribute(item_id, offer)
        if accepted > 0:
            inventory.remove(item_id, accepted)
            self._record(tick, char_id, "project_contribute", f"{project_id}:{item_id} x{accepted}")
        return accepted

    def process_daily_cycle(self, tick: int) -> int:
        """Reset daily withdrawal counters and pay guild hall upkeep from treasury.

        Returns exact gold paid to the upkeep sink.
        """
        self.daily_gold_withdrawn.clear()
        self.daily_items_withdrawn.clear()
        due = self.daily_upkeep_gold * self.hall_tier + self.upkeep_arrears
        paid = min(self.treasury_gold, due)
        self.treasury_gold -= paid
        self.upkeep_arrears = max(0, due - paid)
        if paid > 0:
            self._record(tick, "system", "upkeep_paid", f"-{paid}g")
        return paid

    def active_bonuses(self) -> Tuple[float, int]:
        """Return `(xp_bonus_pct, craft_skill_bonus)` when upkeep is not in arrears."""
        if self.upkeep_arrears > 0:
            return 0.0, 0
        xp_b = 0.02 * self.hall_tier
        craft_b = 0
        for proj in self.projects.values():
            if proj.completed:
                xp_b += proj.xp_bonus_pct
                craft_b += proj.craft_skill_bonus
        return round(xp_b, 4), craft_b


class GuildRegistry:
    """World-level directory of guilds and character guild memberships."""

    def __init__(self) -> None:
        self.guilds: Dict[str, Guild] = {}
        self.char_to_guild: Dict[str, str] = {}

    def guild_for(self, char_id: str) -> Optional[Guild]:
        gid = self.char_to_guild.get(char_id)
        return self.guilds.get(gid) if gid else None

    def create_guild(self, guild_id: str, name: str, tag: str, leader_char_id: str, tick: int = 0) -> Optional[Guild]:
        if guild_id in self.guilds or leader_char_id in self.char_to_guild:
            return None
        guild = Guild(guild_id=guild_id, name=name, tag=tag, leader_char_id=leader_char_id, founded_tick=tick)
        self.guilds[guild_id] = guild
        self.char_to_guild[leader_char_id] = guild_id
        return guild

    def enroll_member(
        self,
        guild_id: str,
        inviter_id: str,
        new_char_id: str,
        tick: int = 0,
        rank: GuildRank = GuildRank.MEMBER,
    ) -> bool:
        if new_char_id in self.char_to_guild:
            return False
        guild = self.guilds.get(guild_id)
        if guild is None:
            return False
        if guild.add_member(inviter_id, new_char_id, tick, initial_rank=rank):
            self.char_to_guild[new_char_id] = guild_id
            return True
        return False

    def total_treasury_gold(self) -> int:
        return sum(g.treasury_gold for g in self.guilds.values())
