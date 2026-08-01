"""The Avatar: the one character the run creates rather than receives.

Written before the implementation.

Everyone else is authored -- the game hands you Frederick at the same level
with the same lance every run, so recruitment is a lookup. The Avatar is the
exception: an Asset and a Flaw chosen once at creation shift its base stats,
its growth rates and its stat caps, and that choice belongs to the run.

So it is an entry. `avatar_created` sits at the head of the run log and the
modifiers are folded onto the neutral baseline when the Avatar is recruited,
in the same place the roster baseline is already stamped. The `recruited`
entry then holds finished numbers and replays without needing either the
roster or the modifier table -- the self-containment rule everything else
already follows.

The two golden cases below come from Serenes' own worked examples, which is
what makes them worth having: they check the column mapping of a table that is
mostly blank cells, and a mis-read column would be invisible in any single
stat.
"""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest  # noqa: E402

from fe2 import actions as A  # noqa: E402
from fe2.avatar import (AvatarError, apply_asset_flaw,  # noqa: E402
                        growth_modifiers, load_avatar)
from fe2.log import IllegalAction  # noqa: E402
from fe2.roster import roster_from_dict  # noqa: E402
from fe2.run import Run  # noqa: E402

TABLE = load_avatar()

# The neutral Avatar, from Serenes' base-stat table: Tactician, level 1.
AVATAR_SPEC = {
    "joins": {"chapter": "P", "condition": "start"},
    "level": 1, "class": "Tactician", "mov": 5, "movement_type": "foot",
    "stats": {"hp": 19, "str": 6, "mag": 5, "skl": 5, "spd": 6,
              "lck": 4, "def": 6, "res": 4},
    "growths": {"hp": 40, "str": 40, "mag": 35, "skl": 35, "spd": 35,
                "lck": 55, "def": 30, "res": 20},
    "ranks": {"sword": "E", "tome": "E"},
    "inventory": ["Thunder", "Bronze Sword"], "equipped": "Thunder",
    "skills": ["Veteran"],
}
ROSTER = {
    "schema": 2,
    "characters": {
        "Avatar": AVATAR_SPEC,
        "Chrom": {
            "joins": {"chapter": "P", "condition": "start"},
            "level": 1, "class": "Lord", "mov": 5,
            "stats": {"hp": 20, "str": 7, "mag": 1, "skl": 8, "spd": 8,
                      "lck": 5, "def": 7, "res": 1},
            "inventory": ["Falchion"], "equipped": "Falchion",
        },
    },
    "weapons": {"Thunder": {"reach": [1, 2]}, "Bronze Sword": {"reach": [1]},
                "Falchion": {"reach": [1]}},
}


def roster():
    d = tempfile.mkdtemp()
    path = os.path.join(d, "roster.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(ROSTER, fh)
    from fe2.roster import load_roster
    return load_roster(path)


def run_with_avatar(name="Robin", asset="spd", flaw="lck", gender="female"):
    run = Run(roster())
    run.append(A.avatar_created(name, gender=gender, asset=asset, flaw=flaw),
               source="authored")
    return run


# ------------------------------------------------ GOLDEN: Serenes' examples
def test_golden_the_worked_example_for_speed_asset_and_luck_flaw():
    """Straight out of the source, and the reason it is worth transcribing.

    The modifier grid is mostly blank cells, so a column read one place left
    would still produce plausible numbers. This is the check that it was not.
    """
    assert growth_modifiers(TABLE, asset="spd", flaw="lck") == {
        "str": -5, "mag": -5, "skl": 5, "spd": 15, "lck": -5}


def test_golden_strength_asset_and_resistance_flaw_shift_the_base_line():
    """"Picking Strength as your Asset and Resistance as your Flaw results in
    8 Strength and 3 Resistance." Neutral is 6 and 4."""
    stats, _ = apply_asset_flaw(
        TABLE, dict(AVATAR_SPEC["stats"]), dict(AVATAR_SPEC["growths"]),
        asset="str", flaw="res")
    assert stats["str"] == 8
    assert stats["res"] == 3
    assert stats["hp"] == 19            # untouched stats stay neutral


def test_hp_and_luck_move_the_base_line_by_their_own_amounts():
    """+5/-3 for HP, +4/-2 for Luck, +2/-1 for everything else."""
    hp_asset, _ = apply_asset_flaw(
        TABLE, dict(AVATAR_SPEC["stats"]), dict(AVATAR_SPEC["growths"]),
        asset="hp", flaw="lck")
    assert hp_asset["hp"] == 19 + 5
    assert hp_asset["lck"] == 4 - 2

    lck_asset, _ = apply_asset_flaw(
        TABLE, dict(AVATAR_SPEC["stats"]), dict(AVATAR_SPEC["growths"]),
        asset="lck", flaw="hp")
    assert lck_asset["lck"] == 4 + 4
    assert lck_asset["hp"] == 19 - 3


def test_the_base_line_moves_only_the_two_chosen_stats():
    """Growths spill onto neighbouring stats; base stats do not."""
    stats, _ = apply_asset_flaw(
        TABLE, dict(AVATAR_SPEC["stats"]), dict(AVATAR_SPEC["growths"]),
        asset="spd", flaw="lck")
    assert stats["spd"] == 6 + 2 and stats["lck"] == 4 - 2
    assert stats["skl"] == 5            # +5 growth, but no base change
    assert stats["str"] == 6


def test_growths_take_the_full_modifier():
    _, growths = apply_asset_flaw(
        TABLE, dict(AVATAR_SPEC["stats"]), dict(AVATAR_SPEC["growths"]),
        asset="spd", flaw="lck")
    assert growths["spd"] == 35 + 15
    assert growths["lck"] == 55 - 5
    assert growths["skl"] == 35 + 5
    assert growths["str"] == 40 - 5
    assert growths["hp"] == 40          # untouched


def test_every_asset_gives_fifteen_to_itself_and_five_to_two_others():
    """A shape check across all eight, so a single mistyped row shows up."""
    for stat in ("hp", "str", "mag", "skl", "spd", "lck", "def", "res"):
        asset = TABLE.growth["asset"][stat]
        flaw = TABLE.growth["flaw"][stat]
        own = 30 if stat == "hp" else 15
        assert asset[stat] == own, stat
        assert flaw[stat] == -(20 if stat == "hp" else 10), stat
        assert sorted(v for k, v in asset.items() if k != stat) == [5, 5], stat


# ------------------------------------------------------------- validation
def test_an_asset_cannot_also_be_the_flaw():
    with pytest.raises(AvatarError, match="both"):
        growth_modifiers(TABLE, asset="spd", flaw="spd")


def test_an_unknown_stat_is_refused():
    with pytest.raises(AvatarError, match="charisma"):
        growth_modifiers(TABLE, asset="charisma", flaw="lck")


def test_only_one_avatar_may_be_created_in_a_run():
    run = run_with_avatar()
    with pytest.raises(IllegalAction, match="already"):
        run.append(A.avatar_created("Robin", gender="male",
                                    asset="str", flaw="res"))


def test_the_avatar_must_be_created_before_it_is_recruited():
    run = Run(roster())
    with pytest.raises(IllegalAction, match="created|Avatar"):
        run.append(A.recruited("Robin", chapter="P"))


# ------------------------------------------------------------ through Run
def test_recruiting_the_avatar_stamps_the_modified_line():
    run = run_with_avatar(asset="spd", flaw="lck")
    run.append(A.recruited("Robin", chapter="P"))
    sheet = run.sheet("Robin")
    assert sheet.class_name == "Tactician"
    assert sheet.stats["spd"] == 8       # 6 + 2
    assert sheet.stats["lck"] == 2       # 4 - 2
    assert sheet.growths["spd"] == 50    # 35 + 15
    assert sheet.growths["str"] == 35    # 40 - 5


def test_the_entry_carries_the_finished_numbers():
    """A run that needs the modifier table to interpret is not a record."""
    run = run_with_avatar(asset="str", flaw="res")
    run.append(A.recruited("Robin", chapter="P"))
    payload = run.log.entries[-1].payload
    assert payload["stats"]["str"] == 8
    assert payload["stats"]["res"] == 3
    assert payload["growths"]["str"] == 55


def test_the_avatar_can_be_called_anything():
    """The log keys units by name, so a custom name has to work end to end."""
    run = run_with_avatar(name="Reflet")
    run.append(A.recruited("Reflet", chapter="P"))
    assert run.recruited() == ["Reflet"]
    assert run.sheet("Reflet").class_name == "Tactician"
    assert run.avatar().name == "Reflet"


def test_gender_is_recorded_even_though_nothing_reads_it_yet():
    """It decides which S-supports exist, so it belongs in the record now."""
    run = run_with_avatar(gender="male")
    assert run.avatar().gender == "male"


def test_a_normal_character_is_unaffected_by_the_avatars_choices():
    run = run_with_avatar(asset="str", flaw="res")
    run.append(A.recruited("Chrom", chapter="P"))
    assert run.sheet("Chrom").stats["str"] == 7      # neutral, as authored
    assert run.sheet("Chrom").stats["res"] == 1


def test_stat_caps_are_declared_unmodelled():
    """Asset and Flaw also shift maximum stat caps. fe2 has no caps at all."""
    assert any("cap" in note.lower() for note in TABLE.unmodelled)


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
