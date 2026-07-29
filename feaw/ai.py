"""Enemy AI target selection.

WARNING ON SOURCING. Everything else in this project is backed by published
formulas. This module is not. Awakening's AI has never been cleanly datamined
in public; what exists is player-observed behaviour, and the observers
disagree with each other on specific points. So this is built as a *policy
object with switches*, plus a scoring harness that measures a policy against
your own logged turns. Do not treat the defaults as ground truth -- treat them
as the starting hypothesis you are going to falsify.

Consensus across sources (GameFAQs board discussion, TV Tropes' series notes):

  1. Kills come first. If an enemy can kill a unit this phase, it will, and
     on Lunatic the AI coordinates: weaker enemies reposition so a stronger
     one gets the kill shot. This is the single most important behaviour and
     the reason "safe" HP thresholds are not safe.
  2. Absent a kill, enemies aim for the target they damage most. Multiple
     reports say the comparison is proportional -- 28 of 29 HP is preferred
     over 40 of 50 -- rather than raw damage.
  3. Hit rates are largely ignored when choosing. A 2% chance to kill beats a
     99% chance to chip. Enemies do seem to skip targets they cannot hit at
     all (0% displayed).
  4. The AI does not read your Pair Up partner. It will charge an "unarmed
     healer" that is actually a wall with a General standing behind her.

Disputed, and therefore switches rather than assumptions:

  * Counter-avoidance. One camp says enemies prefer targets that cannot
     retaliate; another points out that Awakening enemies with Javelins and
     Hand Axes cheerfully close to melee and eat counters. Default is OFF
     (they do not avoid counters), with `prefer_no_counter_tiebreak` letting
     it act only as a tiebreaker.
  * Whether Luna+ is counted when scouting for kills. A specific claim says
     it is *not*, which would make Lunatic+ enemies underestimate their own
     damage and pick "wrong" targets. Default follows that claim. If true it
     is exploitable, so it is worth testing early.
  * What happens when nothing can be damaged: reportedly the AI goes for the
     highest-rated unit, denying EXP to weak ones.

Every one of these is a `AIPolicy` field. `score_policy` tells you which
settings reproduce your logged enemy phases.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Set, Tuple

from . import threat
from . import combat
from .entities import Config, Pair
from .threat import Grid, Tile


@dataclass
class AIPolicy:
    """Switches for behaviours the community does not agree on."""
    prefer_kills: bool = True
    kill_check_ignores_hit: bool = True
    kill_check_ignores_luna_plus: bool = True
    kill_check_includes_dual_strike: bool = False
    damage_metric: str = "percent"          # "percent" | "absolute"
    avoid_zero_hit: bool = True
    avoid_counters: bool = False            # hard avoidance -- disputed
    prefer_no_counter_tiebreak: bool = True
    target_highest_rating_when_harmless: bool = True
    coordinate_kills: bool = True
    reads_pair_up_partner: bool = False     # the game reportedly does not
    prefer_closer_tile: bool = True

    def label(self) -> str:
        on = [k for k, v in self.__dict__.items() if v is True]
        return ",".join(sorted(on))


@dataclass
class UnitOnMap:
    """A player unit placed on the grid."""
    pair: Pair
    pos: Tile
    name: str = ""

    def __post_init__(self):
        if not self.name:
            self.name = self.pair.lead.name


@dataclass
class Option:
    enemy_index: int
    target_index: int
    from_tile: Tile
    attack_range: int
    damage: int
    target_hp: int
    kills: bool
    displayed_hit: int
    counterable: bool
    move_cost: int


@dataclass
class Assignment:
    enemy_index: int
    target_index: Optional[int]
    from_tile: Tile
    attack_range: int
    predicted_damage: int
    predicted_kill: bool

    @property
    def attacks(self) -> bool:
        return self.target_index is not None


def unit_rating(pair: Pair) -> int:
    """Serenes' 'Rating': Str + Mag + Skl + Spd + Lck + Def + Res."""
    u = pair.lead
    return u.str_ + u.mag + u.skl + u.spd + u.lck + u.def_ + u.res


def _effective_defender(target: UnitOnMap, policy: AIPolicy) -> Pair:
    """What the AI *thinks* it is attacking.

    If the AI does not read Pair Up partners, it evaluates against the lead
    alone -- which is exactly why a paired-up healer is such good bait.
    """
    if policy.reads_pair_up_partner:
        return target.pair
    stripped = Pair(target.pair.lead)
    return stripped


def enumerate_options(enemies: Sequence[threat.EnemyOnMap],
                      players: Sequence[UnitOnMap], grid: Grid, cfg: Config,
                      policy: AIPolicy,
                      current_hp: Optional[Dict[int, int]] = None) -> List[Option]:
    """Every (enemy, tile, target) attack the AI could make this phase."""
    occupied = {p.pos for p in players} | {e.pos for e in enemies}
    options: List[Option] = []
    for ei, enemy in enumerate(enemies):
        w = enemy.pair.lead.weapon
        if w.wtype in ("none", "stave") or not enemy.pair.lead.alive:
            continue
        blockers = set() if enemy.has_pass else {p.pos for p in players}
        stands = (threat.reachable(grid, enemy.pos, enemy.mov,
                                   enemy.movement_type, blocked=blockers,
                                   occupied=occupied - {enemy.pos})
                  if enemy.moves else {enemy.pos: 0})
        for ti, target in enumerate(players):
            hp = (current_hp or {}).get(ti, target.pair.lead.hp)
            if hp <= 0:
                continue
            seen = _effective_defender(target, policy)
            for tile, cost in stands.items():
                d = threat.manhattan(tile, target.pos)
                if not (w.min_range <= d <= w.max_range):
                    continue
                shown = combat.displayed_hit(enemy.pair, seen, cfg)
                if policy.avoid_zero_hit and shown <= 0 \
                        and not enemy.pair.lead.has("Hawkeye"):
                    continue
                dmg = _predicted_damage(enemy, seen, cfg, policy, d)
                counterable = combat.can_counter(seen.lead, d)
                if policy.avoid_counters and counterable:
                    continue
                options.append(Option(
                    enemy_index=ei, target_index=ti, from_tile=tile,
                    attack_range=d, damage=dmg, target_hp=hp,
                    kills=dmg >= hp, displayed_hit=shown,
                    counterable=counterable, move_cost=cost))
    return options


def _predicted_damage(enemy: threat.EnemyOnMap, target: Pair, cfg: Config,
                      policy: AIPolicy, attack_range: int) -> int:
    """Damage the AI expects to do over the whole engagement.

    Doubling is counted; Dual Strike optionally. Luna+ is optionally excluded
    from the estimate, per the claim that the AI does not scout with it.
    """
    lead = enemy.pair.lead
    if policy.kill_check_ignores_luna_plus and lead.has("Luna+"):
        import copy
        lead = copy.copy(lead)
        lead.skills = frozenset(lead.skills - {"Luna+"})
    per_hit = combat.base_damage(lead, target.lead, cfg)
    hits = 2 if combat.doubles(lead, target.lead, cfg) else 1
    total = per_hit * hits
    if policy.kill_check_includes_dual_strike and enemy.pair.has_partner:
        rate = enemy.pair.dual_strike_rate(cfg) / 100.0
        total += int(per_hit * rate * hits)
    return total


def _option_key(opt: Option, policy: AIPolicy, players: Sequence[UnitOnMap]):
    """Lexicographic preference. Higher tuple wins."""
    kill = 1 if (policy.prefer_kills and opt.kills) else 0
    if opt.target_hp > 0 and policy.damage_metric == "percent":
        # Proportional damage: finishing 28 of 29 beats 40 of 50.
        magnitude = min(opt.damage, opt.target_hp) / opt.target_hp
    else:
        magnitude = float(opt.damage)
    safe = 0
    if policy.prefer_no_counter_tiebreak and not opt.counterable:
        safe = 1
    rating = 0
    if policy.target_highest_rating_when_harmless and opt.damage == 0:
        rating = unit_rating(players[opt.target_index].pair)
    closeness = -opt.move_cost if policy.prefer_closer_tile else 0
    return (kill, magnitude, safe, rating, closeness)


def plan_enemy_phase(enemies: Sequence[threat.EnemyOnMap],
                     players: Sequence[UnitOnMap], grid: Grid, cfg: Config,
                     policy: Optional[AIPolicy] = None) -> List[Assignment]:
    """Predict who each enemy attacks, and from where.

    Enemies are resolved in order against a running HP total, so gang-ups fall
    out naturally: once one enemy has brought a unit into kill range, the next
    enemy sees the reduced HP and takes the kill. With `coordinate_kills`,
    enemies that can secure a kill act first, matching the reported Lunatic
    behaviour where lesser units make way for the one that can finish the job.
    """
    policy = policy or AIPolicy()
    hp = {i: p.pair.lead.hp for i, p in enumerate(players)}
    taken: Set[Tile] = set()
    order = list(range(len(enemies)))

    if policy.coordinate_kills:
        opts = enumerate_options(enemies, players, grid, cfg, policy, hp)
        killers = {o.enemy_index for o in opts if o.kills}
        order.sort(key=lambda i: (i not in killers, i))

    assignments: List[Assignment] = []
    for ei in order:
        enemy = enemies[ei]
        options = [o for o in enumerate_options([enemy], players, grid, cfg,
                                                policy, hp)
                   if o.from_tile not in taken]
        if not options:
            assignments.append(Assignment(ei, None, enemy.pos, 0, 0, False))
            continue
        best = max(options, key=lambda o: _option_key(o, policy, players))
        hp[best.target_index] = max(0, hp[best.target_index] - best.damage)
        taken.add(best.from_tile)
        assignments.append(Assignment(
            enemy_index=ei, target_index=best.target_index,
            from_tile=best.from_tile, attack_range=best.attack_range,
            predicted_damage=best.damage, predicted_kill=best.kills))
    assignments.sort(key=lambda a: a.enemy_index)
    return assignments


def attackers_by_target(assignments: Sequence[Assignment],
                        enemies: Sequence[threat.EnemyOnMap]
                        ) -> Dict[int, List[Tuple[threat.EnemyOnMap, int]]]:
    """target index -> [(enemy, attack range)], in resolution order."""
    out: Dict[int, List[Tuple[threat.EnemyOnMap, int]]] = {}
    for a in assignments:
        if a.attacks:
            out.setdefault(a.target_index, []).append(
                (enemies[a.enemy_index], a.attack_range))
    return out


# --------------------------------------------------------------- calibration
@dataclass
class Observation:
    """One real enemy action, read back off `turn_log`."""
    enemy_index: int
    target_index: Optional[int]
    from_tile: Optional[Tile] = None


@dataclass
class PolicyScore:
    policy: AIPolicy
    target_matches: int
    tile_matches: int
    total: int

    @property
    def target_accuracy(self) -> float:
        return self.target_matches / self.total if self.total else 0.0

    @property
    def tile_accuracy(self) -> float:
        return self.tile_matches / self.total if self.total else 0.0


def score_policy(policy: AIPolicy, enemies: Sequence[threat.EnemyOnMap],
                 players: Sequence[UnitOnMap], grid: Grid, cfg: Config,
                 observed: Sequence[Observation]) -> PolicyScore:
    """How well does this policy reproduce what actually happened?"""
    predicted = {a.enemy_index: a for a in
                 plan_enemy_phase(enemies, players, grid, cfg, policy)}
    tgt = tile = 0
    for obs in observed:
        p = predicted.get(obs.enemy_index)
        if p is None:
            continue
        if p.target_index == obs.target_index:
            tgt += 1
            if obs.from_tile is None or p.from_tile == obs.from_tile:
                tile += 1
    return PolicyScore(policy, tgt, tile, len(observed))


def candidate_policies() -> List[AIPolicy]:
    """The switch settings worth testing against logged play."""
    out = []
    for damage_metric in ("percent", "absolute"):
        for luna in (True, False):
            for counters in (False, True):
                for tiebreak in (True, False):
                    if counters and tiebreak:
                        continue        # hard avoidance subsumes the tiebreak
                    out.append(AIPolicy(
                        damage_metric=damage_metric,
                        kill_check_ignores_luna_plus=luna,
                        avoid_counters=counters,
                        prefer_no_counter_tiebreak=tiebreak))
    return out


def rank_policies(enemies: Sequence[threat.EnemyOnMap],
                  players: Sequence[UnitOnMap], grid: Grid, cfg: Config,
                  observed: Sequence[Observation],
                  policies: Optional[Sequence[AIPolicy]] = None
                  ) -> List[PolicyScore]:
    """Fit the AI model to your own logged turns. More logs, tighter fit."""
    scores = [score_policy(p, enemies, players, grid, cfg, observed)
              for p in (policies or candidate_policies())]
    scores.sort(key=lambda s: (-s.target_accuracy, -s.tile_accuracy))
    return scores


# --------------------------------------------------- AI-aware enemy phase sim
def simulate_enemy_phase(enemies: Sequence[threat.EnemyOnMap],
                         players: Sequence[UnitOnMap], grid: Grid, cfg: Config,
                         policy: Optional[AIPolicy] = None, trials: int = 2000,
                         seed: Optional[int] = None) -> Dict[str, "PhaseOutcome"]:
    """Full enemy phase with AI targeting, not "everyone in range attacks".

    The difference is large and asymmetric: a plan can look survivable under
    the pessimistic assumption and still lose a unit, because the AI ganged
    five enemies onto one target rather than spreading them evenly.
    """
    import random
    from . import analysis

    policy = policy or AIPolicy()
    assignments = plan_enemy_phase(enemies, players, grid, cfg, policy)
    schedule = attackers_by_target(assignments, enemies)

    rng = random.Random(seed)
    results: Dict[str, PhaseOutcome] = {}
    survived = {i: 0 for i in range(len(players))}
    hp_totals = {i: 0 for i in range(len(players))}
    worst = {i: players[i].pair.lead.hp for i in range(len(players))}

    for _ in range(trials):
        states = {i: analysis.clone(p.pair) for i, p in enumerate(players)}
        for i, pair in states.items():
            terrain = grid.terrain(players[i].pos)
            pair.lead.terrain_def = terrain.def_bonus
            pair.lead.terrain_avo = terrain.avo_bonus
        for a in assignments:
            if not a.attacks:
                continue
            me = states[a.target_index]
            if not me.lead.alive:
                continue
            combat.simulate_engagement(
                analysis.clone(enemies[a.enemy_index].pair), me, cfg, rng,
                a.attack_range)
        for i, pair in states.items():
            survived[i] += pair.lead.alive
            hp_totals[i] += pair.lead.hp
            worst[i] = min(worst[i], pair.lead.hp)

    for i, p in enumerate(players):
        results[p.name] = PhaseOutcome(
            name=p.name,
            attackers=len(schedule.get(i, ())),
            survival=survived[i] / trials,
            expected_hp=hp_totals[i] / trials,
            worst_hp=worst[i])
    return results


@dataclass
class PhaseOutcome:
    name: str
    attackers: int
    survival: float
    expected_hp: float
    worst_hp: int
