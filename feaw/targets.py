"""Stat breakpoints, and the probability of hitting them in time.

The question this answers is the one that actually drives a Lunatic+ run:
*"Chrom needs 13 Speed by Chapter 5 or the Myrmidons double him. He is on 9
with a 60% growth and four levels to get there. What are the odds?"*

Breakpoints are discrete and knife-edged -- one point of Speed flips being
doubled to not being doubled, which roughly halves incoming damage. So the
useful output is not "expected Speed" but P(Speed >= 13 by level N).

Level-ups are independent Bernoulli trials at the growth rate, so this is an
exact binomial, not a simulation. Growths above 100 give a guaranteed point
plus a Bernoulli trial on the remainder.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional, Sequence

from . import combat
from .entities import Combatant, Config, Pair

STATS = ("hp", "str", "mag", "skl", "spd", "lck", "def", "res")


# ------------------------------------------------------------- growth maths
def p_at_least(levels: int, growth: int, needed: int) -> float:
    """P(gaining at least `needed` points in `levels` level-ups)."""
    if needed <= 0:
        return 1.0
    if levels <= 0:
        return 0.0
    guaranteed = levels * (growth // 100)
    needed -= guaranteed
    if needed <= 0:
        return 1.0
    p = (growth % 100) / 100.0
    if p <= 0:
        return 0.0
    if needed > levels:
        return 0.0
    return sum(math.comb(levels, k) * p ** k * (1 - p) ** (levels - k)
               for k in range(needed, levels + 1))


def expected_gain(levels: int, growth: int) -> float:
    return levels * growth / 100.0


def levels_needed_for(growth: int, needed: int, confidence: float = 0.8,
                      cap: int = 40) -> Optional[int]:
    """Fewest level-ups to reach `needed` points with the given confidence."""
    for lv in range(0, cap + 1):
        if p_at_least(lv, growth, needed) >= confidence:
            return lv
    return None


# -------------------------------------------------------------- breakpoints
@dataclass
class Breakpoint:
    stat: str
    value: int
    current: int
    reason: str
    severity: str            # "critical" | "important" | "nice"
    levels_available: int = 0
    growth: int = 0

    @property
    def shortfall(self) -> int:
        return max(0, self.value - self.current)

    @property
    def met(self) -> bool:
        return self.shortfall == 0

    def probability(self) -> float:
        if self.met:
            return 1.0
        return p_at_least(self.levels_available, self.growth, self.shortfall)

    def verdict(self) -> str:
        if self.met:
            return "met"
        p = self.probability()
        if p >= 0.85:
            return "likely"
        if p >= 0.5:
            return "coin-flip"
        if p > 0.0:
            return "unlikely"
        return "unreachable"


def speed_to_avoid_double(enemy: Combatant, cfg: Config) -> int:
    """Doubling needs a 5-point Speed lead, so you need enemy Spd - 4."""
    return enemy.spd - int(cfg.f("double.spd_threshold")) + 1


def speed_to_double(enemy: Combatant, cfg: Config) -> int:
    return enemy.spd + int(cfg.f("double.spd_threshold"))


def defence_to_survive(unit: Combatant, enemy: Combatant, cfg: Config,
                       hits: int) -> int:
    """Lowest Def (or Res) that keeps `hits` connected attacks non-fatal."""
    magic = enemy.weapon.is_magic
    start = unit.res if magic else unit.def_
    for stat in range(start, start + 60):
        probe = _with_stat(unit, "res" if magic else "def", stat)
        dmg = combat.base_damage(enemy, probe, cfg)
        if dmg * hits < unit.hp_max:
            return stat
    return start + 60


def power_to_one_round(unit: Combatant, enemy: Combatant, cfg: Config) -> int:
    """Lowest Str (or Mag) that kills this enemy in one engagement."""
    magic = unit.weapon.is_magic
    key = "mag" if magic else "str"
    start = unit.mag if magic else unit.str_
    for stat in range(start, start + 60):
        probe = _with_stat(unit, key, stat)
        dmg = combat.base_damage(probe, enemy, cfg)
        hits = 2 if combat.doubles(probe, enemy, cfg) else 1
        if dmg * hits >= enemy.hp_max:
            return stat
    return start + 60


def _with_stat(unit: Combatant, stat: str, value: int) -> Combatant:
    import copy
    probe = copy.copy(unit)
    setattr(probe, {"str": "str_", "def": "def_"}.get(stat, stat), value)
    return probe


def breakpoints_against(unit: Combatant, enemies: Sequence[Combatant],
                        cfg: Config, growths: Dict[str, int],
                        levels_available: int = 0,
                        expected_hits: int = 3) -> List[Breakpoint]:
    """Every stat threshold this roster imposes on this unit.

    Deduplicated to the hardest requirement per stat, because clearing the
    worst enemy's bar clears everyone else's.
    """
    found: List[Breakpoint] = []
    for e in enemies:
        found.append(Breakpoint(
            "spd", speed_to_avoid_double(e, cfg), unit.spd,
            f"not doubled by {e.name}", "critical"))
        found.append(Breakpoint(
            "spd", speed_to_double(e, cfg), unit.spd,
            f"doubles {e.name}", "nice"))
        stat = "res" if e.weapon.is_magic else "def"
        found.append(Breakpoint(
            stat, defence_to_survive(unit, e, cfg, expected_hits),
            unit.res if stat == "res" else unit.def_,
            f"survives {expected_hits} hits from {e.name}", "critical"))
        key = "mag" if unit.weapon.is_magic else "str"
        found.append(Breakpoint(
            key, power_to_one_round(unit, e, cfg),
            unit.mag if key == "mag" else unit.str_,
            f"one-rounds {e.name}", "important"))

    hardest: Dict[str, Breakpoint] = {}
    for bp in found:
        bp.levels_available = levels_available
        bp.growth = growths.get(bp.stat, 0)
        seen = hardest.get(f"{bp.stat}:{bp.severity}")
        if seen is None or bp.value > seen.value:
            hardest[f"{bp.stat}:{bp.severity}"] = bp
    order = {"critical": 0, "important": 1, "nice": 2}
    return sorted(hardest.values(),
                  key=lambda b: (order[b.severity], -b.shortfall))


@dataclass
class UnitOutlook:
    name: str
    breakpoints: List[Breakpoint]

    @property
    def critical_failures(self) -> List[Breakpoint]:
        return [b for b in self.breakpoints
                if b.severity == "critical" and b.probability() < 0.5]

    @property
    def readiness(self) -> float:
        """Joint probability of clearing every critical bar.

        Independence across stats is an approximation -- level-ups roll each
        stat separately, so it holds for the roll itself, but not for the
        underlying question of whether the unit gets enough EXP at all.
        """
        crit = [b for b in self.breakpoints if b.severity == "critical"]
        p = 1.0
        for b in crit:
            p *= b.probability()
        return p

    def verdict(self) -> str:
        if not self.breakpoints:
            return "no requirements"
        r = self.readiness
        if r >= 0.85:
            return "ready"
        if r >= 0.5:
            return "borderline"
        if r > 0.15:
            return "behind"
        return "bench or reclass"


def outlook(unit: Combatant, enemies: Sequence[Combatant], cfg: Config,
            growths: Dict[str, int], levels_available: int = 0,
            expected_hits: int = 3) -> UnitOutlook:
    return UnitOutlook(unit.name, breakpoints_against(
        unit, enemies, cfg, growths, levels_available, expected_hits))
