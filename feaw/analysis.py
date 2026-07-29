"""Distributional answers on top of the resolver.

The planner never asks "will this work?" -- it asks "what fraction of the time
does this work, and what does the bad tail look like?"
"""
from __future__ import annotations

import copy
import random
import statistics
from dataclasses import dataclass
from typing import Dict, List, Optional

from . import combat
from .entities import Config, Pair


def clone(pair: Pair) -> Pair:
    return copy.deepcopy(pair)


@dataclass
class Forecast:
    """What the game's battle preview would show, plus the true hit rates."""
    atk_name: str
    dfn_name: str
    displayed_hit: int
    true_hit: float
    displayed_crit: int
    damage_per_hit: int
    attacker_doubles: bool
    defender_counters: bool
    counter_displayed_hit: Optional[int]
    counter_true_hit: Optional[float]
    counter_damage: Optional[int]
    counter_displayed_crit: Optional[int]
    defender_doubles: bool
    dual_strike_rate: int
    dual_guard_rate: int
    enemy_dual_strike_rate: int
    enemy_dual_guard_rate: int
    support_rank: int


def forecast(atk: Pair, dfn: Pair, cfg: Config, attack_range: int = 1) -> Forecast:
    counters = combat.can_counter(dfn.lead, attack_range)
    c_hit = c_true = c_dmg = c_crit = None
    if counters:
        c_hit = combat.displayed_hit(dfn, atk, cfg)
        c_true = combat.hit_probability(dfn, atk, cfg)
        c_dmg = combat.base_damage(dfn.lead, atk.lead, cfg)
        c_crit = combat.displayed_crit(dfn, atk, cfg)
    return Forecast(
        atk_name=atk.lead.name, dfn_name=dfn.lead.name,
        displayed_hit=combat.displayed_hit(atk, dfn, cfg),
        true_hit=combat.hit_probability(atk, dfn, cfg),
        displayed_crit=combat.displayed_crit(atk, dfn, cfg),
        damage_per_hit=combat.base_damage(atk.lead, dfn.lead, cfg),
        attacker_doubles=combat.doubles(atk.lead, dfn.lead, cfg),
        defender_counters=counters,
        counter_displayed_hit=c_hit, counter_true_hit=c_true,
        counter_damage=c_dmg, counter_displayed_crit=c_crit,
        defender_doubles=counters and combat.doubles(dfn.lead, atk.lead, cfg),
        dual_strike_rate=atk.dual_strike_rate(cfg),
        dual_guard_rate=atk.dual_guard_rate(cfg, dfn.lead.weapon),
        enemy_dual_strike_rate=dfn.dual_strike_rate(cfg),
        enemy_dual_guard_rate=dfn.dual_guard_rate(cfg, atk.lead.weapon),
        support_rank=atk.support_rank(cfg),
    )


@dataclass
class Outcome:
    trials: int
    p_defender_dies: float
    p_attacker_dies: float
    attacker_hp_mean: float
    attacker_hp_p5: int          # the bad tail is what ends runs
    attacker_hp_min: int
    defender_hp_mean: float
    p_dual_strike: float
    p_dual_guard: float
    hp_histogram: Dict[int, int]


def montecarlo(atk: Pair, dfn: Pair, cfg: Config, trials: int = 10000,
               seed: Optional[int] = None, attack_range: int = 1) -> Outcome:
    rng = random.Random(seed)
    a_hps: List[int] = []
    d_hps: List[int] = []
    a_dead = d_dead = ds = dg = 0
    for _ in range(trials):
        a, d = clone(atk), clone(dfn)
        r = combat.simulate_engagement(a, d, cfg, rng, attack_range)
        a_hps.append(r.attacker_hp)
        d_hps.append(r.defender_hp)
        a_dead += r.attacker_dead
        d_dead += r.defender_dead
        ds += any(s.kind == "dual" for s in r.strikes)
        dg += any(s.guarded for s in r.strikes)
    a_sorted = sorted(a_hps)
    hist: Dict[int, int] = {}
    for h in a_hps:
        hist[h] = hist.get(h, 0) + 1
    return Outcome(
        trials=trials,
        p_defender_dies=d_dead / trials,
        p_attacker_dies=a_dead / trials,
        attacker_hp_mean=statistics.fmean(a_hps),
        attacker_hp_p5=a_sorted[max(0, int(0.05 * trials) - 1)],
        attacker_hp_min=a_sorted[0],
        defender_hp_mean=statistics.fmean(d_hps),
        p_dual_strike=ds / trials,
        p_dual_guard=dg / trials,
        hp_histogram=dict(sorted(hist.items())),
    )


def survive_enemy_phase(unit: Pair, attackers: List[Pair], cfg: Config,
                        trials: int = 5000, seed: Optional[int] = None,
                        ranges: Optional[List[int]] = None) -> float:
    """P(unit survives every enemy in `attackers`, attacking in order).

    Ordering matters: each enemy swings at the running HP total, so the same
    set of enemies in a different order is a different survival number.
    """
    rng = random.Random(seed)
    ranges = ranges or [1] * len(attackers)
    survived = 0
    for _ in range(trials):
        me = clone(unit)
        for foe, rg in zip(attackers, ranges):
            if not me.lead.alive:
                break
            combat.simulate_engagement(clone(foe), me, cfg, rng, rg)
        survived += me.lead.alive
    return survived / trials
