"""Pair Up: two bonus systems that are not the same thing.

Prototype 1 ran them together and shipped a wrong decision, so the difference
is stated before anything else:

**Pair Up stat bonus** comes from the partner *riding inside you*. It is their
class row, plus a threshold bonus on their raw stats, plus their support
level, and it modifies the lead's Str/Mag/Skl/Spd/Lck/Def/Res/Mov. There is
no HP bonus. It changes what the lead *is*, which is why the game's status
screen already shows the boosted line.

**Dual Support bonus** is Hit/Avoid/Crit/Crit-avoid, drawn from a support
*rank* that counts the riding partner **and every adjacent ally**. It applies
with nobody riding at all -- merely standing next to someone grants it. It
changes what a matchup *reads*, not what the unit is.

Two subtleties in the stat bonus that are easy to miss, both from Serenes:

  * The support level adds to the class modifier, so it only lifts stats the
    class already grants. An A-support Grandmaster gives +2 Str/Mag/Skl/Spd
    from the level and nothing to Lck/Def/Res, because the class row is zero
    there.
  * Mov comes from the class row only and is never lifted by support level.

Only raw stats feed the threshold bonus -- tonics and stat-boosting skills do
not.

Source: Serenes Forest > Awakening > Miscellaneous > Pair Up, and > Dual
System. Ported from feaw/pairup.py and feaw/entities.py;
`test_the_port_agrees_with_the_sourced_table` drives both over every class at
every support level.

## Not in this module

Dual Strike and Dual Guard. They are rolled rather than displayed, so they
belong with the resolver and cannot be checked against a forecast screen.
"""
from __future__ import annotations

from dataclasses import replace
from typing import Dict, Optional, Tuple

from .rules import manhattan
from .state import COMBAT_STATS, State, Tile, UnitState

# The support unit's class row. Omitted stats are zero.
CLASS_PAIRUP_BONUS: Dict[str, Dict[str, int]] = {
    "Lord":            {"spd": 3, "lck": 3},
    "Great Lord":      {"spd": 4, "lck": 4},
    "Tactician":       {"str": 1, "mag": 1, "skl": 2, "spd": 2},
    "Grandmaster":     {"str": 2, "mag": 2, "skl": 2, "spd": 2},
    "Cavalier":        {"str": 2, "skl": 1, "spd": 1, "def": 2},
    "Paladin":         {"str": 2, "skl": 2, "spd": 2, "def": 2},
    "Great Knight":    {"str": 3, "def": 3, "mov": 1},
    "Knight":          {"str": 2, "def": 4},
    "General":         {"str": 3, "def": 5},
    "Myrmidon":        {"spd": 4, "lck": 2},
    "Swordmaster":     {"spd": 5, "lck": 3},
    "Mercenary":       {"skl": 2, "spd": 3, "def": 1},
    "Hero":            {"skl": 3, "spd": 3, "def": 2},
    "Fighter":         {"str": 4, "def": 2},
    "Warrior":         {"str": 5, "def": 3},
    "Barbarian":       {"str": 4, "spd": 2},
    "Berserker":       {"str": 5, "spd": 3},
    "Archer":          {"str": 2, "skl": 2, "def": 2},
    "Sniper":          {"str": 3, "skl": 3, "def": 2},
    "Bow Knight":      {"skl": 3, "spd": 3, "mov": 1},
    "Thief":           {"skl": 2, "spd": 2, "mov": 1},
    "Assassin":        {"str": 2, "skl": 2, "spd": 4},
    "Trickster":       {"mag": 2, "skl": 1, "spd": 3, "mov": 1},
    "Pegasus Knight":  {"spd": 3, "res": 3},
    "Falcon Knight":   {"spd": 4, "res": 4},
    "Dark Flier":      {"mag": 3, "spd": 3, "res": 2},
    "Wyvern Rider":    {"str": 3, "def": 3},
    "Wyvern Lord":     {"str": 4, "def": 4},
    "Griffon Rider":   {"str": 3, "lck": 1, "def": 2, "mov": 1},
    "Mage":            {"mag": 4, "skl": 2},
    "Sage":            {"mag": 4, "skl": 2, "res": 2},
    "Dark Mage":       {"mag": 3, "def": 3},
    "Sorcerer":        {"mag": 3, "def": 2, "res": 3},
    "Dark Knight":     {"mag": 2, "def": 3, "res": 1, "mov": 1},
    "Priest":          {"mag": 2, "lck": 2, "res": 2},
    "Cleric":          {"mag": 2, "lck": 2, "res": 2},
    "War Monk":        {"str": 2, "mag": 2, "lck": 2, "res": 2},
    "War Cleric":      {"str": 2, "mag": 2, "lck": 2, "res": 2},
    "Troubadour":      {"mag": 2, "spd": 1, "res": 3},
    "Valkyrie":        {"mag": 3, "spd": 2, "res": 3},
    "Villager":        {"skl": 3, "lck": 3},
    "Dancer":          {"spd": 3, "lck": 3},
    "Taguel":          {"str": 3, "skl": 2, "spd": 3},
    "Manakete":        {"str": 2, "mag": 2, "def": 2, "res": 2},
    "Lodestar":        {"str": 2, "spd": 3, "lck": 3},
    "Dread Fighter":   {"str": 3, "mag": 1, "spd": 1, "res": 3},
    "Bride":           {"mag": 2, "spd": 2, "lck": 2, "res": 2},
    "Conqueror":       {"str": 2, "spd": 2, "def": 2, "mov": 1},
}

PAIRUP_STATS = COMBAT_STATS + ("mov",)
SUPPORT_LEVELS = ("none", "C", "B", "A", "S")
SUPPORT_LEVEL_BONUS = {"none": 0, "C": 1, "B": 1, "A": 2, "S": 2}

# Dual Support: total support rank -> (hit, avoid, crit, crit avoid).
SUPPORT_BONUS: Dict[int, Tuple[int, int, int, int]] = {
    0:  (0, 0, 0, 0),
    1:  (10, 0, 0, 0),    2:  (10, 10, 0, 0),   3:  (10, 10, 0, 10),
    4:  (10, 10, 10, 10), 5:  (15, 10, 10, 10), 6:  (15, 15, 10, 10),
    7:  (15, 15, 10, 15), 8:  (15, 15, 15, 15), 9:  (20, 15, 15, 15),
    10: (20, 20, 15, 15), 11: (20, 20, 15, 20), 12: (20, 20, 20, 20),
}
# An ally with no support at all still contributes a rank; that is why the
# "none" entry here is 1 and not 0.
SUPPORT_LEVEL_RANK = {"none": 1, "C": 2, "B": 3, "A": 4, "S": 5}
MAX_SUPPORT_RANK = 12
DUAL_SUPPORT_PLUS_RANK = 4


# ------------------------------------------------------------- stat bonus
def stat_threshold_bonus(value: int) -> int:
    """+1 at 10-19, +2 at 20-29, +3 at 30 or more."""
    if value >= 30:
        return 3
    if value >= 20:
        return 2
    if value >= 10:
        return 1
    return 0


def pair_up_bonus(support_stats: Dict[str, int], support_class: str,
                  support_level: str = "none") -> Dict[str, int]:
    """The stat bonus a lead receives from the partner riding inside it.

    HP is absent by design: Pair Up never grants it.
    """
    class_bonus = CLASS_PAIRUP_BONUS.get(support_class, {})
    level = SUPPORT_LEVEL_BONUS.get(support_level, 0)
    out: Dict[str, int] = {}
    for name in PAIRUP_STATS:
        bonus = class_bonus.get(name, 0)
        # The level lifts the class modifier, but only where one exists, and
        # never for Mov.
        if bonus and name != "mov":
            bonus += level
        if name != "mov":
            bonus += stat_threshold_bonus(support_stats.get(name, 0))
        if bonus:
            out[name] = bonus
    return out


def rider_of(state: State, lead: UnitState) -> Optional[UnitState]:
    """The unit riding inside `lead`, if any. It is `carrying` that leads."""
    if not lead.carrying:
        return None
    return state.units.get(lead.carrying)


def boosted(state: State, lead: UnitState) -> UnitState:
    """`lead` with its rider's Pair Up bonus folded into its stat line.

    A copy, never a mutation: the state is a fold over the log and nothing
    outside that fold may write to it. Returned in the same shape the game's
    status screen shows, so every downstream formula works unchanged.
    """
    rider = rider_of(state, lead)
    if rider is None:
        return lead
    bonus = pair_up_bonus(rider.stats, rider.class_name,
                          support_level(lead, rider.name))
    stats = dict(lead.stats)
    for name in COMBAT_STATS:
        if bonus.get(name):
            stats[name] = stats.get(name, 0) + bonus[name]
    return replace(lead, stats=stats, mov=lead.mov + bonus.get("mov", 0))


# ----------------------------------------------------------- Dual Support
def support_level(unit: UnitState, other: str) -> str:
    """Their support level, defaulting to none rather than raising.

    An unrecorded support is a real state -- most pairs never build one --
    so its absence is not an error.
    """
    return unit.supports.get(other, "none")


def support_rank(state: State, unit: UnitState, at_tile: Tile) -> int:
    """Total support rank for Dual Support, from `at_tile`.

    Takes the tile rather than reading `unit.pos` because a forecast is a
    question about a move that has not happened, and who you end up standing
    beside is most of what the move decides.
    """
    rank = 0
    partner = rider_of(state, unit)
    if partner is not None and partner.alive:
        rank += SUPPORT_LEVEL_RANK.get(support_level(unit, partner.name), 1)
    for other in state.on_board():
        if other.name == unit.name or other.side != unit.side:
            continue
        if manhattan(at_tile, other.pos) == 1:
            rank += SUPPORT_LEVEL_RANK.get(support_level(unit, other.name), 1)
    if rank and ("Dual Support+" in unit.skills
                 or (partner is not None
                     and "Dual Support+" in partner.skills)):
        rank += DUAL_SUPPORT_PLUS_RANK
    return min(MAX_SUPPORT_RANK, rank)


def dual_support(rank: int) -> Tuple[int, int, int, int]:
    """(hit, avoid, crit, crit avoid) for a support rank."""
    return SUPPORT_BONUS[max(0, min(MAX_SUPPORT_RANK, rank))]
