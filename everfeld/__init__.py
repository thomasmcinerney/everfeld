"""Everfeld: offline 255/120 2D MMORPG and simulated player-community engine."""

from __future__ import annotations

from everfeld.gate import RealismGate, run_gate
from everfeld.sim import WorldConfig, WorldSimulation
from everfeld.stats import Element, JobClass, Size, StatBlock, StatName
from everfeld.store import WorldDatabase

__version__ = "0.1.0"

__all__ = [
    "Element",
    "JobClass",
    "RealismGate",
    "Size",
    "StatBlock",
    "StatName",
    "WorldConfig",
    "WorldDatabase",
    "WorldSimulation",
    "__version__",
    "run_gate",
]
