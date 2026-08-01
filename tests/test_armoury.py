"""The armoury: what each weapon actually does.

Written before the implementation.

Every number here is transcribed from Serenes Forest's Awakening weapon
tables. That matters more than usual, because `sql/seed.sql` claims to be
sourced from the same place and is not: it disagrees on Might, Hit, rank and
durability for most of the iron/steel tier. The last test in this file pins
the three weapons that made prototype 1's Premonition forecast wrong, so that
a future import cannot quietly reintroduce them.

The data file is a transcription and nothing more -- range bands are stored
as the source prints them ("1~2"), and turning that into a reach tuple is the
loader's job. Keeping interpretation out of the data file is what makes it
diffable against the page it came from.
"""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest  # noqa: E402

from fe2.armoury import (Armoury, ArmouryError, load_armoury,  # noqa: E402
                         armoury_from_dict)

ARMOURY = load_armoury()


# ------------------------------------------------------------------ loading
def test_the_armoury_covers_the_five_combat_weapon_types():
    """Staves and stones are deliberately absent -- see the module docstring."""
    assert {w.wtype for w in ARMOURY.all()} == {
        "sword", "lance", "axe", "bow", "tome"}


def test_a_weapon_the_armoury_does_not_know_is_refused_loudly():
    """A silent miss would make a bow forecast like a sword."""
    with pytest.raises(ArmouryError, match="Curtana"):
        ARMOURY.weapon("Curtana")


# --------------------------------------------------------- the Premonition
def test_the_premonition_weapons_are_what_the_game_publishes():
    thunder = ARMOURY.weapon("Thunder")
    assert (thunder.rank, thunder.mt, thunder.hit, thunder.crit) == ("E", 3, 80, 5)
    assert thunder.is_magic and thunder.reach == (1, 2)

    steel = ARMOURY.weapon("Steel Sword")
    assert (steel.rank, steel.mt, steel.hit) == ("C", 8, 90)
    assert not steel.is_magic and steel.reach == (1,)

    nosferatu = ARMOURY.weapon("Nosferatu")
    assert (nosferatu.rank, nosferatu.mt, nosferatu.hit) == ("D", 7, 65)
    assert nosferatu.reach == (1, 2)


def test_the_armoury_contradicts_prototype_1s_seed_data():
    """A regression pin on the numbers that made prototype 1 wrong.

    sql/seed.sql gave Thunder Mt 8, Nosferatu B-rank Mt 10 and Steel Sword
    Hit 80. Robin's Thunder against Validar's 12 Res came out at 10 damage
    instead of 5 -- double, on the only matchup that chapter has.
    """
    assert ARMOURY.weapon("Thunder").mt != 8          # seed.sql said 8
    assert ARMOURY.weapon("Nosferatu").rank != "B"    # seed.sql said B
    assert ARMOURY.weapon("Nosferatu").mt != 10       # seed.sql said 10
    assert ARMOURY.weapon("Steel Sword").hit != 80    # seed.sql said 80


# ------------------------------------------------------------ range bands
def test_a_range_band_becomes_the_tiles_a_weapon_strikes_at():
    assert ARMOURY.weapon("Iron Sword").reach == (1,)
    assert ARMOURY.weapon("Javelin").reach == (1, 2)
    assert ARMOURY.weapon("Iron Bow").reach == (2,)          # bows cannot melee
    assert ARMOURY.weapon("Longbow").reach == (2, 3)
    assert ARMOURY.weapon("Mire").reach == (3, 4, 5, 6, 7, 8, 9, 10)


def test_min_and_max_range_come_from_the_same_band():
    bow = ARMOURY.weapon("Iron Bow")
    assert (bow.min_range, bow.max_range) == (2, 2)
    mire = ARMOURY.weapon("Mire")
    assert (mire.min_range, mire.max_range) == (3, 10)


# ------------------------------------------------------------- properties
def test_a_brave_weapon_is_marked_brave():
    """'2 consecutive attacks' is a doubling of the attack, not of the round."""
    assert ARMOURY.weapon("Brave Sword").is_brave
    assert ARMOURY.weapon("Eirika's Blade").is_brave   # brave without the name
    assert ARMOURY.weapon("Waste").is_brave
    assert not ARMOURY.weapon("Silver Sword").is_brave


def test_a_weapon_that_counts_as_magic_targets_resistance():
    assert ARMOURY.weapon("Levin Sword").is_magic     # a sword that hits Res
    assert ARMOURY.weapon("Bolt Axe").is_magic
    assert ARMOURY.weapon("Shockstick").is_magic
    assert not ARMOURY.weapon("Killing Edge").is_magic
    assert ARMOURY.weapon("Fire").is_magic            # every tome


def test_effectiveness_is_recorded_as_the_source_prints_it():
    assert ARMOURY.weapon("Hammer").effective == ("armour",)
    assert ARMOURY.weapon("Wyrmslayer").effective == ("dragon",)
    assert ARMOURY.weapon("Iron Bow").effective == ("flying",)
    # Two tags on one weapon, which the flat seed column could not express.
    assert ARMOURY.weapon("Rapier").effective == ("beast", "armour")
    assert ARMOURY.weapon("Silver Sword").effective == ()


def test_a_draining_weapon_is_marked_as_one():
    """Parsed from a flag, not from prose in the note field."""
    assert ARMOURY.weapon("Nosferatu").drains
    assert ARMOURY.weapon("Aversa's Night").drains
    assert not ARMOURY.weapon("Flux").drains
    assert not ARMOURY.weapon("Thunder").drains


def test_an_unbreakable_weapon_has_no_use_count():
    """Falchion's durability is printed as a dash, not as a number.

    Nothing may substitute a plausible integer for it -- that is the mistake
    the whole project is organised against.
    """
    assert ARMOURY.weapon("Falchion").uses is None
    assert ARMOURY.weapon("Iron Sword").uses == 40


# -------------------------------------------------------------- validation
def test_a_weapon_missing_its_might_is_refused_at_load():
    bad = {"schema": 1, "weapons": {
        "Broken": {"wtype": "sword", "rank": "E", "hit": 90, "rng": "1"}}}
    with pytest.raises(ArmouryError, match="Broken.*mt|mt.*Broken"):
        armoury_from_dict(bad)


def test_an_unreadable_range_band_is_refused_at_load():
    bad = {"schema": 1, "weapons": {
        "Odd": {"wtype": "sword", "rank": "E", "mt": 5, "hit": 90,
                "crit": 0, "rng": "near"}}}
    with pytest.raises(ArmouryError, match="range|rng|near"):
        armoury_from_dict(bad)


def test_an_unknown_weapon_type_is_refused_at_load():
    """A typo'd wtype would silently opt a weapon out of the weapon triangle."""
    bad = {"schema": 1, "weapons": {
        "Odd": {"wtype": "swrod", "rank": "E", "mt": 5, "hit": 90,
                "crit": 0, "rng": "1"}}}
    with pytest.raises(ArmouryError, match="swrod"):
        armoury_from_dict(bad)


def test_the_schema_is_checked():
    with pytest.raises(ArmouryError, match="schema"):
        armoury_from_dict({"schema": 99, "weapons": {}})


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
