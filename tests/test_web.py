"""End-to-end tests for the editor: create, paint, place, analyse, record."""
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "web"))

_tmp = tempfile.mkdtemp()
_DB = os.path.join(_tmp, "test.db")
os.environ["FE13_DB"] = _DB

import web.app as webapp  # noqa: E402

webapp.app.config["TESTING"] = True

# web.app is a singleton, so every test module in one pytest process shares
# whatever FE13_DB says at request time. Reassert this module's own database
# before each test, or the modules quietly contaminate each other.
import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def _own_database():
    os.environ["FE13_DB"] = _DB
    yield

client = webapp.app.test_client()

ENEMY = {"e_label": "Barb", "e_level": "3", "e_hp": "25", "e_str": "16",
         "e_skl": "6", "e_spd": "6", "e_lck": "1", "e_def": "5", "e_res": "0",
         "e_mov": "4", "e_weapon": "Iron Axe", "e_movement": "foot",
         "e_ai": "aggressive"}
PLAYER = {"p_name": "Chrom", "p_class": "Lord", "p_level": "1", "p_hp": "20",
          "p_str": "7", "p_skl": "6", "p_spd": "7", "p_lck": "6", "p_def": "6",
          "p_res": "1", "p_mov": "5", "p_weapon": "Bronze Sword"}


_seq = iter(range(1, 999))


def make_chapter(name="Test", w=12, h=8):
    # Distinct chapter numbers per test: position identity keys on the
    # chapter *number*, so two chapters both called "2" holding the same
    # units genuinely are the same position and would share history.
    r = client.post("/chapter", data={"number": str(next(_seq)), "name": name,
                                      "width": str(w), "height": str(h),
                                      "deploy_slots": "6", "objective": "rout"})
    assert r.status_code == 302
    return int(r.headers["Location"].rsplit("/", 1)[1])


def paint(cid, x, y, tool, **extra):
    data = {"x": str(x), "y": str(y), "tool": tool}
    data.update(extra)
    r = client.post(f"/chapter/{cid}/paint", data=data)
    assert r.status_code == 200
    return r.get_data(as_text=True)


# ---------------------------------------------------------------- editor
def test_index_lands_on_a_usable_page():
    body = client.get("/", follow_redirects=True).get_data(as_text=True)
    assert "Lunatic+ workbench" in body


def test_create_chapter_and_render_the_grid():
    cid = make_chapter("Grid", w=9, h=6)
    body = client.get(f"/chapter/{cid}").get_data(as_text=True)
    assert body.count('role="gridcell"') == 9 * 6
    assert 'role="row"' in body


def test_painting_terrain_persists_and_shows_in_the_grid():
    cid = make_chapter()
    html = paint(cid, 3, 3, "terrain:forest")
    assert "forest" in html
    row = webapp.app.test_request_context()
    with webapp.app.app_context():
        rows = webapp.con().execute(
            "SELECT terrain, move_cost_mounted FROM map_tiles "
            "WHERE chapter_id=? AND x=3 AND y=3", (cid,)).fetchone()
    assert rows["terrain"] == "forest"
    assert rows["move_cost_mounted"] == 3      # cavalry pay more for woods


def test_repainting_a_tile_replaces_rather_than_stacks():
    cid = make_chapter()
    paint(cid, 2, 2, "terrain:forest")
    paint(cid, 2, 2, "terrain:water")
    with webapp.app.app_context():
        n = webapp.con().execute(
            "SELECT COUNT(*) c FROM map_tiles WHERE chapter_id=? AND x=2 AND y=2",
            (cid,)).fetchone()["c"]
    assert n == 1


def test_erase_clears_every_layer_on_a_tile():
    cid = make_chapter()
    paint(cid, 4, 4, "terrain:fort")
    paint(cid, 4, 4, "object:village", obj_reward="Seed of Trust", obj_turns="4")
    paint(cid, 5, 4, "enemy:", **ENEMY)
    paint(cid, 5, 4, "erase:")
    paint(cid, 4, 4, "erase:")
    with webapp.app.app_context():
        c = webapp.con()
        assert c.execute("SELECT COUNT(*) n FROM map_tiles WHERE chapter_id=?",
                         (cid,)).fetchone()["n"] == 0
        assert c.execute("SELECT COUNT(*) n FROM map_objects WHERE chapter_id=?",
                         (cid,)).fetchone()["n"] == 0
        assert c.execute("SELECT COUNT(*) n FROM enemies WHERE chapter_id=?",
                         (cid,)).fetchone()["n"] == 0


def test_placing_an_object_stores_its_burn_timer_and_gate():
    cid = make_chapter()
    paint(cid, 1, 1, "object:village", obj_reward="Master Seal",
          obj_turns="5", obj_requires="")
    paint(cid, 6, 2, "object:door", obj_requires="door key")
    with webapp.app.app_context():
        c = webapp.con()
        v = c.execute("SELECT * FROM map_objects WHERE kind='village'").fetchone()
        d = c.execute("SELECT * FROM map_objects WHERE kind='door'").fetchone()
    assert v["turns_until_lost"] == 5 and v["reward"] == "Master Seal"
    assert d["blocks_movement"] == 1 and d["requires"] == "door key"


def test_enemy_placement_records_the_lunatic_plus_draw():
    cid = make_chapter()
    from werkzeug.datastructures import MultiDict
    client.post(f"/chapter/{cid}/paint", data=MultiDict(
        [("x", "5"), ("y", "2"), ("tool", "enemy:"),
         *ENEMY.items(), ("e_skills", "Hawkeye"), ("e_skills", "Luna+")]))
    with webapp.app.app_context():
        r = webapp.con().execute("SELECT * FROM enemies WHERE chapter_id=?",
                                 (cid,)).fetchone()
    assert sorted(json.loads(r["skills"])) == ["Hawkeye", "Luna+"]
    assert r["mov"] == 4 and r["ai"] == "aggressive"


def test_placed_units_load_back_as_analysable_objects():
    cid = make_chapter()
    paint(cid, 5, 2, "enemy:", **ENEMY)
    paint(cid, 5, 5, "player:", **PLAYER)
    with webapp.app.app_context():
        enemies = webapp.load_enemies(cid)
        players = webapp.load_players(cid)
        grid = webapp.load_grid(cid)
    assert enemies[0].pair.lead.str_ == 16 and enemies[0].pos == (5, 2)
    assert players[0].name == "Chrom" and players[0].pair.lead.hp == 20
    assert grid.width == 12 and grid.height == 8


# -------------------------------------------------------------- analysis
def test_analysis_reports_survival_and_assignments():
    cid = make_chapter()
    paint(cid, 5, 2, "enemy:", **ENEMY)
    paint(cid, 6, 2, "enemy:", **ENEMY)
    paint(cid, 5, 5, "player:", **PLAYER)
    body = client.post(f"/chapter/{cid}/analysis",
                       data={"turn": "1", "trials": "300"}).get_data(as_text=True)
    assert "Chrom" in body and "survives" in body
    assert "Assignments" in body and "Robustness" in body


def test_analysis_is_honest_about_an_empty_map():
    cid = make_chapter()
    body = client.post(f"/chapter/{cid}/analysis", data={}).get_data(as_text=True)
    assert "Place at least one player unit" in body


def test_tile_survey_paints_survival_bars_onto_the_grid():
    cid = make_chapter()
    paint(cid, 5, 2, "enemy:", **ENEMY)
    paint(cid, 5, 5, "player:", **PLAYER)
    body = client.post(f"/chapter/{cid}/tile",
                       data={"unit": "Chrom", "mov": "3"}).get_data(as_text=True)
    assert 'class="surv' in body and "% survival" in body


def test_threat_counts_appear_as_cell_classes():
    cid = make_chapter()
    paint(cid, 5, 2, "enemy:", **ENEMY)
    body = client.get(f"/chapter/{cid}").get_data(as_text=True)
    assert "cell t1" in body          # tiles the lone enemy can reach


# ------------------------------------------------------------- team/targets
def test_team_builder_ranks_pairings():
    cid = make_chapter()
    paint(cid, 5, 2, "enemy:", **ENEMY)
    paint(cid, 5, 5, "player:", **PLAYER)
    paint(cid, 4, 5, "player:", **{**PLAYER, "p_name": "Frederick",
                                   "p_class": "Great Knight", "p_str": "14",
                                   "p_def": "13", "p_hp": "30"})
    body = client.post(f"/chapter/{cid}/team",
                       data={"slots": "2"}).get_data(as_text=True)
    assert "Chrom" in body and "Frederick" in body and "All pairings" in body


def test_team_builder_needs_two_units():
    cid = make_chapter()
    paint(cid, 5, 5, "player:", **PLAYER)
    body = client.post(f"/chapter/{cid}/team", data={}).get_data(as_text=True)
    assert "two or more player units" in body


def test_stat_targets_show_breakpoints_and_odds():
    cid = make_chapter()
    paint(cid, 5, 2, "enemy:", **{**ENEMY, "e_spd": "14"})
    paint(cid, 5, 5, "player:", **PLAYER)
    body = client.post(f"/chapter/{cid}/targets",
                       data={"levels": "3", "hits": "3"}).get_data(as_text=True)
    assert "not doubled by" in body
    assert any(v in body for v in ("met", "likely", "coin-flip", "unlikely",
                                   "unreachable"))


# ---------------------------------------------------------------- history
def test_recording_attempts_builds_position_history():
    cid = make_chapter()
    paint(cid, 5, 2, "enemy:", **ENEMY)
    paint(cid, 5, 5, "player:", **PLAYER)
    for _ in range(3):
        client.post(f"/chapter/{cid}/record",
                    data={"turn": "1", "outcome": "reset"})
    body = client.post(f"/chapter/{cid}/record",
                       data={"turn": "1", "outcome": "cleared", "turns": "7"}
                       ).get_data(as_text=True)
    assert "4 attempts" in body and "25% cleared" in body


def test_history_is_keyed_to_the_position_not_the_chapter():
    """Moving a unit produces a different key, so history does not leak."""
    cid = make_chapter()
    paint(cid, 5, 2, "enemy:", **ENEMY)
    paint(cid, 5, 5, "player:", **PLAYER)
    client.post(f"/chapter/{cid}/record", data={"turn": "1", "outcome": "cleared"})
    body = client.post(f"/chapter/{cid}/record",
                       data={"turn": "9", "outcome": "reset"}).get_data(as_text=True)
    assert "1 attempts" in body


# --------------------------------------------------------------- terrain
def test_builtin_terrain_palette_is_seeded():
    with webapp.app.app_context():
        palette = webapp.terrain_types()
    assert "plain" in palette and "forest" in palette and "water" in palette
    assert palette["forest"].def_bonus == 1
    assert palette["mountain"].cost_for("mounted") >= 99   # horses can't climb


def test_adding_a_terrain_makes_it_a_brush():
    """The reported case: an indoor Floor tile at 0/0/0."""
    cid = make_chapter()
    r = client.post(f"/chapter/{cid}/terrain",
                    data={"t_name": "Floor", "t_def": "0", "t_avo": "0",
                          "t_heal": "0", "t_cost": "1"})
    assert r.status_code == 302
    body = client.get(f"/chapter/{cid}").get_data(as_text=True)
    assert "terrain:floor" in body
    with webapp.app.app_context():
        t = webapp.terrain_types()["floor"]
    assert (t.def_bonus, t.avo_bonus, t.heal_pct) == (0, 0, 0)
    assert t.cost_for("foot") == 1


def test_a_custom_terrain_can_be_painted_and_reloads_with_its_numbers():
    cid = make_chapter()
    client.post(f"/chapter/{cid}/terrain",
                data={"t_name": "Rubble", "t_def": "2", "t_avo": "15",
                      "t_cost": "3"})
    html = paint(cid, 2, 3, "terrain:rubble")
    assert "rubble" in html and "marked" in html
    with webapp.app.app_context():
        grid = webapp.load_grid(cid)
    t = grid.terrain((2, 3))
    assert t.name == "rubble" and t.def_bonus == 2 and t.avo_bonus == 15
    assert t.cost_for("foot") == 3


def test_terrain_names_are_slugified_so_they_survive_as_css_classes():
    cid = make_chapter()
    client.post(f"/chapter/{cid}/terrain", data={"t_name": "  Stone Floor! "})
    with webapp.app.app_context():
        assert "stone-floor" in webapp.terrain_types()


def test_impassable_and_per_class_blocks_round_trip():
    cid = make_chapter()
    client.post(f"/chapter/{cid}/terrain",
                data={"t_name": "chasm", "t_impassable": "on"})
    client.post(f"/chapter/{cid}/terrain",
                data={"t_name": "stairs", "t_cost": "2", "t_no_mounted": "on"})
    with webapp.app.app_context():
        p = webapp.terrain_types()
    assert p["chasm"].cost_for("foot") >= 99
    assert p["stairs"].cost_for("foot") == 2
    assert p["stairs"].cost_for("mounted") >= 99
    assert p["stairs"].cost_for("armored") == 2


def test_builtin_terrain_cannot_be_overwritten_from_the_editor():
    """Rewriting `forest` would change what already-painted maps mean."""
    cid = make_chapter()
    client.post(f"/chapter/{cid}/terrain",
                data={"t_name": "forest", "t_def": "99", "t_avo": "99"})
    with webapp.app.app_context():
        assert webapp.terrain_types()["forest"].def_bonus == 1


def test_deleting_a_terrain_leaves_painted_tiles_intact():
    """Tiles keep the numbers they were painted with; the brush just goes."""
    cid = make_chapter()
    client.post(f"/chapter/{cid}/terrain",
                data={"t_name": "bog", "t_def": "1", "t_avo": "5", "t_cost": "4"})
    paint(cid, 1, 1, "terrain:bog")
    client.post(f"/chapter/{cid}/terrain/delete", data={"name": "bog"})
    with webapp.app.app_context():
        assert "bog" not in webapp.terrain_types()
        t = webapp.load_grid(cid).terrain((1, 1))
    assert t.name == "bog" and t.cost_for("foot") == 4


def test_custom_terrain_gets_a_mid_tone_colour_without_being_asked():
    """New terrains must not come out near-black against the danger ramp."""
    from feaw import db as feawdb
    cid = make_chapter()
    client.post(f"/chapter/{cid}/terrain", data={"t_name": "scree"})
    with webapp.app.app_context():
        styles = {s["name"]: s for s in feawdb.terrain_styles(webapp.con())}
    color = styles["scree"]["color"]
    assert color and color.startswith("#")
    # Mid-tone: every ramp entry sits well clear of the near-black background.
    r, g, b = (int(color[i:i + 2], 16) for i in (1, 3, 5))
    assert 60 < (r + g + b) / 3 < 210


def test_a_terrain_colour_and_pattern_can_be_set_explicitly():
    """The reported case: a magic barrier is a wall, but purple and striped."""
    from feaw import db as feawdb
    cid = make_chapter()
    client.post(f"/chapter/{cid}/terrain",
                data={"t_name": "barrier", "t_impassable": "on",
                      "t_color": "#8f6fc0", "t_pattern": "striped"})
    with webapp.app.app_context():
        styles = {s["name"]: s for s in feawdb.terrain_styles(webapp.con())}
        palette = webapp.terrain_types()
    assert styles["barrier"]["color"] == "#8f6fc0"
    assert styles["barrier"]["pattern"] == "striped"
    assert styles["barrier"]["impassable"]
    assert palette["barrier"].cost_for("foot") >= 99
    body = client.get(f"/chapter/{cid}").get_data(as_text=True)
    assert "#8f6fc0" in body                 # generated stylesheet carries it


def test_named_terrains_get_a_sensible_colour_hint():
    from feaw import db as feawdb
    assert feawdb.auto_terrain_color("floor") == "#b08d5e"     # tan
    assert feawdb.auto_terrain_color("barrier") == "#8f6fc0"   # purple
    assert feawdb.auto_terrain_color("stairs") == "#c2a24a"    # gold
    # Collisions step to the next free ramp entry rather than repeating.
    assert feawdb.auto_terrain_color("floor", taken=["#b08d5e"]) != "#b08d5e"


def test_terrains_added_before_the_colour_columns_get_backfilled():
    """Otherwise a tile you painted renders identically to bare ground."""
    from feaw import db as feawdb
    cid = make_chapter()
    client.post(f"/chapter/{cid}/terrain", data={"t_name": "altar"})
    with webapp.app.app_context():
        c = webapp.con()
        c.execute("UPDATE terrain_types SET color = NULL WHERE name = 'altar'")
        c.commit()
        assert "altar" not in {s["name"] for s in feawdb.terrain_styles(c)}
        assert feawdb.backfill_terrain_colors(c) == ["altar"]
        styles = {s["name"]: s for s in feawdb.terrain_styles(c)}
        # `plain` has no marker by design and must stay colourless.
        assert "plain" not in styles
    assert styles["altar"]["color"].startswith("#")


def test_editing_a_terrain_keeps_the_colour_it_already_had():
    from feaw import db as feawdb
    cid = make_chapter()
    client.post(f"/chapter/{cid}/terrain", data={"t_name": "marsh"})
    with webapp.app.app_context():
        first = {s["name"]: s for s in
                 feawdb.terrain_styles(webapp.con())}["marsh"]["color"]
    client.post(f"/chapter/{cid}/terrain", data={"t_name": "marsh", "t_def": "3"})
    with webapp.app.app_context():
        again = {s["name"]: s for s in feawdb.terrain_styles(webapp.con())}["marsh"]
        palette = webapp.terrain_types()
    assert again["color"] == first          # editing Def must not reshuffle it
    assert palette["marsh"].def_bonus == 3


# ---------------------------------------------------------------- weapons
def test_seeded_weapons_are_marked_builtin_and_rapier_is_absent():
    """The starter list is not the armoury, and does not pretend to be.

    Built against a fresh database on purpose: this is a claim about what
    seed.sql ships, not about whatever the shared test database has
    accumulated by the time this runs.
    """
    from feaw import db as feawdb
    fresh = feawdb.init_db(os.path.join(_tmp, "seedcheck.db"))
    rows = {r["name"]: r for r in feawdb.list_weapons(fresh)}
    fresh.close()
    assert rows["Iron Sword"]["builtin"] == 1
    assert all(r["builtin"] == 1 for r in rows.values())
    assert "Rapier" not in rows        # not guessed at -- entered by the user
    assert "Falchion" not in rows


def test_adding_a_weapon_makes_it_selectable_and_usable_in_combat():
    """The reported case: Chrom's Rapier was impossible to enter."""
    cid = make_chapter()
    r = client.post(f"/chapter/{cid}/weapon", data={
        "w_name": "Rapier", "w_type": "sword", "w_rank": "E", "w_mt": "5",
        "w_hit": "90", "w_crit": "10", "w_min": "1", "w_max": "1",
        "w_effective": ["armored", "mounted"]})
    assert r.status_code == 302
    body = client.get(f"/chapter/{cid}").get_data(as_text=True)
    assert "Rapier" in body
    paint(cid, 5, 5, "player:", **{**PLAYER, "p_weapon": "Rapier"})
    with webapp.app.app_context():
        w = webapp.load_players(cid)[0].pair.lead.weapon
    assert w.name == "Rapier" and w.mt == 5
    assert w.effective == frozenset({"armored", "mounted"})


def test_a_user_weapon_can_be_removed_but_a_builtin_cannot():
    cid = make_chapter()
    client.post(f"/chapter/{cid}/weapon", data={"w_name": "Test Blade",
                                                "w_type": "sword", "w_mt": "4"})
    client.post(f"/chapter/{cid}/weapon/delete", data={"name": "Test Blade"})
    client.post(f"/chapter/{cid}/weapon/delete", data={"name": "Iron Sword"})
    with webapp.app.app_context():
        names = {r["name"] for r in webapp.db.list_weapons(webapp.con())}
    assert "Test Blade" not in names
    assert "Iron Sword" in names


def test_a_magic_weapon_targets_res():
    cid = make_chapter()
    client.post(f"/chapter/{cid}/weapon", data={
        "w_name": "Flux", "w_type": "tome", "w_mt": "7", "w_hit": "80",
        "w_min": "1", "w_max": "2", "w_magic": "on"})
    with webapp.app.app_context():
        w = webapp.db.load_weapon(webapp.con(), "Flux")
    assert w.is_magic and w.max_range == 2


# ------------------------------------------------------------ unit skills
def test_player_units_can_be_given_skills():
    """They were hard-coded to [] with no form field, so procs never fired."""
    from werkzeug.datastructures import MultiDict
    cid = make_chapter()
    client.post(f"/chapter/{cid}/paint", data=MultiDict(
        [("x", "5"), ("y", "5"), ("tool", "player:"),
         *PLAYER.items(), ("p_skills", "Sol"), ("p_skills", "Pavise")]))
    with webapp.app.app_context():
        lead = webapp.load_players(cid)[0].pair.lead
    assert lead.has("Sol") and lead.has("Pavise")


def test_the_unit_skill_picker_is_offered_and_excludes_lunatic_plus_skills():
    cid = make_chapter()
    body = client.get(f"/chapter/{cid}").get_data(as_text=True)
    assert 'name="p_skills"' in body
    assert 'value="Sol"' in body
    assert 'name="p_skills" value="Vantage+"' not in body


# --------------------------------------------------------------- bucket fill
def test_fill_paints_every_tile_at_once():
    """625 clicks for a 25x25 map is an endurance test, not data entry."""
    cid = make_chapter(w=9, h=6)
    client.post(f"/chapter/{cid}/fill", data={"tool": "terrain:forest"})
    with webapp.app.app_context():
        n = webapp.con().execute(
            "SELECT COUNT(*) c FROM map_tiles WHERE chapter_id=?",
            (cid,)).fetchone()["c"]
        grid = webapp.load_grid(cid)
    assert n == 9 * 6
    assert grid.terrain((0, 0)).name == "forest"
    assert grid.terrain((8, 5)).def_bonus == 1


def test_filling_with_plain_clears_the_map():
    """`plain` is the absence of a row, so filling with it means clear all."""
    cid = make_chapter(w=5, h=5)
    client.post(f"/chapter/{cid}/fill", data={"tool": "terrain:mountain"})
    client.post(f"/chapter/{cid}/fill", data={"tool": "terrain:plain"})
    with webapp.app.app_context():
        n = webapp.con().execute(
            "SELECT COUNT(*) c FROM map_tiles WHERE chapter_id=?",
            (cid,)).fetchone()["c"]
    assert n == 0


def test_fill_works_with_a_custom_terrain_and_leaves_units_alone():
    cid = make_chapter(w=6, h=4)
    client.post(f"/chapter/{cid}/terrain",
                data={"t_name": "floor", "t_cost": "1"})
    paint(cid, 2, 2, "player:", **PLAYER)
    client.post(f"/chapter/{cid}/fill", data={"tool": "terrain:floor"})
    with webapp.app.app_context():
        grid = webapp.load_grid(cid)
        players = webapp.load_players(cid)
    assert grid.terrain((3, 1)).name == "floor"
    assert len(players) == 1 and players[0].pos == (2, 2)


def test_fill_is_undoable():
    cid = make_chapter(w=5, h=4)
    paint(cid, 1, 1, "terrain:forest")
    client.post(f"/chapter/{cid}/fill", data={"tool": "terrain:water"})
    with webapp.app.app_context():
        assert webapp.load_grid(cid).terrain((3, 3)).name == "water"
    client.post(f"/chapter/{cid}/undo")
    with webapp.app.app_context():
        grid = webapp.load_grid(cid)
        n = webapp.con().execute(
            "SELECT COUNT(*) c FROM map_tiles WHERE chapter_id=?",
            (cid,)).fetchone()["c"]
    assert n == 1                                  # back to the single forest
    assert grid.terrain((1, 1)).name == "forest"
    assert grid.terrain((3, 3)).name == "plain"


def test_undo_walks_back_several_edits_and_then_stops():
    cid = make_chapter(w=5, h=4)
    for tile in ((0, 0), (1, 0), (2, 0)):
        paint(cid, tile[0], tile[1], "terrain:fort")
    with webapp.app.app_context():
        assert webapp.db.undo_depth(webapp.con(), cid) == 3
    for expected in (2, 1, 0):
        client.post(f"/chapter/{cid}/undo")
        with webapp.app.app_context():
            assert webapp.db.undo_depth(webapp.con(), cid) == expected
    with webapp.app.app_context():
        n = webapp.con().execute(
            "SELECT COUNT(*) c FROM map_tiles WHERE chapter_id=?",
            (cid,)).fetchone()["c"]
    assert n == 0
    # Undoing past the bottom is a no-op, not an error.
    assert client.post(f"/chapter/{cid}/undo").status_code == 200


def test_undo_restores_units_and_enemies_not_just_terrain():
    cid = make_chapter()
    paint(cid, 5, 5, "player:", **PLAYER)
    paint(cid, 5, 2, "enemy:", **ENEMY)
    paint(cid, 4, 4, "erase:")
    paint(cid, 5, 5, "erase:")            # remove Chrom
    with webapp.app.app_context():
        assert len(webapp.load_players(cid)) == 0
    client.post(f"/chapter/{cid}/undo")
    with webapp.app.app_context():
        players = webapp.load_players(cid)
        enemies = webapp.load_enemies(cid)
    assert len(players) == 1 and players[0].name == "Chrom"
    assert len(enemies) == 1


def test_the_undo_stack_is_bounded():
    """A full map copy per edit cannot be allowed to grow without limit."""
    cid = make_chapter(w=4, h=4)
    for i in range(webapp.db.UNDO_DEPTH + 6):
        paint(cid, i % 4, (i // 4) % 4, "terrain:forest")
    with webapp.app.app_context():
        assert webapp.db.undo_depth(webapp.con(), cid) == webapp.db.UNDO_DEPTH


def test_the_undo_button_says_what_it_will_undo():
    cid = make_chapter(w=5, h=4)
    body = client.get(f"/chapter/{cid}").get_data(as_text=True)
    assert "Nothing to undo" in body and "disabled" in body
    html = client.post(f"/chapter/{cid}/fill",
                       data={"tool": "terrain:forest"}).get_data(as_text=True)
    assert 'hx-swap-oob="true"' in html          # refreshes the out-of-band bar
    assert "fill with forest" in html


def test_the_fill_button_is_separated_from_the_placers_and_warns():
    cid = make_chapter()
    body = client.get(f"/chapter/{cid}").get_data(as_text=True)
    assert "hx-confirm" in body and "EVERY tile" in body
    # It must not sit in the same row as the placement buttons.
    placers = body.split('class="placers"', 1)[1].split("</div>", 1)[0]
    assert "/fill" not in placers


# --------------------------------------------------------- moving your units
def test_placing_a_unit_again_moves_it_rather_than_cloning_it():
    """Repositioning was the only way to try a formation, and it duplicated."""
    cid = make_chapter()
    paint(cid, 5, 5, "player:", **PLAYER)
    paint(cid, 8, 3, "player:", **PLAYER)          # same name, new tile
    with webapp.app.app_context():
        players = webapp.load_players(cid)
    assert len(players) == 1
    assert players[0].name == "Chrom" and players[0].pos == (8, 3)


def test_map_glyphs_disambiguate_units_that_share_two_letters():
    """Chrom and Cherche are both 'CH' under a flat name[:2]."""
    labels = webapp.short_labels(["Chrom", "Cherche", "Sully", "Sumia"])
    assert len(set(labels.values())) == 4
    assert labels["Chrom"] == "CH"          # first one keeps the obvious glyph
    assert labels["Cherche"] != "CH"
    assert labels["Sully"] == "SU" and labels["Sumia"] != "SU"


def test_a_lone_unit_keeps_its_natural_glyph():
    assert webapp.short_labels(["Chrom"])["Chrom"] == "CH"


def test_glyphs_are_unique_across_players_and_enemies_together():
    cid = make_chapter()
    paint(cid, 5, 5, "player:", **PLAYER)                       # Chrom
    paint(cid, 5, 2, "enemy:", **{**ENEMY, "e_label": "Chieftain"})
    with webapp.app.app_context():
        _, _, _, rows = webapp.cell_data(cid)
    glyphs = [c["glyph"] for r in rows for c in r if c["glyph"]]
    assert len(glyphs) == 2 and len(set(glyphs)) == 2


def test_a_different_unit_still_gets_its_own_slot():
    cid = make_chapter()
    paint(cid, 5, 5, "player:", **PLAYER)
    paint(cid, 6, 5, "player:", **{**PLAYER, "p_name": "Robin"})
    with webapp.app.app_context():
        names = sorted(p.name for p in webapp.load_players(cid))
    assert names == ["Chrom", "Robin"]


# ------------------------------------------------------------ attack forecast
def test_forecast_answers_the_player_phase_question():
    """The enemy-phase readout is silent when the only enemy cannot reach you."""
    cid = make_chapter()
    paint(cid, 5, 2, "enemy:", **ENEMY)
    paint(cid, 5, 5, "player:", **PLAYER)
    body = client.post(f"/chapter/{cid}/forecast",
                       data={"attacker": "Chrom", "defender": "Barb",
                             "range": "1", "trials": "300"}).get_data(as_text=True)
    assert "Chrom" in body and "Barb" in body
    assert "true hit" in body and "dies" in body


def test_forecast_is_honest_when_there_is_nothing_to_forecast():
    cid = make_chapter()
    body = client.post(f"/chapter/{cid}/forecast", data={}).get_data(as_text=True)
    assert "nothing to forecast" in body


def test_a_stationary_boss_out_of_range_still_forecasts():
    """Premonition: one stationary boss, Mov 0, nothing in reach."""
    cid = make_chapter(w=20, h=10)
    paint(cid, 18, 2, "enemy:", **{**ENEMY, "e_label": "Validar", "e_mov": "0",
                                   "e_ai": "stationary", "e_hp": "39"})
    paint(cid, 1, 4, "player:", **PLAYER)
    readout = client.post(f"/chapter/{cid}/analysis",
                          data={"turn": "1", "trials": "200"}).get_data(as_text=True)
    assert "100.0%" in readout            # correct, and useless on its own
    body = client.post(f"/chapter/{cid}/forecast",
                       data={"attacker": "Chrom", "defender": "Validar",
                             "trials": "300"}).get_data(as_text=True)
    assert "Validar" in body and "trials" in body


# ------------------------------------------------------------ sections/modals
def test_each_section_is_its_own_page():
    cid = make_chapter()
    for path, marker in [("", "Click"), ("/analysis", "Enemy phase"),
                         ("/team", "Deploy slots"),
                         ("/targets", "Levels available")]:
        r = client.get(f"/chapter/{cid}{path}")
        assert r.status_code == 200, path
        body = r.get_data(as_text=True)
        assert "nav" in body and 'aria-current="page"' in body


def test_placing_fields_stay_inside_the_tools_form():
    """hx-include='#tools' must still reach the enemy and unit templates."""
    cid = make_chapter()
    body = client.get(f"/chapter/{cid}").get_data(as_text=True)
    import re as _re
    tools = body.split('<form id="tools">', 1)[1].split("</form>", 1)[0]
    for field in ("e_hp", "p_hp", "obj_kind", "e_skills", "p_skills"):
        assert field in tools, field
    # A <form> inside a <form> is invalid and would break the include.
    # Comments are stripped first -- the prose in there says "<form".
    assert "<form" not in _re.sub(r"<!--.*?-->", "", tools, flags=_re.S)


def test_the_editors_are_dialogs_you_close_explicitly():
    cid = make_chapter()
    body = client.get(f"/chapter/{cid}").get_data(as_text=True)
    for dlg in ("dlg-enemy", "dlg-player", "dlg-terrain", "dlg-weapon"):
        assert f'id="{dlg}"' in body, dlg
    assert "showModal()" in body


# ------------------------------------------------------------- navigation
def test_the_chapter_switcher_points_at_every_chapter():
    a = make_chapter("First")
    b = make_chapter("Second")
    body = client.get(f"/chapter/{a}").get_data(as_text=True)
    # A plain select that navigates -- not wrapped in a form that submits to
    # the current URL and lands you back where you started.
    assert f'<option value="{b}"' in body
    assert "location.href = '/chapter/' + this.value" in body
    assert 'name="go"' not in body


def test_a_new_chapter_can_be_created_when_chapters_already_exist():
    make_chapter("Existing")
    body = client.get("/?new=1").get_data(as_text=True)
    assert "Create chapter" in body
    before = len(client.get("/?new=1").get_data(as_text=True))
    assert before > 0
    with webapp.app.app_context():
        n = len(webapp.chapters())
    cid = make_chapter("Another")
    with webapp.app.app_context():
        assert len(webapp.chapters()) == n + 1
    assert client.get(f"/chapter/{cid}").status_code == 200


def test_the_editor_offers_a_link_out_to_a_new_chapter():
    cid = make_chapter()
    body = client.get(f"/chapter/{cid}").get_data(as_text=True)
    assert "New chapter" in body and "new=1" in body


def test_deleting_a_chapter_removes_it_and_everything_on_it():
    cid = make_chapter("Doomed")
    paint(cid, 3, 3, "terrain:forest")
    paint(cid, 4, 4, "enemy:", **ENEMY)
    paint(cid, 5, 5, "player:", **PLAYER)
    r = client.post(f"/chapter/{cid}/delete")
    assert r.status_code == 302
    with webapp.app.app_context():
        c = webapp.con()
        assert c.execute("SELECT COUNT(*) n FROM chapters WHERE id=?",
                         (cid,)).fetchone()["n"] == 0
        for table in ("map_tiles", "enemies", "chapter_players"):
            assert c.execute(f"SELECT COUNT(*) n FROM {table} WHERE chapter_id=?",
                             (cid,)).fetchone()["n"] == 0


# ---------------------------------------------------------------- ruleset
def set_rules(cid, **kw):
    data = {"cid": str(cid), "difficulty": "lunatic+", "mode": "classic"}
    data.update(kw)
    r = client.post("/run", data=data)
    assert r.status_code == 302
    return r


def test_ruleset_defaults_to_lunatic_plus_classic():
    with webapp.app.app_context():
        rules = webapp.db.load_ruleset(webapp.con())
    assert rules.difficulty == "lunatic+" and rules.mode == "classic"
    assert rules.dlc_owned is False
    assert rules.lunatic_plus and rules.skills_drawn_per_enemy == 2


def test_ruleset_survives_the_round_trip():
    cid = make_chapter()
    try:
        set_rules(cid, difficulty="lunatic", mode="casual", dlc_owned="on")
        with webapp.app.app_context():
            rules = webapp.db.load_ruleset(webapp.con())
        assert rules.difficulty == "lunatic"
        assert rules.mode == "casual"
        assert rules.dlc_owned is True
    finally:
        set_rules(cid)


def test_a_bogus_difficulty_falls_back_rather_than_storing_junk():
    cid = make_chapter()
    set_rules(cid, difficulty="impossible")
    with webapp.app.app_context():
        assert webapp.db.load_ruleset(webapp.con()).difficulty == "lunatic+"


def test_the_lunatic_plus_draw_is_replaced_by_fixed_skills_off_lunatic_plus():
    """On plain Lunatic the editor must not offer skills the game never rolls."""
    cid = make_chapter()
    try:
        set_rules(cid, difficulty="lunatic")
        body = client.get(f"/chapter/{cid}").get_data(as_text=True)
        assert "Lunatic+ draw" not in body
        assert "fixed — no draw on lunatic" in body
        # The L+ pool is gone; the fixed pool (boss procs) is offered instead.
        assert 'value="Vantage+"' not in body
        assert 'value="Luna"' in body
        # Miracle is excluded: the resolver does not implement it, and
        # offering it would produce numbers that silently ignore it.
        assert 'value="Miracle"' not in body
    finally:
        set_rules(cid)


def test_lunatic_plus_still_offers_the_two_skill_draw():
    cid = make_chapter()
    body = client.get(f"/chapter/{cid}").get_data(as_text=True)
    assert "Lunatic+ draw" in body
    assert 'value="Vantage+"' in body and 'value="Hawkeye"' in body


def test_the_luna_plus_robustness_switch_disappears_without_lunatic_plus():
    """A rule no enemy can trigger is not a question this run can answer."""
    cid = make_chapter()
    paint(cid, 5, 2, "enemy:", **ENEMY)
    paint(cid, 5, 5, "player:", **PLAYER)
    # The AI-assumption switches live on the analysis section, not the map.
    page_url = f"/chapter/{cid}/analysis"
    try:
        set_rules(cid, difficulty="lunatic")
        assert "scouts w/ Luna+" not in client.get(page_url).get_data(as_text=True)
        body = client.post(f"/chapter/{cid}/analysis",
                           data={"turn": "1", "trials": "200"}).get_data(as_text=True)
        assert "scouts with Luna+" not in body
        assert "three disputed rules rather than four" in body
    finally:
        set_rules(cid)
    assert "scouts w/ Luna+" in client.get(page_url).get_data(as_text=True)


def test_no_skills_are_drawn_outside_lunatic_plus():
    """The reroll space collapses; it does not quietly keep drawing two."""
    from feaw.entities import Ruleset
    with webapp.app.app_context():
        c = webapp.con()
        plus = webapp.db.roll_enemy_skills(c, [1, 2], seed=3,
                                           ruleset=Ruleset("lunatic+"))
        plain = webapp.db.roll_enemy_skills(c, [1, 2], seed=3,
                                            ruleset=Ruleset("lunatic"))
    assert all(len(v) == 2 for v in plus.values())
    assert plain == {1: [], 2: []}


def test_lunatic_plus_skills_left_over_from_a_ruleset_switch_are_flagged():
    """Switching difficulty must not silently resolve skills the run can't roll."""
    from werkzeug.datastructures import MultiDict
    cid = make_chapter()
    client.post(f"/chapter/{cid}/paint", data=MultiDict(
        [("x", "5"), ("y", "2"), ("tool", "enemy:"),
         *ENEMY.items(), ("e_skills", "Vantage+"), ("e_skills", "Counter")]))
    paint(cid, 5, 5, "player:", **PLAYER)

    body = client.post(f"/chapter/{cid}/analysis",
                       data={"turn": "1", "trials": "200"}).get_data(as_text=True)
    assert "stale skills" not in body      # on Lunatic+ they are legitimate

    try:
        set_rules(cid, difficulty="hard")
        body = client.post(f"/chapter/{cid}/analysis",
                           data={"turn": "1", "trials": "200"}).get_data(as_text=True)
        assert "stale skills" in body
        assert "Counter" in body and "Vantage+" in body
    finally:
        set_rules(cid)


def test_migration_adds_a_missing_column_to_an_older_database():
    """schema.sql cannot alter an existing table, so migrate() must."""
    import sqlite3
    from feaw import db as feawdb
    path = os.path.join(_tmp, "old.db")
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.execute("CREATE TABLE runs (id INTEGER PRIMARY KEY, name TEXT NOT NULL,"
                " difficulty TEXT NOT NULL DEFAULT 'lunatic+',"
                " mode TEXT NOT NULL DEFAULT 'classic')")
    cols = lambda: {r["name"] for r in con.execute("PRAGMA table_info(runs)")}
    assert "dlc_owned" not in cols()
    # Every runs.* column added since this database's shape was current.
    expected = [f"runs.{c}" for t, c, _ in feawdb.MIGRATIONS if t == "runs"]
    assert feawdb.migrate(con) == expected
    assert cols() >= set(c.split(".")[1] for c in expected)
    assert feawdb.migrate(con) == []          # idempotent
    con.close()


if __name__ == "__main__":
    import traceback
    fns = [(n, f) for n, f in sorted(globals().items())
           if n.startswith("test_") and callable(f)]
    failed = 0
    for name, fn in fns:
        try:
            fn()
            print(f"  PASS  {name}")
        except Exception:
            failed += 1
            print(f"  FAIL  {name}")
            traceback.print_exc()
    print(f"\n{len(fns) - failed}/{len(fns)} passed")
    sys.exit(1 if failed else 0)
