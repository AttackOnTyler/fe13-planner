"""Where a unit may go, and what it may do from there.

The log answers *who* may act. This answers *where* and *what*, and it is the
only place geometry lives. `Log` works without it -- a log with no map still
folds and still enforces the action economy -- and gains movement legality
when handed a `Rules`.

The interface never decides what is legal. It renders `reachable()` and
`actions_from()`, and `test_actions_offered_never_include_an_illegal_one`
pins the two together: anything offerable must survive an append. That is the
structural version of prototype 1's bug, where the panel offered buttons the
route then had to remember to reject.

No zone of control: Awakening has none, so movement is a plain weighted flood
fill and only body-blocking constrains it.
"""
from __future__ import annotations

import heapq
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from .state import State, Tile

IMPASSABLE = 99
FOOT, MOUNTED, FLYING, ARMORED = "foot", "mounted", "flying", "armored"


@dataclass(frozen=True)
class Terrain:
    name: str
    costs: Dict[str, int] = field(default_factory=dict)
    def_bonus: int = 0
    avo_bonus: int = 0
    heal_pct: int = 0

    def cost_for(self, movement_type: str) -> int:
        if movement_type == FLYING:
            return 1                     # fliers ignore terrain entirely
        return self.costs.get(movement_type, self.costs.get(FOOT, 1))


@dataclass
class Grid:
    width: int
    height: int
    tiles: Dict[Tile, Terrain] = field(default_factory=dict)
    default: Terrain = field(
        default_factory=lambda: Terrain("plain", {FOOT: 1, MOUNTED: 1,
                                                  ARMORED: 1}))

    @classmethod
    def blank(cls, width: int, height: int,
              default: Optional[Terrain] = None) -> "Grid":
        g = cls(width, height)
        if default is not None:
            g.default = default
        return g

    def in_bounds(self, t: Tile) -> bool:
        return 0 <= t[0] < self.width and 0 <= t[1] < self.height

    def terrain(self, t: Tile) -> Terrain:
        return self.tiles.get(t, self.default)


def neighbours(t: Tile):
    x, y = t
    yield (x + 1, y)
    yield (x - 1, y)
    yield (x, y + 1)
    yield (x, y - 1)


def manhattan(a: Tile, b: Tile) -> int:
    return abs(a[0] - b[0]) + abs(a[1] - b[1])


class Rules:
    """Movement and action legality over one grid."""

    def __init__(self, grid: Grid):
        self.grid = grid

    # ------------------------------------------------------------ movement
    def reachable(self, state: State, name: str) -> Dict[Tile, int]:
        """Tiles this unit may END on, mapped to what it costs to get there.

        Empty when the unit cannot act at all, so "spent" needs no separate
        question -- there is simply nowhere it can go.
        """
        unit = state.units.get(name)
        if unit is None or not unit.on_board or unit.acted_turn == state.turn:
            return {}
        if unit.side != state.side:
            return {}

        blocked = self._blockers(state, unit)
        occupied = {u.pos for u in state.on_board() if u.name != name}
        dist = {unit.pos: 0}
        queue: List[Tuple[int, Tile]] = [(0, unit.pos)]
        while queue:
            cost, here = heapq.heappop(queue)
            if cost > dist.get(here, IMPASSABLE):
                continue
            for nxt in neighbours(here):
                if not self.grid.in_bounds(nxt) or nxt in blocked:
                    continue
                step = self.grid.terrain(nxt).cost_for(unit.movement_type)
                if step >= IMPASSABLE:
                    continue
                new = cost + step
                if new <= unit.mov and new < dist.get(nxt, IMPASSABLE):
                    dist[nxt] = new
                    heapq.heappush(queue, (new, nxt))
        # Allies can be crossed but not stopped on; enemies never got here.
        return {t: c for t, c in dist.items()
                if t == unit.pos or t not in occupied}

    def _blockers(self, state: State, unit) -> Set[Tile]:
        """Tiles that cannot be entered or crossed. Pass ignores enemies."""
        if "Pass" in unit.skills:
            return set()
        return {u.pos for u in state.on_board() if u.side != unit.side}

    def path_to(self, state: State, name: str, tile: Tile) -> List[Tile]:
        """A cheapest legal path to `tile`. Used to offer a move, not to
        constrain one -- an equally-costly route the player drew by hand is
        just as legal, which is why `check_path` re-derives cost rather than
        comparing against this."""
        unit = state.units[name]
        if tile == unit.pos:
            return [unit.pos]
        blocked = self._blockers(state, unit)
        prev: Dict[Tile, Tile] = {}
        dist = {unit.pos: 0}
        queue: List[Tuple[int, Tile]] = [(0, unit.pos)]
        while queue:
            cost, here = heapq.heappop(queue)
            if cost > dist.get(here, IMPASSABLE):
                continue
            for nxt in neighbours(here):
                if not self.grid.in_bounds(nxt) or nxt in blocked:
                    continue
                step = self.grid.terrain(nxt).cost_for(unit.movement_type)
                if step >= IMPASSABLE:
                    continue
                new = cost + step
                if new <= unit.mov and new < dist.get(nxt, IMPASSABLE):
                    dist[nxt] = new
                    prev[nxt] = here
                    heapq.heappush(queue, (new, nxt))
        if tile not in dist:
            raise KeyError(f"{tile} is not reachable by {name}")
        path = [tile]
        while path[-1] != unit.pos:
            path.append(prev[path[-1]])
        return list(reversed(path))

    def path_cost(self, state: State, name: str,
                  path: Sequence[Tile]) -> int:
        unit = state.units[name]
        return sum(self.grid.terrain(t).cost_for(unit.movement_type)
                   for t in path[1:])

    # ------------------------------------------------------------- actions
    def actions_from(self, state: State, name: str,
                     tile: Tile) -> List[Dict[str, Any]]:
        """Every action this unit could take standing on `tile`.

        The interface renders exactly this list, so an action that cannot be
        taken cannot be drawn, let alone clicked.
        """
        from . import actions as A
        unit = state.units[name]
        out: List[Dict[str, Any]] = []
        standing_on = next((u for u in state.on_board()
                            if u.pos == tile and u.name != name), None)

        if standing_on is not None:
            # You pair by stepping ONTO an ally, which is also why that tile
            # is not otherwise a legal place to stop.
            if (standing_on.side == unit.side and not standing_on.carrying
                    and not standing_on.riding_with):
                out.append(A.pair(into=standing_on.name))
            return out

        out.append(A.wait())
        for foe in state.on_board():
            if foe.side == unit.side:
                continue
            band = manhattan(tile, foe.pos)
            if band in unit.reach:
                out.append(A.attack(foe.name, range=band, strikes=[]))
        if unit.carrying:
            for spot in neighbours(tile):
                if self._free_for_drop(state, spot, name):
                    out.append(A.separate(unit.carrying, to=spot))
                    break
        return out

    def _free_for_drop(self, state: State, spot: Tile, mover: str) -> bool:
        if not self.grid.in_bounds(spot):
            return False
        if self.grid.terrain(spot).cost_for(FOOT) >= IMPASSABLE:
            return False
        return not any(u.pos == spot and u.name != mover
                       for u in state.on_board())

    # ------------------------------------------------------------ validate
    def validate(self, state: State, draft) -> None:
        """Raise IllegalAction if this draft breaks the geometry.

        The action-economy checks (whose turn, already acted, riding, dead)
        live in Log and run first; this only sees drafts that passed them.
        """
        from .log import IllegalAction

        unit = state.units[draft.actor]
        path = [tuple(t) for t in draft.payload.get("path", ())]
        if not path:
            raise IllegalAction(f"{unit.name} needs a path, even a standing one")
        if path[0] != unit.pos:
            raise IllegalAction(
                f"path must start where {unit.name} stands ({unit.pos}), "
                f"not {path[0]}")
        for a, b in zip(path, path[1:]):
            if manhattan(a, b) != 1:
                raise IllegalAction(
                    f"path is not contiguous: {a} to {b}")

        blocked = self._blockers(state, unit)
        for step in path[1:]:
            if not self.grid.in_bounds(step):
                raise IllegalAction(f"{step} is off the map")
            if step in blocked:
                raise IllegalAction(f"{step} is blocked by an enemy")
            if self.grid.terrain(step).cost_for(unit.movement_type) >= IMPASSABLE:
                raise IllegalAction(
                    f"{unit.name} cannot cross {self.grid.terrain(step).name}")

        cost = self.path_cost(state, draft.actor, path)
        if cost > unit.mov:
            raise IllegalAction(
                f"path costs {cost}, over {unit.name}'s movement of {unit.mov}")

        action = draft.payload.get("action") or {}
        self._validate_action(state, unit, path[-1], action)

    def _validate_action(self, state: State, unit, end: Tile,
                         action: Dict[str, Any]) -> None:
        from .log import IllegalAction

        occupant = next((u for u in state.on_board()
                         if u.pos == end and u.name != unit.name), None)
        kind = action.get("kind")

        if kind == "pair":
            target = action.get("into")
            if occupant is None or occupant.name != target:
                raise IllegalAction(
                    f"to pair, {unit.name} must move onto {target}'s tile")
            return

        if occupant is not None:
            raise IllegalAction(
                f"{end} is occupied by {occupant.name}")

        if kind == "attack":
            foe = state.units.get(action.get("target"))
            if foe is None or not foe.on_board:
                raise IllegalAction("no such target on the board")
            band = manhattan(end, foe.pos)
            if band != action.get("range"):
                raise IllegalAction(
                    f"{foe.name} is at range {band}, not {action.get('range')}")
            if band not in unit.reach:
                raise IllegalAction(
                    f"{unit.name} has no reach at range {band} "
                    f"(can strike at {sorted(unit.reach)})")

        elif kind == "separate":
            spot = tuple(action["to"])
            if manhattan(end, spot) != 1:
                raise IllegalAction(
                    f"{spot} is not adjacent to {unit.name}")
            if not self._free_for_drop(state, spot, unit.name):
                raise IllegalAction(f"{spot} is not free to put someone down")
