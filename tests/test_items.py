"""Items, packs, the convoy, trading, and pair-up during a battle.

The through-line: an item is a row that moves between owners, the convoy is an
owner with no name, and a pair is two bodies that became one. Each of those is
a small idea, and the tests pin the edges where they interact -- a full pack,
a separated partner with nowhere to stand, a trade to someone out of reach.
"""
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "web"))

_tmp = tempfile.mkdtemp()
_DB = os.path.join(_tmp, "items.db")
os.environ["FE13_DB"] = _DB

import web.app as webapp  # noqa: E402
from feaw import battle as fbattle, db as feawdb  # noqa: E402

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

_seq = iter(range(2000, 2999))

UNIT = {"p_class": "Lord", "p_level": "1", "p_hp": "30", "p_str": "7",
        "p_mag": "0", "p_skl": "6", "p_spd": "7", "p_lck": "6", "p_def": "6",
        "p_res": "1", "p_mov": "5", "p_weapon": "Bronze Sword"}
ENEMY = {"e_label": "Barb", "e_hp": "25", "e_str": "12", "e_skl": "6",
         "e_spd": "6", "e_lck": "1", "e_def": "5", "e_res": "0", "e_mov": "4",
         "e_weapon": "Iron Axe"}


def chapter():
    r = client.post("/chapter", data={"number": str(next(_seq)), "name": "Items",
                                      "width": "12", "height": "8",
                                      "deploy_slots": "6", "objective": "rout"})
    return int(r.headers["Location"].rsplit("/", 1)[1])


def paint(cid, x, y, tool, **extra):
    data = {"x": str(x), "y": str(y), "tool": tool}
    data.update(extra)
    return client.post(f"/chapter/{cid}/paint", data=data)


def con():
    return webapp.con()


def start(cid):
    client.post(f"/chapter/{cid}/play/start", data={"seed": "1"})
    with webapp.app.app_context():
        return feawdb.active_battle(con(), cid)["id"]


def state(cid, bid):
    with webapp.app.app_context():
        return webapp.battle_state(cid, bid)


# ------------------------------------------------------------------ catalog
def test_every_weapon_is_carriable_without_retyping_it():
    with webapp.app.app_context():
        names = {i["name"] for i in feawdb.list_items(con(), "weapon")}
    assert "Iron Sword" in names and "Nosferatu" in names


def test_a_new_weapon_becomes_an_item_on_the_next_open():
    cid = chapter()
    client.post(f"/chapter/{cid}/weapon",
                data={"w_name": "Rapier", "w_type": "sword", "w_mt": "5"})
    with webapp.app.app_context():
        feawdb.ensure_weapon_items(con())
        assert "Rapier" in {i["name"] for i in feawdb.list_items(con())}


def test_non_weapon_items_can_be_added_and_removed():
    cid = chapter()
    client.post(f"/chapter/{cid}/item",
                data={"i_name": "Vulnerary", "i_kind": "consumable",
                      "i_uses": "3", "i_heal": "10"})
    with webapp.app.app_context():
        items = {i["name"]: i for i in feawdb.list_items(con())}
    assert items["Vulnerary"]["heal"] == 10 and items["Vulnerary"]["uses"] == 3
    client.post(f"/chapter/{cid}/item/delete", data={"name": "Vulnerary"})
    with webapp.app.app_context():
        assert "Vulnerary" not in {i["name"] for i in feawdb.list_items(con())}


def test_config_keys_added_after_a_database_was_created_are_backfilled():
    """seed.sql only runs for a brand-new file, so it cannot be the only home."""
    import sqlite3
    from feaw.entities import DEFAULT_CONFIG
    path = os.path.join(_tmp, "oldcfg.db")
    c = sqlite3.connect(path)
    c.row_factory = sqlite3.Row
    c.execute("CREATE TABLE config (key TEXT PRIMARY KEY, value REAL, "
              "provenance TEXT, notes TEXT)")
    c.execute("INSERT INTO config VALUES ('double.spd_threshold', 5.0, "
              "'confirmed', '')")
    added = feawdb.ensure_config_defaults(c)
    assert "assume.inventory_slots" in added
    assert feawdb.load_config(c).f("assume.inventory_slots") == 5.0
    # Provisional entries have to reach the report you read before trusting it.
    prov = {r["key"] for r in feawdb.provisional_constants(c)}
    assert "assume.inventory_slots" in prov
    assert feawdb.ensure_config_defaults(c) == []      # idempotent
    c.close()


def test_the_library_knows_the_slot_count_without_a_database():
    from feaw.entities import Config
    assert Config().f("assume.inventory_slots") == 5.0


def test_a_mirrored_weapon_item_is_builtin_and_protected():
    with webapp.app.app_context():
        assert not feawdb.delete_item(con(), "Iron Sword")


# -------------------------------------------------------------------- packs
def test_a_pack_holds_the_configured_number_of_items():
    with webapp.app.app_context():
        c = con()
        slots = feawdb.inventory_slots(c)
        for i in range(slots):
            assert feawdb.give_item(c, "Packrat", "Iron Sword") is not None
        assert feawdb.give_item(c, "Packrat", "Iron Axe") is None
        assert len(feawdb.inventory(c, "Packrat")) == slots


def test_the_convoy_is_unbounded():
    """It is the overflow that makes a five-slot pack workable."""
    with webapp.app.app_context():
        c = con()
        for _ in range(feawdb.inventory_slots(c) + 4):
            assert feawdb.give_item(c, feawdb.CONVOY, "Iron Sword") is not None
        assert len(feawdb.inventory(c, feawdb.CONVOY)) > feawdb.inventory_slots(c)


def test_trading_moves_an_item_between_owners():
    with webapp.app.app_context():
        c = con()
        inv = feawdb.give_item(c, "Alice", "Steel Sword")
        assert feawdb.move_item(c, inv, "Bob")
        assert [i["item_name"] for i in feawdb.inventory(c, "Bob")] == ["Steel Sword"]
        assert feawdb.inventory(c, "Alice") == []


def test_trading_into_a_full_pack_fails_rather_than_dropping_the_item():
    """Losing a Killing Edge to a silent failure would go unnoticed for hours."""
    with webapp.app.app_context():
        c = con()
        for _ in range(feawdb.inventory_slots(c)):
            feawdb.give_item(c, "Full", "Iron Sword")
        inv = feawdb.give_item(c, "Giver", "Killing Edge")
        assert not feawdb.move_item(c, inv, "Full")
        assert [i["item_name"] for i in feawdb.inventory(c, "Giver")] == ["Killing Edge"]


def test_equipping_is_exclusive_and_weapons_only():
    with webapp.app.app_context():
        c = con()
        feawdb.add_item(c, "Elixir", kind="consumable", uses=3, heal=99)
        a = feawdb.give_item(c, "Equipper", "Iron Sword")
        b = feawdb.give_item(c, "Equipper", "Steel Sword")
        potion = feawdb.give_item(c, "Equipper", "Elixir")
        assert feawdb.equip_item(c, a)
        assert feawdb.equipped_weapon(c, "Equipper") == "Iron Sword"
        assert feawdb.equip_item(c, b)
        assert feawdb.equipped_weapon(c, "Equipper") == "Steel Sword"
        assert not feawdb.equip_item(c, potion)      # not a weapon
        equipped = [i for i in feawdb.inventory(c, "Equipper") if i["equipped"]]
        assert len(equipped) == 1


def test_spending_the_last_use_removes_the_item():
    with webapp.app.app_context():
        c = con()
        feawdb.add_item(c, "Concoction", kind="consumable", uses=2, heal=20)
        inv = feawdb.give_item(c, "Drinker", "Concoction")
        feawdb.consume_use(c, inv)
        assert feawdb.inventory(c, "Drinker")[0]["uses_left"] == 1
        feawdb.consume_use(c, inv)
        assert feawdb.inventory(c, "Drinker") == []


def test_an_equipped_item_overrides_the_map_editors_weapon():
    cid = chapter()
    paint(cid, 5, 5, "player:", **{**UNIT, "p_name": "Swapper",
                                   "p_weapon": "Bronze Sword"})
    with webapp.app.app_context():
        c = con()
        assert webapp.load_players(cid)[0].pair.lead.weapon.name == "Bronze Sword"
        inv = feawdb.give_item(c, "Swapper", "Killing Edge")
        feawdb.equip_item(c, inv)
        assert webapp.load_players(cid)[0].pair.lead.weapon.name == "Killing Edge"


# -------------------------------------------------------- pair and separate
def test_the_unit_that_moves_is_the_one_that_rides():
    """Chrom walks over to Frederick and climbs in: Frederick keeps the tile."""
    cid = chapter()
    paint(cid, 5, 5, "player:", **{**UNIT, "p_name": "Chrom"})
    paint(cid, 5, 6, "player:", **{**UNIT, "p_name": "Frederick",
                                   "p_class": "Great Knight", "p_str": "14",
                                   "p_def": "13"})
    paint(cid, 1, 1, "enemy:", **ENEMY)
    bid = start(cid)
    # Chrom is a Lord, and a Lord riding along grants Spd/Lck -- not Def.
    # Asserting Def here would pass only by accident of the class table.
    before = next(p for p in state(cid, bid).players
                  if p.name == "Frederick").pair.lead.spd
    client.post(f"/chapter/{cid}/play/pair",
                data={"bid": bid, "unit": "Chrom", "ally": "Frederick",
                      "level": "none"})
    st = state(cid, bid)
    assert [p.name for p in st.players] == ["Frederick"]
    assert st.players[0].pair.support.name == "Chrom"
    assert st.players[0].pos == (5, 6)               # the stayer keeps the tile
    assert st.players[0].pair.lead.spd == before + 3  # Lord gives +3 Spd
    # Only the mover spent its turn; the carrier can still act. Checked on the
    # stored rows, because a rider is off the board and so is not in
    # state.players at all -- which is the point of `riding`.
    with webapp.app.app_context():
        flags = {u["name"]: (u["moved"], u["riding"])
                 for u in feawdb.battle_units(con(), bid)
                 if u["side"] == "player"}
    assert flags["Chrom"] == (1, 1)              # spent, and carried
    assert flags["Frederick"] == (0, 0)          # still has its turn
    assert "Frederick" not in st.moved


def test_a_battle_pairing_survives_a_state_reload():
    """It is battle state, not setup -- it has to persist on its own."""
    cid = chapter()
    paint(cid, 5, 5, "player:", **{**UNIT, "p_name": "Chrom"})
    paint(cid, 5, 6, "player:", **{**UNIT, "p_name": "Sully"})
    paint(cid, 1, 1, "enemy:", **ENEMY)
    bid = start(cid)
    client.post(f"/chapter/{cid}/play/pair",
                data={"bid": bid, "unit": "Chrom", "ally": "Sully"})
    for _ in range(2):                                # reload twice
        st = state(cid, bid)
    assert [p.name for p in st.players] == ["Sully"]
    assert st.players[0].pair.support is not None
    assert st.players[0].pair.support.name == "Chrom"


def test_pairing_needs_them_adjacent():
    cid = chapter()
    paint(cid, 1, 1, "player:", **{**UNIT, "p_name": "Chrom"})
    paint(cid, 8, 6, "player:", **{**UNIT, "p_name": "Sully"})
    paint(cid, 1, 5, "enemy:", **ENEMY)
    bid = start(cid)
    body = client.post(f"/chapter/{cid}/play/pair",
                       data={"bid": bid, "unit": "Chrom", "ally": "Sully"}
                       ).get_data(as_text=True)
    assert "standing next to each other" in body
    assert len(state(cid, bid).players) == 2


def test_separating_puts_the_partner_back_on_the_board():
    cid = chapter()
    paint(cid, 5, 5, "player:", **{**UNIT, "p_name": "Chrom"})
    paint(cid, 5, 6, "player:", **{**UNIT, "p_name": "Sully"})
    paint(cid, 1, 1, "enemy:", **ENEMY)
    bid = start(cid)
    client.post(f"/chapter/{cid}/play/pair",
                data={"bid": bid, "unit": "Chrom", "ally": "Sully"})
    assert len(state(cid, bid).players) == 1
    client.post(f"/chapter/{cid}/play/separate",
                data={"bid": bid, "unit": "Sully"})
    st = state(cid, bid)
    assert sorted(p.name for p in st.players) == ["Chrom", "Sully"]
    assert all(p.pair.support is None for p in st.players)


def test_separating_strips_the_pair_up_bonus():
    """A second body costs the lead its stats -- that is the trade."""
    cid = chapter()
    paint(cid, 5, 5, "player:", **{**UNIT, "p_name": "Chrom"})
    paint(cid, 5, 6, "player:", **{**UNIT, "p_name": "Frederick",
                                   "p_class": "Great Knight", "p_str": "14",
                                   "p_def": "13"})
    paint(cid, 1, 1, "enemy:", **ENEMY)
    bid = start(cid)
    solo = next(p for p in state(cid, bid).players
                if p.name == "Frederick").pair.lead.spd
    client.post(f"/chapter/{cid}/play/pair",
                data={"bid": bid, "unit": "Chrom", "ally": "Frederick"})
    paired = state(cid, bid).players[0].pair.lead.spd
    client.post(f"/chapter/{cid}/play/separate",
                data={"bid": bid, "unit": "Frederick"})
    after = next(p for p in state(cid, bid).players if p.name == "Frederick")
    assert paired > solo
    assert after.pair.lead.spd == solo          # exactly back, no drift


def test_separating_with_nowhere_to_stand_is_refused():
    cid = chapter()
    paint(cid, 0, 0, "player:", **{**UNIT, "p_name": "Chrom"})
    paint(cid, 1, 0, "player:", **{**UNIT, "p_name": "Sully"})
    paint(cid, 5, 5, "enemy:", **ENEMY)
    paint(cid, 0, 1, "terrain:wall")
    bid = start(cid)
    client.post(f"/chapter/{cid}/play/pair",
                data={"bid": bid, "unit": "Sully", "ally": "Chrom"})
    # (0,0) corner: (1,0) and (0,1) are the only neighbours, both blocked.
    paint(cid, 1, 0, "terrain:wall")
    body = client.post(f"/chapter/{cid}/play/separate",
                       data={"bid": bid, "unit": "Chrom"}).get_data(as_text=True)
    assert "Nowhere to put them down" in body


# ------------------------------------------------- one action per unit
def test_pair_and_separate_cannot_walk_a_unit_across_the_board():
    """The reported abuse: pair, separate a tile over, pair again, forever."""
    cid = chapter()
    paint(cid, 5, 5, "player:", **{**UNIT, "p_name": "Chrom"})
    paint(cid, 5, 6, "player:", **{**UNIT, "p_name": "Robin"})
    paint(cid, 1, 1, "enemy:", **ENEMY)
    bid = start(cid)
    client.post(f"/chapter/{cid}/play/pair",
                data={"bid": bid, "unit": "Chrom", "ally": "Robin"})
    client.post(f"/chapter/{cid}/play/separate",
                data={"bid": bid, "unit": "Robin"})
    # Both have now acted; a second cycle must be refused outright.
    again = client.post(f"/chapter/{cid}/play/pair",
                        data={"bid": bid, "unit": "Chrom", "ally": "Robin"}
                        ).get_data(as_text=True)
    assert "has already acted" in again
    with webapp.app.app_context():
        verbs = [r["verb"] for r in feawdb.battle_log(con(), bid)]
    assert verbs.count("pair") == 1 and verbs.count("separate") == 1


def test_an_exhausted_unit_is_refused_every_action():
    cid = chapter()
    paint(cid, 5, 5, "player:", **{**UNIT, "p_name": "Chrom"})
    paint(cid, 5, 6, "player:", **{**UNIT, "p_name": "Robin"})
    paint(cid, 5, 4, "enemy:", **ENEMY)
    bid = start(cid)
    client.post(f"/chapter/{cid}/play/wait", data={"bid": bid, "unit": "Chrom"})
    for path, extra in [("attack", {"target": "Barb"}),
                        ("pair", {"ally": "Robin"}),
                        ("separate", {}),
                        ("wait", {})]:
        body = client.post(f"/chapter/{cid}/play/{path}",
                           data={"bid": bid, "unit": "Chrom", **extra}
                           ).get_data(as_text=True)
        assert "has already acted" in body, path


def test_the_panel_hides_actions_for_a_spent_unit():
    cid = chapter()
    paint(cid, 5, 5, "player:", **{**UNIT, "p_name": "Chrom"})
    paint(cid, 5, 4, "enemy:", **ENEMY)
    bid = start(cid)
    live = client.post(f"/chapter/{cid}/play/select",
                       data={"bid": bid, "unit": "Chrom"}).get_data(as_text=True)
    assert "Attack" in live and "Wait (end" in live
    client.post(f"/chapter/{cid}/play/wait", data={"bid": bid, "unit": "Chrom"})
    spent = client.post(f"/chapter/{cid}/play/select",
                        data={"bid": bid, "unit": "Chrom"}).get_data(as_text=True)
    assert "has already acted this turn" in spent
    assert "Wait (end" not in spent


def test_items_are_reachable_from_the_play_page():
    cid = chapter()
    paint(cid, 5, 5, "player:", **{**UNIT, "p_name": "Chrom"})
    paint(cid, 5, 4, "enemy:", **ENEMY)
    start(cid)
    page = client.get(f"/chapter/{cid}/play").get_data(as_text=True)
    assert 'id="dlg-packs"' in page and "/packs" in page


# ------------------------------------------------------- trading in battle
def test_trading_in_battle_needs_adjacency_but_the_convoy_does_not():
    cid = chapter()
    paint(cid, 1, 1, "player:", **{**UNIT, "p_name": "Chrom"})
    paint(cid, 8, 6, "player:", **{**UNIT, "p_name": "Sully"})
    paint(cid, 1, 5, "enemy:", **ENEMY)
    bid = start(cid)
    with webapp.app.app_context():
        inv = feawdb.give_item(con(), "Chrom", "Steel Sword")
    far = client.post(f"/chapter/{cid}/play/trade",
                      data={"bid": bid, "unit": "Chrom", "to": "Sully",
                            "inv_id": inv}).get_data(as_text=True)
    assert "standing next to you" in far
    depot = client.post(f"/chapter/{cid}/play/trade",
                        data={"bid": bid, "unit": "Chrom", "to": "",
                              "inv_id": inv}).get_data(as_text=True)
    assert "Traded to the convoy" in depot
    with webapp.app.app_context():
        # Membership of the specific row, not equality of the whole pack:
        # `Chrom` and the convoy are both shared across this module's tests,
        # which is exactly what a convoy is for.
        moved = con().execute("SELECT owner FROM inventories WHERE id = ?",
                              (inv,)).fetchone()
    assert moved["owner"] == feawdb.CONVOY


def test_using_a_vulnerary_heals_and_spends_the_turn():
    cid = chapter()
    paint(cid, 5, 5, "player:", **{**UNIT, "p_name": "Chrom", "p_hp": "30"})
    paint(cid, 5, 2, "enemy:", **ENEMY)
    bid = start(cid)
    with webapp.app.app_context():
        c = con()
        c.execute("UPDATE battle_units SET cur_hp = 10 WHERE battle_id = ? "
                  "AND name = 'Chrom'", (bid,))
        c.commit()
        feawdb.add_item(c, "Vulnerary", kind="consumable", uses=3, heal=10)
        inv = feawdb.give_item(c, "Chrom", "Vulnerary")
    client.post(f"/chapter/{cid}/play/use",
                data={"bid": bid, "unit": "Chrom", "inv_id": inv})
    st = state(cid, bid)
    assert st.players[0].pair.lead.hp == 20
    assert "Chrom" in st.moved
    with webapp.app.app_context():
        assert feawdb.inventory(con(), "Chrom")[0]["uses_left"] == 2


def test_healing_cannot_exceed_maximum_hp():
    cid = chapter()
    paint(cid, 5, 5, "player:", **{**UNIT, "p_name": "Chrom", "p_hp": "30"})
    paint(cid, 5, 2, "enemy:", **ENEMY)
    bid = start(cid)
    with webapp.app.app_context():
        c = con()
        c.execute("UPDATE battle_units SET cur_hp = 28 WHERE battle_id = ? "
                  "AND name = 'Chrom'", (bid,))
        c.commit()
        feawdb.add_item(c, "Elixir", kind="consumable", uses=3, heal=999)
        inv = feawdb.give_item(c, "Chrom", "Elixir")
    client.post(f"/chapter/{cid}/play/use",
                data={"bid": bid, "unit": "Chrom", "inv_id": inv})
    assert state(cid, bid).players[0].pair.lead.hp == 30


def test_the_packs_panel_lists_units_and_the_convoy():
    cid = chapter()
    paint(cid, 5, 5, "player:", **{**UNIT, "p_name": "Chrom"})
    with webapp.app.app_context():
        feawdb.give_item(con(), feawdb.CONVOY, "Iron Axe")
    body = client.get(f"/chapter/{cid}/packs").get_data(as_text=True)
    assert "Convoy" in body and "Chrom" in body and "Iron Axe" in body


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
