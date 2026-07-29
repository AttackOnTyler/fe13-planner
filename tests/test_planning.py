"""Tests for position hashing, stat breakpoints, and the team builder."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from feaw import db, position, targets, team
from feaw.entities import Combatant, Config, Pair, Weapon

CFG = Config()
SWORD = Weapon("Iron Sword", "sword", 5, 90, 0)
AXE = Weapon("Iron Axe", "axe", 9, 70, 0)


def mk(name, **kw):
    base = dict(hp_max=24, hp=24, str_=9, skl=8, spd=9, lck=6, def_=8, res=2,
                weapon=SWORD)
    base.update(kw)
    return Combatant(name=name, **base)


def pu(name, x, y, hp=24, hp_max=24, **kw):
    return position.PositionUnit(name=name, x=x, y=y, hp=hp, hp_max=hp_max, **kw)


def make_position(hp=24, turn=2, **kw):
    return position.Position(
        chapter="2", turn=turn,
        players=(pu("Chrom", 5, 6, hp), pu("Lissa", 6, 7, 18, 18)),
        enemies=(pu("Barb", 5, 4, 25, 25, class_name="Barbarian"),
                 pu("Barb", 6, 4, 25, 25, class_name="Barbarian")), **kw)


# --------------------------------------------------------------- positions
def test_serialisation_is_order_independent():
    """Enemy list order is incidental; the hash must not depend on it."""
    a = position.Position(chapter="2", turn=1,
                          players=(pu("Chrom", 1, 1), pu("Lissa", 2, 2)),
                          enemies=(pu("A", 3, 3), pu("B", 4, 4)))
    b = position.Position(chapter="2", turn=1,
                          players=(pu("Lissa", 2, 2), pu("Chrom", 1, 1)),
                          enemies=(pu("B", 4, 4), pu("A", 3, 3)))
    assert a.serialise() == b.serialise()
    assert a.exact_hash() == b.exact_hash()


def test_moving_a_unit_changes_the_hash():
    a = make_position()
    b = position.Position(chapter="2", turn=2,
                          players=(pu("Chrom", 5, 7), pu("Lissa", 6, 7, 18, 18)),
                          enemies=a.enemies)
    assert a.exact_hash() != b.exact_hash()


def test_bucket_hash_absorbs_small_hp_differences():
    """23/24 and 24/24 are the same position tactically; 6/24 is not."""
    full = make_position(hp=24)
    scratched = make_position(hp=23)
    hurt = make_position(hp=6)
    assert full.exact_hash() != scratched.exact_hash()
    assert full.bucket_hash() == scratched.bucket_hash()
    assert full.bucket_hash() != hurt.bucket_hash()


def test_turn_and_phase_are_part_of_identity():
    assert make_position(turn=2).bucket_hash() != make_position(turn=3).bucket_hash()
    assert (make_position(phase="player").bucket_hash()
            != make_position(phase="enemy").bucket_hash())


def test_json_round_trip_preserves_the_hash():
    p = make_position()
    assert position.Position.from_json(p.to_json()).exact_hash() == p.exact_hash()


def test_store_accumulates_history_across_resets():
    con = db.init_db(":memory:", seed=False)
    store = position.PositionStore(con)
    p = make_position()
    for _ in range(6):
        store.record(p, "reset")
    store.record(p, "unit_lost", unit_lost="Lissa")
    store.record(p, "unit_lost", unit_lost="Lissa")
    store.record(p, "cleared", turns_to_clear=9)
    store.record(p, "cleared", turns_to_clear=11)
    st = store.stats(p)
    assert st.samples == 10
    assert st.cleared == 2 and st.unit_lost == 2 and st.reset == 6
    assert st.mean_turns_to_clear == 10
    assert st.lost_units == {"Lissa": 2}
    assert "usually Lissa" in st.summary()


def test_bucketed_lookup_pools_near_identical_attempts():
    """This is the point: exact keys would never gather a second sample."""
    con = db.init_db(":memory:", seed=False)
    store = position.PositionStore(con)
    store.record(make_position(hp=24), "cleared", turns_to_clear=8)
    store.record(make_position(hp=23), "unit_lost", unit_lost="Chrom")
    probe = make_position(hp=22)
    assert store.stats(probe).samples == 2
    assert store.stats(probe, exact=True).samples == 0


def test_empty_history_reports_honestly():
    con = db.init_db(":memory:", seed=False)
    st = position.PositionStore(con).stats(make_position())
    assert st.samples == 0 and st.clear_rate == 0.0
    assert st.summary() == "no history from this position"


# -------------------------------------------------------------- breakpoints
def test_binomial_growth_probability():
    assert targets.p_at_least(4, 60, 0) == 1.0
    assert targets.p_at_least(0, 60, 1) == 0.0
    assert targets.p_at_least(4, 60, 5) == 0.0        # can't gain 5 in 4 levels
    assert abs(targets.p_at_least(1, 60, 1) - 0.6) < 1e-9
    # P(at least 1 in 4 tries at 60%) = 1 - 0.4^4
    assert abs(targets.p_at_least(4, 60, 1) - (1 - 0.4 ** 4)) < 1e-9
    assert targets.p_at_least(3, 0, 1) == 0.0
    # Growths over 100 guarantee a point per level.
    assert targets.p_at_least(2, 120, 2) == 1.0


def test_speed_breakpoint_is_the_exact_doubling_edge():
    foe = mk("Myrm", spd=14)
    need = targets.speed_to_avoid_double(foe, CFG)
    assert need == 10
    from feaw import combat
    assert combat.doubles(foe, mk("Slow", spd=need - 1), CFG)
    assert not combat.doubles(foe, mk("Fast", spd=need), CFG)


def test_defence_breakpoint_survives_the_stated_number_of_hits():
    from feaw import combat
    me = mk("Chrom", hp_max=24, hp=24, def_=4)
    foe = mk("Barb", str_=13, weapon=AXE)
    need = targets.defence_to_survive(me, foe, CFG, hits=3)
    probe = targets._with_stat(me, "def", need)
    assert combat.base_damage(foe, probe, CFG) * 3 < 24
    weaker = targets._with_stat(me, "def", need - 1)
    assert combat.base_damage(foe, weaker, CFG) * 3 >= 24


def test_outlook_flags_a_unit_that_cannot_get_there():
    foe = mk("Myrm", spd=20, str_=14, weapon=AXE)
    slow = mk("Donnel", spd=4, def_=2, hp_max=18, hp=18)
    growths = {"spd": 10, "def": 10, "str": 10, "hp": 30}
    o = targets.outlook(slow, [foe], CFG, growths, levels_available=2)
    assert o.critical_failures
    assert o.readiness < 0.2
    assert o.verdict() == "bench or reclass"


def test_outlook_calls_a_prepared_unit_ready():
    foe = mk("Barb", spd=5, str_=9, weapon=AXE)
    strong = mk("Frederick", spd=14, def_=13, str_=14, hp_max=30, hp=30)
    o = targets.outlook(strong, [foe], CFG, {"spd": 50, "def": 50}, 5)
    assert not o.critical_failures and o.verdict() == "ready"


def test_met_breakpoints_report_certainty():
    bp = targets.Breakpoint("spd", 10, 12, "not doubled", "critical",
                            levels_available=0, growth=0)
    assert bp.met and bp.probability() == 1.0 and bp.verdict() == "met"


def test_levels_needed_scales_with_confidence():
    assert targets.levels_needed_for(50, 1, 0.5) == 1
    assert targets.levels_needed_for(50, 1, 0.95) > 1
    assert targets.levels_needed_for(0, 1) is None


# ---------------------------------------------------------------- team
def test_pairing_is_evaluated_in_both_directions():
    roster = [mk("Chrom", str_=7, def_=6, class_name="Lord"),
              mk("Frederick", str_=14, def_=13, hp_max=30, hp=30,
                 class_name="Great Knight")]
    foes = [Pair(mk("Barb", str_=13, weapon=AXE, hp_max=25, hp=25))]
    scored = team.rank_pairings(roster, foes, CFG, trials=150, seed=1)
    labels = {s.label() for s in scored}
    assert "Chrom / Frederick" in labels and "Frederick / Chrom" in labels
    assert "Chrom / (solo)" in labels


def test_pairing_beats_going_solo():
    """Great Knight gives +Def, which here is the difference between a
    connected axe hit killing Chrom and leaving him standing."""
    roster = [mk("Chrom", str_=7, def_=6, hp_max=18, hp=18, class_name="Lord"),
              mk("Frederick", str_=14, def_=13, hp_max=30, hp=30,
                 class_name="Great Knight")]
    foes = [Pair(mk("Barb", str_=16, weapon=AXE, hp_max=25, hp=25))]
    scored = {s.label(): s for s in
              team.rank_pairings(roster, foes, CFG, trials=400, seed=2)}
    assert scored["Chrom / Frederick"].survival > scored["Chrom / (solo)"].survival
    assert scored["Chrom / Frederick"].dual_strike > 0
    assert scored["Chrom / Frederick"].bonuses.get("def", 0) > 0


def test_deployment_never_fields_a_unit_twice():
    roster = [mk(n, class_name="Lord") for n in ("A", "B", "C", "D")]
    foes = [Pair(mk("Barb", weapon=AXE))]
    scored = team.rank_pairings(roster, foes, CFG, trials=80, seed=3)
    chosen = team.select_deployment(scored, slots=2)
    used = []
    for s in chosen:
        used.append(s.lead)
        if s.partner != "(solo)":
            used.append(s.partner)
    assert len(used) == len(set(used)) and len(chosen) == 2


def test_required_units_are_always_fielded():
    roster = [mk(n, class_name="Lord") for n in ("Chrom", "B", "C", "D")]
    foes = [Pair(mk("Barb", weapon=AXE))]
    scored = team.rank_pairings(roster, foes, CFG, trials=80, seed=4)
    chosen = team.select_deployment(scored, slots=2, required=["Chrom"])
    assert any("Chrom" in (s.lead, s.partner) for s in chosen)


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
