"""The action log: append, fold, rewind, legality.

Written before the implementation. Every test here is a claim from
DESIGN-actionlog.md, and the ones that matter most are the ones asserting a
thing is *impossible* rather than merely handled -- prototype 1's bugs were
all cases where an illegal state was expressible and something forgot to
check for it.

No map, no geometry, no UI. This slice is the log and the state it folds to.
Whether a tile is reachable is a later question and a different module.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest  # noqa: E402

from fe2 import actions as A  # noqa: E402
from fe2.log import IllegalAction, Log, effective  # noqa: E402


def opening(seed=4419):
    """Premonition through the end of the player phase -- the worked example."""
    log = Log()
    log.append(A.battle_started(chapter="P", seed=seed), source="authored")
    log.append(A.deployed([
        {"unit": "Chrom", "side": "player", "tile": (1, 4), "hp": 41},
        {"unit": "Robin", "side": "player", "tile": (2, 3), "hp": 38},
        {"unit": "Validar", "side": "enemy", "tile": (12, 4), "hp": 39},
    ]), source="authored")
    log.append(A.turn_began(1, "player"))
    return log


# ------------------------------------------------------------- derived state
def test_turn_and_side_are_derived_never_stored():
    """The prototype 1 bug: a phase column written 'player' and never 'enemy'."""
    log = opening()
    assert (log.state().turn, log.state().side) == (1, "player")
    log.append(A.phase_ended("player"))
    log.append(A.turn_began(1, "enemy"))
    assert (log.state().turn, log.state().side) == (1, "enemy")
    log.append(A.phase_ended("enemy"))
    log.append(A.turn_began(2, "player"))
    assert (log.state().turn, log.state().side) == (2, "player")


def test_position_comes_from_the_end_of_the_path():
    log = opening()
    log.append(A.unit_acted("Chrom", path=[(1, 4), (2, 4)], action=A.wait()))
    assert log.state().unit("Chrom").pos == (2, 4)


def test_hp_is_folded_from_the_recorded_strikes():
    log = opening()
    log.append(A.unit_acted(
        "Robin", path=[(2, 3), (6, 3)],
        action=A.attack("Validar", range=1, strikes=[
            {"by": "Robin", "hit": True, "damage": 16},
            {"by": "Validar", "hit": True, "damage": 19},
        ])))
    st = log.state()
    assert st.unit("Validar").hp == 39 - 16
    assert st.unit("Robin").hp == 38 - 19


def test_a_missed_strike_deals_nothing():
    log = opening()
    log.append(A.unit_acted(
        "Robin", path=[(2, 3)],
        action=A.attack("Validar", range=2, strikes=[
            {"by": "Robin", "hit": False, "damage": 16},
        ])))
    assert log.state().unit("Validar").hp == 39


def test_a_unit_reduced_to_zero_is_dead_and_off_the_board():
    log = opening()
    log.append(A.unit_acted(
        "Robin", path=[(2, 3)],
        action=A.attack("Validar", range=1, strikes=[
            {"by": "Robin", "hit": True, "damage": 99},
        ])))
    st = log.state()
    assert st.unit("Validar").hp == 0
    assert not st.unit("Validar").alive
    assert "Validar" not in [u.name for u in st.on_board()]


def test_the_whole_path_is_kept_not_just_the_destination():
    """It cannot be reconstructed later, and reinforcements can interrupt it."""
    log = opening()
    path = [(2, 3), (3, 3), (4, 3), (5, 3), (6, 3)]
    log.append(A.unit_acted("Robin", path=path, action=A.wait()))
    assert log.entries[-1].payload["path"] == path


# --------------------------------------------------------------- pair up
def test_the_unit_that_moves_is_the_one_that_rides():
    log = opening()
    log.append(A.unit_acted("Chrom", path=[(1, 4), (2, 4)],
                            action=A.pair(into="Robin")))
    st = log.state()
    assert st.unit("Chrom").riding_with == "Robin"
    assert st.unit("Robin").carrying == "Chrom"
    assert st.unit("Robin").pos == (2, 3)          # the stayer keeps its tile
    assert "Chrom" not in [u.name for u in st.on_board()]


def test_separating_puts_the_partner_back():
    log = opening()
    log.append(A.unit_acted("Chrom", path=[(1, 4), (2, 4)],
                            action=A.pair(into="Robin")))
    log.append(A.phase_ended("player"))
    log.append(A.turn_began(1, "enemy"))
    log.append(A.phase_ended("enemy"))
    log.append(A.turn_began(2, "player"))
    log.append(A.unit_acted("Robin", path=[(2, 3)],
                            action=A.separate("Chrom", to=(2, 4))))
    st = log.state()
    assert st.unit("Chrom").riding_with is None
    assert st.unit("Chrom").pos == (2, 4)
    assert st.unit("Robin").carrying is None
    assert {u.name for u in st.on_board()} >= {"Chrom", "Robin"}


# ------------------------------------------------------------ action economy
def test_a_unit_cannot_act_twice_in_one_turn():
    """Structural, not a guard: this is what pair->separate abused."""
    log = opening()
    log.append(A.unit_acted("Chrom", path=[(1, 4), (2, 4)], action=A.wait()))
    with pytest.raises(IllegalAction, match="already acted"):
        log.append(A.unit_acted("Chrom", path=[(2, 4), (3, 4)], action=A.wait()))


def test_the_same_unit_may_act_again_next_turn():
    log = opening()
    log.append(A.unit_acted("Chrom", path=[(1, 4), (2, 4)], action=A.wait()))
    log.append(A.phase_ended("player"))
    log.append(A.turn_began(1, "enemy"))
    log.append(A.phase_ended("enemy"))
    log.append(A.turn_began(2, "player"))
    log.append(A.unit_acted("Chrom", path=[(2, 4), (3, 4)], action=A.wait()))
    assert log.state().unit("Chrom").pos == (3, 4)


def test_a_riding_unit_cannot_act():
    log = opening()
    log.append(A.unit_acted("Chrom", path=[(1, 4), (2, 4)],
                            action=A.pair(into="Robin")))
    log.append(A.phase_ended("player"))
    log.append(A.turn_began(1, "enemy"))
    log.append(A.phase_ended("enemy"))
    log.append(A.turn_began(2, "player"))
    with pytest.raises(IllegalAction, match="riding"):
        log.append(A.unit_acted("Chrom", path=[(2, 3)], action=A.wait()))


def test_a_dead_unit_cannot_act():
    log = opening()
    log.append(A.unit_acted(
        "Robin", path=[(2, 3)],
        action=A.attack("Validar", range=1,
                        strikes=[{"by": "Robin", "hit": True, "damage": 99}])))
    log.append(A.phase_ended("player"))
    log.append(A.turn_began(1, "enemy"))
    with pytest.raises(IllegalAction, match="not alive"):
        log.append(A.unit_acted("Validar", path=[(12, 4)], action=A.wait()))


def test_a_unit_cannot_act_on_the_other_sides_phase():
    log = opening()
    with pytest.raises(IllegalAction, match="player phase"):
        log.append(A.unit_acted("Validar", path=[(12, 4)], action=A.wait()))


def test_legal_actors_is_the_list_the_ui_renders():
    """A button that cannot exist cannot be clicked."""
    log = opening()
    assert set(log.legal_actors()) == {"Chrom", "Robin"}
    log.append(A.unit_acted("Chrom", path=[(1, 4), (2, 4)], action=A.wait()))
    assert set(log.legal_actors()) == {"Robin"}
    log.append(A.unit_acted("Robin", path=[(2, 3)], action=A.wait()))
    assert log.legal_actors() == []


def test_trading_does_not_spend_the_turn():
    log = opening()
    log.append(A.unit_acted(
        "Chrom", path=[(1, 4), (2, 4)],
        trades=[{"item": "Vulnerary", "to": "Robin"}],
        action=A.wait()))
    # The trade rode along with the action that did spend it.
    assert log.entries[-1].payload["trades"][0]["to"] == "Robin"
    assert log.state().unit("Chrom").acted_turn == 1


# --------------------------------------------------------------- durability
def test_uses_are_derived_from_the_recorded_spend():
    """Arithmetic over strikes -- except Armsthrift, which is a roll."""
    log = opening()
    log.append(A.unit_acted(
        "Robin", path=[(2, 3)],
        action=A.attack("Validar", range=2, strikes=[
            {"by": "Robin", "hit": True, "damage": 16,
             "weapon": "Thunder", "spent_use": True},
            {"by": "Robin", "hit": True, "damage": 16,
             "weapon": "Thunder", "spent_use": False},   # Armsthrift
        ])))
    assert log.state().uses_spent("Robin", "Thunder") == 1


# ------------------------------------------------------------------- rewind
def test_rewind_supersedes_without_deleting():
    log = opening()
    log.append(A.unit_acted("Chrom", path=[(1, 4), (2, 4)], action=A.wait()))
    log.append(A.phase_ended("player"))
    log.append(A.turn_began(1, "enemy"))
    log.append(A.phase_ended("enemy"))
    log.append(A.turn_began(2, "player"))
    before = len(log.entries)

    log.append(A.rewound(to_turn=1))
    st = log.state()
    assert st.turn == 1 and st.side == "player"
    assert st.unit("Chrom").pos == (1, 4)          # back where it deployed
    assert st.unit("Chrom").acted_turn is None
    # The branch is kept: it is the attempt that went wrong.
    assert len(log.entries) == before + 1
    assert len(effective(log.entries)) < len(log.entries)


def test_a_rewound_branch_stays_queryable():
    log = opening()
    log.append(A.unit_acted("Chrom", path=[(1, 4), (5, 4)], action=A.wait()))
    log.append(A.rewound(to_turn=1))
    walked = [e for e in log.entries
              if e.kind == "unit_acted" and e.actor == "Chrom"]
    assert walked and walked[0].payload["path"][-1] == (5, 4)


def test_acting_after_a_rewind_replaces_the_branch():
    log = opening()
    log.append(A.unit_acted("Chrom", path=[(1, 4), (5, 4)], action=A.wait()))
    log.append(A.rewound(to_turn=1))
    log.append(A.unit_acted("Chrom", path=[(1, 4), (1, 5)], action=A.wait()))
    assert log.state().unit("Chrom").pos == (1, 5)


# ---------------------------------------------------------------- provenance
def test_every_entry_records_where_it_came_from():
    """Calibration trains on `observed` and scores `simulated` against it."""
    log = opening()
    log.append(A.unit_acted(
        "Robin", path=[(2, 3)],
        action=A.attack("Validar", range=1,
                        strikes=[{"by": "Robin", "hit": True, "damage": 16}])),
        source="observed")
    assert log.entries[-1].source == "observed"
    assert log.entries[0].source == "authored"
    assert [e.source for e in log.observed()] == ["observed"]


def test_an_unknown_source_is_refused():
    log = opening()
    with pytest.raises(ValueError, match="source"):
        log.append(A.unit_acted("Chrom", path=[(1, 4)], action=A.wait()),
                   source="vibes")


# -------------------------------------------------------------- round trip
def test_the_log_survives_a_json_round_trip():
    log = opening()
    log.append(A.unit_acted("Chrom", path=[(1, 4), (2, 4)],
                            action=A.pair(into="Robin")))
    again = Log.from_json(log.to_json())
    assert [e.kind for e in again.entries] == [e.kind for e in log.entries]
    assert again.state().unit("Robin").carrying == "Chrom"
    assert again.state().unit("Chrom").riding_with == "Robin"


# ---------------------------------------------------------------- stat line
def test_a_deployed_unit_arrives_with_its_stat_line():
    """Combat needs the seven stats, so the fold has to carry them.

    They are stamped into `deployed` rather than looked up, for the same
    reason `mov` is: a replay that needs an external roster file to interpret
    it is not self-contained.
    """
    log = Log()
    log.append(A.battle_started(chapter="P", seed=1), source="authored")
    log.append(A.deployed([
        {"unit": "Validar", "side": "enemy", "tile": (12, 4), "hp": 39,
         "stats": {"str": 5, "mag": 21, "skl": 15, "spd": 13,
                   "lck": 12, "def": 15, "res": 12}},
    ]), source="authored")
    validar = log.state().unit("Validar")
    assert validar.stats["mag"] == 21
    assert validar.stats["spd"] == 13
    assert validar.stats["def"] == 15


def test_max_hp_lives_in_one_place_not_two():
    """`hp_max` is the only home for maximum HP.

    Prototype 1 kept `cur_hp` as a column *and* as something computable, and
    they drifted. A stat line that also carried `hp` would be the same wound:
    two numbers that must agree, so eventually two numbers that disagree.
    """
    log = Log()
    log.append(A.battle_started(chapter="P", seed=1), source="authored")
    log.append(A.deployed([
        {"unit": "Robin", "side": "player", "tile": (2, 3), "hp": 38,
         "stats": {"hp": 999, "spd": 6}},
    ]), source="authored")
    robin = log.state().unit("Robin")
    assert "hp" not in robin.stats
    assert robin.hp_max == 38


def test_a_unit_with_no_stat_line_still_deploys():
    """Movement does not need stats, so their absence is not an error here.

    The forecast is what refuses loudly when it cannot answer -- that is where
    a missing Speed actually bites, and where the message can say so.
    """
    log = opening()
    assert log.state().unit("Chrom").stats == {}


def test_replaying_the_same_log_gives_the_same_state():
    log = opening()
    log.append(A.unit_acted("Chrom", path=[(1, 4), (2, 4)], action=A.wait()))
    a, b = log.state(), log.state()
    assert (a.turn, a.side) == (b.turn, b.side)
    assert {u.name: u.pos for u in a.on_board()} == \
           {u.name: u.pos for u in b.on_board()}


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
