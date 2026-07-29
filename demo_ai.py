"""uv run python demo_ai.py -- AI targeting vs the naive 'everyone in range' model."""
from feaw import ai, threat
from feaw.entities import Combatant, Config, Pair, Weapon
from feaw.threat import DEFAULT_TERRAIN as T
from feaw.threat import EnemyOnMap, Grid, MapObject

cfg = Config()
IRON_AXE = Weapon("Iron Axe", "axe", 9, 70, 0)
JAVELIN = Weapon("Javelin", "lance", 5, 65, 0, min_range=1, max_range=2)

grid = Grid.blank(12, 9)
grid.tiles[(4, 6)] = T["forest"]
grid.tiles[(6, 6)] = T["fort"]
grid.objects[(1, 1)] = MapObject("village", (1, 1), reward="Seed of Trust",
                                 turns_until_lost=5)
grid.objects[(10, 1)] = MapObject("chest", (10, 1), reward="Master Seal",
                                  requires="lockpick")
grid.objects[(5, 3)] = MapObject("door", (5, 3), requires="door key",
                                 blocks_movement=True)


def foe(name, pos, mov=4, skills=frozenset(), weapon=IRON_AXE, **kw):
    c = Combatant(name, hp_max=25, hp=25, str_=13, skl=6, spd=6, lck=1,
                  def_=5, res=0, weapon=weapon, skills=skills,
                  class_name="Barbarian", **kw)
    return EnemyOnMap(Pair(c), pos=pos, mov=mov, label=name)


def hero(name, pos, **kw):
    base = dict(hp_max=24, hp=24, str_=9, skl=8, spd=9, lck=6, def_=8, res=2,
                weapon=Weapon("Iron Sword", "sword", 5, 90, 0))
    base.update(kw)
    return ai.UnitOnMap(Pair(Combatant(name, **base)), pos=pos)


enemies = [foe("A", (4, 4)), foe("B", (6, 4)), foe("C", (5, 5)),
           foe("D", (8, 5), weapon=JAVELIN), foe("E", (2, 5))]
players = [
    hero("Chrom", (5, 6)),
    hero("Lissa", (6, 7), hp=18, hp_max=18, def_=3,
         weapon=Weapon("Heal", "stave")),
    hero("Frederick", (4, 6), hp=30, hp_max=30, def_=13),
]

print("=== Who does the AI actually attack? ===\n")
plan = ai.plan_enemy_phase(enemies, players, grid, cfg)
for a in plan:
    e = enemies[a.enemy_index]
    if a.attacks:
        t = players[a.target_index].name
        print(f"  {e.label} -> {t:10s} from {str(a.from_tile):8s} "
              f"range {a.attack_range}  ~{a.predicted_damage} dmg"
              f"{'  KILL' if a.predicted_kill else ''}")
    else:
        print(f"  {e.label} -> (no attack)")

print("\n=== Naive model vs AI model ===\n")
print(f"  {'unit':<12} {'naive foes':>10} {'AI foes':>8} {'AI survival':>12}")
out = ai.simulate_enemy_phase(enemies, players, grid, cfg, trials=4000, seed=1)
for p in players:
    naive = len(threat.attackers_of(p.pos, enemies, grid))
    o = out[p.name]
    print(f"  {p.name:<12} {naive:>10} {o.attackers:>8} {o.survival*100:>11.1f}%")
print("\n  The naive model assumes every enemy in range attacks every unit it")
print("  can reach. The AI model assigns each enemy one target -- so the")
print("  totals differ per unit, in both directions.")

print("\n=== Switch sensitivity: does the answer depend on a disputed rule? ===\n")
variants = {
    "defaults": ai.AIPolicy(),
    "counter-averse": ai.AIPolicy(avoid_counters=True),
    "absolute damage": ai.AIPolicy(damage_metric="absolute"),
    "scouts with Luna+": ai.AIPolicy(kill_check_ignores_luna_plus=False),
    "reads pair-up": ai.AIPolicy(reads_pair_up_partner=True),
}
for label, pol in variants.items():
    p = ai.plan_enemy_phase(enemies, players, grid, cfg, pol)
    picks = [players[a.target_index].name[:4] if a.attacks else "--" for a in p]
    print(f"  {label:<20} {' '.join(f'{x:<5}' for x in picks)}")
print("\n  Where rows agree, the plan is robust to our uncertainty about the")
print("  AI. Where they diverge, that turn needs logging before you trust it.")

print("\n=== Map objects on this chapter ===\n")
for kind in ("village", "chest", "door"):
    for o in grid.objects_of(kind):
        extra = (f", lost after {o.turns_until_lost} turns"
                 if o.turns_until_lost else "")
        gate = f", needs {o.requires}" if o.requires else ""
        print(f"  {o.kind:<12} {str(o.pos):<8} {o.reward or '-':<16}{gate}{extra}")
print(f"\n  blocking obstructions: {sorted(grid.obstructions())}")
