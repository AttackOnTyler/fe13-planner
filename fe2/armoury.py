"""The armoury: every weapon's published numbers.

Authored reference data, like a chapter. Weapons do not change during a run,
so this is a lookup rather than something to record -- what varies is uses
remaining, and that is a fold over recorded strikes.

## Why this file exists rather than an import from sql/seed.sql

`sql/seed.sql` claims to be "verified against Serenes Forest" and is not. It
disagrees with the published tables on Might, Hit, rank and durability across
most of the iron/steel tier, including all three weapons in Premonition:

    Thunder      seed.sql D/Mt 8/Hit 80    published E/Mt 3/Hit 80
    Nosferatu    seed.sql B/Mt 10/Hit 70   published D/Mt 7/Hit 65
    Steel Sword  seed.sql C/Mt 8/Hit 80    published C/Mt 8/Hit 90

Robin's Thunder against Validar's 12 Res came out at 10 damage instead of 5.
`tests/test_armoury.py` pins those three so an import cannot reintroduce them.

## What is deliberately absent

**Staves.** The published staff table has a different column layout to the
weapon tables and this build cannot read it unambiguously. Guessing which
column is uses and which is worth is exactly the v1 mistake, and staves do not
participate in an engagement anyway -- `can_counter` excludes them.

**Stones, Revenant and Grima weapons.** Beaststone, Dragonstone, Blighted
Claws/Talons and Expiration all carry stat bonuses this build does not model,
and their weapon *type* is not printed, so whether Pavise gates on them is
unanswerable. Importing them would produce a forecast that is quietly wrong
for Taguel and Manakete rather than loudly absent.

**Consumables.** Vulneraries, tonics, seals and stat boosters are items, not
weapons. They belong to an item catalogue that does not exist yet.

## What is present but not modelled

Recorded in `note` and readable, so nothing is lost, but nothing acts on them
yet: Nosferatu and Aversa's Night drain, Mire's no-double/proc-negation, the
breaker skills granted by Superior-tier weapons, and the flat stat bonuses on
the legendary and SpotPass weapons. A forecast for those weapons is wrong in a
knowable direction, which is better than wrong in an unknown one.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

SCHEMA = 1

# The five types an engagement understands. Staves and stones are not here
# because they are not in the data file; see the module docstring.
WTYPES = ("sword", "lance", "axe", "bow", "tome")
RANKS = ("E", "D", "C", "B", "A", "S")

DEFAULT_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "data", "weapons.json")


class ArmouryError(Exception):
    """A weapon table that cannot be trusted. Always raised at load."""


@dataclass(frozen=True)
class Weapon:
    """One weapon's published line.

    `reach` is every range band it strikes at, so a bow is `(2,)` and not
    `(1, 2)` -- the distinction the `reach` field on a unit already relies on.
    """
    name: str
    wtype: str
    rank: str
    mt: int
    hit: int
    crit: int
    reach: Tuple[int, ...]
    effective: Tuple[str, ...] = ()
    is_magic: bool = False
    is_brave: bool = False
    # Recovers HP equal to half the damage dealt: Nosferatu, Aversa's Night.
    # A flag rather than prose in `note`, because the resolver acts on it and
    # matching on a sentence is how a rename becomes a silent regression.
    drains: bool = False
    # None means the source printed a dash: unbreakable, or undocumented.
    # It is never a substituted number.
    uses: Optional[int] = None
    worth: Optional[int] = None
    note: str = ""

    @property
    def min_range(self) -> int:
        return min(self.reach)

    @property
    def max_range(self) -> int:
        return max(self.reach)

    @property
    def is_melee_physical(self) -> bool:
        return not self.is_magic and self.max_range == 1


@dataclass
class Armoury:
    weapons: Dict[str, Weapon] = field(default_factory=dict)

    def weapon(self, name: str) -> Weapon:
        """Loud on a miss.

        A silent range-1 default would make a bow forecast like a sword, and
        the error would surface three layers away as "the AI will not attack".
        """
        if name not in self.weapons:
            raise ArmouryError(f"no weapon named {name!r} in the armoury")
        return self.weapons[name]

    def knows(self, name: str) -> bool:
        return name in self.weapons

    def all(self) -> List[Weapon]:
        return list(self.weapons.values())

    def of_type(self, wtype: str) -> List[Weapon]:
        return [w for w in self.weapons.values() if w.wtype == wtype]


# ------------------------------------------------------------- range bands
def parse_range(band: Any, name: str) -> Tuple[int, ...]:
    """"1" -> (1,), "1~2" -> (1, 2), "3~10" -> (3..10).

    Stored as the source prints it and parsed here, so the data file stays a
    transcription that can be diffed against the page it came from.
    """
    text = str(band).strip()
    try:
        if "~" in text:
            lo, hi = (int(part) for part in text.split("~", 1))
        else:
            lo = hi = int(text)
    except ValueError:
        raise ArmouryError(
            f"{name}: cannot read the range band {band!r}; "
            f"expected something like '1' or '1~2'") from None
    if lo < 1 or hi < lo:
        raise ArmouryError(f"{name}: range band {band!r} is back to front")
    return tuple(range(lo, hi + 1))


# --------------------------------------------------------------- load/save
def load_armoury(path: Optional[str] = None) -> Armoury:
    path = path or DEFAULT_PATH
    with open(path, encoding="utf-8") as fh:
        try:
            data = json.load(fh)
        except json.JSONDecodeError as exc:
            raise ArmouryError(f"{path} is not valid JSON: {exc}") from exc
    return armoury_from_dict(data, source=path)


def armoury_from_dict(data: Dict[str, Any], source: str = "<dict>") -> Armoury:
    if data.get("schema") != SCHEMA:
        raise ArmouryError(
            f"{source}: schema {data.get('schema')!r}, this build reads {SCHEMA}")

    weapons: Dict[str, Weapon] = {}
    for name, spec in (data.get("weapons") or {}).items():
        weapons[name] = _weapon(name, spec, source)
    return Armoury(weapons=weapons)


def _weapon(name: str, spec: Dict[str, Any], source: str) -> Weapon:
    for key in ("wtype", "rank", "mt", "hit"):
        if key not in spec:
            raise ArmouryError(f"{source}: {name} has no {key}")

    wtype = spec["wtype"]
    if wtype not in WTYPES:
        # A typo here would silently opt the weapon out of the weapon
        # triangle, which shows up as a few points of missing Hit and nothing
        # else -- the hardest kind of wrong to notice.
        raise ArmouryError(
            f"{source}: {name} has weapon type {wtype!r}; expected one of "
            f"{', '.join(WTYPES)}")

    rank = spec["rank"]
    if rank not in RANKS:
        raise ArmouryError(
            f"{source}: {name} has rank {rank!r}; expected one of "
            f"{', '.join(RANKS)}")

    if "rng" not in spec:
        raise ArmouryError(f"{source}: {name} has no rng")

    return Weapon(
        name=name,
        wtype=wtype,
        rank=rank,
        mt=int(spec["mt"]),
        hit=int(spec["hit"]),
        crit=int(spec.get("crit", 0)),
        reach=parse_range(spec["rng"], f"{source}: {name}"),
        effective=tuple(spec.get("effective") or ()),
        is_magic=bool(spec.get("magic", False)),
        is_brave=bool(spec.get("brave", False)),
        drains=bool(spec.get("drain", False)),
        uses=None if spec.get("uses") is None else int(spec["uses"]),
        worth=None if spec.get("worth") is None else int(spec["worth"]),
        note=str(spec.get("note", "")),
    )
