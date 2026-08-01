"""Pair Up: two different bonus systems that prototype 1 ran together.

Written before the implementation.

The autopsy names this as a place a wrong decision shipped, so the split is
asserted before anything else:

  * **Pair Up stat bonus** -- from the partner *riding inside you*. Their
    class row, plus a threshold bonus on their raw stats, plus their support
    level. Modifies Str/Mag/Skl/Spd/Lck/Def/Res/Mov on the lead. Never HP.
  * **Dual Support bonus** -- Hit/Avoid/Crit/Crit-avoid, from a support
    *rank* that counts the riding partner AND every adjacent ally. A
    different table, a different trigger, and it applies with nobody riding
    at all.

Dual Strike and Dual Guard are the other half of Pair Up and are deliberately
out of this slice: they are dice, and the forecast screen cannot show them, so
they cannot be checked the way everything here can.
"""
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest  # noqa: E402

from fe2 import actions as A  # noqa: E402
from fe2.armoury import load_armoury  # noqa: E402
from fe2.forecast import forecast  # noqa: E402
from fe2.log import Log  # noqa: E402
from fe2.pairup import (CLASS_PAIRUP_BONUS, MAX_SUPPORT_RANK,  # noqa: E402
                        dual_support, pair_up_bonus, stat_threshold_bonus,
                        support_rank)

ARM = load_armoury()

ROBIN = {"unit": "Robin", "side": "player", "tile": (3, 4), "hp": 38,
         "weapon": "Thoron", "reach": [1, 2], "class_name": "Tactician",
         "ranks": {"tome": "B", "sword": "C"},
         "stats": {"str": 16, "mag": 14, "skl": 15, "spd": 15, "lck": 14,
                   "def": 15, "res": 17}}
CHROM = {"unit": "Chrom", "side": "player", "tile": (2, 5), "hp": 41,
         "weapon": "Falchion", "reach": [1], "class_name": "Lord",
         "ranks": {"sword": "B"},
         "stats": {"str": 20, "mag": 3, "skl": 17, "spd": 15, "lck": 18,
                   "def": 20, "res": 14}}
VALIDAR = {"unit": "Validar", "side": "enemy", "tile": (5, 4), "hp": 39,
           "weapon": "Grima's Truth", "reach": [1, 2], "mov": 0,
           "class_name": "Sorcerer", "ranks": {"tome": "A"},
           "stats": {"str": 5, "mag": 21, "skl": 15, "spd": 13, "lck": 12,
                     "def": 15, "res": 12}}


def board(*specs):
    log = Log()
    log.append(A.battle_started(chapter="P", seed=1), source="authored")
    log.append(A.deployed(list(specs)), source="authored")
    log.append(A.turn_began(1, "player"))
    return log


def paired(*specs, rider="Chrom", lead="Robin"):
    """`rider` climbs into `lead`; the lead keeps the tile and leads."""
    log = board(*specs)
    st = log.state()
    st.unit(rider).riding_with = lead
    st.unit(lead).carrying = rider
    st.unit(rider).pos = st.unit(lead).pos
    return st


# --------------------------------------------------------- the bonus tables
def test_the_threshold_bonus_steps_at_ten_twenty_and_thirty():
    assert [stat_threshold_bonus(v) for v in (0, 9, 10, 19, 20, 29, 30, 45)] \
        == [0, 0, 1, 1, 2, 2, 3, 3]


def test_the_support_level_only_lifts_stats_the_class_already_grants():
    """Serenes' own worked example, and the subtlety most likely to be missed.

    An A-support Grandmaster gives +2 to Str/Mag/Skl/Spd from the level but
    nothing to Lck/Def/Res, because the class row is zero there.
    """
    flat = {s: 0 for s in ("str", "mag", "skl", "spd", "lck", "def", "res")}
    none = pair_up_bonus(flat, "Grandmaster", "none")
    a_rank = pair_up_bonus(flat, "Grandmaster", "A")
    assert none == {"str": 2, "mag": 2, "skl": 2, "spd": 2}
    assert a_rank == {"str": 4, "mag": 4, "skl": 4, "spd": 4}
    assert "lck" not in a_rank and "def" not in a_rank


def test_pair_up_never_grants_hp():
    rich = {s: 40 for s in ("str", "mag", "skl", "spd", "lck", "def", "res")}
    assert "hp" not in pair_up_bonus(rich, "General", "S")


def test_movement_is_granted_by_class_but_never_lifted_by_support_level():
    flat = {s: 40 for s in ("str", "mag", "skl", "spd", "lck", "def", "res")}
    for level in ("none", "C", "A", "S"):
        assert pair_up_bonus(flat, "Great Knight", level)["mov"] == 1


def test_the_port_agrees_with_the_sourced_table():
    """Against feaw/pairup.py, which carries the Serenes citation."""
    from feaw.pairup import pair_up_bonus as sourced

    rng = random.Random(20260801)
    for class_name in CLASS_PAIRUP_BONUS:
        for level in ("none", "C", "B", "A", "S"):
            for _ in range(4):
                stats = {s: rng.randint(0, 40) for s in
                         ("str", "mag", "skl", "spd", "lck", "def", "res")}
                mine = pair_up_bonus(stats, class_name, level)
                theirs = sourced({**stats, "mov": 0}, class_name, level)
                assert mine == theirs, (class_name, level, stats)


# ------------------------------------------------------------ Dual Support
def test_an_adjacent_ally_gives_dual_support_with_nobody_riding():
    """The bonus the user's own reading was careful to rule out.

    Dual Support is not Pair Up. Standing next to someone grants it.
    """
    st = board(ROBIN, dict(CHROM, tile=(3, 5)), VALIDAR).state()
    assert support_rank(st, st.unit("Robin"), (3, 4)) == 1
    # Not adjacent to the tile actually being proposed.
    assert support_rank(st, st.unit("Robin"), (0, 0)) == 0


def test_the_riding_partner_and_adjacent_allies_both_count():
    st = paired(ROBIN, CHROM, VALIDAR)
    assert support_rank(st, st.unit("Robin"), (3, 4)) == 1     # the rider
    # A third unit standing alongside adds its own rank on top.
    log = board(ROBIN, CHROM, VALIDAR,
                dict(ROBIN, unit="Lissa", tile=(3, 5), class_name="Cleric"))
    st2 = log.state()
    st2.unit("Chrom").riding_with = "Robin"
    st2.unit("Robin").carrying = "Chrom"
    assert support_rank(st2, st2.unit("Robin"), (3, 4)) == 2


def test_support_rank_is_capped():
    assert dual_support(MAX_SUPPORT_RANK) == (20, 20, 20, 20)
    assert dual_support(0) == (0, 0, 0, 0)
    assert dual_support(1) == (10, 0, 0, 0)   # hit first, avoid not yet


def test_an_enemy_standing_alongside_grants_nothing():
    st = board(ROBIN, dict(VALIDAR, tile=(3, 5))).state()
    assert support_rank(st, st.unit("Robin"), (3, 4)) == 0


# ------------------------------------------------- through the forecast
def test_pairing_leaves_the_solo_numbers_untouched_when_nobody_rides():
    """The golden readings must survive this slice unchanged."""
    fc = forecast(board(ROBIN, VALIDAR).state(), "Robin", "Validar",
                  armoury=ARM)
    assert (fc.attacker.damage, fc.attacker.hit, fc.attacker.crit) == (17, 74, 5)
    assert (fc.defender.damage, fc.defender.hit, fc.defender.crit) == (18, 84, 0)


def test_chrom_riding_robin_makes_robin_double():
    """PREDICTION, not yet checked against the game.

    Chrom is a Lord: +3 Spd from the class row, +1 more from the threshold on
    his own 15 Speed. Robin goes 15 -> 19 against Validar's 13, which crosses
    the doubling threshold. Pair Up turning one attack into two is the whole
    reason it decides fights.
    """
    st = paired(ROBIN, CHROM, VALIDAR)
    fc = forecast(st, "Robin", "Validar", armoury=ARM)
    assert fc.attacker.doubles and fc.attacker.attacks == 2
    assert fc.attacker.hit == 88          # 78 from stats, +10 Dual Support
    assert fc.attacker.crit == 6
    assert fc.attacker.damage == 17       # Magic is untouched by a Lord


def test_the_rider_also_protects_the_lead():
    """Chrom's Def and Res thresholds cut what Validar gets through."""
    solo = forecast(board(ROBIN, VALIDAR).state(), "Robin", "Validar",
                    armoury=ARM)
    duo = forecast(paired(ROBIN, CHROM, VALIDAR), "Robin", "Validar",
                   armoury=ARM)
    assert solo.defender.damage == 18
    assert duo.defender.damage == 17      # Robin's Res 17 -> 18
    assert duo.defender.hit < solo.defender.hit    # and harder to land


def test_pair_up_is_no_longer_declared_unmodelled():
    duo = forecast(paired(ROBIN, CHROM, VALIDAR), "Robin", "Validar",
                   armoury=ARM)
    assert not any("Pair Up stat bonus" in n for n in duo.unmodelled)
    # Dual Strike and Dual Guard are still out, and must still say so.
    assert any("Dual Strike" in n for n in duo.unmodelled)


def test_movement_from_a_rider_is_declared_unmodelled():
    """A Great Knight grants +1 Mov, and fe2.rules does not know it yet."""
    knight = dict(CHROM, unit="Frederick", class_name="Great Knight")
    st = paired(ROBIN, knight, VALIDAR, rider="Frederick")
    fc = forecast(st, "Robin", "Validar", armoury=ARM)
    assert any("Mov" in n or "movement" in n.lower() for n in fc.unmodelled)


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
