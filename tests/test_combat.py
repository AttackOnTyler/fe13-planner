"""Tests pinned to the published Awakening formulas, not to my code's habits."""
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from feaw import analysis, combat, exp
from feaw.entities import Combatant, Config, Pair, Weapon
from feaw.rng import roll_2rn, true_hit

CFG = Config()


def mk(name, **kw):
    base = dict(hp_max=30, hp=30, str_=10, mag=0, skl=10, spd=10, lck=5,
                def_=8, res=3, weapon=Weapon("Iron Sword", "sword", 5, 90, 0))
    base.update(kw)
    return Combatant(name=name, **base)


# ------------------------------------------------------------------ 2RN math
def test_true_hit_known_values():
    assert true_hit(0) == 0.0 and true_hit(100) == 1.0
    assert abs(true_hit(75) - 0.8775) < 1e-9
    assert abs(true_hit(50) - 0.5050) < 1e-9
    assert abs(true_hit(25) - 0.1275) < 1e-9


def test_true_hit_matches_sampling():
    rng = random.Random(1234)
    for displayed in (10, 40, 65, 88):
        n = 200000
        hits = sum(roll_2rn(displayed, rng) for _ in range(n))
        assert abs(hits / n - true_hit(displayed)) < 0.005


# ------------------------------------------------------- published stat lines
def test_hit_avoid_crit_use_floor_of_the_whole_bracket():
    """Hit = wHit + (Skl*3 + Lck)/2, floored once -- not Skl*1.5 + Lck*0.5."""
    u = mk("Odd", skl=7, lck=5, spd=7)          # (21+5)/2 = 13 exactly
    assert u.base_hit() == 90 + 13
    u2 = mk("Odd2", skl=7, lck=6, spd=7)        # (21+6)/2 = 13.5 -> 13
    assert u2.base_hit() == 90 + 13
    assert u2.base_avoid() == (7 * 3 + 6) // 2
    assert mk("C", skl=9).base_crit() == 0 + 4  # Skl/2 floored


def test_awakening_has_no_weapon_weight():
    """Attack speed is Speed. A Steel Axe must not slow anyone down."""
    heavy = mk("Heavy", str_=5, spd=12, weapon=Weapon("Steel Axe", "axe", 12, 60, 0))
    assert heavy.attack_speed == 12


def test_double_threshold_is_five_not_four():
    slow = mk("Slow", spd=10)
    assert not combat.doubles(mk("A", spd=14), slow, CFG)
    assert combat.doubles(mk("B", spd=15), slow, CFG)


# --------------------------------------------------------- weapon triangle
def test_triangle_scales_with_the_advantaged_rank():
    """E/D rank: hit only. B: +1 attack. A: +1 attack, +15 hit."""
    axe = mk("Axe", weapon=Weapon("Iron Axe", "axe", 9, 70, 0))
    for rank, expected in (("E", (0, 5)), ("D", (0, 5)), ("C", (0, 10)),
                           ("B", (1, 10)), ("A", (1, 15))):
        sword = mk("Sword", ranks={"sword": rank})
        assert combat.triangle_mod(sword, axe)[:2] == expected
        # The disadvantaged side takes the mirrored penalty.
        assert combat.triangle_mod(axe, sword)[:2] == (-expected[0], -expected[1])


def test_weapon_rank_bonus_cancelled_under_triangle_disadvantage():
    a_rank_axe = mk("Axer", ranks={"axe": "A"},
                    weapon=Weapon("Iron Axe", "axe", 9, 70, 0))
    lance = mk("Lancer", weapon=Weapon("Iron Lance", "lance", 7, 80, 0))
    sword = mk("Sworder", weapon=Weapon("Iron Sword", "sword", 5, 90, 0))
    # Axe beats lance: A-rank axe bonus (+1 Atk, +10 Hit) applies.
    assert combat.weapon_rank_bonus(a_rank_axe, disadvantaged=False) == (1, 10)
    assert combat.attack_power(a_rank_axe, lance, CFG) == 10 + 9 + 1 + 1
    # Sword beats axe: the bonus is cancelled and the penalty applies.
    assert combat.attack_power(a_rank_axe, sword, CFG) == 10 + 9 + 0 + 0


# ------------------------------------------------------------ dual system
def test_dual_strike_rate_matches_published_formula():
    """(combined Skill / 4) + 20/30/40/50/60 by support level."""
    lead, sup = mk("Lead", skl=13), mk("Sup", skl=11)
    for level, bonus in (("none", 20), ("C", 30), ("B", 40), ("A", 50), ("S", 60)):
        p = Pair(lead, sup, level)
        assert p.dual_strike_rate(CFG) == (13 + 11) // 4 + bonus
    # Dual Strike+ on either half adds 10.
    p = Pair(mk("L", skl=13, skills=frozenset({"Dual Strike+"})), sup, "A")
    assert p.dual_strike_rate(CFG) == 6 + 50 + 10


def test_dual_guard_uses_res_against_magic():
    lead, sup = mk("Lead", def_=12, res=4), mk("Sup", def_=8, res=2)
    p = Pair(lead, sup, "B")
    phys = Weapon("Iron Axe", "axe", 9, 70, 0)
    magic = Weapon("Fire", "tome", 5, 90, 0, max_range=2, is_magic=True)
    assert p.dual_guard_rate(CFG, phys) == (12 + 8) // 4 + 5
    assert p.dual_guard_rate(CFG, magic) == (4 + 2) // 4 + 5


def test_support_bonus_table_and_rank_capping():
    lead, sup = mk("L"), mk("S")
    solo = Pair(lead)
    assert solo.support_rank(CFG) == 0 and solo.support_hit(CFG) == 0
    # Paired at "none" is still support rank 1 -- worth +10 hit.
    assert Pair(lead, sup, "none").support_hit(CFG) == 10
    s_pair = Pair(lead, sup, "S")                     # rank 5
    assert s_pair.support_rank(CFG) == 5
    assert (s_pair.support_hit(CFG), s_pair.support_avoid(CFG)) == (15, 10)
    # Adjacent allies stack, capped at 12.
    crowd = Pair(lead, sup, "S", adjacent_levels=("S", "S", "S"))
    assert crowd.support_rank(CFG) == 12
    assert crowd.support_hit(CFG) == 20


# ------------------------------------------------------------ damage & skills
def test_terrain_applies_to_res_as_well_as_def():
    mage = mk("Mage", mag=20, weapon=Weapon("Fire", "tome", 5, 90, 0,
                                            max_range=2, is_magic=True))
    on_fort = mk("Fort", res=3, terrain_def=2)
    assert combat.base_damage(mage, on_fort, CFG) == 20 + 5 - (3 + 2)


def test_luna_plus_halves_defence_always():
    foe = mk("Foe", str_=15, skills=frozenset({"Luna+"}),
             weapon=Weapon("Iron Lance", "lance", 7, 80, 0))
    target = mk("Me", def_=14, weapon=Weapon("none", "none"))
    plain = mk("Plain", str_=15, weapon=Weapon("Iron Lance", "lance", 7, 80, 0))
    assert combat.base_damage(plain, target, CFG) == 15 + 7 - 14
    assert combat.base_damage(foe, target, CFG) == 15 + 7 - 7


def test_effective_weapons_triple_might():
    knight = mk("Knight", def_=15, tags=frozenset({"armored"}),
                weapon=Weapon("none", "none"))
    hammer = mk("Fighter", str_=12,
                weapon=Weapon("Hammer", "axe", 10, 65, 0,
                              effective=frozenset({"armored"})))
    assert combat.base_damage(hammer, knight, CFG) == 12 + 30 - 15


def test_only_one_offensive_proc_fires_by_priority():
    """Astra outranks Sol, Luna, Ignis and Vengeance."""
    rng = random.Random(0)
    everything = mk("Kitchen Sink", skl=200,
                    skills=frozenset({"Astra", "Sol", "Luna", "Ignis", "Vengeance"}))
    for _ in range(50):
        assert combat.choose_proc(everything, rng) == "Astra"
    # Aether outranks Astra.
    with_aether = mk("Aetherist", skl=200, skills=frozenset({"Astra", "Aether"}))
    assert combat.choose_proc(with_aether, rng) == "Aether"


def test_astra_is_five_half_damage_hits():
    rng = random.Random(0)
    atk = Pair(mk("Astral", skl=200, str_=20, skills=frozenset({"Astra", "Hawkeye"})))
    dfn = Pair(mk("Dummy", hp=999, hp_max=999, def_=0, lck=200,
                  weapon=Weapon("none", "none")))
    res = combat.simulate_engagement(atk, dfn, CFG, rng)
    lead = [s for s in res.strikes if s.kind == "lead"][0]
    assert lead.proc == "Astra"
    assert lead.dealt == 5 * ((20 + 5) // 2)


def test_pavise_plus_halves_after_the_critical_multiplier():
    """Defensive procs apply after crits, so a crit through Pavise+ is 1.5x."""
    rng = random.Random(11)
    atk = Pair(mk("Critter", str_=20, skl=200, lck=0,
                  skills=frozenset({"Hawkeye"}),
                  weapon=Weapon("Killing Edge", "sword", 9, 85, 100)))
    dfn = Pair(mk("Tank", hp=999, hp_max=999, def_=4, lck=0,
                  skills=frozenset({"Pavise+"}), weapon=Weapon("none", "none")))
    res = combat.simulate_engagement(atk, dfn, CFG, rng)
    s = res.strikes[0]
    assert s.crit and s.dealt == ((20 + 9 - 4) * 3) // 2


def test_aegis_plus_does_not_stop_a_melee_sword():
    tank = mk("Tank", skills=frozenset({"Aegis+"}), def_=8)
    sworder = mk("Sworder", str_=20)
    assert combat.base_damage(sworder, tank, CFG) == 20 + 5 - 8


def test_hawkeye_ignores_avoid_entirely():
    dodgy = Pair(mk("Dodgy", spd=40, lck=40))
    sniper = Pair(mk("Hawk", skills=frozenset({"Hawkeye"})))
    assert combat.displayed_hit(sniper, dodgy, CFG) < 50
    assert combat.hit_probability(sniper, dodgy, CFG) == 1.0


def test_vantage_plus_defender_strikes_first():
    rng = random.Random(7)
    atk = Pair(mk("Glass", hp=1, spd=30))
    dfn = Pair(mk("Vantager", str_=30, skills=frozenset({"Vantage+", "Hawkeye"}),
                  weapon=Weapon("Iron Lance", "lance", 7, 80, 0)))
    res = combat.simulate_engagement(atk, dfn, CFG, rng)
    assert res.attacker_dead and res.strikes[0].source == "Vantager"


def test_counter_reflects_melee_damage():
    rng = random.Random(3)
    atk = Pair(mk("Hitter", str_=20, hp=25,
                  weapon=Weapon("Iron Sword", "sword", 5, 200, 0)))
    dfn = Pair(mk("Countered", hp=99, hp_max=99, skills=frozenset({"Counter"}),
                  weapon=Weapon("none", "none")))
    res = combat.simulate_engagement(atk, dfn, CFG, rng)
    assert res.attacker_hp == 25 - sum(s.dealt for s in res.strikes)


def test_dual_guard_is_rolled_only_after_a_hit_lands():
    """A guarded strike must be recorded as a hit that dealt nothing."""
    rng = random.Random(2)
    foe = Pair(mk("Foe", str_=40, skills=frozenset({"Hawkeye"})))
    target = Pair(mk("Target", hp=10, def_=200, res=200,
                     weapon=Weapon("none", "none")),
                  support=mk("Buddy", def_=200), level="S")
    saw_guard = False
    for _ in range(200):
        r = combat.simulate_engagement(analysis.clone(foe),
                                       analysis.clone(target), CFG, rng)
        for s in r.strikes:
            if s.guarded:
                saw_guard = True
                assert s.hit and s.dealt == 0
    assert saw_guard


def test_dual_strike_capped_at_four_per_fight():
    rng = random.Random(4)
    atk = Pair(mk("Braver", skl=200, spd=40,
                  weapon=Weapon("Brave Sword", "sword", 8, 200, 0, is_brave=True)),
               support=mk("Partner", skl=200), level="S")
    dfn = Pair(mk("Wall", hp=9999, hp_max=9999, def_=200, spd=1,
                  weapon=Weapon("none", "none")))
    res = combat.simulate_engagement(atk, dfn, CFG, rng)
    assert res.dual_strikes_used <= 4


# ---------------------------------------------------------------------- exp
def test_exp_formulas_match_published_tables():
    assert exp.damage_exp(0, times_attacked=1) == (31 + 0) // 3
    assert exp.damage_exp(-1, times_attacked=1) == 10
    assert exp.damage_exp(-20, times_attacked=1) == max((33 - 20) // 3, 1)
    assert exp.kill_exp(5) == 20 + 15
    assert exp.kill_exp(-1) == 20
    assert exp.kill_exp(-30) == 7            # floored


def test_lunatic_exp_penalty_bites_after_three_hits():
    base = exp.damage_exp(0, times_attacked=1)
    assert exp.damage_exp(0, times_attacked=3) == base
    assert exp.damage_exp(0, times_attacked=4) == base - 1
    assert exp.damage_exp(0, times_attacked=6) == base - 3
    # Not applied outside Lunatic modes.
    assert exp.damage_exp(0, times_attacked=6, difficulty="hard") == base


def test_support_gets_half_damage_exp_unless_it_lands_the_kill():
    kw = dict(lead_internal_level=5, support_internal_level=5, enemy_level=5,
              enemy_promoted=False, lead_dealt_damage=True,
              support_dealt_damage=True)
    by_lead = exp.award_exp(killed=True, killer="lead", **kw)
    by_support = exp.award_exp(killed=True, killer="support", **kw)
    assert by_support.support == by_lead.support * 2
    # Only the lead ever receives the kill bonus.
    assert by_lead.lead > by_support.lead


def test_internal_level_after_second_seal():
    """Donnel: Second Seal at Villager 15 -> cumulative 7, internal 8."""
    cum = exp.apply_second_seal(0, displayed_level=15, promoted=False)
    assert cum == 7
    assert exp.internal_level(1, promoted=False, cumulative_level=cum) == 8
    # Then a Master Seal leaves cumulative alone: 1 + 20 + 7 = 28.
    assert exp.internal_level(1, promoted=True, cumulative_level=cum) == 28


def test_growth_over_100_guarantees_a_point():
    rng = random.Random(0)
    gains = exp.roll_level_up({"hp": 120, "str": 0}, rng)
    assert gains["hp"] >= 1 and "str" not in gains


# --------------------------------------------------------------- integration
def test_montecarlo_is_deterministic_and_non_mutating():
    a, b = Pair(mk("A")), Pair(mk("B"))
    o1 = analysis.montecarlo(a, b, CFG, trials=500, seed=42)
    o2 = analysis.montecarlo(a, b, CFG, trials=500, seed=42)
    assert o1.p_defender_dies == o2.p_defender_dies
    assert a.lead.hp == 30 and b.lead.hp == 30


def test_enemy_phase_survival_decreases_with_more_attackers():
    me = Pair(mk("Chrom", hp=28, hp_max=28, def_=10))
    foe = Pair(mk("Barb", str_=14, weapon=Weapon("Iron Axe", "axe", 9, 85, 0)))
    p1 = analysis.survive_enemy_phase(me, [foe], CFG, trials=1500, seed=5)
    p3 = analysis.survive_enemy_phase(me, [foe] * 3, CFG, trials=1500, seed=5)
    assert p1 > p3 >= 0.0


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
