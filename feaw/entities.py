"""Plain data objects the combat resolver operates on.

Formulas sourced from Serenes Forest's Awakening calculations and dual-system
pages (credited to the FEA 2ch strategy wiki).

Note: "Any fractions are omitted" -- Awakening floors after each bracketed
expression, not per term. That is why hit is floor((Skl*3 + Lck)/2) and not
Skl*1.5 + Lck*0.5; the two disagree by a point on odd stat lines.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, Optional, Sequence

# Sword > Axe > Lance > Sword. Key is (attacker wtype, defender wtype).
TRIANGLE = {
    ("sword", "axe"): 1, ("axe", "sword"): -1,
    ("axe", "lance"): 1, ("lance", "axe"): -1,
    ("lance", "sword"): 1, ("sword", "lance"): -1,
}

# The triangle effect scales with the *advantaged* side's weapon rank.
# rank -> (attack swing, hit swing)
TRIANGLE_BY_RANK = {
    "E": (0, 5), "D": (0, 5), "C": (0, 10), "B": (1, 10), "A": (1, 15),
    "S": (1, 15),          # characters cap at A; enemies are given A-rank
}

# Weapon rank bonus for wielding a matching weapon at C or better.
# Cancelled entirely when the opponent has weapon triangle advantage.
WEAPON_RANK_BONUS = {
    "sword": {"C": (1, 0), "B": (2, 0), "A": (3, 0), "S": (3, 0)},
    "lance": {"C": (1, 0), "B": (1, 5), "A": (2, 5), "S": (2, 5)},
    "bow":   {"C": (1, 0), "B": (1, 5), "A": (2, 5), "S": (2, 5)},
    "tome":  {"C": (1, 0), "B": (1, 5), "A": (2, 5), "S": (2, 5)},
    "axe":   {"C": (0, 5), "B": (0, 10), "A": (1, 10), "S": (1, 10)},
}

PHYSICAL_WTYPES = {"sword", "lance", "axe", "bow", "stone", "beaststone", "dagger"}

# Dual Support: total support rank 0..12 -> (hit, avoid, crit, crit avoid).
SUPPORT_BONUS = {
    0:  (0, 0, 0, 0),
    1:  (10, 0, 0, 0),    2:  (10, 10, 0, 0),   3:  (10, 10, 0, 10),
    4:  (10, 10, 10, 10), 5:  (15, 10, 10, 10), 6:  (15, 15, 10, 10),
    7:  (15, 15, 10, 15), 8:  (15, 15, 15, 15), 9:  (20, 15, 15, 15),
    10: (20, 20, 15, 15), 11: (20, 20, 15, 20), 12: (20, 20, 20, 20),
}
SUPPORT_LEVEL_RANK = {"none": 1, "C": 2, "B": 3, "A": 4, "S": 5}
DUAL_STRIKE_SUPPORT_BONUS = {"none": 20, "C": 30, "B": 40, "A": 50, "S": 60}
DUAL_GUARD_SUPPORT_BONUS = {"none": 0, "C": 2, "B": 5, "A": 7, "S": 10}

# Only one offensive proc skill may fire per attack; highest priority wins.
PROC_PRIORITY = ["Lethality", "Aether", "Astra", "Sol", "Luna", "Ignis", "Vengeance"]
PROC_RATE_DIVISOR = {"Lethality": 4.0, "Aether": 2.0, "Astra": 2.0,
                     "Sol": 1.0, "Luna": 1.0, "Ignis": 2.0, "Vengeance": 2.0}

DEFAULT_CONFIG = {
    "double.spd_threshold": 5.0,
    "crit.multiplier": 3.0,
    "effective.multiplier": 3.0,
    "dual_strike.stat_div": 4.0,
    "dual_guard.stat_div": 4.0,
    "dual_strike.plus_skill_bonus": 10.0,
    "dual_guard.plus_skill_bonus": 10.0,
    "dual_support.plus_skill_rank_bonus": 4.0,
    "support.max_rank": 12.0,
    "dual_strike.max_per_fight": 4.0,
    # Modelling choices, mirrored from seed.sql. They live here as well so the
    # library runs with no database at all, AND so a database created before a
    # key existed does not KeyError on it -- seed.sql only runs for a brand-new
    # file, which makes it the wrong place for a value to live exclusively.
    "assume.pavise_gates_on_melee": 1.0,
    "assume.aegis_gates_on_ranged": 1.0,
    "assume.lplus_skills_per_enemy": 2.0,
    "assume.inventory_slots": 5.0,
    "assume.convoy_access_anywhere": 1.0,
}


class Config(dict):
    """Tunable constants. Missing keys fall back to DEFAULT_CONFIG."""

    def __init__(self, overrides: Optional[dict] = None):
        super().__init__(DEFAULT_CONFIG)
        if overrides:
            self.update(overrides)

    def f(self, key: str) -> float:
        return float(self[key])


DIFFICULTIES = ("normal", "hard", "lunatic", "lunatic+")
MODES = ("classic", "casual")


@dataclass(frozen=True)
class Ruleset:
    """Which game you are actually playing.

    This is a property of a playthrough, not of a chapter, which is why it
    lives on the `runs` row rather than on `chapters`. It decides three things
    the rest of the library cannot infer:

      * whether enemies draw Lunatic+ skills at all (they only do on
        Lunatic+, which unlocks after clearing Lunatic),
      * whether the Lunatic damage-EXP penalty applies (Lunatic *and*
        Lunatic+ -- see exp.damage_exp),
      * whether a lost unit is lost (Classic) or returns (Casual).

    `dlc_owned` is recorded but deliberately gates nothing in the combat
    maths, because DLC changes what is *available* -- classes, items, gold and
    grinding maps -- not how an engagement resolves. It is an input to the
    routing layer, which does not exist yet.
    """
    difficulty: str = "lunatic+"
    mode: str = "classic"
    dlc_owned: bool = False

    @property
    def lunatic_plus(self) -> bool:
        return self.difficulty == "lunatic+"

    @property
    def skills_drawn_per_enemy(self) -> int:
        """How many skills each enemy redraws on a soft reset.

        Zero outside Lunatic+. That does NOT mean enemies have no skills --
        bosses carry fixed ones, and generic promoted enemies carry class
        skills. What disappears is the *draw*, and with it the reroll space
        that makes `enemy_skill_rolls.reroll_id` worth storing.
        """
        return 2 if self.lunatic_plus else 0

    @property
    def has_exp_penalty(self) -> bool:
        """Damage EXP drops after repeated hits on Lunatic and Lunatic+."""
        return self.difficulty in ("lunatic", "lunatic+")

    def label(self) -> str:
        bits = [self.difficulty.title().replace("+", "+"), self.mode]
        if self.dlc_owned:
            bits.append("DLC")
        return " · ".join(bits)


@dataclass
class Weapon:
    name: str = "Unarmed"
    wtype: str = "none"
    mt: int = 0
    hit: int = 0
    crit: int = 0
    min_range: int = 1
    max_range: int = 1
    is_magic: bool = False      # targets Res; the Levin Sword is a magic sword
    is_brave: bool = False
    effective: frozenset = frozenset()

    @property
    def is_melee_physical(self) -> bool:
        return (self.wtype in PHYSICAL_WTYPES and not self.is_magic
                and self.max_range == 1)


@dataclass
class Combatant:
    """One unit, in either the lead or the support slot of a pair."""
    name: str
    hp_max: int
    hp: int
    str_: int = 0
    mag: int = 0
    skl: int = 0
    spd: int = 0
    lck: int = 0
    def_: int = 0
    res: int = 0
    weapon: Weapon = field(default_factory=Weapon)
    skills: frozenset = frozenset()
    ranks: Dict[str, str] = field(default_factory=dict)   # {"sword": "B"}
    tags: frozenset = frozenset()          # mounted, flying, armored, dragon, beast
    terrain_def: int = 0
    terrain_avo: int = 0
    level: int = 1
    internal_level: int = 1
    promoted: bool = False
    is_boss: bool = False
    class_name: str = ""

    @property
    def alive(self) -> bool:
        return self.hp > 0

    def rank_in(self, wtype: str) -> str:
        return self.ranks.get(wtype, "E")

    def has(self, skill: str) -> bool:
        return skill in self.skills

    # Awakening removed weapon weight entirely: attack speed IS Speed.
    @property
    def attack_speed(self) -> int:
        return self.spd

    def base_hit(self) -> int:
        return self.weapon.hit + (self.skl * 3 + self.lck) // 2

    def base_avoid(self) -> int:
        return (self.spd * 3 + self.lck) // 2 + self.terrain_avo

    def base_crit(self) -> int:
        return self.weapon.crit + self.skl // 2

    def defence_against(self, weapon: Weapon) -> int:
        # Terrain bonus applies to whichever stat is being targeted.
        stat = self.res if weapon.is_magic else self.def_
        return stat + self.terrain_def


@dataclass
class Pair:
    """A lead unit, its Dual partner, and any other adjacent allies.

    `level` is the support level with the Dual partner specifically.
    `adjacent_levels` are the support levels of *other* adjacent allies, which
    feed the Dual Support stat bonus but not Dual Strike/Guard.
    """
    lead: Combatant
    support: Optional[Combatant] = None
    level: str = "none"
    adjacent_levels: Sequence[str] = ()

    @property
    def has_partner(self) -> bool:
        return self.support is not None and self.support.alive

    def support_rank(self, cfg: Config) -> int:
        """Total support rank, 0 when fighting alone, capped at 12."""
        rank = 0
        if self.has_partner:
            rank += SUPPORT_LEVEL_RANK.get(self.level, 1)
        for lvl in self.adjacent_levels:
            rank += SUPPORT_LEVEL_RANK.get(lvl, 1)
        if rank and (self.lead.has("Dual Support+")
                     or (self.support and self.support.has("Dual Support+"))):
            rank += int(cfg.f("dual_support.plus_skill_rank_bonus"))
        return min(int(cfg.f("support.max_rank")), rank)

    def _bonus(self, cfg: Config, idx: int) -> int:
        return SUPPORT_BONUS[self.support_rank(cfg)][idx]

    def support_hit(self, cfg: Config) -> int:
        return self._bonus(cfg, 0)

    def support_avoid(self, cfg: Config) -> int:
        return self._bonus(cfg, 1)

    def support_crit(self, cfg: Config) -> int:
        return self._bonus(cfg, 2)

    def support_crit_avoid(self, cfg: Config) -> int:
        return self._bonus(cfg, 3)

    def dual_strike_rate(self, cfg: Config) -> int:
        """(combined Skill / 4) + support bonus + 10 if Dual Strike+."""
        if not self.has_partner:
            return 0
        rate = (int((self.lead.skl + self.support.skl) // cfg.f("dual_strike.stat_div"))
                + DUAL_STRIKE_SUPPORT_BONUS.get(self.level, 20))
        if self.lead.has("Dual Strike+") or self.support.has("Dual Strike+"):
            rate += int(cfg.f("dual_strike.plus_skill_bonus"))
        return max(0, min(100, rate))

    def dual_guard_rate(self, cfg: Config, incoming: Weapon) -> int:
        """(combined Def or Res / 4) + support bonus + 10 if Dual Guard+.

        Resistance is used against magical attacks, Defence against physical.
        """
        if not self.has_partner:
            return 0
        if incoming.is_magic:
            combined = self.lead.res + self.support.res
        else:
            combined = self.lead.def_ + self.support.def_
        rate = (int(combined // cfg.f("dual_guard.stat_div"))
                + DUAL_GUARD_SUPPORT_BONUS.get(self.level, 0))
        if self.lead.has("Dual Guard+") or self.support.has("Dual Guard+"):
            rate += int(cfg.f("dual_guard.plus_skill_bonus"))
        return max(0, min(100, rate))
