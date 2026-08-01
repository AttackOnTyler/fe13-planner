"""The battle forecast: the four numbers the game prints before you commit.

Written before the implementation.

This is the one layer with a free oracle. The game's forecast screen shows
Hit, Damage, Crit and doubling for every matchup, so each of these is a
labelled test case rather than the model agreeing with itself.

Two things are being tested and they are different:

  * that the *formulas* were ported faithfully out of feaw/combat.py --
    `test_the_port_agrees_with_the_sourced_resolver` drives both
    implementations over hundreds of generated stat lines and demands they
    agree exactly. A transcription slip in the port cannot survive it.
  * that the *numbers* match the real game -- which only the forecast screen
    can settle, and which the Premonition test below is staged for.

What the forecast deliberately refuses to guess is listed on `unmodelled`.
A number that silently ignores a Pair Up bonus is worse than one that says it
is ignoring it.
"""
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest  # noqa: E402

from fe2 import actions as A  # noqa: E402
from fe2.armoury import load_armoury  # noqa: E402
from fe2.forecast import ForecastError, forecast  # noqa: E402
from fe2.log import Log  # noqa: E402
from fe2.rules import Grid, Terrain  # noqa: E402

ARM = load_armoury()

# The real Premonition lines, as recorded in prototype 1's database.
ROBIN = {"unit": "Robin", "side": "player", "tile": (2, 3), "hp": 38,
         "weapon": "Thunder", "reach": [1, 2],
         "stats": {"str": 16, "mag": 14, "skl": 15, "spd": 15, "lck": 14,
                   "def": 15, "res": 17}}
CHROM = {"unit": "Chrom", "side": "player", "tile": (1, 4), "hp": 41,
         "weapon": "Steel Sword", "reach": [1],
         "stats": {"str": 20, "mag": 3, "skl": 17, "spd": 15, "lck": 18,
                   "def": 20, "res": 14}}
VALIDAR = {"unit": "Validar", "side": "enemy", "tile": (4, 3), "hp": 39,
           "weapon": "Nosferatu", "reach": [1, 2], "mov": 0,
           "stats": {"str": 5, "mag": 21, "skl": 15, "spd": 13, "lck": 12,
                     "def": 15, "res": 12}}


def board(*specs):
    log = Log()
    log.append(A.battle_started(chapter="P", seed=1), source="authored")
    log.append(A.deployed(list(specs)), source="authored")
    log.append(A.turn_began(1, "player"))
    return log.state()


# ------------------------------------------------- GOLDEN: read off the game
# Transcribed from the battle forecast screen on 2026-08-01, Premonition,
# Robin unpaired and with no ally adjacent. These are observations, not
# predictions: if the model stops reproducing them the model is wrong.
#
#   Robin / Thoron        HP 38  Atk 17  Hit 74  Crit 5
#   Validar / Grima's Truth HP 39  Atk 18  Hit 84  Crit 0
#   Robin / Steel Sword   HP 38  Atk 10  Hit 94  Crit 0
#   Validar / Grima's Truth HP 39  Atk 18  Hit 84  Crit 0
#
# NOTE the screen labels damage "Atk". It is not attack power -- it is attack
# power minus the defender's Def or Res, which is what `Side.damage` holds.
GOLD_ROBIN = {"unit": "Robin", "side": "player", "tile": (3, 4), "hp": 38,
              "weapon": "Thoron", "reach": [1, 2],
              "ranks": {"tome": "B", "sword": "C"},
              "stats": {"str": 16, "mag": 14, "skl": 15, "spd": 15,
                        "lck": 14, "def": 15, "res": 17}}
GOLD_VALIDAR = {"unit": "Validar", "side": "enemy", "tile": (5, 4), "hp": 39,
                "weapon": "Grima's Truth", "reach": [1, 2], "mov": 0,
                "ranks": {"tome": "A"},
                "stats": {"str": 5, "mag": 21, "skl": 15, "spd": 13,
                          "lck": 12, "def": 15, "res": 12}}


def test_golden_robin_with_thoron_against_validar():
    fc = forecast(board(GOLD_ROBIN, GOLD_VALIDAR), "Robin", "Validar",
                  armoury=ARM)
    assert (fc.attacker.damage, fc.attacker.hit, fc.attacker.crit) == (17, 74, 5)
    assert (fc.defender.damage, fc.defender.hit, fc.defender.crit) == (18, 84, 0)
    assert not fc.attacker.doubles and not fc.defender.doubles


def test_golden_robin_swapping_to_the_steel_sword():
    """The same decision the game offers: which weapon do I equip?"""
    sword = dict(GOLD_ROBIN, weapon="Steel Sword", reach=[1])
    fc = forecast(board(sword, dict(GOLD_VALIDAR, tile=(4, 4))),
                  "Robin", "Validar", armoury=ARM)
    assert (fc.attacker.damage, fc.attacker.hit, fc.attacker.crit) == (10, 94, 0)
    assert (fc.defender.damage, fc.defender.hit, fc.defender.crit) == (18, 84, 0)


def test_the_golden_numbers_pin_the_weapon_rank_bonus_table():
    """The screen is what fixes Validar's rank; nothing else could.

    Grima's Truth at tome C would read Atk 17 / Hit 79 and at B, Atk 17 /
    Hit 84. Only A produces the 18 / 84 the game printed. That is a deduction
    from Robin's Res being 17 -- B rank with Res 16 would read the same, so
    the pair is what is pinned, not the rank alone.
    """
    for rank, expected in (("C", (17, 79)), ("B", (17, 84)), ("A", (18, 84))):
        foe = dict(GOLD_VALIDAR, ranks={"tome": rank})
        fc = forecast(board(GOLD_ROBIN, foe), "Robin", "Validar", armoury=ARM)
        assert (fc.defender.damage, fc.defender.hit) == expected, rank


def test_grimas_truth_does_not_drain():
    """Validar's tome is not Nosferatu, and takes nothing back."""
    assert not ARM.weapon("Grima's Truth").drains
    fc = forecast(board(GOLD_ROBIN, GOLD_VALIDAR), "Validar", "Robin",
                  armoury=ARM)
    assert fc.attacker.drain == 0


# ------------------------------------------------------------ the oracle
def test_the_forecast_reproduces_the_premonition_matchup():
    """Robin against Validar, the only engagement that chapter offers.

    Staged against the game's forecast screen. Weapon ranks are unknown and
    treated as E, which is a floor -- a real C-rank tome adds Might on top,
    and `unmodelled` says so.
    """
    st = board(ROBIN, VALIDAR)
    fc = forecast(st, "Robin", "Validar", armoury=ARM)
    assert fc.range == 2
    assert fc.attacker.hit == 84
    assert fc.attacker.damage == 5
    assert fc.attacker.crit == 0
    assert fc.attacker.attacks == 1          # 15 Spd against 13 does not double


def test_chrom_is_the_one_who_can_actually_hurt_validar():
    st = board(CHROM, dict(VALIDAR, tile=(2, 4)))
    fc = forecast(st, "Chrom", "Validar", armoury=ARM)
    assert fc.attacker.hit == 99
    assert fc.attacker.damage == 13


def test_the_counter_is_the_other_half_of_the_screen():
    """The forecast shows both sides, because that is the decision."""
    st = board(ROBIN, VALIDAR)
    fc = forecast(st, "Robin", "Validar", armoury=ARM)
    assert fc.defender is not None
    assert fc.defender.unit == "Validar"
    assert fc.defender.damage == 11          # Nosferatu Mt 7 + 21 Mag - 17 Res
    assert fc.defender.hit == 64


def test_a_forecast_is_taken_from_the_tile_you_propose_to_stand_on():
    """Found by playing it, not by a unit test.

    A forecast is a question about a move you have NOT made -- the screen
    appears after you pick the destination and before you commit. Staging a
    move never touches the log, so the attacker's position in `state` is
    still where they started. Reading the range from there made every attack
    that required walking first raise "cannot reach", which is every real
    attack in the game.
    """
    far = dict(VALIDAR, tile=(8, 3))
    st = board(ROBIN, far)                     # Robin starts at (2,3)
    with pytest.raises(ForecastError, match="reach"):
        forecast(st, "Robin", "Validar", armoury=ARM)

    fc = forecast(st, "Robin", "Validar", armoury=ARM, from_tile=(6, 3))
    assert fc.range == 2
    assert fc.attacker.hit == 84               # same matchup, legal position


def test_the_proposed_tile_decides_whose_terrain_applies():
    """Standing in the fort is what earns its Avoid, not having started there."""
    grid = Grid.blank(10, 10)
    grid.tiles[(6, 3)] = Terrain("fort", {"foot": 1}, def_bonus=2, avo_bonus=20)
    st = board(ROBIN, dict(VALIDAR, tile=(8, 3)))
    fc = forecast(st, "Robin", "Validar", armoury=ARM, grid=grid,
                  from_tile=(6, 3))
    # Robin's own tile does not change her Hit; it changes Validar's counter.
    assert fc.attacker.hit == 84
    assert fc.defender.hit == 64 - 20


def test_a_defender_that_cannot_reach_back_does_not_counter():
    """A bow at range 2 against a sword is the whole reason range matters."""
    archer = {"unit": "Archer", "side": "player", "tile": (0, 0), "hp": 25,
              "weapon": "Iron Bow", "reach": [2],
              "stats": {"str": 10, "mag": 0, "skl": 10, "spd": 10, "lck": 5,
                        "def": 7, "res": 3}}
    swordsman = {"unit": "Thug", "side": "enemy", "tile": (2, 0), "hp": 25,
                 "weapon": "Iron Sword", "reach": [1],
                 "stats": {"str": 10, "mag": 0, "skl": 8, "spd": 8, "lck": 2,
                           "def": 6, "res": 0}}
    fc = forecast(board(archer, swordsman), "Archer", "Thug", armoury=ARM)
    assert fc.range == 2
    assert fc.defender is None


# --------------------------------------------------------------- doubling
def test_doubling_needs_five_more_speed():
    fast = dict(ROBIN, stats=dict(ROBIN["stats"], spd=18))
    slow = dict(VALIDAR, tile=(3, 3), stats=dict(VALIDAR["stats"], spd=13))
    fc = forecast(board(fast, slow), "Robin", "Validar", armoury=ARM)
    assert fc.attacker.doubles and fc.attacker.attacks == 2

    marginal = dict(ROBIN, stats=dict(ROBIN["stats"], spd=17))
    fc = forecast(board(marginal, slow), "Robin", "Validar", armoury=ARM)
    assert not fc.attacker.doubles and fc.attacker.attacks == 1


def test_a_brave_weapon_strikes_twice_and_four_times_when_doubling():
    """Awakening's Brave weapons double the *attack*, not the round."""
    brave = dict(CHROM, weapon="Brave Sword",
                 stats=dict(CHROM["stats"], spd=15))
    slow = dict(VALIDAR, tile=(2, 4), stats=dict(VALIDAR["stats"], spd=13))
    assert forecast(board(brave, slow), "Chrom", "Validar",
                    armoury=ARM).attacker.attacks == 2

    faster = dict(brave, stats=dict(CHROM["stats"], spd=20))
    fc = forecast(board(faster, slow), "Chrom", "Validar", armoury=ARM)
    assert fc.attacker.doubles and fc.attacker.attacks == 4


# ------------------------------------------------------------ modifiers
def test_an_effective_weapon_triples_its_might():
    """Not the whole attack -- only the weapon's own Might is multiplied."""
    plain = dict(CHROM, weapon="Iron Sword")
    dragon = dict(VALIDAR, tile=(2, 4), tags=["dragon"])
    normal = forecast(board(plain, dragon), "Chrom", "Validar",
                      armoury=ARM).attacker.damage
    slayer = dict(CHROM, weapon="Wyrmslayer")
    effective = forecast(board(slayer, dragon), "Chrom", "Validar",
                         armoury=ARM).attacker.damage
    # Iron Sword Mt 5 -> 20+5-15 = 10. Wyrmslayer Mt 8 tripled -> 20+24-15 = 29.
    assert normal == 10
    assert effective == 29


def test_terrain_raises_the_defenders_avoid_and_defence():
    grid = Grid.blank(6, 6)
    grid.tiles[(4, 3)] = Terrain("fort", {"foot": 1}, def_bonus=2, avo_bonus=20)
    st = board(ROBIN, VALIDAR)
    bare = forecast(st, "Robin", "Validar", armoury=ARM)
    forted = forecast(st, "Robin", "Validar", armoury=ARM, grid=grid)
    assert forted.attacker.hit == bare.attacker.hit - 20
    assert forted.attacker.damage == bare.attacker.damage - 2


def test_the_weapon_triangle_swings_with_the_advantaged_units_rank():
    """An E-rank sword against an axe gets Hit only -- no Might at all."""
    swords = {"unit": "S", "side": "player", "tile": (0, 0), "hp": 30,
              "weapon": "Iron Sword", "reach": [1],
              "stats": {"str": 10, "mag": 0, "skl": 5, "spd": 5, "lck": 5,
                        "def": 5, "res": 5}}
    # Evasive on purpose: at low Avoid both readings clamp at 100 Hit and the
    # swing is invisible.
    axes = {"unit": "A", "side": "enemy", "tile": (1, 0), "hp": 30,
            "weapon": "Iron Axe", "reach": [1],
            "stats": {"str": 10, "mag": 0, "skl": 5, "spd": 20, "lck": 10,
                      "def": 5, "res": 5}}
    at_e = forecast(board(swords, axes), "S", "A", armoury=ARM)
    at_a = forecast(board(dict(swords, ranks={"sword": "A"}), axes),
                    "S", "A", armoury=ARM)
    assert at_a.attacker.hit - at_e.attacker.hit == 10   # +5 hit -> +15 hit
    assert at_a.attacker.damage > at_e.attacker.damage   # A rank grants Might


def test_hawkeye_never_misses():
    """A Lunatic+ skill that removes the hit check entirely."""
    sniper = dict(VALIDAR, tile=(3, 3), skills=["Hawkeye"])
    fc = forecast(board(ROBIN, sniper), "Validar", "Robin", armoury=ARM)
    assert fc.attacker.hit == 100
    assert fc.attacker.true_hit == 1.0


def test_true_hit_is_the_two_roll_probability_not_the_displayed_one():
    """The number the screen does NOT show, and the one survival depends on."""
    fc = forecast(board(ROBIN, VALIDAR), "Robin", "Validar", armoury=ARM)
    assert fc.attacker.hit == 84
    assert fc.attacker.true_hit > 0.94       # 2RN inflates high displayed hit
    assert fc.attacker.true_hit < 1.0


# ------------------------------------------------------------- honesty
def test_unknown_weapon_ranks_are_declared_rather_than_assumed():
    fc = forecast(board(ROBIN, VALIDAR), "Robin", "Validar", armoury=ARM)
    assert any("rank" in note for note in fc.unmodelled)


def test_pair_up_is_declared_unmodelled_rather_than_silently_ignored():
    st = board(ROBIN, dict(CHROM, tile=(2, 3)), VALIDAR)
    st.unit("Chrom").riding_with = "Robin"
    st.unit("Robin").carrying = "Chrom"
    fc = forecast(st, "Robin", "Validar", armoury=ARM)
    assert any("pair" in note.lower() for note in fc.unmodelled)


def test_a_weapon_whose_effect_is_not_modelled_says_so():
    """Mire cannot double and negates procs. Neither is implemented."""
    mage = dict(ROBIN, weapon="Mire", reach=[3, 4, 5, 6, 7, 8, 9, 10])
    fc = forecast(board(mage, dict(VALIDAR, tile=(6, 3))), "Robin", "Validar",
                  armoury=ARM)
    assert any("Mire" in note for note in fc.unmodelled)


def test_the_forecast_shows_what_a_draining_weapon_will_recover():
    """Half the damage dealt, back to the wielder -- the number that decides
    whether an attack is worth making against Validar at all."""
    fc = forecast(board(ROBIN, VALIDAR), "Validar", "Robin", armoury=ARM)
    assert fc.attacker.damage == 11
    assert fc.attacker.drain == 5            # 11 // 2
    assert fc.defender.drain == 0            # Thunder takes nothing back


def test_a_unit_with_no_stat_line_is_refused_loudly():
    """Where the missing Speed actually bites, with a message that says so."""
    blank = {"unit": "Ghost", "side": "enemy", "tile": (3, 3), "hp": 20,
             "weapon": "Iron Sword", "reach": [1]}
    with pytest.raises(ForecastError, match="Ghost.*stat|stat.*Ghost"):
        forecast(board(ROBIN, blank), "Robin", "Ghost", armoury=ARM)


def test_a_unit_with_no_weapon_cannot_attack():
    unarmed = dict(ROBIN, weapon="")
    with pytest.raises(ForecastError, match="weapon"):
        forecast(board(unarmed, VALIDAR), "Robin", "Validar", armoury=ARM)


def test_a_target_out_of_reach_is_refused():
    far = dict(VALIDAR, tile=(20, 20))
    with pytest.raises(ForecastError, match="reach|range"):
        forecast(board(ROBIN, far), "Robin", "Validar", armoury=ARM)


# ------------------------------------------------- the port is faithful
def test_the_port_agrees_with_the_sourced_resolver():
    """fe2's formulas against feaw's, over generated stat lines.

    feaw/combat.py was modified in zero of prototype 1's twelve commits and
    is the asset this project kept. Porting it risks a transcription slip
    that no single hand-written case would catch, so both implementations are
    driven over the same inputs and required to agree exactly.
    """
    from feaw.combat import (base_damage, displayed_crit, displayed_hit,
                             doubles)
    from feaw.entities import Combatant, Config, Pair, Weapon

    cfg = Config()
    rng = random.Random(20260801)
    names = [w.name for w in ARM.all()]
    ranks = ["E", "D", "C", "B", "A"]

    def stat_line():
        return {k: rng.randint(0, 30) for k in
                ("str", "mag", "skl", "spd", "lck", "def", "res")}

    checked = 0
    for _ in range(400):
        aw, dw = ARM.weapon(rng.choice(names)), ARM.weapon(rng.choice(names))
        a_stats, d_stats = stat_line(), stat_line()
        a_rank, d_rank = rng.choice(ranks), rng.choice(ranks)
        band = sorted(set(aw.reach) & set(dw.reach)) or sorted(aw.reach)
        rng_band = band[0]

        att = {"unit": "A", "side": "player", "tile": (0, 0), "hp": 40,
               "weapon": aw.name, "reach": list(aw.reach), "stats": a_stats,
               "ranks": {aw.wtype: a_rank}}
        dfn = {"unit": "D", "side": "enemy", "tile": (rng_band, 0), "hp": 40,
               "weapon": dw.name, "reach": list(dw.reach), "stats": d_stats,
               "ranks": {dw.wtype: d_rank}}
        st = board(att, dfn)
        fc = forecast(st, "A", "D", armoury=ARM)

        def combatant(name, w, stats, rank):
            return Combatant(
                name=name, hp_max=40, hp=40, str_=stats["str"],
                mag=stats["mag"], skl=stats["skl"], spd=stats["spd"],
                lck=stats["lck"], def_=stats["def"], res=stats["res"],
                weapon=Weapon(w.name, w.wtype, w.mt, w.hit, w.crit,
                              w.min_range, w.max_range, is_magic=w.is_magic,
                              is_brave=w.is_brave,
                              effective=frozenset(w.effective)),
                ranks={w.wtype: rank})

        ca = combatant("A", aw, a_stats, a_rank)
        cd = combatant("D", dw, d_stats, d_rank)
        pa, pd = Pair(ca), Pair(cd)

        assert fc.attacker.hit == displayed_hit(pa, pd, cfg), aw.name
        assert fc.attacker.crit == displayed_crit(pa, pd, cfg), aw.name
        assert fc.attacker.damage == base_damage(ca, cd, cfg), aw.name
        assert fc.attacker.doubles == doubles(ca, cd, cfg), aw.name
        if fc.defender is not None:
            assert fc.defender.hit == displayed_hit(pd, pa, cfg), dw.name
            assert fc.defender.damage == base_damage(cd, ca, cfg), dw.name
            assert fc.defender.crit == displayed_crit(pd, pa, cfg), dw.name
        checked += 1

    assert checked == 400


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
