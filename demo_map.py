"""uv run python demo_map.py -- danger zones and safe-tile ranking on a small map."""
from feaw import pairup, threat
from feaw.entities import Combatant, Config, Pair, Weapon
from feaw.threat import DEFAULT_TERRAIN as T
from feaw.threat import EnemyOnMap, Grid

cfg = Config()
IRON_AXE = Weapon("Iron Axe", "axe", 9, 70, 0)
JAVELIN = Weapon("Javelin", "lance", 5, 65, 0, min_range=1, max_range=2)
BRONZE_SWORD = Weapon("Bronze Sword", "sword", 3, 90, 0)

# A 14x10 map: a river with one bridge, forest on the near bank.
grid = Grid.blank(14, 10)
for x in range(14):
    if x != 6:
        grid.tiles[(x, 5)] = T["water"]
for t in [(4, 7), (5, 7), (8, 7), (4, 8)]:
    grid.tiles[t] = T["forest"]
grid.tiles[(6, 7)] = T["fort"]

chrom = Combatant("Chrom", hp_max=20, hp=20, str_=7, skl=6, spd=7, lck=6,
                  def_=6, res=1, weapon=BRONZE_SWORD, ranks={"sword": "E"},
                  class_name="Lord")
frederick = Combatant("Frederick", hp_max=28, hp=28, str_=12, skl=11, spd=9,
                      lck=5, def_=13, res=3, class_name="Great Knight")

solo = Pair(chrom)
paired = Pair(pairup.apply_pair_up(chrom, frederick, "none"),
              support=frederick, level="none")


def barb(name, pos, mov=5, skills=frozenset(), weapon=IRON_AXE):
    c = Combatant(name, hp_max=25, hp=25, str_=9, skl=4, spd=5, lck=1,
                  def_=4, res=0, weapon=weapon, ranks={"axe": "A"},
                  skills=skills, class_name="Barbarian")
    return EnemyOnMap(Pair(c), pos=pos, mov=mov, label=name)


enemies = [
    barb("A", (5, 2)), barb("B", (7, 2)),
    barb("C", (6, 3), skills=frozenset({"Hawkeye", "Luna+"})),
    barb("D", (9, 3), weapon=JAVELIN),
    barb("E", (6, 4), mov=5, skills=frozenset({"Pass"})),
]

danger = threat.danger_map(enemies, grid)
print("Danger overlay (digit = enemies that can reach the tile, # impassable)\n")
labels = {e.pos: e.label for e in enemies}
labels[(6, 8)] = "@"
print(threat.format_danger(grid, danger, labels))
print("\n  @ = Chrom's current tile (6,8)   A-E = enemies\n")

HDR = f"  {'tile':>8} {'terrain':<9} {'foes':>4} {'survive':>8} {'exp HP':>7} {'worst':>6}"


def rows(assessments):
    for a in assessments:
        print(f"  {str(a.tile):>8} {a.terrain:<9} {a.attackers:>4} "
              f"{a.survival*100:>7.1f}% {a.expected_hp:>7.1f} {a.worst_hp:>6}")


print("Chrom moves 5 from (6,8). Best CONTESTED tiles -- i.e. if he must")
print("advance into the danger zone, where should he stand?\n")
print(HDR)
for label, unit in (("SOLO", solo), ("PAIRED w/ Frederick (no support)", paired)):
    print(f"\n  --- {label} ---")
    best = threat.safest_tiles(unit, (6, 8), mov=5, enemies=enemies, grid=grid,
                               cfg=cfg, trials=2000, seed=7, top=60)
    contested = [a for a in best if a.attackers > 0]
    rows(contested[:4])
    print("       ... worst reachable tiles ...")
    rows(contested[-3:])

print("\nWhat if we plug the bridge at (6,5)?\n")

plug = {(6, 5)}
south = [(x, y) for y in range(6, 10) for x in range(14)]


def threatened_south(foes, blocked=None):
    d = threat.danger_map(foes, grid, blocked=blocked)
    return sum(1 for t in south if t in d)


no_passer = [e for e in enemies if not e.pair.lead.has("Pass")]
print(f"  all enemies, bridge open  : {threatened_south(enemies)} tiles threatened")
print(f"  all enemies, bridge held  : {threatened_south(enemies, plug)} tiles")
print(f"  without E (the Pass unit) : {threatened_south(no_passer, plug)} tiles")
saved = threatened_south(enemies) - threatened_south(no_passer, plug)
print(f"\n  Holding the bridge is worth {saved} tiles of safety -- and one Pass")
print("  draw erases all of it. On a reset that puts Pass on a unit near the")
print("  bridge, a chokepoint plan is not a plan.")
