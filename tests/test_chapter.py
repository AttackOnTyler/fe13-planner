"""The chapter format: what a map is, and how it is loaded and validated.

Written before the implementation.

A chapter is an *authored artifact*, not run state. It is built once and then
locked, so it lives in a file you own, diff, and back up -- not a database row
that a schema change has to migrate. The tile grid is ASCII on purpose: a map
you can read in the file is a map you can fix without the editor.

The Grid this produces is exactly what fe2.rules asked for, which is why the
movement layer came first.
"""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest  # noqa: E402

from fe2 import actions as A  # noqa: E402
from fe2.chapter import Chapter, ChapterError, load, save  # noqa: E402
from fe2.log import Log  # noqa: E402
from fe2.rules import IMPASSABLE, Rules  # noqa: E402

TINY = {
    "schema": 1,
    "number": "T1",
    "name": "Test Field",
    "objective": "rout",
    "size": [6, 4],
    "legend": {
        ".": {"name": "plain", "costs": {"foot": 1, "mounted": 1, "armored": 1}},
        "f": {"name": "forest", "costs": {"foot": 2, "mounted": 3, "armored": 2},
              "def_bonus": 1, "avo_bonus": 20},
        "#": {"name": "wall", "costs": {"foot": 99, "mounted": 99,
                                        "armored": 99}},
    },
    "rows": [
        "..f...",
        "..f.#.",
        "......",
        "...#..",
    ],
    "spawns": [{"tile": [0, 0], "role": "captain"},
               {"tile": [0, 1], "role": "any"}],
    "objects": [{"kind": "seize", "tile": [5, 3]}],
    "enemies": [
        {"id": "Barb", "tile": [4, 0], "hp": 25, "mov": 4, "reach": [1],
         "movement_type": "foot", "ai": "aggressive"},
    ],
    "reinforcements": [
        {"turn": 3, "units": [
            {"id": "Barb2", "tile": [5, 0], "hp": 25, "mov": 4, "reach": [1]}]},
        {"turn": 5, "units": [
            {"id": "Barb3", "tile": [5, 1], "hp": 25, "mov": 4, "reach": [1]}]},
    ],
}


def written(data=None, name="t1.json"):
    d = tempfile.mkdtemp()
    path = os.path.join(d, name)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data if data is not None else TINY, fh)
    return path


def tweak(**changes):
    data = json.loads(json.dumps(TINY))
    data.update(changes)
    return data


# ------------------------------------------------------------------ loading
def test_a_chapter_loads_its_identity():
    ch = load(written())
    assert ch.number == "T1" and ch.name == "Test Field"
    assert ch.objective == "rout"
    assert ch.deploy_slots == 2          # derived from the spawn points
    assert ch.size == (6, 4)


def test_the_ascii_rows_become_the_grid():
    ch = load(written())
    g = ch.grid()
    assert (g.width, g.height) == (6, 4)
    assert g.terrain((0, 0)).name == "plain"
    assert g.terrain((2, 0)).name == "forest"
    assert g.terrain((4, 1)).name == "wall"


def test_terrain_carries_its_costs_and_bonuses():
    g = load(written()).grid()
    forest = g.terrain((2, 1))
    assert forest.cost_for("foot") == 2
    assert forest.cost_for("mounted") == 3
    assert forest.cost_for("flying") == 1          # fliers ignore terrain
    assert forest.def_bonus == 1 and forest.avo_bonus == 20
    assert g.terrain((4, 1)).cost_for("foot") >= IMPASSABLE


def test_rows_are_read_top_down_so_the_file_looks_like_the_map():
    """Row 0 is y=0. What you see in the file is what you see on the board."""
    ch = load(written())
    assert ch.rows[1][4] == "#"
    assert ch.grid().terrain((4, 1)).name == "wall"


def test_spawn_points_objects_and_enemies_load():
    ch = load(written())
    assert [s["tile"] for s in ch.spawns] == [(0, 0), (0, 1)]
    assert ch.objects[0]["kind"] == "seize" and ch.objects[0]["tile"] == (5, 3)
    assert [e["id"] for e in ch.enemies] == ["Barb"]
    assert ch.enemies[0]["tile"] == (4, 0)


# -------------------------------------------------------------- validation
def test_a_row_of_the_wrong_length_is_refused():
    with pytest.raises(ChapterError, match="row 1"):
        load(written(tweak(rows=["..f...", "..f.#", "......", "...#.."])))


def test_the_wrong_number_of_rows_is_refused():
    with pytest.raises(ChapterError, match="rows"):
        load(written(tweak(rows=["..f...", "..f.#."])))


def test_a_character_missing_from_the_legend_is_refused():
    with pytest.raises(ChapterError, match="legend"):
        load(written(tweak(rows=["..f...", "..f.X.", "......", "...#.."])))


def test_an_enemy_off_the_map_is_refused():
    with pytest.raises(ChapterError, match="off the map"):
        load(written(tweak(enemies=[{"id": "Ghost", "tile": [9, 9], "hp": 1}])))


def test_a_spawn_point_off_the_map_is_refused():
    with pytest.raises(ChapterError, match="off the map"):
        load(written(tweak(spawns=[{"tile": [0, 0], "role": "captain"},
                                   {"tile": [99, 0]}])))


def test_a_spawn_point_on_impassable_terrain_is_refused():
    """You cannot deploy into a wall, and finding out mid-battle is too late."""
    with pytest.raises(ChapterError, match="impassable"):
        load(written(tweak(spawns=[{"tile": [4, 1], "role": "captain"}])))


def test_two_spawn_points_cannot_share_a_tile():
    with pytest.raises(ChapterError, match="share the tile"):
        load(written(tweak(spawns=[{"tile": [0, 0], "role": "captain"},
                                   {"tile": [0, 0]}])))


def test_exactly_one_spawn_is_the_captains():
    """Chrom's position is fixed in preparation, so the map has to name it."""
    ch = load(written())
    assert ch.captain_spawn == (0, 0)
    with pytest.raises(ChapterError, match="captain"):
        load(written(tweak(spawns=[{"tile": [0, 0]}, {"tile": [0, 1]}])))
    with pytest.raises(ChapterError, match="captain"):
        load(written(tweak(spawns=[{"tile": [0, 0], "role": "captain"},
                                   {"tile": [0, 1], "role": "captain"}])))


def test_the_captain_is_offered_the_first_slot():
    ch = load(written(tweak(spawns=[{"tile": [0, 1], "role": "any"},
                                    {"tile": [0, 0], "role": "captain"}])))
    assert ch.spawn_tiles() == [(0, 0), (0, 1)]


def test_a_chapter_carries_no_player_data():
    """Levels, stats, inventory and class belong to the run, not the map.

    The same chapter is replayed by different rosters at different levels, so
    a map that knew Chrom's HP would be wrong the moment he levelled.
    """
    ch = load(written())
    assert not hasattr(ch, "players")
    for spawn in ch.spawns:
        assert set(spawn) <= {"tile", "role", "label"}
    assert all(s["side"] == "enemy" for s in ch.enemy_specs())


def test_duplicate_unit_ids_are_refused():
    """Ids key the log; two units answering to one name is unreplayable."""
    dupes = tweak(enemies=[
        {"id": "Barb", "tile": [4, 0], "hp": 25},
        {"id": "Barb", "tile": [5, 0], "hp": 25}])
    with pytest.raises(ChapterError, match="duplicate"):
        load(written(dupes))


def test_a_reinforcement_sharing_an_id_with_a_starting_enemy_is_refused():
    clash = tweak(reinforcements=[
        {"turn": 3, "units": [{"id": "Barb", "tile": [5, 0], "hp": 25}]}])
    with pytest.raises(ChapterError, match="duplicate"):
        load(written(clash))


def test_an_unknown_schema_version_is_refused_loudly():
    with pytest.raises(ChapterError, match="schema"):
        load(written(tweak(schema=99)))


# ---------------------------------------------------------- reinforcements
def test_reinforcements_are_queryable_by_turn():
    ch = load(written())
    assert ch.reinforcements_for(1) == []
    assert [u["id"] for u in ch.reinforcements_for(3)] == ["Barb2"]
    assert [u["id"] for u in ch.reinforcements_for(5)] == ["Barb3"]


def test_reinforcements_become_a_log_entry():
    """The chapter holds the schedule; the log records that it happened."""
    ch = load(written())
    log = Log(rules=Rules(ch.grid()))
    log.append(A.battle_started(chapter=ch.number, seed=1), source="authored")
    log.append(A.deployed(deploy(ch, ROSTER)), source="authored")
    log.append(A.turn_began(3, "enemy"))
    log.append(A.reinforcements_arrived(ch.spawn_specs(3)), source="authored")
    st = log.state()
    assert st.unit("Barb2").pos == (5, 0)
    assert st.unit("Barb2").side == "enemy"


def test_waves_on_the_same_turn_all_arrive():
    two = tweak(reinforcements=[
        {"turn": 2, "units": [{"id": "A", "tile": [0, 3], "hp": 9}]},
        {"turn": 2, "units": [{"id": "B", "tile": [1, 3], "hp": 9}]}])
    ch = load(written(two))
    assert {u["id"] for u in ch.reinforcements_for(2)} == {"A", "B"}


# ------------------------------------------------------------- deployment
ROSTER = [{"unit": "Chrom", "hp": 41, "mov": 5, "reach": [1]},
          {"unit": "Robin", "hp": 38, "mov": 5, "reach": [1, 2]}]


def deploy(ch, roster):
    """What a preparation screen will do: the run's units onto the map's tiles.

    It lives in the test because preparation belongs to the run, and the run
    model does not exist yet -- but note how little there is to it. The
    chapter contributes tiles and enemies; everything about who is standing
    there comes from the caller.
    """
    tiles = ch.spawn_tiles()
    if len(roster) > len(tiles):
        raise ChapterError(
            f"{ch.number} has {len(tiles)} spawn points, asked for "
            f"{len(roster)}")
    specs = [{**dict(u), "side": "player", "tile": tiles[i]}
             for i, u in enumerate(roster)]
    return specs + ch.enemy_specs()


REAL_CHAPTER = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "chapters", "p-premonition--invisible-ties.json")


def test_the_chapter_records_the_weapon_validar_actually_carries():
    """Corrected against the game's own forecast screen, 2026-08-01.

    The imported file said Nosferatu. The screen says Grima's Truth -- a
    different tome, 5 more Might, and crucially no life steal. Every
    conclusion drawn about that fight from the old value was wrong.
    """
    ch = load(REAL_CHAPTER)
    validar = next(e for e in ch.enemies if e["id"] == "Validar")
    assert validar["weapon"] == "Grima's Truth"
    assert validar["ranks"] == {"tome": "A"}


def test_the_chapter_places_the_pair_where_the_game_puts_them():
    """Premonition has no preparation screen; both positions are fixed."""
    ch = load(REAL_CHAPTER)
    assert ch.captain_spawn == (2, 5)                  # Chrom
    assert ch.spawn_tiles() == [(2, 5), (3, 4)]        # Chrom, then Robin


def test_an_enemys_stat_line_reaches_the_board():
    """Against the real Premonition file, not a fixture.

    Validar's stats have been sitting in that file since the import and were
    dropped on the floor between the chapter and the log. An enemy is map
    data -- it does not level up between attempts -- so its stat line is
    authored, and it has to survive to the fold or combat has nothing to
    resolve against.
    """
    ch = load(REAL_CHAPTER)
    spec = next(s for s in ch.enemy_specs() if s["unit"] == "Validar")
    assert spec["stats"]["mag"] == 21
    assert spec["stats"]["def"] == 15

    log = Log(rules=Rules(ch.grid()))
    log.append(A.battle_started(chapter=ch.number, seed=1), source="authored")
    log.append(A.deployed([spec]), source="authored")
    assert log.state().unit("Validar").stats["spd"] == 13


def test_the_run_supplies_units_and_the_chapter_supplies_tiles():
    ch = load(written())
    specs = deploy(ch, ROSTER)
    assert [s["unit"] for s in specs if s["side"] == "player"] == \
        ["Chrom", "Robin"]
    assert [s["tile"] for s in specs if s["side"] == "player"] == \
        [(0, 0), (0, 1)]
    # The chapter's own enemies deploy alongside.
    assert [s["unit"] for s in specs if s["side"] == "enemy"] == ["Barb"]


def test_the_captain_slot_takes_the_first_unit_offered():
    """Chrom goes where the map says the captain stands."""
    ch = load(written(tweak(spawns=[{"tile": [0, 1], "role": "any"},
                                    {"tile": [0, 0], "role": "captain"}])))
    specs = deploy(ch, ROSTER)
    assert specs[0]["unit"] == "Chrom" and specs[0]["tile"] == (0, 0)


def test_more_units_than_spawn_points_is_refused():
    ch = load(written())
    with pytest.raises(ChapterError, match="spawn points"):
        deploy(ch, ROSTER + [{"unit": "Frederick", "hp": 30}])


def test_only_enemies_come_from_the_map():
    ch = load(written())
    assert [s["unit"] for s in ch.enemy_specs()] == ["Barb"]
    assert all(s["side"] == "enemy" for s in ch.enemy_specs())


# ---------------------------------------------------------------- round trip
def test_a_chapter_survives_save_and_load():
    ch = load(written())
    out = os.path.join(tempfile.mkdtemp(), "again.json")
    save(ch, out)
    again = load(out)
    assert again.number == ch.number
    assert again.rows == ch.rows
    assert again.spawns == ch.spawns
    assert again.enemies == ch.enemies
    assert again.reinforcements == ch.reinforcements


def test_the_saved_file_is_readable_by_a_human():
    """A map you can read in the file is a map you can fix without the editor."""
    ch = load(written())
    out = os.path.join(tempfile.mkdtemp(), "again.json")
    save(ch, out)
    text = open(out, encoding="utf-8").read()
    assert '"..f..."' in text          # the map is visible as ASCII
    assert text.count("\n") > 10       # and it is indented, not one long line


# ------------------------------------------------------------- integration
def test_a_unit_deployed_without_hp_is_refused_loudly():
    """Otherwise it arrives dead and reads as "movement is broken"."""
    ch = load(written())
    log = Log(rules=Rules(ch.grid()))
    log.append(A.battle_started(chapter=ch.number, seed=1), source="authored")
    with pytest.raises(ValueError, match="hp"):
        log.append(A.deployed(deploy(ch, [{"unit": "Chrom"}])),
                   source="authored")


def test_the_grid_drives_the_movement_rules():
    ch = load(written())
    log = Log(rules=Rules(ch.grid()))
    log.append(A.battle_started(chapter=ch.number, seed=1), source="authored")
    log.append(A.deployed(deploy(ch, ROSTER)), source="authored")
    log.append(A.turn_began(1, "player"))
    reach = log.rules.reachable(log.state(), "Chrom")
    assert (4, 1) not in reach                 # the wall
    # (0,0) -> (1,0) plain costs 1, -> (2,0) forest costs 2 more.
    assert reach[(2, 0)] == 3
    assert (0, 1) not in reach                 # Robin is standing there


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
