"""uv run python demo.py -- builds the DB and runs Lunatic+ style scenarios."""
import itertools
import os
import random

from feaw import analysis, db, exp
from feaw.entities import Combatant, Pair

# A scratch database, deliberately NOT the workbench's `fe13.db`. This script
# rebuilds from empty every run, and pointing that at the live file destroys a
# chapter you spent fifteen minutes entering. Override with FE13_DEMO_DB.
DB = os.environ.get("FE13_DEMO_DB", "demo-scratch.db")
if os.path.exists(DB):
    os.remove(DB)
con = db.init_db(DB)
cfg = db.load_config(con)

bronze_sword = db.load_weapon(con, "Bronze Sword")
iron_axe = db.load_weapon(con, "Iron Axe")

chrom = Combatant("Chrom", hp_max=20, hp=20, str_=7, skl=6, spd=7, lck=6,
                  def_=6, res=1, weapon=bronze_sword, ranks={"sword": "E"},
                  level=1, internal_level=1)
lissa = Combatant("Lissa", hp_max=18, hp=18, str_=1, mag=4, skl=3, spd=6,
                  lck=7, def_=3, res=4)
solo = Pair(chrom)
paired = Pair(chrom, support=lissa, level="C")


def barb(skills=frozenset()):
    return Pair(Combatant("Barbarian", hp_max=25, hp=25, str_=9, skl=4, spd=5,
                          lck=1, def_=4, res=0, weapon=iron_axe,
                          ranks={"axe": "A"}, skills=skills, level=3,
                          class_name="Barbarian"))


def show(title, atk, dfn):
    f = analysis.forecast(atk, dfn, cfg)
    o = analysis.montecarlo(atk, dfn, cfg, trials=20000, seed=1)
    print(f"\n=== {title} ===")
    print(f"  {f.atk_name} -> {f.dfn_name}: {f.damage_per_hit} dmg, "
          f"{f.displayed_hit} shown ({f.true_hit*100:.1f}% true), "
          f"{f.displayed_crit} crit"
          f"{', DOUBLES' if f.attacker_doubles else ''}")
    if f.defender_counters:
        print(f"  counter: {f.counter_damage} dmg, {f.counter_displayed_hit} shown "
              f"({f.counter_true_hit*100:.1f}% true), {f.counter_displayed_crit} crit"
              f"{', DOUBLES' if f.defender_doubles else ''}")
    print(f"  support rank {f.support_rank}, dual strike {f.dual_strike_rate}%, "
          f"dual guard {f.dual_guard_rate}%")
    print(f"  -> kill {o.p_defender_dies*100:5.1f}%   death {o.p_attacker_dies*100:5.1f}%"
          f"   HP mean {o.attacker_hp_mean:.1f}, p5 {o.attacker_hp_p5}, "
          f"worst {o.attacker_hp_min}")


show("Chrom alone attacks a Barbarian", solo, barb())
show("Chrom paired with Lissa (C support)", paired, barb())

print("\n=== The same attack against every Lunatic+ skill pair ===")
pool = db.lunatic_plus_pool(con)
rows = []
for combo in itertools.combinations(sorted(pool), 2):
    o = analysis.montecarlo(paired, barb(frozenset(combo)), cfg,
                            trials=4000, seed=1)
    rows.append((o.p_attacker_dies, o.p_defender_dies, combo))
rows.sort(reverse=True)
print("  worst draws for Chrom:")
for death, kill, combo in rows[:5]:
    print(f"    {'+'.join(combo):22s} death {death*100:5.1f}%  kill {kill*100:5.1f}%")
print("  safest draws:")
for death, kill, combo in rows[-3:]:
    print(f"    {'+'.join(combo):22s} death {death*100:5.1f}%  kill {kill*100:5.1f}%")

print("\n=== Enemy phase: Chrom left in range of 3 Barbarians ===")
for label, skills in [("no skills", frozenset()),
                      ("Hawkeye+Luna+", frozenset({"Hawkeye", "Luna+"})),
                      ("Vantage+ +Counter", frozenset({"Vantage+", "Counter"}))]:
    for who, unit in (("solo ", solo), ("paired", paired)):
        p = analysis.survive_enemy_phase(unit, [barb(skills)] * 3, cfg,
                                         trials=8000, seed=2)
        print(f"  {label:18s} {who}  survival {p*100:5.1f}%")

print("\n=== Soft reset: each enemy draws two skills ===")
for attempt in range(3):
    rolls = db.roll_enemy_skills(con, [1, 2, 3, 4], seed=attempt)
    print(f"  reset {attempt}: " +
          " | ".join(f"e{k}={'+'.join(v)}" for k, v in rolls.items()))

print("\n=== EXP: Chrom (internal Lv1) kills that Lv3 Barbarian ===")
a = exp.award_exp(lead_internal_level=1, support_internal_level=1,
                  enemy_level=3, enemy_promoted=False, enemy_class="Barbarian",
                  lead_dealt_damage=True, support_dealt_damage=True,
                  killed=True, killer="lead", times_attacked=1)
print(f"  lead {a.lead} exp, support {a.support} exp")
a4 = exp.award_exp(lead_internal_level=1, support_internal_level=1,
                   enemy_level=3, enemy_promoted=False, enemy_class="Barbarian",
                   lead_dealt_damage=True, support_dealt_damage=False,
                   killed=False, times_attacked=5)
print(f"  chipping the same enemy a 5th time: {a4.lead} exp (Lunatic penalty)")

print("\n=== Constants still marked provisional ===")
prov = db.provisional_constants(con)
for r in prov:
    print(f"  {r['key']:32s} {r['value']:>5}   {r['notes'] or ''}")
print(f"  ({len(prov)} remaining -- both are our modelling choices, not game data)")
