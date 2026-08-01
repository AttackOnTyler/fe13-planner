"""Who exists in the game, and what the game hands you when they join.

Authored reference data, like a chapter. Every run receives Frederick at the
same level, in the same class, with the same stats and the same lance, in the
same chapter -- so recruitment is a *lookup*, not something to record per run.
What varies is what happens afterwards, and that is dice, so that is logged.

The split matters for the same reason the chapter/battle split did: this file
is written once and locked; the run log is written constantly.

Growth rates live here too. They are not used yet -- the stat-target maths
needs them -- and they are left empty rather than invented.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Tuple

SCHEMA = 1
STATS = ("hp", "str", "mag", "skl", "spd", "lck", "def", "res")


class RosterError(Exception):
    """A roster file that cannot be trusted. Always raised at load."""


@dataclass
class Roster:
    characters: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    weapons: Dict[str, Dict[str, Any]] = field(default_factory=dict)

    def character(self, name: str) -> Dict[str, Any]:
        if name not in self.characters:
            raise KeyError(name)
        return self.characters[name]

    def knows(self, name: str) -> bool:
        return name in self.characters

    def joins_at(self, name: str) -> Tuple[str, str]:
        joins = self.character(name).get("joins", {})
        return joins.get("chapter", ""), joins.get("condition", "start")

    def recruitable_in(self, chapter: str) -> List[str]:
        return [n for n in self.characters
                if self.joins_at(n)[0] == chapter]

    def reach_of(self, weapon: Optional[str]) -> Tuple[int, ...]:
        """What ranges a weapon strikes at. Empty for nothing equipped."""
        if not weapon:
            return ()
        spec = self.weapons.get(weapon)
        if spec is None:
            # Loud rather than a silent range-1 default: an unknown weapon
            # would otherwise make a bow look like a sword.
            raise RosterError(f"no weapon named {weapon!r} in the roster")
        return tuple(spec.get("reach", (1,)))


def load_roster(path: str) -> Roster:
    with open(path, encoding="utf-8") as fh:
        try:
            data = json.load(fh)
        except json.JSONDecodeError as exc:
            raise RosterError(f"{path} is not valid JSON: {exc}") from exc
    return roster_from_dict(data, source=path)


def roster_from_dict(data: Dict[str, Any], source: str = "<dict>") -> Roster:
    if data.get("schema") != SCHEMA:
        raise RosterError(
            f"{source}: schema {data.get('schema')!r}, this build reads {SCHEMA}")
    characters = dict(data.get("characters") or {})
    weapons = dict(data.get("weapons") or {})

    for name, spec in characters.items():
        stats = spec.get("stats")
        if not stats:
            raise RosterError(f"{source}: {name} has no stats")
        missing = [s for s in STATS if s not in stats]
        if missing:
            raise RosterError(
                f"{source}: {name} is missing stats {', '.join(missing)}")
        if not spec.get("joins", {}).get("chapter"):
            raise RosterError(f"{source}: {name} does not say where it joins")
        inventory = list(spec.get("inventory") or ())
        equipped = spec.get("equipped")
        if equipped and equipped not in inventory:
            raise RosterError(
                f"{source}: {name} has {equipped!r} equipped but not in "
                f"inventory {inventory}")
        for item in inventory:
            if item not in weapons:
                # Only weapons need a reach; anything else can be listed once
                # the item catalogue exists. Until then, be honest about it.
                continue

    return Roster(characters=characters, weapons=weapons)
