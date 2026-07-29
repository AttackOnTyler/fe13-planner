"""Team builder: which pairs to field, and who leads.

Pairing is not symmetric. The lead fights; the partner donates stats, Dual
Strikes and Dual Guards. So Frederick behind Chrom and Chrom behind Frederick
are different units, and the tool evaluates both orderings.

Scoring is deliberately transparent rather than clever: survival against the
chapter's roster, kill rate against it, and the Dual rates, combined with
weights you can see and change. A hidden score you cannot argue with is
useless for planning.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from . import pairup
from . import combat
from . import analysis
from .entities import Combatant, Config, Pair


@dataclass
class PairingScore:
    lead: str
    partner: str
    level: str
    survival: float           # mean P(surviving one engagement) vs the roster
    kill_rate: float          # mean P(killing the enemy) vs the roster
    dual_strike: int
    dual_guard: int
    bonuses: Dict[str, int] = field(default_factory=dict)
    score: float = 0.0

    def label(self) -> str:
        return f"{self.lead} / {self.partner}"


DEFAULT_WEIGHTS = {"survival": 1.0, "kill_rate": 0.6,
                   "dual_strike": 0.002, "dual_guard": 0.004}


def build_pair(lead: Combatant, partner: Optional[Combatant],
               level: str = "none") -> Pair:
    """Apply Pair Up stat bonuses and return a combat-ready Pair."""
    if partner is None:
        return Pair(copy.deepcopy(lead))
    boosted = pairup.apply_pair_up(lead, partner, level)
    return Pair(boosted, support=copy.deepcopy(partner), level=level)


def evaluate_pairing(lead: Combatant, partner: Optional[Combatant],
                     enemies: Sequence[Pair], cfg: Config, level: str = "none",
                     trials: int = 400, seed: Optional[int] = None,
                     weights: Optional[Dict[str, float]] = None) -> PairingScore:
    """Average this pairing's performance across the chapter's enemy types."""
    weights = weights or DEFAULT_WEIGHTS
    pair = build_pair(lead, partner, level)
    survivals: List[float] = []
    kills: List[float] = []
    for i, foe in enumerate(enemies):
        # Attacking: how often do we kill and stay alive?
        atk = analysis.montecarlo(pair, foe, cfg, trials=trials,
                                  seed=None if seed is None else seed + i)
        kills.append(atk.p_defender_dies)
        # Defending: how often do we survive being attacked?
        dfn = analysis.montecarlo(foe, pair, cfg, trials=trials,
                                  seed=None if seed is None else seed + 500 + i)
        survivals.append(1.0 - dfn.p_defender_dies)

    n = max(1, len(enemies))
    surv = sum(survivals) / n
    kill = sum(kills) / n
    ds = pair.dual_strike_rate(cfg)
    dg = pair.dual_guard_rate(cfg, enemies[0].lead.weapon) if enemies else 0

    bonuses: Dict[str, int] = {}
    if partner is not None:
        stats = {"str": partner.str_, "mag": partner.mag, "skl": partner.skl,
                 "spd": partner.spd, "lck": partner.lck, "def": partner.def_,
                 "res": partner.res, "mov": 0}
        bonuses = pairup.pair_up_bonus(stats, partner.class_name, level)

    score = (weights["survival"] * surv + weights["kill_rate"] * kill
             + weights["dual_strike"] * ds + weights["dual_guard"] * dg)
    return PairingScore(
        lead=lead.name, partner=partner.name if partner else "(solo)",
        level=level, survival=surv, kill_rate=kill, dual_strike=ds,
        dual_guard=dg, bonuses=bonuses, score=score)


def rank_pairings(roster: Sequence[Combatant], enemies: Sequence[Pair],
                  cfg: Config, supports: Optional[Dict[Tuple[str, str], str]] = None,
                  trials: int = 300, seed: Optional[int] = 1,
                  weights: Optional[Dict[str, float]] = None,
                  include_solo: bool = True) -> List[PairingScore]:
    """Score every ordered pairing in the roster. Both directions, always."""
    supports = supports or {}
    out: List[PairingScore] = []
    for lead in roster:
        if include_solo:
            out.append(evaluate_pairing(lead, None, enemies, cfg, "none",
                                        trials, seed, weights))
        for partner in roster:
            if partner.name == lead.name:
                continue
            level = supports.get((lead.name, partner.name)) \
                or supports.get((partner.name, lead.name)) or "none"
            out.append(evaluate_pairing(lead, partner, enemies, cfg, level,
                                        trials, seed, weights))
    out.sort(key=lambda s: -s.score)
    return out


def select_deployment(scored: Sequence[PairingScore], slots: int,
                      required: Sequence[str] = ()) -> List[PairingScore]:
    """Greedy pick of the best pairings that don't reuse a unit.

    Greedy, not optimal: the exact problem is a maximum-weight matching, but
    greedy is within a hair of it at these roster sizes and stays explainable.
    `required` forces units into the field (Chrom, or a chapter's escort).
    """
    used: set = set()
    chosen: List[PairingScore] = []

    for name in required:
        for s in scored:
            if s.lead != name and s.partner != name:
                continue
            if s.lead in used or (s.partner != "(solo)" and s.partner in used):
                continue
            chosen.append(s)
            used.add(s.lead)
            if s.partner != "(solo)":
                used.add(s.partner)
            break

    for s in scored:
        if len(chosen) >= slots:
            break
        if s.lead in used or (s.partner != "(solo)" and s.partner in used):
            continue
        chosen.append(s)
        used.add(s.lead)
        if s.partner != "(solo)":
            used.add(s.partner)
    return chosen


def deployment_summary(chosen: Sequence[PairingScore], slots: int) -> str:
    bodies = sum(1 if s.partner == "(solo)" else 2 for s in chosen)
    return (f"{len(chosen)} pairs fielded of {slots} slots, "
            f"{bodies} units committed")
