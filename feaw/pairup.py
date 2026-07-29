"""Pair Up stat bonuses (distinct from Dual Support combat bonuses).

Pair Up bonus = Support unit's stat bonus + class bonus + support level bonus.

Two subtleties that are easy to miss:
  * There is no HP bonus, and Mov is never modified by support level.
  * The support level bonus adds to the class modifiers, so it only applies
    to stats the support's class already grants. In Serenes' own worked
    example an A-support Grandmaster gives +2 Str/Mag/Skl/Spd from level but
    nothing to Lck/Def/Res, because the class row is zero there.

Only raw stats count -- tonics and stat-boosting skills do not feed the
threshold bonus.

Source: Serenes Forest > Awakening > Miscellaneous > Pair Up.
"""
from __future__ import annotations

from typing import Dict

STATS = ("str", "mag", "skl", "spd", "lck", "def", "res", "mov")

# Support unit's class bonus. Omitted entries are zero.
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

SUPPORT_LEVEL_BONUS = {"none": 0, "C": 1, "B": 1, "A": 2, "S": 2}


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
    """Stat bonus the Lead unit receives from its Pair Up partner.

    `support_stats` uses the keys in STATS. HP is ignored by design.
    """
    class_bonus = CLASS_PAIRUP_BONUS.get(support_class, {})
    level = SUPPORT_LEVEL_BONUS.get(support_level, 0)
    out: Dict[str, int] = {}
    for stat in STATS:
        cb = class_bonus.get(stat, 0)
        # Support level lifts the class modifier, but only where one exists,
        # and never for Mov.
        if cb and stat != "mov":
            cb += level
        total = cb + (0 if stat == "mov"
                      else stat_threshold_bonus(support_stats.get(stat, 0)))
        if total:
            out[stat] = total
    return out


def apply_pair_up(lead, support, support_level: str = "none"):
    """Return a copy of `lead` with its partner's Pair Up bonuses applied.

    Call this once when building a Pair; the combat resolver expects stats
    that already include the bonus, exactly as the game's status screen does.
    """
    import copy
    stats = {"str": support.str_, "mag": support.mag, "skl": support.skl,
             "spd": support.spd, "lck": support.lck, "def": support.def_,
             "res": support.res, "mov": 0}
    bonus = pair_up_bonus(stats, support.class_name, support_level)
    boosted = copy.deepcopy(lead)
    boosted.str_ += bonus.get("str", 0)
    boosted.mag += bonus.get("mag", 0)
    boosted.skl += bonus.get("skl", 0)
    boosted.spd += bonus.get("spd", 0)
    boosted.lck += bonus.get("lck", 0)
    boosted.def_ += bonus.get("def", 0)
    boosted.res += bonus.get("res", 0)
    return boosted
