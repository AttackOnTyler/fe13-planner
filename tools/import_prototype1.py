"""Lift a chapter out of prototype 1's SQLite into a fe2 chapter file.

    uv run python tools/import_prototype1.py fe13.db 2 chapters/

Prototype 1 kept maps in the same database as live play, so a schema change
put hours of tile-painting at risk. This moves them somewhere they cannot be
lost that way. It reads only -- the source database is never written.

Terrain characters are assigned from a legible set, with the common tiles
pinned so imported maps read consistently: `.` plain, `f` forest, `#` wall,
`~` water.
"""
from __future__ import annotations

import json
import os
import sqlite3
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fe2.chapter import SCHEMA, from_dict, save  # noqa: E402

PINNED = {"plain": ".", "forest": "f", "wall": "#", "water": "~",
          "mountain": "^", "fort": "+", "thicket": "t", "pillar": "|",
          "road": ",", "floor": "_"}
SPARE = "abcdeghijklmnopqrsuvwxyz0123456789=*%&$@!?<>"


def convert(db_path: str, chapter_id: int) -> dict:
    con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    ch = con.execute("SELECT * FROM chapters WHERE id = ?",
                     (chapter_id,)).fetchone()
    if ch is None:
        raise SystemExit(f"no chapter {chapter_id} in {db_path}")
    w, h = ch["width"] or 15, ch["height"] or 10

    # Terrain: prototype 1 stored the numbers on every painted tile, which is
    # what makes this lossless -- the palette it was painted from may since
    # have been edited or deleted.
    tiles, palette = {}, {}
    for r in con.execute("SELECT * FROM map_tiles WHERE chapter_id = ?",
                         (chapter_id,)):
        spec = {
            "name": r["terrain"],
            "costs": {"foot": r["move_cost_foot"],
                      "mounted": r["move_cost_mounted"],
                      "armored": r["move_cost_armored"]},
        }
        for key, col in (("def_bonus", "def_bonus"), ("avo_bonus", "avo_bonus"),
                         ("heal_pct", "heal_pct")):
            if r[col]:
                spec[key] = r[col]
        palette.setdefault(r["terrain"], spec)
        tiles[(r["x"], r["y"])] = r["terrain"]

    palette.setdefault("plain", {"name": "plain",
                                 "costs": {"foot": 1, "mounted": 1,
                                           "armored": 1}})
    legend, used = {}, set()
    for name in sorted(palette):
        # Pinned first so common terrain reads the same across every map,
        # then the terrain's own initial, then anything free. A map is only
        # worth having as ASCII if the ASCII means something.
        for candidate in (PINNED.get(name), name[:1].lower(), *SPARE):
            if candidate and candidate not in used:
                char = candidate
                break
        used.add(char)
        legend[char] = palette[name]
    char_of = {spec["name"]: c for c, spec in legend.items()}

    rows = ["".join(char_of[tiles.get((x, y), "plain")] for x in range(w))
            for y in range(h)]

    objects = [{"kind": r["kind"], "tile": [r["x"], r["y"]],
                **({"label": r["label"]} if r["label"] else {}),
                **({"reward": r["reward"]} if r["reward"] else {})}
               for r in con.execute(
                   "SELECT * FROM map_objects WHERE chapter_id = ?",
                   (chapter_id,))]

    # Prototype 1 stored whole player units on the map -- name, level, stats,
    # weapon. Only their POSITIONS survive the trip: a chapter defines where
    # your side may stand, never who stands there. Levels, stats, inventory
    # and class belong to the run, and the same map is replayed by different
    # rosters. The first slot becomes the captain's, which is a guess the
    # importer prints so you can correct it.
    spawns = []
    for i, r in enumerate(con.execute(
            "SELECT x, y FROM chapter_players WHERE chapter_id = ? ORDER BY id",
            (chapter_id,))):
        spawns.append({"tile": [r["x"], r["y"]],
                       "role": "captain" if i == 0 else "any"})

    enemies = []
    for r in con.execute(
            "SELECT e.*, w.name AS weapon, w.min_range, w.max_range "
            "FROM enemies e LEFT JOIN weapons w ON w.id = e.weapon_id "
            "WHERE e.chapter_id = ? ORDER BY e.id", (chapter_id,)):
        reach = list(range(r["min_range"] or 1, (r["max_range"] or 1) + 1))
        enemies.append({
            "id": r["label"] or f"E{r['id']}",
            "tile": [r["x"], r["y"]],
            "class": r["class_name"] or "",
            "level": r["level"], "hp": r["hp"],
            "str": r["str"], "mag": r["mag"], "skl": r["skl"],
            "spd": r["spd"], "lck": r["lck"], "def": r["def"], "res": r["res"],
            "weapon": r["weapon"] or "",
            "reach": reach,
            "mov": r["mov"], "movement_type": r["movement_type"] or "foot",
            "ai": r["ai"] or "aggressive",
            "skills": json.loads(r["skills"] or "[]"),
        })

    con.close()
    return {
        "schema": SCHEMA,
        "number": ch["number"], "name": ch["name"],
        "kind": ch["kind"] or "main",
        "objective": ch["objective"] or "rout",
        "size": [w, h],
        "legend": legend,
        "rows": rows,
        "spawns": spawns,
        "objects": objects,
        "enemies": enemies,
        # Prototype 1 had no model for these at all, which is why every
        # imported chapter needs a pass to add them.
        "reinforcements": [],
    }


def main(argv):
    if len(argv) < 4:
        raise SystemExit(__doc__)
    db, cid, outdir = argv[1], int(argv[2]), argv[3]
    data = convert(db, cid)
    chapter = from_dict(data, source=f"{db}#{cid}")      # validates
    slug = "".join(c if c.isalnum() else "-"
                   for c in f"{chapter.number}-{chapter.name}".lower())
    path = os.path.join(outdir, f"{slug.strip('-')}.json")
    save(chapter, path)
    print(f"{chapter.number} {chapter.name}  {chapter.size[0]}x{chapter.size[1]}"
          f"  {len(chapter.legend)} terrains"
          f"  {len(chapter.enemies)} enemies"
          f"  {len(chapter.spawns)} spawn points")
    print(f"wrote {path}")
    print(f"captain spawn: {chapter.captain_spawn}  -- guessed from the first "
          f"unit prototype 1 had placed; correct it if Chrom stands elsewhere.")
    if not chapter.reinforcements:
        print("note: no reinforcements -- prototype 1 could not record them, "
              "so add any waves this chapter has.")


if __name__ == "__main__":
    main(sys.argv)
