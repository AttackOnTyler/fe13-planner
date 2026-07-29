"""Single-engagement combat resolver.

Formula sources (Serenes Forest, Awakening > Miscellaneous > Calculations):
  Attack   = Str or Mag + Might + weapon rank bonus + triangle bonus
  Hit      = Weapon Hit + (Skl*3 + Lck)/2 + rank bonus + triangle + support
  Avoid    = (Spd*3 + Lck)/2 + terrain + support
  Critical = Weapon Crit + Skl/2 + support - (enemy Lck + enemy support)
  Double   = (Spd - enemy Spd) >= 5
  Damage   = Attack - (enemy Def or Res + terrain)

Ordering rules that matter and are easy to get wrong:
  * Offensive procs (Luna, Astra...) are applied BEFORE the critical triple.
  * Defensive procs (Pavise, Aegis) are applied AFTER it.
  * Only one offensive proc fires per attack, by priority.
  * Dual Guard is rolled when an attack LANDS, not before the hit check.
  * Dual Strike is rolled per normal/Brave attack, capped at 4 per fight.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

from .entities import (PROC_PRIORITY, PROC_RATE_DIVISOR, TRIANGLE,
                       TRIANGLE_BY_RANK, WEAPON_RANK_BONUS, Combatant, Config,
                       Pair, Weapon)
from .rng import clamp_pct, roll_1rn, roll_2rn, true_hit


# ------------------------------------------------------------ weapon triangle
def triangle_mod(attacker: Combatant, defender: Combatant) -> Tuple[int, int, int]:
    """Returns (attack swing, hit swing, sign) from the attacker's view.

    The magnitude comes from the *advantaged* unit's rank in its own weapon
    type, so an E-rank sword against an axe is only +5 hit and no might.
    """
    sign = TRIANGLE.get((attacker.weapon.wtype, defender.weapon.wtype), 0)
    if sign == 0:
        return 0, 0, 0
    advantaged = attacker if sign > 0 else defender
    rank = advantaged.rank_in(advantaged.weapon.wtype)
    atk_swing, hit_swing = TRIANGLE_BY_RANK.get(rank, (0, 5))
    return sign * atk_swing, sign * hit_swing, sign


def weapon_rank_bonus(unit: Combatant, disadvantaged: bool) -> Tuple[int, int]:
    """Attack/Hit bonus for rank C+. Cancelled under triangle disadvantage."""
    if disadvantaged:
        return 0, 0
    table = WEAPON_RANK_BONUS.get(unit.weapon.wtype)
    if not table:
        return 0, 0
    return table.get(unit.rank_in(unit.weapon.wtype), (0, 0))


# --------------------------------------------------------------- combat stats
def attack_power(attacker: Combatant, defender: Combatant, cfg: Config) -> int:
    w = attacker.weapon
    tri_atk, _, sign = triangle_mod(attacker, defender)
    rank_atk, _ = weapon_rank_bonus(attacker, disadvantaged=sign < 0)
    mt = w.mt
    if w.effective & defender.tags:
        mt = int(mt * cfg.f("effective.multiplier"))
    base = attacker.mag if w.is_magic else attacker.str_
    return base + mt + rank_atk + tri_atk


def displayed_hit(atk: Pair, dfn: Pair, cfg: Config) -> int:
    a, d = atk.lead, dfn.lead
    _, tri_hit, sign = triangle_mod(a, d)
    _, rank_hit = weapon_rank_bonus(a, disadvantaged=sign < 0)
    return clamp_pct(a.base_hit() + rank_hit + tri_hit + atk.support_hit(cfg)
                     - (d.base_avoid() + dfn.support_avoid(cfg)))


def displayed_crit(atk: Pair, dfn: Pair, cfg: Config) -> int:
    return clamp_pct(atk.lead.base_crit() + atk.support_crit(cfg)
                     - (dfn.lead.lck + dfn.support_crit_avoid(cfg)))


def hit_probability(atk: Pair, dfn: Pair, cfg: Config) -> float:
    """True (2RN-adjusted) chance to connect. Hawkeye bypasses the check."""
    if atk.lead.has("Hawkeye"):
        return 1.0
    return true_hit(displayed_hit(atk, dfn, cfg))


def base_damage(attacker: Combatant, defender: Combatant, cfg: Config,
                halve_defence: bool = False) -> int:
    dfn = defender.defence_against(attacker.weapon)
    if halve_defence or attacker.has("Luna+"):
        dfn //= 2
    return max(0, attack_power(attacker, defender, cfg) - dfn)


def doubles(a: Combatant, d: Combatant, cfg: Config) -> bool:
    return a.attack_speed - d.attack_speed >= cfg.f("double.spd_threshold")


def can_counter(defender: Combatant, attack_range: int) -> bool:
    w = defender.weapon
    return (defender.alive and w.wtype not in ("none", "stave")
            and w.min_range <= attack_range <= w.max_range)


# ------------------------------------------------------------------- results
@dataclass
class StrikeResult:
    source: str
    target: str
    kind: str = "lead"       # lead | dual
    hit: bool = False
    guarded: bool = False
    crit: bool = False
    proc: Optional[str] = None
    dealt: int = 0
    lethal_proc: bool = False


@dataclass
class EngagementResult:
    strikes: List[StrikeResult] = field(default_factory=list)
    attacker_hp: int = 0
    defender_hp: int = 0
    attacker_dead: bool = False
    defender_dead: bool = False
    dual_strikes_used: int = 0
    # Damage dealt to the defender, split by who dealt it (for EXP routing).
    damage_by_lead: int = 0
    damage_by_support: int = 0
    killer: Optional[str] = None    # "lead" | "support" | None


# -------------------------------------------------------------------- procs
def choose_proc(unit: Combatant, rng: random.Random) -> Optional[str]:
    """At most one offensive skill fires, resolved by Awakening's priority."""
    for name in PROC_PRIORITY:
        if not unit.has(name):
            continue
        if roll_1rn(unit.skl / PROC_RATE_DIVISOR[name], rng):
            return name
    return None


def defensive_halving(defender: Combatant, weapon: Weapon,
                      rng: random.Random) -> bool:
    """Pavise/Aegis (and their always-on + variants) halve the final damage.

    ASSUMPTION: Pavise gates on melee physical weapons, Aegis on magic or
    range 2+. Documented in README; not independently confirmed.
    """
    melee_phys = weapon.is_melee_physical
    ranged_or_magic = weapon.is_magic or weapon.max_range >= 2
    if melee_phys and defender.has("Pavise+"):
        return True
    if ranged_or_magic and defender.has("Aegis+"):
        return True
    if melee_phys and defender.has("Pavise") and roll_1rn(defender.skl, rng):
        return True
    if ranged_or_magic and defender.has("Aegis") and roll_1rn(defender.skl, rng):
        return True
    return False


# ------------------------------------------------------------------- strikes
def _resolve_strike(src_pair: Pair, dst_pair: Pair, kind: str, cfg: Config,
                    rng: random.Random) -> StrikeResult:
    src = src_pair.support if kind == "dual" else src_pair.lead
    dst = dst_pair.lead
    r = StrikeResult(source=src.name, target=dst.name, kind=kind)

    # --- accuracy -----------------------------------------------------------
    if kind == "dual":
        _, tri_hit, sign = triangle_mod(src, dst)
        _, rank_hit = weapon_rank_bonus(src, disadvantaged=sign < 0)
        shown = clamp_pct(src.base_hit() + rank_hit + tri_hit
                          + src_pair.support_hit(cfg)
                          - (dst.base_avoid() + dst_pair.support_avoid(cfg)))
    else:
        shown = displayed_hit(src_pair, dst_pair, cfg)
    if not (src.has("Hawkeye") or roll_2rn(shown, rng)):
        return r
    r.hit = True

    # --- Dual Guard is rolled only once the attack has landed ---------------
    if roll_1rn(dst_pair.dual_guard_rate(cfg, src.weapon), rng):
        r.guarded = True
        return r

    # --- one offensive proc, resolved before the critical triple ------------
    proc = choose_proc(src, rng)
    r.proc = proc
    if proc == "Lethality":
        r.lethal_proc = True
        r.dealt = dst.hp
        dst.hp = 0
        return r

    crit_shown = clamp_pct(src.base_crit() + src_pair.support_crit(cfg)
                           - (dst.lck + dst_pair.support_crit_avoid(cfg)))
    r.crit = roll_1rn(crit_shown, rng)
    halve_out = defensive_halving(dst, src.weapon, rng)

    def one_hit(halve_def: bool, half_damage: bool) -> int:
        dmg = base_damage(src, dst, cfg, halve_defence=halve_def)
        if proc == "Ignis":
            dmg += (src.str_ if src.weapon.is_magic else src.mag) // 2
        elif proc == "Vengeance":
            dmg += (src.hp_max - src.hp) // 2
        if half_damage:
            dmg //= 2
        if r.crit:
            dmg = int(dmg * cfg.f("crit.multiplier"))
        if halve_out:
            dmg //= 2
        return max(0, dmg)

    if proc == "Astra":
        total = sum(one_hit(False, True) for _ in range(5))
    elif proc == "Aether":
        total = one_hit(False, False) + one_hit(True, False)   # Sol, then Luna
    else:
        total = one_hit(proc == "Luna", False)

    r.dealt = total
    dst.hp = max(0, dst.hp - total)

    if proc in ("Sol", "Aether"):
        src.hp = min(src.hp_max, src.hp + total // 2)

    # Counter reflects melee damage straight back at the striker.
    if dst.has("Counter") and src.weapon.is_melee_physical and total > 0:
        src.hp = max(0, src.hp - total)
    return r


def _attack_sequence(src_pair: Pair, dst_pair: Pair, cfg: Config,
                     rng: random.Random, res: EngagementResult,
                     crediting_defender: bool) -> None:
    """One 'attack' by the lead, plus Brave repeats, plus Dual Strike rolls."""
    reps = 2 if src_pair.lead.weapon.is_brave else 1
    for _ in range(reps):
        if not (src_pair.lead.alive and dst_pair.lead.alive):
            return
        strike = _resolve_strike(src_pair, dst_pair, "lead", cfg, rng)
        res.strikes.append(strike)
        _credit(res, strike, crediting_defender, dst_pair)

        # Dual Strike is rolled after each normal/Brave attack, max 4 a fight.
        if (src_pair.has_partner and dst_pair.lead.alive
                and res.dual_strikes_used < cfg.f("dual_strike.max_per_fight")
                and roll_1rn(src_pair.dual_strike_rate(cfg), rng)):
            res.dual_strikes_used += 1
            ds = _resolve_strike(src_pair, dst_pair, "dual", cfg, rng)
            res.strikes.append(ds)
            _credit(res, ds, crediting_defender, dst_pair)


def _credit(res: EngagementResult, strike: StrikeResult,
            crediting_defender: bool, dst_pair: Pair) -> None:
    """Track damage dealt to the engagement's *defender* for EXP purposes."""
    if crediting_defender or strike.dealt <= 0:
        return
    if strike.kind == "dual":
        res.damage_by_support += strike.dealt
    else:
        res.damage_by_lead += strike.dealt
    if not dst_pair.lead.alive and res.killer is None:
        res.killer = "support" if strike.kind == "dual" else "lead"


def simulate_engagement(attacker: Pair, defender: Pair, cfg: Config,
                        rng: random.Random, attack_range: int = 1) -> EngagementResult:
    """Resolve one full round of combat.

    NOTE: mutates the HP of the Pairs passed in. analysis.montecarlo clones
    before every trial.
    """
    res = EngagementResult()
    counters = can_counter(defender.lead, attack_range)
    vantage = defender.lead.has("Vantage+") and counters

    order: List[Tuple[Pair, Pair, bool]] = []
    if vantage:
        order.append((defender, attacker, True))
        order.append((attacker, defender, False))
    else:
        order.append((attacker, defender, False))
        if counters:
            order.append((defender, attacker, True))

    for src, dst, is_counter in order:
        if src.lead.alive and dst.lead.alive:
            _attack_sequence(src, dst, cfg, rng, res, is_counter)

    # Follow-up attack, taken after the opponent has had their swing.
    if attacker.lead.alive and defender.lead.alive:
        if doubles(attacker.lead, defender.lead, cfg):
            _attack_sequence(attacker, defender, cfg, rng, res, False)
        elif counters and doubles(defender.lead, attacker.lead, cfg):
            _attack_sequence(defender, attacker, cfg, rng, res, True)

    res.attacker_hp = attacker.lead.hp
    res.defender_hp = defender.lead.hp
    res.attacker_dead = not attacker.lead.alive
    res.defender_dead = not defender.lead.alive
    return res
