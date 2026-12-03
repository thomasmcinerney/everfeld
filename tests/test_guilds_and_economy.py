"""Tests for parties, guilds, GoldLedger conservation, TownBank, TradeEscrow, and MarketController."""

from __future__ import annotations

import random
import unittest

from everfeld.economy import GoldLedger, MarketController, TownBank, TradeEscrow
from everfeld.guilds import (
    GuildRank,
    GuildRegistry,
    PartyLootMode,
    PartyRegistry,
    PartyRole,
)
from everfeld.items import Inventory
from everfeld.stats import CharacterClass
from everfeld.world import StallListing, build_default_maps


class TestPartiesAndGuilds(unittest.TestCase):
    def test_party_formation_roles_range_and_loot_modes(self) -> None:
        reg = PartyRegistry()
        party = reg.create_party("war_1", PartyRole.TANK, current_tick=1, loot_mode=PartyLootMode.NEED_BEFORE_GREED)
        self.assertIsNotNone(party)
        self.assertTrue(reg.join_party(party.party_id, "clr_1", PartyRole.HEALER))
        self.assertTrue(reg.join_party(party.party_id, "mag_1", PartyRole.DPS))
        self.assertTrue(party.has_trinity_roles())

        locs = {"war_1": ("cinder_cavern", (10, 10)), "clr_1": ("cinder_cavern", (12, 11)), "mag_1": ("haven", (36, 22))}
        nearby = party.members_within_range("cinder_cavern", (10, 10), locs)
        self.assertEqual(set(nearby), {"war_1", "clr_1"})

        # Need-before-greed awards mage staff to mage over warrior
        winner = party.choose_loot_recipient(
            "solstice_scepter",
            ["war_1", "mag_1"],
            {"war_1": CharacterClass.WARRIOR, "mag_1": CharacterClass.MAGE},
            random.Random(5),
        )
        self.assertEqual(winner, "mag_1")

        self.assertTrue(reg.leave_party("war_1"))
        self.assertEqual(party.size(), 2)

    def test_guild_ranks_vault_limits_projects_and_upkeep(self) -> None:
        greg = GuildRegistry()
        guild = greg.create_guild("g_test", "Order of Dawn", "DAWN", "leader_1", tick=0)
        self.assertIsNotNone(guild)
        self.assertTrue(greg.enroll_member("g_test", "leader_1", "init_1", tick=2, rank=GuildRank.INITIATE))
        self.assertTrue(greg.enroll_member("g_test", "leader_1", "mem_1", tick=2, rank=GuildRank.MEMBER))

        self.assertTrue(guild.deposit_gold("leader_1", 1200, tick=5))
        # Initiate cannot withdraw gold; Member is capped at 500/day
        self.assertEqual(guild.withdraw_gold("init_1", 100, tick=6), 0)
        self.assertEqual(guild.withdraw_gold("mem_1", 800, tick=6), 500)
        self.assertEqual(guild.withdraw_gold("mem_1", 100, tick=7), 0)

        inv = Inventory(max_weight=800)
        inv.add("iron_ore", 20)
        inv.add("copper_ore", 25)
        self.assertEqual(guild.contribute_from_inventory("mem_1", inv, "armory_expansion", "iron_ore", 16, tick=10), 16)
        self.assertEqual(guild.contribute_from_inventory("mem_1", inv, "armory_expansion", "copper_ore", 20, tick=11), 20)
        self.assertTrue(guild.projects["armory_expansion"].completed)

        xp_b, craft_b = guild.active_bonuses()
        self.assertGreater(xp_b, 0.0)
        self.assertGreater(craft_b, 0)

        paid = guild.process_daily_cycle(tick=100)
        self.assertEqual(paid, 180)


class TestEconomyConservationEscrowAndMarket(unittest.TestCase):
    def test_bank_and_ledger_conservation(self) -> None:
        ledger = GoldLedger()
        ledger.record_mint("initial_seed", 2000)
        bank = TownBank(withdrawal_fee_rate=0.02)

        wallet = 2000
        wallet, dep = bank.deposit_gold("p1", wallet, 1000)
        self.assertEqual(dep, 1000)
        self.assertEqual(wallet, 1000)
        self.assertTrue(ledger.is_conserved(wallet + bank.total_vault_gold()))

        wallet, net, fee = bank.withdraw_gold("p1", wallet, 500, ledger=ledger)
        self.assertEqual(fee, 10)
        self.assertEqual(net, 490)
        self.assertTrue(ledger.is_conserved(wallet + bank.total_vault_gold()))

    def test_atomic_peer_trade_escrow(self) -> None:
        left_inv = Inventory(max_weight=500)
        right_inv = Inventory(max_weight=500)
        left_inv.add("mythril_ore", 4)
        right_inv.add("frostbloom", 3)

        escrow = TradeEscrow("tr_1", "alice", "bob")
        escrow.update_offer("alice", gold=150, items={"mythril_ore": 2})
        escrow.update_offer("bob", gold=50, items={"frostbloom": 3})
        escrow.lock("alice")
        escrow.lock("bob")
        escrow.confirm("alice")
        escrow.confirm("bob")

        ok, new_a_gold, new_b_gold, status = escrow.settle(left_inv, 500, right_inv, 200)
        self.assertTrue(ok)
        self.assertEqual(status, "settled")
        # Total gold conserved across both peers (500 + 200 == 700)
        self.assertEqual(new_a_gold + new_b_gold, 700)
        self.assertEqual(left_inv.count("frostbloom"), 3)
        self.assertEqual(right_inv.count("mythril_ore"), 2)

    def test_market_stalls_purchase_tax_and_escrow_return(self) -> None:
        maps = build_default_maps(random.Random(3))
        haven = maps["haven"]
        ledger = GoldLedger()
        ledger.record_mint("initial_seed", 3000)

        seller_inv = Inventory(max_weight=600)
        buyer_inv = Inventory(max_weight=600)
        seller_inv.add("cinder_core", 5)

        mkt = MarketController(market_tax_rate=0.05)
        cell = mkt.find_open_stall_cell(haven)
        self.assertIsNotNone(cell)
        stall = mkt.open_stall(
            "seller_1", "SellerOne", "Core Shop", "haven", cell,
            [StallListing("cinder_core", 5, unit_price=400, reference_worth=480)],
            seller_inv, current_tick=10,
        )
        self.assertIsNotNone(stall)
        self.assertEqual(seller_inv.count("cinder_core"), 0)

        rec, s_gold, b_gold = mkt.purchase_from_stall(
            "seller_1", seller_inv, 1000, "buyer_1", buyer_inv, 2000,
            "cinder_core", qty=2, current_tick=20, ledger=ledger,
        )
        self.assertIsNotNone(rec)
        self.assertEqual(buyer_inv.count("cinder_core"), 2)
        self.assertTrue(ledger.is_conserved(s_gold + b_gold))

        # Closing stall returns unsold 3 cinder_core back to seller_inv
        mkt.close_stall("seller_1", seller_inv)
        self.assertEqual(seller_inv.count("cinder_core"), 3)


if __name__ == "__main__":
    unittest.main()
