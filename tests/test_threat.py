"""Tests for movement, threat ranges, and Pair Up bonuses."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from feaw import pairup, threat
from feaw.entities import Combatant, Config, Pair, Weapon
from feaw.threat import ARMORED, FLYING, FOOT, MOUNTED, Grid, EnemyOnMap

CFG = Config()
IRON_AXE = Weapon("Iron Axe", "axe", 9, 70, 0)
JAVELIN = Weapon("Javelin", "lance", 5, 65, 0, min_range=1, max_range=2)


def mk(name, **kw):
    base = dict(hp_max=30, hp=30, str_=10, skl=10, spd=10, lck=5, def_=8, res=3,
                weapon=Weapon("Iron Sword", "sword", 5, 90, 0))
    base.update(kw)
    return Combatant(name=name, **base)


# ------------------------------------------------------------------ movement
def test_reachable_respects_move_budget():
    g = Grid.blank(11, 11)
    r = threat.reachable(g, (5, 5), mov=2)
    assert (5, 5) in r and r[(7, 5)] == 2
    assert (8, 5) not in r
    # A diamond of radius 2 on open ground: 13 tiles including the origin.
    assert len(r) == 13


def test_forest_costs_more_for_cavalry_and_nothing_for_fliers():
    g = Grid.blank(9, 9)
    g.tiles[(5, 4)] = threat.DEFAULT_TERRAIN["forest"]
    assert threat.reachable(g, (4, 4), 2, FOOT)[(5, 4)] == 2
    assert threat.reachable(g, (4, 4), 2, MOUNTED).get((5, 4)) is None  # costs 3
    assert threat.reachable(g, (4, 4), 2, FLYING)[(5, 4)] == 1


def test_mountains_are_impassable_to_horses_and_armour():
    g = Grid.blank(9, 9)
    g.tiles[(5, 4)] = threat.DEFAULT_TERRAIN["mountain"]
    assert (5, 4) in threat.reachable(g, (4, 4), 4, FOOT)
    assert (5, 4) not in threat.reachable(g, (4, 4), 8, MOUNTED)
    assert (5, 4) not in threat.reachable(g, (4, 4), 8, ARMORED)
    assert (5, 4) in threat.reachable(g, (4, 4), 1, FLYING)


def test_blocked_tiles_stop_movement_through():
    """A one-tile corridor plugged by a unit cannot be crossed."""
    g = Grid.blank(5, 3)
    for y in (0, 2):
        for x in range(5):
            g.tiles[(x, y)] = threat.DEFAULT_TERRAIN["wall"]
    assert (4, 1) in threat.reachable(g, (0, 1), 6)
    assert (4, 1) not in threat.reachable(g, (0, 1), 6, blocked={(2, 1)})


def test_allies_can_be_moved_through_but_not_stopped_on():
    g = Grid.blank(9, 3)
    r = threat.reachable(g, (0, 1), 4, occupied={(2, 1)})
    assert (2, 1) not in r          # cannot end here
    assert (4, 1) in r              # but can pass over it


# ------------------------------------------------------------------- threats
def test_threat_range_is_movement_plus_weapon_reach():
    g = Grid.blank(15, 15)
    e = EnemyOnMap(Pair(mk("Barb", weapon=IRON_AXE)), pos=(7, 7), mov=5)
    tr = threat.threat_range(e, g)
    assert (7, 1) in tr             # 5 move + 1 reach
    assert (7, 0) not in tr


def test_stationary_enemies_only_threaten_their_own_reach():
    g = Grid.blank(15, 15)
    e = EnemyOnMap(Pair(mk("Guard", weapon=IRON_AXE)), pos=(7, 7), mov=5,
                   ai="stationary")
    tr = threat.threat_range(e, g)
    assert (7, 6) in tr and (7, 5) not in tr


def test_pass_ignores_the_wall_you_built():
    g = Grid.blank(5, 3)
    for y in (0, 2):
        for x in range(5):
            g.tiles[(x, y)] = threat.DEFAULT_TERRAIN["wall"]
    plug = {(2, 1)}
    normal = EnemyOnMap(Pair(mk("Barb", weapon=IRON_AXE)), pos=(0, 1), mov=4)
    passer = EnemyOnMap(Pair(mk("Ghost", weapon=IRON_AXE,
                                skills=frozenset({"Pass"}))), pos=(0, 1), mov=4)
    assert (4, 1) not in threat.threat_range(normal, g, blocked=plug)
    assert (4, 1) in threat.threat_range(passer, g, blocked=plug)


def test_staff_users_threaten_nothing():
    g = Grid.blank(9, 9)
    healer = EnemyOnMap(Pair(mk("Cleric", weapon=Weapon("Heal", "stave"))),
                        pos=(4, 4))
    assert threat.threat_range(healer, g) == set()


def test_danger_map_counts_overlapping_threats():
    g = Grid.blank(11, 11)
    foes = [EnemyOnMap(Pair(mk(f"E{i}", weapon=IRON_AXE)), pos=p, mov=3)
            for i, p in enumerate([(2, 5), (8, 5)])]
    d = threat.danger_map(foes, g)
    assert len(d[(5, 5)]) == 2      # both reach the middle
    assert len(d[(2, 4)]) == 1


def test_ranged_enemies_engage_from_outside_counter_range():
    g = Grid.blank(11, 11)
    e = EnemyOnMap(Pair(mk("Javelin", weapon=JAVELIN)), pos=(5, 5), mov=0,
                   ai="stationary")
    # It can reach a tile 2 away, and prefers that band when it exists.
    assert threat.attack_range_used(e, (5, 3), g) == 2
    assert threat.attack_range_used(e, (5, 4), g) == 1


# ------------------------------------------------------------------ planning
def test_safest_tiles_prefers_out_of_range_then_terrain():
    g = Grid.blank(13, 13)
    g.tiles[(6, 9)] = threat.DEFAULT_TERRAIN["forest"]
    unit = Pair(mk("Chrom", hp=20, hp_max=20, def_=6))
    foes = [EnemyOnMap(Pair(mk("Barb", str_=14, weapon=IRON_AXE)),
                       pos=(6, 2), mov=4)]
    best = threat.safest_tiles(unit, (6, 10), mov=5, enemies=foes, grid=g,
                               cfg=CFG, trials=400, seed=1, top=5)
    assert best[0].survival == 1.0 and best[0].attackers == 0
    # Every ranked tile should be at least as safe as the next.
    assert all(best[i].survival >= best[i + 1].survival for i in range(len(best) - 1))


def test_assess_tile_survival_drops_with_more_attackers():
    g = Grid.blank(11, 11)
    unit = Pair(mk("Chrom", hp=20, hp_max=20, def_=6))
    one = [EnemyOnMap(Pair(mk("B1", str_=14, weapon=IRON_AXE)), pos=(5, 4), mov=1)]
    three = one + [
        EnemyOnMap(Pair(mk("B2", str_=14, weapon=IRON_AXE)), pos=(4, 5), mov=1),
        EnemyOnMap(Pair(mk("B3", str_=14, weapon=IRON_AXE)), pos=(6, 5), mov=1)]
    a1 = threat.assess_tile(unit, (5, 5), one, g, CFG, trials=1500, seed=3)
    a3 = threat.assess_tile(unit, (5, 5), three, g, CFG, trials=1500, seed=3)
    assert a1.attackers == 1 and a3.attackers == 3
    assert a1.survival > a3.survival


def test_terrain_bonus_is_applied_during_assessment():
    g = Grid.blank(11, 11)
    g.tiles[(5, 5)] = threat.DEFAULT_TERRAIN["fort"]
    unit = Pair(mk("Chrom", hp=20, hp_max=20, def_=6))
    foes = [EnemyOnMap(Pair(mk("B", str_=14, weapon=IRON_AXE)), pos=(5, 4), mov=1)]
    on_fort = threat.assess_tile(unit, (5, 5), foes, g, CFG, trials=2000, seed=4)
    plain = threat.assess_tile(unit, (5, 3), foes, g, CFG, trials=2000, seed=4)
    assert on_fort.terrain == "fort" and plain.terrain == "plain"
    assert on_fort.attackers == plain.attackers == 1
    assert on_fort.expected_hp > plain.expected_hp


# -------------------------------------------------------------------- pairup
def test_pair_up_matches_the_published_worked_example():
    """Chrom + A-support Grandmaster Avatar (25/31/27/22/33/15/19)."""
    stats = {"str": 25, "mag": 31, "skl": 27, "spd": 22, "lck": 33,
             "def": 15, "res": 19, "mov": 6}
    b = pairup.pair_up_bonus(stats, "Grandmaster", "A")
    assert b == {"str": 6, "mag": 7, "skl": 6, "spd": 6, "lck": 3,
                 "def": 1, "res": 1}


def test_support_level_only_lifts_nonzero_class_modifiers():
    """Lck/Def/Res get no level bonus from a Grandmaster: its row is zero."""
    stats = {s: 0 for s in pairup.STATS}
    none = pairup.pair_up_bonus(stats, "Grandmaster", "none")
    a_rank = pairup.pair_up_bonus(stats, "Grandmaster", "A")
    assert none == {"str": 2, "mag": 2, "skl": 2, "spd": 2}
    assert a_rank == {"str": 4, "mag": 4, "skl": 4, "spd": 4}
    assert "lck" not in a_rank


def test_stat_threshold_bands():
    assert [pairup.stat_threshold_bonus(v) for v in (9, 10, 19, 20, 29, 30, 40)] \
        == [0, 1, 1, 2, 2, 3, 3]


def test_mov_bonus_ignores_support_level():
    stats = {s: 0 for s in pairup.STATS}
    stats["mov"] = 40
    for level in ("none", "C", "A", "S"):
        assert pairup.pair_up_bonus(stats, "Great Knight", level)["mov"] == 1


def test_apply_pair_up_boosts_the_lead_without_touching_the_partner():
    lead = mk("Chrom", str_=7, spd=7, def_=6)
    partner = mk("Frederick", str_=12, skl=11, spd=9, def_=13,
                 class_name="Great Knight")
    boosted = pairup.apply_pair_up(lead, partner, "C")
    # Great Knight: Str+3 Def+3 (+1 for C support), plus threshold bonuses.
    assert boosted.str_ == 7 + (3 + 1) + 1
    assert boosted.def_ == 6 + (3 + 1) + 1
    assert lead.str_ == 7 and partner.str_ == 12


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
