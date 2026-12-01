"""Human input model: skewed reaction delays, click error, attention states, and chat typos."""

from __future__ import annotations

import math
import random
from dataclasses import dataclass
from enum import Enum
from typing import Callable, Dict, Tuple

from everfeld.person import Person

HUMAN_REACTION_FLOOR_MS = 180


class AttentionState(str, Enum):
    FOCUSED = "focused"
    RELAXED = "relaxed"
    DISTRACTED = "distracted"
    AWAY = "away"


ATTENTION_CENTERS_MS: Dict[AttentionState, float] = {
    AttentionState.FOCUSED: 310.0,
    AttentionState.RELAXED: 680.0,
    AttentionState.DISTRACTED: 1650.0,
    AttentionState.AWAY: 4800.0,
}

QWERTY_NEIGHBORS: Dict[str, str] = {
    "a": "sqzw", "b": "vghn", "c": "xdfv", "d": "serfcx", "e": "wsdr",
    "f": "drtgvc", "g": "ftyhbv", "h": "gyujnb", "i": "ujko", "j": "huikmn",
    "k": "jiolm", "l": "kop", "m": "njk", "n": "bhjm", "o": "iklp",
    "p": "ol", "q": "wa", "r": "edft", "s": "awedxz", "t": "rfgy",
    "u": "yhji", "v": "cfgb", "w": "qase", "x": "zsdc", "y": "tghu", "z": "asx",
}

ROMANTIC_TOKENS = frozenset({"flirt", "kiss", "marry", "dating", "cute", "babe", "sweetheart", "crush"})


@dataclass(frozen=True)
class ReactionRecord:
    person_id: str
    char_id: str
    stimulus_tick: int
    action_tick: int
    delay_ms: int
    ping_ms: int
    attention: AttentionState
    reason: str


def draw_reaction_ms(
    person: Person,
    skill_now: float,
    attention: AttentionState,
    session_minutes: float,
    rng: random.Random,
) -> Tuple[int, int]:
    """Draw a right-skewed human reaction delay (ms) plus network ping (ms).

    Never returns a zero-tick or constant value; minimum physical floor is 180ms + ping.
    """
    base_center = ATTENTION_CENTERS_MS[attention]
    skill_factor = 1.32 - 0.58 * max(0.0, min(1.0, skill_now))
    fatigue_factor = 1.0 + min(0.45, max(0.0, session_minutes - 45.0) * 0.003)
    median_ms = base_center * skill_factor * fatigue_factor
    # Right-skewed lognormal draw around median_ms.
    sigma = 0.34 if attention == AttentionState.FOCUSED else 0.48
    human_ms = int(round(math.exp(math.log(max(120.0, median_ms)) + rng.gauss(0.0, sigma))))
    human_ms = max(HUMAN_REACTION_FLOOR_MS, human_ms)
    ping_ms = person.current_ping_ms(rng)
    return human_ms + ping_ms, ping_ms


def scatter_target_cell(
    intended: Tuple[int, int],
    is_walkable: Callable[[Tuple[int, int]], bool],
    skill_now: float,
    under_pressure: bool,
    rng: random.Random,
) -> Tuple[int, int]:
    """Humans click near intended cells rather than pixel-perfect coordinates every time."""
    miss_prob = (0.36 - 0.26 * skill_now) * (1.45 if under_pressure else 1.0)
    if rng.random() >= max(0.04, miss_prob):
        return intended
    offsets = [(-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (1, 1), (-1, 1), (1, -1)]
    rng.shuffle(offsets)
    for dx, dy in offsets:
        cand = (intended[0] + dx, intended[1] + dy)
        if is_walkable(cand):
            return cand
    return intended


def should_overhit_corpse(skill_now: float, attention: AttentionState, rng: random.Random) -> bool:
    """Real players occasionally swing once at a dying monster before stopping."""
    base = 0.28 - 0.19 * skill_now
    if attention in {AttentionState.DISTRACTED, AttentionState.AWAY}:
        base += 0.18
    return rng.random() < max(0.03, base)


def apply_keyboard_typos(text: str, typo_rate: float, rng: random.Random) -> str:
    if typo_rate <= 0 or not text:
        return text
    chars = list(text)
    for idx, ch in enumerate(chars):
        low = ch.lower()
        if low in QWERTY_NEIGHBORS and rng.random() < typo_rate:
            rep = rng.choice(QWERTY_NEIGHBORS[low])
            chars[idx] = rep.upper() if ch.isupper() else rep
    return "".join(chars)


def compose_chat_line(
    speaker: Person,
    template_text: str,
    rng: random.Random,
    recipient_is_minor: bool = False,
) -> Tuple[str, int, bool]:
    """Format a template chat line with personal typos, typing ticks, and minor-safety guard.

    Returns `(spoken_text, typing_ticks_100ms, was_blocked_by_safety)`.
    """
    words_low = {w.strip(".,!?'\"").lower() for w in template_text.split()}
    if (speaker.is_minor or recipient_is_minor) and (words_low & ROMANTIC_TOKENS):
        return "", 0, True

    spoken = apply_keyboard_typos(template_text, speaker.typo_rate, rng)
    if speaker.traits.sociability < 0.35:
        spoken = spoken.lower().rstrip(".")
    chars_per_sec = max(2.0, (speaker.typing_wpm * 5.0) / 60.0)
    typing_ms = int(round((len(spoken) / chars_per_sec) * 1000.0))
    typing_ticks = max(3, typing_ms // 100)
    return spoken, typing_ticks, False
