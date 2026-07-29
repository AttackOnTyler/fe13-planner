"""Playing a chapter, one turn at a time.

Every other module answers a question about a *frozen* position: given where
everyone stands, what reaches me, what are the odds. This one lets the
position change -- you move a unit, you attack, you end the turn, the enemy
phase actually rolls and HP actually comes off.

The distinction that matters, and the reason this is a separate module: the
map editor defines a chapter's *setup* (terrain, spawn points, rosters), and
that is authored once. A **battle** is one attempt at that setup, and it is
where the game state lives -- current HP, who has moved, what turn it is. A
chapter can have many battles; resetting is starting a new one, which is
exactly what soft-resetting is.

Nothing here touches SQLite. It takes the same UnitOnMap/EnemyOnMap objects
the rest of the library uses, mutates them, and returns a list of events the
caller can persist or render. `db.py` and `web/app.py` do the storing.

One deliberate limitation, stated because it is easy to miss: the enemy phase
resolved here is ONE roll of the dice, not the distribution. `ai.simulate_
enemy_phase` gives you the odds beforehand; this gives you what actually
happened. Both matter, and they will disagree -- that disagreement is the
whole point of recording attempts.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Set, Tuple

from . import ai, analysis, combat, threat
from .entities import Config, Pair
from .threat import Grid, Tile

PLAYER, ENEMY = "player", "enemy"


@dataclass
class Event:
    """One thing that happened, in the order it happened."""
    turn: int
    phase: str
    actor: str
    verb: str                    # move | attack | kill | wait | phase | fell
    detail: str = ""

    def line(self) -> str:
        return f"T{self.turn} {self.phase[:1].upper()} · {self.actor} {self.verb}" \
               + (f" — {self.detail}" if self.detail else "")


def occupied_tiles(units: Sequence, exclude: Optional[object] = None) -> Set[Tile]:
    return {u.pos for u in units if u is not exclude}


def legal_moves(unit, grid: Grid, allies: Sequence, enemies: Sequence,
                mov: int, movement_type: str = threat.FOOT) -> Dict[Tile, int]:
    """Tiles this unit may end its move on, and what each costs to reach.

    Enemies block outright unless the mover has Pass; allies can be moved
    through but not stopped on. That is Awakening's rule -- there is no zone
    of control, so it is a plain weighted flood fill with body-blocking.
    """
    blocked = set() if unit.pair.lead.has("Pass") else occupied_tiles(enemies)
    return threat.reachable(grid, unit.pos, mov, movement_type,
                            blocked=blocked,
                            occupied=occupied_tiles(allies, exclude=unit))


def attackable_from(tile: Tile, weapon, enemies: Sequence,
                    grid: Grid) -> List[int]:
    """Indices of enemies this unit could hit standing on `tile`."""
    reach = threat.attack_tiles(tile, weapon.min_range, weapon.max_range, grid)
    return [i for i, e in enumerate(enemies) if e.pos in reach]


def apply_terrain(pair: Pair, tile: Tile, grid: Grid) -> None:
    """Terrain Def/Avo follow the unit, so they must be re-applied on move."""
    terrain = grid.terrain(tile)
    pair.lead.terrain_def = terrain.def_bonus
    pair.lead.terrain_avo = terrain.avo_bonus


def move_unit(unit, tile: Tile, grid: Grid, turn: int) -> Event:
    was = unit.pos
    unit.pos = tile
    apply_terrain(unit.pair, tile, grid)
    return Event(turn, PLAYER, unit.name, "move",
                 f"{was[0]},{was[1]} → {tile[0]},{tile[1]}")


def adjacent(a: Tile, b: Tile) -> bool:
    return threat.manhattan(a, b) == 1


def free_tiles_around(tile: Tile, grid: Grid, taken: Set[Tile]) -> List[Tile]:
    """Where a separating partner can be put down."""
    return [t for t in threat.neighbours(tile)
            if grid.in_bounds(t) and t not in taken
            and grid.terrain(t).cost_for(threat.FOOT) < threat.IMPASSABLE]


def can_pair(lead, ally, grid: Grid) -> bool:
    return (lead is not ally and lead.pair.support is None
            and ally.pair.support is None and adjacent(lead.pos, ally.pos))


def pair_up(lead, ally, level: str, turn: int) -> Event:
    """Ally steps into `lead` and rides along. Returns the log event.

    The caller removes `ally` from the map: a pair is ONE body, which is the
    rule that makes pair-up both a defensive tool and a way to fit more units
    through a chokepoint.
    """
    from . import pairup
    boosted = pairup.apply_pair_up(lead.pair.lead, ally.pair.lead, level)
    lead.pair = Pair(boosted, support=ally.pair.lead, level=level)
    return Event(turn, PLAYER, lead.name, "pair", f"carrying {ally.name}")


def separate(lead, tile: Tile, turn: int):
    """Split a pair: the partner steps out onto `tile` as its own unit.

    Returns (partner_combatant, event). The lead loses the Pair Up bonuses,
    which is the cost -- separating to get a second body on the board can
    drop the lead below a breakpoint, and the readout will show it.
    """
    support = lead.pair.support
    if support is None:
        return None, None
    lead.pair = Pair(_strip_pair_bonus(lead, support))
    return support, Event(turn, PLAYER, lead.name, "separate",
                          f"{support.name} to {tile[0]},{tile[1]}")


def _strip_pair_bonus(lead, support):
    """Undo apply_pair_up by recomputing the lead from its base stats.

    Recomputed rather than subtracted: the threshold bonus depends on the
    support's stats, and re-deriving cannot drift the way an inverse would.
    """
    from . import pairup
    import copy
    bare = copy.deepcopy(lead.pair.lead)
    bonus = pairup.pair_up_bonus(
        {"str": support.str_, "mag": support.mag, "skl": support.skl,
         "spd": support.spd, "lck": support.lck, "def": support.def_,
         "res": support.res, "mov": 0}, support.class_name, lead.pair.level)
    bare.str_ -= bonus.get("str", 0)
    bare.mag -= bonus.get("mag", 0)
    bare.skl -= bonus.get("skl", 0)
    bare.spd -= bonus.get("spd", 0)
    bare.lck -= bonus.get("lck", 0)
    bare.def_ -= bonus.get("def", 0)
    bare.res -= bonus.get("res", 0)
    return bare


def resolve_attack(attacker, defender, cfg: Config, rng: random.Random,
                   turn: int, phase: str = PLAYER,
                   attack_range: int = 1) -> List[Event]:
    """One engagement, rolled for real. Mutates both sides' HP."""
    a_name = getattr(attacker, "name", None) or attacker.label
    d_name = getattr(defender, "name", None) or defender.label
    before_a = attacker.pair.lead.hp
    before_d = defender.pair.lead.hp

    combat.simulate_engagement(attacker.pair, defender.pair, cfg, rng,
                               attack_range)

    dealt = before_d - defender.pair.lead.hp
    taken = before_a - attacker.pair.lead.hp
    events = [Event(turn, phase, a_name, "attack",
                    f"{d_name} for {dealt}"
                    + (f", took {taken}" if taken else ""))]
    if not defender.pair.lead.alive:
        events.append(Event(turn, phase, d_name, "fell", f"to {a_name}"))
    if not attacker.pair.lead.alive:
        events.append(Event(turn, phase, a_name, "fell", f"to {d_name}"))
    return events


def play_enemy_phase(enemies: Sequence[threat.EnemyOnMap],
                     players: Sequence[ai.UnitOnMap], grid: Grid, cfg: Config,
                     policy: Optional[ai.AIPolicy] = None,
                     seed: Optional[int] = None,
                     turn: int = 1) -> List[Event]:
    """Resolve the enemy phase for real: plan, move, swing, apply damage.

    Uses the same `ai.plan_enemy_phase` the forecast does, so what you are
    shown beforehand and what happens are produced by one code path. If they
    disagree it is the dice, not two different models.
    """
    policy = policy or ai.AIPolicy()
    rng = random.Random(seed)
    events: List[Event] = [Event(turn, ENEMY, "", "phase", "enemy phase begins")]

    for p in players:
        if p.pair.lead.alive:
            apply_terrain(p.pair, p.pos, grid)

    for a in ai.plan_enemy_phase(enemies, players, grid, cfg, policy):
        foe = enemies[a.enemy_index]
        if not foe.pair.lead.alive:
            continue
        if a.from_tile != foe.pos:
            events.append(Event(turn, ENEMY, foe.label, "move",
                                f"{foe.pos[0]},{foe.pos[1]} → "
                                f"{a.from_tile[0]},{a.from_tile[1]}"))
            foe.pos = a.from_tile
            apply_terrain(foe.pair, foe.pos, grid)
        if not a.attacks:
            events.append(Event(turn, ENEMY, foe.label, "wait"))
            continue
        target = players[a.target_index]
        if not target.pair.lead.alive:
            continue
        events += resolve_attack(foe, target, cfg, rng, turn, ENEMY,
                                 a.attack_range)
    return events


@dataclass
class BattleState:
    """Enough of a battle to reason about it without a database."""
    turn: int = 1
    phase: str = PLAYER
    players: List = field(default_factory=list)
    enemies: List = field(default_factory=list)
    moved: Set[str] = field(default_factory=set)

    def living_players(self) -> List:
        return [p for p in self.players if p.pair.lead.alive]

    def living_enemies(self) -> List:
        return [e for e in self.enemies if e.pair.lead.alive]

    def unmoved(self) -> List:
        return [p for p in self.living_players() if p.name not in self.moved]

    def outcome(self) -> Optional[str]:
        """cleared / lost / None -- rout only; other objectives are yours."""
        if not self.living_players():
            return "lost"
        if not self.living_enemies():
            return "cleared"
        return None


def forecast_phase(state: BattleState, grid: Grid, cfg: Config,
                   policy: Optional[ai.AIPolicy] = None, trials: int = 600,
                   seed: int = 1) -> Dict[str, ai.PhaseOutcome]:
    """What the enemy phase would do to the CURRENT position, if it ran now.

    This is the number worth watching while you move: it changes after every
    step, and the point of a player phase is to end it with everyone's
    survival acceptable.
    """
    living = state.living_players()
    if not living or not state.living_enemies():
        return {}
    return ai.simulate_enemy_phase(state.living_enemies(), living, grid, cfg,
                                   policy, trials=trials, seed=seed)
