"""uv run python web/seed_demo.py -- fills fe13.db with a demo chapter to open.

Not real Chapter 2 data. A sketch, so the editor opens onto something you can
click rather than an empty grid.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from feaw import db  # noqa: E402
from feaw.threat import DEFAULT_TERRAIN, IMPASSABLE  # noqa: E402

DB = os.environ.get("FE13_DB", os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "fe13.db"))
con = db.init_db(DB, seed=not os.path.exists(DB))

con.execute("DELETE FROM chapters WHERE number = 'DEMO'")
cur = con.execute(
    "INSERT INTO chapters (number,name,kind,deploy_slots,width,height,objective) "
    "VALUES ('DEMO','River Crossing','main',6,14,10,'rout')")
cid = cur.lastrowid


def tile(x, y, name):
    t = DEFAULT_TERRAIN[name]
    con.execute(
        "INSERT INTO map_tiles (chapter_id,x,y,terrain,def_bonus,avo_bonus,"
        "heal_pct,move_cost_foot,move_cost_mounted,move_cost_armored,impassable)"
        " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (cid, x, y, name, t.def_bonus, t.avo_bonus, t.heal_pct,
         t.cost_for("foot"), t.cost_for("mounted"), t.cost_for("armored"),
         int(t.cost_for("foot") >= IMPASSABLE)))


for x in range(14):
    if x != 6:
        tile(x, 5, "water")
for pos in [(4, 7), (5, 7), (8, 7), (4, 8)]:
    tile(*pos, "forest")
tile(6, 7, "fort")
tile(2, 2, "mountain")
tile(11, 3, "mountain")

con.execute("INSERT INTO map_objects (chapter_id,kind,x,y,reward,"
            "turns_until_lost,requires,blocks_movement) VALUES "
            "(?,'village',1,1,'Seed of Trust',5,'',0)", (cid,))
con.execute("INSERT INTO map_objects (chapter_id,kind,x,y,reward,requires,"
            "blocks_movement) VALUES (?,'chest',12,1,'Master Seal','lockpick',0)",
            (cid,))
con.execute("INSERT INTO map_objects (chapter_id,kind,x,y,requires,"
            "blocks_movement) VALUES (?,'door',9,2,'door key',1)", (cid,))

axe = con.execute("SELECT id FROM weapons WHERE name='Iron Axe'").fetchone()[0]
jav = con.execute("SELECT id FROM weapons WHERE name='Javelin'").fetchone()[0]

for label, x, y, wid, skills in [
        ("A", 5, 2, axe, ["Hawkeye", "Pass"]),
        ("B", 7, 2, axe, []),
        ("C", 6, 3, axe, ["Counter", "Luna+"]),
        ("D", 9, 3, jav, ["Aegis+", "Vantage+"]),
        ("E", 3, 3, axe, ["Pavise+", "Hawkeye"])]:
    con.execute(
        "INSERT INTO enemies (chapter_id,label,class_name,level,hp,str,mag,skl,"
        "spd,lck,def,res,weapon_id,x,y,mov,movement_type,ai,skills) "
        "VALUES (?,?,'Barbarian',3,25,13,0,6,6,1,5,0,?,?,?,5,'foot','aggressive',?)",
        (cid, label, wid, x, y, json.dumps(skills)))

for name, cls, x, y, hp, st, sk, sp, lk, df, rs, wep in [
        ("Chrom", "Lord", 6, 6, 20, 7, 6, 7, 6, 6, 1, "Bronze Sword"),
        ("Lissa", "Cleric", 6, 8, 18, 1, 3, 6, 7, 3, 4, ""),
        ("Frederick", "Great Knight", 5, 6, 30, 14, 11, 9, 5, 13, 3, "Iron Lance"),
        ("Sully", "Cavalier", 7, 6, 21, 8, 8, 10, 4, 7, 1, "Iron Sword")]:
    con.execute(
        "INSERT INTO chapter_players (chapter_id,name,class_name,level,hp,str,"
        "mag,skl,spd,lck,def,res,weapon_name,mov,movement_type,x,y,skills) "
        "VALUES (?,?,?,1,?,?,0,?,?,?,?,?,?,?,'foot',?,?,'[]')",
        (cid, name, cls, hp, st, sk, sp, lk, df, rs, wep,
         7 if cls in ("Cavalier", "Great Knight") else 5, x, y))

con.commit()
print(f"seeded chapter {cid} (DEMO / River Crossing) into {DB}")
print("run:  uv run python web/app.py   then open http://127.0.0.1:5000")
