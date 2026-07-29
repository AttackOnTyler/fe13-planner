"""Playing a chapter: move, attack, end turn, and the state that survives it.

The other suites all check a frozen position. These check that the position
can *change* and that the change is recorded correctly, which is the part a
turn-by-turn tool lives or dies on.
"""
import os
import re
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "web"))

_tmp = tempfile.mkdtemp()
_DB = os.path.join(_tmp, "play.db")
os.environ["FE13_DB"] = _DB

import web.app as webapp  # noqa: E402
from feaw import battle as fbattle  # noqa: E402

webapp.app.config["TESTING"] = True

# web.app is a singleton, so every test module in one pytest process shares
# whatever FE13_DB says at request time. Reassert this module's own database
# before each test, or the modules quietly contaminate each other.
import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def _own_database():
    os.environ["FE13_DB"] = _DB
    yield

client = webapp.app.test_client()

_seq = iter(range(500, 999))

ENEMY = {"e_label": "Barb", "e_level": "3", "e_hp": "25", "e_str": "14",
         "e_skl": "6", "e_spd": "6", "e_lck": "1", "e_def": "5", "e_res": "0",
         "e_mov": "4", "e_weapon": "Iron Axe", "e_movement": "foot",
         "e_ai": "aggressive"}
CHROM = {"p_name": "Chrom", "p_class": "Lord", "p_level": "1", "p_hp": "20",
         "p_str": "7", "p_skl": "6", "p_spd": "7", "p_lck": "6", "p_def": "6",
         "p_res": "1", "p_mov": "5", "p_weapon": "Bronze Sword"}


def chapter(w=12, h=8):
    r = client.post("/chapter", data={"number": str(next(_seq)), "name": "Play",
                                      "width": str(w), "height": str(h),
                                      "deploy_slots": "6", "objective": "rout"})
    return int(r.headers["Location"].rsplit("/", 1)[1])


def paint(cid, x, y, tool, **extra):
    data = {"x": str(x), "y": str(y), "tool": tool}
    data.update(extra)
    client.post(f"/chapter/{cid}/paint", data=data)


def start(cid, seed="1"):
    body = client.post(f"/chapter/{cid}/play/start", data={"seed": seed})
    assert body.status_code == 200
    with webapp.app.app_context():
        return webapp.db.active_battle(webapp.con(), cid)["id"]


def state(cid, bid):
    with webapp.app.app_context():
        return webapp.battle_state(cid, bid)


# ------------------------------------------------------------------- setup
def test_starting_a_battle_copies_the_chapter_setup():
    cid = chapter()
    paint(cid, 5, 5, "player:", **CHROM)
    paint(cid, 5, 2, "enemy:", **ENEMY)
    bid = start(cid)
    st = state(cid, bid)
    assert st.turn == 1 and st.phase == "player"
    assert [p.name for p in st.players] == ["Chrom"]
    assert st.players[0].pos == (5, 5)
    assert st.players[0].pair.lead.hp == 20
    assert [e.label for e in st.enemies] == ["Barb"]


def test_a_battle_needs_a_unit_before_it_will_start():
    cid = chapter()
    body = client.post(f"/chapter/{cid}/play/start", data={}).get_data(as_text=True)
    assert "before starting a battle" in body


def test_starting_again_abandons_the_previous_attempt():
    """Soft-resetting is starting a new battle, and history keeps the old one."""
    cid = chapter()
    paint(cid, 5, 5, "player:", **CHROM)
    paint(cid, 5, 2, "enemy:", **ENEMY)
    first = start(cid)
    second = start(cid)
    assert second != first
    with webapp.app.app_context():
        c = webapp.con()
        assert webapp.db.battle_row(c, first)["status"] == "abandoned"
        assert webapp.db.battle_row(c, second)["status"] == "active"


# -------------------------------------------------------------------- moving
def test_a_move_is_staged_until_an_action_commits_it():
    """Fire Emblem lets you walk somewhere, look, and back out."""
    cid = chapter()
    paint(cid, 5, 5, "player:", **CHROM)
    paint(cid, 5, 2, "enemy:", **ENEMY)
    bid = start(cid)
    client.post(f"/chapter/{cid}/play/move",
                data={"bid": bid, "unit": "Chrom", "x": "5", "y": "7"})
    assert state(cid, bid).players[0].pos == (5, 5)      # not yet
    with webapp.app.app_context():
        assert webapp.db.pending(webapp.con(), bid) == ("Chrom", (5, 7))
    client.post(f"/chapter/{cid}/play/wait", data={"bid": bid, "unit": "Chrom"})
    st = state(cid, bid)
    assert st.players[0].pos == (5, 7)                   # committed
    assert "Chrom" in st.moved
    with webapp.app.app_context():
        assert webapp.db.pending(webapp.con(), bid) == (None, None)


def test_restaging_replans_from_the_start_rather_than_leapfrogging():
    """Each click re-measures from where the unit stands, not the last hop."""
    cid = chapter()
    paint(cid, 1, 4, "player:", **CHROM)                 # Mov 5
    paint(cid, 11, 4, "enemy:", **ENEMY)
    bid = start(cid)
    client.post(f"/chapter/{cid}/play/move",
                data={"bid": bid, "unit": "Chrom", "x": "6", "y": "4"})
    # 11,4 is within Mov of 6,4 but not of 1,4 -- it must be refused.
    body = client.post(f"/chapter/{cid}/play/move",
                       data={"bid": bid, "unit": "Chrom", "x": "11", "y": "4"}
                       ).get_data(as_text=True)
    assert "Out of range" in body
    with webapp.app.app_context():
        assert webapp.db.pending(webapp.con(), bid) == ("Chrom", (6, 4))


def test_staging_writes_nothing_to_the_log():
    """Wandering a unit around looking at options must not fill the log."""
    cid = chapter()
    paint(cid, 5, 5, "player:", **CHROM)
    paint(cid, 5, 2, "enemy:", **ENEMY)
    bid = start(cid)
    for tile in ((5, 6), (5, 7), (6, 5), (4, 5)):
        client.post(f"/chapter/{cid}/play/move",
                    data={"bid": bid, "unit": "Chrom",
                          "x": str(tile[0]), "y": str(tile[1])})
    with webapp.app.app_context():
        moves = [r for r in webapp.db.battle_log(webapp.con(), bid)
                 if r["verb"] == "move"]
    assert moves == []
    client.post(f"/chapter/{cid}/play/wait", data={"bid": bid, "unit": "Chrom"})
    with webapp.app.app_context():
        moves = [r for r in webapp.db.battle_log(webapp.con(), bid)
                 if r["verb"] == "move"]
    assert len(moves) == 1                    # one line, the committed one
    assert "4,5" in moves[0]["detail"]


def test_a_staged_move_can_be_cancelled():
    cid = chapter()
    paint(cid, 5, 5, "player:", **CHROM)
    paint(cid, 5, 2, "enemy:", **ENEMY)
    bid = start(cid)
    client.post(f"/chapter/{cid}/play/move",
                data={"bid": bid, "unit": "Chrom", "x": "5", "y": "7"})
    client.post(f"/chapter/{cid}/play/cancel",
                data={"bid": bid, "unit": "Chrom"})
    with webapp.app.app_context():
        assert webapp.db.pending(webapp.con(), bid) == (None, None)
    st = state(cid, bid)
    assert st.players[0].pos == (5, 5) and "Chrom" not in st.moved


def test_selecting_another_unit_abandons_the_staged_move():
    cid = chapter()
    paint(cid, 5, 5, "player:", **CHROM)
    paint(cid, 6, 5, "player:", **{**CHROM, "p_name": "Sully"})
    paint(cid, 5, 2, "enemy:", **ENEMY)
    bid = start(cid)
    client.post(f"/chapter/{cid}/play/move",
                data={"bid": bid, "unit": "Chrom", "x": "5", "y": "7"})
    client.post(f"/chapter/{cid}/play/select", data={"bid": bid, "unit": "Sully"})
    with webapp.app.app_context():
        assert webapp.db.pending(webapp.con(), bid) == (None, None)


def test_attacking_commits_the_staged_move_first():
    cid = chapter()
    paint(cid, 5, 6, "player:", **CHROM)
    paint(cid, 5, 2, "enemy:", **ENEMY)
    bid = start(cid)
    client.post(f"/chapter/{cid}/play/move",
                data={"bid": bid, "unit": "Chrom", "x": "5", "y": "3"})
    client.post(f"/chapter/{cid}/play/attack",
                data={"bid": bid, "unit": "Chrom", "target": "Barb"})
    st = state(cid, bid)
    assert st.players[0].pos == (5, 3)
    assert st.enemies[0].pair.lead.hp < 25


def test_moving_out_of_range_is_refused():
    cid = chapter()
    paint(cid, 1, 1, "player:", **CHROM)          # Mov 5
    paint(cid, 5, 2, "enemy:", **ENEMY)
    bid = start(cid)
    body = client.post(f"/chapter/{cid}/play/move",
                       data={"bid": bid, "unit": "Chrom", "x": "11", "y": "7"}
                       ).get_data(as_text=True)
    assert "Out of range" in body
    assert state(cid, bid).players[0].pos == (1, 1)


def test_impassable_terrain_is_not_reachable():
    cid = chapter()
    paint(cid, 1, 1, "player:", **CHROM)
    paint(cid, 5, 2, "enemy:", **ENEMY)
    paint(cid, 2, 1, "terrain:wall")
    paint(cid, 1, 2, "terrain:wall")
    paint(cid, 1, 0, "terrain:wall")
    paint(cid, 0, 1, "terrain:wall")
    bid = start(cid)
    body = client.post(f"/chapter/{cid}/play/move",
                       data={"bid": bid, "unit": "Chrom", "x": "3", "y": "1"}
                       ).get_data(as_text=True)
    assert "Out of range" in body           # walled in on all four sides


def test_a_unit_that_has_acted_cannot_act_again():
    cid = chapter()
    paint(cid, 5, 5, "player:", **CHROM)
    paint(cid, 5, 2, "enemy:", **ENEMY)
    bid = start(cid)
    client.post(f"/chapter/{cid}/play/wait", data={"bid": bid, "unit": "Chrom"})
    body = client.post(f"/chapter/{cid}/play/move",
                       data={"bid": bid, "unit": "Chrom", "x": "5", "y": "6"}
                       ).get_data(as_text=True)
    assert "already acted" in body


# ------------------------------------------------------------------ fighting
def test_attacking_applies_damage_to_both_sides():
    cid = chapter()
    paint(cid, 5, 3, "player:", **CHROM)
    paint(cid, 5, 2, "enemy:", **ENEMY)       # adjacent
    bid = start(cid)
    before = state(cid, bid)
    assert before.enemies[0].pair.lead.hp == 25
    client.post(f"/chapter/{cid}/play/attack",
                data={"bid": bid, "unit": "Chrom", "target": "Barb"})
    after = state(cid, bid)
    assert after.enemies[0].pair.lead.hp < 25          # Chrom connected
    assert "Chrom" in after.moved                      # attacking spends the turn


def test_the_same_attack_replays_identically():
    """Seeded on battle+turn+actor+target, so a refresh cannot reroll a fight."""
    cid = chapter()
    paint(cid, 5, 3, "player:", **CHROM)
    paint(cid, 5, 2, "enemy:", **ENEMY)
    results = []
    for _ in range(2):
        bid = start(cid, seed="7")
        client.post(f"/chapter/{cid}/play/attack",
                    data={"bid": bid, "unit": "Chrom", "target": "Barb"})
        st = state(cid, bid)
        results.append((st.enemies[0].pair.lead.hp, st.players[0].pair.lead.hp))
    assert results[0] == results[1]


def test_killing_the_last_enemy_clears_the_chapter_and_records_it():
    cid = chapter()
    paint(cid, 5, 3, "player:", **{**CHROM, "p_str": "60"})   # one-shot
    paint(cid, 5, 2, "enemy:", **ENEMY)
    bid = start(cid)
    client.post(f"/chapter/{cid}/play/attack",
                data={"bid": bid, "unit": "Chrom", "target": "Barb"})
    with webapp.app.app_context():
        c = webapp.con()
        assert webapp.db.battle_row(c, bid)["status"] == "cleared"
        n = c.execute("SELECT COUNT(*) n FROM position_outcomes").fetchone()["n"]
    assert n >= 1              # the attempt is banked without being asked


# --------------------------------------------------------------- enemy phase
def test_ending_the_turn_rolls_the_enemy_phase_and_advances():
    cid = chapter()
    paint(cid, 5, 4, "player:", **CHROM)
    paint(cid, 5, 2, "enemy:", **ENEMY)         # Mov 4, will close and swing
    bid = start(cid)
    client.post(f"/chapter/{cid}/play/endturn", data={"bid": bid})
    st = state(cid, bid)
    assert st.turn == 2 and st.phase == "player"
    assert st.moved == set()                    # everyone refreshed
    with webapp.app.app_context():
        log = webapp.db.battle_log(webapp.con(), bid)
    verbs = {r["verb"] for r in log}
    assert "phase" in verbs
    assert any(r["phase"] == "enemy" for r in log)


def test_the_enemy_actually_closes_the_distance():
    cid = chapter()
    paint(cid, 5, 6, "player:", **CHROM)
    paint(cid, 5, 2, "enemy:", **ENEMY)
    bid = start(cid)
    before = state(cid, bid).enemies[0].pos
    client.post(f"/chapter/{cid}/play/endturn", data={"bid": bid})
    after = state(cid, bid).enemies[0].pos
    assert after != before                       # aggressive AI advanced


def test_a_stationary_enemy_stays_put():
    cid = chapter()
    paint(cid, 5, 6, "player:", **CHROM)
    paint(cid, 5, 1, "enemy:", **{**ENEMY, "e_ai": "stationary", "e_mov": "0"})
    bid = start(cid)
    client.post(f"/chapter/{cid}/play/endturn", data={"bid": bid})
    assert state(cid, bid).enemies[0].pos == (5, 1)


def test_losing_every_unit_ends_the_battle():
    cid = chapter()
    paint(cid, 5, 3, "player:", **{**CHROM, "p_hp": "1", "p_def": "0"})
    for x in (4, 5, 6):
        paint(cid, x, 2, "enemy:", **{**ENEMY, "e_label": f"B{x}",
                                      "e_str": "40"})
    bid = start(cid)
    client.post(f"/chapter/{cid}/play/endturn", data={"bid": bid})
    with webapp.app.app_context():
        assert webapp.db.battle_row(webapp.con(), bid)["status"] == "lost"


# ------------------------------------------------------------- library rules
def test_legal_moves_respects_body_blocking():
    """Allies can be crossed but not stopped on; enemies block outright."""
    cid = chapter()
    paint(cid, 5, 5, "player:", **CHROM)
    paint(cid, 5, 4, "player:", **{**CHROM, "p_name": "Sully"})
    paint(cid, 5, 3, "enemy:", **ENEMY)
    bid = start(cid)
    st = state(cid, bid)
    with webapp.app.app_context():
        grid = webapp.load_grid(cid)
    me = st.players[0]
    moves = fbattle.legal_moves(me, grid, st.living_players(),
                                st.living_enemies(), mov=5)
    assert (5, 4) not in moves          # ally standing there
    assert (5, 3) not in moves          # enemy blocks
    assert (5, 6) in moves


def test_the_outlook_recomputes_as_a_unit_moves():
    """The number worth watching is survival at the position you end on."""
    cid = chapter(w=14, h=12)
    paint(cid, 6, 11, "player:", **CHROM)
    for x in (5, 6, 7):
        paint(cid, x, 0, "enemy:", **{**ENEMY, "e_label": f"B{x}",
                                      "e_mov": "6"})
    bid = start(cid)
    with webapp.app.app_context():
        grid = webapp.load_grid(cid)
        far = fbattle.forecast_phase(webapp.battle_state(cid, bid), grid,
                                     webapp.cfg(), trials=200)
    client.post(f"/chapter/{cid}/play/move",
                data={"bid": bid, "unit": "Chrom", "x": "6", "y": "6"})
    # The readout has to reflect the tile being CONSIDERED -- seeing its
    # danger before committing is the whole point of staging the move.
    body = client.post(f"/chapter/{cid}/play/select",
                       data={"bid": bid, "unit": "Chrom"}).get_data(as_text=True)
    assert far["Chrom"].attackers == 0
    assert "Measured from <strong>6,6</strong>" in body
    attackers = int(re.search(
        r"<td>Chrom</td>\s*<td class=\"num\"[^>]*>(\d+)</td>", body).group(1))
    assert attackers >= 1                      # would walk into the danger zone


# -------------------------------------------------------------- rewinding
def test_rewinding_puts_the_turn_back():
    """Take the turn, watch the enemy phase, dislike it, take it again."""
    cid = chapter()
    paint(cid, 5, 6, "player:", **CHROM)
    paint(cid, 5, 2, "enemy:", **ENEMY)
    bid = start(cid)
    client.post(f"/chapter/{cid}/play/move",
                data={"bid": bid, "unit": "Chrom", "x": "5", "y": "4"})
    client.post(f"/chapter/{cid}/play/wait", data={"bid": bid, "unit": "Chrom"})
    client.post(f"/chapter/{cid}/play/endturn", data={"bid": bid})
    assert state(cid, bid).turn == 2

    client.post(f"/chapter/{cid}/play/rewind", data={"bid": bid, "turn": "1"})
    st = state(cid, bid)
    assert st.turn == 1 and st.phase == "player"
    assert st.players[0].pos == (5, 6)          # back where it started
    assert st.moved == set()
    assert st.players[0].pair.lead.hp == st.players[0].pair.lead.hp_max


def test_rewinding_truncates_the_log_rather_than_leaving_ghosts():
    cid = chapter()
    paint(cid, 5, 6, "player:", **CHROM)
    paint(cid, 5, 2, "enemy:", **ENEMY)
    bid = start(cid)
    client.post(f"/chapter/{cid}/play/move",
                data={"bid": bid, "unit": "Chrom", "x": "5", "y": "4"})
    client.post(f"/chapter/{cid}/play/wait", data={"bid": bid, "unit": "Chrom"})
    with webapp.app.app_context():
        assert any(r["verb"] == "move"
                   for r in webapp.db.battle_log(webapp.con(), bid))
    client.post(f"/chapter/{cid}/play/rewind", data={"bid": bid, "turn": "1"})
    with webapp.app.app_context():
        log = webapp.db.battle_log(webapp.con(), bid)
    assert [r["verb"] for r in log] == ["phase"]     # only "battle started"


def test_every_played_turn_is_rewindable_up_to_the_cap():
    cid = chapter()
    paint(cid, 1, 6, "player:", **CHROM)
    paint(cid, 9, 1, "enemy:", **{**ENEMY, "e_ai": "stationary", "e_mov": "0"})
    bid = start(cid)
    for _ in range(3):
        client.post(f"/chapter/{cid}/play/endturn", data={"bid": bid})
    with webapp.app.app_context():
        assert webapp.db.rewindable_turns(webapp.con(), bid) == [1, 2, 3, 4]
    client.post(f"/chapter/{cid}/play/rewind", data={"bid": bid, "turn": "2"})
    with webapp.app.app_context():
        # Turns after the one you went back to are gone -- you are on a new
        # timeline and they did not happen.
        assert webapp.db.rewindable_turns(webapp.con(), bid) == [1, 2]
    assert state(cid, bid).turn == 2


def test_rewinding_undoes_damage_and_deaths():
    cid = chapter()
    paint(cid, 5, 3, "player:", **{**CHROM, "p_hp": "6", "p_def": "0"})
    for x in (4, 5, 6):
        paint(cid, x, 2, "enemy:", **{**ENEMY, "e_label": f"B{x}",
                                      "e_str": "40"})
    bid = start(cid)
    client.post(f"/chapter/{cid}/play/endturn", data={"bid": bid})
    with webapp.app.app_context():
        assert webapp.db.battle_row(webapp.con(), bid)["status"] == "lost"
    client.post(f"/chapter/{cid}/play/rewind", data={"bid": bid, "turn": "1"})
    with webapp.app.app_context():
        assert webapp.db.battle_row(webapp.con(), bid)["status"] == "active"
    st = state(cid, bid)
    assert len(st.living_players()) == 1
    assert st.players[0].pair.lead.hp == 6


def test_restarting_the_battle_is_still_a_separate_thing():
    """Rewind takes a turn back; restart throws the whole attempt away."""
    cid = chapter()
    paint(cid, 5, 6, "player:", **CHROM)
    paint(cid, 5, 2, "enemy:", **ENEMY)
    bid = start(cid)
    client.post(f"/chapter/{cid}/play/endturn", data={"bid": bid})
    client.post(f"/chapter/{cid}/play/start", data={"seed": "1"})
    with webapp.app.app_context():
        new_bid = webapp.db.active_battle(webapp.con(), cid)["id"]
        assert new_bid != bid
        assert webapp.db.battle_row(webapp.con(), bid)["status"] == "abandoned"
    assert state(cid, new_bid).turn == 1


def test_the_rewind_control_appears_once_a_turn_has_been_recorded():
    cid = chapter()
    paint(cid, 5, 6, "player:", **CHROM)
    paint(cid, 5, 2, "enemy:", **ENEMY)
    start(cid)
    body = client.get(f"/chapter/{cid}/play").get_data(as_text=True)
    assert "Rewind" in body and "Restart chapter" in body


def test_the_play_page_renders_without_a_battle():
    cid = chapter()
    paint(cid, 5, 5, "player:", **CHROM)
    body = client.get(f"/chapter/{cid}/play").get_data(as_text=True)
    assert "Start battle" in body and "No battle running" in body


def test_the_play_page_shows_the_board_and_log_once_started():
    cid = chapter()
    paint(cid, 5, 5, "player:", **CHROM)
    paint(cid, 5, 2, "enemy:", **ENEMY)
    start(cid)
    body = client.get(f"/chapter/{cid}/play").get_data(as_text=True)
    assert "Turn 1" in body and "your phase" in body
    assert "If the enemy phase ran now" in body
    assert "battle started" in body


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
