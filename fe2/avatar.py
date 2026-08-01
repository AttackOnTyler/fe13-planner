"""The Avatar's Asset and Flaw.

Every other character is authored: the game hands you Frederick at the same
level with the same lance every run, so recruitment is a lookup. The Avatar is
the exception. An Asset and a Flaw are chosen once at creation and shift its
base stats, growth rates and stat caps, and that choice belongs to the run
rather than to the roster.

So the choice is an entry -- `avatar_created`, at the head of the run log --
and the modifiers are folded onto the neutral roster line at the moment the
Avatar is recruited, in the same place the roster baseline is already stamped.
The `recruited` entry then carries finished numbers and replays without
needing either the roster or this table.

## Two shapes, not one

Base stats and growths behave differently, and conflating them would be
invisible in any single number:

  * **Base stats** move only the two chosen stats. HP is +5/-3, Luck is
    +4/-2, everything else is +2/-1.
  * **Growths** spill. Each choice moves its own stat by 15/-10 (HP by
    30/-20) *and two neighbouring stats* by 5/-5. Speed as an Asset lifts
    Skill and Luck as well as Speed.

## Not modelled

Asset and Flaw also shift maximum stat caps. `fe2` has no caps, so that third
of the choice is recorded in `data/avatar.json` and affects nothing. Class
growth rates add on top of the character's and are likewise absent. Both are
listed on `Avatar.unmodelled` rather than left to be discovered.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from typing import Any, Dict, Optional, Tuple

from .roster import STATS

SCHEMA = 1
GENDERS = ("male", "female")

DEFAULT_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "data", "avatar.json")


class AvatarError(Exception):
    """An Asset/Flaw choice or table that cannot be trusted."""


@dataclass(frozen=True)
class AvatarTable:
    """The modifier tables. Authored reference data, like the armoury."""
    base: Dict[str, Dict[str, int]]
    growth: Dict[str, Dict[str, Dict[str, int]]]
    unmodelled: Tuple[str, ...] = ()

    def base_shift(self, stat: str, which: str) -> int:
        row = self.base.get(stat) or self.base["default"]
        return int(row[which])


@dataclass(frozen=True)
class AvatarConfig:
    """What the run chose. Folded from `avatar_created`, never stored."""
    name: str
    gender: str
    asset: str
    flaw: str


# ------------------------------------------------------------------ loading
def load_avatar(path: Optional[str] = None) -> AvatarTable:
    path = path or DEFAULT_PATH
    with open(path, encoding="utf-8") as fh:
        try:
            data = json.load(fh)
        except json.JSONDecodeError as exc:
            raise AvatarError(f"{path} is not valid JSON: {exc}") from exc
    return avatar_from_dict(data, source=path)


def avatar_from_dict(data: Dict[str, Any],
                     source: str = "<dict>") -> AvatarTable:
    if data.get("schema") != SCHEMA:
        raise AvatarError(
            f"{source}: schema {data.get('schema')!r}, this build reads {SCHEMA}")

    base = {k: v for k, v in (data.get("base_modifier") or {}).items()
            if not k.startswith("_")}
    if "default" not in base:
        raise AvatarError(f"{source}: base_modifier needs a 'default' row")

    growth: Dict[str, Dict[str, Dict[str, int]]] = {"asset": {}, "flaw": {}}
    raw = data.get("growth_modifier") or {}
    for stat in STATS:
        if stat not in raw:
            raise AvatarError(
                f"{source}: growth_modifier has no row for {stat!r}; all "
                f"{len(STATS)} stats must be pickable")
        for which in ("asset", "flaw"):
            if which not in raw[stat]:
                raise AvatarError(f"{source}: {stat} has no {which} row")
            growth[which][stat] = {
                k: int(v) for k, v in raw[stat][which].items()}

    return AvatarTable(base=base, growth=growth,
                       unmodelled=tuple(data.get("unmodelled") or ()))


# ------------------------------------------------------------- the choice
def _check(asset: str, flaw: str) -> None:
    if asset == flaw:
        raise AvatarError(
            f"{asset!r} cannot be both the Asset and the Flaw")
    for name, which in ((asset, "Asset"), (flaw, "Flaw")):
        if name not in STATS:
            raise AvatarError(
                f"{name!r} is not a stat, so it cannot be the {which}; "
                f"expected one of {', '.join(STATS)}")


def growth_modifiers(table: AvatarTable, *, asset: str,
                     flaw: str) -> Dict[str, int]:
    """The combined growth shift, summed where Asset and Flaw overlap.

    They do overlap: Speed as an Asset lifts Luck, and Luck as a Flaw drops
    it, so a Speed/Luck Avatar ends on -5 Luck growth rather than +5 or -10.
    """
    _check(asset, flaw)
    out: Dict[str, int] = {}
    for which, pick in (("asset", asset), ("flaw", flaw)):
        for stat, delta in table.growth[which][pick].items():
            out[stat] = out.get(stat, 0) + delta
    return {k: v for k, v in out.items() if v}


def apply_asset_flaw(table: AvatarTable, stats: Dict[str, int],
                     growths: Dict[str, int], *, asset: str,
                     flaw: str) -> Tuple[Dict[str, int], Dict[str, int]]:
    """The neutral Avatar line shifted by its Asset and Flaw.

    Returns new dicts; the inputs are left alone so a caller cannot
    accidentally mutate the roster's authored baseline.
    """
    _check(asset, flaw)
    out_stats = dict(stats)
    # Base stats move only the two picked stats -- unlike growths, they do
    # not spill onto neighbours.
    out_stats[asset] = out_stats.get(asset, 0) + table.base_shift(asset, "asset")
    out_stats[flaw] = out_stats.get(flaw, 0) + table.base_shift(flaw, "flaw")

    out_growths = dict(growths)
    for stat, delta in growth_modifiers(table, asset=asset, flaw=flaw).items():
        out_growths[stat] = out_growths.get(stat, 0) + delta
    return out_stats, out_growths
