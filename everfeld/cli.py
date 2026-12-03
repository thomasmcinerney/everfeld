"""Batch inspection CLI for Everfeld world simulations, QA gates, economy, and mechanics."""

from __future__ import annotations

import argparse
import json
import random
from typing import List, Optional, Sequence

from everfeld.dungeons import (
    DungeonDifficulty,
    DungeonTheme,
    generate_dungeon_instance,
)
from everfeld.gate import run_realism_gate
from everfeld.items import FORGE_SUCCESS_RATES, ITEM_CATALOG
from everfeld.sim import WorldConfig, WorldSimulation
from everfeld.stats import (
    ARCHETYPES_BY_CLASS,
    CharacterClass,
    Element,
    allocate_stats_for_character,
    derive_combat_stats,
    elemental_multiplier,
    mastery_xp_for_next_rank,
    xp_for_next_level,
)
from everfeld.world import build_default_maps


def _cmd_sim(args: argparse.Namespace) -> int:
    cfg = WorldConfig(
        seed=args.seed,
        population_size=args.pop,
        ticks_per_simulated_hour=args.ticks_per_hour,
        db_path=args.db,
    )
    sim = WorldSimulation(cfg)
    total_hours = args.days * 24 + args.hours
    sim.run_hours(total_hours)
    snap = sim.summary()
    sim.db.close()

    if args.json:
        print(json.dumps(snap, indent=2, sort_keys=True))
        return 0

    print(f"Everfeld Simulation Summary (seed={snap['seed']}, hours={snap['sim_hours']}, tick={snap['tick']})")
    print(f"  Population      : {snap['persons_total']} persons ({snap['characters_total']} characters, {snap['online_now']} online)")
    print(f"  Social          : {snap['guilds_total']} guilds, {snap['active_parties']} active parties")
    print(f"  Combat & Quests : {snap['total_kills']} kills, {snap['total_deaths']} deaths, {snap['quests_completed']} quests, {snap['dungeons_cleared']} dungeon clears")
    print(f"  Tradeskills     : {snap['nodes_harvested']} nodes harvested, {snap['items_crafted']} items crafted")
    print(f"  Economy         : {snap['circulating_gold']}g circulating (conserved={snap['gold_conserved']}), {snap['active_stalls']} stalls, {snap['market_sales_count']} sales")
    return 0 if snap["gold_conserved"] else 1


def _cmd_gate(args: argparse.Namespace) -> int:
    report = run_realism_gate(seed=args.seed, days=args.days, population_size=args.pop)
    if args.json:
        print(json.dumps(report.as_dict(), indent=2, sort_keys=True))
        return 0 if report.passed_all else 1

    print(f"Everfeld Realism & Safety Gate ({report.passed_count}/{len(report.results)} passed)")
    for chk in report.results:
        badge = "PASS" if chk.passed else "FAIL"
        print(f"  [{badge}] {chk.check_id} ({chk.category:<10}) {chk.title} -- {chk.detail}")
    return 0 if report.passed_all else 1


def _cmd_market(args: argparse.Namespace) -> int:
    cfg = WorldConfig(seed=args.seed, population_size=args.pop, ticks_per_simulated_hour=36)
    sim = WorldSimulation(cfg)
    sim.run_hours(args.hours)
    analytics = sim.market.analytics_summary()

    print(f"Haven Market Row Snapshot (seed={args.seed}, hours={args.hours})")
    print(f"  Active Stalls   : {analytics['active_stalls']} ({analytics['active_listings']} item stacks)")
    print(f"  Completed Sales : {analytics['completed_sales']} ({analytics['gross_volume_gold']}g gross volume)")
    print(f"  Gold Ledger     : minted={sim.ledger.total_minted()}g, sunk={sim.ledger.total_sunk()}g, conserved={sim.ledger.is_conserved(sim.total_circulating_gold())}")
    for cid, stall in list(sim.market.stalls_by_char.items())[:10]:
        items_str = ", ".join(f"{l.item_id} x{l.qty} @{l.unit_price}g" for l in stall.listings[:3])
        print(f"    - [{stall.title}] {stall.owner_name} ({stall.pos}): {items_str}")
    sim.db.close()
    return 0


def _cmd_roster(args: argparse.Namespace) -> int:
    cfg = WorldConfig(seed=args.seed, population_size=args.pop, ticks_per_simulated_hour=36)
    sim = WorldSimulation(cfg)
    sim.run_hours(args.hours)
    leaders = sim.db.top_characters(limit=args.limit)

    print(f"Top Everfeld Characters (seed={args.seed}, hours={args.hours})")
    for row in leaders:
        print(
            f"  {row['name']:<18} lv={row['level']:>3} mr={row['mastery_rank']:>2} "
            f"class={row['char_class']:<8} kills={row['kills']:>4} dng={row['dungeons_cleared']:>2} gold={row['gold']}g"
        )
    sim.db.close()
    return 0


def _cmd_zones(args: argparse.Namespace) -> int:
    maps = build_default_maps(random.Random(args.seed))
    print(f"Everfeld World Zones ({len(maps)} maps)")
    for mid, gm in maps.items():
        exits = ", ".join(sorted({p.dst_map for p in gm.portals.values()}))
        print(
            f"  {mid:<18} ({gm.width}x{gm.height}) lv~{gm.recommended_level:<2} "
            f"safe={str(gm.is_safe_zone):<5} mobs={len(gm.mobs):<3} nodes={len(gm.resource_nodes):<2} -> [{exits}]"
        )
    return 0


def _cmd_dungeons(args: argparse.Namespace) -> int:
    diff = DungeonDifficulty(args.difficulty)
    print(f"Everfeld Procedural Dungeons (seed={args.seed}, difficulty={diff.value})")
    for idx, theme in enumerate(DungeonTheme):
        inst = generate_dungeon_instance(
            instance_uid=f"cli_{theme.value}",
            theme=theme,
            difficulty=diff,
            seed=args.seed + idx * 17,
            created_tick=0,
            party_char_ids=["cli_char"],
        )
        ok = inst.verify_connectivity()
        bounty_g, bxp, mxp = inst.completion_rewards()
        print(
            f"  {theme.value:<18} lv~{inst.spec.recommended_level:<2} rooms={len(inst.rooms)} "
            f"mobs={len(inst.gmap.mobs):<2} traps={len(inst.traps)} connected={ok} clear={bounty_g}g/{bxp}xp/{mxp}mxp"
        )
    return 0


def _cmd_mechanics(args: argparse.Namespace) -> int:
    ccls = CharacterClass(args.char_class)
    archs = ARCHETYPES_BY_CLASS.get(ccls)
    rng = random.Random(args.seed)
    if archs:
        arch = archs[0]
        sblock, unspent = allocate_stats_for_character(args.level, arch, rng, imperfection=0.0)
    else:
        from everfeld.stats import BUILD_ARCHETYPES
        sblock, unspent = allocate_stats_for_character(args.level, BUILD_ARCHETYPES[0], rng, imperfection=0.0)

    derived = derive_combat_stats(ccls, args.level, args.mastery, sblock)
    print(f"Mechanics Preview: class={ccls.value}, level={args.level}, mastery={args.mastery}")
    print(f"  Base Attributes : {sblock.as_dict()} (unspent={unspent})")
    print(f"  Pools           : HP={derived.max_hp}, Mana={derived.max_mana}, Stamina={derived.max_stamina}")
    print(f"  Offense/Defense : AP={derived.attack_power}, SP={derived.spell_power}, Armor={derived.armor}, MR={derived.magic_resist}")
    print(f"  Precision/Tempo : Acc={derived.accuracy}, Eva={derived.evasion}, Crit={derived.crit_chance:.1%}, Speed={derived.attack_speed}")
    print(f"  Next Thresholds : next_level_xp={xp_for_next_level(args.level)}, next_mastery_xp={mastery_xp_for_next_rank(args.mastery)}")
    print(f"  Catalog Sizes   : {len(ITEM_CATALOG)} items, forge_tiers={len(FORGE_SUCCESS_RATES)}, fire_vs_frost={elemental_multiplier(Element.FIRE, Element.FROST)}x")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="everfeld", description="Everfeld world simulation and inspection CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_sim = sub.add_parser("sim", help="Run a deterministic multi-hour or multi-day world simulation")
    p_sim.add_argument("--seed", type=int, default=42)
    p_sim.add_argument("--pop", type=int, default=48)
    p_sim.add_argument("--days", type=int, default=1)
    p_sim.add_argument("--hours", type=int, default=0)
    p_sim.add_argument("--ticks-per-hour", type=int, default=36)
    p_sim.add_argument("--db", type=str, default=":memory:")
    p_sim.add_argument("--json", action="store_true")
    p_sim.set_defaults(func=_cmd_sim)

    p_gate = sub.add_parser("gate", help="Run the 16-check realism, safety, and conservation QA gate")
    p_gate.add_argument("--seed", type=int, default=42)
    p_gate.add_argument("--days", type=int, default=7)
    p_gate.add_argument("--pop", type=int, default=48)
    p_gate.add_argument("--json", action="store_true")
    p_gate.set_defaults(func=_cmd_gate)

    p_mkt = sub.add_parser("market", help="Inspect Haven Market Row stalls, sales, and GoldLedger")
    p_mkt.add_argument("--seed", type=int, default=42)
    p_mkt.add_argument("--pop", type=int, default=48)
    p_mkt.add_argument("--hours", type=int, default=24)
    p_mkt.set_defaults(func=_cmd_market)

    p_ros = sub.add_parser("roster", help="Inspect top characters in the simulated population")
    p_ros.add_argument("--seed", type=int, default=42)
    p_ros.add_argument("--pop", type=int, default=48)
    p_ros.add_argument("--hours", type=int, default=24)
    p_ros.add_argument("--limit", type=int, default=12)
    p_ros.set_defaults(func=_cmd_roster)

    p_zones = sub.add_parser("zones", help="List world zones, spawns, resource nodes, and portals")
    p_zones.add_argument("--seed", type=int, default=42)
    p_zones.set_defaults(func=_cmd_zones)

    p_dng = sub.add_parser("dungeons", help="Inspect procedural dungeon layouts and connectivity")
    p_dng.add_argument("--seed", type=int, default=42)
    p_dng.add_argument("--difficulty", choices=[d.value for d in DungeonDifficulty], default="normal")
    p_dng.set_defaults(func=_cmd_dungeons)

    p_mech = sub.add_parser("mechanics", help="Preview attribute budgets, derived combat ratings, and curves")
    p_mech.add_argument("--seed", type=int, default=42)
    p_mech.add_argument("--char-class", choices=[c.value for c in CharacterClass], default="warrior")
    p_mech.add_argument("--level", type=int, default=50)
    p_mech.add_argument("--mastery", type=int, default=25)
    p_mech.set_defaults(func=_cmd_mechanics)

    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    return int(args.func(args))
