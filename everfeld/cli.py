"""Command-line interface for running, inspecting, and validating Everfeld server worlds."""

from __future__ import annotations

import argparse
import json
from typing import List, Optional

from everfeld.gate import run_gate
from everfeld.sim import WorldConfig, WorldSimulation
from everfeld.stats import (
    ASPD_CAP,
    INSTANT_CAST_DEX,
    StatusEffect,
    stat_budget_at_level,
    status_land_probability,
    total_cost_for_stat,
)
from everfeld.store import WorldDatabase


def _cmd_sim(args: argparse.Namespace) -> int:
    db = WorldDatabase(args.db) if args.db else WorldDatabase(":memory:")
    cfg = WorldConfig(seed=args.seed, population_size=args.people, utc_hour=args.hour, is_weekend=args.weekend)
    sim = WorldSimulation(config=cfg, db=db)
    summary = sim.run(ticks=args.ticks)
    if args.json:
        print(json.dumps(summary, indent=2))
    else:
        print(f"=== Everfeld World Summary (seed={args.seed}, ticks={args.ticks}) ===")
        print(f"Population       : {summary['population']} people")
        print(f"Active online    : {summary['online_active']} players (+ {summary['autotrade_stalls']} autotrade stalls)")
        print(f"Activities       : {summary['activities']}")
        print(f"Total zeny       : {summary['total_zeny']:,}z")
        print(f"Reactions logged : {summary['reactions_logged']} | Chat lines: {summary['chat_lines']}")
    db.close()
    return 0


def _cmd_gate(args: argparse.Namespace) -> int:
    sim, verdicts = run_gate(
        population=args.people,
        ticks=args.ticks,
        seed=args.seed,
        check_determinism=not args.skip_determinism,
    )
    failed = [v for v in verdicts if not v.passed]
    if args.json:
        print(json.dumps({
            "passed": not failed,
            "failed_count": len(failed),
            "verdicts": [v.__dict__ for v in verdicts],
        }, indent=2))
    else:
        for v in verdicts:
            tag = "PASS" if v.passed else "FAIL"
            print(f"[{tag}] {v.code:<4} {v.name:<28} measured={v.measured:<18} ({v.threshold}) — {v.detail}")
        print(f"\nGate result: {len(verdicts) - len(failed)}/{len(verdicts)} checks passed.")
    sim.db.close()
    return 1 if failed else 0


def _cmd_vending(args: argparse.Namespace) -> int:
    sim = WorldSimulation(WorldConfig(seed=args.seed, population_size=args.people))
    sim.run(ticks=args.ticks)
    rows = sim.db.query_all(
        "SELECT char_id, item_id, unit_price, worth, is_joke, is_typo FROM vendor_listings ORDER BY item_id, unit_price"
    )
    print(f"=== Haven Vending Street ({len(sim.stalls)} stalls, {len(rows)} listings) ===")
    for r in rows[:25]:
        flags = (" [JOKE]" if r["is_joke"] else "") + (" [TYPO]" if r["is_typo"] else "")
        print(f"  {r['char_id']:<14} {r['item_id']:<20} ask={r['unit_price']:>9,}z  (ref worth={r['worth']:>7,}z){flags}")
    sim.db.close()
    return 0


def _cmd_person(args: argparse.Namespace) -> int:
    sim = WorldSimulation(WorldConfig(seed=args.seed, population_size=max(args.index + 1, 20)))
    p = sim.persons[f"p_{args.index:04d}"]
    main_c = p.characters[0]
    payload = {
        "person_id": p.person_id,
        "handle": p.handle,
        "age": p.age,
        "occupation": p.occupation.name,
        "tz_offset": p.tz_offset,
        "connection": f"{p.connection_kind} ({p.base_ping_ms}ms)",
        "pricing_temperament": p.pricing_temperament,
        "typing_wpm": p.typing_wpm,
        "main_character": {
            "name": main_c.name,
            "job": main_c.job.value,
            "level": f"{main_c.base_level}/{main_c.job_level}",
            "ascended": main_c.ascended,
            "template": main_c.template.template_id,
            "stats": main_c.stats.as_dict(),
            "unspent_points": main_c.unspent_stat_points,
        },
    }
    print(json.dumps(payload, indent=2))
    sim.db.close()
    return 0


def _cmd_breakpoints(_args: argparse.Namespace) -> int:
    table = {
        "stat_budget_255_normal": stat_budget_at_level(255, ascended=False),
        "stat_budget_255_ascended": stat_budget_at_level(255, ascended=True),
        "single_stat_costs": {str(t): total_cost_for_stat(t) for t in (99, 150, 200, 255)},
        "instant_cast_dex": INSTANT_CAST_DEX,
        "aspd_cap": ASPD_CAP,
        "stun_at_vit_100": status_land_probability(StatusEffect.STUN, 0.5, 100, 1, 1),
        "curse_at_luk_150": status_land_probability(StatusEffect.CURSE, 0.5, 1, 1, 150),
        "curse_at_luk_255": status_land_probability(StatusEffect.CURSE, 0.5, 1, 1, 255),
        "freeze_at_int_255_unslotted": status_land_probability(StatusEffect.FREEZE, 0.5, 1, 255, 1, unfrozen_card=False),
    }
    print(json.dumps(table, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="everfeld", description="Everfeld 255/120 MMORPG headless server & community simulator")
    sub = parser.add_subparsers(dest="command", required=True)

    p_sim = sub.add_parser("sim", help="Simulate the server and print population/economy summary")
    p_sim.add_argument("--people", type=int, default=60)
    p_sim.add_argument("--ticks", type=int, default=180)
    p_sim.add_argument("--seed", type=int, default=42)
    p_sim.add_argument("--hour", type=int, default=20)
    p_sim.add_argument("--weekend", action="store_true")
    p_sim.add_argument("--db", type=str, default=None)
    p_sim.add_argument("--json", action="store_true")
    p_sim.set_defaults(func=_cmd_sim)

    p_gate = sub.add_parser("gate", help="Run the full population & anti-bot-tell QA gate")
    p_gate.add_argument("--people", type=int, default=60)
    p_gate.add_argument("--ticks", type=int, default=180)
    p_gate.add_argument("--seed", type=int, default=42)
    p_gate.add_argument("--skip-determinism", action="store_true")
    p_gate.add_argument("--json", action="store_true")
    p_gate.set_defaults(func=_cmd_gate)

    p_vend = sub.add_parser("vending", help="Inspect active autotrade stalls on Haven Vending Street")
    p_vend.add_argument("--people", type=int, default=60)
    p_vend.add_argument("--ticks", type=int, default=120)
    p_vend.add_argument("--seed", type=int, default=42)
    p_vend.set_defaults(func=_cmd_vending)

    p_per = sub.add_parser("person", help="Inspect one simulated person's profile, schedule, and build")
    p_per.add_argument("index", type=int, nargs="?", default=0)
    p_per.add_argument("--seed", type=int, default=42)
    p_per.set_defaults(func=_cmd_person)

    sub.add_parser("breakpoints", help="Print 255/120 stat budgets and immunity breakpoints").set_defaults(func=_cmd_breakpoints)
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    return int(args.func(args))
