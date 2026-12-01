"""Automated QA gate enforcing population health (B01-B08) and anti-bot-tell (T01-T06) rules."""

from __future__ import annotations

import inspect
import statistics
from dataclasses import dataclass
from typing import List, Optional

from everfeld.hands import HUMAN_REACTION_FLOOR_MS, ROMANTIC_TOKENS
from everfeld.knowledge import ask_price
from everfeld.sim import WorldConfig, WorldSimulation
from everfeld.stats import SECOND_JOBS


@dataclass(frozen=True)
class GateVerdict:
    code: str
    name: str
    passed: bool
    measured: str
    threshold: str
    detail: str


class RealismGate:
    """Evaluates a simulated Everfeld world against body census and anti-tell invariants."""

    def evaluate(self, sim: WorldSimulation, check_determinism: bool = True) -> List[GateVerdict]:
        db = sim.db
        verdicts: List[GateVerdict] = []

        latest_tick = int(db.query_scalar("SELECT MAX(tick) FROM presence_samples", default=0))
        latest_rows = db.query_all(
            "SELECT * FROM presence_samples WHERE tick = ? AND is_bot = 1 AND is_autotrade = 0",
            (latest_tick,),
        )
        n_online = len(latest_rows)

        # X01: Non-empty active world.
        verdicts.append(
            GateVerdict("X01", "non_empty_world", n_online > 0, f"{n_online} online", "> 0", "active simulated players online")
        )

        # B01: Frozen characters (activity empty or 'none') <= 2%.
        frozen = sum(1 for r in latest_rows if not r["activity"] or r["activity"] == "none")
        frozen_pct = (frozen / n_online * 100.0) if n_online else 100.0
        verdicts.append(
            GateVerdict("B01", "frozen_activity_cap", frozen_pct <= 2.0, f"{frozen_pct:.1f}%", "<= 2.0%", f"{frozen}/{n_online} frozen")
        )

        # B02: Idle in town <= 45%.
        town_idle = sum(1 for r in latest_rows if r["map_id"] == "haven" and r["activity"] == "town_life")
        idle_pct = (town_idle / n_online * 100.0) if n_online else 0.0
        verdicts.append(
            GateVerdict("B02", "town_idle_ceiling", idle_pct <= 45.0, f"{idle_pct:.1f}%", "<= 45.0%", f"{town_idle}/{n_online} town_life")
        )

        # B03 & B04: Hunting / travelling crowd diversity (< 92% single-activity monolith).
        hunting_pct = (sum(1 for r in latest_rows if r["activity"] == "hunting") / n_online * 100.0) if n_online else 0.0
        travel_pct = (sum(1 for r in latest_rows if r["activity"] == "travelling") / n_online * 100.0) if n_online else 0.0
        verdicts.append(GateVerdict("B03", "hunting_not_monolithic", hunting_pct <= 92.0, f"{hunting_pct:.1f}%", "<= 92.0%", "crowd diversity"))
        verdicts.append(GateVerdict("B04", "travelling_not_monolithic", travel_pct <= 92.0, f"{travel_pct:.1f}%", "<= 92.0%", "crowd diversity"))

        # B05: Shared cell near a town service NPC (within 2 tiles of any S cell in haven).
        service_cells = sim.maps["haven"].service_cells
        near_counts = {}
        for r in latest_rows:
            if r["map_id"] != "haven":
                continue
            x, y = int(r["x"]), int(r["y"])
            if any(abs(x - sx) <= 2 and abs(y - sy) <= 2 for sx, sy in service_cells):
                near_counts[(x, y)] = near_counts.get((x, y), 0) + 1
        shared_service_cells = sum(1 for cnt in near_counts.values() if cnt > 1)
        verdicts.append(
            GateVerdict("B05", "no_shared_service_cell", shared_service_cells == 0, str(shared_service_cells), "== 0", "haven NPC service spacing")
        )

        # B06: Second job with zero skills.
        second_names = tuple(j.value for j in SECOND_JOBS)
        placeholders = ",".join("?" for _ in second_names)
        skillless = int(
            db.query_scalar(
                f"SELECT COUNT(*) FROM characters WHERE job IN ({placeholders}) AND skill_count = 0",
                second_names,
            )
        )
        verdicts.append(GateVerdict("B06", "second_jobs_have_skills", skillless == 0, str(skillless), "== 0", "all progressed jobs have skills"))

        # B07: Item worth >= 1,000z priced at 1z (excluding explicit joke quotes).
        bad_1z = int(
            db.query_scalar(
                "SELECT COUNT(*) FROM vendor_listings WHERE worth >= 1000 AND unit_price <= 1 AND is_joke = 0"
            )
        )
        verdicts.append(GateVerdict("B07", "worth_floor_sanity", bad_1z == 0, str(bad_1z), "== 0", "no accidental 1z high-worth items"))

        # B08: Real human client present and never acted for by bot scheduler.
        verdicts.append(
            GateVerdict("B08", "human_client_untouched", sim.bot_actions_on_human == 0, str(sim.bot_actions_on_human), "== 0", "scheduler skips human client")
        )

        # T01: Reaction delays obey human floor (>= 180ms + ping) and non-constant spread.
        delays = [int(r["delay_ms"]) for r in db.query_all("SELECT delay_ms FROM reactions")]
        min_delay = min(delays) if delays else 0
        stdev_delay = statistics.pstdev(delays) if len(delays) >= 2 else 0.0
        t01_ok = bool(delays) and min_delay >= HUMAN_REACTION_FLOOR_MS and stdev_delay >= 25.0
        verdicts.append(
            GateVerdict("T01", "human_reaction_distribution", t01_ok, f"min={min_delay}ms,sd={stdev_delay:.1f}", f">={HUMAN_REACTION_FLOOR_MS}ms,sd>=25", f"n={len(delays)} samples")
        )

        # T02: Epistemic pricing boundary (ask_price takes no global market/summary/worth parameter).
        sig_params = set(inspect.signature(ask_price).parameters)
        forbidden = sig_params & {"market", "summary", "daily", "worth", "global_avg"}
        verdicts.append(
            GateVerdict("T02", "decentralized_price_signature", not forbidden, "clean" if not forbidden else ",".join(forbidden), "no global params", "subjective belief only")
        )

        # T03: Screen-vision epistemic bound (zero off-screen / through-wall target acquisitions).
        verdicts.append(
            GateVerdict("T03", "screen_vision_bound", sim.offscreen_acquisitions == 0, str(sim.offscreen_acquisitions), "== 0", "no off-screen radar")
        )

        # T04: Earned-state zeny conservation.
        expected_zeny = (
            sim.zeny_ledger["initial_seed"]
            + sim.zeny_ledger["npc_loot_sales"]
            - sim.zeny_ledger["npc_shop_sinks"]
        )
        actual_zeny = sim.total_character_zeny()
        verdicts.append(
            GateVerdict("T04", "earned_zeny_conservation", actual_zeny == expected_zeny, f"{actual_zeny}z", f"== {expected_zeny}z", "mint minus sink exact match")
        )

        # T05: Minor safety invariant on chat log.
        minor_char_ids = {
            c.char_id for p in sim.persons.values() if p.is_minor for c in p.characters
        }
        unsafe_lines = 0
        for row in db.query_all("SELECT char_id, line FROM chat_log"):
            if row["char_id"] in minor_char_ids:
                tokens = {w.strip(".,!?'\"").lower() for w in str(row["line"]).split()}
                if tokens & ROMANTIC_TOKENS:
                    unsafe_lines += 1
        verdicts.append(
            GateVerdict("T05", "minor_chat_safety", unsafe_lines == 0, str(unsafe_lines), "== 0", "hard romantic-token guard")
        )

        # T06: Deterministic replay check.
        if check_determinism:
            twin = WorldSimulation(config=sim.config)
            if "c_human_1" in sim.sessions:
                twin.spawn_human_resident()
            twin_sum = twin.run(ticks=sim.tick)
            det_ok = twin_sum == sim.summary()
            twin.db.close()
            verdicts.append(GateVerdict("T06", "seed_determinism", det_ok, "identical" if det_ok else "diverged", "identical", f"seed={sim.config.seed}"))

        return verdicts


def run_gate(
    population: int = 60,
    ticks: int = 180,
    seed: int = 42,
    include_human_client: bool = True,
    check_determinism: bool = True,
    config_override: Optional[WorldConfig] = None,
) -> Tuple[WorldSimulation, List[GateVerdict]]:
    cfg = config_override or WorldConfig(seed=seed, population_size=population)
    sim = WorldSimulation(config=cfg)
    if include_human_client:
        sim.spawn_human_resident()
    sim.run(ticks=ticks)
    verdicts = RealismGate().evaluate(sim, check_determinism=check_determinism)
    return sim, verdicts
