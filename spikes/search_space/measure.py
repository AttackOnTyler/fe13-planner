"""Throwaway: how large is the whole-turn search space, and what prunes it?

Answers issue #5. **This is a spike.** It is measured, not designed; nothing
here is meant to survive into prototype 3. It imports `fe2` because fe2 already
owns the only sourced movement and forecast maths in the repo, and measuring
against a reimplementation would measure the reimplementation.

## What is sourced and what is invented

SOURCED, via fe2 and data/:
  - the movement flood fill and action legality  (fe2.rules)
  - the forecast maths                            (fe2.forecast)
  - weapon lines, reach bands                     (data/weapons.json)
  - character mov and starting equipment          (data/roster.json)
  - the Premonition chapter, tile for tile        (chapters/*.json)

INVENTED, and marked at every use as MODELLING CHOICE:
  - the synthetic mid-game map: its size, its wall and forest layout, and the
    movement costs of forest/fort/mountain. Awakening's real terrain cost table
    is not in this repo. The synthetic map exists because Premonition has two
    deploy slots and one enemy, which cannot show a mid-game branching factor.
  - mid-game stat lines: roster base stats plus a flat per-level bump, so the
    forecasts are of plausible magnitude. Search-space SIZE does not depend on
    them; only the "cannot dent" prune and the forecast timings do.
  - the enemy roster of the synthetic map.

Run:  .venv/Scripts/python.exe spikes/search_space/measure.py
"""
from __future__ import annotations

import copy
import json
import os
import random
import sys
import time
from dataclasses import replace
from typing import Any, Dict, List, Sequence, Set, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from fe2 import chapter as chapter_mod                      # noqa: E402
from fe2 import forecast as F                               # noqa: E402
from fe2 import log as log_mod                              # noqa: E402
from fe2 import actions as A                                # noqa: E402
from fe2.armoury import load_armoury                        # noqa: E402
from fe2.rules import IMPASSABLE, Rules, manhattan          # noqa: E402
from fe2.state import State, UnitState                      # noqa: E402

Tile = Tuple[int, int]

ARMOURY = load_armoury()
ROSTER = json.load(open(os.path.join(ROOT, "data", "roster.json"),
                        encoding="utf-8"))["characters"]


# --------------------------------------------------------------------------
# MODELLING CHOICE: terrain table for the synthetic map. Awakening's real
# per-class terrain costs are not in this repo; these are FE-plausible and are
# only ever used on the synthetic map, never on Premonition.
# --------------------------------------------------------------------------
SYNTH_LEGEND = {
    ".": {"name": "plain", "costs": {"foot": 1, "mounted": 1, "armored": 1}},
    "f": {"name": "forest", "costs": {"foot": 2, "mounted": 3, "armored": 2},
          "def_bonus": 1, "avo_bonus": 20},
    "^": {"name": "mountain", "costs": {"foot": 4, "mounted": 99, "armored": 4},
          "def_bonus": 1, "avo_bonus": 30},
    "o": {"name": "fort", "costs": {"foot": 1, "mounted": 1, "armored": 1},
          "def_bonus": 2, "avo_bonus": 20, "heal_pct": 20},
    "#": {"name": "wall", "costs": {"foot": 99, "mounted": 99, "armored": 99}},
    "~": {"name": "water", "costs": {"foot": 99, "mounted": 99, "armored": 99}},
}

# MODELLING CHOICE: class -> movement type. Not in data/; inferred by name.
MOVEMENT_TYPE = {
    "Great Knight": "mounted", "Cavalier": "mounted", "Paladin": "mounted",
    "Troubadour": "mounted", "Pegasus Knight": "flying",
    "Wyvern Rider": "flying", "Knight": "armored", "General": "armored",
}


def movement_type_of(class_name: str) -> str:
    return MOVEMENT_TYPE.get(class_name, "foot")


# ==========================================================================
# Scenario construction
# ==========================================================================
def synth_map(width: int, height: int, seed: int) -> List[str]:
    """A mid-game-shaped map: a wall spine with two gaps, forest clumps, forts.

    MODELLING CHOICE, top to bottom. Deterministic in `seed` so every number
    below is reproducible.
    """
    rng = random.Random(seed)
    rows = [["." for _ in range(width)] for _ in range(height)]

    # A wall spine two thirds up, with two chokepoints. Real Awakening maps
    # almost all have something like this and it is what makes the reachable
    # sets of the two sides overlap in a narrow band rather than everywhere.
    spine = height * 2 // 3
    gaps = {width // 4, 3 * width // 4}
    for x in range(width):
        if x not in gaps and x not in (0, width - 1):
            rows[spine][x] = "#"

    # A water inlet on one flank.
    for y in range(spine + 2, min(spine + 6, height)):
        for x in range(0, 3):
            rows[y][x] = "~"

    # Forest clumps: ~12% of open tiles.
    for _ in range(int(width * height * 0.12)):
        x, y = rng.randrange(width), rng.randrange(height)
        if rows[y][x] == ".":
            rows[y][x] = "f"

    # A mountain ridge and four forts.
    for _ in range(int(width * height * 0.04)):
        x, y = rng.randrange(width), rng.randrange(height)
        if rows[y][x] == ".":
            rows[y][x] = "^"
    for x, y in ((2, 2), (width - 3, 2), (width // 2, 1), (width // 2, height - 2)):
        if rows[y][x] not in ("#", "~"):
            rows[y][x] = "o"

    return ["".join(r) for r in rows]


def free_tiles(rows: Sequence[str]) -> List[Tile]:
    return [(x, y) for y, row in enumerate(rows) for x, ch in enumerate(row)
            if SYNTH_LEGEND[ch]["costs"]["foot"] < IMPASSABLE]


# MODELLING CHOICE: a plausible mid-game player list and enemy list.
PLAYER_POOL = ["Chrom", "Avatar", "Frederick", "Sully", "Stahl", "Sumia",
               "Cordelia", "Lon'qu", "Gregor", "Cherche", "Miriel", "Virion",
               "Kellam", "Gaius"]

ENEMY_KINDS = [
    # (class, weapon, mov, movement type, count weighting)
    ("Barbarian", "Steel Axe", 5, "foot"),
    ("Fighter", "Steel Axe", 5, "foot"),
    ("Myrmidon", "Steel Sword", 5, "foot"),
    ("Knight", "Steel Lance", 4, "armored"),
    ("Archer", "Steel Bow", 5, "foot"),
    ("Mage", "Elthunder", 5, "foot"),
    ("Cavalier", "Steel Lance", 7, "mounted"),
    ("Wyvern Rider", "Steel Axe", 7, "flying"),
]

# MODELLING CHOICE: mid-game stat inflation. Base + LEVEL_BUMP per stat, so a
# forecast comes out at a believable 10-25 damage instead of chip. Affects the
# "cannot dent" prune and nothing about the size of the space.
LEVEL_BUMP = 8


def player_spec(name: str, tile: Tile) -> Dict[str, Any]:
    ch = ROSTER[name]
    stats = {k: v + (0 if k == "hp" else LEVEL_BUMP)
             for k, v in ch["stats"].items()}
    hp = stats.pop("hp") + LEVEL_BUMP * 2
    weapon = ch.get("equipped") or "Iron Sword"
    w = ARMOURY.weapon(weapon)
    return {
        "unit": name, "side": "player", "tile": tile, "hp": hp, "hp_max": hp,
        "mov": ch.get("mov", 5),
        "movement_type": movement_type_of(ch.get("class", "")),
        "reach": list(w.reach), "stats": stats, "weapon": weapon,
        "ranks": ch.get("ranks", {}), "class_name": ch.get("class", ""),
    }


def enemy_spec(i: int, tile: Tile) -> Dict[str, Any]:
    cls, weapon, mov, mtype = ENEMY_KINDS[i % len(ENEMY_KINDS)]
    w = ARMOURY.weapon(weapon)
    # MODELLING CHOICE: a flat mid-game enemy line. Real enemies are
    # distributions (see issue #14); a point estimate is enough to time a
    # forecast and to ask "can this dent that".
    stats = {"str": 14, "mag": 14, "skl": 11, "spd": 11, "lck": 4,
             "def": 10, "res": 6}
    return {
        "unit": f"{cls}-{i}", "side": "enemy", "tile": tile, "hp": 32,
        "hp_max": 32, "mov": mov, "movement_type": mtype,
        "reach": list(w.reach), "stats": stats, "weapon": weapon,
        "ranks": {w.wtype: "C"}, "class_name": cls,
    }


def synth_scenario(n_players: int, n_enemies: int, *, width: int = 24,
                   height: int = 20, seed: int = 7, contact: bool = False):
    """Returns (state, rules, grid, chapter).

    `contact=False` is turn 1: the two sides are apart and almost nothing can
    attack. `contact=True` is the turn that actually costs -- the sides are
    engaged across the chokepoint, which is where a planner earns its keep and
    where every count below is at its largest.
    """
    rows = synth_map(width, height, seed)
    spine = height * 2 // 3
    open_tiles = free_tiles(rows)

    # Players deploy below the spine, enemies above it -- the standard shape.
    below = sorted(t for t in open_tiles if t[1] > spine + 1)
    above = sorted(t for t in open_tiles if t[1] < spine - 1)
    rng = random.Random(seed + 1)

    if contact:
        # Both sides pressed against the chokepoint.
        p_anchor = (width // 4, spine + 2)
        e_anchor = (width // 4, spine - 2)
        below = sorted(t for t in open_tiles if t[1] > spine)
        above = sorted(t for t in open_tiles if t[1] < spine)
        below.sort(key=lambda t: manhattan(t, p_anchor))
        above.sort(key=lambda t: manhattan(t, e_anchor))
        p_tiles, e_tiles = below[:n_players], above[:n_enemies]
    else:
        # Players in a cluster near one gap, as a real deployment is.
        anchor = (width // 4, spine + 3)
        below.sort(key=lambda t: manhattan(t, anchor))
        p_tiles = below[:n_players]
        rng.shuffle(above)
        e_tiles = above[:n_enemies]

    spawns = [{"tile": list(t), "role": "captain" if i == 0 else "any"}
              for i, t in enumerate(p_tiles)]
    enemies = []
    for i, t in enumerate(e_tiles):
        spec = enemy_spec(i, t)
        e = {"id": spec["unit"], "tile": list(t), "level": 10,
             "hp": spec["hp"], "mov": spec["mov"],
             "movement_type": spec["movement_type"], "reach": spec["reach"],
             "weapon": spec["weapon"], "ranks": spec["ranks"], "skills": [],
             "class": spec["class_name"]}
        e.update(spec["stats"])
        enemies.append(e)

    data = {
        "schema": 1, "number": "S", "name": "Synthetic mid-game",
        "kind": "main", "objective": "Rout the enemy",
        "size": [width, height], "legend": SYNTH_LEGEND, "rows": rows,
        "spawns": spawns, "objects": [], "enemies": enemies,
        "reinforcements": [],
    }
    ch = chapter_mod.from_dict(data, source="<synthetic>")

    specs = [player_spec(PLAYER_POOL[i % len(PLAYER_POOL)], t)
             for i, t in enumerate(p_tiles)]
    specs += ch.enemy_specs()
    state = state_from(specs)
    return state, Rules(ch.grid()), ch.grid(), ch


def premonition_scenario(contact: bool = False):
    path = os.path.join(ROOT, "chapters", "p-premonition--invisible-ties.json")
    ch = chapter_mod.load(path)
    tiles = ch.spawn_tiles()
    if contact:
        # The same real map, several turns in: both units walked up to Validar.
        # Validar is stationary at (12,4), so this is the turn the chapter's
        # only decision actually exists on.
        tiles = [(12, 7), (13, 6)]
    specs = [player_spec("Chrom", tiles[0]), player_spec("Avatar", tiles[1])]
    specs += ch.enemy_specs()
    for s in specs:
        s.setdefault("hp_max", s["hp"])
    state = state_from(specs)
    return state, Rules(ch.grid()), ch.grid(), ch


def state_from(specs: Sequence[Dict[str, Any]]) -> State:
    """Fold a deployment through the real log, so the state is the real shape."""
    lg = log_mod.Log()
    lg.append(A.battle_started(chapter="spike", seed=0))
    lg.append(A.deployed(list(specs)))
    lg.append(A.turn_began(1, "player"))
    return lg.state()


# ==========================================================================
# Branching factor
# ==========================================================================
def unit_options(state: State, rules: Rules, name: str
                 ) -> Dict[Tile, List[Dict[str, Any]]]:
    """Every (tile, action) this unit could take, from the real legality gate."""
    out = {}
    for tile in rules.reachable(state, name):
        out[tile] = rules.actions_from(state, name, tile)
    return out


def pair_options(state: State, rules: Rules, name: str) -> int:
    """How many allies this unit could pair with -- the options fe2 loses.

    `Rules.reachable` filters out every occupied tile, and `actions_from`
    only offers `pair` when handed an occupied tile. So no pair option can
    ever reach an interface that renders reachable() then actions_from().
    Verified directly: see the resolution comment on issue #5.

    Counted here by taking the allies off the board (they do not block
    movement anyway -- only enemies do) and asking which of their tiles the
    flood fill then reaches.
    """
    unit = state.units[name]
    allies = [u for u in state.on_board()
              if u.side == unit.side and u.name != name]
    stash = {a.name: a.hp for a in allies}
    for a in allies:
        a.hp = 0
    try:
        reach = set(rules.reachable(state, name))
    finally:
        for n, hp in stash.items():
            state.units[n].hp = hp
    return sum(1 for a in allies
               if a.pos in reach and not a.carrying and not a.riding_with)


def enemy_threat(state: State, rules: Rules, name: str,
                 ignore_blocking: bool = False) -> Set[Tile]:
    """Tiles this enemy could attack next phase.

    Computed by flipping `state.side`, because `Rules.reachable` correctly
    refuses to move a unit on the wrong phase and the spike wants the real
    flood fill, not a copy of it.
    """
    unit = state.units[name]
    was_side, was_turn = state.side, state.turn
    state.side = unit.side
    try:
        if ignore_blocking:
            # Upper bound: pretend the board is empty of the other side. This
            # is the precomputable version -- it does not change when a player
            # unit moves, which is the whole point of measuring it.
            stash = {u.name: u.pos for u in state.on_board()
                     if u.side != unit.side}
            for other in state.on_board():
                if other.side != unit.side:
                    other.hp = 0            # temporarily off the board
            try:
                tiles = set(rules.reachable(state, name))
            finally:
                for n, _ in stash.items():
                    state.units[n].hp = state.units[n].hp_max
        else:
            tiles = set(rules.reachable(state, name))
    finally:
        state.side, state.turn = was_side, was_turn

    threat: Set[Tile] = set()
    for t in tiles:
        for band in unit.reach:
            for dx in range(-band, band + 1):
                dy = band - abs(dx)
                for cand in {(t[0] + dx, t[1] + dy), (t[0] + dx, t[1] - dy)}:
                    if rules.grid.in_bounds(cand):
                        threat.add(cand)
    return threat


def all_threat(state: State, rules: Rules, ignore_blocking: bool = False
               ) -> Dict[str, Set[Tile]]:
    return {u.name: enemy_threat(state, rules, u.name, ignore_blocking)
            for u in state.side_units("enemy")}


# ==========================================================================
# Pruning rules
# ==========================================================================
def prune_report(state: State, rules: Rules, armoury) -> Dict[str, Any]:
    players = [u.name for u in state.side_units("player")]
    threat = all_threat(state, rules)
    threatened: Set[Tile] = set()
    for tiles in threat.values():
        threatened |= tiles

    raw_total = 1
    p1_total = 1          # threat-relevant tiles only
    p2_total = 1          # + collapse dominated safe waits
    p3_total = 1          # + terrain domination among equivalent tiles
    p4_total = 1          # + drop attacks that cannot dent and cannot be hurt
    pair_total = 1.0      # multiplier the missing pair-up options would add
    per_unit = []

    for name in players:
        opts = unit_options(state, rules, name)
        raw = sum(len(v) for v in opts.values())

        # --- P1: a tile matters if it can attack, or if standing there
        # changes what the enemy phase can do to you. Everything else is a
        # tile you walked to for no reason this turn.
        p1 = {t: acts for t, acts in opts.items()
              if t in threatened or any(a["kind"] != "wait" for a in acts)}
        p1_count = sum(len(v) for v in p1.values()) or 1

        # --- P2: every tile removed by P1 is a "safe wait". They are not all
        # equivalent -- one of them is the best place to stand -- so collapse
        # them to a small representative set rather than to nothing.
        safe_waits = len(opts) - len(p1)
        p2_count = p1_count + min(safe_waits, SAFE_WAIT_REPS)

        # --- P3: among kept tiles, two tiles are interchangeable if they
        # attack the same enemies at the same ranges AND are exposed to the
        # same enemies. Keep the Pareto-best terrain of each class.
        classes: Dict[Any, List[Tile]] = {}
        for t, acts in p1.items():
            sig = (tuple(sorted((a.get("target"), a.get("range"))
                                for a in acts if a["kind"] == "attack")),
                   tuple(sorted(e for e, tiles in threat.items() if t in tiles)))
            classes.setdefault(sig, []).append(t)
        p3_count = 0
        for sig, tiles in classes.items():
            best = _pareto_terrain(rules, tiles)
            p3_count += sum(len(p1[t]) for t in best)
        p3_count = p3_count + min(safe_waits, SAFE_WAIT_REPS)

        # --- P4: an attack that cannot take HP off and cannot lose HP to a
        # counter changes nothing except weapon uses.
        inert = 0
        for t, acts in p1.items():
            for a in acts:
                if a["kind"] != "attack":
                    continue
                try:
                    fc = F.forecast(state, name, a["target"], armoury=armoury,
                                    grid=rules.grid, from_tile=t)
                except F.ForecastError:
                    continue
                counter = fc.defender.max_damage if fc.defender else 0
                if fc.attacker.max_damage == 0 and counter == 0:
                    inert += 1
        p4_count = max(1, p3_count - inert)

        # Pair-up is missing from every count above, because fe2 cannot offer
        # it. Counted separately so the gap has a size rather than a shrug.
        pairs = pair_options(state, rules, name)
        pair_total *= max(p4_count + pairs, 1) / max(p4_count, 1)

        raw_total *= max(raw, 1)
        p1_total *= max(p1_count, 1)
        p2_total *= max(p2_count, 1)
        p3_total *= max(p3_count, 1)
        p4_total *= max(p4_count, 1)
        per_unit.append({
            "unit": name, "reachable": len(opts), "raw": raw,
            "p1": p1_count, "p2": p2_count, "p3": p3_count, "p4": p4_count,
            "attacks": sum(1 for acts in opts.values()
                           for a in acts if a["kind"] == "attack"),
        })

    return {"per_unit": per_unit, "raw": raw_total, "p1": p1_total,
            "p2": p2_total, "p3": p3_total, "p4": p4_total,
            "pair_multiplier": pair_total,
            "threatened_tiles": len(threatened),
            "components": interaction_components(state, rules, threat)}


SAFE_WAIT_REPS = 3   # MODELLING CHOICE: how many "stand back" tiles survive


def _pareto_terrain(rules: Rules, tiles: Sequence[Tile]) -> List[Tile]:
    """Tiles not beaten on both Def and Avo by another tile in the class."""
    scored = [(t, rules.grid.terrain(t).def_bonus,
               rules.grid.terrain(t).avo_bonus) for t in tiles]
    keep = []
    for t, d, a in scored:
        if not any(d2 >= d and a2 >= a and (d2, a2) != (d, a)
                   for _, d2, a2 in scored):
            keep.append(t)
    return keep or [tiles[0]]


def interaction_components(state: State, rules: Rules,
                           threat: Dict[str, Set[Tile]]) -> List[int]:
    """Sizes of the groups of player units whose choices actually interact.

    Two units interact if their reachable sets overlap (they can block or
    displace each other) or if they can attack the same enemy. Units in
    different components multiply independently, so the space factorises.
    """
    players = [u.name for u in state.side_units("player")]
    reach: Dict[str, Set[Tile]] = {}
    targets: Dict[str, Set[str]] = {}
    for name in players:
        opts = unit_options(state, rules, name)
        reach[name] = set(opts)
        targets[name] = {a["target"] for acts in opts.values()
                         for a in acts if a["kind"] == "attack"}

    parent = {n: n for n in players}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb

    for i, a in enumerate(players):
        for b in players[i + 1:]:
            if reach[a] & reach[b] or targets[a] & targets[b]:
                union(a, b)
    groups: Dict[str, int] = {}
    for n in players:
        groups[find(n)] = groups.get(find(n), 0) + 1
    return sorted(groups.values(), reverse=True)


# ==========================================================================
# Enemy-phase evaluation cost
# ==========================================================================
def damage_distribution(side) -> List[Tuple[int, float]]:
    """Exact distribution of total damage from one side of a forecast.

    Three outcomes per strike -- miss, hit, crit -- convolved over `attacks`.
    """
    p_hit = side.true_hit
    p_crit = p_hit * (side.crit / 100.0)
    p_norm = p_hit - p_crit
    p_miss = 1.0 - p_hit
    dist = {0: 1.0}
    for _ in range(side.attacks):
        nxt: Dict[int, float] = {}
        for total, p in dist.items():
            nxt[total] = nxt.get(total, 0.0) + p * p_miss
            k = total + side.damage
            nxt[k] = nxt.get(k, 0.0) + p * p_norm
            k = total + side.crit_damage
            nxt[k] = nxt.get(k, 0.0) + p * p_crit
        dist = nxt
    return sorted(dist.items())


def convolve(a: List[Tuple[int, float]],
             b: List[Tuple[int, float]]) -> List[Tuple[int, float]]:
    out: Dict[int, float] = {}
    for x, px in a:
        for y, py in b:
            out[x + y] = out.get(x + y, 0.0) + px * py
    return sorted(out.items())


def enemy_phase_worst(state: State, rules: Rules, armoury,
                      threat: Dict[str, Set[Tile]]) -> Dict[str, int]:
    """The safety filter: can anyone die if every enemy does its worst?"""
    incoming: Dict[str, int] = {u.name: 0 for u in state.side_units("player")}
    for enemy, tiles in threat.items():
        for p in state.side_units("player"):
            if p.pos not in tiles:
                continue
            try:
                fc = F.forecast(state, enemy, p.name, armoury=armoury,
                                grid=rules.grid, from_tile=_striking_tile(
                                    rules, state, enemy, p.pos))
            except F.ForecastError:
                continue
            # Worst case: everything connects and everything crits.
            incoming[p.name] += fc.attacker.crit_damage * fc.attacker.attacks
    return incoming


def enemy_phase_expected(state: State, rules: Rules, armoury,
                         threat: Dict[str, Set[Tile]]) -> Dict[str, float]:
    """The ranking pass: probability each player unit dies."""
    dists: Dict[str, List[Tuple[int, float]]] = {}
    for enemy, tiles in threat.items():
        # MODELLING CHOICE: each enemy attacks the reachable player it can
        # take the most HP off. Issue #16 is the real answer to this.
        best = None
        for p in state.side_units("player"):
            if p.pos not in tiles:
                continue
            try:
                fc = F.forecast(state, enemy, p.name, armoury=armoury,
                                grid=rules.grid, from_tile=_striking_tile(
                                    rules, state, enemy, p.pos))
            except F.ForecastError:
                continue
            score = fc.attacker.max_damage
            if best is None or score > best[0]:
                best = (score, p.name, fc)
        if best is None:
            continue
        _, victim, fc = best
        d = damage_distribution(fc.attacker)
        dists[victim] = convolve(dists[victim], d) if victim in dists else d

    out = {}
    for p in state.side_units("player"):
        d = dists.get(p.name)
        out[p.name] = 0.0 if not d else sum(
            prob for dmg, prob in d if dmg >= p.hp)
    return out


def _striking_tile(rules: Rules, state: State, enemy: str, target: Tile) -> Tile:
    """A tile the enemy could stand on to hit `target`. Nearest legal band."""
    u = state.units[enemy]
    for band in sorted(u.reach):
        for dx in range(-band, band + 1):
            dy = band - abs(dx)
            for cand in {(target[0] + dx, target[1] + dy),
                         (target[0] + dx, target[1] - dy)}:
                if rules.grid.in_bounds(cand):
                    return cand
    return u.pos


# ==========================================================================
# Timing
# ==========================================================================
def time_it(fn, reps: int) -> float:
    """Seconds per call, best of three batches."""
    best = float("inf")
    for _ in range(3):
        t0 = time.perf_counter()
        for _ in range(reps):
            fn()
        best = min(best, (time.perf_counter() - t0) / reps)
    return best


def timings(state: State, rules: Rules, armoury) -> Dict[str, float]:
    players = [u.name for u in state.side_units("player")]
    enemies = [u.name for u in state.side_units("enemy")]
    out: Dict[str, float] = {}

    out["reachable_1_unit"] = time_it(
        lambda: rules.reachable(state, players[0]), 200)

    def all_options():
        for n in players:
            unit_options(state, rules, n)
    out["options_all_players"] = time_it(all_options, 20)

    out["forecast_1"] = time_it(
        lambda: F.forecast(state, players[0], enemies[0], armoury=armoury,
                           grid=rules.grid,
                           from_tile=_striking_tile(rules, state, players[0],
                                                    state.units[enemies[0]].pos)),
        500)

    out["threat_all_enemies"] = time_it(
        lambda: all_threat(state, rules), 10)

    precomputed = all_threat(state, rules, ignore_blocking=True)
    out["worst_case_phase"] = time_it(
        lambda: enemy_phase_worst(state, rules, armoury, precomputed), 20)
    out["expected_case_phase"] = time_it(
        lambda: enemy_phase_expected(state, rules, armoury, precomputed), 20)

    # The whole per-candidate-turn cost, both ways round.
    out["eval_turn_recompute_threat"] = (out["threat_all_enemies"]
                                         + out["expected_case_phase"])
    out["eval_turn_precomputed_threat"] = out["expected_case_phase"]

    # ---- successor states: the cost a search pays PER NODE just to have a
    # position to score. This is the question of whether fe2's log spine can
    # be the search's state store.
    lg = log_mod.Log()
    lg.append(A.battle_started(chapter="spike", seed=0))
    specs = [{"unit": u.name, "side": u.side, "tile": u.pos, "hp": u.hp,
              "hp_max": u.hp_max, "mov": u.mov,
              "movement_type": u.movement_type, "reach": list(u.reach),
              "stats": u.stats, "weapon": u.weapon, "ranks": u.ranks,
              "class_name": u.class_name} for u in state.on_board()]
    lg.append(A.deployed(specs))
    # A realistic turn-6 log: every unit on both sides has acted five times.
    for turn in range(1, 7):
        lg.append(A.turn_began(turn, "player"))
        for u in players:
            lg.append(A.unit_acted(u, path=[state.units[u].pos],
                                   action=A.wait()))
        lg.append(A.phase_ended("player"))
    out["log_entries"] = len(lg.entries)
    out["log_replay"] = time_it(lambda: log_mod.replay(lg.entries), 50)
    out["log_append"] = time_it(
        lambda: log_mod.Log(list(lg.entries)).append(
            A.turn_began(7, "player")), 50)
    out["deepcopy_state"] = time_it(lambda: copy.deepcopy(state), 50)
    out["light_copy_state"] = time_it(lambda: light_copy(state), 200)
    return out


def light_copy(state: State) -> State:
    """The cheapest successor: shallow-copy the units, share the constants.

    `stats`, `ranks` and `supports` are shared rather than copied -- a search
    node never edits them, only `pos`, `hp` and `acted_turn`.
    """
    return State(turn=state.turn, side=state.side, outcome=state.outcome,
                 spent=state.spent,
                 units={n: replace(u) for n, u in state.units.items()})


# ==========================================================================
# Report
# ==========================================================================
def human(n: float) -> str:
    if n < 1e4:
        return f"{n:,.0f}"
    return f"{n:.3g}"


def report(title: str, state: State, rules: Rules, armoury) -> Dict[str, Any]:
    print(f"\n{'=' * 78}\n{title}\n{'=' * 78}")
    players = state.side_units("player")
    enemies = state.side_units("enemy")
    print(f"{len(players)} player units, {len(enemies)} enemies, "
          f"grid {rules.grid.width}x{rules.grid.height}")

    pr = prune_report(state, rules, armoury)
    print(f"\ntiles under enemy threat: {pr['threatened_tiles']} "
          f"of {rules.grid.width * rules.grid.height}")
    print(f"\n{'unit':<12}{'reach':>7}{'atks':>6}{'raw':>7}"
          f"{'+threat':>9}{'+safe':>7}{'+terr':>7}{'+dent':>7}")
    for r in pr["per_unit"]:
        print(f"{r['unit']:<12}{r['reachable']:>7}{r['attacks']:>6}"
              f"{r['raw']:>7}{r['p1']:>9}{r['p2']:>7}{r['p3']:>7}{r['p4']:>7}")

    print(f"\n  raw product                     {human(pr['raw'])}")
    for key, label in (("p2", "1. threat-relevant tiles + 3 safe waits"),
                       ("p3", "2. + terrain domination"),
                       ("p4", "3. + inert attacks dropped")):
        cut = pr["raw"] / pr[key] if pr[key] else float("inf")
        print(f"  {label:<38}{human(pr[key]):>12}   "
              f"({human(cut)}x smaller)")
    floor_cut = pr["raw"] / pr["p1"] if pr["p1"] else float("inf")
    print(f"  {'(UNSOUND floor: no retreat option)':<38}"
          f"{human(pr['p1']):>12}   ({human(floor_cut)}x smaller)")
    print(f"\n  pair-up is ABSENT from every count above (fe2 cannot offer "
          f"it);\n  including it would multiply the pruned space by "
          f"{pr['pair_multiplier']:.2f}x")
    k = len(players)
    fact = 1
    for i in range(2, k + 1):
        fact *= i
    print(f"\n  naive sequential expansion also multiplies by k! = {human(fact)}")
    print(f"  interaction components (units that actually interact): "
          f"{pr['components']}")
    indep = 1
    for size in pr["components"]:
        indep = max(indep, size)
    print(f"  largest component is {indep} units, so the space factorises "
          f"into {len(pr['components'])} independent products")

    t = timings(state, rules, armoury)
    print(f"\n  timings (seconds)")
    for key in ("reachable_1_unit", "options_all_players", "forecast_1",
                "threat_all_enemies", "worst_case_phase",
                "expected_case_phase", "eval_turn_recompute_threat",
                "eval_turn_precomputed_threat", "log_replay", "log_append",
                "deepcopy_state", "light_copy_state"):
        print(f"    {key:<32}{t[key]:.6f}")
    print(f"    log_replay/append are over {t['log_entries']} entries")

    print(f"\n  cost per evaluated turn = successor state + evaluation")
    for slabel, scost in (("log replay", t["log_replay"]),
                          ("deepcopy", t["deepcopy_state"]),
                          ("light copy", t["light_copy_state"])):
        for elabel, ecost in (
                ("recomputed threat", t["eval_turn_recompute_threat"]),
                ("precomputed threat", t["eval_turn_precomputed_threat"])):
            per = scost + ecost
            row = f"{slabel} + {elabel}"
            budgets = "  ".join(f"{b}s: {human(b / per):>10}"
                                for b in (5, 30, 300))
            print(f"    {row:<40}{per:.6f}s   {budgets}")
    return {"prune": pr, "timings": t}


def sweep(armoury):
    print(f"\n{'=' * 78}\nDeployment-size sweep, synthetic mid-game AT "
          f"CONTACT, 16 enemies\n{'=' * 78}")
    print(f"{'units':>6}{'raw':>14}{'pruned':>14}{'largest comp':>14}")
    for n in (4, 6, 8, 10, 12):
        state, rules, _, _ = synth_scenario(n, 16, contact=True)
        pr = prune_report(state, rules, armoury)
        print(f"{n:>6}{human(pr['raw']):>14}{human(pr['p4']):>14}"
              f"{max(pr['components']):>14}")

    print(f"\n{'=' * 78}\nEnemy-count sweep, 10 player units at contact"
          f"\n{'=' * 78}")
    print(f"{'enemies':>8}{'raw':>14}{'pruned':>14}{'threat tiles':>14}")
    for n in (6, 10, 16, 24):
        state, rules, _, _ = synth_scenario(10, n, contact=True)
        pr = prune_report(state, rules, armoury)
        print(f"{n:>8}{human(pr['raw']):>14}{human(pr['p4']):>14}"
              f"{pr['threatened_tiles']:>14}")


def main():
    armoury = ARMOURY
    state, rules, _, ch = premonition_scenario()
    report(f"Premonition turn 1 (REAL chapter, {ch.deploy_slots} deploy slots)",
           state, rules, armoury)

    state, rules, _, ch = premonition_scenario(contact=True)
    report("Premonition at contact (REAL map, units walked up to Validar)",
           state, rules, armoury)

    state, rules, _, _ = synth_scenario(10, 16)
    report("Synthetic mid-game, turn 1 "
           "(MODELLING CHOICE: map and enemies invented)",
           state, rules, armoury)

    state, rules, _, _ = synth_scenario(10, 16, contact=True)
    report("Synthetic mid-game AT CONTACT -- the expensive turn "
           "(MODELLING CHOICE: map and enemies invented)",
           state, rules, armoury)

    sweep(armoury)


if __name__ == "__main__":
    main()
