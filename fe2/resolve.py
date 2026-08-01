"""Strike generation: rolling the dice the forecast only described.

`fe2.forecast` computes what the screen shows. This rolls it out and returns
the blow-by-blow `strikes` list that an `attack` action carries.

    strikes records what HAPPENED, not what should happen.

That is the load-bearing choice from DESIGN-actionlog.md §"strikes". Storing a
seed and re-simulating was tempting and is wrong: it makes the archive
worthless the moment the resolver changes, which is exactly when you most want
to check the model against reality. Fix a bug here tomorrow and last month's
replays still say what actually occurred.

## Ordering rules, which are the part a damage number cannot reveal

Ported verbatim from feaw/combat.py, whose docstring flags them as easy to get
wrong:

  * Offensive procs (Luna, Astra...) apply BEFORE the critical triple.
  * Defensive procs (Pavise, Aegis) apply AFTER it.
  * Only one offensive proc fires per strike, by priority.
  * The follow-up from doubling comes after BOTH sides have swung, not as a
    second attack up front.
  * Vantage+ inverts the order entirely, so a defender can kill first.
  * Brave repeats are back to back, before the counter.

## Nothing here mutates state

`State` is a fold over the log. This takes a state, reads it, and returns
strikes; HP moves only when those strikes are appended and folded. A resolver
that wrote to the state would have broken the spine.

## What is not modelled, and is declared rather than skipped

Dual Strike and Dual Guard need a Pair Up model that does not exist yet.
Armsthrift is a roll on `spent_use` that nothing makes. Nosferatu's and
Aversa's Night's drain is a weapon effect the armoury records and this does
not apply. Every one of these lands on `Engagement.unmodelled` in words.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from .armoury import Armoury, Weapon
from .forecast import (CRIT_MULTIPLIER, Forecast, ForecastError, _terrain,
                       _unit, _weapon, damage_after_defence, displayed_crit,
                       displayed_hit, forecast, stat, will_double)
from .rules import manhattan
from .state import State, Tile, UnitState

# Only one offensive skill may fire per strike; highest priority wins.
PROC_PRIORITY = ("Lethality", "Aether", "Astra", "Sol", "Luna", "Ignis",
                 "Vengeance")
PROC_RATE_DIVISOR = {"Lethality": 4.0, "Aether": 2.0, "Astra": 2.0,
                     "Sol": 1.0, "Luna": 1.0, "Ignis": 2.0, "Vengeance": 2.0}
ASTRA_HITS = 5


# --------------------------------------------------------------------- dice
def roll_2rn(displayed: int, rng: random.Random) -> bool:
    """Awakening's hit check: two draws from [0,99], averaged against Hit."""
    h = max(0, min(100, int(displayed)))
    return (rng.randrange(100) + rng.randrange(100)) < 2 * h


def roll_1rn(displayed: float, rng: random.Random) -> bool:
    """Single roll: crit, procs, and everything that is not a hit check."""
    p = max(0.0, min(100.0, float(displayed)))
    return rng.randrange(100) < p


# ------------------------------------------------------------------ results
@dataclass
class _Fighter:
    """A combatant's mutable position in an engagement. Local, never stored."""
    unit: UnitState
    weapon: Optional[Weapon]
    hp: int
    terrain: Tuple[int, int]

    @property
    def name(self) -> str:
        return self.unit.name

    @property
    def alive(self) -> bool:
        return self.hp > 0

    def has(self, skill: str) -> bool:
        return skill in self.unit.skills


@dataclass(frozen=True)
class Engagement:
    strikes: List[Dict[str, Any]]
    forecast: Forecast
    attacker_hp: int
    defender_hp: int
    unmodelled: Tuple[str, ...] = ()

    @property
    def defender_died(self) -> bool:
        return self.defender_hp <= 0

    @property
    def attacker_died(self) -> bool:
        return self.attacker_hp <= 0


# ----------------------------------------------------------------- the roll
def resolve(state: State, attacker: str, defender: str, *,
            armoury: Armoury, rng: random.Random, grid=None,
            from_tile: Optional[Tile] = None) -> Engagement:
    """Roll one full round of combat and return what happened.

    `from_tile` is the tile the attacker proposes to stand on, matching
    `Rules.actions_from` and `forecast` -- a unit that walks before striking
    is still at its old position in `state`.
    """
    fc = forecast(state, attacker, defender, armoury=armoury, grid=grid,
                  from_tile=from_tile)

    a_unit, d_unit = _unit(state, attacker), _unit(state, defender)
    origin = tuple(from_tile) if from_tile is not None else a_unit.pos
    aw = _weapon(armoury, a_unit)
    dw = armoury.weapon(d_unit.weapon) if d_unit.weapon else None

    a = _Fighter(a_unit, aw, a_unit.hp, _terrain(grid, origin))
    d = _Fighter(d_unit, dw, d_unit.hp, _terrain(grid, d_unit.pos))

    band = manhattan(origin, d_unit.pos)
    counters = dw is not None and band in dw.reach

    strikes: List[Dict[str, Any]] = []

    # Vantage+ is always-on and inverts the whole engagement: the defender
    # answers before the attacker ever swings, which is how a Lunatic+ enemy
    # kills a unit that "could not have died".
    if counters and d.has("Vantage+"):
        order = [(d, a), (a, d)]
    else:
        order = [(a, d)] + ([(d, a)] if counters else [])

    for src, dst in order:
        if src.alive and dst.alive:
            _attack_sequence(src, dst, strikes, rng)

    # The follow-up is taken only after both sides have had their swing.
    if a.alive and d.alive:
        if will_double(a.unit, d.unit):
            _attack_sequence(a, d, strikes, rng)
        elif counters and will_double(d.unit, a.unit):
            _attack_sequence(d, a, strikes, rng)

    return Engagement(strikes=strikes, forecast=fc, attacker_hp=a.hp,
                      defender_hp=d.hp,
                      unmodelled=fc.unmodelled + _resolver_notes(a, d))


def _attack_sequence(src: _Fighter, dst: _Fighter,
                     strikes: List[Dict[str, Any]],
                     rng: random.Random) -> None:
    """One attack by `src`, plus its Brave repeat.

    Brave doubles the *attack*, so the repeat happens here, back to back and
    before the opponent answers -- not as a second entry in the turn order.
    """
    repeats = 2 if src.weapon is not None and src.weapon.is_brave else 1
    for _ in range(repeats):
        if not (src.alive and dst.alive):
            return
        _strike(src, dst, strikes, rng)


def _strike(src: _Fighter, dst: _Fighter, strikes: List[Dict[str, Any]],
            rng: random.Random) -> Dict[str, Any]:
    """One blow, recorded whether it landed or not.

    Appends rather than returns because a blow can produce two rows: Counter
    reflects damage back at the striker, and every HP movement has to be a
    recorded strike or the fold will disagree with what was resolved.
    """
    weapon = src.weapon
    shown = displayed_hit(src.unit, weapon, dst.unit, dst.weapon,
                          dst.terrain[1])
    row: Dict[str, Any] = {
        "by": src.name, "weapon": weapon.name, "hit": False, "damage": 0,
        "crit": False, "proc": None, "heal": 0, "spent_use": True,
        # Part of the documented alphabet; always False until Pair Up exists.
        "dual_strike": False, "dual_guard": False,
    }

    strikes.append(row)

    # Hawkeye removes the check entirely rather than setting Hit to 100.
    if not (src.has("Hawkeye") or roll_2rn(shown, rng)):
        return row
    row["hit"] = True

    proc = _choose_proc(src, rng)
    row["proc"] = proc
    if proc == "Lethality":
        row["damage"] = dst.hp
        dst.hp = 0
        return row

    row["crit"] = roll_1rn(displayed_crit(src.unit, weapon, dst.unit), rng)
    halve_incoming = _defensive_halving(dst, weapon, rng)

    def one_hit(halve_defence: bool, half_damage: bool) -> int:
        dmg = damage_after_defence(src.unit, weapon, dst.unit, dst.weapon,
                                   dst.terrain[0], halve_defence=halve_defence)
        if proc == "Ignis":
            # Awakening adds the *opposite* stat: half Mag for a physical
            # weapon, half Str for a magical one.
            dmg += (stat(src.unit, "str") if weapon.is_magic
                    else stat(src.unit, "mag")) // 2
        elif proc == "Vengeance":
            dmg += (src.unit.hp_max - src.hp) // 2
        if half_damage:
            dmg //= 2
        if row["crit"]:
            dmg = dmg * CRIT_MULTIPLIER
        if halve_incoming:
            dmg //= 2
        return max(0, dmg)

    if proc == "Astra":
        total = sum(one_hit(False, True) for _ in range(ASTRA_HITS))
    elif proc == "Aether":
        total = one_hit(False, False) + one_hit(True, False)   # Sol, then Luna
    else:
        total = one_hit(proc == "Luna", False)

    row["damage"] = total
    dst.hp = max(0, dst.hp - total)

    # Life steal, from two independent sources. Sol and Aether are skills;
    # Nosferatu and Aversa's Night are weapons. Both take half the damage
    # dealt -- the raw total, not the portion that fitted inside the target's
    # remaining HP, matching how the Sol proc has always been resolved.
    #
    # MODELLING CHOICE: a Sol proc with a draining weapon heals from BOTH.
    # Nobody has documented a Sorcerer with Sol wielding Nosferatu, so this
    # treats them as independent effects and declares that it did.
    if total > 0:
        recovered = 0
        if proc in ("Sol", "Aether"):
            recovered += total // 2
        if weapon.drains:
            recovered += total // 2
        if recovered:
            healed = min(src.unit.hp_max, src.hp + recovered) - src.hp
            row["heal"] = healed
            src.hp += healed

    # Counter reflects melee damage straight back at the striker. It is its
    # own recorded row: it moves HP, and anything that moves HP without a
    # strike to explain it would make the fold disagree with the resolver.
    # It spends no use -- no weapon was swung.
    if dst.has("Counter") and weapon.is_melee_physical and total > 0:
        src.hp = max(0, src.hp - total)
        strikes.append({
            "by": dst.name, "weapon": "", "hit": True, "damage": total,
            "crit": False, "proc": None, "heal": 0, "spent_use": False,
            "dual_strike": False, "dual_guard": False, "counter_skill": True,
        })
    return row


def _choose_proc(src: _Fighter, rng: random.Random) -> Optional[str]:
    """At most one offensive skill fires, resolved by Awakening's priority."""
    for name in PROC_PRIORITY:
        if not src.has(name):
            continue
        if roll_1rn(stat(src.unit, "skl") / PROC_RATE_DIVISOR[name], rng):
            return name
    return None


def _defensive_halving(dst: _Fighter, incoming: Weapon,
                       rng: random.Random) -> bool:
    """Pavise/Aegis halve the final damage, after the critical triple.

    MODELLING CHOICE, not sourced: Pavise is taken to gate on melee physical
    weapons and Aegis on magic or range 2+. Carried over from prototype 1,
    where it was marked provisional, and still unconfirmed.
    """
    melee_physical = incoming.is_melee_physical
    ranged_or_magic = incoming.is_magic or incoming.max_range >= 2
    if melee_physical and dst.has("Pavise+"):
        return True
    if ranged_or_magic and dst.has("Aegis+"):
        return True
    skl = stat(dst.unit, "skl")
    if melee_physical and dst.has("Pavise") and roll_1rn(skl, rng):
        return True
    if ranged_or_magic and dst.has("Aegis") and roll_1rn(skl, rng):
        return True
    return False


def _resolver_notes(a: _Fighter, d: _Fighter) -> Tuple[str, ...]:
    notes = [
        "Dual Strike and Dual Guard are not rolled; Pair Up is not modelled",
        "Armsthrift is not rolled, so every connecting strike spends a use",
    ]
    for f in (a, d):
        if f.weapon is not None and f.weapon.drains and (
                f.has("Sol") or f.has("Aether")):
            notes.append(
                f"{f.name} has both a life-stealing skill and {f.weapon.name}; "
                f"they are assumed to stack, which is unconfirmed")
        if f.has("Pavise") or f.has("Aegis") or f.has("Pavise+") \
                or f.has("Aegis+"):
            notes.append(
                f"{f.name}'s Pavise/Aegis gating is a modelling choice, "
                f"not a sourced rule")
    return tuple(notes)
