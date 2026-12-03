"""Sensorimotor human input model: reaction latencies, attention drift, misclicks, and safe chat typing."""

from __future__ import annotations

import math
import random
import re
from dataclasses import dataclass
from enum import Enum
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from everfeld.world import Coord

HUMAN_REACTION_FLOOR_MS = 180
MAX_REACTION_CAP_MS = 3400


class AttentionState(str, Enum):
    FOCUSED = "focused"
    RELAXED = "relaxed"
    DISTRACTED = "distracted"
    AWAY = "away"


ATTENTION_LATENCY_MULTIPLIER: Dict[AttentionState, float] = {
    AttentionState.FOCUSED: 0.94,
    AttentionState.RELAXED: 1.12,
    AttentionState.DISTRACTED: 1.65,
    AttentionState.AWAY: 2.75,
}

ATTENTION_TRANSITIONS: Dict[AttentionState, Tuple[Tuple[AttentionState, float], ...]] = {
    AttentionState.FOCUSED: (
        (AttentionState.FOCUSED, 0.72),
        (AttentionState.RELAXED, 0.22),
        (AttentionState.DISTRACTED, 0.05),
        (AttentionState.AWAY, 0.01),
    ),
    AttentionState.RELAXED: (
        (AttentionState.FOCUSED, 0.24),
        (AttentionState.RELAXED, 0.62),
        (AttentionState.DISTRACTED, 0.11),
        (AttentionState.AWAY, 0.03),
    ),
    AttentionState.DISTRACTED: (
        (AttentionState.FOCUSED, 0.20),
        (AttentionState.RELAXED, 0.45),
        (AttentionState.DISTRACTED, 0.28),
        (AttentionState.AWAY, 0.07),
    ),
    AttentionState.AWAY: (
        (AttentionState.FOCUSED, 0.30),
        (AttentionState.RELAXED, 0.50),
        (AttentionState.DISTRACTED, 0.10),
        (AttentionState.AWAY, 0.10),
    ),
}

# Hard minor-safety blocklist: romantic, flirtatious, dating, or age-inappropriate tokens.
ROMANTIC_UNSAFE_TOKENS: frozenset[str] = frozenset(
    {
        "crush",
        "cute",
        "cutie",
        "date",
        "dating",
        "boyfriend",
        "girlfriend",
        "bf",
        "gf",
        "kiss",
        "kissing",
        "flirt",
        "flirting",
        "sexy",
        "hot",
        "hottie",
        "babe",
        "baby",
        "darling",
        "sweetheart",
        "romance",
        "romantic",
        "love",
        "lover",
        "marry",
        "hookup",
        "nsfw",
        "dm_me",
        "snapchat",
    }
)

QWERTY_NEIGHBORS: Dict[str, str] = {
    "a": "sq",
    "b": "vn",
    "c": "xv",
    "d": "sf",
    "e": "wr",
    "f": "dg",
    "g": "fh",
    "h": "gj",
    "i": "uo",
    "k": "jl",
    "l": "ko",
    "m": "nk",
    "n": "bm",
    "o": "ip",
    "p": "ol",
    "r": "et",
    "s": "ad",
    "t": "ry",
    "u": "yi",
    "v": "cb",
    "w": "qe",
    "y": "tu",
}

_WORD_SPLIT_RE = re.compile(r"[a-z0-9_]+")


def contains_unsafe_minor_content(text: str) -> bool:
    """Return True if `text` contains any romantic, dating, or unsafe token."""
    lowered = text.lower()
    words = set(_WORD_SPLIT_RE.findall(lowered))
    if words & ROMANTIC_UNSAFE_TOKENS:
        return True
    for tok in ("<3", "xoxo"):
        if tok in lowered:
            return True
    return False


def enforce_minor_chat_safety(
    text: str,
    sender_is_minor: bool,
    audience_contains_minor: bool,
) -> Optional[str]:
    """Return `None` (blocking emission) if a minor is sender or audience and `text` is unsafe."""
    if (sender_is_minor or audience_contains_minor) and contains_unsafe_minor_content(text):
        return None
    return text


@dataclass(frozen=True)
class ChatUtterance:
    text: str
    typing_duration_ms: int
    had_typo: bool


def inject_human_typo(text: str, typo_rate: float, rng: random.Random) -> Tuple[str, bool]:
    """Occasionally introduce a single realistic QWERTY-neighbor or transposed-letter typo."""
    if len(text) < 5 or typo_rate <= 0.0 or rng.random() > min(0.35, typo_rate):
        return text, False

    chars = list(text)
    alpha_indices = [i for i, ch in enumerate(chars) if ch.lower() in QWERTY_NEIGHBORS]
    if not alpha_indices:
        return text, False

    idx = rng.choice(alpha_indices)
    if idx + 1 < len(chars) and chars[idx + 1].isalpha() and rng.random() < 0.50:
        chars[idx], chars[idx + 1] = chars[idx + 1], chars[idx]
    else:
        orig = chars[idx]
        repl = rng.choice(QWERTY_NEIGHBORS[orig.lower()])
        chars[idx] = repl.upper() if orig.isupper() else repl
    return "".join(chars), True


class HandController:
    """Stateful sensorimotor model for one online resident session."""

    def __init__(
        self,
        base_ping_ms: int = 48,
        ping_jitter_ms: int = 12,
        reaction_skill: float = 0.55,
        wpm: int = 58,
        typo_rate: float = 0.06,
    ) -> None:
        self.base_ping_ms = max(8, int(base_ping_ms))
        self.ping_jitter_ms = max(2, int(ping_jitter_ms))
        self.reaction_skill = max(0.05, min(0.98, float(reaction_skill)))
        self.wpm = max(22, min(125, int(wpm)))
        self.typo_rate = max(0.0, min(0.25, float(typo_rate)))

        self.attention: AttentionState = AttentionState.FOCUSED
        self.next_attention_shift_tick: int = 45
        self.session_ticks_elapsed: int = 0
        self.busy_until_tick: int = 0

    def step_session_tick(self, current_tick: int, rng: random.Random) -> AttentionState:
        self.session_ticks_elapsed += 1
        if current_tick >= self.next_attention_shift_tick:
            row = ATTENTION_TRANSITIONS[self.attention]
            r = rng.random()
            acc = 0.0
            picked = row[0][0]
            for state, prob in row:
                acc += prob
                if r <= acc:
                    picked = state
                    break
            self.attention = picked
            dwell = rng.randint(35, 140) if picked != AttentionState.AWAY else rng.randint(25, 70)
            self.next_attention_shift_tick = current_tick + dwell
        return self.attention

    def current_ping_ms(self, rng: random.Random) -> int:
        spike = rng.randint(25, 95) if rng.random() < 0.03 else 0
        jitter = int(round(rng.gauss(0.0, self.ping_jitter_ms * 0.5)))
        return max(6, self.base_ping_ms + jitter + spike)

    def fatigue_factor(self) -> float:
        # Mild fatigue climb after ~30 minutes (18,000 ticks at 100ms) of continuous play
        hours_equiv = self.session_ticks_elapsed / 36_000.0
        return min(1.35, 1.0 + max(0.0, hours_equiv - 0.35) * 0.16)

    def sample_reaction_ms(self, rng: random.Random, complexity: float = 1.0) -> int:
        """Sample a right-skewed human reaction latency strictly `>= HUMAN_REACTION_FLOOR_MS`."""
        ping_half = self.current_ping_ms(rng) * 0.45
        # Skilled players center lower, novices higher; log-normal provides natural right tail
        mu = math.log(max(55.0, (175.0 - self.reaction_skill * 78.0) * max(0.75, complexity)))
        sigma = 0.36 + (1.0 - self.reaction_skill) * 0.12
        cognitive = math.exp(rng.gauss(mu, sigma))
        att_mult = ATTENTION_LATENCY_MULTIPLIER[self.attention]
        raw = HUMAN_REACTION_FLOOR_MS + ping_half + cognitive * att_mult * self.fatigue_factor()
        clamped = max(HUMAN_REACTION_FLOOR_MS, min(MAX_REACTION_CAP_MS, int(round(raw))))
        return clamped

    def reaction_delay_ticks(self, rng: random.Random, complexity: float = 1.0) -> Tuple[int, int]:
        """Return `(reaction_ms, delay_in_100ms_ticks)` with minimum 2 ticks (>= 200ms)."""
        ms = self.sample_reaction_ms(rng, complexity=complexity)
        ticks = max(2, int(math.ceil(ms / 100.0)))
        return ms, ticks

    def schedule_action_cooldown(self, current_tick: int, rng: random.Random, complexity: float = 1.0) -> int:
        """Gate next input behind human reaction latency and return the sampled `reaction_ms`."""
        ms, delay_ticks = self.reaction_delay_ticks(rng, complexity=complexity)
        self.busy_until_tick = max(self.busy_until_tick, current_tick + delay_ticks)
        return ms

    def is_input_ready(self, current_tick: int) -> bool:
        if self.attention == AttentionState.AWAY:
            return False
        return current_tick >= self.busy_until_tick

    def click_tile_with_scatter(
        self,
        intended: Coord,
        is_walkable: Callable[[Coord], bool],
        rng: random.Random,
    ) -> Coord:
        """Apply occasional 1-tile pointer slip when distracted or low-precision."""
        slip_prob = 0.03 + (1.0 - self.reaction_skill) * 0.05
        if self.attention == AttentionState.DISTRACTED:
            slip_prob += 0.08
        if rng.random() > slip_prob:
            return intended
        dx, dy = rng.choice(((1, 0), (-1, 0), (0, 1), (0, -1)))
        cand = (intended[0] + dx, intended[1] + dy)
        return cand if is_walkable(cand) else intended

    def rolls_post_kill_extra_swing(self, rng: random.Random) -> bool:
        """Simulate clicking/swinging one extra beat before noticing the target just fell."""
        prob = 0.08 + (1.0 - self.reaction_skill) * 0.14 + (self.base_ping_ms / 900.0)
        return rng.random() < min(0.35, prob)

    def compose_chat(
        self,
        base_phrase: str,
        sender_is_minor: bool,
        audience_contains_minor: bool,
        rng: random.Random,
    ) -> Optional[ChatUtterance]:
        """Validate safety, apply typing cadence & occasional typo, and compute typing duration."""
        safe = enforce_minor_chat_safety(base_phrase.strip(), sender_is_minor, audience_contains_minor)
        if not safe:
            return None

        mutated, had_typo = inject_human_typo(safe, self.typo_rate, rng)
        # Re-verify after typo mutation so no accidental unsafe substring ever slips through
        if enforce_minor_chat_safety(mutated, sender_is_minor, audience_contains_minor) is None:
            return None

        chars_per_sec = max(1.8, (self.wpm * 5.0) / 60.0)
        think_pause_ms = self.sample_reaction_ms(rng, complexity=0.9)
        keystroke_ms = int(round((len(mutated) / chars_per_sec) * 1000.0 * rng.uniform(0.88, 1.16)))
        total_ms = max(HUMAN_REACTION_FLOOR_MS + 120, think_pause_ms + keystroke_ms)
        return ChatUtterance(text=mutated, typing_duration_ms=total_ms, had_typo=had_typo)
