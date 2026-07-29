"""SQLite persistence. The resolver never imports this; it is one-way."""
from __future__ import annotations

import json
import os
import random
import sqlite3
from typing import Dict, List, Optional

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
    con.commit()
    return con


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


# ------------------------------------------------------------------- ruleset
def active_run(con: sqlite3.Connection) -> sqlite3.Row:
    """The single run row, created on first use.

    One run per database is the whole model: a playthrough is a file, and a
    second attempt at the game is a second `FE13_DB`. That keeps position
    history from pooling across runs played under different rules, which would
    be silently wrong -- a Lunatic reset and a Lunatic+ reset are not the same
    position even with identical units on identical tiles.
    """
    r = con.execute("SELECT * FROM runs ORDER BY id LIMIT 1").fetchone()
    if r is None:
        con.execute("INSERT INTO runs (name) VALUES ('run 1')")
        con.commit()
        r = con.execute("SELECT * FROM runs ORDER BY id LIMIT 1").fetchone()
    return r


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
