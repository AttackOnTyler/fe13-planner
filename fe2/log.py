"""The append-only log, the fold that derives state from it, and legality.

Three ideas carry the whole design:

1. **Turn, side, HP, positions and "has this unit acted" are folded, never
   stored.** There is no field to forget to update.
2. **Rewind is an append.** `rewound` supersedes a range for the purposes of
   computing current state; the superseded entries stay on disk, because the
   branch you abandoned is the most interesting thing that happened.
3. **One legality gate.** Every append is validated in one place, so there is
   one place to be wrong and one place to test. The UI renders
   `legal_actors()`; a button that cannot exist cannot be clicked.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Sequence

from .actions import ACTING, SOURCES, Draft
from .state import COMBAT_STATS, State, Tile, UnitState


class IllegalAction(Exception):
    """An action the rules do not permit. Raised by append, never swallowed."""


@dataclass(frozen=True)
class Entry:
    seq: int
    kind: str
    turn: int
    side: str
    actor: str = ""
    source: str = "simulated"
    payload: Dict[str, Any] = field(default_factory=dict)


# --------------------------------------------------------------- superseding
def effective(entries: Sequence[Entry]) -> List[Entry]:
    """The entries that still describe the present, honouring rewinds.

    Walks forward keeping a live list. A `rewound {to_turn: T}` drops
    everything from the start of T's player phase onward -- including earlier
    rewinds, so rewinding twice is not special-cased.
    """
    live: List[Entry] = []
    for e in entries:
        if e.kind == "rewound":
            target = e.payload["to_turn"]
            cut = None
            for i, kept in enumerate(live):
                if (kept.kind == "turn_began"
                        and kept.payload["n"] == target
                        and kept.payload["side"] == "player"):
                    cut = i
                    break
            if cut is not None:
                live = live[:cut + 1]      # keep the turn_began itself
            continue
        if e.kind == "noted":
            continue                       # commentary changes no state
        live.append(e)
    return live


# ---------------------------------------------------------------------- fold
def replay(entries: Sequence[Entry]) -> State:
    """Fold entries into the state they describe. Pure, and the only reader."""
    st = State()
    for e in effective(entries):
        _apply(st, e)
    return st


def _check_spec(spec: Dict[str, Any]) -> None:
    """A unit arriving on the board needs enough to exist.

    Silently arriving dead is the kind of bug that surfaces three layers away
    as "movement is broken" -- a unit with no reachable tiles and no
    explanation. Refuse it where the mistake actually is.
    """
    if "unit" not in spec or "tile" not in spec:
        raise ValueError(f"a deployed unit needs a name and a tile: {spec!r}")
    if int(spec.get("hp", 0)) <= 0:
        raise ValueError(
            f"{spec.get('unit')!r} deployed with hp={spec.get('hp', 0)}; a "
            f"deployed unit needs its HP, which the chapter does not know")


def _place(st: State, spec: Dict[str, Any]) -> None:
    _check_spec(spec)
    hp = int(spec["hp"])
    st.units[spec["unit"]] = UnitState(
        name=spec["unit"], side=spec.get("side", "player"),
        pos=tuple(spec["tile"]), hp=hp, hp_max=int(spec.get("hp_max", hp)),
        mov=int(spec.get("mov", 5)),
        movement_type=spec.get("movement_type", "foot"),
        reach=tuple(spec.get("reach", (1,))),
        skills=tuple(spec.get("skills", ())),
        # Filtered rather than copied, so `hp` cannot sneak in as a second
        # maximum alongside `hp_max`.
        stats={k: int(v) for k, v in (spec.get("stats") or {}).items()
               if k in COMBAT_STATS},
        weapon=spec.get("weapon", "") or "",
        ranks=dict(spec.get("ranks") or {}),
        class_name=spec.get("class_name", "") or "",
        supports=dict(spec.get("supports") or {}),
        tags=tuple(spec.get("tags", ())))


def _apply(st: State, e: Entry) -> None:
    if e.kind == "deployed" or e.kind == "reinforcements_arrived":
        for spec in e.payload["units"]:
            _place(st, spec)
    elif e.kind == "turn_began":
        st.turn, st.side = e.payload["n"], e.payload["side"]
    elif e.kind == "battle_ended":
        st.outcome = e.payload["outcome"]
    elif e.kind in ACTING:
        _apply_action(st, e)


def _apply_action(st: State, e: Entry) -> None:
    actor = st.units[e.actor]
    path = [tuple(t) for t in e.payload.get("path", ())]
    if path:
        actor.pos = path[-1]
    actor.acted_turn = st.turn

    action = e.payload.get("action") or {}
    kind = action.get("kind")

    if kind == "attack":
        for strike in action.get("strikes", ()):
            _apply_strike(st, e.actor, action["target"], strike)
    elif kind == "pair":
        other = st.units[action["into"]]
        actor.riding_with = other.name
        other.carrying = actor.name
    elif kind == "separate":
        partner = st.units[action["partner"]]
        partner.riding_with = None
        partner.pos = tuple(action["to"])
        partner.acted_turn = st.turn      # stepping out spends its turn too
        actor.carrying = None
    elif kind in ("use_item", "staff"):
        healed = int(action.get("effect", {}).get("heal", 0))
        target = st.units.get(action.get("target", e.actor), actor)
        target.hp = min(target.hp_max, target.hp + healed)


def _apply_strike(st: State, actor: str, target: str,
                  strike: Dict[str, Any]) -> None:
    by = strike.get("by", actor)
    # A strike lands on whoever is not swinging it. Dual Strike partners hit
    # the target; a counter hits the attacker.
    victim = target if by != target else actor
    if strike.get("spent_use") and strike.get("weapon"):
        key = (by, strike["weapon"])
        st.spent[key] = st.spent.get(key, 0) + 1
    if not strike.get("hit"):
        return
    unit = st.units.get(victim)
    if unit is not None:
        unit.hp = max(0, unit.hp - int(strike.get("damage", 0)))
    # A strike can also restore HP to whoever swung it -- Sol and Aether do,
    # and Nosferatu's drain will. Recorded on the strike rather than derived,
    # because how much was healed depends on a proc that was rolled.
    healed = int(strike.get("heal", 0))
    if healed:
        striker = st.units.get(by)
        if striker is not None:
            striker.hp = min(striker.hp_max, striker.hp + healed)


# ---------------------------------------------------------------------- log
class Log:
    """Append-only. The only way state changes is by adding an entry."""

    def __init__(self, entries: Optional[Iterable[Entry]] = None,
                 rules: Any = None):
        """`rules` is optional on purpose.

        A log with no map still folds and still enforces the action economy,
        which keeps the spine testable without geometry. Hand it a `Rules` and
        movement legality is enforced on top, in the same single gate.
        """
        self.entries: List[Entry] = list(entries or ())
        self.rules = rules

    # -- reading -----------------------------------------------------------
    def state(self) -> State:
        return replay(self.entries)

    def observed(self) -> List[Entry]:
        """The rows calibration is allowed to learn from."""
        return [e for e in self.entries if e.source == "observed"]

    def legal_actors(self) -> List[str]:
        """Who may act right now. This is what the interface renders."""
        st = self.state()
        if st.outcome:
            return []
        return [u.name for u in st.side_units(st.side)
                if u.acted_turn != st.turn]

    # -- writing -----------------------------------------------------------
    def append(self, draft: Draft, source: str = "simulated") -> Entry:
        if source not in SOURCES:
            raise ValueError(f"unknown source {source!r}; expected {SOURCES}")
        st = self.state()
        self._validate(st, draft)
        entry = Entry(seq=len(self.entries), kind=draft.kind, turn=st.turn,
                      side=st.side, actor=draft.actor, source=source,
                      payload=draft.payload)
        self.entries.append(entry)
        return entry

    def _validate(self, st: State, draft: Draft) -> None:
        if draft.kind in ("deployed", "reinforcements_arrived"):
            # Checked here rather than only in the fold: append computes state
            # from the entries *before* this one, so a bad payload would
            # otherwise pass silently and blow up at whatever unrelated read
            # happened to fold it next.
            for spec in draft.payload.get("units", ()):
                _check_spec(spec)
            return
        if draft.kind not in ACTING:
            return
        actor = st.units.get(draft.actor)
        if actor is None:
            raise IllegalAction(f"{draft.actor!r} is not on this map")
        if not actor.alive:
            raise IllegalAction(f"{actor.name} is not alive")
        if actor.riding_with:
            raise IllegalAction(
                f"{actor.name} is riding with {actor.riding_with}")
        if actor.side != st.side:
            raise IllegalAction(
                f"{actor.name} cannot act on the {st.side} phase")
        if actor.acted_turn == st.turn:
            raise IllegalAction(
                f"{actor.name} has already acted on turn {st.turn}")

        action = draft.payload.get("action") or {}
        if action.get("kind") == "pair":
            other = st.units.get(action.get("into"))
            if other is None or not other.on_board:
                raise IllegalAction("nobody there to ride with")
            if other.carrying or other.riding_with:
                raise IllegalAction(f"{other.name} is already paired")
        if action.get("kind") == "separate" and not actor.carrying:
            raise IllegalAction(f"{actor.name} is not carrying anyone")

        # Geometry last, and only if this log has a map. Economy first so the
        # errors read in the order a player would think of them.
        if self.rules is not None:
            self.rules.validate(st, draft)

    # -- persistence -------------------------------------------------------
    def to_json(self) -> str:
        return json.dumps([asdict(e) for e in self.entries], default=list)

    @classmethod
    def from_json(cls, text: str) -> "Log":
        return cls(Entry(**_retuple(row)) for row in json.loads(text))


def _retuple(row: Dict[str, Any]) -> Dict[str, Any]:
    """JSON turns tuples into lists; tiles have to come back as tuples.

    Positions are compared and used as dict keys all over, so a list here
    would be a silent inequality bug rather than a loud one.
    """
    payload = row.get("payload") or {}
    if "path" in payload:
        payload["path"] = [tuple(t) for t in payload["path"]]
    action = payload.get("action")
    if isinstance(action, dict) and "to" in action:
        action["to"] = tuple(action["to"])
    for spec in payload.get("units", ()):
        if "tile" in spec:
            spec["tile"] = tuple(spec["tile"])
    row["payload"] = payload
    return row
