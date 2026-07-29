"""Tests for the enemy AI model and map objects.

Note: these pin the *policy behaviour*, not the game. The whole point of
ai.AIPolicy is that the game's behaviour is unconfirmed, so these tests check
that each switch does what it claims -- letting calibration change the
defaults later without silently changing meaning.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from feaw import ai, threat
from feaw.entities import Combatant, Config, Pair, Weapon
from feaw.threat import EnemyOnMap, Grid, MapObject

CFG = Config()
IRON_AXE = Weapon("Iron Axe", "axe", 9, 70, 0)
JAVELIN = Weapon("Javelin", "lance", 5, 65, 0, min_range=1, max_range=2)
HEAL = Weapon("Heal", "stave")


def mk(name, **kw):
    base = dict(hp_max=30, hp=30, str_=10, skl=10, spd=10, lck=5, def_=8, res=3,
                weapon=Weapon("Iron Sword", "sword", 5, 90, 0))
    base.update(kw)
    return Combatant(name=name, **base)


def foe(name, pos, mov=4, skills=frozenset(), weapon=IRON_AXE, **kw):
    c = mk(name, weapon=weapon, skills=skills, **kw)
    return EnemyOnMap(Pair(c), pos=pos, mov=mov, label=name)


def ally(name, pos, **kw):
    return ai.UnitOnMap(Pair(mk(name, **kw)), pos=pos)


# ------------------------------------------------------------- kill priority
def test_ai_takes_a_kill_over_a_bigger_hit():
    """A 1 HP unit gets finished even though the tank would take more damage."""
    g = Grid.blank(9, 9)
    e = [foe("Barb", (4, 4), mov=2, str_=20)]
    players = [ally("Tank", (4, 6), hp=40, hp_max=40, def_=2),
               ally("Wounded", (4, 2), hp=1, hp_max=30, def_=20)]
    plan = ai.plan_enemy_phase(e, players, g, CFG)
    assert plan[0].target_index == 1 and plan[0].predicted_kill


def test_kills_are_taken_even_at_terrible_hit_rates():
    """The AI reportedly ignores accuracy when a kill is available."""
    g = Grid.blank(9, 9)
    e = [foe("Barb", (4, 4), mov=1, str_=20)]
    players = [ally("Solid", (4, 5), hp=200, hp_max=200, def_=2, spd=1, lck=1),
               ally("Dodgy", (4, 3), hp=1, hp_max=30, spd=40, lck=40)]
    dodgy_hit = ai.combat.displayed_hit(e[0].pair, players[1].pair, CFG)
    assert dodgy_hit < 40                      # a bad bet by any measure
    plan = ai.plan_enemy_phase(e, players, g, CFG)
    assert plan[0].target_index == 1


def test_zero_hit_targets_are_skipped():
    g = Grid.blank(9, 9)
    e = [foe("Barb", (4, 4), mov=1, str_=20)]
    players = [ally("Untouchable", (4, 3), hp=1, hp_max=30, spd=99, lck=99),
               ally("Normal", (4, 5), hp=30, hp_max=30)]
    assert ai.combat.displayed_hit(e[0].pair, players[0].pair, CFG) == 0
    plan = ai.plan_enemy_phase(e, players, g, CFG)
    assert plan[0].target_index == 1


# ---------------------------------------------------------- damage weighting
def test_percent_metric_prefers_finishing_the_smaller_unit():
    """28 of 29 beats 40 of 50 -- proportional, not absolute."""
    g = Grid.blank(9, 9)
    e = [foe("Barb", (4, 4), mov=1, str_=100)]      # damage caps out on both
    small = ally("Small", (4, 3), hp=29, hp_max=29, def_=81)   # takes 28
    big = ally("Big", (4, 5), hp=50, hp_max=50, def_=69)       # takes 40
    players = [small, big]
    pct = ai.plan_enemy_phase(e, players, g, CFG, ai.AIPolicy(
        prefer_kills=False, damage_metric="percent"))
    absolute = ai.plan_enemy_phase(e, players, g, CFG, ai.AIPolicy(
        prefer_kills=False, damage_metric="absolute"))
    assert pct[0].target_index == 0             # 28/29 = 96%
    assert absolute[0].target_index == 1        # 40 raw > 28 raw


# ------------------------------------------------------------------ switches
def test_counter_avoidance_is_a_switch_not_an_assumption():
    g = Grid.blank(9, 9)
    e = [foe("Barb", (4, 4), mov=1, str_=12)]
    # Equal damage both ways; only one can counter.
    armed = ally("Armed", (4, 3), hp=30, hp_max=30)
    helpless = ally("Helpless", (4, 5), hp=30, hp_max=30,
                    weapon=Weapon("none", "none"))
    players = [armed, helpless]
    off = ai.plan_enemy_phase(e, players, g, CFG,
                              ai.AIPolicy(prefer_no_counter_tiebreak=False))
    on = ai.plan_enemy_phase(e, players, g, CFG,
                             ai.AIPolicy(prefer_no_counter_tiebreak=True))
    assert on[0].target_index == 1              # avoids the counter
    assert off[0].target_index in (0, 1)        # indifferent
    hard = ai.plan_enemy_phase(e, players, g, CFG,
                               ai.AIPolicy(avoid_counters=True))
    assert hard[0].target_index == 1


def test_luna_plus_can_be_excluded_from_kill_scouting():
    """If the AI does not scout with Luna+, it misses kills it could make."""
    g = Grid.blank(9, 9)
    e = [foe("Luna", (4, 4), mov=1, str_=14, skills=frozenset({"Luna+"}))]
    # 14+9-16 = 7 without Luna+, 14+9-8 = 15 with it. Target has 10 HP.
    players = [ally("Bait", (4, 3), hp=10, hp_max=30, def_=16),
               ally("Other", (4, 5), hp=30, hp_max=30, def_=16)]
    blind = ai.plan_enemy_phase(e, players, g, CFG,
                                ai.AIPolicy(kill_check_ignores_luna_plus=True))
    aware = ai.plan_enemy_phase(e, players, g, CFG,
                                ai.AIPolicy(kill_check_ignores_luna_plus=False))
    assert not blind[0].predicted_kill
    assert aware[0].predicted_kill and aware[0].target_index == 0


def test_ai_does_not_see_the_pair_up_partner_by_default():
    """A paired-up 'helpless healer' is bait: the AI evaluates the lead only."""
    g = Grid.blank(9, 9)
    e = [foe("Barb", (4, 4), mov=1, str_=20)]
    bait = ai.UnitOnMap(Pair(mk("Lissa", hp=18, hp_max=18, def_=3,
                                weapon=Weapon("none", "none")),
                             support=mk("Frederick", def_=13), level="A"),
                        pos=(4, 3))
    players = [bait, ally("Chrom", (4, 5), hp=30, hp_max=30, def_=8)]
    plan = ai.plan_enemy_phase(e, players, g, CFG)
    assert plan[0].target_index == 0
    seen = ai._effective_defender(bait, ai.AIPolicy())
    assert seen.support is None and seen.dual_guard_rate(CFG, IRON_AXE) == 0


# ------------------------------------------------------------- coordination
def test_enemies_gang_up_once_a_target_is_in_kill_range():
    """The second enemy sees the reduced HP and finishes the job."""
    g = Grid.blank(11, 11)
    e = [foe("A", (5, 4), mov=1, str_=14), foe("B", (4, 5), mov=1, str_=14)]
    players = [ally("Chrom", (5, 5), hp=24, hp_max=24, def_=8),
               ally("Spare", (9, 9), hp=30, hp_max=30)]
    plan = ai.plan_enemy_phase(e, players, g, CFG)
    assert [a.target_index for a in plan] == [0, 0]
    assert plan[1].predicted_kill          # 15 damage each, 24 HP


def test_two_enemies_cannot_occupy_the_same_tile():
    g = Grid.blank(9, 9)
    e = [foe("A", (4, 2), mov=3, str_=14), foe("B", (4, 1), mov=3, str_=14)]
    players = [ally("Chrom", (4, 5), hp=40, hp_max=40)]
    plan = ai.plan_enemy_phase(e, players, g, CFG)
    tiles = [a.from_tile for a in plan if a.attacks]
    assert len(tiles) == len(set(tiles))


def test_staff_users_and_unreachable_enemies_do_not_attack():
    g = Grid.blank(15, 15)
    e = [foe("Healer", (4, 4), weapon=HEAL), foe("Far", (14, 14), mov=2)]
    players = [ally("Chrom", (4, 5), hp=30, hp_max=30)]
    plan = ai.plan_enemy_phase(e, players, g, CFG)
    assert not any(a.attacks for a in plan)


# ------------------------------------------------------------ phase outcome
def test_ai_concentrates_fire_then_moves_on_once_the_kill_is_secured():
    """Two enemies suffice to kill Chrom, so the third redirects to Sully.

    This is the behaviour the naive "everyone in range attacks" model gets
    wrong in both directions at once: it over-counts attackers on the tank
    and under-counts them on whoever the AI switches to next.
    """
    g = Grid.blank(11, 11)
    e = [foe("A", (5, 4), mov=1, str_=13), foe("B", (4, 5), mov=1, str_=13),
         foe("C", (6, 5), mov=1, str_=13)]
    players = [ally("Chrom", (5, 5), hp=24, hp_max=24, def_=8),
               ally("Sully", (5, 6), hp=24, hp_max=24, def_=8)]
    plan = ai.plan_enemy_phase(e, players, g, CFG)
    assert [a.target_index for a in plan] == [0, 0, 1]
    assert plan[1].predicted_kill            # 14 + 14 vs 24 HP
    out = ai.simulate_enemy_phase(e, players, g, CFG, trials=1500, seed=1)
    assert out["Chrom"].attackers == 2 and out["Sully"].attackers == 1
    assert out["Chrom"].survival < out["Sully"].survival


# ------------------------------------------------------------- calibration
def test_policy_ranking_recovers_the_policy_that_generated_the_data():
    g = Grid.blank(9, 9)
    e = [foe("Barb", (4, 4), mov=1, str_=100)]
    players = [ally("Small", (4, 3), hp=29, hp_max=29, def_=81),
               ally("Big", (4, 5), hp=50, hp_max=50, def_=69)]
    truth = ai.AIPolicy(prefer_kills=False, damage_metric="absolute")
    actual = ai.plan_enemy_phase(e, players, g, CFG, truth)
    observed = [ai.Observation(a.enemy_index, a.target_index, a.from_tile)
                for a in actual]
    ranked = ai.rank_policies(e, players, g, CFG, observed,
                              policies=[ai.AIPolicy(prefer_kills=False,
                                                    damage_metric="percent"),
                                        truth])
    assert ranked[0].policy.damage_metric == "absolute"
    assert ranked[0].target_accuracy == 1.0
    assert ranked[-1].target_accuracy == 0.0


def test_candidate_policies_are_distinct():
    labels = {p.label() + p.damage_metric for p in ai.candidate_policies()}
    assert len(labels) == len(ai.candidate_policies())


# ------------------------------------------------------------- map objects
def test_closed_doors_block_movement_and_opening_them_does_not():
    g = Grid.blank(5, 3)
    for y in (0, 2):
        for x in range(5):
            g.tiles[(x, y)] = threat.DEFAULT_TERRAIN["wall"]
    door = MapObject("door", (2, 1), requires="door key", blocks_movement=True)
    g.objects[(2, 1)] = door
    assert (4, 1) not in threat.reachable(g, (0, 1), 6)
    door.opened = True
    assert (4, 1) in threat.reachable(g, (0, 1), 6)


def test_obstructions_also_shrink_enemy_threat_ranges():
    g = Grid.blank(5, 3)
    for y in (0, 2):
        for x in range(5):
            g.tiles[(x, y)] = threat.DEFAULT_TERRAIN["wall"]
    g.objects[(2, 1)] = MapObject("destructible", (2, 1), blocks_movement=True)
    e = foe("Barb", (0, 1), mov=4)
    assert (4, 1) not in threat.threat_range(e, g)


def test_villages_and_chests_are_queryable_with_a_burn_timer():
    g = Grid.blank(9, 9)
    g.objects[(1, 1)] = MapObject("village", (1, 1), reward="Seed of Trust",
                                  turns_until_lost=4)
    g.objects[(7, 7)] = MapObject("chest", (7, 7), reward="Master Seal",
                                  requires="lockpick")
    villages = g.objects_of("village")
    assert len(villages) == 1 and villages[0].turns_until_lost == 4
    assert g.objects_of("chest")[0].requires == "lockpick"
    assert g.obstructions() == set()      # neither blocks movement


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
