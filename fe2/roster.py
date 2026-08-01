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
import os
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Tuple

SCHEMA = 2
DIFFICULTIES = ("normal", "hard", "lunatic")
STATS = ("hp", "str", "mag", "skl", "spd", "lck", "def", "res")


class RosterError(Exception):
    """A roster file that cannot be trusted. Always raised at load."""


DEFAULT_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "data", "roster.json")


@dataclass
class Roster:
    characters: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    weapons: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    # Kept apart from `characters` on purpose: a child's `stats` are the
    # modifiers added to what it inherits, not a stat line, and its `growths`
    # are one third of a formula. Reading either as absolute is badly wrong,
    # so they are not reachable through `character()`.
    children: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    unmodelled: Tuple[str, ...] = ()

    def character(self, name: str) -> Dict[str, Any]:
        if name not in self.characters:
            raise KeyError(name)
        return self.characters[name]

    def knows(self, name: str) -> bool:
        return name in self.characters

    def joins_at(self, name: str) -> Tuple[str, str]:
        """Where and how someone joins. An empty chapter means UNKNOWN.

        The imported tables never said, so nothing claims to know. An empty
        string is not "chapter zero" -- callers must treat it as a gap.
        """
        joins = self.character(name).get("joins") or {}
        return joins.get("chapter", ""), joins.get("condition", "start")

    def without_join_chapter(self) -> List[str]:
        """Everyone whose join chapter has not been recorded yet."""
        return sorted(n for n in self.characters
                      if not (self.characters[n].get("joins") or {}).get(
                          "chapter"))

    def without_base_stats(self) -> List[str]:
        """Growth rates entered, no base-stat row in the source."""
        return sorted(n for n, spec in self.characters.items()
                      if spec.get("stats") is None)

    def stats_for(self, name: str, difficulty: str = "normal"
                  ) -> Dict[str, int]:
        """The base line on a difficulty.

        Several units are simply stronger on Hard and Lunatic. Anyone with no
        variant listed reads the same on every difficulty, so this always
        answers rather than making the caller check first.
        """
        if difficulty not in DIFFICULTIES:
            raise RosterError(
                f"{difficulty!r} is not a difficulty; expected one of "
                f"{', '.join(DIFFICULTIES)}")
        spec = self.character(name)
        if spec.get("stats") is None:
            raise RosterError(
                f"{name} has growth rates but no base stats in the source")
        variants = spec.get("stats_by_difficulty") or {}
        return dict(variants.get(difficulty) or spec["stats"])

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


def load_roster(path: Optional[str] = None) -> Roster:
    path = path or DEFAULT_PATH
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
    children = dict(data.get("children") or {})
    weapons = dict(data.get("weapons") or {})

    for name, spec in list(characters.items()) + list(children.items()):
        # An explicit `stats: null` is a RECORDED GAP -- growth rates
        # entered, no base-stat row in the source. A missing key is a
        # malformed entry. They must not read the same, or the gap becomes a
        # place typos hide.
        if "stats" not in spec:
            raise RosterError(f"{source}: {name} has no stats")
        stats = spec["stats"]
        if stats is not None:
            missing = [s for s in STATS if s not in stats]
            if missing:
                raise RosterError(
                    f"{source}: {name} is missing stats {', '.join(missing)}")
        growths = spec.get("growths")
        if growths:
            missing = [s for s in STATS if s not in growths]
            if missing:
                raise RosterError(
                    f"{source}: {name} is missing growths "
                    f"{', '.join(missing)}")
        inventory = list(spec.get("inventory") or ())
        equipped = spec.get("equipped")
        if equipped and equipped not in inventory:
            raise RosterError(
                f"{source}: {name} has {equipped!r} equipped but not in "
                f"inventory {inventory}")

    return Roster(characters=characters, weapons=weapons, children=children,
                  unmodelled=tuple(data.get("unmodelled") or ()))
