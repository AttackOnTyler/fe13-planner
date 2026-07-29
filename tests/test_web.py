"""End-to-end tests for the editor: create, paint, place, analyse, record."""
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "web"))

_tmp = tempfile.mkdtemp()
os.environ["FE13_DB"] = os.path.join(_tmp, "test.db")

import web.app as webapp  # noqa: E402

webapp.app.config["TESTING"] = True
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
