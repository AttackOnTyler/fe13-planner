"""The state a log folds to. Nothing here is ever stored.

Every field is reconstructed from the entries on every read. That is the
point: prototype 1 kept `cur_hp`, `moved`, `riding`, `partner` and `phase` as
columns *and* as things computable from history, and they drifted apart the
first time a route forgot to write one.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

Tile = Tuple[int, int]


@dataclass
class UnitState:
    name: str
    side: str
    pos: Tile
    hp: int
    hp_max: int
    acted_turn: Optional[int] = None    # the turn it last spent its action
    riding_with: Optional[str] = None   # inside this unit, off the board
    carrying: Optional[str] = None      # this unit holds a passenger
    # Movement profile, folded from `deployed`. It lives in the log rather
    # than in a chapter file so a battle replays from its own entries -- a
    # replay that needs an external file to interpret it is not self-contained.
    mov: int = 5
    movement_type: str = "foot"
    reach: Tuple[int, ...] = (1,)       # ranges the equipped weapon strikes at
    skills: Tuple[str, ...] = ()

    @property
    def alive(self) -> bool:
        return self.hp > 0

    @property
    def on_board(self) -> bool:
        return self.alive and self.riding_with is None


@dataclass
class State:
    turn: int = 0
    side: str = "player"
    units: Dict[str, UnitState] = field(default_factory=dict)
    outcome: Optional[str] = None
    # (unit, weapon) -> uses consumed. Derived from strikes that spent one;
    # Armsthrift is a roll, so it is recorded on the strike, not inferred.
    spent: Dict[Tuple[str, str], int] = field(default_factory=dict)

    def unit(self, name: str) -> UnitState:
        return self.units[name]

    def on_board(self) -> List[UnitState]:
        return [u for u in self.units.values() if u.on_board]

    def side_units(self, side: str) -> List[UnitState]:
        return [u for u in self.on_board() if u.side == side]

    def uses_spent(self, unit: str, weapon: str) -> int:
        return self.spent.get((unit, weapon), 0)

    def has_acted(self, name: str) -> bool:
        u = self.units.get(name)
        return bool(u and u.acted_turn == self.turn)
