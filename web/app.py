"""Level editor and analysis workbench.

    uv run python web/app.py      # then open http://127.0.0.1:5000

Everything on screen is a thin view over feaw/*. The server holds no analysis
logic of its own; it loads a chapter out of SQLite, hands it to threat/ai/
team/targets, and renders the answer. If a number looks wrong, it is wrong in
the library, not here.
"""
from __future__ import annotations

import copy
import json
import os
import random
import sys

from flask import Flask, g, redirect, render_template, request, url_for

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from feaw import ai, analysis as fanalysis, db, position, targets  # noqa: E402
from feaw import battle as fbattle, pairup, team, threat  # noqa: E402
from feaw.entities import (DIFFICULTIES, MODES, Combatant, Config,  # noqa: E402
                           Pair, Ruleset, Weapon)
from feaw.threat import DEFAULT_TERRAIN, EnemyOnMap, Grid, MapObject  # noqa: E402

DEFAULT_DB = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "fe13.db")


def db_path() -> str:
    """Where the database lives, resolved per call rather than at import.

    This used to be a module constant read once, which meant the first thing
    to import web.app froze the path for the whole process -- fine for the
    server, quietly wrong for anything running several databases in one
    interpreter (every test module thought it had its own; they shared one).
    """
    return os.environ.get("FE13_DB", DEFAULT_DB)


DB_PATH = db_path()          # convenience for the __main__ banner


def build_id() -> str:
    """A short marker for which code this server is actually running.

    Read once at import, deliberately: it identifies the process, and a
    process does not pick up new code without a restart. "I don't see the
    button you just added" has almost always meant a server started before
    the change, and there was no way to tell from the screen.
    """
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    try:
        head = open(os.path.join(root, ".git", "HEAD")).read().strip()
        if head.startswith("ref:"):
            ref = head.split(None, 1)[1]
            head = open(os.path.join(root, ".git", *ref.split("/"))).read().strip()
        return head[:7]
    except OSError:
        # No git checkout (a copied folder, a zip). Fall back to something
        # that still changes when the code does.
        try:
            return f"m{int(os.path.getmtime(os.path.abspath(__file__)))%100000:05d}"
        except OSError:
            return "unknown"


BUILD = build_id()

app = Flask(__name__)

OBJECT_KINDS = ["village", "chest", "door", "destructible", "seize", "escape",
                "shop", "armory", "boss_throne"]
MOVEMENT_TYPES = ["foot", "mounted", "flying", "armored"]
AI_MODES = ["aggressive", "stationary", "guard", "trigger"]


# ------------------------------------------------------------------ plumbing
def con():
    if "con" not in g:
        # Every statement in schema.sql is CREATE TABLE IF NOT EXISTS, so
        # re-applying it on open is safe -- it never touches existing rows.
        # It does NOT migrate: a column added to schema.sql later will not
        # appear in a database created before it, because IF NOT EXISTS skips
        # the whole table. Adding a column means an explicit ALTER, or
        # rebuilding the file. There is no schema versioning yet.
        path = db_path()
        g.con = db.init_db(path, seed=not os.path.exists(path))
    return g.con


@app.teardown_appcontext
def _close(_exc):
    c = g.pop("con", None)
    if c is not None:
        c.close()


def cfg() -> Config:
    return db.load_config(con())


def ruleset() -> Ruleset:
    return db.load_ruleset(con())


def terrain_types():
    """The brush palette, builtins first. Never empty -- init_db seeds it."""
    return db.load_terrain(con())


def weapon_named(name: str) -> Weapon:
    if not name:
        return Weapon()
    try:
        return db.load_weapon(con(), name)
    except KeyError:
        return Weapon(name, "sword", 5, 90, 0)


def weapon_names():
    return [r[0] for r in con().execute(
        "SELECT name FROM weapons ORDER BY wtype, mt")]


def chapters():
    return con().execute(
        "SELECT id, number, name, width, height, deploy_slots "
        "FROM chapters ORDER BY id").fetchall()


def chapter_row(cid):
    return con().execute("SELECT * FROM chapters WHERE id = ?", (cid,)).fetchone()


# ------------------------------------------------------------- chapter load
def load_grid(cid) -> Grid:
    ch = chapter_row(cid)
    grid = Grid.blank(ch["width"] or 15, ch["height"] or 10)
    for r in con().execute("SELECT * FROM map_tiles WHERE chapter_id = ?", (cid,)):
        # Rebuild from the row's own numbers, captured at paint time -- not
        # from the palette. Editing or deleting a terrain type must not
        # silently change what an already-painted map means.
        grid.tiles[(r["x"], r["y"])] = threat.Terrain(
            name=r["terrain"],
            costs={threat.FOOT: r["move_cost_foot"],
                   threat.MOUNTED: r["move_cost_mounted"],
                   threat.ARMORED: r["move_cost_armored"]},
            def_bonus=r["def_bonus"], avo_bonus=r["avo_bonus"],
            heal_pct=r["heal_pct"], hazard_damage=r["hazard_dmg"])
    for r in con().execute("SELECT * FROM map_objects WHERE chapter_id = ?", (cid,)):
        grid.objects[(r["x"], r["y"])] = MapObject(
            kind=r["kind"], pos=(r["x"], r["y"]), label=r["label"] or "",
            reward=r["reward"] or "", turns_until_lost=r["turns_until_lost"],
            requires=r["requires"] or "",
            blocks_movement=bool(r["blocks_movement"]))
    return grid


def _combatant(r, weapon_col="weapon_name") -> Combatant:
    return Combatant(
        name=r["label"] if "label" in r.keys() and r["label"] else r["name"],
        hp_max=r["hp"] or 20, hp=r["hp"] or 20,
        str_=r["str"] or 0, mag=r["mag"] or 0, skl=r["skl"] or 0,
        spd=r["spd"] or 0, lck=r["lck"] or 0, def_=r["def"] or 0,
        res=r["res"] or 0, weapon=weapon_named(r[weapon_col] or ""),
        skills=frozenset(json.loads(r["skills"] or "[]")),
        ranks={"sword": "A", "lance": "A", "axe": "A", "bow": "A", "tome": "A"},
        level=r["level"] or 1, class_name=r["class_name"] or "")


def load_enemies(cid):
    out = []
    for r in con().execute(
            "SELECT e.*, e.label AS name, w.name AS weapon_name "
            "FROM enemies e LEFT JOIN weapons w ON w.id = e.weapon_id "
            "WHERE e.chapter_id = ? ORDER BY e.id", (cid,)):
        out.append(EnemyOnMap(Pair(_combatant(r)), pos=(r["x"], r["y"]),
                              mov=r["mov"] or 5,
                              movement_type=r["movement_type"] or "foot",
                              ai=r["ai"] or "aggressive",
                              label=r["label"] or f"E{r['id']}"))
    return out


def load_players(cid):
    """Deployed units, with Pair Up applied where a partner is set.

    The partner is a character name, resolved against the other units placed
    on this chapter. A paired unit is ONE body on the map: the lead occupies
    the tile and the partner rides along, which is why the partner is dropped
    from the deployed list rather than drawn beside them.
    """
    rows = list(con().execute(
        "SELECT * FROM chapter_players WHERE chapter_id = ? ORDER BY id", (cid,)))
    by_name = {r["name"]: r for r in rows}
    # An equipped inventory item wins over the map editor's weapon field. The
    # editor sets what they deploy with; the inventory is what they are
    # actually holding this run, and that is the more specific fact.
    equipped = {r["name"]: db.equipped_weapon(con(), r["name"]) for r in rows}
    riding = {r["partner"] for r in rows
              if r["partner"] and r["partner"] in by_name}
    out = []
    for r in rows:
        if r["name"] in riding:
            continue                       # carried by someone else
        lead = _combatant(r)
        if equipped.get(r["name"]):
            lead.weapon = weapon_named(equipped[r["name"]])
        partner_row = by_name.get(r["partner"] or "")
        if partner_row is not None and partner_row["name"] != r["name"]:
            support = _combatant(partner_row)
            if equipped.get(partner_row["name"]):
                support.weapon = weapon_named(equipped[partner_row["name"]])
            level = r["support_level"] or "none"
            pair = Pair(pairup.apply_pair_up(lead, support, level),
                        support=support, level=level)
        else:
            pair = Pair(lead)
        out.append(ai.UnitOnMap(pair, pos=(r["x"], r["y"]), name=r["name"]))
    return out


# ------------------------------------------------------------------- render
def short_labels(names):
    """Two-character map glyphs that are unique among the units actually here.

    A flat name[:2] collides -- Chrom and Cherche are both CH, as are Sully
    and Sumia, Ricken and Ricken's... the game is full of them. So the second
    character is only the second LETTER when that happens to be unique;
    otherwise it steps to the first character that tells the pair apart:
    Chrom -> CR, Cherche -> CE. Computed per map, so a chapter with only
    Chrom on it still shows CH.
    """
    out = {}
    for name in names:
        clean = (name or "?").strip() or "?"
        first, rest = clean[0].upper(), clean[1:]
        candidate = (first + (rest[:1] or "")).upper()
        if candidate in out.values():
            # Walk `rest` for a character no existing glyph has taken.
            for ch in rest[1:]:
                trial = (first + ch).upper()
                if trial not in out.values():
                    candidate = trial
                    break
            else:
                # Every letter taken; fall back to a numbered suffix rather
                # than silently drawing two units with the same glyph.
                for digit in "23456789":
                    trial = first + digit
                    if trial not in out.values():
                        candidate = trial
                        break
        out[name] = candidate
    return out


def cell_data(cid):
    """Everything the grid template needs, per tile."""
    grid = load_grid(cid)
    enemies = load_enemies(cid)
    players = load_players(cid)
    danger = threat.danger_map(enemies, grid)
    epos = {e.pos: e for e in enemies}
    ppos = {p.pos: p for p in players}
    # Glyphs are disambiguated across both sides at once: a Barbarian labelled
    # "Ch" and Chrom on the same map would otherwise read identically.
    glyphs = short_labels([p.name for p in players] + [e.label for e in enemies])
    rows = []
    for y in range(grid.height):
        row = []
        for x in range(grid.width):
            t = (x, y)
            terr = grid.terrain(t)
            obj = grid.objects.get(t)
            row.append({
                "x": x, "y": y, "terrain": terr.name,
                "threat": len(danger.get(t, ())),
                "object": obj, "enemy": epos.get(t), "player": ppos.get(t),
                "impassable": terr.cost_for("foot") >= threat.IMPASSABLE,
                "glyph": glyphs.get(ppos[t].name) if t in ppos else
                         glyphs.get(epos[t].label) if t in epos else None,
            })
        rows.append(row)
    return grid, enemies, players, rows


def grid_fragment(cid, tool=None, survival=None, oob=True):
    """The grid, plus an out-of-band refresh of the undo button.

    The undo control belongs in the brush bar, not inside #grid -- but it has
    to restate itself after every edit. htmx's hx-swap-oob does that without
    moving it. `oob=False` for the first render, where the markup is already
    in the page and a second copy would appear inside the map.
    """
    grid, enemies, players, rows = cell_data(cid)
    return render_template("_grid.html", cid=cid, rows=rows, tool=tool,
                           survival=survival or {}, oob=oob,
                           undo_depth=db.undo_depth(con(), cid),
                           undo_label=db.next_undo_label(con(), cid),
                           max_threat=max((c["threat"] for r in rows for c in r),
                                          default=0))


# -------------------------------------------------------------------- routes
@app.route("/")
def index():
    chs = chapters()
    # ?new=1 reaches the create form even when chapters already exist. It used
    # to render only when there were none, so the first chapter you made was
    # also the last one you could make.
    if not chs or request.args.get("new"):
        return render_template("index.html", chapters=chs, chapter=None)
    return redirect(url_for("editor", cid=chs[0]["id"]))


@app.route("/chapter", methods=["POST"])
def create_chapter():
    f = request.form
    cur = con().execute(
        "INSERT INTO chapters (number, name, kind, deploy_slots, width, height, "
        "objective, turn_limit) VALUES (?,?,?,?,?,?,?,?)",
        (f.get("number", "?"), f.get("name", "Untitled"),
         f.get("kind", "main"), int(f.get("deploy_slots") or 12),
         int(f.get("width") or 15), int(f.get("height") or 10),
         f.get("objective", "rout"), None))
    con().commit()
    return redirect(url_for("editor", cid=cur.lastrowid))


def page_context(cid, section):
    """Chrome every routed section shares: chapter list, run, ruleset, nav."""
    return dict(chapters=chapters(), chapter=chapter_row(cid), cid=cid,
                rules=ruleset(), difficulties=DIFFICULTIES, modes=MODES,
                runs=db.list_runs(con()), run=db.active_run(con()),
                build=BUILD, section=section)


@app.route("/run/new", methods=["POST"])
def run_new():
    db.new_run(con(), request.form.get("name", ""))
    return redirect(request.referrer or url_for("index"))


@app.route("/run/switch", methods=["POST"])
def run_switch():
    db.switch_run(con(), int(request.form.get("run_id") or 0))
    return redirect(request.referrer or url_for("index"))


# --------------------------------------------------------------- the roster
@app.route("/chapter/<int:cid>/character", methods=["POST"])
def add_character(cid):
    f = request.form
    try:
        db.upsert_character(
            con(), f.get("c_name", ""), class_name=f.get("c_class", ""),
            join_chapter=f.get("c_join", ""),
            join_level=int(f["c_level"]) if f.get("c_level") else None,
            movement_type=f.get("c_movement", "foot"),
            mov=int(f.get("c_mov") or 5), notes=f.get("c_notes", ""))
    except ValueError:
        pass
    return redirect(url_for("editor", cid=cid))


@app.route("/chapter/<int:cid>/character/delete", methods=["POST"])
def remove_character(cid):
    db.delete_character(con(), request.form.get("name", ""))
    return redirect(url_for("editor", cid=cid))


# -------------------------------------------------------- items and convoy
@app.route("/chapter/<int:cid>/item", methods=["POST"])
def add_item(cid):
    f = request.form
    try:
        db.add_item(con(), f.get("i_name", ""), kind=f.get("i_kind", "other"),
                    uses=int(f["i_uses"]) if f.get("i_uses") else None,
                    heal=int(f.get("i_heal") or 0),
                    price=int(f["i_price"]) if f.get("i_price") else None,
                    notes=f.get("i_notes", ""))
    except ValueError:
        pass
    return redirect(url_for("editor", cid=cid))


@app.route("/chapter/<int:cid>/item/delete", methods=["POST"])
def remove_item(cid):
    db.delete_item(con(), request.form.get("name", ""))
    return redirect(url_for("editor", cid=cid))


def packs_fragment(cid, message=""):
    """Everyone's inventory plus the convoy, as one swappable panel."""
    owners = [p.name for p in load_players(cid)]
    # A rider still has a pack -- being carried does not empty your bag.
    owners += [r["name"] for r in con().execute(
        "SELECT name FROM chapter_players WHERE chapter_id = ?", (cid,))
        if r["name"] not in owners]
    return render_template(
        "_packs.html", cid=cid, message=message,
        slots=db.inventory_slots(con()),
        packs=[(o, db.inventory(con(), o)) for o in owners],
        convoy=db.inventory(con(), db.CONVOY),
        items=db.list_items(con()), owners=owners)


@app.route("/chapter/<int:cid>/packs", methods=["GET", "POST"])
def packs(cid):
    return packs_fragment(cid)


@app.route("/chapter/<int:cid>/packs/give", methods=["POST"])
def packs_give(cid):
    """Pull an item into a pack from the catalog -- shopping, or a chest."""
    owner = request.form.get("owner", "")
    item = request.form.get("item", "")
    if db.give_item(con(), owner, item) is None:
        return packs_fragment(cid, f"{owner}'s pack is full "
                                   f"({db.inventory_slots(con())} slots).")
    return packs_fragment(cid, f"{item} → {owner or 'convoy'}")


@app.route("/chapter/<int:cid>/packs/move", methods=["POST"])
def packs_move(cid):
    """Trade, in both directions, including to and from the convoy."""
    to = request.form.get("to", "")
    if not db.move_item(con(), int(request.form["inv_id"]), to):
        return packs_fragment(cid, f"{to}'s pack is full — nothing moved.")
    return packs_fragment(cid, f"traded to {to or 'the convoy'}")


@app.route("/chapter/<int:cid>/packs/equip", methods=["POST"])
def packs_equip(cid):
    db.equip_item(con(), int(request.form["inv_id"]))
    return packs_fragment(cid, "equipped")


@app.route("/chapter/<int:cid>/packs/drop", methods=["POST"])
def packs_drop(cid):
    db.drop_item(con(), int(request.form["inv_id"]))
    return packs_fragment(cid, "discarded")


@app.route("/chapter/<int:cid>/prefill", methods=["POST"])
def prefill(cid):
    """Stat fields for a character at a level, averaged from your own runs.

    The fallback chain is deliberately visible rather than silent: exact level
    if you have it, level +/- 1 if you do not, and an honest blank with a note
    if this character has never been recorded. A guessed stat line that looks
    authoritative is worse than an empty form.
    """
    name = request.form.get("p_name", "")
    level = int(request.form.get("p_level") or 1)
    est = db.estimate_stats(con(), name, level) if name else \
        db.estimate_stats(con(), "", level)
    char = con().execute("SELECT * FROM characters WHERE name = ?",
                         (name,)).fetchone()
    return render_template("_statfields.html", est=est, char=char,
                           weapons=weapon_names(),
                           unit_skills=db.fixed_skill_pool(con()),
                           movement_types=MOVEMENT_TYPES,
                           characters=db.list_characters(con()),
                           players=load_players(cid), name=name, level=level)


def _first_character():
    rows = db.list_characters(con())
    return rows[0]["name"] if rows else ""


@app.route("/chapter/<int:cid>")
def editor(cid):
    """The map. Placing things happens here; reading happens on other pages."""
    rules = ruleset()
    palette = terrain_types()
    builtin = {r["name"] for r in
               con().execute("SELECT name FROM terrain_types WHERE builtin = 1")}
    return render_template(
        "map.html", **page_context(cid, "map"),
        terrains=palette, builtin_terrains=builtin,
        terrain_styles=db.terrain_styles(con()),
        patterns=db.TERRAIN_PATTERNS, ramp=db.TERRAIN_RAMP,
        impassable=threat.IMPASSABLE, object_kinds=OBJECT_KINDS,
        movement_types=MOVEMENT_TYPES, ai_modes=AI_MODES,
        enemy_skills=db.enemy_skill_pool(con(), rules),
        unit_skills=db.fixed_skill_pool(con()),
        characters=db.list_characters(con()),
        items=db.list_items(con()), item_kinds=db.ITEM_KINDS,
        snapshot_counts={r["character"]: r["n"] for r in con().execute(
            "SELECT character, COUNT(*) n FROM unit_snapshots GROUP BY character")},
        est=db.estimate_stats(con(), _first_character(), 1), char=None,
        name=_first_character(), level=1,
        weapons=weapon_names(), weapon_rows=db.list_weapons(con()),
        weapon_types=db.WEAPON_TYPES, weapon_ranks=db.WEAPON_RANKS,
        effective_tags=db.EFFECTIVE_TAGS,
        players=load_players(cid), enemies=load_enemies(cid),
        undo_depth=db.undo_depth(con(), cid),
        undo_label=db.next_undo_label(con(), cid),
        grid_html=grid_fragment(cid, oob=False))


@app.route("/chapter/<int:cid>/terrain", methods=["POST"])
def add_terrain(cid):
    """Add a brush. 'Floor' with 0/0/0 and cost 1 is the indoor-map case."""
    f = request.form
    try:
        cost = threat.IMPASSABLE if f.get("t_impassable") else \
            max(1, int(f.get("t_cost") or 1))
        db.add_terrain(
            con(), f.get("t_name", ""),
            def_bonus=int(f.get("t_def") or 0),
            avo_bonus=int(f.get("t_avo") or 0),
            heal_pct=int(f.get("t_heal") or 0),
            cost_foot=cost,
            cost_mounted=threat.IMPASSABLE if f.get("t_no_mounted") else cost,
            cost_armored=threat.IMPASSABLE if f.get("t_no_armored") else cost,
            color=(f.get("t_color") or "").strip() or None,
            pattern=f.get("t_pattern", "solid"))
    except ValueError:
        pass          # a blank or builtin name is a no-op, not a 500
    return redirect(url_for("editor", cid=cid))


@app.route("/chapter/<int:cid>/terrain/delete", methods=["POST"])
def remove_terrain(cid):
    db.delete_terrain(con(), request.form.get("name", ""))
    return redirect(url_for("editor", cid=cid))


@app.route("/chapter/<int:cid>/weapon", methods=["POST"])
def add_weapon(cid):
    """Enter a weapon the starter list doesn't ship -- Chrom's Rapier, staves."""
    f = request.form
    try:
        db.add_weapon(
            con(), f.get("w_name", ""), wtype=f.get("w_type", "sword"),
            rank=f.get("w_rank", "E"), mt=int(f.get("w_mt") or 0),
            hit=int(f.get("w_hit") or 0), crit=int(f.get("w_crit") or 0),
            min_range=int(f.get("w_min") or 1),
            max_range=int(f.get("w_max") or 1),
            is_magic=bool(f.get("w_magic")), is_brave=bool(f.get("w_brave")),
            effective=request.form.getlist("w_effective"))
    except ValueError:
        pass
    return redirect(url_for("editor", cid=cid))


@app.route("/chapter/<int:cid>/weapon/delete", methods=["POST"])
def remove_weapon(cid):
    db.delete_weapon(con(), request.form.get("name", ""))
    return redirect(url_for("editor", cid=cid))


@app.route("/chapter/<int:cid>/delete", methods=["POST"])
def delete_chapter(cid):
    """Drop a chapter and everything painted on it. Not undoable."""
    c = con()
    for table in ("map_tiles", "map_objects", "enemies", "chapter_players",
                  "map_snapshots"):
        c.execute(f"DELETE FROM {table} WHERE chapter_id = ?", (cid,))
    c.execute("DELETE FROM chapters WHERE id = ?", (cid,))
    c.commit()
    return redirect(url_for("index"))


@app.route("/run", methods=["POST"])
def set_run():
    """Change the ruleset. It is a property of the playthrough, not a chapter."""
    f = request.form
    db.save_ruleset(con(), Ruleset(
        difficulty=f.get("difficulty") if f.get("difficulty") in DIFFICULTIES
        else "lunatic+",
        mode=f.get("mode") if f.get("mode") in MODES else "classic",
        dlc_owned=bool(f.get("dlc_owned"))))
    return redirect(url_for("editor", cid=int(f["cid"])))


@app.route("/chapter/<int:cid>/paint", methods=["POST"])
def paint(cid):
    f = request.form
    x, y = int(f["x"]), int(f["y"])
    tool = f.get("tool", "plain")
    kind, _, value = tool.partition(":")
    db.snapshot_map(con(), cid, f"{kind or 'paint'} at {x},{y}")

    if kind == "terrain":
        con().execute("DELETE FROM map_tiles WHERE chapter_id=? AND x=? AND y=?",
                      (cid, x, y))
        palette = terrain_types()
        if value != "plain" and value in palette:
            t = palette[value]
            con().execute(
                "INSERT INTO map_tiles (chapter_id,x,y,terrain,def_bonus,"
                "avo_bonus,heal_pct,hazard_dmg,move_cost_foot,"
                "move_cost_mounted,move_cost_armored,impassable) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (cid, x, y, value, t.def_bonus, t.avo_bonus, t.heal_pct,
                 t.hazard_damage, t.cost_for("foot"), t.cost_for("mounted"),
                 t.cost_for("armored"),
                 int(t.cost_for("foot") >= threat.IMPASSABLE)))
    elif kind == "object":
        con().execute("DELETE FROM map_objects WHERE chapter_id=? AND x=? AND y=?",
                      (cid, x, y))
        if value:
            blocks = value in ("door", "destructible")
            con().execute(
                "INSERT INTO map_objects (chapter_id,kind,x,y,label,reward,"
                "turns_until_lost,requires,blocks_movement) VALUES (?,?,?,?,?,?,?,?,?)",
                (cid, value, x, y, f.get("obj_label", ""), f.get("obj_reward", ""),
                 int(f["obj_turns"]) if f.get("obj_turns") else None,
                 f.get("obj_requires", ""), int(blocks)))
    elif kind == "erase":
        for table in ("map_tiles", "map_objects", "enemies", "chapter_players"):
            con().execute(
                f"DELETE FROM {table} WHERE chapter_id=? AND x=? AND y=?",
                (cid, x, y))
    elif kind == "enemy":
        con().execute("DELETE FROM enemies WHERE chapter_id=? AND x=? AND y=?",
                      (cid, x, y))
        skills = request.form.getlist("e_skills")
        wid = con().execute("SELECT id FROM weapons WHERE name=?",
                            (f.get("e_weapon"),)).fetchone()
        con().execute(
            "INSERT INTO enemies (chapter_id,label,class_name,level,hp,str,mag,"
            "skl,spd,lck,def,res,weapon_id,x,y,mov,movement_type,ai,skills) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (cid, f.get("e_label") or "Foe", f.get("e_class", ""),
             int(f.get("e_level") or 1), int(f.get("e_hp") or 25),
             int(f.get("e_str") or 10), int(f.get("e_mag") or 0),
             int(f.get("e_skl") or 5), int(f.get("e_spd") or 5),
             int(f.get("e_lck") or 1), int(f.get("e_def") or 5),
             int(f.get("e_res") or 0), wid["id"] if wid else None, x, y,
             int(f.get("e_mov") or 5), f.get("e_movement", "foot"),
             f.get("e_ai", "aggressive"), json.dumps(skills)))
    elif kind == "player":
        # Delete by NAME as well as by tile, so placing Chrom somewhere else
        # moves him instead of producing a second Chrom. There is only one of
        # each character, and repositioning was the only way to try a
        # formation -- which quietly doubled your roster every time.
        con().execute(
            "DELETE FROM chapter_players WHERE chapter_id=? "
            "AND (name=? OR (x=? AND y=?))",
            (cid, f.get("p_name") or "Unit", x, y))
        name = f.get("p_name") or "Unit"
        stats = {"hp": int(f.get("p_hp") or 20), "str": int(f.get("p_str") or 8),
                 "mag": int(f.get("p_mag") or 0), "skl": int(f.get("p_skl") or 6),
                 "spd": int(f.get("p_spd") or 7), "lck": int(f.get("p_lck") or 5),
                 "def": int(f.get("p_def") or 6), "res": int(f.get("p_res") or 2)}
        level = int(f.get("p_level") or 1)
        skills = json.dumps(request.form.getlist("p_skills"))
        partner = f.get("p_partner", "")
        con().execute(
            "INSERT INTO chapter_players (chapter_id,name,class_name,level,hp,"
            "str,mag,skl,spd,lck,def,res,weapon_name,mov,movement_type,"
            "partner,support_level,x,y,skills) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (cid, name, f.get("p_class", ""), level, stats["hp"], stats["str"],
             stats["mag"], stats["skl"], stats["spd"], stats["lck"],
             stats["def"], stats["res"], f.get("p_weapon", ""),
             int(f.get("p_mov") or 5), f.get("p_movement", "foot"),
             partner, f.get("p_support", "none"), x, y, skills))
        # Placing a unit IS the observation. Recording it here means the
        # averaging improves purely as a side effect of playing, with no
        # separate bookkeeping step to forget.
        db.record_snapshot(con(), name, level, stats,
                           chapter_num=str(chapter_row(cid)["number"]),
                           class_name=f.get("p_class", ""),
                           weapon_name=f.get("p_weapon", ""), skills=skills)
        if name not in {c["name"] for c in db.list_characters(con())}:
            db.upsert_character(con(), name, class_name=f.get("p_class", ""),
                                join_chapter=str(chapter_row(cid)["number"]),
                                join_level=level,
                                movement_type=f.get("p_movement", "foot"),
                                mov=int(f.get("p_mov") or 5))
    con().commit()
    return grid_fragment(cid, tool=tool)


@app.route("/chapter/<int:cid>/fill", methods=["POST"])
def fill_map(cid):
    """Flood the whole grid with one terrain. Painting 625 tiles by hand is
    not data entry, it is an endurance test -- lay the base down, then paint
    the exceptions over it."""
    ch = chapter_row(cid)
    tool = request.form.get("tool", "")
    kind, _, value = tool.partition(":")
    palette = terrain_types()
    if kind != "terrain" or value not in palette:
        return grid_fragment(cid, tool=tool)

    c = con()
    db.snapshot_map(c, cid, f"fill with {value}")
    c.execute("DELETE FROM map_tiles WHERE chapter_id = ?", (cid,))
    if value != "plain":
        # `plain` is the absence of a row, so filling with it is just the
        # delete above -- which doubles as "clear all terrain".
        t = palette[value]
        blocked = int(t.cost_for("foot") >= threat.IMPASSABLE)
        c.executemany(
            "INSERT INTO map_tiles (chapter_id,x,y,terrain,def_bonus,avo_bonus,"
            "heal_pct,hazard_dmg,move_cost_foot,move_cost_mounted,"
            "move_cost_armored,impassable) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            [(cid, x, y, value, t.def_bonus, t.avo_bonus, t.heal_pct,
              t.hazard_damage, t.cost_for("foot"), t.cost_for("mounted"),
              t.cost_for("armored"), blocked)
             for y in range(ch["height"] or 10) for x in range(ch["width"] or 15)])
    c.commit()
    return grid_fragment(cid, tool=tool)


# ---------------------------------------------------------------- playing it
def battle_state(cid, bid):
    """Live units for a battle, as the library's own map objects.

    Stats and skills come from the chapter setup; position and current HP come
    from the battle. That split is the point: editing a unit's Speed in the
    map editor should affect the fight you are in, but moving it should not
    rewrite the chapter.
    """
    # Solo forms of every setup unit, so a rider can be reconstituted as its
    # own body when a pair separates. load_players() folds partners away, and
    # during a battle the pairing is battle state rather than setup.
    solo = {}
    for r in con().execute("SELECT * FROM chapter_players WHERE chapter_id = ?",
                           (cid,)):
        lead = _combatant(r)
        eq = db.equipped_weapon(con(), r["name"])
        if eq:
            lead.weapon = weapon_named(eq)
        solo[r["name"]] = ai.UnitOnMap(Pair(lead), pos=(r["x"], r["y"]),
                                       name=r["name"])
    setup_enemies = {e.label: e for e in load_enemies(cid)}

    state = fbattle.BattleState()
    row = db.battle_row(con(), bid)
    state.turn, state.phase = row["turn"], row["phase"]

    units = db.battle_units(con(), bid)
    hp_of = {(u["side"], u["name"]): u["cur_hp"] for u in units}
    for u in units:
        if u["side"] == "player":
            if u["riding"]:
                continue                  # off the board, inside someone
            src = solo.get(u["name"])
            if src is None:
                continue                  # deleted from the setup mid-battle
            live = copy.deepcopy(src)
            live.pos = (u["x"], u["y"])
            live.pair.lead.hp = u["cur_hp"] if u["alive"] else 0
            partner = solo.get(u["partner"] or "")
            if partner is not None and u["partner"] != u["name"]:
                support = copy.deepcopy(partner.pair.lead)
                support.hp = hp_of.get(("player", u["partner"]), support.hp)
                level = u["support_lv"] or "none"
                boosted = pairup.apply_pair_up(live.pair.lead, support, level)
                boosted.hp = live.pair.lead.hp
                live.pair = Pair(boosted, support=support, level=level)
            if u["moved"]:
                state.moved.add(u["name"])
            state.players.append(live)
        else:
            src = setup_enemies.get(u["name"])
            if src is None:
                continue
            live = copy.deepcopy(src)
            live.pos = (u["x"], u["y"])
            live.pair.lead.hp = u["cur_hp"] if u["alive"] else 0
            state.enemies.append(live)
    return state


def persist_state(bid, state):
    c = con()
    for side, units in (("player", state.players), ("enemy", state.enemies)):
        for u in units:
            name = getattr(u, "name", None) or u.label
            db.save_unit_state(c, bid, side, name, x=u.pos[0], y=u.pos[1],
                               cur_hp=u.pair.lead.hp, alive=u.pair.lead.alive,
                               moved=(name in state.moved) if side == "player"
                               else None)
    c.commit()


def battle_policy():
    rules = ruleset()
    return ai.AIPolicy(kill_check_ignores_luna_plus=rules.lunatic_plus)


def play_fragment(cid, bid, selected=None, message=""):
    state = battle_state(cid, bid)
    grid = load_grid(cid)
    row = db.battle_row(con(), bid)

    moves, targets = {}, []
    me = next((p for p in state.living_players() if p.name == selected), None)
    staged_unit, staged_tile = db.pending(con(), bid)
    # Where the unit WOULD be. Everything it could do -- what it can hit, who
    # it can pair with, who it can trade with -- is judged from there, while
    # reachability stays measured from where it actually stands so a second
    # click re-plans instead of leapfrogging.
    here = staged_tile if (me is not None and staged_unit == me.name) else \
        (me.pos if me is not None else None)

    if me is not None and me.name not in state.moved:
        mov, mtype = _movement(cid, me.name)
        moves = fbattle.legal_moves(me, grid, state.living_players(),
                                    state.living_enemies(), mov=mov,
                                    movement_type=mtype)

    neighbours, pack, paired = [], [], None
    if me is not None:
        targets = [state.living_enemies()[i].label for i in
                   fbattle.attackable_from(here, me.pair.lead.weapon,
                                           state.living_enemies(), grid)]
        neighbours = [p.name for p in state.living_players()
                      if p is not me and fbattle.adjacent(here, p.pos)
                      and p.pair.support is None]
        pack = db.inventory(con(), me.name)
        paired = me.pair.support.name if me.pair.support else None

    # The outlook answers "if I end my phase like this", so it has to use the
    # STAGED position -- seeing the danger of a tile before committing to it
    # is the entire reason for staging the move in the first place.
    look = state
    if me is not None and staged_tile and staged_unit == me.name:
        look = copy.copy(state)
        look.players = [copy.deepcopy(p) for p in state.players]
        for p in look.players:
            if p.name == me.name:
                p.pos = staged_tile
                fbattle.apply_terrain(p.pair, staged_tile, grid)
    outlook = fbattle.forecast_phase(look, grid, cfg(), battle_policy(),
                                     trials=400, seed=row["seed"])
    return render_template(
        "_play.html", cid=cid, bid=bid, state=state, row=row,
        rows=play_cells(cid, state, grid, moves, selected,
                        staged=(staged_unit, staged_tile)),
        selected=selected, moves=moves, targets=targets, outlook=outlook,
        staged_tile=staged_tile if staged_unit == selected else None,
        rewindable=db.rewindable_turns(con(), bid),
        neighbours=neighbours, pack=pack, paired=paired,
        convoy=db.inventory(con(), db.CONVOY),
        log=db.battle_log(con(), bid, limit=40), message=message,
        outcome=state.outcome())


def play_cells(cid, state, grid, moves, selected, staged=(None, None)):
    """Grid cells for the battle board -- live positions, not the setup."""
    danger = threat.danger_map(state.living_enemies(), grid)
    epos = {e.pos: e for e in state.living_enemies()}
    ppos = {p.pos: p for p in state.living_players()}
    staged_unit, staged_tile = staged
    glyphs = short_labels([p.name for p in state.players]
                          + [e.label for e in state.enemies])
    rows = []
    for y in range(grid.height):
        row = []
        for x in range(grid.width):
            t = (x, y)
            terr = grid.terrain(t)
            unit = ppos.get(t)
            foe = epos.get(t)
            row.append({
                "x": x, "y": y, "terrain": terr.name,
                "threat": len(danger.get(t, ())),
                "player": unit, "enemy": foe,
                "glyph": glyphs.get(unit.name) if unit else
                         glyphs.get(foe.label) if foe else None,
                "hp": (unit or foe).pair.lead.hp if (unit or foe) else None,
                "hp_max": (unit or foe).pair.lead.hp_max if (unit or foe) else None,
                "moved": bool(unit and unit.name in state.moved),
                "selected": bool(unit and unit.name == selected),
                "reach": t in moves,
                # Where the selected unit would end up, drawn as a ghost so
                # the real position stays visible until the move is committed.
                "ghost": staged_unit if t == staged_tile and staged_tile else None,
                "origin": bool(unit and staged_unit == unit.name and staged_tile),
                "impassable": terr.cost_for("foot") >= threat.IMPASSABLE,
            })
        rows.append(row)
    return rows


@app.route("/chapter/<int:cid>/play")
def play(cid):
    row = db.active_battle(con(), cid)
    return render_template("play.html", **page_context(cid, "play"),
                           bid=row["id"] if row else None,
                           play_html=play_fragment(cid, row["id"]) if row else "")


@app.route("/chapter/<int:cid>/play/start", methods=["POST"])
def play_start(cid):
    if not load_players(cid):
        return play_fragment_or_empty(cid, "Place at least one player unit on "
                                           "the map before starting a battle.")
    bid = db.start_battle(con(), cid, seed=int(request.form.get("seed") or 1))
    return play_fragment(cid, bid, message="Battle started. Turn 1, your phase.")


def play_fragment_or_empty(cid, message):
    row = db.active_battle(con(), cid)
    if row is None:
        return render_template("_play.html", cid=cid, bid=None, message=message,
                               state=None)
    return play_fragment(cid, row["id"], message=message)


@app.route("/chapter/<int:cid>/play/select", methods=["POST"])
def play_select(cid):
    bid = int(request.form["bid"])
    unit = request.form.get("unit")
    staged, _ = db.pending(con(), bid)
    if staged and staged != unit:
        db.set_pending(con(), bid)      # picking someone else abandons it
    return play_fragment(cid, bid, selected=unit)


def _movement(cid, name):
    r = con().execute("SELECT mov, movement_type FROM chapter_players "
                      "WHERE chapter_id=? AND name=?", (cid, name)).fetchone()
    return ((r["mov"] if r else 5) or 5,
            (r["movement_type"] if r else "foot") or "foot")


def already_acted(state, name):
    """Has this unit spent its turn?

    Every action that costs a turn has to ask. Pair and Separate did not, and
    that is what let a pair walk the board: pair (spends the rider), separate
    (puts them down a tile over), pair again -- forever, on turn one.
    """
    return name in state.moved


def commit_move(cid, bid, state, name):
    """Apply the staged destination, if this unit has one. Returns an event.

    Called by every action that spends a turn. Movement is only written to the
    board here, which is what lets you wander a unit around looking at options
    without the log filling up with tiles you rejected.
    """
    staged, tile = db.pending(con(), bid)
    if staged != name or tile is None:
        return None
    me = next((p for p in state.living_players() if p.name == name), None)
    if me is None or me.pos == tile:
        db.set_pending(con(), bid)
        return None
    ev = fbattle.move_unit(me, tile, load_grid(cid), state.turn)
    db.set_pending(con(), bid)
    return ev


@app.route("/chapter/<int:cid>/play/move", methods=["POST"])
def play_move(cid):
    """Stage a destination. Does NOT spend the turn and does NOT log.

    Reachability is always measured from where the unit actually stands, so
    clicking a second tile re-plans from the start rather than letting it
    leapfrog its Mov across the map one hop at a time.
    """
    bid = int(request.form["bid"])
    name = request.form.get("unit", "")
    tile = (int(request.form["x"]), int(request.form["y"]))
    state = battle_state(cid, bid)
    grid = load_grid(cid)
    me = next((p for p in state.living_players() if p.name == name), None)
    if me is None or name in state.moved:
        return play_fragment(cid, bid, message="That unit has already acted.")

    mov, mtype = _movement(cid, name)
    legal = fbattle.legal_moves(me, grid, state.living_players(),
                                state.living_enemies(), mov=mov,
                                movement_type=mtype)
    if tile not in legal:
        return play_fragment(cid, bid, selected=name,
                             message="Out of range for this unit.")
    db.set_pending(con(), bid, name, tile)
    return play_fragment(cid, bid, selected=name)


@app.route("/chapter/<int:cid>/play/rewind", methods=["POST"])
def play_rewind(cid):
    """Put the board back to the start of a turn you have already played.

    Distinct from restarting the battle, which throws away every turn. This is
    the move a planner actually wants: take the turn, watch the enemy phase,
    dislike it, take the turn again.
    """
    bid = int(request.form["bid"])
    want = request.form.get("turn")
    turn = db.restart_turn(con(), bid, int(want) if want else None)
    if turn is None:
        return play_fragment(cid, bid,
                             message="No saved state for that turn.")
    return play_fragment(cid, bid,
                         message=f"Rewound to the start of turn {turn}. "
                                 f"Everything after it is undone.")


@app.route("/chapter/<int:cid>/play/cancel", methods=["POST"])
def play_cancel(cid):
    bid = int(request.form["bid"])
    db.set_pending(con(), bid)
    return play_fragment(cid, bid, selected=request.form.get("unit") or None,
                         message="Move cancelled.")


@app.route("/chapter/<int:cid>/play/attack", methods=["POST"])
def play_attack(cid):
    bid = int(request.form["bid"])
    name = request.form.get("unit", "")
    target = request.form.get("target", "")
    state = battle_state(cid, bid)
    grid = load_grid(cid)
    row = db.battle_row(con(), bid)
    me = next((p for p in state.living_players() if p.name == name), None)
    foe = next((e for e in state.living_enemies() if e.label == target), None)
    if me is None or foe is None:
        return play_fragment(cid, bid, message="Nothing to attack.")
    if already_acted(state, name):
        return play_fragment(cid, bid, selected=name,
                             message=f"{name} has already acted this turn.")

    moved = commit_move(cid, bid, state, name)
    rng_band = max(1, threat.manhattan(me.pos, foe.pos))
    fbattle.apply_terrain(me.pair, me.pos, grid)
    fbattle.apply_terrain(foe.pair, foe.pos, grid)
    # Seeded on the battle, turn and actor so a page refresh cannot reroll a
    # fight you already fought -- but two different attacks still differ.
    rng = random.Random(hash((row["seed"], state.turn, name, target)) & 0xffffffff)
    events = fbattle.resolve_attack(me, foe, cfg(), rng, state.turn,
                                    fbattle.PLAYER, rng_band)
    state.moved.add(name)
    persist_state(bid, state)
    if moved:
        events.insert(0, moved)
    db.log_events(con(), bid, [(fbattle.PLAYER, e.turn, e.actor, e.verb, e.detail)
                               for e in events])
    con().commit()
    _settle(cid, bid, state)
    return play_fragment(cid, bid, message=" · ".join(e.detail for e in events))


@app.route("/chapter/<int:cid>/play/pair", methods=["POST"])
def play_pair(cid):
    """Step into an adjacent ally and ride along.

    The unit taking the action is the one that MOVES, so it is the one that
    disappears -- Chrom walks over to Robin and climbs in; Robin stays on the
    board carrying Chrom. This was backwards: it made the mover the lead and
    the stationary ally the passenger, which is the opposite of what walking
    into someone means, and it spent the wrong unit's turn.
    """
    bid = int(request.form["bid"])
    name, ally_name = request.form.get("unit", ""), request.form.get("ally", "")
    state = battle_state(cid, bid)
    if already_acted(state, name):
        return play_fragment(cid, bid, selected=name,
                             message=f"{name} has already acted this turn.")
    moved = commit_move(cid, bid, state, name)
    me = next((p for p in state.living_players() if p.name == name), None)
    ally = next((p for p in state.living_players() if p.name == ally_name), None)
    grid = load_grid(cid)
    if me is None or ally is None or not fbattle.can_pair(ally, me, grid):
        return play_fragment(cid, bid, selected=name,
                             message="They have to be standing next to each "
                                     "other, and neither already paired.")
    level = request.form.get("level", "none")
    # ally leads, `me` rides.
    ev = fbattle.pair_up(ally, me, level, state.turn)
    c = con()
    # `riding`, not `alive = 0`: a carried unit is off the board and perfectly
    # well, and conflating the two would make a pair look like a casualty.
    c.execute("UPDATE battle_units SET riding = 1, moved = 1 "
              "WHERE battle_id = ? AND side='player' AND name = ?", (bid, name))
    c.execute("UPDATE battle_units SET partner = ?, support_lv = ? "
              "WHERE battle_id = ? AND side='player' AND name = ?",
              (name, level, bid, ally_name))
    state.moved.add(name)
    state.players = [p for p in state.players if p.name != name]
    persist_state(bid, state)
    events = [(fbattle.PLAYER, ev.turn, moved.actor, moved.verb, moved.detail)] \
        if moved else []
    events.append((fbattle.PLAYER, state.turn, name, "pair",
                   f"rides with {ally_name}"))
    db.log_events(c, bid, events)
    c.commit()
    still = ally_name not in state.moved
    return play_fragment(cid, bid, selected=ally_name,
                         message=f"{ally_name} is now carrying {name}. "
                                 + (f"{ally_name} has not acted yet."
                                    if still else
                                    f"{ally_name} had already acted this turn."))


@app.route("/chapter/<int:cid>/play/separate", methods=["POST"])
def play_separate(cid):
    """Split a pair, putting the partner down on a free adjacent tile."""
    bid = int(request.form["bid"])
    name = request.form.get("unit", "")
    state = battle_state(cid, bid)
    grid = load_grid(cid)
    if already_acted(state, name):
        return play_fragment(cid, bid, selected=name,
                             message=f"{name} has already acted this turn.")
    moved = commit_move(cid, bid, state, name)
    me = next((p for p in state.living_players() if p.name == name), None)
    if me is None or me.pair.support is None:
        return play_fragment(cid, bid, message="That unit is not paired.")
    taken = {u.pos for u in state.living_players() + state.living_enemies()}
    free = fbattle.free_tiles_around(me.pos, grid, taken)
    if not free:
        return play_fragment(cid, bid, selected=name,
                             message="Nowhere to put them down — every "
                                     "adjacent tile is blocked.")
    support, ev = fbattle.separate(me, free[0], state.turn)
    c = con()
    c.execute("UPDATE battle_units SET riding = 0, x = ?, y = ?, moved = 1, "
              "cur_hp = ? WHERE battle_id = ? AND side='player' AND name = ?",
              (free[0][0], free[0][1], max(1, support.hp), bid, support.name))
    c.execute("UPDATE battle_units SET partner = '', support_lv = 'none' "
              "WHERE battle_id = ? AND side='player' AND name = ?", (bid, name))
    state.moved.add(name)
    persist_state(bid, state)
    events = [(fbattle.PLAYER, ev.turn, moved.actor, moved.verb, moved.detail)]         if moved else []
    events.append((fbattle.PLAYER, ev.turn, ev.actor, ev.verb, ev.detail))
    db.log_events(con(), bid, events)
    con().commit()
    return play_fragment(cid, bid,
                         message=f"{support.name} steps out at "
                                 f"{free[0][0]},{free[0][1]}.")


@app.route("/chapter/<int:cid>/play/trade", methods=["POST"])
def play_trade(cid):
    """Hand an item to an adjacent ally, or to the convoy from anywhere."""
    bid = int(request.form["bid"])
    name, to = request.form.get("unit", ""), request.form.get("to", "")
    state = battle_state(cid, bid)
    if already_acted(state, name):
        return play_fragment(cid, bid, selected=name,
                             message=f"{name} has already acted this turn.")
    # Trading does not end the turn, but it does happen from wherever the unit
    # is standing -- so the staged move is applied before adjacency is judged.
    moved = commit_move(cid, bid, state, name)
    if moved:
        persist_state(bid, state)
        db.log_events(con(), bid, [(fbattle.PLAYER, moved.turn, moved.actor,
                                    moved.verb, moved.detail)])
        con().commit()
    me = next((p for p in state.living_players() if p.name == name), None)
    if me is None:
        return play_fragment(cid, bid, message="No such unit.")
    if to != db.CONVOY:
        other = next((p for p in state.living_players() if p.name == to), None)
        if other is None or not fbattle.adjacent(me.pos, other.pos):
            return play_fragment(cid, bid, selected=name,
                                 message="Trading with a unit needs them "
                                         "standing next to you.")
    elif not cfg().f("assume.convoy_access_anywhere"):
        return play_fragment(cid, bid, selected=name,
                             message="Convoy access is switched off in config.")
    if not db.move_item(con(), int(request.form["inv_id"]), to):
        return play_fragment(cid, bid, selected=name,
                             message=f"{to or 'The convoy'} has no room.")
    db.log_events(con(), bid, [(fbattle.PLAYER, state.turn, name, "trade",
                                f"to {to or 'convoy'}")])
    con().commit()
    return play_fragment(cid, bid, selected=name,
                         message=f"Traded to {to or 'the convoy'}.")


@app.route("/chapter/<int:cid>/play/use", methods=["POST"])
def play_use(cid):
    """Drink a vulnerary. Heals, spends a use, and ends the unit's turn."""
    bid = int(request.form["bid"])
    name = request.form.get("unit", "")
    state = battle_state(cid, bid)
    if already_acted(state, name):
        return play_fragment(cid, bid, selected=name,
                             message=f"{name} has already acted this turn.")
    moved = commit_move(cid, bid, state, name)
    me = next((p for p in state.living_players() if p.name == name), None)
    row = con().execute(
        "SELECT i.*, t.heal FROM inventories i LEFT JOIN items t "
        "ON t.name = i.item_name WHERE i.id = ?",
        (int(request.form["inv_id"]),)).fetchone()
    if me is None or row is None or not row["heal"]:
        return play_fragment(cid, bid, message="Nothing healing to use.")
    before = me.pair.lead.hp
    me.pair.lead.hp = min(me.pair.lead.hp_max, before + row["heal"])
    healed = me.pair.lead.hp - before
    db.consume_use(con(), row["id"])
    state.moved.add(name)
    persist_state(bid, state)
    events = [(fbattle.PLAYER, state.turn, moved.actor, moved.verb,
               moved.detail)] if moved else []
    events.append((fbattle.PLAYER, state.turn, name, "use",
                   f"{row['item_name']} for {healed}"))
    db.log_events(con(), bid, events)
    con().commit()
    return play_fragment(cid, bid,
                         message=f"{name} recovers {healed} HP.")


@app.route("/chapter/<int:cid>/play/wait", methods=["POST"])
def play_wait(cid):
    bid = int(request.form["bid"])
    name = request.form.get("unit", "")
    state = battle_state(cid, bid)
    if already_acted(state, name):
        return play_fragment(cid, bid, selected=name,
                             message=f"{name} has already acted this turn.")
    events = []
    ev = commit_move(cid, bid, state, name)
    if ev:
        events.append((state.phase, state.turn, ev.actor, ev.verb, ev.detail))
    events.append((state.phase, state.turn, name, "wait", ""))
    state.moved.add(name)
    persist_state(bid, state)
    db.log_events(con(), bid, events)
    con().commit()
    return play_fragment(cid, bid)


@app.route("/chapter/<int:cid>/play/endturn", methods=["POST"])
def play_endturn(cid):
    bid = int(request.form["bid"])
    state = battle_state(cid, bid)
    grid = load_grid(cid)
    row = db.battle_row(con(), bid)
    events = fbattle.play_enemy_phase(
        state.living_enemies(), state.living_players(), grid, cfg(),
        battle_policy(), seed=row["seed"] + state.turn, turn=state.turn)
    persist_state(bid, state)
    db.log_events(con(), bid, [(fbattle.ENEMY, e.turn, e.actor, e.verb, e.detail)
                               for e in events])
    con().commit()
    if not _settle(cid, bid, state):
        db.advance_turn(con(), bid)
    fell = [e.actor for e in events if e.verb == "fell"]
    return play_fragment(cid, bid, message=(
        "Lost " + ", ".join(fell) if fell else "Enemy phase resolved, everyone lived."))


def _settle(cid, bid, state):
    """Close the battle and record the attempt if it is over. True if it is."""
    result = state.outcome()
    if result is None:
        return False
    db.finish_battle(con(), bid, result)
    pos = position.from_map_state(str(chapter_row(cid)["number"]), state.turn,
                                  state.players, state.enemies)
    lost = [p.name for p in state.players if not p.pair.lead.alive]
    position.PositionStore(con()).record(
        pos, "cleared" if result == "cleared" else "unit_lost",
        turns_to_clear=state.turn if result == "cleared" else None,
        unit_lost=", ".join(lost), note="auto-recorded from play")
    return True


@app.route("/chapter/<int:cid>/undo", methods=["POST"])
def undo(cid):
    """Step the map back one edit. Walks strictly backwards -- no redo."""
    db.undo_map(con(), cid)
    return grid_fragment(cid)


@app.route("/chapter/<int:cid>/forecast", methods=["POST"])
def forecast_view(cid):
    """One engagement, player phase: if I attack that, what happens?

    The enemy-phase readout answers "given where I stand, what reaches me".
    It is silent on the question you actually ask on your own turn, and on a
    map whose only enemy is a stationary boss it has nothing to say at all.
    """
    players = load_players(cid)
    enemies = load_enemies(cid)
    if not players or not enemies:
        return render_template("_forecast.html", empty=True)
    c = cfg()
    me = next((p for p in players if p.name == request.form.get("attacker")),
              players[0])
    foe = next((e for e in enemies if e.label == request.form.get("defender")),
               enemies[0])
    rng = int(request.form.get("range") or 1)
    fc = fanalysis.forecast(me.pair, foe.pair, c, attack_range=rng)
    out = fanalysis.montecarlo(me.pair, foe.pair, c,
                              trials=int(request.form.get("trials") or 2000),
                              seed=1)
    # The same fight from the other side, which is what the enemy phase will
    # actually roll if the target survives and can reach you.
    back = fanalysis.forecast(foe.pair, me.pair, c, attack_range=rng)
    return render_template("_forecast.html", empty=False, fc=fc, out=out,
                           back=back, me=me, foe=foe, rng=rng)


@app.route("/chapter/<int:cid>/analysis", methods=["GET", "POST"])
def analysis(cid):
    # GET renders the section page; POST returns the readout fragment htmx
    # swaps into it. Same URL on purpose, so the page you are looking at and
    # the thing that computes it cannot drift apart.
    if request.method == "GET":
        return render_template("analysis.html", **page_context(cid, "analysis"),
                               players=load_players(cid),
                               enemies=load_enemies(cid))
    grid = load_grid(cid)
    enemies = load_enemies(cid)
    players = load_players(cid)
    c = cfg()
    rules = ruleset()
    if not players or not enemies:
        return render_template("_readout.html", empty=True)

    policy = ai.AIPolicy(
        avoid_counters=bool(request.form.get("avoid_counters")),
        damage_metric=request.form.get("damage_metric", "percent"),
        kill_check_ignores_luna_plus=not request.form.get("scouts_luna"),
        reads_pair_up_partner=bool(request.form.get("reads_pairup")))
    trials = int(request.form.get("trials") or 1500)

    plan = ai.plan_enemy_phase(enemies, players, grid, c, policy)
    outcomes = ai.simulate_enemy_phase(enemies, players, grid, c, policy,
                                       trials=trials, seed=1)
    naive = {p.name: len(threat.attackers_of(p.pos, enemies, grid))
             for p in players}

    # Sensitivity: does the answer survive our uncertainty about the AI?
    variants = {
        "counter-averse": ai.AIPolicy(avoid_counters=True),
        "absolute damage": ai.AIPolicy(damage_metric="absolute"),
        "reads pair-up": ai.AIPolicy(reads_pair_up_partner=True),
    }
    # The Luna+ scouting dispute only exists where Luna+ does. Outside
    # Lunatic+ no enemy can draw it, so re-planning under that rule would
    # always agree with the base plan and pad the robustness check with a
    # question this run cannot answer.
    if rules.lunatic_plus:
        variants["scouts with Luna+"] = ai.AIPolicy(
            kill_check_ignores_luna_plus=False)
    base = [a.target_index for a in plan]
    divergent = [name for name, pol in variants.items()
                 if [a.target_index for a in
                     ai.plan_enemy_phase(enemies, players, grid, c, pol)] != base]

    pos = position.from_map_state(str(chapter_row(cid)["number"]),
                                  int(request.form.get("turn") or 1),
                                  players, enemies)
    history = position.PositionStore(con()).stats(pos)

    # Changing difficulty deliberately does not rewrite enemies already placed
    # -- silently editing entered data is worse than leaving it. But skills
    # this run cannot roll are still being resolved in combat, so the numbers
    # above describe a game that is not the one being played. Say so.
    stale = []
    if not rules.lunatic_plus:
        pool = set(db.lunatic_plus_pool(con()))
        stale = sorted({s for e in enemies
                        for s in e.pair.lead.skills if s in pool})

    return render_template(
        "_readout.html", plan=plan, enemies=enemies, players=players,
        outcomes=outcomes, naive=naive, divergent=divergent, position=pos,
        history=history, rules=rules, stale_skills=stale, empty=False)


@app.route("/chapter/<int:cid>/tile", methods=["POST"])
def tile_detail(cid):
    """Survival for the selected unit if it stood on each reachable tile."""
    grid = load_grid(cid)
    enemies = load_enemies(cid)
    players = load_players(cid)
    name = request.form.get("unit")
    me = next((p for p in players if p.name == name), None)
    if me is None:
        return grid_fragment(cid)
    mov = int(request.form.get("mov") or 5)
    ranked = threat.safest_tiles(me.pair, me.pos, mov, enemies, grid, cfg(),
                                 trials=300, seed=1, top=10 ** 4)
    survival = {f"{a.tile[0]},{a.tile[1]}": a.survival for a in ranked}
    return grid_fragment(cid, survival=survival)


@app.route("/chapter/<int:cid>/record", methods=["POST"])
def record(cid):
    grid_players = load_players(cid)
    enemies = load_enemies(cid)
    pos = position.from_map_state(str(chapter_row(cid)["number"]),
                                  int(request.form.get("turn") or 1),
                                  grid_players, enemies)
    store = position.PositionStore(con())
    store.record(pos, request.form.get("outcome", "reset"),
                 turns_to_clear=int(request.form["turns"])
                 if request.form.get("turns") else None,
                 unit_lost=request.form.get("unit_lost", ""),
                 note=request.form.get("note", ""))
    return render_template("_history.html", history=store.stats(pos), position=pos)


@app.route("/chapter/<int:cid>/team", methods=["GET", "POST"])
def team_view(cid):
    if request.method == "GET":
        return render_template("team.html", **page_context(cid, "team"))
    enemies = load_enemies(cid)
    players = load_players(cid)
    if len(players) < 2 or not enemies:
        return render_template("_team.html", empty=True)
    roster = [p.pair.lead for p in players]
    foes = [e.pair for e in enemies[:4]]        # sample the roster, not all of it
    scored = team.rank_pairings(roster, foes, cfg(), trials=200, seed=1)
    slots = int(request.form.get("slots")
                or chapter_row(cid)["deploy_slots"] or 6)
    required = [r for r in request.form.get("required", "").split(",") if r]
    chosen = team.select_deployment(scored, slots=slots, required=required)
    return render_template("_team.html", scored=scored[:15], chosen=chosen,
                           slots=slots, empty=False,
                           summary=team.deployment_summary(chosen, slots))


@app.route("/chapter/<int:cid>/targets", methods=["GET", "POST"])
def targets_view(cid):
    if request.method == "GET":
        return render_template("targets.html", **page_context(cid, "targets"))
    enemies = load_enemies(cid)
    players = load_players(cid)
    if not players or not enemies:
        return render_template("_targets.html", empty=True)
    levels = int(request.form.get("levels") or 3)
    hits = int(request.form.get("hits") or 3)
    growths = json.loads(request.form.get("growths") or "{}") or {
        "hp": 60, "str": 50, "mag": 20, "skl": 50, "spd": 50,
        "lck": 45, "def": 40, "res": 25}
    outlooks = [targets.outlook(p.pair.lead, [e.pair.lead for e in enemies],
                                cfg(), growths, levels, hits) for p in players]
    return render_template("_targets.html", outlooks=outlooks, levels=levels,
                           growths=growths, empty=False)


if __name__ == "__main__":
    print(f"database: {db_path()}")
    app.run(debug=True, port=int(os.environ.get("PORT", 5000)))
