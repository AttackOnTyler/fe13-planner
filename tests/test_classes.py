"""Class growth rates, and the roster import they complete.

Written before the implementation.

    "These growth rates are added to the class growth rates to obtain the
     characters' full growth rates."

So a growth rate is a sum of two authored tables, and neither is useful alone.
Both are transcriptions; `scratchpad` holds the pasted source and the audit
that re-parses it, the same arrangement the armoury import used.

Two properties of the class table that will bite anyone who assumes otherwise:

  * **There is no Luck column.** Classes grant no Luck growth at all, so a
    character's Luck growth is entirely their own. A loader that filled a
    missing column with a plausible number would be inventing one.
  * **Several rows cover two classes** ("Lord, Great Lord", "Wyvern
    Rider/Lord", "War Monk/Cleric"). They are expanded, because a promotion
    that shares a growth row today may not tomorrow and a shared key cannot
    express the difference.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest  # noqa: E402

from fe2.classes import ClassError, load_classes  # noqa: E402
from fe2.roster import load_roster  # noqa: E402

CLASSES = load_classes()
ROSTER = load_roster()


# ------------------------------------------------------------ class growths
def test_the_grouped_rows_are_expanded_into_each_class():
    for name in ("Lord", "Great Lord", "Wyvern Rider", "Wyvern Lord",
                 "War Monk", "War Cleric", "Mercenary", "Hero",
                 "Priest", "Cleric", "Mage", "Sage"):
        assert CLASSES.knows(name), name
    assert CLASSES.growths("Lord") == CLASSES.growths("Great Lord")


def test_classes_grant_no_luck_growth():
    """The source table has no Luck column, so Luck is entirely the character's."""
    for name in CLASSES.names():
        assert CLASSES.growths(name).get("lck", 0) == 0, name


def test_a_few_rows_read_off_the_source():
    assert CLASSES.growths("Tactician") == {
        "hp": 40, "str": 15, "mag": 15, "skl": 15, "spd": 15,
        "lck": 0, "def": 10, "res": 10}
    assert CLASSES.growths("General")["def"] == 15
    assert CLASSES.growths("Sorcerer")["str"] == 0
    assert CLASSES.growths("Dancer")["skl"] == 25


def test_taguel_is_split_by_gender_and_says_so():
    """The source gives Taguel two rows; the Pair Up table has only one key."""
    assert CLASSES.growths("Taguel (M)")["str"] == 20
    assert CLASSES.growths("Taguel (F)")["str"] == 15
    assert any("Taguel" in note for note in CLASSES.unmodelled)


def test_an_unknown_class_is_refused_loudly():
    with pytest.raises(ClassError, match="Dracoknight"):
        CLASSES.growths("Dracoknight")


# ------------------------------------------------- character growths + class
def test_a_full_growth_rate_is_the_two_tables_added():
    """Chrom the Lord: his own 45/40/10/40/40/70/35/20 plus the Lord row."""
    full = CLASSES.full_growths(ROSTER.character("Chrom")["growths"], "Lord")
    assert full["hp"] == 45 + 40
    assert full["str"] == 40 + 20
    assert full["mag"] == 10 + 0
    assert full["lck"] == 70          # class contributes nothing
    assert full["res"] == 20 + 5


# ------------------------------------------------------------- the roster
def test_every_character_from_the_growth_table_is_present():
    everyone = set(ROSTER.characters) | set(ROSTER.children)
    assert len(everyone) == 49
    for name in ("Avatar", "Chrom", "Frederick", "Donnel", "Lon'qu", "Say'ri",
                 "Tiki", "Priam", "Aversa", "Lucina", "Morgan", "Nah"):
        assert name in everyone, name


def test_children_are_kept_apart_from_the_adults():
    """Their listed stats are inheritance modifiers, not stats.

    "The children's actual growth rates = (Father's + Mother's + Child's
    absolute) / 3", and their base stats are added to what they inherit. A
    reader who took Lucina's 12 HP for a stat line would be badly wrong.
    """
    assert "Lucina" in ROSTER.children
    assert "Lucina" not in ROSTER.characters
    assert ROSTER.children["Lucina"]["stats"]["hp"] == 12
    assert any("inherit" in n.lower() for n in ROSTER.unmodelled)


def test_growth_rates_came_across_for_everyone():
    for name, spec in {**ROSTER.characters, **ROSTER.children}.items():
        assert set(spec["growths"]) == {"hp", "str", "mag", "skl", "spd",
                                        "lck", "def", "res"}, name
    assert ROSTER.character("Tiki")["growths"]["hp"] == 80
    assert ROSTER.character("Emmeryn")["growths"]["mag"] == 55


def test_a_skill_or_stone_bonus_is_not_folded_into_the_base_stat():
    """Virion's Skill reads 9+2: 9 is the stat, +2 is his Skill +2 skill.

    Adding them would double-count the moment skills are modelled, so the
    displayed total is recorded separately from the raw line.
    """
    virion = ROSTER.character("Virion")
    assert virion["stats"]["skl"] == 9
    assert virion["displayed_bonus"]["skl"] == 2
    nowi = ROSTER.character("Nowi")
    assert nowi["stats"]["str"] == 4          # Dragonstone adds the +8
    assert nowi["displayed_bonus"]["def"] == 10


def test_lunatic_stat_lines_are_carried_because_that_is_what_is_played():
    """Several units are stronger on Hard and Lunatic; the run is Lunatic+."""
    assert ROSTER.stats_for("Say'ri", "normal")["spd"] == 26
    assert ROSTER.stats_for("Say'ri", "hard")["spd"] == 27
    assert ROSTER.stats_for("Say'ri", "lunatic")["spd"] == 29
    # Someone with no variant listed reads the same on every difficulty.
    assert ROSTER.stats_for("Chrom", "lunatic") == ROSTER.stats_for("Chrom",
                                                                    "normal")


def test_the_six_characters_with_no_base_stats_are_named_not_guessed():
    """Gangrel, Walhart and the rest appear in the growth table only."""
    missing = ROSTER.without_base_stats()
    assert set(missing) == {"Gangrel", "Walhart", "Emmeryn", "Yenfay",
                            "Aversa", "Priam"}


def test_nobodys_join_chapter_was_invented():
    """The pasted tables never said when anyone joins, so nothing claims to.

    A plausible chapter number here would be exactly the v1 mistake, and it
    would be invisible until a run refused a recruit for the wrong reason.
    """
    unknown = ROSTER.without_join_chapter()
    assert "Chrom" in unknown and "Frederick" in unknown
    assert ROSTER.joins_at("Chrom") == ("", "start")


def test_the_avatar_survived_the_import_intact():
    avatar = ROSTER.character("Avatar")
    assert avatar["class"] == "Tactician"
    assert avatar["stats"] == {"hp": 19, "str": 6, "mag": 5, "skl": 5,
                               "spd": 6, "lck": 4, "def": 6, "res": 4}
    assert avatar["growths"]["lck"] == 55
    assert avatar["joins"]["chapter"] == "P"     # the one we do know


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
