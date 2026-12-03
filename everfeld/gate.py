"""Automated realism, safety, epistemic boundary, economy conservation, and determinism QA gate."""

from __future__ import annotations

import ast
import inspect
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Sequence

import everfeld.activities as activities_mod
from everfeld.dungeons import (
    DUNGEON_SPECS,
    DungeonDifficulty,
    DungeonTheme,
    generate_dungeon_instance,
)
from everfeld.hands import (
    HUMAN_REACTION_FLOOR_MS,
    ROMANTIC_UNSAFE_TOKENS,
    contains_unsafe_minor_content,
    enforce_minor_chat_safety,
)
from everfeld.knowledge import ask_price
from everfeld.sim import WorldConfig, WorldSimulation
from everfeld.stats import CharacterClass
from everfeld.world import GameMap, MobInstance, MOB_TEMPLATES, TerrainType


@dataclass(frozen=True)
class GateCheckResult:
    check_id: str
    category: str
    title: str
    passed: bool
    detail: str


@dataclass(frozen=True)
class GateReport:
    results: Sequence[GateCheckResult]

    @property
    def passed_all(self) -> bool:
        return all(r.passed for r in self.results)

    @property
    def passed_count(self) -> int:
        return sum(1 for r in self.results if r.passed)

    def as_dict(self) -> Dict[str, object]:
        return {
            "passed_all": self.passed_all,
            "passed_count": self.passed_count,
            "total_checks": len(self.results),
            "checks": [
                {
                    "check_id": r.check_id,
                    "category": r.category,
                    "title": r.title,
                    "passed": r.passed,
                    "detail": r.detail,
                }
                for r in self.results
            ],
        }


def _check_minor_safety(sim: WorldSimulation) -> GateCheckResult:
    minor_chats = sim.db.query_all_chat_involving_minors()
    violations = [txt for txt in minor_chats if contains_unsafe_minor_content(txt)]
    probe_blocked = (
        enforce_minor_chat_safety("hey cutie want to date", sender_is_minor=True, audience_contains_minor=False) is None
        and enforce_minor_chat_safety("you are my crush", sender_is_minor=False, audience_contains_minor=True) is None
    )
    ok = (len(violations) == 0) and probe_blocked and len(ROMANTIC_UNSAFE_TOKENS) >= 20
    return GateCheckResult(
        check_id="X01",
        category="safety",
        title="Minor chat romantic/unsafe hard block",
        passed=ok,
        detail=f"minor_messages={len(minor_chats)}, violations={len(violations)}, probe_blocked={probe_blocked}",
    )


def _check_reaction_floor(sim: WorldSimulation) -> GateCheckResult:
    stats = sim.db.query_reaction_distribution()
    count = int(stats["count"])
    min_ms = int(stats["min_ms"])
    ok = count > 0 and min_ms >= HUMAN_REACTION_FLOOR_MS
    return GateCheckResult(
        check_id="T01",
        category="anti_tell",
        title="Human reaction latency floor (>= 180ms)",
        passed=ok,
        detail=f"samples={count}, min_ms={min_ms}, floor={HUMAN_REACTION_FLOOR_MS}",
    )


def _check_ask_price_isolation() -> GateCheckResult:
    sig = inspect.signature(ask_price)
    param_names = tuple(sig.parameters.keys())
    forbidden = {"reference_worth", "market_price", "median_price", "npc_buy", "npc_sell", "market", "world"}
    leaked = forbidden.intersection(param_names)
    expected = ("belief", "temperament", "rng", "allow_typo")
    ok = (param_names == expected) and not leaked
    return GateCheckResult(
        check_id="T02",
        category="anti_tell",
        title="Subjective ask_price signature isolation",
        passed=ok,
        detail=f"params={param_names}",
    )


def _check_human_sovereignty(seed: int) -> GateCheckResult:
    probe_sim = WorldSimulation(WorldConfig(seed=seed + 7, population_size=12, ticks_per_simulated_hour=20))
    _, h_char = probe_sim.spawn_human_resident("HumanTester", CharacterClass.RANGER, level=25)
    start_pos = h_char.pos
    start_map = h_char.map_id
    start_gold = h_char.gold
    probe_sim.run_ticks(60)
    untouched = (h_char.pos == start_pos) and (h_char.map_id == start_map) and (h_char.gold == start_gold)
    moved_ok = probe_sim.execute_human_move(h_char.char_id, (start_pos[0] + 1, start_pos[1]))
    probe_sim.db.close()
    ok = untouched and moved_ok
    return GateCheckResult(
        check_id="T03",
        category="anti_tell",
        title="Human-controlled avatar never driven by AI scheduler",
        passed=ok,
        detail=f"untouched_during_ticks={untouched}, explicit_move_ok={moved_ok}",
    )


def _check_los_occlusion() -> GateCheckResult:
    gmap = GameMap("los_test", "LOS Test", 20, 14, default_terrain=TerrainType.STONE)
    gmap.spawn_point = (2, 2)
    gmap.add_wall_line((10, 1), (10, 12))  # Solid wall splitting x=10
    gmap.mobs[1] = MobInstance(
        instance_id=1,
        template=MOB_TEMPLATES["meadow_sprite"],
        pos=(14, 7),
        home_pos=(14, 7),
        hp=240,
    )
    gmap.mobs[2] = MobInstance(
        instance_id=2,
        template=MOB_TEMPLATES["meadow_sprite"],
        pos=(7, 7),
        home_pos=(7, 7),
        hp=240,
    )
    snap = gmap.capture_screen("obs_1", (5, 7), current_tick=1, radius=13)
    vis_ids = {vm.instance_id for vm in snap.visible_mobs}
    ok = (2 in vis_ids) and (1 not in vis_ids)
    return GateCheckResult(
        check_id="T04",
        category="anti_tell",
        title="Wall line-of-sight occlusion in ScreenSnapshot",
        passed=ok,
        detail=f"visible_mob_ids={sorted(vis_ids)}",
    )


def _check_activities_epistemic_ast() -> GateCheckResult:
    src_path = Path(inspect.getfile(activities_mod))
    tree = ast.parse(src_path.read_text(encoding="utf-8"))
    forbidden_attrs = {"mobs", "ground_loot", "resource_nodes", "sales_history"}
    found: List[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr in forbidden_attrs:
            found.append(f"{node.attr}@L{node.lineno}")
    ok = len(found) == 0
    return GateCheckResult(
        check_id="T05",
        category="anti_tell",
        title="Resident AI reads ScreenSnapshot only (zero raw map table access)",
        passed=ok,
        detail=f"forbidden_attr_hits={found}",
    )


def _check_seed_determinism(seed: int) -> GateCheckResult:
    cfg = WorldConfig(seed=seed, population_size=20, ticks_per_simulated_hour=24)
    sim_a = WorldSimulation(cfg)
    sim_a.run_hours(12)
    sum_a = sim_a.summary()
    sim_a.db.close()

    sim_b = WorldSimulation(cfg)
    sim_b.run_hours(12)
    sum_b = sim_b.summary()
    sim_b.db.close()

    ok = sum_a == sum_b
    return GateCheckResult(
        check_id="T06",
        category="anti_tell",
        title="Exact deterministic replay under identical seed",
        passed=ok,
        detail=f"tick={sum_a['tick']}, gold_a={sum_a['circulating_gold']}, gold_b={sum_b['circulating_gold']}",
    )


def _check_presence_rhythm(sim: WorldSimulation) -> GateCheckResult:
    pstats = sim.db.query_presence_stats()
    ratio = pstats["peak_to_trough"]
    wd = pstats["weekday_mean"]
    we = pstats["weekend_mean"]
    ok = ratio >= 1.50 and we > wd
    return GateCheckResult(
        check_id="B01",
        category="behavioral",
        title="Diurnal peak-to-trough & weekend presence lift",
        passed=ok,
        detail=f"peak_to_trough={ratio}, weekday_mean={wd}, weekend_mean={we}",
    )


def _check_price_dispersion(sim: WorldSimulation) -> GateCheckResult:
    disp = sim.db.query_price_dispersion()
    cv = disp["mean_cv"]
    total = int(disp["total_listings"])
    ok = total >= 8 and cv >= 0.12
    return GateCheckResult(
        check_id="B02",
        category="behavioral",
        title="Non-uniform stall price dispersion across sellers",
        passed=ok,
        detail=f"mean_cv={cv}, sampled_listings={total}",
    )


def _check_temperament_diversity(sim: WorldSimulation) -> GateCheckResult:
    temps = {p.temperament for p in sim.persons}
    ok = len(temps) >= 4
    return GateCheckResult(
        check_id="B03",
        category="behavioral",
        title="Seller pricing temperament diversity",
        passed=ok,
        detail=f"distinct_temperaments={sorted(temps)}",
    )


def _check_bargain_emergence(sim: WorldSimulation) -> GateCheckResult:
    disp = sim.db.query_price_dispersion()
    bargains = int(disp["bargain_count"])
    ok = bargains >= 1
    return GateCheckResult(
        check_id="B04",
        category="behavioral",
        title="Emergent bargain & fat-finger stall listings",
        passed=ok,
        detail=f"below_reference_listings={bargains}",
    )


def _check_loot_courtesy() -> GateCheckResult:
    gmap = GameMap("loot_test", "Loot Test", 16, 16)
    drop = gmap.drop_loot("copper_ore", 2, (8, 8), owner_char_id="char_owner", current_tick=10, owner_lock_ticks=80)
    stolen_early = gmap.claim_ground_loot(drop.loot_id, "char_stranger", (8, 8), current_tick=30)
    claimed_after_unlock = gmap.claim_ground_loot(drop.loot_id, "char_stranger", (8, 8), current_tick=95)
    ok = (stolen_early is None) and (claimed_after_unlock is not None)
    return GateCheckResult(
        check_id="B05",
        category="behavioral",
        title="Ground loot owner lock window respected",
        passed=ok,
        detail=f"blocked_early={stolen_early is None}, allowed_unlocked={claimed_after_unlock is not None}",
    )


def _check_reaction_skew(sim: WorldSimulation) -> GateCheckResult:
    rstats = sim.db.query_reaction_distribution()
    med = rstats["median_ms"]
    p95 = rstats["p95_ms"]
    ok = med >= 200.0 and p95 >= med + 70.0
    return GateCheckResult(
        check_id="B06",
        category="behavioral",
        title="Right-skewed log-normal reaction distribution",
        passed=ok,
        detail=f"median_ms={med}, mean_ms={rstats['mean_ms']}, p95_ms={p95}",
    )


def _check_population_diversity(sim: WorldSimulation) -> GateCheckResult:
    all_chars = [ch for p in sim.persons for ch in p.characters]
    classes = {ch.char_class for ch in all_chars}
    archetypes = {ch.archetype.archetype_id for ch in all_chars}
    total_kills = sum(ch.kills for ch in all_chars)
    total_harvests = sum(ch.nodes_harvested for ch in all_chars)
    ok = len(classes) >= 5 and len(archetypes) >= 6 and total_kills > 0 and total_harvests > 0
    return GateCheckResult(
        check_id="B07",
        category="behavioral",
        title="Class, build archetype, combat, and gathering diversity",
        passed=ok,
        detail=f"classes={len(classes)}, archetypes={len(archetypes)}, kills={total_kills}, harvests={total_harvests}",
    )


def _check_gold_conservation(sim: WorldSimulation) -> GateCheckResult:
    actual = sim.total_circulating_gold()
    expected = sim.ledger.expected_circulating_gold()
    diff = sim.ledger.discrepancy(actual)
    ok = diff == 0 and actual > 0
    return GateCheckResult(
        check_id="E01",
        category="economy",
        title="Exact GoldLedger conservation across mints, sinks, vaults, and guilds",
        passed=ok,
        detail=f"actual={actual}, expected={expected}, discrepancy={diff}",
    )


def _check_dungeon_connectivity(seed: int) -> GateCheckResult:
    all_connected = True
    checked = 0
    for idx, theme in enumerate(DungeonTheme):
        dinst = generate_dungeon_instance(
            instance_uid=f"gate_{theme.value}",
            theme=theme,
            difficulty=DungeonDifficulty.HEROIC,
            seed=seed + idx * 31,
            created_tick=0,
            party_char_ids=["probe_c0"],
        )
        checked += 1
        if not dinst.verify_connectivity():
            all_connected = False
    return GateCheckResult(
        check_id="D01",
        category="dungeons",
        title="Procedural dungeon room-lever-boss connectivity across all themes",
        passed=all_connected and checked == len(DUNGEON_SPECS),
        detail=f"themes_verified={checked}, all_connected={all_connected}",
    )


def run_realism_gate(seed: int = 42, days: int = 7, population_size: int = 48) -> GateReport:
    """Run a multi-day world simulation and evaluate all 15 QA gate checks."""
    cfg = WorldConfig(
        seed=seed,
        population_size=population_size,
        ticks_per_simulated_hour=36,
    )
    sim = WorldSimulation(cfg)
    sim.run_days(max(7, int(days)))

    results: List[GateCheckResult] = [
        _check_minor_safety(sim),
        _check_reaction_floor(sim),
        _check_ask_price_isolation(),
        _check_human_sovereignty(seed),
        _check_los_occlusion(),
        _check_activities_epistemic_ast(),
        _check_seed_determinism(seed),
        _check_presence_rhythm(sim),
        _check_price_dispersion(sim),
        _check_temperament_diversity(sim),
        _check_bargain_emergence(sim),
        _check_loot_courtesy(),
        _check_reaction_skew(sim),
        _check_population_diversity(sim),
        _check_gold_conservation(sim),
        _check_dungeon_connectivity(seed),
    ]
    sim.db.close()
    return GateReport(results=results)
