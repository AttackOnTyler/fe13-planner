"""Movement, threat ranges, and the danger map.

This is the layer that turns "here are two units" into "here is where I can
stand". The core question a Lunatic+ player asks every single turn is: for
each tile I could move to, which enemies reach me, and what is my chance of
being alive at the end of the enemy phase?

`safest_tiles` answers exactly that.

Terrain move costs are per-tile data (map_tiles.move_cost), because they vary
by chapter and by movement class. DEFAULT_TERRAIN below is a convenience for
sketching maps, not a claim about the game's tables -- override it with real
per-map data before trusting a result.
"""
from __future__ import annotations

import heapq
import random
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple

from . import analysis
from . import combat
from .entities import Config, Pair

Tile = Tuple[int, int]
FOOT, MOUNTED, FLYING, ARMORED = "foot", "mounted", "flying", "armored"
IMPASSABLE = 99


@dataclass(frozen=True)
class Terrain:
    name: str
    costs: Dict[str, int] = field(default_factory=dict)   # movement type -> cost
    def_bonus: int = 0
    avo_bonus: int = 0
    heal_pct: int = 0          # fort/gate regen at the start of your turn
    hazard_damage: int = 0     # vanilla FE13 has none; DLC/hacks may

    def cost_for(self, movement_type: str) -> int:
        if movement_type == FLYING:
            return 1              # fliers ignore terrain entirely
        return self.costs.get(movement_type, self.costs.get(FOOT, 1))


# Sketching defaults. PROVISIONAL -- replace with per-chapter map_tiles rows.
DEFAULT_TERRAIN = {
    "plain":    Terrain("plain", {FOOT: 1, MOUNTED: 1, ARMORED: 1}),
    "road":     Terrain("road", {FOOT: 1, MOUNTED: 1, ARMORED: 1}),
    "forest":   Terrain("forest", {FOOT: 2, MOUNTED: 3, ARMORED: 2},
                        def_bonus=1, avo_bonus=20),
    "thicket":  Terrain("thicket", {FOOT: 2, MOUNTED: 3, ARMORED: 2},
                        def_bonus=1, avo_bonus=30),
    "mountain": Terrain("mountain", {FOOT: 4, MOUNTED: IMPASSABLE,
                                     ARMORED: IMPASSABLE},
                        def_bonus=2, avo_bonus=30),
    "fort":     Terrain("fort", {FOOT: 2, MOUNTED: 2, ARMORED: 2},
                        def_bonus=2, avo_bonus=20, heal_pct=20),
    "pillar":   Terrain("pillar", {FOOT: 1, MOUNTED: 1, ARMORED: 1},
                        def_bonus=1, avo_bonus=20),
    "wall":     Terrain("wall", {FOOT: IMPASSABLE, MOUNTED: IMPASSABLE,
                                 ARMORED: IMPASSABLE}),
    "water":    Terrain("water", {FOOT: IMPASSABLE, MOUNTED: IMPASSABLE,
                                  ARMORED: IMPASSABLE}),
}


OBJECT_KINDS = ("village", "chest", "door", "destructible", "seize",
                "escape", "shop", "armory", "boss_throne")


@dataclass
class MapObject:
    """Interactive map feature: village, chest, door, breakable wall, objective.

    Villages and chests are the reason "rush the objective" and "clear the
    map" are different routes, so they belong in the plan, not just the lore.
    `turns_until_lost` models raiders burning a village -- if it is set, the
    village is gone after that many player phases.
    """
    kind: str
    pos: Tile
    label: str = ""
    reward: str = ""              # item/gold granted on visit or open
    turns_until_lost: Optional[int] = None
    requires: str = ""            # "door key", "lockpick", "thief", ""
    opened: bool = False
    blocks_movement: bool = False   # doors and breakable walls do


@dataclass
class Grid:
    width: int
    height: int
    tiles: Dict[Tile, Terrain] = field(default_factory=dict)
    objects: Dict[Tile, MapObject] = field(default_factory=dict)

    def obstructions(self) -> Set[Tile]:
        """Closed doors and intact walls, which block movement until opened."""
        return {t for t, o in self.objects.items()
                if o.blocks_movement and not o.opened}

    def objects_of(self, kind: str) -> List["MapObject"]:
        return [o for o in self.objects.values() if o.kind == kind]

    def terrain(self, t: Tile) -> Terrain:
        return self.tiles.get(t, DEFAULT_TERRAIN["plain"])

    def in_bounds(self, t: Tile) -> bool:
        return 0 <= t[0] < self.width and 0 <= t[1] < self.height

    @classmethod
    def blank(cls, width: int, height: int) -> "Grid":
        return cls(width, height, {})


def neighbours(t: Tile) -> Iterable[Tile]:
    x, y = t
    yield x + 1, y
    yield x - 1, y
    yield x, y + 1
    yield x, y - 1


def manhattan(a: Tile, b: Tile) -> int:
    return abs(a[0] - b[0]) + abs(a[1] - b[1])


# --------------------------------------------------------------- reachability
def reachable(grid: Grid, start: Tile, mov: int, movement_type: str = FOOT,
              blocked: Optional[Set[Tile]] = None,
              occupied: Optional[Set[Tile]] = None) -> Dict[Tile, int]:
    """Tiles reachable within `mov`, mapped to the cost of getting there.

    `blocked`  tiles that cannot be entered OR crossed (enemy units, unless
               the mover has Pass).
    `occupied` tiles that can be crossed but not stopped on (allied units).

    Awakening has no zone of control, so movement is a plain weighted flood
    fill; only body-blocking constrains it.
    """
    # Closed doors and intact breakable walls always block, on top of any
    # units the caller passed in.
    blocked = (blocked or set()) | grid.obstructions()
    occupied = occupied or set()
    dist: Dict[Tile, int] = {start: 0}
    queue: List[Tuple[int, Tile]] = [(0, start)]
    while queue:
        cost, here = heapq.heappop(queue)
        if cost > dist.get(here, IMPASSABLE):
            continue
        for nxt in neighbours(here):
            if not grid.in_bounds(nxt) or nxt in blocked:
                continue
            step = grid.terrain(nxt).cost_for(movement_type)
            if step >= IMPASSABLE:
                continue
            new = cost + step
            if new <= mov and new < dist.get(nxt, IMPASSABLE):
                dist[nxt] = new
                heapq.heappush(queue, (new, nxt))
    # Tiles held by allies can be moved through but not stopped on.
    return {t: c for t, c in dist.items() if t == start or t not in occupied}


def attack_tiles(origin: Tile, min_range: int, max_range: int,
                 grid: Grid) -> Set[Tile]:
    out = set()
    for dx in range(-max_range, max_range + 1):
        for dy in range(-max_range, max_range + 1):
            d = abs(dx) + abs(dy)
            if min_range <= d <= max_range:
                t = (origin[0] + dx, origin[1] + dy)
                if grid.in_bounds(t):
                    out.add(t)
    return out


# ------------------------------------------------------------------- threats
@dataclass
class EnemyOnMap:
    pair: Pair
    pos: Tile
    mov: int = 5
    movement_type: str = FOOT
    ai: str = "aggressive"      # aggressive | stationary | guard | trigger
    label: str = ""

    @property
    def moves(self) -> bool:
        return self.ai == "aggressive"

    @property
    def has_pass(self) -> bool:
        return self.pair.lead.has("Pass")


def threat_range(enemy: EnemyOnMap, grid: Grid,
                 blocked: Optional[Set[Tile]] = None) -> Set[Tile]:
    """Every tile this enemy could attack on the coming enemy phase.

    Pass matters here and nowhere else: it lets an enemy walk through your
    wall of units, which usually means a chokepoint plan is not a plan.
    """
    w = enemy.pair.lead.weapon
    if w.wtype in ("none", "stave"):
        return set()
    blockers = set() if enemy.has_pass else (blocked or set())
    if enemy.moves:
        stands = reachable(grid, enemy.pos, enemy.mov, enemy.movement_type,
                           blocked=blockers)
    else:
        stands = {enemy.pos: 0}
    out: Set[Tile] = set()
    for tile in stands:
        out |= attack_tiles(tile, w.min_range, w.max_range, grid)
    return out


def danger_map(enemies: Sequence[EnemyOnMap], grid: Grid,
               blocked: Optional[Set[Tile]] = None) -> Dict[Tile, List[int]]:
    """Tile -> indices of the enemies that can attack it."""
    out: Dict[Tile, List[int]] = {}
    for i, e in enumerate(enemies):
        for t in threat_range(e, grid, blocked):
            out.setdefault(t, []).append(i)
    return out


def attackers_of(tile: Tile, enemies: Sequence[EnemyOnMap], grid: Grid,
                 blocked: Optional[Set[Tile]] = None) -> List[EnemyOnMap]:
    return [e for e in enemies if tile in threat_range(e, grid, blocked)]


def attack_range_used(enemy: EnemyOnMap, tile: Tile, grid: Grid,
                      blocked: Optional[Set[Tile]] = None) -> int:
    """Closest range band this enemy can engage `tile` from.

    Enemies prefer to strike where they can; a Javelin user standing at
    range 2 denies your counter, which changes the survival maths.
    """
    w = enemy.pair.lead.weapon
    blockers = set() if enemy.has_pass else (blocked or set())
    stands = (reachable(grid, enemy.pos, enemy.mov, enemy.movement_type,
                        blocked=blockers) if enemy.moves else {enemy.pos: 0})
    options = [manhattan(s, tile) for s in stands
               if w.min_range <= manhattan(s, tile) <= w.max_range]
    return min(options) if options else 0


# ------------------------------------------------------------------ planning
@dataclass
class TileAssessment:
    tile: Tile
    move_cost: int
    attackers: int
    survival: float
    expected_hp: float
    worst_hp: int
    terrain: str


def assess_tile(unit: Pair, tile: Tile, enemies: Sequence[EnemyOnMap],
                grid: Grid, cfg: Config, trials: int = 2000,
                seed: Optional[int] = None,
                blocked: Optional[Set[Tile]] = None) -> TileAssessment:
    """Run the enemy phase against a unit standing on one tile."""
    terrain = grid.terrain(tile)
    foes = attackers_of(tile, enemies, grid, blocked)
    ranges = [attack_range_used(e, tile, grid, blocked) for e in foes]

    staged = analysis.clone(unit)
    staged.lead.terrain_def = terrain.def_bonus
    staged.lead.terrain_avo = terrain.avo_bonus

    if not foes:
        return TileAssessment(tile, 0, 0, 1.0, float(staged.lead.hp),
                              staged.lead.hp, terrain.name)

    rng = random.Random(seed)
    survived = 0
    hps: List[int] = []
    for _ in range(trials):
        me = analysis.clone(staged)
        for foe, rg in zip(foes, ranges):
            if not me.lead.alive:
                break
            combat.simulate_engagement(analysis.clone(foe.pair), me, cfg, rng, rg)
        survived += me.lead.alive
        hps.append(me.lead.hp)
    return TileAssessment(
        tile=tile, move_cost=0, attackers=len(foes),
        survival=survived / trials,
        expected_hp=sum(hps) / len(hps),
        worst_hp=min(hps),
        terrain=terrain.name,
    )


def safest_tiles(unit: Pair, start: Tile, mov: int, enemies: Sequence[EnemyOnMap],
                 grid: Grid, cfg: Config, movement_type: str = FOOT,
                 trials: int = 1500, seed: Optional[int] = None,
                 blocked: Optional[Set[Tile]] = None,
                 occupied: Optional[Set[Tile]] = None,
                 top: int = 10) -> List[TileAssessment]:
    """Rank every tile this unit can reach by end-of-enemy-phase survival.

    Ties on survival break toward higher expected HP, then toward the tile
    fewer enemies can reach -- a 100% tile that eats chip damage is still
    worse than a 100% tile nobody can touch.
    """
    options = reachable(grid, start, mov, movement_type,
                        blocked=blocked, occupied=occupied)
    out = []
    for tile, cost in options.items():
        a = assess_tile(unit, tile, enemies, grid, cfg, trials, seed, blocked)
        a.move_cost = cost
        out.append(a)
    out.sort(key=lambda a: (-a.survival, -a.expected_hp, a.attackers, a.move_cost))
    return out[:top]


def format_danger(grid: Grid, danger: Dict[Tile, List[int]],
                  units: Optional[Dict[Tile, str]] = None) -> str:
    """ASCII danger overlay: digit = how many enemies reach that tile."""
    units = units or {}
    rows = []
    for y in range(grid.height):
        row = []
        for x in range(grid.width):
            t = (x, y)
            if t in units:
                row.append(units[t][0])
            elif grid.terrain(t).cost_for(FOOT) >= IMPASSABLE:
                row.append("#")
            else:
                n = len(danger.get(t, ()))
                row.append("." if n == 0 else (str(n) if n < 10 else "*"))
        rows.append("".join(row))
    return "\n".join(rows)
