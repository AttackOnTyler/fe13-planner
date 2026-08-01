"""Class growth rates.

    "These growth rates are added to the class growth rates to obtain the
     characters' full growth rates."

So a growth rate is the sum of two authored tables and neither is useful
alone. `fe2.roster` holds the character half; this holds the class half.

## Two things that will catch anyone who assumes otherwise

**There is no Luck column.** Classes grant no Luck growth in Awakening, so a
character's Luck growth is entirely their own. Every entry here carries
`lck: 0` explicitly rather than omitting the key, because an absent key and a
zero read identically at the call site right up until someone fills the gap
with a plausible number.

**Several source rows cover two classes** -- "Lord, Great Lord", "Wyvern
Rider/Lord", "War Monk/Cleric". They are expanded into separate keys holding
identical numbers. A shared key would be smaller and would make it impossible
to record the day one of them differs.

## Not modelled

Class *bases* and promotion gains are not here; the pasted source covers
growths only. `class_changed` still takes the stat change the game displayed,
which is why promotion works without them.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from .roster import STATS

SCHEMA = 1

DEFAULT_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "data", "classes.json")


class ClassError(Exception):
    """A class table that cannot be trusted, or a class nobody has entered."""


@dataclass
class ClassTable:
    classes: Dict[str, Dict[str, int]] = field(default_factory=dict)
    unmodelled: Tuple[str, ...] = ()

    def knows(self, name: str) -> bool:
        return name in self.classes

    def names(self) -> List[str]:
        return sorted(self.classes)

    def growths(self, name: str) -> Dict[str, int]:
        """Loud on a miss.

        A zeroed default would silently flatten a character's growth by the
        whole class contribution, which looks like bad luck rather than a bug.
        """
        if name not in self.classes:
            raise ClassError(
                f"no growth row for the class {name!r}; "
                f"{len(self.classes)} classes are entered")
        return dict(self.classes[name])

    def full_growths(self, character: Dict[str, int],
                     class_name: str) -> Dict[str, int]:
        """A character's own growths plus their class's."""
        out = dict(character)
        for stat, value in self.growths(class_name).items():
            out[stat] = out.get(stat, 0) + value
        return out


def load_classes(path: Optional[str] = None) -> ClassTable:
    path = path or DEFAULT_PATH
    with open(path, encoding="utf-8") as fh:
        try:
            data = json.load(fh)
        except json.JSONDecodeError as exc:
            raise ClassError(f"{path} is not valid JSON: {exc}") from exc
    return classes_from_dict(data, source=path)


def classes_from_dict(data: Dict[str, Any],
                      source: str = "<dict>") -> ClassTable:
    if data.get("schema") != SCHEMA:
        raise ClassError(
            f"{source}: schema {data.get('schema')!r}, this build reads {SCHEMA}")
    out: Dict[str, Dict[str, int]] = {}
    for name, row in (data.get("classes") or {}).items():
        missing = [s for s in STATS if s not in row and s != "hp"]
        if "hp" not in row:
            missing.append("hp")
        if missing:
            raise ClassError(
                f"{source}: class {name} is missing {', '.join(sorted(missing))}")
        out[name] = {s: int(row[s]) for s in STATS}
    return ClassTable(classes=out,
                      unmodelled=tuple(data.get("unmodelled") or ()))
