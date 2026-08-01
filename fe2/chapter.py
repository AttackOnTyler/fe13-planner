"""A chapter: the authored map, locked once and never migrated.

Chapters are **files, not database rows**. They are built once and then done,
which makes them an authored artifact rather than run state: something you
diff, back up, hand to someone else, and rebuild a database around without
losing. Prototype 1 kept maps in SQLite next to live play data, so every
schema change put fifteen minutes of tile-painting at risk.

The tile grid is ASCII. A map you can read in the file is a map you can fix
without the editor, and a one-character diff is a one-tile change.

    "rows": [
      "..f...",
      "..f.#.",
      "......"
    ]

Validation is loud and happens at load. A chapter that would put a unit in a
wall is a chapter that fails now, not one that surprises you on turn six.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from .rules import IMPASSABLE, Grid, Terrain
from .state import COMBAT_STATS

SCHEMA = 1
Tile = Tuple[int, int]


class ChapterError(Exception):
    """A chapter file that cannot be trusted. Always raised at load."""


@dataclass
class Chapter:
    number: str
    name: str
    size: Tuple[int, int]
    legend: Dict[str, Terrain]
    rows: List[str]
    objective: str = "rout"
    kind: str = "main"
    # Spawn POINTS, not units. A chapter knows where your side may stand and
    # nothing whatsoever about who stands there -- levels, stats, inventory
    # and class are the run's, and the same map is played by different
    # rosters. One spawn is the captain's, which is Chrom's fixed position in
    # the preparation screen.
    spawns: List[Dict[str, Any]] = field(default_factory=list)
    objects: List[Dict[str, Any]] = field(default_factory=list)
    enemies: List[Dict[str, Any]] = field(default_factory=list)
    reinforcements: List[Dict[str, Any]] = field(default_factory=list)

    @property
    def deploy_slots(self) -> int:
        """Derived from the spawn points, never stored alongside them.

        Two numbers that must agree are two numbers that will eventually
        disagree -- the same reason turn and phase are folded rather than kept.
        """
        return len(self.spawns)

    @property
    def captain_spawn(self) -> Optional[Tile]:
        return next((s["tile"] for s in self.spawns
                     if s.get("role") == "captain"), None)

    def spawn_tiles(self) -> List[Tile]:
        """Captain first, then the rest in file order."""
        captain = [s for s in self.spawns if s.get("role") == "captain"]
        others = [s for s in self.spawns if s.get("role") != "captain"]
        return [s["tile"] for s in captain + others]

    # ------------------------------------------------------------- the map
    def grid(self) -> Grid:
        """The Grid the movement rules consume. Built fresh, never cached --
        a chapter is immutable, so there is nothing to invalidate."""
        w, h = self.size
        g = Grid.blank(w, h, self.legend.get(".") or Terrain("plain", {}))
        for y, row in enumerate(self.rows):
            for x, ch in enumerate(row):
                g.tiles[(x, y)] = self.legend[ch]
        return g

    def terrain_at(self, tile: Tile) -> Terrain:
        return self.legend[self.rows[tile[1]][tile[0]]]

    # ------------------------------------------------------ reinforcements
    def reinforcements_for(self, turn: int) -> List[Dict[str, Any]]:
        """Every unit scheduled to arrive on `turn`, across all waves."""
        out: List[Dict[str, Any]] = []
        for wave in self.reinforcements:
            if wave.get("turn") == turn:
                out.extend(wave.get("units", ()))
        return out

    def spawn_specs(self, turn: int) -> List[Dict[str, Any]]:
        """Reinforcements as `deployed`-shaped specs, ready for the log."""
        return [_unit_spec(u, "enemy") for u in self.reinforcements_for(turn)]

    # ------------------------------------------------------- what it offers
    def enemy_specs(self) -> List[Dict[str, Any]]:
        """The chapter's own enemies, `deployed`-shaped.

        Enemies are the only units a map defines, because they *are* map data
        -- they do not level up between attempts and they belong to no run.
        """
        return [_unit_spec(e, "enemy") for e in self.enemies]


def _unit_spec(raw: Dict[str, Any], side: str) -> Dict[str, Any]:
    spec = {"unit": raw["id"], "side": side, "tile": tuple(raw["tile"]),
            "hp": raw.get("hp", 0)}
    for key in ("mov", "movement_type", "reach", "skills", "hp_max",
                "weapon", "ranks", "tags"):
        if key in raw:
            spec[key] = raw[key]
    # An enemy's stat line is authored map data -- it does not level up
    # between attempts -- so it travels with the enemy into the log. Written
    # flat in the file, because that is how a stat block reads on the screen
    # you are copying it from.
    stats = {k: int(raw[k]) for k in COMBAT_STATS if k in raw}
    if stats:
        spec["stats"] = stats
    return spec


# --------------------------------------------------------------- load/save
def load(path: str) -> Chapter:
    with open(path, encoding="utf-8") as fh:
        try:
            data = json.load(fh)
        except json.JSONDecodeError as exc:
            raise ChapterError(f"{path} is not valid JSON: {exc}") from exc
    return from_dict(data, source=path)


def from_dict(data: Dict[str, Any], source: str = "<dict>") -> Chapter:
    schema = data.get("schema")
    if schema != SCHEMA:
        raise ChapterError(
            f"{source}: schema {schema!r}, this build reads {SCHEMA}")

    size = tuple(data.get("size", (0, 0)))
    if len(size) != 2 or size[0] <= 0 or size[1] <= 0:
        raise ChapterError(f"{source}: size must be [width, height]")

    legend = {ch: _terrain(ch, spec, source)
              for ch, spec in (data.get("legend") or {}).items()}
    rows = list(data.get("rows") or ())
    _check_rows(rows, size, legend, source)

    ch = Chapter(
        number=str(data.get("number", "?")),
        name=str(data.get("name", "Untitled")),
        size=(size[0], size[1]),
        legend=legend,
        rows=rows,
        objective=str(data.get("objective", "rout")),
        kind=str(data.get("kind", "main")),
        spawns=[{**s, "tile": tuple(s["tile"])}
                for s in data.get("spawns", ())],
        objects=[{**o, "tile": tuple(o["tile"])}
                 for o in data.get("objects", ())],
        enemies=[{**e, "tile": tuple(e["tile"])}
                 for e in data.get("enemies", ())],
        reinforcements=[
            {**w, "units": [{**u, "tile": tuple(u["tile"])}
                            for u in w.get("units", ())]}
            for w in data.get("reinforcements", ())],
    )
    _check_placement(ch, source)
    return ch


def _terrain(char: str, spec: Dict[str, Any], source: str) -> Terrain:
    if len(char) != 1:
        raise ChapterError(
            f"{source}: legend key {char!r} must be a single character")
    return Terrain(
        name=spec.get("name", char),
        costs={k: int(v) for k, v in (spec.get("costs") or {}).items()},
        def_bonus=int(spec.get("def_bonus", 0)),
        avo_bonus=int(spec.get("avo_bonus", 0)),
        heal_pct=int(spec.get("heal_pct", 0)),
    )


def _check_rows(rows, size, legend, source) -> None:
    w, h = size
    if len(rows) != h:
        raise ChapterError(
            f"{source}: {len(rows)} rows for a height of {h}")
    for y, row in enumerate(rows):
        if len(row) != w:
            raise ChapterError(
                f"{source}: row {y} is {len(row)} wide, expected {w}")
        for x, char in enumerate(row):
            if char not in legend:
                raise ChapterError(
                    f"{source}: {char!r} at {x},{y} is not in the legend")


def _check_placement(ch: Chapter, source: str) -> None:
    w, h = ch.size

    def on_map(t: Tile) -> bool:
        return 0 <= t[0] < w and 0 <= t[1] < h

    seen_tiles = set()
    for i, spawn in enumerate(ch.spawns):
        tile = spawn["tile"]
        if not on_map(tile):
            raise ChapterError(f"{source}: spawn {i} at {tile} is off the map")
        if ch.terrain_at(tile).cost_for("foot") >= IMPASSABLE:
            raise ChapterError(
                f"{source}: spawn {i} at {tile} is impassable "
                f"({ch.terrain_at(tile).name})")
        if tile in seen_tiles:
            raise ChapterError(
                f"{source}: two spawn points share the tile {tile}")
        seen_tiles.add(tile)
        role = spawn.get("role", "any")
        if role not in ("captain", "any"):
            raise ChapterError(
                f"{source}: spawn {i} has role {role!r}; expected captain/any")

    captains = [s for s in ch.spawns if s.get("role") == "captain"]
    if ch.spawns and len(captains) != 1:
        raise ChapterError(
            f"{source}: {len(captains)} captain spawns; a chapter with "
            f"deployment needs exactly one, which is where Chrom stands")

    for obj in ch.objects:
        if not on_map(obj["tile"]):
            raise ChapterError(
                f"{source}: {obj.get('kind')} at {obj['tile']} is off the map")

    # Ids key the log. Two units answering to one name cannot be replayed, so
    # this is checked across starting enemies and every reinforcement wave.
    seen = set()
    for unit in list(ch.enemies) + [u for w in ch.reinforcements
                                    for u in w.get("units", ())]:
        uid = unit.get("id")
        if uid in seen:
            raise ChapterError(f"{source}: duplicate unit id {uid!r}")
        seen.add(uid)
        if not on_map(unit["tile"]):
            raise ChapterError(
                f"{source}: {uid} at {unit['tile']} is off the map")


def save(chapter: Chapter, path: str) -> None:
    """Write a chapter back out, indented, with the map still legible."""
    data = {
        "schema": SCHEMA,
        "number": chapter.number,
        "name": chapter.name,
        "kind": chapter.kind,
        "objective": chapter.objective,
        "size": list(chapter.size),
        "legend": {ch: _terrain_dict(t) for ch, t in chapter.legend.items()},
        "rows": list(chapter.rows),
        "spawns": [{**s, "tile": list(s["tile"])} for s in chapter.spawns],
        "objects": [{**o, "tile": list(o["tile"])} for o in chapter.objects],
        "enemies": [{**e, "tile": list(e["tile"])} for e in chapter.enemies],
        "reinforcements": [
            {**w, "units": [{**u, "tile": list(u["tile"])}
                            for u in w.get("units", ())]}
            for w in chapter.reinforcements],
    }
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2)
        fh.write("\n")


def _terrain_dict(t: Terrain) -> Dict[str, Any]:
    out: Dict[str, Any] = {"name": t.name, "costs": dict(t.costs)}
    for key, value in (("def_bonus", t.def_bonus), ("avo_bonus", t.avo_bonus),
                       ("heal_pct", t.heal_pct)):
        if value:
            out[key] = value
    return out
