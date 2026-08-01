"""Strike generation: rolling the dice the forecast only described.

Written before the implementation.

`fe2.forecast` says what the screen shows. This says what happened. The
division matters because the log records *outcomes* -- every blow that landed
or missed, with its damage -- and never a seed to re-roll from. Fix a bug in
this module tomorrow and last month's replays still say what actually
occurred, which is precisely when you want to check the model against reality.

Three kinds of test here:

  * **ordering** -- Vantage first, follow-ups after both have swung, Brave
    repeats back to back. combat.py's docstring calls these "easy to get
    wrong" and they are the part a damage number cannot reveal.
  * **statistical** -- hit frequency against the forecast's own 2RN
    probability, and mean damage against feaw's resolver over thousands of
    trials. Roll *order* is not compared, because feaw burns a Dual Guard
    roll even when solo and reproducing that would be bug-for-bug mimicry
    rather than a port.
  * **integration** -- the strikes go through `Log.append` and fold to the
    right HP. A resolver whose output the log cannot digest is not finished.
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
from fe2.resolve import resolve  # noqa: E402

ARM = load_armoury()

ROBIN = {"unit": "Robin", "side": "player", "tile": (2, 3), "hp": 38,
         "weapon": "Thunder", "reach": [1, 2],
         "stats": {"str": 16, "mag": 14, "skl": 15, "spd": 15, "lck": 14,
                   "def": 15, "res": 17}}
CHROM = {"unit": "Chrom", "side": "player", "tile": (2, 4), "hp": 41,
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
    return log


def rng(seed=1):
    return random.Random(seed)


# ------------------------------------------------------------ integration
def test_a_resolved_attack_folds_to_the_right_hp():
    """Resolver -> strikes -> log entry -> fold. The whole point of the slice.

    HP is never written anywhere. It is the fold over the strikes that were
    recorded, which is why a resolver whose output the log cannot digest is
    not finished.
    """
    log = board(ROBIN, VALIDAR)
    eng = resolve(log.state(), "Robin", "Validar", armoury=ARM, rng=rng(7))
    log.append(A.unit_acted("Robin", path=[(2, 3), (3, 3)],
                            action=A.attack("Validar", range=1,
                                            strikes=eng.strikes)))
    st = log.state()
    assert st.unit("Validar").hp == eng.defender_hp
    assert st.unit("Robin").hp == eng.attacker_hp
    # Accounted for exactly: every point of HP moved is a point some strike
    # recorded. Validar's drain can cancel Robin's damage outright, so a
    # "took damage" assertion would be testing the wrong thing.
    taken = sum(s["damage"] for s in eng.strikes
                if s["by"] == "Robin" and s["hit"])
    given = sum(s["heal"] for s in eng.strikes if s["by"] == "Validar")
    assert st.unit("Validar").hp == min(39, 39 - taken + given)


def test_every_strike_records_the_use_it_spent():
    """Uses remaining is a fold over strikes, so each must carry its weapon."""
    log = board(ROBIN, VALIDAR)
    eng = resolve(log.state(), "Robin", "Validar", armoury=ARM, rng=rng(3))
    for s in eng.strikes:
        assert "weapon" in s and "spent_use" in s
    log.append(A.unit_acted("Robin", path=[(2, 3)],
                            action=A.attack("Validar", range=2,
                                            strikes=eng.strikes)))
    spent = sum(1 for s in eng.strikes
                if s["by"] == "Robin" and s["spent_use"])
    assert log.state().uses_spent("Robin", "Thunder") == spent


# ---------------------------------------------------------------- ordering
def test_the_defender_counters_after_the_attacker_swings():
    log = board(ROBIN, VALIDAR)
    eng = resolve(log.state(), "Robin", "Validar", armoury=ARM, rng=rng(1))
    assert [s["by"] for s in eng.strikes][:2] == ["Robin", "Validar"]


def test_a_defender_out_of_reach_never_counters():
    archer = {"unit": "Archer", "side": "player", "tile": (0, 0), "hp": 25,
              "weapon": "Iron Bow", "reach": [2],
              "stats": {"str": 12, "mag": 0, "skl": 10, "spd": 10, "lck": 5,
                        "def": 7, "res": 3}}
    thug = {"unit": "Thug", "side": "enemy", "tile": (2, 0), "hp": 30,
            "weapon": "Iron Sword", "reach": [1],
            "stats": {"str": 8, "mag": 0, "skl": 5, "spd": 5, "lck": 2,
                      "def": 5, "res": 0}}
    eng = resolve(board(archer, thug).state(), "Archer", "Thug",
                  armoury=ARM, rng=rng(1))
    assert {s["by"] for s in eng.strikes} == {"Archer"}


def test_the_follow_up_comes_after_both_have_swung():
    """Doubling is a third attack at the end, not two attacks up front."""
    fast = dict(ROBIN, stats=dict(ROBIN["stats"], spd=20))
    eng = resolve(board(fast, VALIDAR).state(), "Robin", "Validar",
                  armoury=ARM, rng=rng(11))
    assert [s["by"] for s in eng.strikes] == ["Robin", "Validar", "Robin"]


def test_vantage_lets_the_defender_strike_first():
    """A Lunatic+ skill that inverts the order, and can kill before you act."""
    vantage = dict(VALIDAR, skills=["Vantage+"])
    eng = resolve(board(ROBIN, vantage).state(), "Robin", "Validar",
                  armoury=ARM, rng=rng(5))
    assert eng.strikes[0]["by"] == "Validar"


def test_a_brave_weapon_strikes_twice_before_the_counter():
    brave = dict(CHROM, weapon="Brave Sword", tile=(3, 3))
    eng = resolve(board(brave, VALIDAR).state(), "Chrom", "Validar",
                  armoury=ARM, rng=rng(2))
    assert [s["by"] for s in eng.strikes][:2] == ["Chrom", "Chrom"]


def test_a_dead_defender_ends_the_engagement():
    frail = dict(VALIDAR, hp=1, stats=dict(VALIDAR["stats"], res=0))
    eng = resolve(board(CHROM, dict(frail, tile=(3, 4))).state(),
                  "Chrom", "Validar", armoury=ARM, rng=rng(1))
    assert eng.defender_hp == 0
    assert [s["by"] for s in eng.strikes] == ["Chrom"]      # no counter


# ------------------------------------------------------------- always-on
def test_hawkeye_cannot_miss():
    sniper = dict(VALIDAR, skills=["Hawkeye"])
    for seed in range(20):
        eng = resolve(board(ROBIN, sniper).state(), "Validar", "Robin",
                      armoury=ARM, rng=rng(seed))
        assert all(s["hit"] for s in eng.strikes if s["by"] == "Validar")


def test_luna_plus_halves_the_defence_it_strikes_through():
    plain = resolve(board(CHROM, dict(VALIDAR, tile=(3, 4))).state(),
                    "Chrom", "Validar", armoury=ARM, rng=rng(4))
    lunar = dict(CHROM, skills=["Luna+"])
    boosted = resolve(board(lunar, dict(VALIDAR, tile=(3, 4))).state(),
                      "Chrom", "Validar", armoury=ARM, rng=rng(4))
    hit_plain = next(s for s in plain.strikes if s["by"] == "Chrom" and s["hit"])
    hit_luna = next(s for s in boosted.strikes if s["by"] == "Chrom" and s["hit"])
    # Def 15 -> 7. 20 + 8 - 15 = 13 becomes 20 + 8 - 7 = 21.
    assert hit_plain["damage"] == 13
    assert hit_luna["damage"] == 21


def test_pavise_plus_halves_melee_physical_damage():
    guarded = dict(VALIDAR, tile=(3, 4), skills=["Pavise+"])
    eng = resolve(board(CHROM, guarded).state(), "Chrom", "Validar",
                  armoury=ARM, rng=rng(4))
    hit = next(s for s in eng.strikes if s["by"] == "Chrom" and s["hit"])
    assert hit["damage"] == 6              # 13 halved


def test_counter_reflects_melee_damage_at_the_striker():
    spiky = dict(VALIDAR, tile=(3, 4), skills=["Counter"])
    eng = resolve(board(CHROM, spiky).state(), "Chrom", "Validar",
                  armoury=ARM, rng=rng(4))
    reflected = [s for s in eng.strikes if s.get("counter_skill")]
    assert reflected and reflected[0]["damage"] == 13
    assert eng.attacker_hp == 41 - 13 - sum(
        s["damage"] for s in eng.strikes
        if s["by"] == "Validar" and s["hit"] and not s.get("counter_skill"))


# ------------------------------------------------------------------ procs
def test_sol_heals_the_striker_and_the_fold_honours_it():
    """A strike can restore HP, so the fold has to be able to represent it."""
    # Wounded, so the heal has somewhere to go: capped at full HP it would be
    # a no-op and the test would prove nothing.
    healer = dict(CHROM, skills=["Sol"], hp=20, hp_max=41,
                  stats=dict(CHROM["stats"], skl=100))   # force the proc
    log = board(healer, dict(VALIDAR, tile=(3, 4)))
    eng = resolve(log.state(), "Chrom", "Validar", armoury=ARM, rng=rng(1))
    sol = next(s for s in eng.strikes if s.get("proc") == "Sol")
    assert sol["heal"] == sol["damage"] // 2
    log.append(A.unit_acted("Chrom", path=[(2, 4), (3, 3)],
                            action=A.attack("Validar", range=1,
                                            strikes=eng.strikes)))
    assert log.state().unit("Chrom").hp == eng.attacker_hp
    assert log.state().unit("Chrom").hp > 20 - sum(
        s["damage"] for s in eng.strikes if s["by"] == "Validar" and s["hit"])


def test_only_one_offensive_proc_fires_per_strike():
    many = dict(CHROM, skills=["Astra", "Luna", "Sol", "Ignis"],
                stats=dict(CHROM["stats"], skl=100))
    for seed in range(15):
        eng = resolve(board(many, dict(VALIDAR, tile=(3, 4))).state(),
                      "Chrom", "Validar", armoury=ARM, rng=rng(seed))
        for s in eng.strikes:
            assert s.get("proc") is None or isinstance(s["proc"], str)


# ------------------------------------------------------------ statistical
def test_hit_frequency_matches_the_forecasts_two_roll_probability():
    """The check the forecast screen cannot give you.

    Catches a 1RN-for-2RN slip, which is the single most common source of
    wrong survival maths and is invisible in the displayed number.
    """
    log = board(ROBIN, VALIDAR)
    expected = forecast(log.state(), "Robin", "Validar",
                        armoury=ARM).attacker.true_hit
    r = random.Random(20260801)
    trials = 6000
    hits = 0
    for _ in range(trials):
        eng = resolve(log.state(), "Robin", "Validar", armoury=ARM, rng=r)
        hits += sum(1 for s in eng.strikes if s["by"] == "Robin" and s["hit"])
    observed = hits / trials
    # 4 sigma on a binomial of this size is well under a point.
    assert abs(observed - expected) < 0.015, (observed, expected)


def test_damage_equals_the_forecast_whenever_a_plain_strike_connects():
    log = board(ROBIN, VALIDAR)
    fc = forecast(log.state(), "Robin", "Validar", armoury=ARM)
    r = random.Random(99)
    seen = 0
    for _ in range(300):
        eng = resolve(log.state(), "Robin", "Validar", armoury=ARM, rng=r)
        for s in eng.strikes:
            if s["by"] == "Robin" and s["hit"] and not s["crit"] and not s["proc"]:
                assert s["damage"] == fc.attacker.damage
                seen += 1
    assert seen > 100


def test_the_port_behaves_like_the_sourced_resolver():
    """Mean damage against feaw/combat.py over thousands of engagements.

    Compared statistically rather than roll for roll: feaw spends a Dual
    Guard roll even with no partner, and reproducing that would be mimicry of
    an artefact rather than a port of the maths.

    Validar is given Thoron rather than his Nosferatu here *on purpose*. fe2
    models life steal and feaw never did, so a draining matchup would show a
    divergence that is a deliberate improvement rather than a porting error,
    and this test exists only to catch the second kind.
    """
    from feaw.combat import simulate_engagement
    from feaw.entities import Combatant, Config, Pair, Weapon

    cfg = Config()
    log = board(ROBIN, VALIDAR)
    st = log.state()

    def feaw_pair(spec, weapon_name):
        w = ARM.weapon(weapon_name)
        s = spec["stats"]
        return Combatant(
            name=spec["unit"], hp_max=spec["hp"], hp=spec["hp"],
            str_=s["str"], mag=s["mag"], skl=s["skl"], spd=s["spd"],
            lck=s["lck"], def_=s["def"], res=s["res"],
            weapon=Weapon(w.name, w.wtype, w.mt, w.hit, w.crit, w.min_range,
                          w.max_range, is_magic=w.is_magic,
                          is_brave=w.is_brave,
                          effective=frozenset(w.effective)))

    NO_DRAIN = dict(VALIDAR, weapon="Thoron")
    st = board(ROBIN, NO_DRAIN).state()

    trials = 4000
    r_feaw = random.Random(4242)
    feaw_total = 0
    for _ in range(trials):
        a, d = feaw_pair(ROBIN, "Thunder"), feaw_pair(NO_DRAIN, "Thoron")
        res = simulate_engagement(Pair(a), Pair(d), cfg, r_feaw, attack_range=2)
        feaw_total += 39 - res.defender_hp

    r_fe2 = random.Random(4242)
    fe2_total = 0
    for _ in range(trials):
        eng = resolve(st, "Robin", "Validar", armoury=ARM, rng=r_fe2)
        fe2_total += 39 - eng.defender_hp

    feaw_mean, fe2_mean = feaw_total / trials, fe2_total / trials
    assert abs(feaw_mean - fe2_mean) < 0.15, (feaw_mean, fe2_mean)


def test_the_same_seed_gives_the_same_strikes():
    """Replayable planning: the tool must not wobble between two reads."""
    st = board(ROBIN, VALIDAR).state()
    a = resolve(st, "Robin", "Validar", armoury=ARM, rng=rng(31))
    b = resolve(st, "Robin", "Validar", armoury=ARM, rng=rng(31))
    assert a.strikes == b.strikes


def test_resolving_does_not_mutate_the_state_it_was_given():
    """State is a fold. Anything that writes to it has broken the spine."""
    log = board(ROBIN, VALIDAR)
    st = log.state()
    before = {u.name: u.hp for u in st.on_board()}
    resolve(st, "Robin", "Validar", armoury=ARM, rng=rng(8))
    assert {u.name: u.hp for u in st.on_board()} == before


# --------------------------------------------------------------- honesty
def test_what_the_resolver_cannot_do_is_declared():
    eng = resolve(board(ROBIN, VALIDAR).state(), "Robin", "Validar",
                  armoury=ARM, rng=rng(1))
    joined = " ".join(eng.unmodelled).lower()
    assert "dual strike" in joined
    assert "armsthrift" in joined
    # Drain used to be listed here and is now implemented, so it must NOT be.
    # A stale disclaimer is its own kind of wrong answer.
    assert "drain" not in joined


def test_a_weapon_effect_that_is_still_unimplemented_is_still_declared():
    """Mire negates procs and cannot double; nothing does either yet."""
    mage = dict(ROBIN, weapon="Mire", reach=[3, 4, 5, 6, 7, 8, 9, 10])
    far = dict(VALIDAR, tile=(6, 3))
    eng = resolve(board(mage, far).state(), "Robin", "Validar",
                  armoury=ARM, rng=rng(1))
    assert any("Mire" in note for note in eng.unmodelled)


# ------------------------------------------------------------------- drain
def test_nosferatu_restores_half_the_damage_it_deals():
    """The single most important fact about the Premonition fight.

    Validar answers every attack with a life-stealing tome, so a unit that
    cannot out-damage the drain cannot kill him at all -- a conclusion the
    tool could not reach while this was unmodelled.
    """
    wounded = dict(VALIDAR, hp=20, hp_max=39)
    eng = resolve(board(ROBIN, wounded).state(), "Robin", "Validar",
                  armoury=ARM, rng=rng(1))
    drained = [s for s in eng.strikes if s["by"] == "Validar" and s["hit"]]
    assert drained, "Validar needs to connect for this test to say anything"
    for s in drained:
        assert s["heal"] == s["damage"] // 2


def test_the_drain_folds_through_the_log():
    """Recorded on the strike, so HP stays a fold and never a written number."""
    log = board(ROBIN, dict(VALIDAR, hp=20, hp_max=39))
    eng = resolve(log.state(), "Robin", "Validar", armoury=ARM, rng=rng(1))
    log.append(A.unit_acted("Robin", path=[(2, 3)],
                            action=A.attack("Validar", range=2,
                                            strikes=eng.strikes)))
    assert log.state().unit("Validar").hp == eng.defender_hp
    healed = sum(s["heal"] for s in eng.strikes if s["by"] == "Validar")
    damaged = sum(s["damage"] for s in eng.strikes if s["by"] == "Robin"
                  and s["hit"])
    assert log.state().unit("Validar").hp == 20 - damaged + healed


def test_drain_cannot_take_a_unit_over_its_maximum():
    full = dict(VALIDAR, hp=39, hp_max=39)
    log = board(ROBIN, full)
    eng = resolve(log.state(), "Robin", "Validar", armoury=ARM, rng=rng(1))
    log.append(A.unit_acted("Robin", path=[(2, 3)],
                            action=A.attack("Validar", range=2,
                                            strikes=eng.strikes)))
    assert log.state().unit("Validar").hp <= 39
    assert log.state().unit("Validar").hp == eng.defender_hp


def test_a_missed_strike_drains_nothing():
    r = random.Random(12345)
    seen_miss = False
    for _ in range(200):
        eng = resolve(board(ROBIN, VALIDAR).state(), "Validar", "Robin",
                      armoury=ARM, rng=r)
        for s in eng.strikes:
            if s["by"] == "Validar" and not s["hit"]:
                assert s["heal"] == 0
                seen_miss = True
    assert seen_miss


def test_a_weapon_that_does_not_drain_heals_nothing():
    eng = resolve(board(ROBIN, VALIDAR).state(), "Robin", "Validar",
                  armoury=ARM, rng=rng(1))
    for s in eng.strikes:
        if s["by"] == "Robin":
            assert s["heal"] == 0


def test_sol_and_a_draining_weapon_both_heal():
    """MODELLING CHOICE: the two stack, and the resolver says that it assumed so.

    Nobody has documented a Sorcerer with Sol wielding Nosferatu. Treating
    them as independent effects is defensible and is declared, rather than
    silently picking one.
    """
    # Deep HP headroom so the cap is not what the test ends up measuring.
    drainer = dict(VALIDAR, tile=(4, 3), hp=20, hp_max=200, skills=["Sol"],
                   stats=dict(VALIDAR["stats"], skl=100))
    eng = resolve(board(ROBIN, drainer).state(), "Validar", "Robin",
                  armoury=ARM, rng=rng(1))
    hit = next(s for s in eng.strikes if s["by"] == "Validar" and s["hit"])
    assert hit["proc"] == "Sol"
    # Half from the skill and half from the weapon, each floored separately.
    assert hit["heal"] == 2 * (hit["damage"] // 2)
    assert any("stack" in n.lower() for n in eng.unmodelled)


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
