"""RNG semantics for FE13.

Awakening resolves *hit* with the 2RN system: two integers are drawn from
[0,99] and their average is compared against displayed hit. This inflates
high displayed rates and deflates low ones. Everything else (crit, skill
procs, dual strike/guard) uses a single roll.

Using 1RN for hit is the single most common source of wrong survival math,
so it is isolated here and unit-tested.
"""
from __future__ import annotations

import random
from functools import lru_cache


@lru_cache(maxsize=201)
def true_hit(displayed: int) -> float:
    """Exact probability a 2RN check succeeds at `displayed` percent.

    Counts ordered pairs (r1, r2) in [0,99]^2 with r1 + r2 < 2*displayed.
    """
    h = max(0, min(100, int(displayed)))
    n = 2 * h
    if n <= 0:
        return 0.0
    if n >= 199:
        return 1.0
    if n <= 100:
        favourable = n * (n + 1) // 2
    else:
        k = 199 - n
        favourable = 10000 - k * (k + 1) // 2
    return favourable / 10000.0


def roll_2rn(displayed: int, rng: random.Random) -> bool:
    """Sample a 2RN hit check the way the game does."""
    h = max(0, min(100, int(displayed)))
    return (rng.randrange(100) + rng.randrange(100)) < 2 * h


def roll_1rn(displayed: float, rng: random.Random) -> bool:
    """Single-roll check, used for crit / procs / dual strike / dual guard."""
    p = max(0.0, min(100.0, float(displayed)))
    return rng.randrange(100) < p


def clamp_pct(v: float) -> int:
    return int(max(0, min(100, round(v))))
