"""Movement and legality: what a unit may do, and from where.

Written before the implementation. This slice answers *where* a unit may go
and *what* it may do from there; the log slice already answered *who* may act.

Deliberately not a map format. The grid here is the minimum movement needs,
and letting these rules dictate that interface is why this comes before the
chapter format rather than after it.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest  # noqa: E402

from fe2 import actions as A  # noqa: E402
from fe2.log import IllegalAction, Log  # noqa: E402
from fe2.rules import IMPASSABLE, Grid, Rules, Terrain  # noqa: E402

PLAIN = Terrain("plain", {"foot": 1, "mounted": 1, "armored": 1})
FOREST = Terrain("forest", {"foot": 2, "mounted": 3, "armored": 2},
                 def_bonus=1, avo_bonus=20)
MOUNTAIN = Terrain("mountain", {"foot": 4, "mounted": IMPASSABLE,
                                "armored": IMPASSABLE}, def_bonus=2)
WALL = Terrain("wall", {"foot": IMPASSABLE, "mounted": IMPASSABLE,
                        "armored": IMPASSABLE})


def grid(w=10, h=10, **painted):
    g = Grid.blank(w, h, PLAIN)
    for key, terrain in painted.items():
        for tile in _tiles(key):
            g.tiles[tile] = terrain
    return g


def _tiles(key):
    """'forest' -> [] ; keys are like 'f_3_3' meaning one tile."""
    parts = key.split("_")
    return [(int(parts[1]), int(parts[2]))]


def battle(units, g=None):
    """A log at turn 1, player phase, with `units` deployed."""
    log = Log(rules=Rules(g if g is not None else grid()))
    log.append(A.battle_started(chapter="T", seed=1), source="authored")
    log.append(A.deployed(units), source="authored")
    log.append(A.turn_began(1, "player"))
    return log


def foot(name, tile, side="player", **kw):
    spec = {"unit": name, "side": side, "tile": tile, "hp": 30,
            "mov": 5, "movement_type": "foot", "reach": [1]}
    spec.update(kw)
    return spec


# ------------------------------------------------------------- reachability
def test_movement_is_a_weighted_flood_fill():
    log = battle([foot("Chrom", (5, 5))])
    reach = log.rules.reachable(log.state(), "Chrom")
    assert reach[(5, 5)] == 0
    assert reach[(5, 0)] == 5          # exactly Mov away
    assert (5, 10) not in reach        # off the map
    assert (0, 0) not in reach         # 10 steps, beyond Mov 5


def test_terrain_costs_more_and_shortens_the_range():
    g = grid(f_6_5=FOREST)
    log = battle([foot("Chrom", (5, 5))], g)
    reach = log.rules.reachable(log.state(), "Chrom")
    assert reach[(6, 5)] == 2          # forest costs 2 on foot
    assert reach[(9, 5)] == 5          # the clear route round it still costs 4
    assert reach[(7, 5)] == 3


def test_a_flier_ignores_terrain_entirely():
    g = grid(f_6_5=MOUNTAIN, f_7_5=MOUNTAIN)
    log = battle([foot("Cordelia", (5, 5), movement_type="flying")], g)
    reach = log.rules.reachable(log.state(), "Cordelia")
    assert reach[(6, 5)] == 1 and reach[(7, 5)] == 2


def test_horses_and_armour_cannot_climb():
    g = grid(f_6_5=MOUNTAIN)
    log = battle([foot("Sully", (5, 5), movement_type="mounted", mov=7)], g)
    assert (6, 5) not in log.rules.reachable(log.state(), "Sully")


def test_walls_stop_everyone():
    g = grid(f_6_5=WALL)
    log = battle([foot("Chrom", (5, 5))], g)
    assert (6, 5) not in log.rules.reachable(log.state(), "Chrom")


def test_allies_can_be_passed_through_but_not_stopped_on():
    log = battle([foot("Chrom", (5, 5)), foot("Robin", (6, 5))])
    reach = log.rules.reachable(log.state(), "Chrom")
    assert (6, 5) not in reach         # cannot end there
    assert (7, 5) in reach             # but can pass over


def test_enemies_block_outright():
    log = battle([foot("Chrom", (5, 5)), foot("Barb", (6, 5), side="enemy")])
    reach = log.rules.reachable(log.state(), "Chrom")
    assert (6, 5) not in reach
    # 7,5 is only reachable the long way round, so it costs more than 2.
    assert reach[(7, 5)] > 2


def test_pass_walks_through_enemies():
    log = battle([foot("Gaius", (5, 5), skills=["Pass"]),
                  foot("Barb", (6, 5), side="enemy")])
    reach = log.rules.reachable(log.state(), "Gaius")
    assert reach[(7, 5)] == 2          # straight through
    assert (6, 5) not in reach         # still cannot stop on them


# -------------------------------------------------------------- path checks
def test_a_legal_path_is_accepted():
    log = battle([foot("Chrom", (5, 5))])
    log.append(A.unit_acted("Chrom", path=[(5, 5), (5, 6), (5, 7)],
                            action=A.wait()))
    assert log.state().unit("Chrom").pos == (5, 7)


def test_a_path_must_start_where_the_unit_stands():
    log = battle([foot("Chrom", (5, 5))])
    with pytest.raises(IllegalAction, match="start"):
        log.append(A.unit_acted("Chrom", path=[(1, 1), (1, 2)],
                                action=A.wait()))


def test_a_path_must_be_contiguous():
    """This is the leapfrog bug made unrepresentable."""
    log = battle([foot("Chrom", (5, 5))])
    with pytest.raises(IllegalAction, match="contiguous"):
        log.append(A.unit_acted("Chrom", path=[(5, 5), (9, 9)],
                                action=A.wait()))


def test_a_path_longer_than_movement_is_refused():
    log = battle([foot("Chrom", (1, 1))])
    too_far = [(1 + i, 1) for i in range(7)]      # 6 steps on Mov 5, in bounds
    with pytest.raises(IllegalAction, match="movement"):
        log.append(A.unit_acted("Chrom", path=too_far, action=A.wait()))


def test_a_path_leaving_the_map_is_refused():
    log = battle([foot("Chrom", (0, 0))])
    with pytest.raises(IllegalAction, match="off the map"):
        log.append(A.unit_acted("Chrom", path=[(0, 0), (0, -1)],
                                action=A.wait()))


def test_a_path_through_an_enemy_is_refused():
    log = battle([foot("Chrom", (5, 5)),
                  foot("Barb", (5, 6), side="enemy")])
    with pytest.raises(IllegalAction, match="blocked|enemy"):
        log.append(A.unit_acted("Chrom", path=[(5, 5), (5, 6), (5, 7)],
                                action=A.wait()))


def test_a_unit_cannot_stop_on_an_ally():
    log = battle([foot("Chrom", (5, 5)), foot("Robin", (5, 6))])
    with pytest.raises(IllegalAction, match="occupied"):
        log.append(A.unit_acted("Chrom", path=[(5, 5), (5, 6)],
                                action=A.wait()))


def test_terrain_cost_is_charged_along_the_path():
    g = grid(f_5_6=FOREST, f_5_7=FOREST, f_5_8=FOREST)
    log = battle([foot("Chrom", (5, 5))], g)
    # 3 forest tiles = 6 movement, over a Mov of 5.
    with pytest.raises(IllegalAction, match="movement"):
        log.append(A.unit_acted(
            "Chrom", path=[(5, 5), (5, 6), (5, 7), (5, 8)], action=A.wait()))


# ------------------------------------------------------------------ attacks
def test_attacking_needs_the_target_in_reach_of_the_end_of_the_path():
    log = battle([foot("Chrom", (5, 5)),
                  foot("Barb", (5, 8), side="enemy")])
    log.append(A.unit_acted(
        "Chrom", path=[(5, 5), (5, 6), (5, 7)],
        action=A.attack("Barb", range=1,
                        strikes=[{"by": "Chrom", "hit": True, "damage": 9}])))
    assert log.state().unit("Barb").hp == 21


def test_attacking_out_of_reach_is_refused():
    log = battle([foot("Chrom", (5, 5)),
                  foot("Barb", (5, 9), side="enemy")])
    with pytest.raises(IllegalAction, match="reach|range"):
        log.append(A.unit_acted(
            "Chrom", path=[(5, 5), (5, 6)],
            action=A.attack("Barb", range=1, strikes=[])))


def test_a_melee_weapon_cannot_strike_at_two():
    log = battle([foot("Chrom", (5, 5)),
                  foot("Barb", (5, 7), side="enemy")])
    with pytest.raises(IllegalAction, match="reach|range"):
        log.append(A.unit_acted(
            "Chrom", path=[(5, 5), (5, 6)],
            action=A.attack("Barb", range=2, strikes=[])))


def test_a_javelin_reaches_one_or_two():
    log = battle([foot("Donnel", (5, 5), reach=[1, 2]),
                  foot("Barb", (5, 7), side="enemy")])
    log.append(A.unit_acted(
        "Donnel", path=[(5, 5)],
        action=A.attack("Barb", range=2,
                        strikes=[{"by": "Donnel", "hit": True, "damage": 5}])))
    assert log.state().unit("Barb").hp == 25


def test_a_bow_cannot_strike_adjacent():
    log = battle([foot("Virion", (5, 5), reach=[2]),
                  foot("Barb", (5, 6), side="enemy")])
    with pytest.raises(IllegalAction, match="reach|range"):
        log.append(A.unit_acted(
            "Virion", path=[(5, 5)],
            action=A.attack("Barb", range=1, strikes=[])))


# ------------------------------------------------------------------ pair up
def test_pairing_means_moving_onto_the_ally():
    """FE13 pairs by stepping onto their tile, not by standing beside them."""
    log = battle([foot("Chrom", (5, 5)), foot("Robin", (5, 7))])
    log.append(A.unit_acted("Chrom", path=[(5, 5), (5, 6), (5, 7)],
                            action=A.pair(into="Robin")))
    st = log.state()
    assert st.unit("Chrom").riding_with == "Robin"
    assert st.unit("Robin").pos == (5, 7)


def test_pairing_from_beside_them_is_refused():
    log = battle([foot("Chrom", (5, 5)), foot("Robin", (5, 7))])
    with pytest.raises(IllegalAction, match="onto"):
        log.append(A.unit_acted("Chrom", path=[(5, 5), (5, 6)],
                                action=A.pair(into="Robin")))


def test_separating_needs_a_free_adjacent_tile():
    log = battle([foot("Chrom", (5, 5)), foot("Robin", (5, 6))])
    log.append(A.unit_acted("Chrom", path=[(5, 5), (5, 6)],
                            action=A.pair(into="Robin")))
    log.append(A.phase_ended("player"))
    log.append(A.turn_began(1, "enemy"))
    log.append(A.phase_ended("enemy"))
    log.append(A.turn_began(2, "player"))
    with pytest.raises(IllegalAction, match="adjacent|free"):
        log.append(A.unit_acted("Robin", path=[(5, 6)],
                                action=A.separate("Chrom", to=(9, 9))))
    log.append(A.unit_acted("Robin", path=[(5, 6)],
                            action=A.separate("Chrom", to=(5, 7))))
    assert log.state().unit("Chrom").pos == (5, 7)


# --------------------------------------------------- what the interface asks
def test_actions_from_a_tile_is_what_the_ui_renders():
    log = battle([foot("Chrom", (5, 5)), foot("Robin", (5, 6)),
                  foot("Barb", (5, 4), side="enemy")])
    st = log.state()
    kinds = {a["kind"] for a in log.rules.actions_from(st, "Chrom", (5, 5))}
    assert "wait" in kinds and "attack" in kinds
    # Standing on Robin is how you pair, so from Robin's tile that is offered.
    onto = {a["kind"] for a in log.rules.actions_from(st, "Chrom", (5, 6))}
    assert "pair" in onto


def test_actions_offered_never_include_an_illegal_one():
    """Everything the interface can render must survive append."""
    log = battle([foot("Chrom", (5, 5)), foot("Robin", (5, 6)),
                  foot("Barb", (5, 4), side="enemy")])
    st = log.state()
    for tile in log.rules.reachable(st, "Chrom"):
        for action in log.rules.actions_from(st, "Chrom", tile):
            probe = Log(list(log.entries), rules=log.rules)
            path = log.rules.path_to(st, "Chrom", tile)
            probe.append(A.unit_acted("Chrom", path=path, action=action))


def test_a_spent_unit_offers_nothing():
    log = battle([foot("Chrom", (5, 5))])
    log.append(A.unit_acted("Chrom", path=[(5, 5)], action=A.wait()))
    assert log.rules.reachable(log.state(), "Chrom") == {}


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
