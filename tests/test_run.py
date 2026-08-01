"""The run: who you have, what they have become, and who deploys.

Written before the implementation.

Recruitment is *authored* -- the game hands you Frederick at the same level,
class, stats and inventory every time, in the same chapter. Level-ups are
dice, so they are recorded. A character's current stat line is therefore a
fold: recruitment baseline plus every recorded gain.

That is what makes "what was Chrom at level 12 in my last run" answerable
without storing it, and what makes a mis-entered level-up a one-entry fix
rather than a rewrite of a stats row.

Two folds over one log: fe2.log gives battle state, fe2.run gives character
sheets. Same entries, different questions.
"""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest  # noqa: E402

from fe2 import actions as A  # noqa: E402
from fe2.chapter import ChapterError, from_dict  # noqa: E402
from fe2.log import IllegalAction  # noqa: E402
from fe2.roster import RosterError, load_roster  # noqa: E402
from fe2.run import Run  # noqa: E402

ROSTER = {
    "schema": 2,
    "characters": {
        "Chrom": {
            "joins": {"chapter": "P", "condition": "start"},
            "level": 1, "class": "Lord", "mov": 5, "movement_type": "foot",
            "stats": {"hp": 20, "str": 7, "mag": 0, "skl": 6, "spd": 7,
                      "lck": 6, "def": 6, "res": 1},
            "growths": {"hp": 80, "str": 60, "mag": 10, "skl": 60, "spd": 55,
                        "lck": 60, "def": 40, "res": 25},
            "inventory": ["Rapier"], "equipped": "Rapier",
        },
        "Robin": {
            "joins": {"chapter": "P", "condition": "start"},
            "level": 1, "class": "Tactician", "mov": 5,
            "stats": {"hp": 18, "str": 6, "mag": 6, "skl": 6, "spd": 6,
                      "lck": 5, "def": 5, "res": 4},
            "inventory": ["Thunder", "Bronze Sword"], "equipped": "Thunder",
        },
        "Frederick": {
            "joins": {"chapter": "1", "condition": "start"},
            "level": 1, "class": "Great Knight", "mov": 7,
            "movement_type": "mounted",
            "stats": {"hp": 30, "str": 14, "mag": 1, "skl": 11, "spd": 9,
                      "lck": 5, "def": 13, "res": 6},
            "inventory": ["Silver Lance"], "equipped": "Silver Lance",
        },
        "Donnel": {
            "joins": {"chapter": "PARA1", "condition": "talk with Chrom"},
            "level": 1, "class": "Villager", "mov": 4,
            "stats": {"hp": 16, "str": 4, "mag": 0, "skl": 3, "spd": 4,
                      "lck": 7, "def": 3, "res": 0},
            "inventory": ["Bronze Lance"], "equipped": "Bronze Lance",
        },
    },
    "weapons": {
        "Rapier": {"reach": [1]},
        "Thunder": {"reach": [1, 2]},
        "Bronze Sword": {"reach": [1]},
        "Silver Lance": {"reach": [1]},
        "Bronze Lance": {"reach": [1]},
        "Javelin": {"reach": [1, 2]},
    },
}

CHAPTER = {
    "schema": 1, "number": "P", "name": "Premonition", "size": [6, 4],
    "legend": {".": {"name": "plain",
                     "costs": {"foot": 1, "mounted": 1, "armored": 1}}},
    "rows": ["......"] * 4,
    "spawns": [{"tile": [0, 0], "role": "captain"},
               {"tile": [0, 1], "role": "any"},
               {"tile": [0, 2], "role": "any"}],
    "enemies": [{"id": "Validar", "tile": [5, 0], "hp": 39, "mov": 0,
                 "reach": [1, 2]}],
}


def roster(data=None):
    d = tempfile.mkdtemp()
    path = os.path.join(d, "roster.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data if data is not None else ROSTER, fh)
    return load_roster(path)


def started(names=("Chrom", "Robin"), chapter="P"):
    run = Run(roster())
    for name in names:
        run.append(A.recruited(name, chapter=chapter))
    return run


# ------------------------------------------------------------------- roster
def test_the_roster_is_authored_reference_data():
    r = roster()
    chrom = r.character("Chrom")
    assert chrom["level"] == 1 and chrom["class"] == "Lord"
    assert chrom["stats"]["spd"] == 7
    assert chrom["joins"] == {"chapter": "P", "condition": "start"}


def test_the_roster_knows_when_and_how_each_unit_joins():
    r = roster()
    assert r.joins_at("Frederick") == ("1", "start")
    assert r.joins_at("Donnel") == ("PARA1", "talk with Chrom")
    assert [n for n in r.recruitable_in("P")] == ["Chrom", "Robin"]


def test_a_weapon_supplies_its_reach():
    assert roster().reach_of("Thunder") == (1, 2)
    assert roster().reach_of("Rapier") == (1,)


def test_a_character_missing_stats_is_refused_at_load():
    bad = json.loads(json.dumps(ROSTER))
    del bad["characters"]["Chrom"]["stats"]
    with pytest.raises(RosterError, match="stats"):
        roster(bad)


def test_an_equipped_item_not_in_the_inventory_is_refused():
    bad = json.loads(json.dumps(ROSTER))
    bad["characters"]["Chrom"]["equipped"] = "Javelin"
    with pytest.raises(RosterError, match="equipped|inventory"):
        roster(bad)


# -------------------------------------------------------------- recruitment
def test_recruiting_folds_the_authored_baseline():
    run = started()
    sheet = run.sheet("Chrom")
    assert sheet.level == 1 and sheet.class_name == "Lord"
    assert sheet.stats["spd"] == 7
    assert sheet.inventory == ["Rapier"] and sheet.equipped == "Rapier"
    assert sheet.mov == 5 and sheet.reach == (1,)


def test_the_entry_carries_the_baseline_so_the_run_replays_alone():
    """A run that needs a version-matched roster to interpret is not a record."""
    run = started(("Chrom",))
    payload = run.log.entries[-1].payload
    assert payload["stats"]["spd"] == 7
    assert payload["level"] == 1 and payload["class"] == "Lord"


def test_recruiting_someone_the_roster_does_not_know_is_refused():
    run = Run(roster())
    with pytest.raises(IllegalAction, match="roster"):
        run.append(A.recruited("Anna", chapter="P"))


def test_recruiting_twice_is_refused():
    run = started(("Chrom",))
    with pytest.raises(IllegalAction, match="already"):
        run.append(A.recruited("Chrom", chapter="P"))


def test_recruiting_in_the_wrong_chapter_is_refused():
    """Units join where the game says they join."""
    run = Run(roster())
    with pytest.raises(IllegalAction, match="joins in"):
        run.append(A.recruited("Frederick", chapter="P"))


def test_a_conditional_recruit_still_names_its_condition():
    run = Run(roster())
    run.append(A.recruited("Donnel", chapter="PARA1"))
    assert run.log.entries[-1].payload["condition"] == "talk with Chrom"


def test_who_you_have_is_a_fold_not_a_list():
    run = started()
    assert sorted(run.recruited()) == ["Chrom", "Robin"]
    run.append(A.recruited("Frederick", chapter="1"))
    assert sorted(run.recruited()) == ["Chrom", "Frederick", "Robin"]


def test_a_character_deploys_with_the_stats_it_has_grown_into():
    """The whole reason the run is a fold over the same log.

    Chrom joins with 7 Speed and gains one. What walks onto the map has 8 --
    not because anything wrote an 8 down, but because the deploy spec is
    taken from the sheet, and the sheet is the fold.
    """
    run = started(("Chrom",))
    run.append(A.level_up("Chrom", gains={"spd": 1}), source="observed")
    spec = run.sheet("Chrom").deploy_spec()
    assert spec["stats"]["spd"] == 8
    assert spec["stats"]["str"] == 7          # ungrown, still the baseline
    assert "hp" not in spec["stats"]          # hp_max is the one home for it
    assert spec["hp_max"] == 20


# ----------------------------------------------------------------- supports
def test_a_support_grows_through_the_ranks_and_folds_symmetrically():
    """Supports are a run fact, not a battle one: they grow between chapters.

    Symmetric because the relationship is -- there is no world where Chrom
    has a C with Robin and Robin does not have one with Chrom.
    """
    run = started()
    assert run.support_level("Chrom", "Robin") == "none"
    run.append(A.support_grew("Chrom", partner="Robin", to="C"),
               source="observed")
    assert run.support_level("Chrom", "Robin") == "C"
    assert run.support_level("Robin", "Chrom") == "C"
    run.append(A.support_grew("Robin", partner="Chrom", to="B"),
               source="observed")
    assert run.support_level("Chrom", "Robin") == "B"


def test_a_support_cannot_skip_a_rank_or_go_backwards():
    run = started()
    with pytest.raises(IllegalAction, match="C|rank|next"):
        run.append(A.support_grew("Chrom", partner="Robin", to="A"))
    run.append(A.support_grew("Chrom", partner="Robin", to="C"))
    with pytest.raises(IllegalAction, match="C|rank|next"):
        run.append(A.support_grew("Chrom", partner="Robin", to="C"))


def test_supporting_someone_not_recruited_is_refused():
    run = started(("Chrom",))
    with pytest.raises(IllegalAction, match="Robin"):
        run.append(A.support_grew("Chrom", partner="Robin", to="C"))


def test_preparation_stamps_the_class_and_the_support_levels():
    """Pair Up keys off the rider's CLASS, so it has to reach the board.

    The levels are stamped rather than referenced for the same reason the
    stats are: a battle that needs the run log to interpret it is not a
    self-contained replay.
    """
    run = started()
    run.append(A.support_grew("Chrom", partner="Robin", to="C"))
    specs = run.prepare(from_dict(CHAPTER), ["Chrom", "Robin"])
    chrom = next(s for s in specs if s["unit"] == "Chrom")
    robin = next(s for s in specs if s["unit"] == "Robin")
    assert chrom["class_name"] == "Lord"
    assert robin["class_name"] == "Tactician"
    assert chrom["supports"] == {"Robin": "C"}
    assert robin["supports"] == {"Chrom": "C"}
    # Nobody who was not deployed leaks into the payload.
    assert "Frederick" not in chrom["supports"]


# ---------------------------------------------------------------- level ups
def test_a_level_up_folds_into_the_stat_line():
    run = started(("Chrom",))
    run.append(A.level_up("Chrom", gains={"str": 1, "spd": 1, "def": 1}),
               source="observed")
    sheet = run.sheet("Chrom")
    assert sheet.level == 2
    assert sheet.stats["str"] == 8 and sheet.stats["spd"] == 8
    assert sheet.stats["lck"] == 6          # untouched


def test_level_ups_accumulate():
    run = started(("Chrom",))
    for _ in range(4):
        run.append(A.level_up("Chrom", gains={"spd": 1}), source="observed")
    sheet = run.sheet("Chrom")
    assert sheet.level == 5 and sheet.stats["spd"] == 11


def test_a_level_up_for_an_unrecruited_unit_is_refused():
    run = started(("Chrom",))
    with pytest.raises(IllegalAction, match="not recruited"):
        run.append(A.level_up("Frederick", gains={"spd": 1}))


def test_history_is_reconstructable_at_any_point():
    """'What was Chrom at level 3' is the prefill question, answered by folding."""
    run = started(("Chrom",))
    for _ in range(5):
        run.append(A.level_up("Chrom", gains={"spd": 1}), source="observed")
    assert run.sheet("Chrom").stats["spd"] == 12
    at_three = run.sheet_at("Chrom", level=3)
    assert at_three.level == 3 and at_three.stats["spd"] == 9


def test_a_mis_entered_level_up_is_one_correction():
    """The reason stats fold rather than sit in a row that has to be patched."""
    run = started(("Chrom",))
    run.append(A.level_up("Chrom", gains={"spd": 1, "str": 1}),
               source="observed")
    run.append(A.corrected(run.log.entries[-1].seq,
                           gains={"spd": 1, "def": 1}), source="observed")
    sheet = run.sheet("Chrom")
    assert sheet.level == 2
    assert sheet.stats["str"] == 7 and sheet.stats["def"] == 7


# ------------------------------------------------------------ class changes
def test_a_class_change_records_what_the_game_showed():
    """Promotion gains are game data this build does not have, so they are
    entered rather than computed."""
    run = started(("Chrom",))
    run.append(A.class_changed("Chrom", to="Great Lord",
                               gains={"hp": 3, "str": 2, "def": 2}),
               source="observed")
    sheet = run.sheet("Chrom")
    assert sheet.class_name == "Great Lord"
    assert sheet.stats["str"] == 9 and sheet.stats["hp"] == 23


def test_promotion_resets_the_displayed_level():
    run = started(("Chrom",))
    for _ in range(9):
        run.append(A.level_up("Chrom", gains={}), source="observed")
    assert run.sheet("Chrom").level == 10
    run.append(A.class_changed("Chrom", to="Great Lord", gains={},
                               resets_level=True), source="observed")
    sheet = run.sheet("Chrom")
    assert sheet.level == 1
    assert sheet.total_levels == 10        # what EXP actually cares about


# ---------------------------------------------------------------- inventory
def test_items_come_and_go():
    run = started(("Chrom",))
    run.append(A.item_gained("Chrom", "Javelin"))
    assert run.sheet("Chrom").inventory == ["Rapier", "Javelin"]
    run.append(A.item_lost("Chrom", "Rapier"))
    assert run.sheet("Chrom").inventory == ["Javelin"]


def test_equipping_changes_what_the_unit_can_reach():
    """Movement legality reads `reach`, so this has to reach the battle."""
    run = started(("Robin",))
    assert run.sheet("Robin").reach == (1, 2)      # Thunder
    run.append(A.equipped("Robin", "Bronze Sword"))
    assert run.sheet("Robin").reach == (1,)


def test_equipping_something_not_held_is_refused():
    run = started(("Chrom",))
    with pytest.raises(IllegalAction, match="not holding|inventory"):
        run.append(A.equipped("Chrom", "Silver Lance"))


def test_losing_the_equipped_weapon_unequips_it():
    run = started(("Chrom",))
    run.append(A.item_lost("Chrom", "Rapier"))
    sheet = run.sheet("Chrom")
    assert sheet.equipped is None and sheet.reach == ()


# -------------------------------------------------------------- preparation
def test_preparation_puts_the_run_s_characters_on_the_map_s_spawns():
    run = started()
    ch = from_dict(CHAPTER)
    specs = run.prepare(ch, ["Chrom", "Robin"])
    players = [s for s in specs if s["side"] == "player"]
    assert [s["unit"] for s in players] == ["Chrom", "Robin"]
    assert [s["tile"] for s in players] == [(0, 0), (0, 1)]
    # Stats come from the run, not the map.
    assert players[0]["hp"] == 20 and players[0]["reach"] == (1,)
    assert players[1]["reach"] == (1, 2)
    assert [s["unit"] for s in specs if s["side"] == "enemy"] == ["Validar"]


def test_preparation_reflects_levels_gained():
    run = started()
    for _ in range(5):
        run.append(A.level_up("Chrom", gains={"hp": 2}), source="observed")
    ch = from_dict(CHAPTER)
    chrom = next(s for s in run.prepare(ch, ["Chrom"]) if s["unit"] == "Chrom")
    assert chrom["hp"] == 30


def test_the_captain_takes_the_captain_spawn():
    run = started()
    ch = from_dict(CHAPTER)
    specs = run.prepare(ch, ["Chrom", "Robin"])
    assert specs[0]["unit"] == "Chrom" and specs[0]["tile"] == ch.captain_spawn


def test_deploying_someone_you_have_not_recruited_is_refused():
    run = started()
    ch = from_dict(CHAPTER)
    with pytest.raises(IllegalAction, match="not recruited"):
        run.prepare(ch, ["Chrom", "Frederick"])


def test_deploying_more_than_the_spawn_points_is_refused():
    run = started(("Chrom", "Robin"))
    run.append(A.recruited("Frederick", chapter="1"))
    ch = from_dict(CHAPTER)
    with pytest.raises(ChapterError, match="spawn"):
        run.prepare(ch, ["Chrom", "Robin", "Frederick", "Chrom"])


def test_a_prepared_deployment_is_accepted_by_the_battle_log():
    """The join that matters: run output feeds the battle log unchanged."""
    from fe2.log import Log
    from fe2.rules import Rules
    run = started()
    ch = from_dict(CHAPTER)
    log = Log(rules=Rules(ch.grid()))
    log.append(A.battle_started(chapter=ch.number, seed=1), source="authored")
    log.append(A.deployed(run.prepare(ch, ["Chrom", "Robin"])),
               source="authored")
    log.append(A.turn_began(1, "player"))
    st = log.state()
    assert st.unit("Chrom").pos == (0, 0) and st.unit("Chrom").hp == 20
    assert st.unit("Robin").reach == (1, 2)
    assert sorted(log.legal_actors()) == ["Chrom", "Robin"]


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
