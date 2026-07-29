"""The unified data model: characters, runs, snapshots, prefill, pair-up.

The claim being tested is that these are one model rather than four features:
placing a unit records a snapshot, snapshots feed the prefill, the prefill
fills the placement form, and a partner set there reaches the combat resolver.
"""
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "web"))

_tmp = tempfile.mkdtemp()
_DB = os.path.join(_tmp, "roster.db")
os.environ["FE13_DB"] = _DB

import web.app as webapp  # noqa: E402
from feaw import db as feawdb  # noqa: E402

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

_seq = iter(range(1000, 1999))

CHROM = {"p_name": "Chrom", "p_class": "Lord", "p_level": "1", "p_hp": "20",
         "p_str": "7", "p_mag": "0", "p_skl": "6", "p_spd": "7", "p_lck": "6",
         "p_def": "6", "p_res": "1", "p_mov": "5", "p_weapon": "Bronze Sword"}
ENEMY = {"e_label": "Barb", "e_hp": "25", "e_str": "14", "e_skl": "6",
         "e_spd": "6", "e_lck": "1", "e_def": "5", "e_res": "0", "e_mov": "4",
         "e_weapon": "Iron Axe"}


def chapter(num=None):
    r = client.post("/chapter", data={"number": str(num or next(_seq)),
                                      "name": "Roster", "width": "12",
                                      "height": "8", "deploy_slots": "6",
                                      "objective": "rout"})
    return int(r.headers["Location"].rsplit("/", 1)[1])


def paint(cid, x, y, tool, **extra):
    data = {"x": str(x), "y": str(y), "tool": tool}
    data.update(extra)
    return client.post(f"/chapter/{cid}/paint", data=data)


def con():
    return webapp.con()


# --------------------------------------------------------------------- runs
def test_a_run_exists_and_is_switchable():
    with webapp.app.app_context():
        first = feawdb.active_run(con())
        assert first["active"] == 1
    client.post("/run/new", data={"name": "attempt 2"})
    with webapp.app.app_context():
        assert feawdb.active_run(con())["name"] == "attempt 2"
        runs = feawdb.list_runs(con())
        assert len(runs) >= 2
        assert sum(r["active"] for r in runs) == 1      # exactly one active
        client.post("/run/switch", data={"run_id": str(first["id"])})
        assert feawdb.active_run(con())["id"] == first["id"]


def test_a_new_run_inherits_the_current_ruleset():
    cid = chapter()
    client.post("/run", data={"cid": str(cid), "difficulty": "lunatic",
                              "mode": "casual"})
    client.post("/run/new", data={"name": "inheritor"})
    with webapp.app.app_context():
        r = feawdb.active_run(con())
    assert r["difficulty"] == "lunatic" and r["mode"] == "casual"
    client.post("/run", data={"cid": str(cid), "difficulty": "lunatic+",
                              "mode": "classic"})


def test_the_run_switcher_is_in_the_chrome():
    cid = chapter()
    body = client.get(f"/chapter/{cid}").get_data(as_text=True)
    assert 'name="run_id"' in body


# ------------------------------------------------------------------ roster
def test_placing_a_unit_adds_it_to_the_roster_automatically():
    cid = chapter()
    paint(cid, 5, 5, "player:", **{**CHROM, "p_name": "Lissa",
                                   "p_class": "Cleric"})
    with webapp.app.app_context():
        roster = {c["name"]: c for c in feawdb.list_characters(con())}
    assert "Lissa" in roster
    assert roster["Lissa"]["class_name"] == "Cleric"


def test_a_character_can_be_added_and_removed_by_hand():
    cid = chapter()
    client.post(f"/chapter/{cid}/character",
                data={"c_name": "Frederick", "c_class": "Great Knight",
                      "c_join": "P", "c_level": "1", "c_mov": "7",
                      "c_movement": "mounted"})
    with webapp.app.app_context():
        roster = {c["name"]: c for c in feawdb.list_characters(con())}
    assert roster["Frederick"]["mov"] == 7
    assert roster["Frederick"]["movement_type"] == "mounted"
    client.post(f"/chapter/{cid}/character/delete", data={"name": "Frederick"})
    with webapp.app.app_context():
        assert "Frederick" not in {c["name"] for c in feawdb.list_characters(con())}


def test_removing_a_character_keeps_their_recorded_history():
    """Snapshots are evidence, not configuration."""
    cid = chapter()
    paint(cid, 4, 4, "player:", **{**CHROM, "p_name": "Virion"})
    client.post(f"/chapter/{cid}/character/delete", data={"name": "Virion"})
    with webapp.app.app_context():
        n = con().execute("SELECT COUNT(*) c FROM unit_snapshots "
                          "WHERE character='Virion'").fetchone()["c"]
    assert n >= 1


# --------------------------------------------------------------- snapshots
def test_placing_a_unit_records_a_snapshot():
    cid = chapter()
    paint(cid, 5, 5, "player:", **{**CHROM, "p_name": "Sully", "p_level": "3",
                                   "p_spd": "11"})
    with webapp.app.app_context():
        r = con().execute("SELECT * FROM unit_snapshots WHERE character='Sully' "
                          "ORDER BY id DESC LIMIT 1").fetchone()
    assert r["level"] == 3 and r["spd"] == 11
    assert r["run_id"] is not None


def test_the_estimate_uses_the_exact_level_when_it_has_one():
    with webapp.app.app_context():
        c = con()
        feawdb.record_snapshot(c, "Stahl", 6, {"hp": 30, "str": 12, "spd": 9})
        feawdb.record_snapshot(c, "Stahl", 6, {"hp": 32, "str": 14, "spd": 11})
        feawdb.record_snapshot(c, "Stahl", 9, {"hp": 40, "str": 20, "spd": 15})
        est = feawdb.estimate_stats(c, "Stahl", 6)
    assert est.exact and est.samples == 2
    assert est.stats["hp"] == 31 and est.stats["str"] == 13
    assert "level 6" in est.note()


def test_averages_round_half_down_rather_than_to_even():
    """A survivability tool must not round a stat up on a tie."""
    with webapp.app.app_context():
        c = con()
        feawdb.record_snapshot(c, "Rounder", 5, {"spd": 20, "str": 21})
        feawdb.record_snapshot(c, "Rounder", 5, {"spd": 21, "str": 22})
        est = feawdb.estimate_stats(c, "Rounder", 5)
    assert est.stats["spd"] == 20        # 20.5 -> 20, not 20 by luck
    assert est.stats["str"] == 21        # 21.5 -> 21, not 22


def test_units_entered_before_the_roster_existed_are_backfilled():
    """The chapter rows are the evidence; the roster just reads them."""
    cid = chapter()
    paint(cid, 2, 2, "player:", **{**CHROM, "p_name": "Donnel",
                                   "p_class": "Villager"})
    with webapp.app.app_context():
        c = con()
        c.execute("DELETE FROM characters WHERE name='Donnel'")
        c.execute("DELETE FROM unit_snapshots WHERE character='Donnel'")
        c.commit()
        assert "Donnel" not in {x["name"] for x in feawdb.list_characters(c)}
        assert "Donnel" in feawdb.backfill_roster(c)
        roster = {x["name"]: x for x in feawdb.list_characters(c)}
        n = c.execute("SELECT COUNT(*) c FROM unit_snapshots "
                      "WHERE character='Donnel'").fetchone()["c"]
        assert feawdb.backfill_roster(c) == []       # idempotent
    assert roster["Donnel"]["class_name"] == "Villager"
    assert n == 1


def test_backfill_records_every_chapter_a_character_appears_in():
    """One stat line per placement -- a character in three chapters is three."""
    a, b = chapter(), chapter()
    paint(a, 2, 2, "player:", **{**CHROM, "p_name": "Nowi", "p_level": "10"})
    paint(b, 3, 3, "player:", **{**CHROM, "p_name": "Nowi", "p_level": "14"})
    with webapp.app.app_context():
        c = con()
        c.execute("DELETE FROM unit_snapshots WHERE character='Nowi'")
        c.execute("DELETE FROM characters WHERE name='Nowi'")
        c.commit()
        feawdb.backfill_roster(c)
        levels = sorted(r["level"] for r in c.execute(
            "SELECT level FROM unit_snapshots WHERE character='Nowi'"))
    assert levels == [10, 14]


def test_the_estimate_widens_to_plus_or_minus_one_when_it_must():
    with webapp.app.app_context():
        c = con()
        feawdb.record_snapshot(c, "Kellam", 4, {"hp": 26, "def": 12})
        feawdb.record_snapshot(c, "Kellam", 6, {"hp": 30, "def": 14})
        est = feawdb.estimate_stats(c, "Kellam", 5)
    assert not est.exact and est.samples == 2
    assert est.stats["hp"] == 28 and est.stats["def"] == 13
    assert est.levels_used == [4, 6]


def test_an_unrecorded_character_gets_nothing_rather_than_a_guess():
    with webapp.app.app_context():
        est = feawdb.estimate_stats(con(), "Nobody", 7)
    assert est.samples == 0 and est.stats == {}
    assert "no history" in est.note()


def test_snapshots_pool_across_runs():
    """Level 12 in your second attempt is evidence about level 12 in the third."""
    with webapp.app.app_context():
        c = con()
        feawdb.record_snapshot(c, "Miriel", 8, {"mag": 12}, run_id=1)
        feawdb.record_snapshot(c, "Miriel", 8, {"mag": 14}, run_id=2)
        est = feawdb.estimate_stats(c, "Miriel", 8)
    assert est.samples == 2 and est.stats["mag"] == 13


# ----------------------------------------------------------------- prefill
def test_the_prefill_fragment_fills_the_form_from_history():
    cid = chapter()
    with webapp.app.app_context():
        feawdb.record_snapshot(con(), "Vaike", 5,
                               {"hp": 28, "str": 13, "mag": 0, "skl": 8,
                                "spd": 9, "lck": 4, "def": 9, "res": 1})
    body = client.post(f"/chapter/{cid}/prefill",
                       data={"p_name": "Vaike", "p_level": "5"}
                       ).get_data(as_text=True)
    assert 'name="p_hp" type="number" value="28"' in body
    assert 'name="p_str" type="number" value="13"' in body
    assert "from your runs" in body


def test_the_prefill_says_when_it_is_approximating():
    cid = chapter()
    with webapp.app.app_context():
        feawdb.record_snapshot(con(), "Sumia", 10, {"spd": 15})
    body = client.post(f"/chapter/{cid}/prefill",
                       data={"p_name": "Sumia", "p_level": "11"}
                       ).get_data(as_text=True)
    assert "approximated" in body and "real approximation" in body


def test_the_prefill_is_blank_and_honest_with_no_history():
    cid = chapter()
    body = client.post(f"/chapter/{cid}/prefill",
                       data={"p_name": "Gregor", "p_level": "9"}
                       ).get_data(as_text=True)
    assert "no history" in body
    assert 'name="p_hp" type="number" value=""' in body


def test_the_player_dialog_offers_the_roster_as_a_datalist():
    cid = chapter()
    paint(cid, 5, 5, "player:", **CHROM)
    body = client.get(f"/chapter/{cid}").get_data(as_text=True)
    assert 'list="roster"' in body and '<datalist id="roster">' in body
    assert 'value="Chrom"' in body


# ----------------------------------------------------------------- pair up
def test_a_partner_applies_pair_up_and_removes_the_rider_from_the_map():
    cid = chapter()
    paint(cid, 5, 5, "player:", **{**CHROM, "p_name": "Frederick",
                                   "p_class": "Great Knight", "p_str": "14",
                                   "p_def": "13", "p_hp": "30"})
    paint(cid, 6, 5, "player:", **{**CHROM, "p_partner": "Frederick",
                                   "p_support": "none"})
    with webapp.app.app_context():
        players = webapp.load_players(cid)
    assert [p.name for p in players] == ["Chrom"]      # Frederick rides along
    chrom = players[0]
    assert chrom.pair.support is not None
    assert chrom.pair.support.name == "Frederick"
    # Great Knight gives +3 Str / +3 Def, plus threshold bonuses for 10+ stats.
    assert chrom.pair.lead.str_ > int(CHROM["p_str"])
    assert chrom.pair.lead.def_ > int(CHROM["p_def"])


def test_a_pair_gets_dual_strike_and_guard_rates():
    cid = chapter()
    paint(cid, 5, 5, "player:", **{**CHROM, "p_name": "Sully", "p_skl": "10"})
    paint(cid, 6, 5, "player:", **{**CHROM, "p_partner": "Sully"})
    with webapp.app.app_context():
        solo_cfg = webapp.cfg()
        pair = webapp.load_players(cid)[0].pair
    assert pair.dual_strike_rate(solo_cfg) > 0
    assert pair.dual_guard_rate(solo_cfg, pair.lead.weapon) > 0


def test_a_dangling_partner_name_is_ignored_rather_than_crashing():
    cid = chapter()
    paint(cid, 5, 5, "player:", **{**CHROM, "p_partner": "Nobody Here"})
    with webapp.app.app_context():
        players = webapp.load_players(cid)
    assert len(players) == 1 and players[0].pair.support is None


def test_pair_up_reaches_the_enemy_phase_readout():
    """A partner has to change the numbers, or it is decoration."""
    cid = chapter()
    paint(cid, 5, 2, "enemy:", **ENEMY)
    paint(cid, 5, 5, "player:", **{**CHROM, "p_name": "Kellam",
                                   "p_class": "Knight", "p_def": "14",
                                   "p_hp": "28"})
    solo = client.post(f"/chapter/{cid}/analysis",
                       data={"turn": "1", "trials": "400"}).get_data(as_text=True)
    paint(cid, 6, 5, "player:", **{**CHROM, "p_partner": "Kellam"})
    paired = client.post(f"/chapter/{cid}/analysis",
                         data={"turn": "1", "trials": "400"}).get_data(as_text=True)
    assert "Kellam" in solo
    assert "Kellam" not in paired          # now riding, not deployed
    assert "Chrom" in paired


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
