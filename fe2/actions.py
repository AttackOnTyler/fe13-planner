"""The action alphabet.

Every function here returns a `Draft`: a kind, an actor and a payload. It is
deliberately *not* a log entry -- `seq`, `turn` and `side` are stamped by
`Log.append` from the folded state, because those are derived facts and a
caller that could set them could set them wrong.

See DESIGN-actionlog.md. The governing rule:

    If the game rolled dice for it, record it.
    If it is arithmetic over what is already recorded, derive it.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

Tile = Tuple[int, int]

SOURCES = ("simulated", "observed", "authored")

# Kinds that frame the battle rather than acting within it.
FRAMING = ("battle_started", "deployed", "turn_began", "phase_ended",
           "reinforcements_arrived", "battle_ended")
ACTING = ("unit_acted", "enemy_acted")
META = ("rewound", "noted")


@dataclass(frozen=True)
class Draft:
    kind: str
    actor: str = ""
    payload: Dict[str, Any] = field(default_factory=dict)


# ------------------------------------------------------------------- framing
def battle_started(*, chapter: str, seed: int) -> Draft:
    return Draft("battle_started", payload={"chapter": chapter, "seed": seed})


def deployed(units: Sequence[Dict[str, Any]]) -> Draft:
    """Who is on the board at turn 1, and with what HP.

    Carries HP so the battle is replayable from the log alone -- a replay that
    needs a chapter file to interpret it is not self-contained.
    """
    return Draft("deployed", payload={"units": [dict(u) for u in units]})


def turn_began(n: int, side: str) -> Draft:
    return Draft("turn_began", payload={"n": n, "side": side})


def phase_ended(side: str) -> Draft:
    return Draft("phase_ended", payload={"side": side})


def reinforcements_arrived(units: Sequence[Dict[str, Any]]) -> Draft:
    return Draft("reinforcements_arrived",
                 payload={"units": [dict(u) for u in units]})


def battle_ended(outcome: str) -> Draft:
    return Draft("battle_ended", payload={"outcome": outcome})


# ------------------------------------------------------------------- acting
def unit_acted(actor: str, *, path: Sequence[Tile], action: Dict[str, Any],
               trades: Optional[Sequence[Dict[str, Any]]] = None) -> Draft:
    """One unit's whole turn: where it went, what it traded, what it did.

    Composite on purpose. The game commits a unit's turn as a unit, and a
    shape that cannot express two actions for one unit cannot be abused into
    letting a unit act twice -- which is exactly what pair->separate did.
    """
    return Draft("unit_acted", actor, {
        "path": [tuple(t) for t in path],
        "trades": [dict(t) for t in (trades or ())],
        "action": dict(action),
    })


def enemy_acted(actor: str, *, path: Sequence[Tile], action: Dict[str, Any],
                trades: Optional[Sequence[Dict[str, Any]]] = None) -> Draft:
    """Identical shape to unit_acted, one per enemy.

    Per enemy rather than per phase because policy calibration has to say
    *which* enemy contradicted the model, and a single phase-level entry
    cannot.
    """
    d = unit_acted(actor, path=path, action=action, trades=trades)
    return Draft("enemy_acted", d.actor, d.payload)


# ------------------------------------------------------- what a unit did
def wait() -> Dict[str, Any]:
    return {"kind": "wait"}


def attack(target: str, *, range: int,
           strikes: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """`strikes` is what HAPPENED, blow by blow -- not a seed to re-roll from.

    A seed-only log stops being true the moment the resolver changes, which is
    exactly when you want to check the resolver against reality.
    """
    return {"kind": "attack", "target": target, "range": range,
            "strikes": [dict(s) for s in strikes]}


def pair(*, into: str) -> Dict[str, Any]:
    """The acting unit walks over and climbs in; `into` keeps the tile."""
    return {"kind": "pair", "into": into}


def separate(partner: str, *, to: Tile) -> Dict[str, Any]:
    return {"kind": "separate", "partner": partner, "to": tuple(to)}


def use_item(item: str, *, effect: Optional[Dict[str, Any]] = None):
    return {"kind": "use_item", "item": item, "effect": dict(effect or {})}


def staff(target: str, *, item: str,
          effect: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    return {"kind": "staff", "target": target, "item": item,
            "effect": dict(effect or {})}


def interact(obj: str) -> Dict[str, Any]:
    """Visit, seize, open, unlock -- anything done to a map object."""
    return {"kind": "interact", "object": obj}


# ---------------------------------------------------------------------- meta
def rewound(*, to_turn: int) -> Draft:
    """Supersede everything from the start of `to_turn`, without deleting it."""
    return Draft("rewound", payload={"to_turn": to_turn})


def noted(text: str) -> Draft:
    return Draft("noted", payload={"text": text})
