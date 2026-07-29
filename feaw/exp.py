"""Experience, internal level, and level-up resolution.

Formulas from Serenes Forest, Awakening > Miscellaneous > Calculations.
All divisions floor ("any fractions are omitted").

The Lunatic penalty is the one most planners forget: on Lunatic and Lunatic+,
grinding the same enemy 4+ times bleeds a point of damage EXP each time. It
makes "chip with everyone to spread EXP" quietly worse than it looks.
"""
from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Dict, Optional, Tuple

PROMOTION_BONUS = 20
CUMULATIVE_LEVEL_CAP = {"normal": 20, "hard": 30, "lunatic": 50, "lunatic+": 50}

CLASS_EXP_BONUS = {
    "Thief": 20, "Assassin": 20, "Trickster": 20, "Conqueror": 20,
    "Revenant": 80, "Entombed": 80,
    "Troubadour": -10, "Cleric": -10, "Priest": -10,
}
BOSS_BONUS = 20
DEADLORD_EINHERJAR_BONUS = 20

STATS = ("hp", "str", "mag", "skl", "spd", "lck", "def", "res")


def internal_level(displayed_level: int, promoted: bool,
                   cumulative_level: int = 0) -> int:
    return displayed_level + (PROMOTION_BONUS if promoted else 0) + cumulative_level


def apply_second_seal(cumulative_level: int, displayed_level: int,
                      promoted: bool, difficulty: str = "lunatic+") -> int:
    """New cumulative level after using a Second Seal at the given level."""
    gain = (displayed_level + (PROMOTION_BONUS if promoted else 0) - 1) // 2
    cap = CUMULATIVE_LEVEL_CAP.get(difficulty, 50)
    return min(cap, cumulative_level + gain)


def level_difference(enemy_level: int, enemy_promoted: bool,
                     unit_internal_level: int) -> int:
    return (enemy_level + (PROMOTION_BONUS if enemy_promoted else 0)
            - unit_internal_level)


def character_bonus(enemy_class: str = "", is_boss: bool = False,
                    unit_bonus: Optional[int] = None) -> int:
    """Bonus EXP attached to the enemy itself.

    unit_bonus: 20 for Deadlords/Einherjar, 0 for Harvest Scramble non-bosses,
    None when no unit bonus applies.
    """
    class_bonus = CLASS_EXP_BONUS.get(enemy_class, 0)
    boss = BOSS_BONUS if is_boss else 0
    if unit_bonus is not None:
        return min(unit_bonus + class_bonus, unit_bonus) + boss
    return class_bonus + boss


def damage_exp(level_diff: int, times_attacked: int = 1,
               difficulty: str = "lunatic+") -> int:
    """Base EXP for damaging an enemy, before the kill bonus."""
    ld = level_diff
    if ld >= 0:
        base = (31 + ld) // 3
    elif ld == -1:
        base = 10
    else:
        base = max((33 + ld) // 3, 1)
    if difficulty in ("lunatic", "lunatic+"):
        base -= max(times_attacked - 3, 0)
    return max(0, base)


def kill_exp(level_diff: int, char_bonus: int = 0) -> int:
    """Additional EXP for landing the killing blow."""
    ld = level_diff
    if ld >= 0:
        return 20 + ld * 3 + char_bonus
    if ld == -1:
        return 20 + char_bonus
    return max(26 + ld * 3 + char_bonus, 7)


@dataclass
class ExpAward:
    lead: int = 0
    support: int = 0


def award_exp(*, lead_internal_level: int, support_internal_level: Optional[int],
              enemy_level: int, enemy_promoted: bool, enemy_class: str = "",
              enemy_is_boss: bool = False, unit_bonus: Optional[int] = None,
              lead_dealt_damage: bool, support_dealt_damage: bool,
              killed: bool, killer: Optional[str] = None,
              times_attacked: int = 1, difficulty: str = "lunatic+") -> ExpAward:
    """EXP for one engagement, split between the lead and the Dual partner.

    The support unit receives damage EXP scaled by a kill factor of 1.0 when
    it lands the final blow and 0.5 otherwise -- it never receives the kill
    bonus itself. Routing a kill through a Dual Strike is therefore a real
    (if small) way to move EXP onto a bench unit.
    """
    award = ExpAward()
    cb = character_bonus(enemy_class, enemy_is_boss, unit_bonus)

    if lead_dealt_damage:
        ld = level_difference(enemy_level, enemy_promoted, lead_internal_level)
        base = damage_exp(ld, times_attacked, difficulty)
        award.lead = base + (kill_exp(ld, cb) if killed and killer == "lead" else 0)

    if support_dealt_damage and support_internal_level is not None:
        ld_s = level_difference(enemy_level, enemy_promoted, support_internal_level)
        base_s = damage_exp(ld_s, times_attacked, difficulty)
        factor = 1.0 if (killed and killer == "support") else 0.5
        award.support = int(base_s * factor)

    return award


def staff_exp(base_value: int, unit_internal_level: int, promoted: bool,
              difficulty: str = "lunatic+") -> int:
    """Healing/utility EXP. Unpromoted units get nothing extra on Lunatic(+)."""
    exp = base_value - max(unit_internal_level - 5, 0) // 3
    if not promoted:
        exp += {"normal": 8, "hard": 3}.get(difficulty, 0)
    if unit_internal_level in (8, 11):
        exp -= 1
    elif unit_internal_level == 30:
        exp += 1
    return max(0, exp)


# ----------------------------------------------------------------- level ups
def roll_level_up(growths: Dict[str, int], rng: random.Random) -> Dict[str, int]:
    """One level-up. Growths over 100 guarantee a point plus a chance at two."""
    gains: Dict[str, int] = {}
    for stat in STATS:
        g = growths.get(stat, 0)
        gained = g // 100
        if rng.randrange(100) < g % 100:
            gained += 1
        if gained:
            gains[stat] = gained
    return gains


def expected_stats(growths: Dict[str, int], levels: int) -> Dict[str, float]:
    """Average stat gain over N level-ups -- the baseline a unit is 'behind'."""
    return {s: growths.get(s, 0) / 100.0 * levels for s in STATS}


def apply_exp(current_exp: int, gained: int) -> Tuple[int, int]:
    """Returns (new exp remainder, number of levels gained)."""
    total = current_exp + gained
    return total % 100, total // 100
