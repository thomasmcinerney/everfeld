"""Gold conservation ledger, town vault banking, two-party trade escrow, and Market Row stalls."""

from __future__ import annotations

import statistics
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from everfeld.items import ITEM_CATALOG, Inventory, ItemCategory
from everfeld.world import Coord, GameMap, MarketStall, StallListing


@dataclass
class GoldLedger:
    """Conservation-checked accounting of every gold coin minted or destroyed in the shard."""

    mints: Dict[str, int] = field(
        default_factory=lambda: {
            "initial_seed": 0,
            "mob_bounties": 0,
            "npc_item_sales": 0,
            "quest_rewards": 0,
            "dungeon_clears": 0,
        }
    )
    sinks: Dict[str, int] = field(
        default_factory=lambda: {
            "npc_shop_purchases": 0,
            "repair_fees": 0,
            "forge_fees": 0,
            "crafting_fees": 0,
            "waystone_tolls": 0,
            "market_taxes": 0,
            "bank_fees": 0,
            "guild_upkeep": 0,
        }
    )

    def record_mint(self, category: str, amount: int) -> None:
        if amount < 0:
            raise ValueError(f"Negative mint not allowed: {amount}")
        self.mints[category] = self.mints.get(category, 0) + int(amount)

    def record_sink(self, category: str, amount: int) -> None:
        if amount < 0:
            raise ValueError(f"Negative sink not allowed: {amount}")
        self.sinks[category] = self.sinks.get(category, 0) + int(amount)

    def total_minted(self) -> int:
        return sum(self.mints.values())

    def total_sunk(self) -> int:
        return sum(self.sinks.values())

    def expected_circulating_gold(self) -> int:
        return self.total_minted() - self.total_sunk()

    def discrepancy(self, actual_circulating_gold: int) -> int:
        return int(actual_circulating_gold) - self.expected_circulating_gold()

    def is_conserved(self, actual_circulating_gold: int) -> bool:
        return self.discrepancy(actual_circulating_gold) == 0

    def as_dict(self) -> Dict[str, object]:
        return {
            "mints": dict(self.mints),
            "sinks": dict(self.sinks),
            "total_minted": self.total_minted(),
            "total_sunk": self.total_sunk(),
            "expected_circulating": self.expected_circulating_gold(),
        }


@dataclass
class BankAccount:
    owner_id: str
    gold_balance: int = 0
    stored_stacks: Dict[str, int] = field(default_factory=dict)


class TownBank:
    """Haven Vaultkeeper banking service for gold safekeeping and material storage."""

    MAX_DISTINCT_ITEMS = 40

    def __init__(self, withdrawal_fee_rate: float = 0.01) -> None:
        self.withdrawal_fee_rate = max(0.0, min(0.10, float(withdrawal_fee_rate)))
        self.accounts: Dict[str, BankAccount] = {}

    def account_for(self, owner_id: str) -> BankAccount:
        acc = self.accounts.get(owner_id)
        if acc is None:
            acc = BankAccount(owner_id=owner_id)
            self.accounts[owner_id] = acc
        return acc

    def deposit_gold(self, owner_id: str, wallet_gold: int, amount: int) -> Tuple[int, int]:
        """Deposit `amount` from wallet into vault. Returns `(new_wallet_gold, deposited)`."""
        dep = min(max(0, int(wallet_gold)), max(0, int(amount)))
        if dep <= 0:
            return wallet_gold, 0
        acc = self.account_for(owner_id)
        acc.gold_balance += dep
        return wallet_gold - dep, dep

    def withdraw_gold(
        self,
        owner_id: str,
        wallet_gold: int,
        amount: int,
        ledger: Optional[GoldLedger] = None,
    ) -> Tuple[int, int, int]:
        """Withdraw up to `amount` from vault. Returns `(new_wallet_gold, net_received, fee_sunk)`."""
        acc = self.account_for(owner_id)
        gross = min(acc.gold_balance, max(0, int(amount)))
        if gross <= 0:
            return wallet_gold, 0, 0
        fee = int(gross * self.withdrawal_fee_rate)
        net = gross - fee
        acc.gold_balance -= gross
        if fee > 0 and ledger is not None:
            ledger.record_sink("bank_fees", fee)
        return wallet_gold + net, net, fee

    def deposit_item(self, owner_id: str, inventory: Inventory, item_id: str, qty: int) -> bool:
        defn = ITEM_CATALOG.get(item_id)
        if defn is None or defn.category == ItemCategory.EQUIPMENT or qty <= 0:
            return False
        acc = self.account_for(owner_id)
        if item_id not in acc.stored_stacks and len(acc.stored_stacks) >= self.MAX_DISTINCT_ITEMS:
            return False
        if not inventory.remove(item_id, qty):
            return False
        acc.stored_stacks[item_id] = acc.stored_stacks.get(item_id, 0) + int(qty)
        return True

    def withdraw_item(self, owner_id: str, inventory: Inventory, item_id: str, qty: int) -> int:
        acc = self.account_for(owner_id)
        have = acc.stored_stacks.get(item_id, 0)
        take = min(have, max(0, int(qty)))
        while take > 0 and not inventory.can_carry(item_id, take):
            take -= 1
        if take <= 0:
            return 0
        if take == have:
            del acc.stored_stacks[item_id]
        else:
            acc.stored_stacks[item_id] = have - take
        inventory.add(item_id, take)
        return take

    def total_vault_gold(self) -> int:
        return sum(a.gold_balance for a in self.accounts.values())


@dataclass
class TradeSide:
    char_id: str
    gold_offered: int = 0
    items_offered: Dict[str, int] = field(default_factory=dict)
    locked: bool = False
    confirmed: bool = False


class TradeEscrow:
    """Two-phase atomic peer-to-peer trade session preventing item or gold duplication."""

    def __init__(self, trade_id: str, initiator_id: str, partner_id: str) -> None:
        if initiator_id == partner_id:
            raise ValueError("Cannot open trade with self")
        self.trade_id = trade_id
        self.left = TradeSide(char_id=initiator_id)
        self.right = TradeSide(char_id=partner_id)
        self.settled: bool = False
        self.cancelled: bool = False

    def _side(self, char_id: str) -> TradeSide:
        if char_id == self.left.char_id:
            return self.left
        if char_id == self.right.char_id:
            return self.right
        raise KeyError(f"Participant {char_id} not in trade {self.trade_id}")

    def update_offer(self, char_id: str, gold: int, items: Mapping[str, int]) -> bool:
        if self.settled or self.cancelled:
            return False
        side = self._side(char_id)
        if side.locked:
            return False
        side.gold_offered = max(0, int(gold))
        side.items_offered = {
            str(iid): int(q)
            for iid, q in items.items()
            if int(q) > 0 and iid in ITEM_CATALOG and ITEM_CATALOG[iid].category != ItemCategory.EQUIPMENT
        }
        # Unlock both confirmations whenever an offer changes
        self.left.confirmed = False
        self.right.confirmed = False
        return True

    def lock(self, char_id: str) -> bool:
        if self.settled or self.cancelled:
            return False
        self._side(char_id).locked = True
        return True

    def confirm(self, char_id: str) -> bool:
        if self.settled or self.cancelled or not (self.left.locked and self.right.locked):
            return False
        self._side(char_id).confirmed = True
        return True

    def cancel(self) -> None:
        if not self.settled:
            self.cancelled = True

    def settle(
        self,
        left_inv: Inventory,
        left_gold: int,
        right_inv: Inventory,
        right_gold: int,
    ) -> Tuple[bool, int, int, str]:
        """Atomically execute the swap once both sides are locked and confirmed.

        Returns `(succeeded, new_left_gold, new_right_gold, status_reason)`.
        """
        if self.settled or self.cancelled:
            return False, left_gold, right_gold, "already_closed"
        if not (self.left.locked and self.right.locked and self.left.confirmed and self.right.confirmed):
            return False, left_gold, right_gold, "not_confirmed"
        if left_gold < self.left.gold_offered or right_gold < self.right.gold_offered:
            return False, left_gold, right_gold, "insufficient_gold"

        for iid, q in self.left.items_offered.items():
            if left_inv.count(iid) < q:
                return False, left_gold, right_gold, f"left_missing_{iid}"
        for iid, q in self.right.items_offered.items():
            if right_inv.count(iid) < q:
                return False, left_gold, right_gold, f"right_missing_{iid}"

        # Verify weight capacities after net item transfer
        left_delta_w = sum(ITEM_CATALOG[i].weight * q for i, q in self.right.items_offered.items()) - sum(
            ITEM_CATALOG[i].weight * q for i, q in self.left.items_offered.items()
        )
        right_delta_w = -left_delta_w
        if left_inv.current_weight() + left_delta_w > left_inv.max_weight:
            return False, left_gold, right_gold, "left_overweight"
        if right_inv.current_weight() + right_delta_w > right_inv.max_weight:
            return False, left_gold, right_gold, "right_overweight"

        # Commit items
        for iid, q in self.left.items_offered.items():
            left_inv.remove(iid, q)
        for iid, q in self.right.items_offered.items():
            right_inv.remove(iid, q)
        for iid, q in self.left.items_offered.items():
            right_inv.add(iid, q)
        for iid, q in self.right.items_offered.items():
            left_inv.add(iid, q)

        new_left_gold = left_gold - self.left.gold_offered + self.right.gold_offered
        new_right_gold = right_gold - self.right.gold_offered + self.left.gold_offered
        self.settled = True
        return True, new_left_gold, new_right_gold, "settled"


@dataclass(frozen=True)
class SaleRecord:
    tick: int
    seller_char_id: str
    buyer_char_id: str
    item_id: str
    qty: int
    unit_price: int
    gross_gold: int
    tax_gold: int
    net_seller_gold: int


class MarketController:
    """Manages player-run stalls on Haven's Market Row and records completed stall trades."""

    MAX_HISTORY = 2000

    def __init__(self, market_tax_rate: float = 0.03) -> None:
        self.market_tax_rate = max(0.0, min(0.20, float(market_tax_rate)))
        self.stalls_by_char: Dict[str, MarketStall] = {}
        self.occupied_cells: Dict[Tuple[str, Coord], str] = {}
        self.sales_history: List[SaleRecord] = []

    def active_stall_count(self) -> int:
        return len(self.stalls_by_char)

    def find_open_stall_cell(self, haven_map: GameMap) -> Optional[Coord]:
        for cell in haven_map.market_row_cells:
            if (haven_map.map_id, cell) not in self.occupied_cells:
                return cell
        return None

    def open_stall(
        self,
        char_id: str,
        owner_name: str,
        title: str,
        map_id: str,
        pos: Coord,
        listings: Sequence[StallListing],
        inventory: Inventory,
        current_tick: int,
    ) -> Optional[MarketStall]:
        if char_id in self.stalls_by_char:
            self.close_stall(char_id, inventory)
        if (map_id, pos) in self.occupied_cells:
            return None
        valid_listings: List[StallListing] = []
        for lst in listings:
            if lst.qty <= 0 or lst.unit_price <= 0 or lst.item_id not in ITEM_CATALOG:
                continue
            defn = ITEM_CATALOG[lst.item_id]
            if defn.category == ItemCategory.EQUIPMENT:
                continue
            take = min(lst.qty, inventory.count(lst.item_id))
            if take <= 0:
                continue
            inventory.remove(lst.item_id, take)
            valid_listings.append(
                StallListing(
                    item_id=lst.item_id,
                    qty=take,
                    unit_price=int(lst.unit_price),
                    reference_worth=int(lst.reference_worth),
                    is_joke=lst.is_joke,
                    is_typo=lst.is_typo,
                )
            )
        if not valid_listings:
            return None

        stall = MarketStall(
            char_id=char_id,
            owner_name=owner_name,
            title=title[:36],
            map_id=map_id,
            pos=pos,
            listings=valid_listings,
            opened_tick=current_tick,
        )
        self.stalls_by_char[char_id] = stall
        self.occupied_cells[(map_id, pos)] = char_id
        return stall

    def close_stall(self, char_id: str, seller_inventory: Inventory) -> bool:
        stall = self.stalls_by_char.pop(char_id, None)
        if stall is None:
            return False
        self.occupied_cells.pop((stall.map_id, stall.pos), None)
        for lst in stall.listings:
            if lst.qty > 0:
                # Force return escrowed stack back to owner's bag (temporarily lifting weight cap if needed)
                prev_max = seller_inventory.max_weight
                seller_inventory.max_weight = max(prev_max, seller_inventory.current_weight() + 10000)
                seller_inventory.add(lst.item_id, lst.qty)
                seller_inventory.max_weight = prev_max
        stall.listings.clear()
        return True

    def purchase_from_stall(
        self,
        seller_char_id: str,
        seller_inventory: Inventory,
        seller_gold: int,
        buyer_char_id: str,
        buyer_inventory: Inventory,
        buyer_gold: int,
        item_id: str,
        qty: int,
        current_tick: int,
        ledger: Optional[GoldLedger] = None,
    ) -> Tuple[Optional[SaleRecord], int, int]:
        """Buy up to `qty` of `item_id` from `seller_char_id`'s stall.

        Returns `(sale_record_or_none, updated_seller_gold, updated_buyer_gold)`.
        """
        if seller_char_id == buyer_char_id or qty <= 0:
            return None, seller_gold, buyer_gold
        stall = self.stalls_by_char.get(seller_char_id)
        if stall is None:
            return None, seller_gold, buyer_gold

        target_listing: Optional[StallListing] = None
        for lst in stall.listings:
            if lst.item_id == item_id and lst.qty > 0:
                target_listing = lst
                break
        if target_listing is None:
            return None, seller_gold, buyer_gold

        buy_qty = min(int(qty), target_listing.qty)
        while buy_qty > 0 and (
            buy_qty * target_listing.unit_price > buyer_gold
            or not buyer_inventory.can_carry(item_id, buy_qty)
        ):
            buy_qty -= 1
        if buy_qty <= 0:
            return None, seller_gold, buyer_gold

        gross = buy_qty * target_listing.unit_price
        tax = int(gross * self.market_tax_rate) if gross >= 100 else 0
        net = gross - tax

        target_listing.qty -= buy_qty
        buyer_inventory.add(item_id, buy_qty)
        stall.listings = [l for l in stall.listings if l.qty > 0]
        if not stall.listings:
            self.close_stall(seller_char_id, seller_inventory)

        if tax > 0 and ledger is not None:
            ledger.record_sink("market_taxes", tax)

        rec = SaleRecord(
            tick=current_tick,
            seller_char_id=seller_char_id,
            buyer_char_id=buyer_char_id,
            item_id=item_id,
            qty=buy_qty,
            unit_price=target_listing.unit_price,
            gross_gold=gross,
            tax_gold=tax,
            net_seller_gold=net,
        )
        self.sales_history.append(rec)
        if len(self.sales_history) > self.MAX_HISTORY:
            self.sales_history = self.sales_history[-self.MAX_HISTORY :]
        return rec, seller_gold + net, buyer_gold - gross

    def escrowed_stall_items_count(self) -> int:
        return sum(lst.qty for st in self.stalls_by_char.values() for lst in st.listings)

    def all_active_listings(self) -> List[Tuple[str, StallListing]]:
        out: List[Tuple[str, StallListing]] = []
        for cid, st in self.stalls_by_char.items():
            for lst in st.listings:
                if lst.qty > 0:
                    out.append((cid, lst))
        return out

    def analytics_summary(self) -> Dict[str, object]:
        by_item: Dict[str, List[int]] = {}
        for cid, lst in self.all_active_listings():
            if not lst.is_joke and not lst.is_typo:
                by_item.setdefault(lst.item_id, []).append(lst.unit_price)
        medians = {iid: int(statistics.median(prices)) for iid, prices in by_item.items() if prices}
        return {
            "active_stalls": self.active_stall_count(),
            "active_listings": sum(len(s.listings) for s in self.stalls_by_char.values()),
            "completed_sales": len(self.sales_history),
            "gross_volume_gold": sum(s.gross_gold for s in self.sales_history),
            "median_listing_prices": medians,
        }
