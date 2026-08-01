"""The battle forecast: the four numbers the game prints before you commit.

Sources, all Serenes Forest > Awakening > Miscellaneous > Calculations:

    Attack   = Str or Mag + Might + weapon rank bonus + triangle bonus
    Hit      = Weapon Hit + (Skl*3 + Lck)/2 + rank bonus + triangle + support
    Avoid    = (Spd*3 + Lck)/2 + terrain + support
    Critical = Weapon Crit + Skl/2 + support - (enemy Lck + enemy support)
    Double   = (Spd - enemy Spd) >= 5
    Damage   = Attack - (enemy Def or Res + terrain)

Awakening floors after each bracketed expression rather than per term, which
is why Hit is `(skl*3 + lck)//2` and not `skl*1.5 + lck*0.5` -- the two
disagree by a point on odd stat lines.

This is a **port** of feaw/combat.py, not a rewrite. That module was modified
in zero of prototype 1's twelve commits and is the one part of it worth
keeping. `test_the_port_agrees_with_the_sourced_resolver` drives both over 400
generated matchups and requires exact agreement, so a transcription slip
cannot survive. It is copied rather than imported so that fe2 stands alone and
deleting prototype 1 breaks nothing.

## What this deliberately does not do

It computes the *displayed* numbers only -- no dice, no strike sequence, no
procs. Resolution is the next layer and reads these.

Everything it cannot account for goes on `Forecast.unmodelled` as readable
text rather than being silently ignored: Pair Up stat bonuses, Dual Support,
unknown weapon ranks, and per-weapon effects like Nosferatu's drain. A
forecast that quietly omits a Pair Up bonus is worse than one that says it is
omitting it, because only the second can be checked against the screen.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, Optional, Tuple

from .armoury import Armoury, Weapon
from .pairup import (boosted, dual_support, pair_up_bonus,
                     support_rank)
from .rules import manhattan
from .state import COMBAT_STATS, State, Tile, UnitState

# Sword > Axe > Lance > Sword. Key is (attacker wtype, defender wtype).
TRIANGLE = {
    ("sword", "axe"): 1, ("axe", "sword"): -1,
    ("axe", "lance"): 1, ("lance", "axe"): -1,
    ("lance", "sword"): 1, ("sword", "lance"): -1,
}

# The triangle effect scales with the *advantaged* side's rank in its own
# weapon type, so an E-rank sword against an axe is +5 Hit and no Might.
TRIANGLE_BY_RANK = {
    "E": (0, 5), "D": (0, 5), "C": (0, 10), "B": (1, 10), "A": (1, 15),
    "S": (1, 15),
}

# Bonus for wielding a matching weapon at C or better. Cancelled entirely
# under triangle disadvantage.
WEAPON_RANK_BONUS = {
    "sword": {"C": (1, 0), "B": (2, 0), "A": (3, 0), "S": (3, 0)},
    "lance": {"C": (1, 0), "B": (1, 5), "A": (2, 5), "S": (2, 5)},
    "bow":   {"C": (1, 0), "B": (1, 5), "A": (2, 5), "S": (2, 5)},
    "tome":  {"C": (1, 0), "B": (1, 5), "A": (2, 5), "S": (2, 5)},
    "axe":   {"C": (0, 5), "B": (0, 10), "A": (1, 10), "S": (1, 10)},
}

CRIT_MULTIPLIER = 3          # confirmed: criticals triple damage
EFFECTIVE_MULTIPLIER = 3     # confirmed: effective weapons triple Might
DOUBLE_THRESHOLD = 5         # confirmed: double at (Spd - enemy Spd) >= 5


class ForecastError(Exception):
    """A matchup this build cannot answer, raised where the gap actually is."""


# ------------------------------------------------------------------ helpers
def clamp_pct(v: int) -> int:
    return int(max(0, min(100, v)))


def true_hit(displayed: int) -> float:
    """Exact probability a 2RN check succeeds at `displayed` percent.

    Awakening averages two draws from [0,99] against displayed Hit, which
    inflates high rates and deflates low ones. Using 1RN here is the single
    most common source of wrong survival maths, so it is kept explicit.
    """
    h = clamp_pct(displayed)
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


def _rank_in(unit: UnitState, wtype: str) -> str:
    return unit.ranks.get(wtype, "E")


def _triangle(attacker: Weapon, a_unit: UnitState,
              defender: Weapon, d_unit: UnitState) -> Tuple[int, int, int]:
    """(attack swing, hit swing, sign) from the attacker's point of view."""
    sign = TRIANGLE.get((attacker.wtype, defender.wtype), 0)
    if sign == 0:
        return 0, 0, 0
    if sign > 0:
        rank = _rank_in(a_unit, attacker.wtype)
    else:
        rank = _rank_in(d_unit, defender.wtype)
    atk_swing, hit_swing = TRIANGLE_BY_RANK.get(rank, (0, 5))
    return sign * atk_swing, sign * hit_swing, sign


def _rank_bonus(unit: UnitState, weapon: Weapon,
                disadvantaged: bool) -> Tuple[int, int]:
    if disadvantaged:
        return 0, 0
    table = WEAPON_RANK_BONUS.get(weapon.wtype)
    if not table:
        return 0, 0
    return table.get(_rank_in(unit, weapon.wtype), (0, 0))


# ------------------------------------------------------------------ results
@dataclass(frozen=True)
class Side:
    """One half of the forecast screen."""
    unit: str
    weapon: str
    hit: int                  # displayed Hit, 0-100
    damage: int               # per connecting strike, before a critical
    crit: int                 # displayed Crit, 0-100
    doubles: bool
    attacks: int              # 1, 2 doubling or Brave, 4 for both
    true_hit: float           # the 2RN probability the screen does not show
    # HP this unit takes back per connecting strike, from a draining weapon.
    # The game does not print it; whether an attack is worth making against a
    # Nosferatu user is entirely this number against `damage`.
    drain: int = 0

    @property
    def crit_damage(self) -> int:
        return self.damage * CRIT_MULTIPLIER

    @property
    def max_damage(self) -> int:
        """Everything connecting, no criticals. What 'can this kill' asks."""
        return self.damage * self.attacks


@dataclass(frozen=True)
class Forecast:
    attacker: Side
    defender: Optional[Side]      # None when the defender cannot reach back
    range: int
    unmodelled: Tuple[str, ...] = ()


# --------------------------------------------------------------- the maths
def stat(unit: UnitState, name: str) -> int:
    return int(unit.stats.get(name, 0))


def attack_power(a: UnitState, aw: Weapon, d: UnitState, dw: Weapon) -> int:
    tri_atk, _, sign = _triangle(aw, a, dw, d)
    rank_atk, _ = _rank_bonus(a, aw, disadvantaged=sign < 0)
    mt = aw.mt
    if set(aw.effective) & set(d.tags):
        mt = mt * EFFECTIVE_MULTIPLIER
    base = stat(a, "mag") if aw.is_magic else stat(a, "str")
    return base + mt + rank_atk + tri_atk


def base_hit(unit: UnitState, weapon: Weapon) -> int:
    return weapon.hit + (stat(unit, "skl") * 3 + stat(unit, "lck")) // 2


def base_avoid(unit: UnitState, terrain_avo: int) -> int:
    return (stat(unit, "spd") * 3 + stat(unit, "lck")) // 2 + terrain_avo


def displayed_hit(a: UnitState, aw: Weapon, d: UnitState, dw: Weapon,
                  d_terrain_avo: int, a_support_hit: int = 0,
                  d_support_avo: int = 0) -> int:
    """Dual Support Hit is the attacker's; Dual Support Avoid is the
    defender's. They are separate columns of the same table and pairing them
    up wrongly is invisible in any single matchup."""
    if "Hawkeye" in a.skills:
        return 100
    _, tri_hit, sign = _triangle(aw, a, dw, d)
    _, rank_hit = _rank_bonus(a, aw, disadvantaged=sign < 0)
    return clamp_pct(base_hit(a, aw) + rank_hit + tri_hit + a_support_hit
                     - (base_avoid(d, d_terrain_avo) + d_support_avo))


def displayed_crit(a: UnitState, aw: Weapon, d: UnitState,
                   a_support_crit: int = 0,
                   d_support_crit_avo: int = 0) -> int:
    return clamp_pct(aw.crit + stat(a, "skl") // 2 + a_support_crit
                     - (stat(d, "lck") + d_support_crit_avo))


def damage_after_defence(a: UnitState, aw: Weapon, d: UnitState, dw: Weapon,
                         d_terrain_def: int,
                         halve_defence: bool = False) -> int:
    """Attack minus defence, with terrain folded in *before* any halving.

    The order matters: Luna halves (Def + terrain), not Def alone. `Luna+` is
    the always-on Lunatic+ variant and needs no roll, so it belongs here
    rather than in the resolver -- it changes the number the screen shows.
    """
    defence = stat(d, "res") if aw.is_magic else stat(d, "def")
    defence += d_terrain_def
    if halve_defence or "Luna+" in a.skills:
        defence //= 2
    return max(0, attack_power(a, aw, d, dw) - defence)


def will_double(a: UnitState, d: UnitState) -> bool:
    # Awakening removed weapon weight entirely: attack speed IS Speed.
    return stat(a, "spd") - stat(d, "spd") >= DOUBLE_THRESHOLD


# ----------------------------------------------------------------- entry
def forecast(state: State, attacker: str, defender: str, *,
             armoury: Armoury, grid=None,
             from_tile: Optional[Tile] = None) -> Forecast:
    """The forecast screen for one matchup, from the folded state.

    `from_tile` is the tile the attacker is *proposing* to stand on, and
    defaults to where they already stand. It exists because a forecast is a
    question about a move that has not happened: staging a move never touches
    the log, so a unit that must walk before striking is still at its old
    position in `state`. `Rules.actions_from` is parameterised by the same
    tile, and the two must agree or the interface offers attacks the forecast
    then refuses.

    `grid` is optional: without it, terrain contributes nothing and that is
    listed on `unmodelled`. With it, the Def and Avo bonuses of each unit's
    own tile apply -- the defender's to the incoming attack, the attacker's
    (from `from_tile`, not from where they started) to the counter.
    """
    a = _unit(state, attacker)
    d = _unit(state, defender)
    aw = _weapon(armoury, a)

    origin = tuple(from_tile) if from_tile is not None else a.pos
    band = manhattan(origin, d.pos)
    if band not in aw.reach:
        raise ForecastError(
            f"{a.name} cannot reach {d.name} at range {band} with "
            f"{aw.name} (strikes at {', '.join(str(r) for r in aw.reach)})")

    dw = armoury.weapon(d.weapon) if d.weapon else None
    a_terrain = _terrain(grid, origin)
    d_terrain = _terrain(grid, d.pos)

    notes = _notes(state, a, d, aw, dw, grid)

    # A defender with no weapon still needs one for the triangle lookup; an
    # unarmed unit has no type, so it neither gives nor takes a swing.
    facing = dw or Weapon(name="Unarmed", wtype="none", rank="E", mt=0,
                          hit=0, crit=0, reach=(1,))

    # Pair Up changes what a unit IS, so it is folded in before any formula
    # runs -- exactly as the game's status screen shows the boosted line.
    # Dual Support changes what a matchup READS, so it is passed alongside.
    a_eff, d_eff = boosted(state, a), boosted(state, d)
    a_sup = dual_support(support_rank(state, a, origin))
    d_sup = dual_support(support_rank(state, d, d.pos))

    att_side = _side(a_eff, aw, d_eff, facing, d_terrain, a_sup, d_sup)

    counters = dw is not None and d.alive and band in dw.reach
    def_side = (_side(d_eff, dw, a_eff, aw, a_terrain, d_sup, a_sup)
                if counters else None)

    return Forecast(attacker=att_side, defender=def_side, range=band,
                    unmodelled=tuple(notes))


def _side(a: UnitState, aw: Weapon, d: UnitState, dw: Weapon,
          d_terrain: Tuple[int, int],
          a_sup: Tuple[int, int, int, int] = (0, 0, 0, 0),
          d_sup: Tuple[int, int, int, int] = (0, 0, 0, 0)) -> Side:
    d_def, d_avo = d_terrain
    # Support tuples are (hit, avoid, crit, crit avoid): the attacker
    # contributes its Hit and Crit, the defender its Avoid and Crit-avoid.
    hit = displayed_hit(a, aw, d, dw, d_avo, a_sup[0], d_sup[1])
    doubling = will_double(a, d)
    attacks = 2 if aw.is_brave else 1
    if doubling:
        attacks *= 2
    damage = damage_after_defence(a, aw, d, dw, d_def)
    return Side(
        unit=a.name, weapon=aw.name, hit=hit,
        damage=damage,
        crit=displayed_crit(a, aw, d, a_sup[2], d_sup[3]),
        doubles=doubling, attacks=attacks, true_hit=true_hit(hit),
        drain=damage // 2 if aw.drains else 0)


def _unit(state: State, name: str) -> UnitState:
    unit = state.units.get(name)
    if unit is None:
        raise ForecastError(f"{name!r} is not on this map")
    missing = [s for s in COMBAT_STATS if s not in unit.stats]
    if missing:
        # Loud, and where the gap actually is. A zero here would read as a
        # real number all the way to a damage figure nobody could question.
        raise ForecastError(
            f"{name} has no stat line ({', '.join(missing)} missing); the "
            f"forecast cannot say what it hits for")
    return unit


def _weapon(armoury: Armoury, unit: UnitState) -> Weapon:
    if not unit.weapon:
        raise ForecastError(f"{unit.name} has no weapon equipped")
    return armoury.weapon(unit.weapon)


def _terrain(grid, tile: Tile) -> Tuple[int, int]:
    if grid is None:
        return 0, 0
    t = grid.terrain(tile)
    return t.def_bonus, t.avo_bonus


def _notes(state: State, a: UnitState, d: UnitState, aw: Weapon,
           dw: Optional[Weapon], grid) -> list:
    """Everything this number ignores, in words rather than in silence."""
    notes = []
    for unit, weapon in ((a, aw), (d, dw)):
        if weapon is not None and weapon.wtype in WEAPON_RANK_BONUS \
                and weapon.wtype not in unit.ranks:
            notes.append(
                f"{unit.name}'s rank in {weapon.wtype} is unknown and treated "
                f"as E; a real C or better adds Might and Hit")
    for unit in (a, d):
        if unit.carrying:
            notes.append(
                f"{unit.name} is paired up: Dual Strike and Dual Guard are "
                f"not modelled (stat bonuses and Dual Support are)")
            rider = state.units.get(unit.carrying)
            if rider is not None and pair_up_bonus(
                    rider.stats, rider.class_name, "none").get("mov"):
                notes.append(
                    f"{rider.name}'s class grants Mov, which fe2.rules does "
                    f"not yet apply to movement range")
    for weapon in (aw, dw):
        if weapon is not None and weapon.note and "NOT MODELLED" in weapon.note:
            notes.append(f"{weapon.name}: {weapon.note}")
    if grid is None:
        notes.append("no grid supplied; terrain Def and Avo are ignored")
    return notes
