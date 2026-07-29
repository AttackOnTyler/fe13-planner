"""SQLite persistence. The resolver never imports this; it is one-way."""
from __future__ import annotations

import json
import math
import os
import random
import re
import sqlite3
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence

from .entities import Combatant, Config, Ruleset, Weapon

SQL_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "sql")


def connect(path: str = "fe13.db") -> sqlite3.Connection:
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    return con


# Columns added to schema.sql after the first databases were created. Every
# statement in schema.sql is CREATE TABLE IF NOT EXISTS, which skips the whole
# table when it already exists -- so a new column never reaches an existing
# file without an explicit ALTER. Append to this list when you add one; do not
# rewrite history, and do not remove entries.
MIGRATIONS = [
    ("runs", "dlc_owned", "INTEGER NOT NULL DEFAULT 0"),
    ("terrain_types", "color", "TEXT"),
    ("terrain_types", "pattern", "TEXT NOT NULL DEFAULT 'solid'"),
    ("weapons", "builtin", "INTEGER NOT NULL DEFAULT 0"),
    ("runs", "active", "INTEGER NOT NULL DEFAULT 0"),
    ("battles", "run_id", "INTEGER"),
    ("battle_units", "partner", "TEXT NOT NULL DEFAULT ''"),
    ("battle_units", "support_lv", "TEXT NOT NULL DEFAULT 'none'"),
    ("battle_units", "riding", "INTEGER NOT NULL DEFAULT 0"),
    ("battles", "pending_unit", "TEXT NOT NULL DEFAULT ''"),
    ("battles", "pending_x", "INTEGER"),
    ("battles", "pending_y", "INTEGER"),
]


def migrate(con: sqlite3.Connection) -> List[str]:
    """Add any columns missing from an older database. Returns what it added.

    Idempotent and safe to run on every open: it inspects the live table
    before touching it, so a current database comes back unchanged.
    """
    applied: List[str] = []
    for table, column, decl in MIGRATIONS:
        cols = {r["name"] for r in con.execute(f"PRAGMA table_info({table})")}
        if not cols:
            continue                      # table not created yet; schema will
        if column not in cols:
            con.execute(f"ALTER TABLE {table} ADD COLUMN {column} {decl}")
            applied.append(f"{table}.{column}")
    return applied


def init_db(path: str = "fe13.db", seed: bool = True) -> sqlite3.Connection:
    con = connect(path)
    with open(os.path.join(SQL_DIR, "schema.sql")) as fh:
        con.executescript(fh.read())
    migrate(con)
    if seed:
        with open(os.path.join(SQL_DIR, "seed.sql")) as fh:
            con.executescript(fh.read())
    # Unconditional, not gated on `seed`: an existing database predates the
    # terrain palette and the roster, and would otherwise open with no brushes
    # and an empty character list despite having the data to fill both.
    ensure_config_defaults(con)
    ensure_builtin_terrain(con)
    ensure_weapon_items(con)
    backfill_roster(con)
    con.commit()
    return con


def ensure_config_defaults(con: sqlite3.Connection) -> List[str]:
    """Add config keys introduced after this database was created.

    `Config` already falls back to DEFAULT_CONFIG, so nothing breaks without
    this -- but a key that exists only in Python is invisible to
    `provisional_constants()`, which is the report you are supposed to read
    before trusting a number. Missing rows would quietly under-report the
    modelling choices in play.
    """
    from .entities import DEFAULT_CONFIG
    have = {r["key"] for r in con.execute("SELECT key FROM config")}
    added = []
    for key, value in DEFAULT_CONFIG.items():
        if key in have:
            continue
        con.execute(
            "INSERT INTO config (key, value, provenance, notes) VALUES (?,?,?,?)",
            (key, float(value),
             "provisional" if key.startswith("assume.") else "confirmed",
             "added by ensure_config_defaults"))
        added.append(key)
    return added


def load_config(con: sqlite3.Connection) -> Config:
    rows = con.execute("SELECT key, value FROM config").fetchall()
    return Config({r["key"]: r["value"] for r in rows})


def provisional_constants(con: sqlite3.Connection) -> List[sqlite3.Row]:
    """Everything still guessed. Print this before trusting any number."""
    return con.execute(
        "SELECT key, value, notes FROM config WHERE provenance='provisional' "
        "ORDER BY key").fetchall()


def load_weapon(con: sqlite3.Connection, name: str) -> Weapon:
    r = con.execute("SELECT * FROM weapons WHERE name = ?", (name,)).fetchone()
    if r is None:
        raise KeyError(f"no weapon named {name!r}")
    return Weapon(
        name=r["name"], wtype=r["wtype"], mt=r["mt"], hit=r["hit"], crit=r["crit"],
        min_range=r["min_range"], max_range=r["max_range"],
        is_magic=bool(r["is_magic"]), is_brave=bool(r["is_brave"]),
        effective=frozenset((r["effective"] or "").split(",")) - {""},
    )


WEAPON_TYPES = ("sword", "lance", "axe", "bow", "tome", "stave", "dagger",
                "stone", "beaststone")
WEAPON_RANKS = ("E", "D", "C", "B", "A", "S")
EFFECTIVE_TAGS = ("mounted", "armored", "flying", "dragon", "beast")


def add_weapon(con: sqlite3.Connection, name: str, *, wtype: str = "sword",
               rank: str = "E", mt: int = 0, hit: int = 0, crit: int = 0,
               min_range: int = 1, max_range: int = 1,
               is_magic: bool = False, is_brave: bool = False,
               effective: Sequence[str] = ()) -> str:
    """Add or edit a weapon. Builtins are read-only, as with terrain.

    The seeded 23 are a starter list, not the armoury -- Chrom's Rapier is not
    among them. Rather than ship guessed numbers, this lets you copy what the
    game's own weapon screen says, which is a better source than I am.
    """
    name = " ".join(name.split()).strip()
    if not name:
        raise ValueError("weapon needs a name")
    row = con.execute("SELECT builtin FROM weapons WHERE name = ?",
                      (name,)).fetchone()
    if row is not None and row["builtin"]:
        raise ValueError(f"{name!r} is a builtin weapon")
    if wtype not in WEAPON_TYPES:
        raise ValueError(f"unknown weapon type {wtype!r}")
    tags = ",".join(t for t in effective if t in EFFECTIVE_TAGS)
    con.execute(
        "INSERT INTO weapons (name, wtype, rank, mt, hit, crit, min_range, "
        "max_range, is_magic, is_brave, effective, builtin) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,0) "
        "ON CONFLICT(name) DO UPDATE SET wtype=excluded.wtype, "
        "rank=excluded.rank, mt=excluded.mt, hit=excluded.hit, "
        "crit=excluded.crit, min_range=excluded.min_range, "
        "max_range=excluded.max_range, is_magic=excluded.is_magic, "
        "is_brave=excluded.is_brave, effective=excluded.effective",
        (name, wtype, rank if rank in WEAPON_RANKS else "E", mt, hit, crit,
         min_range, max(min_range, max_range), int(is_magic), int(is_brave),
         tags or None))
    con.commit()
    return name


def delete_weapon(con: sqlite3.Connection, name: str) -> bool:
    """Drop a user weapon. Units holding it keep the name and fall back to a
    plain iron-equivalent until you re-add or re-equip -- see weapon_named."""
    cur = con.execute("DELETE FROM weapons WHERE name = ? AND builtin = 0",
                      (name,))
    con.commit()
    return cur.rowcount > 0


def list_weapons(con: sqlite3.Connection) -> List[sqlite3.Row]:
    return con.execute("SELECT * FROM weapons ORDER BY builtin DESC, wtype, mt"
                       ).fetchall()


def lunatic_plus_pool(con: sqlite3.Connection) -> List[str]:
    return [r["name"] for r in
            con.execute("SELECT name FROM skills WHERE lunatic_plus = 1")]


def fixed_skill_pool(con: sqlite3.Connection) -> List[str]:
    """Skills an enemy can carry when there is no Lunatic+ draw.

    Everything outside the Lunatic+ pool: the procs a boss carries and the
    passives a promoted generic carries. Miracle is excluded because the
    resolver does not implement it, and offering it would silently produce
    numbers that ignore it.
    """
    return [r["name"] for r in con.execute(
        "SELECT name FROM skills WHERE lunatic_plus = 0 AND name <> 'Miracle' "
        "ORDER BY kind DESC, name")]


def enemy_skill_pool(con: sqlite3.Connection, ruleset: Ruleset) -> List[str]:
    """The skills the editor should offer for an enemy under this ruleset."""
    return (lunatic_plus_pool(con) if ruleset.lunatic_plus
            else fixed_skill_pool(con))


# --------------------------------------------------------------- items
CONVOY = ""            # the convoy is an inventory with no owner
ITEM_KINDS = ("weapon", "consumable", "staff", "key", "seal", "booster", "other")


def ensure_weapon_items(con: sqlite3.Connection) -> None:
    """Mirror every weapon into the item catalog so it can be carried.

    A weapon is an item that happens to have combat statistics. Keeping the
    mirror automatic means adding a Rapier in the weapon editor makes it
    carriable without a second bit of data entry.
    """
    con.execute(
        "INSERT OR IGNORE INTO items (name, kind, uses, price, builtin) "
        "SELECT name, 'weapon', uses, price, builtin FROM weapons")


def list_items(con: sqlite3.Connection, kind: Optional[str] = None
               ) -> List[sqlite3.Row]:
    if kind:
        return con.execute("SELECT * FROM items WHERE kind = ? ORDER BY name",
                           (kind,)).fetchall()
    return con.execute("SELECT * FROM items ORDER BY kind, name").fetchall()


def add_item(con: sqlite3.Connection, name: str, *, kind: str = "other",
             uses: Optional[int] = None, heal: int = 0,
             price: Optional[int] = None, notes: str = "") -> str:
    name = " ".join(name.split()).strip()
    if not name:
        raise ValueError("an item needs a name")
    if kind not in ITEM_KINDS:
        raise ValueError(f"unknown item kind {kind!r}")
    row = con.execute("SELECT builtin FROM items WHERE name = ?",
                      (name,)).fetchone()
    if row is not None and row["builtin"]:
        raise ValueError(f"{name!r} is a builtin item")
    con.execute(
        "INSERT INTO items (name, kind, uses, heal, price, notes, builtin) "
        "VALUES (?,?,?,?,?,?,0) ON CONFLICT(name) DO UPDATE SET "
        "kind=excluded.kind, uses=excluded.uses, heal=excluded.heal, "
        "price=excluded.price, notes=excluded.notes",
        (name, kind, uses, heal, price, notes))
    con.commit()
    return name


def delete_item(con: sqlite3.Connection, name: str) -> bool:
    cur = con.execute("DELETE FROM items WHERE name = ? AND builtin = 0",
                      (name,))
    con.commit()
    return cur.rowcount > 0


# ----------------------------------------------------------------- inventory
def inventory(con: sqlite3.Connection, owner: str,
              run_id: Optional[int] = None) -> List[sqlite3.Row]:
    """One unit's items, or the convoy's when `owner` is CONVOY."""
    if run_id is None:
        run_id = active_run(con)["id"]
    return con.execute(
        "SELECT i.*, t.kind, t.heal FROM inventories i "
        "LEFT JOIN items t ON t.name = i.item_name "
        "WHERE i.run_id = ? AND i.owner = ? ORDER BY i.slot, i.id",
        (run_id, owner)).fetchall()


def inventory_slots(con: sqlite3.Connection) -> int:
    return int(load_config(con).f("assume.inventory_slots"))


def give_item(con: sqlite3.Connection, owner: str, item_name: str,
              run_id: Optional[int] = None,
              uses_left: Optional[int] = None) -> Optional[int]:
    """Put an item in someone's pack. Returns None if the pack is full.

    The convoy is deliberately unbounded -- it is the overflow that makes a
    five-slot pack workable, and capping it would just move the annoyance.
    """
    if run_id is None:
        run_id = active_run(con)["id"]
    if owner != CONVOY:
        held = len(inventory(con, owner, run_id))
        if held >= inventory_slots(con):
            return None
    if uses_left is None:
        r = con.execute("SELECT uses FROM items WHERE name = ?",
                        (item_name,)).fetchone()
        uses_left = r["uses"] if r else None
    slot = con.execute(
        "SELECT COALESCE(MAX(slot), -1) + 1 s FROM inventories "
        "WHERE run_id = ? AND owner = ?", (run_id, owner)).fetchone()["s"]
    cur = con.execute(
        "INSERT INTO inventories (run_id, owner, item_name, uses_left, slot) "
        "VALUES (?,?,?,?,?)", (run_id, owner, item_name, uses_left, slot))
    con.commit()
    return cur.lastrowid


def move_item(con: sqlite3.Connection, inv_id: int, to_owner: str) -> bool:
    """Trade: hand one item to another unit, or to/from the convoy.

    Trading to a full pack fails rather than silently dropping the item --
    losing a Killing Edge to a rounding-off-the-edge bug is exactly the kind
    of thing that would go unnoticed for ten chapters.
    """
    row = con.execute("SELECT * FROM inventories WHERE id = ?",
                      (inv_id,)).fetchone()
    if row is None:
        return False
    if to_owner != CONVOY:
        if len(inventory(con, to_owner, row["run_id"])) >= inventory_slots(con):
            return False
    slot = con.execute(
        "SELECT COALESCE(MAX(slot), -1) + 1 s FROM inventories "
        "WHERE run_id = ? AND owner = ?",
        (row["run_id"], to_owner)).fetchone()["s"]
    con.execute("UPDATE inventories SET owner = ?, slot = ?, equipped = 0 "
                "WHERE id = ?", (to_owner, slot, inv_id))
    con.commit()
    return True


def equip_item(con: sqlite3.Connection, inv_id: int) -> bool:
    """Equip a weapon. Only one per unit, and only weapons."""
    row = con.execute(
        "SELECT i.*, t.kind FROM inventories i "
        "LEFT JOIN items t ON t.name = i.item_name WHERE i.id = ?",
        (inv_id,)).fetchone()
    if row is None or row["kind"] != "weapon" or row["owner"] == CONVOY:
        return False
    con.execute("UPDATE inventories SET equipped = 0 "
                "WHERE run_id = ? AND owner = ?",
                (row["run_id"], row["owner"]))
    con.execute("UPDATE inventories SET equipped = 1 WHERE id = ?", (inv_id,))
    con.commit()
    return True


def equipped_weapon(con: sqlite3.Connection, owner: str,
                    run_id: Optional[int] = None) -> Optional[str]:
    if run_id is None:
        run_id = active_run(con)["id"]
    r = con.execute(
        "SELECT item_name FROM inventories WHERE run_id = ? AND owner = ? "
        "AND equipped = 1 LIMIT 1", (run_id, owner)).fetchone()
    return r["item_name"] if r else None


def consume_use(con: sqlite3.Connection, inv_id: int) -> bool:
    """Spend one use; drop the item when it runs out. True if it was spent."""
    row = con.execute("SELECT * FROM inventories WHERE id = ?",
                      (inv_id,)).fetchone()
    if row is None:
        return False
    if row["uses_left"] is None:
        return True                       # unlimited
    left = row["uses_left"] - 1
    if left <= 0:
        con.execute("DELETE FROM inventories WHERE id = ?", (inv_id,))
    else:
        con.execute("UPDATE inventories SET uses_left = ? WHERE id = ?",
                    (left, inv_id))
    con.commit()
    return True


def drop_item(con: sqlite3.Connection, inv_id: int) -> bool:
    cur = con.execute("DELETE FROM inventories WHERE id = ?", (inv_id,))
    con.commit()
    return cur.rowcount > 0


# -------------------------------------------------------------------- battle
def active_battle(con: sqlite3.Connection, cid: int) -> Optional[sqlite3.Row]:
    return con.execute(
        "SELECT * FROM battles WHERE chapter_id = ? AND status = 'active' "
        "ORDER BY id DESC LIMIT 1", (cid,)).fetchone()


def battle_row(con: sqlite3.Connection, bid: int) -> Optional[sqlite3.Row]:
    return con.execute("SELECT * FROM battles WHERE id = ?", (bid,)).fetchone()


def start_battle(con: sqlite3.Connection, cid: int, seed: int = 1) -> int:
    """Copy the chapter's setup into a fresh battle and make it the active one.

    Any battle still open on this chapter is closed first. Starting over IS
    the soft reset, so there is deliberately no confirmation and no merge --
    the old attempt stays in the table as history.
    """
    con.execute("UPDATE battles SET status = 'abandoned' "
                "WHERE chapter_id = ? AND status = 'active'", (cid,))
    cur = con.execute("INSERT INTO battles (chapter_id, seed) VALUES (?,?)",
                      (cid, seed))
    bid = cur.lastrowid
    for r in con.execute("SELECT id, name, hp, x, y FROM chapter_players "
                         "WHERE chapter_id = ? ORDER BY id", (cid,)):
        con.execute(
            "INSERT INTO battle_units (battle_id, side, source_id, name, x, y, "
            "cur_hp) VALUES (?,'player',?,?,?,?,?)",
            (bid, r["id"], r["name"], r["x"], r["y"], r["hp"] or 20))
    for r in con.execute("SELECT id, label, hp, x, y FROM enemies "
                         "WHERE chapter_id = ? ORDER BY id", (cid,)):
        con.execute(
            "INSERT INTO battle_units (battle_id, side, source_id, name, x, y, "
            "cur_hp) VALUES (?,'enemy',?,?,?,?,?)",
            (bid, r["id"], r["label"] or f"E{r['id']}", r["x"], r["y"],
             r["hp"] or 25))
    log_events(con, bid, [("player", 1, "", "phase", "battle started")])
    con.commit()
    snapshot_turn(con, bid)          # turn 1 is rewindable too
    return bid


def battle_units(con: sqlite3.Connection, bid: int) -> List[sqlite3.Row]:
    return con.execute("SELECT * FROM battle_units WHERE battle_id = ? "
                       "ORDER BY side DESC, id", (bid,)).fetchall()


def save_unit_state(con: sqlite3.Connection, bid: int, side: str, name: str, *,
                    x: int, y: int, cur_hp: int, alive: bool,
                    moved: Optional[bool] = None) -> None:
    sets = "x=?, y=?, cur_hp=?, alive=?"
    args = [x, y, max(0, cur_hp), int(alive)]
    if moved is not None:
        sets += ", moved=?"
        args.append(int(moved))
    args += [bid, side, name]
    con.execute(f"UPDATE battle_units SET {sets} "
                "WHERE battle_id=? AND side=? AND name=?", args)


def log_events(con: sqlite3.Connection, bid: int, events) -> None:
    """`events` is an iterable of (phase, turn, actor, verb, detail)."""
    con.executemany(
        "INSERT INTO battle_log (battle_id, turn, phase, actor, verb, detail) "
        "VALUES (?,?,?,?,?,?)",
        [(bid, turn, phase, actor, verb, detail)
         for phase, turn, actor, verb, detail in events])


def battle_log(con: sqlite3.Connection, bid: int,
               limit: int = 60) -> List[sqlite3.Row]:
    rows = con.execute("SELECT * FROM battle_log WHERE battle_id = ? "
                       "ORDER BY id DESC LIMIT ?", (bid, limit)).fetchall()
    return list(reversed(rows))


# How many turns back you can rewind. Each entry is one small json blob, so
# this is generous; the cap exists to stop a fifty-turn defend map growing
# without bound.
TURN_HISTORY = 12


def snapshot_turn(con: sqlite3.Connection, bid: int) -> None:
    """Record the board as the player phase begins. Idempotent per turn."""
    row = battle_row(con, bid)
    if row is None:
        return
    turn = row["turn"]
    con.execute("DELETE FROM battle_snapshots WHERE battle_id = ? AND turn = ?",
                (bid, turn))
    units = [dict(u) for u in battle_units(con, bid)]
    watermark = con.execute(
        "SELECT COALESCE(MAX(id), 0) m FROM battle_log WHERE battle_id = ?",
        (bid,)).fetchone()["m"]
    con.execute(
        "INSERT INTO battle_snapshots (battle_id, turn, units, log_watermark) "
        "VALUES (?,?,?,?)", (bid, turn, json.dumps(units), watermark))
    con.execute(
        "DELETE FROM battle_snapshots WHERE battle_id = ? AND id NOT IN ("
        "SELECT id FROM battle_snapshots WHERE battle_id = ? "
        "ORDER BY turn DESC LIMIT ?)", (bid, bid, TURN_HISTORY))
    con.commit()


def rewindable_turns(con: sqlite3.Connection, bid: int) -> List[int]:
    return [r["turn"] for r in con.execute(
        "SELECT turn FROM battle_snapshots WHERE battle_id = ? "
        "ORDER BY turn", (bid,))]


def restart_turn(con: sqlite3.Connection, bid: int,
                 turn: Optional[int] = None) -> Optional[int]:
    """Rewind to the start of `turn` (default: the current one).

    The log is truncated back to that moment rather than kept: those actions
    did not happen in the timeline you are now in, and leaving ghosts of them
    makes the log actively misleading about what the position is.
    """
    if turn is None:
        row = battle_row(con, bid)
        turn = row["turn"] if row else 1
    snap = con.execute(
        "SELECT * FROM battle_snapshots WHERE battle_id = ? AND turn = ?",
        (bid, turn)).fetchone()
    if snap is None:
        return None
    con.execute("DELETE FROM battle_units WHERE battle_id = ?", (bid,))
    for u in json.loads(snap["units"]):
        cols = ",".join(u.keys())
        marks = ",".join("?" * len(u))
        con.execute(f"INSERT INTO battle_units ({cols}) VALUES ({marks})",
                    tuple(u.values()))
    con.execute("DELETE FROM battle_log WHERE battle_id = ? AND id > ?",
                (bid, snap["log_watermark"]))
    con.execute("DELETE FROM battle_snapshots WHERE battle_id = ? AND turn > ?",
                (bid, turn))
    con.execute("UPDATE battles SET turn = ?, phase = 'player', "
                "status = 'active', pending_unit = '', pending_x = NULL, "
                "pending_y = NULL WHERE id = ?", (turn, bid))
    con.commit()
    return turn


def set_pending(con: sqlite3.Connection, bid: int, unit: str = "",
                tile: Optional[tuple] = None) -> None:
    """Stage (or clear) an uncommitted destination for a unit."""
    con.execute("UPDATE battles SET pending_unit = ?, pending_x = ?, "
                "pending_y = ? WHERE id = ?",
                (unit, tile[0] if tile else None, tile[1] if tile else None,
                 bid))
    con.commit()


def pending(con: sqlite3.Connection, bid: int):
    """(unit, (x, y)) if a move is staged, else (None, None)."""
    r = battle_row(con, bid)
    if r is None or not r["pending_unit"] or r["pending_x"] is None:
        return None, None
    return r["pending_unit"], (r["pending_x"], r["pending_y"])


def advance_turn(con: sqlite3.Connection, bid: int) -> None:
    con.execute("UPDATE battles SET turn = turn + 1, phase = 'player', "
                "pending_unit = '', pending_x = NULL, pending_y = NULL "
                "WHERE id = ?", (bid,))
    con.execute("UPDATE battle_units SET moved = 0 WHERE battle_id = ?", (bid,))
    con.commit()
    snapshot_turn(con, bid)


def finish_battle(con: sqlite3.Connection, bid: int, status: str) -> None:
    con.execute("UPDATE battles SET status = ? WHERE id = ?", (status, bid))
    con.commit()


# ---------------------------------------------------------------------- undo
# The four tables the map editor can change. Order matters on restore only in
# that they are independent -- none references another.
SNAPSHOT_TABLES = ("map_tiles", "map_objects", "enemies", "chapter_players")

# How many edits back you can go. Each entry is a full copy of the chapter's
# map, so this trades disk for the ability to undo a fill you did ten clicks
# ago. Twenty is generous for a 25x25 map and still small.
UNDO_DEPTH = 20


def _dump_table(con: sqlite3.Connection, table: str, cid: int) -> str:
    rows = con.execute(f"SELECT * FROM {table} WHERE chapter_id = ?",
                       (cid,)).fetchall()
    return json.dumps([dict(r) for r in rows])


def snapshot_map(con: sqlite3.Connection, cid: int, label: str = "edit") -> int:
    """Record the chapter's map as it is now, before an edit changes it."""
    con.execute(
        "INSERT INTO map_snapshots (chapter_id, label, tiles, objects, "
        "enemies, players) VALUES (?,?,?,?,?,?)",
        (cid, label, *[_dump_table(con, t, cid) for t in SNAPSHOT_TABLES]))
    # Trim the tail rather than letting the stack grow without bound.
    con.execute(
        "DELETE FROM map_snapshots WHERE chapter_id = ? AND id NOT IN ("
        "SELECT id FROM map_snapshots WHERE chapter_id = ? "
        "ORDER BY id DESC LIMIT ?)", (cid, cid, UNDO_DEPTH))
    con.commit()
    return con.execute("SELECT last_insert_rowid()").fetchone()[0]


def undo_depth(con: sqlite3.Connection, cid: int) -> int:
    return con.execute("SELECT COUNT(*) c FROM map_snapshots WHERE chapter_id = ?",
                       (cid,)).fetchone()["c"]


def next_undo_label(con: sqlite3.Connection, cid: int) -> Optional[str]:
    """What the Undo button would actually undo, so it can say so."""
    r = con.execute("SELECT label FROM map_snapshots WHERE chapter_id = ? "
                    "ORDER BY id DESC LIMIT 1", (cid,)).fetchone()
    return r["label"] if r else None


def undo_map(con: sqlite3.Connection, cid: int) -> Optional[str]:
    """Restore the newest snapshot and drop it. Returns its label, or None.

    Deliberately not a redo stack: the restore itself is not snapshotted, so
    undo walks strictly backwards. A redo would need a second stack and a rule
    for what a fresh edit does to it, and nobody asked for that yet.
    """
    r = con.execute("SELECT * FROM map_snapshots WHERE chapter_id = ? "
                    "ORDER BY id DESC LIMIT 1", (cid,)).fetchone()
    if r is None:
        return None
    for table, column in zip(SNAPSHOT_TABLES,
                             ("tiles", "objects", "enemies", "players")):
        con.execute(f"DELETE FROM {table} WHERE chapter_id = ?", (cid,))
        for row in json.loads(r[column]):
            cols = ",".join(row.keys())
            marks = ",".join("?" * len(row))
            con.execute(f"INSERT INTO {table} ({cols}) VALUES ({marks})",
                        tuple(row.values()))
    con.execute("DELETE FROM map_snapshots WHERE id = ?", (r["id"],))
    con.commit()
    return r["label"]


# ------------------------------------------------------------------- terrain
# Mid-tone by design. The grid background is a near-black danger ramp, so a
# dark terrain colour vanishes into it and a saturated one competes with the
# threat reading it sits on top of. These are all roughly the same lightness,
# picked to stay apart from each other and from the ramp.
TERRAIN_RAMP = [
    "#b08d5e",   # tan
    "#8f6fc0",   # purple
    "#b5705a",   # clay
    "#7d9c5a",   # moss
    "#4fa3a0",   # teal
    "#c2a24a",   # gold
    "#c07898",   # rose
    "#6f7fc0",   # indigo
    "#98914f",   # olive
    "#5aa6c9",   # cyan
]

# What the hand-written CSS used to say, moved into data so a terrain you
# invent is drawn by the same mechanism as a builtin.
BUILTIN_TERRAIN_STYLE = {
    "plain":    (None, "solid"),
    "road":     ("#6b7488", "solid"),
    "forest":   ("#5f8a63", "solid"),
    "thicket":  ("#4d7a55", "solid"),
    "mountain": ("#8a7a5e", "solid"),
    "fort":     ("#79b0dc", "solid"),
    "pillar":   ("#9aa4b6", "solid"),
    "wall":     ("#5b6272", "hatched"),
    "water":    ("#3d82b8", "hatched"),
}

TERRAIN_PATTERNS = ("solid", "striped", "hatched")


# A first guess at what a name probably looks like, so the common indoor
# terrains land somewhere sensible before anyone opens the colour picker.
# Purely a convenience -- the picker overrides it and nothing depends on it.
TERRAIN_NAME_HINTS = {
    "floor": "#b08d5e", "tile": "#b08d5e", "stone": "#b08d5e",
    "barrier": "#8f6fc0", "magic": "#8f6fc0", "seal": "#8f6fc0",
    "stairs": "#c2a24a", "steps": "#c2a24a", "ladder": "#c2a24a",
    "rubble": "#b5705a", "ruins": "#b5705a", "debris": "#b5705a",
    "grass": "#7d9c5a", "hedge": "#7d9c5a",
    "ice": "#5aa6c9", "snow": "#5aa6c9", "bridge": "#6f7fc0",
    "sand": "#c2a24a", "lava": "#b5705a",
}


def auto_terrain_color(name: str, taken: Sequence[str] = ()) -> str:
    """Pick a ramp colour for a new terrain, avoiding ones already in use.

    Deterministic in the name so the same terrain keeps its colour across
    databases, but it steps past collisions so two custom terrains are never
    the same shade while a free one remains.
    """
    taken = {c.lower() for c in taken if c}
    for word in re.split(r"[^a-z0-9]+", name.lower()):
        hint = TERRAIN_NAME_HINTS.get(word)
        if hint and hint.lower() not in taken:
            return hint
    start = sum(ord(ch) for ch in name) % len(TERRAIN_RAMP)
    for i in range(len(TERRAIN_RAMP)):
        candidate = TERRAIN_RAMP[(start + i) % len(TERRAIN_RAMP)]
        if candidate.lower() not in taken:
            return candidate
    return TERRAIN_RAMP[start]
# threat.DEFAULT_TERRAIN stays the single source of truth for the builtins, so
# the palette cannot drift from what the library falls back to when there is no
# database at all. Imported lazily: db.py has no business dragging the combat
# resolver in at module load.
def ensure_builtin_terrain(con: sqlite3.Connection) -> None:
    """Seed the nine sketch terrains. INSERT OR IGNORE -- never clobbers edits."""
    from .threat import ARMORED, DEFAULT_TERRAIN, FOOT, MOUNTED
    for i, (name, t) in enumerate(DEFAULT_TERRAIN.items()):
        color, pattern = BUILTIN_TERRAIN_STYLE.get(name, (None, "solid"))
        con.execute(
            "INSERT OR IGNORE INTO terrain_types (name, def_bonus, avo_bonus, "
            "heal_pct, hazard_dmg, move_cost_foot, move_cost_mounted, "
            "move_cost_armored, builtin, sort_order, color, pattern) "
            "VALUES (?,?,?,?,?,?,?,?,1,?,?,?)",
            (name, t.def_bonus, t.avo_bonus, t.heal_pct, t.hazard_damage,
             t.cost_for(FOOT), t.cost_for(MOUNTED), t.cost_for(ARMORED), i,
             color, pattern))
    # Databases created before the colour columns existed have the rows but no
    # style; fill those in without touching anything the user has set.
    for name, (color, pattern) in BUILTIN_TERRAIN_STYLE.items():
        if color:
            con.execute("UPDATE terrain_types SET color = ?, pattern = ? "
                        "WHERE name = ? AND builtin = 1 AND color IS NULL",
                        (color, pattern, name))
    backfill_terrain_colors(con)


def backfill_terrain_colors(con: sqlite3.Connection) -> List[str]:
    """Give a colour to any terrain that has none, and say which it touched.

    Terrains added before the colour columns arrived would otherwise render as
    nothing at all -- the generated stylesheet skips rows with a null colour,
    so a tile you painted looks identical to bare ground. Runs on every open.
    """
    # `plain` is the absence of terrain and deliberately has no marker, so it
    # stays colourless rather than generating a rule that can never match.
    colorless = {n for n, (c, _) in BUILTIN_TERRAIN_STYLE.items() if c is None}
    done: List[str] = []
    for r in con.execute("SELECT name FROM terrain_types WHERE color IS NULL "
                         "ORDER BY builtin DESC, sort_order, name").fetchall():
        if r["name"] in colorless:
            continue
        taken = [x["color"] for x in
                 con.execute("SELECT color FROM terrain_types "
                             "WHERE color IS NOT NULL")]
        con.execute("UPDATE terrain_types SET color = ? WHERE name = ?",
                    (auto_terrain_color(r["name"], taken), r["name"]))
        done.append(r["name"])
    return done


def terrain_styles(con: sqlite3.Connection) -> List[Dict[str, str]]:
    """Rows the grid needs to generate its stylesheet."""
    return [{"name": r["name"], "color": r["color"],
             "pattern": r["pattern"] or "solid",
             "impassable": (r["move_cost_foot"] or 1) >= 99}
            for r in con.execute(
                "SELECT name, color, pattern, move_cost_foot FROM terrain_types "
                "WHERE color IS NOT NULL")]


def load_terrain(con: sqlite3.Connection) -> Dict[str, "object"]:
    """The full brush palette: builtins plus anything the user added."""
    from .threat import ARMORED, FOOT, MOUNTED, Terrain
    out: Dict[str, Terrain] = {}
    for r in con.execute("SELECT * FROM terrain_types "
                         "ORDER BY builtin DESC, sort_order, name"):
        out[r["name"]] = Terrain(
            name=r["name"],
            costs={FOOT: r["move_cost_foot"],
                   MOUNTED: r["move_cost_mounted"],
                   ARMORED: r["move_cost_armored"]},
            def_bonus=r["def_bonus"], avo_bonus=r["avo_bonus"],
            heal_pct=r["heal_pct"], hazard_damage=r["hazard_dmg"])
    return out


def add_terrain(con: sqlite3.Connection, name: str, *, def_bonus: int = 0,
                avo_bonus: int = 0, heal_pct: int = 0, hazard_dmg: int = 0,
                cost_foot: int = 1, cost_mounted: int = 1,
                cost_armored: int = 1, color: Optional[str] = None,
                pattern: str = "solid") -> str:
    """Add or update a user terrain. Returns the stored name.

    Builtins are not editable through here: silently rewriting `forest` under
    someone who has painted with it would change what their maps mean.
    """
    # Slugified because the name is emitted as a CSS class on every grid cell,
    # so "Stone Floor" has to survive as a single valid class token.
    name = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    if not name:
        raise ValueError("terrain needs a name")
    row = con.execute("SELECT builtin, color FROM terrain_types WHERE name = ?",
                      (name,)).fetchone()
    if row is not None and row["builtin"]:
        raise ValueError(f"{name!r} is a builtin terrain")
    if not color:
        # Keep the colour it already had on an edit; only invent one for a
        # genuinely new terrain, so editing Def does not reshuffle the map.
        color = row["color"] if row is not None and row["color"] else \
            auto_terrain_color(name, [r["color"] for r in con.execute(
                "SELECT color FROM terrain_types WHERE color IS NOT NULL")])
    if pattern not in TERRAIN_PATTERNS:
        pattern = "solid"
    con.execute(
        "INSERT INTO terrain_types (name, def_bonus, avo_bonus, heal_pct, "
        "hazard_dmg, move_cost_foot, move_cost_mounted, move_cost_armored, "
        "builtin, sort_order, color, pattern) VALUES (?,?,?,?,?,?,?,?,0,500,?,?) "
        "ON CONFLICT(name) DO UPDATE SET def_bonus=excluded.def_bonus, "
        "avo_bonus=excluded.avo_bonus, heal_pct=excluded.heal_pct, "
        "hazard_dmg=excluded.hazard_dmg, "
        "move_cost_foot=excluded.move_cost_foot, "
        "move_cost_mounted=excluded.move_cost_mounted, "
        "move_cost_armored=excluded.move_cost_armored, "
        "color=excluded.color, pattern=excluded.pattern",
        (name, def_bonus, avo_bonus, heal_pct, hazard_dmg,
         cost_foot, cost_mounted, cost_armored, color, pattern))
    con.commit()
    return name


def delete_terrain(con: sqlite3.Connection, name: str) -> bool:
    """Drop a user terrain. Tiles already painted with it keep their numbers."""
    cur = con.execute("DELETE FROM terrain_types WHERE name = ? AND builtin = 0",
                      (name,))
    con.commit()
    return cur.rowcount > 0


# ------------------------------------------------------------------- ruleset
def active_run(con: sqlite3.Connection) -> sqlite3.Row:
    """The run currently being played, created on first use.

    Exactly one run is active at a time and the header switches it. Runs are
    real rows rather than separate database files, because the whole point of
    keeping several is that they can be *compared* -- a character at level 12
    in your second attempt is evidence about level 12 in your third, and that
    only works if they live in one place.
    """
    r = con.execute("SELECT * FROM runs WHERE active = 1 "
                    "ORDER BY id DESC LIMIT 1").fetchone()
    if r is None:
        r = con.execute("SELECT * FROM runs ORDER BY id LIMIT 1").fetchone()
        if r is None:
            con.execute("INSERT INTO runs (name, active) VALUES ('run 1', 1)")
            con.commit()
            return active_run(con)
        con.execute("UPDATE runs SET active = 1 WHERE id = ?", (r["id"],))
        con.commit()
    return con.execute("SELECT * FROM runs WHERE active = 1 "
                       "ORDER BY id DESC LIMIT 1").fetchone()


def list_runs(con: sqlite3.Connection) -> List[sqlite3.Row]:
    return con.execute("SELECT * FROM runs ORDER BY id").fetchall()


def new_run(con: sqlite3.Connection, name: str,
            like: Optional[sqlite3.Row] = None) -> int:
    """Start a fresh playthrough, inheriting the current ruleset by default."""
    like = like or active_run(con)
    con.execute("UPDATE runs SET active = 0")
    cur = con.execute(
        "INSERT INTO runs (name, difficulty, mode, dlc_owned, active) "
        "VALUES (?,?,?,?,1)",
        (name.strip() or f"run {len(list_runs(con)) + 1}",
         like["difficulty"], like["mode"], like["dlc_owned"]))
    con.commit()
    return cur.lastrowid


def switch_run(con: sqlite3.Connection, run_id: int) -> bool:
    if con.execute("SELECT 1 FROM runs WHERE id = ?", (run_id,)).fetchone() is None:
        return False
    con.execute("UPDATE runs SET active = 0")
    con.execute("UPDATE runs SET active = 1 WHERE id = ?", (run_id,))
    con.commit()
    return True


# ----------------------------------------------------------------- roster
def list_characters(con: sqlite3.Connection) -> List[sqlite3.Row]:
    return con.execute("SELECT * FROM characters ORDER BY sort_order, name"
                       ).fetchall()


def backfill_roster(con: sqlite3.Connection) -> List[str]:
    """Seed characters and snapshots from units already placed on chapters.

    Anyone who entered chapters before the roster existed would otherwise face
    an empty dropdown and no history, despite having done all the typing. The
    unit rows are the evidence -- this just reads it. Runs on every open and
    is a no-op once everyone is known.
    """
    added: List[str] = []
    known = {c["name"] for c in list_characters(con)}
    rows = con.execute(
        "SELECT p.*, c.number AS chapter_num FROM chapter_players p "
        "JOIN chapters c ON c.id = p.chapter_id ORDER BY p.id").fetchall()
    for r in rows:
        if r["name"] in known:
            continue
        upsert_character(con, r["name"], class_name=r["class_name"] or "",
                         join_chapter=str(r["chapter_num"] or ""),
                         join_level=r["level"],
                         movement_type=r["movement_type"] or "foot",
                         mov=r["mov"] or 5)
        known.add(r["name"])
        added.append(r["name"])
    # Snapshots too, but only for characters with no history at all -- a
    # partial history is the user's, and re-deriving over it would
    # double-count. The set is computed ONCE up front: a character placed in
    # three chapters must contribute three stat lines, and checking row by row
    # would record the first and skip the rest.
    already = {r["character"] for r in
               con.execute("SELECT DISTINCT character FROM unit_snapshots")}
    for r in rows:
        if r["name"] in already:
            continue
        record_snapshot(
            con, r["name"], r["level"] or 1,
            {k: r[k] for k in STAT_KEYS},
            chapter_num=str(r["chapter_num"] or ""),
            class_name=r["class_name"] or "",
            weapon_name=r["weapon_name"] or "", skills=r["skills"] or "[]")
    return added


def upsert_character(con: sqlite3.Connection, name: str, *,
                     class_name: str = "", join_chapter: str = "",
                     join_level: Optional[int] = None,
                     movement_type: str = "foot", mov: int = 5,
                     notes: str = "") -> str:
    """Add or update a character. Names are the identity across every run."""
    name = " ".join(name.split()).strip()
    if not name:
        raise ValueError("a character needs a name")
    con.execute(
        "INSERT INTO characters (name, class_name, join_chapter, join_level, "
        "movement_type, mov, notes) VALUES (?,?,?,?,?,?,?) "
        "ON CONFLICT(name) DO UPDATE SET class_name=excluded.class_name, "
        "join_chapter=excluded.join_chapter, join_level=excluded.join_level, "
        "movement_type=excluded.movement_type, mov=excluded.mov, "
        "notes=excluded.notes",
        (name, class_name, join_chapter, join_level, movement_type, mov, notes))
    con.commit()
    return name


def delete_character(con: sqlite3.Connection, name: str) -> bool:
    """Drop a character. Snapshots survive -- they are evidence, not config."""
    cur = con.execute("DELETE FROM characters WHERE name = ?", (name,))
    con.commit()
    return cur.rowcount > 0


# --------------------------------------------------------------- snapshots
STAT_KEYS = ("hp", "str", "mag", "skl", "spd", "lck", "def", "res")


def record_snapshot(con: sqlite3.Connection, character: str, level: int,
                    stats: Dict[str, int], *, run_id: Optional[int] = None,
                    chapter_num: str = "", class_name: str = "",
                    weapon_name: str = "", skills: str = "[]") -> int:
    """Bank what a character looked like at a level. This is the dataset.

    Recorded every time you place a unit, which means the averaging gets
    better purely as a side effect of playing -- no separate bookkeeping step
    to forget.
    """
    if run_id is None:
        run_id = active_run(con)["id"]
    cur = con.execute(
        "INSERT INTO unit_snapshots (run_id, character, chapter_num, level, "
        "class_name, hp, str, mag, skl, spd, lck, def, res, weapon_name, "
        "skills) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (run_id, character, chapter_num, level, class_name,
         *[stats.get(k) for k in STAT_KEYS], weapon_name, skills))
    con.commit()
    return cur.lastrowid


@dataclass
class StatEstimate:
    """Averaged stats for a character at a level, and how sure we are."""
    character: str
    level: int
    stats: Dict[str, int]
    samples: int
    levels_used: List[int]
    exact: bool          # True when the samples are at the level asked for

    def note(self) -> str:
        if not self.samples:
            return "no history for this character yet"
        span = ("level " + str(self.level)) if self.exact else \
            "levels " + "/".join(str(x) for x in self.levels_used)
        return (f"averaged from {self.samples} recorded "
                f"{'entry' if self.samples == 1 else 'entries'} at {span}")


def estimate_stats(con: sqlite3.Connection, character: str, level: int,
                   window: int = 1) -> StatEstimate:
    """Average a character's recorded stats at `level`, widening if need be.

    Exact-level rows win outright when any exist: they are the same question
    being asked. Only when there are none does it widen to level +/- window,
    which trades a little accuracy for having an answer at all. Averaging a
    level 5 and a level 7 to guess level 6 is a real approximation and the
    caller is told so via `exact`.
    """
    def rows_for(lo, hi):
        return con.execute(
            "SELECT * FROM unit_snapshots WHERE character = ? "
            "AND level BETWEEN ? AND ?", (character, lo, hi)).fetchall()

    rows = rows_for(level, level)
    exact = bool(rows)
    if not rows and window:
        rows = rows_for(level - window, level + window)
    if not rows:
        return StatEstimate(character, level, {}, 0, [], False)

    stats: Dict[str, int] = {}
    for key in STAT_KEYS:
        vals = [r[key] for r in rows if r[key] is not None]
        if vals:
            # Round half DOWN, not to even. An average of 20.5 Speed becomes
            # 20, because this tool exists to avoid overstating what a unit
            # survives -- and Python's default banker's rounding would give
            # 20 here but 22 for 21.5, which is worse than either rule.
            stats[key] = math.ceil(sum(vals) / len(vals) - 0.5)
    return StatEstimate(character, level, stats, len(rows),
                        sorted({r["level"] for r in rows}), exact)


def load_ruleset(con: sqlite3.Connection) -> Ruleset:
    r = active_run(con)
    return Ruleset(difficulty=r["difficulty"], mode=r["mode"],
                   dlc_owned=bool(r["dlc_owned"]))


def save_ruleset(con: sqlite3.Connection, ruleset: Ruleset) -> None:
    con.execute("UPDATE runs SET difficulty = ?, mode = ?, dlc_owned = ? "
                "WHERE id = ?",
                (ruleset.difficulty, ruleset.mode, int(ruleset.dlc_owned),
                 active_run(con)["id"]))
    con.commit()


def roll_enemy_skills(con: sqlite3.Connection, enemy_ids: List[int],
                      seed: Optional[int] = None,
                      skills_each: Optional[int] = None,
                      ruleset: Optional[Ruleset] = None) -> Dict[int, List[str]]:
    """Model a soft reset: every enemy redraws from the Lunatic+ pool.

    Each enemy and boss receives TWO skills from the pool. A given map is
    therefore not one scenario but a distribution over skill assignments, and
    "reset until the Vantage+ enemy isn\'t at the chokepoint" is a real
    strategy. Bump reroll_id in enemy_skill_rolls to store each attempt.

    Outside Lunatic+ there is no draw at all, so every enemy comes back with
    an empty list -- their skills are fixed and belong on the enemy row, not
    redrawn per reset. Pass `ruleset` to get that behaviour; `skills_each`
    overrides it when you want to force a draw regardless.
    """
    if skills_each is None:
        skills_each = ruleset.skills_drawn_per_enemy if ruleset else 2
    if skills_each <= 0:
        return {eid: [] for eid in enemy_ids}
    rng = random.Random(seed)
    pool = lunatic_plus_pool(con)
    return {eid: rng.sample(pool, k=min(skills_each, len(pool)))
            for eid in enemy_ids}


def combatant_from_run_unit(con: sqlite3.Connection, run_id: int,
                            name: str) -> Combatant:
    r = con.execute(
        "SELECT u.*, c.crit_bonus, c.is_mounted, c.is_flying, c.is_armored, "
        "       c.is_dragon, c.is_beast "
        "FROM run_units u JOIN classes c ON c.id = u.class_id "
        "WHERE u.run_id = ? AND u.name = ?", (run_id, name)).fetchone()
    if r is None:
        # The JOIN also fails when `classes` is empty, which it currently is --
        # seed.sql has no class rows because the class base/growth tables are
        # not sourced yet. Say so rather than blaming the unit name.
        if not con.execute("SELECT 1 FROM classes LIMIT 1").fetchone():
            raise KeyError(
                "the `classes` table is empty, so no run unit can be loaded; "
                "see README > Map data. The editor path (chapter_players / "
                "enemies) does not need it.")
        raise KeyError(f"{name!r} not in run {run_id}")
    tags = {t for t, k in (("mounted", "is_mounted"), ("flying", "is_flying"),
                           ("armored", "is_armored"), ("dragon", "is_dragon"),
                           ("beast", "is_beast")) if r[k]}
    weapon = Weapon()
    if r["equipped"]:
        w = con.execute("SELECT name FROM weapons WHERE id = ?",
                        (r["equipped"],)).fetchone()
        weapon = load_weapon(con, w["name"])
    return Combatant(
        name=r["name"], hp_max=r["hp"],
        hp=r["cur_hp"] if r["cur_hp"] is not None else r["hp"],
        str_=r["str"], mag=r["mag"], skl=r["skl"], spd=r["spd"], lck=r["lck"],
        def_=r["def"], res=r["res"], weapon=weapon,
        skills=frozenset(json.loads(r["skills"] or "[]")),
        ranks=json.loads(r["weapon_ranks"] or "{}"),
        tags=frozenset(tags), level=r["level"],
        internal_level=r["internal_level"] or r["level"],
    )
