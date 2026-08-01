"""A run: the second fold over the same log.

`fe2.log.replay` folds entries into a battle position. This folds the same
entries into character sheets -- who you have, what they have become, what
they are carrying. One log, two projections, which is the whole reason the
log is the spine rather than a side-effect of some other store.

Nothing here is stored. A character's Speed is the recruitment baseline plus
every recorded level-up and class change, computed on read. That is what makes
"what was Chrom at level 12" answerable at all, and what makes a mis-entered
level-up a one-entry correction rather than a patch to a stats row that has
already been copied somewhere else.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

from . import actions as A
from .log import Entry, IllegalAction, Log
from .avatar import (GENDERS as AV_GENDERS, AvatarConfig, AvatarError,
                     apply_asset_flaw, load_avatar)
from .roster import STATS, Roster
from .state import COMBAT_STATS


@dataclass
class CharacterSheet:
    name: str
    level: int
    class_name: str
    stats: Dict[str, int]
    inventory: List[str] = field(default_factory=list)
    equipped: Optional[str] = None
    mov: int = 5
    movement_type: str = "foot"
    reach: Tuple[int, ...] = ()
    # Weapon ranks, {"tome": "C"}. Empty until entered -- the forecast treats
    # an absent rank as E and says on `unmodelled` that it did.
    ranks: Dict[str, str] = field(default_factory=dict)
    # Character growth rates, before class growths are added. Carried so the
    # Avatar's Asset/Flaw shift has somewhere to land; nothing rolls them yet.
    growths: Dict[str, int] = field(default_factory=dict)
    # Levels gained across every class. Displayed level resets on promotion;
    # EXP does not care, so the total is kept separately.
    total_levels: int = 1

    def deploy_spec(self) -> Dict[str, Any]:
        """This character as a `deployed` spec the battle log accepts."""
        return {
            "unit": self.name,
            "hp": self.stats.get("hp", 0),
            "hp_max": self.stats.get("hp", 0),
            "mov": self.mov,
            "movement_type": self.movement_type,
            "reach": self.reach,
            # The folded stat line, not the recruitment baseline: what walks
            # onto the map is what this character has grown into. `hp` is left
            # out because `hp_max` above is already carrying it.
            "stats": {k: self.stats[k] for k in COMBAT_STATS
                      if k in self.stats},
            "weapon": self.equipped or "",
            "ranks": dict(self.ranks),
            # Pair Up keys off the RIDER's class, so it travels with every
            # unit rather than only with whoever happens to be leading.
            "class_name": self.class_name,
        }


class Run:
    """One playthrough. Wraps the log; adds the character-sheet fold."""

    # The roster slot the Avatar is authored under, whatever the run calls it.
    AVATAR_SLOT = "Avatar"

    def __init__(self, roster: Roster, log: Optional[Log] = None,
                 avatar_table=None):
        self.roster = roster
        self.log = log or Log()
        self.avatar_table = avatar_table or load_avatar()

    def avatar(self) -> Optional[AvatarConfig]:
        """What this run created, folded. None until it has been created."""
        for e in self._entries():
            if e.kind == "avatar_created":
                return AvatarConfig(name=e.actor, gender=e.payload["gender"],
                                    asset=e.payload["asset"],
                                    flaw=e.payload["flaw"])
        return None

    # ------------------------------------------------------------ writing
    def append(self, draft, source: str = "simulated") -> Entry:
        if draft.kind in A.RUN_KINDS:
            draft = self._prepare_draft(draft)
            self._validate_run(draft)
        return self.log.append(draft, source=source)

    def _prepare_draft(self, draft):
        """Stamp the authored baseline onto a recruitment entry."""
        if draft.kind != "recruited":
            return draft
        name = draft.actor
        config = self.avatar()
        # The Avatar is authored under a fixed slot but answers to whatever
        # the run named it, so the lookup is redirected rather than the
        # roster being rewritten per run.
        key = self.AVATAR_SLOT if (config and config.name == name) else name
        if not self.roster.knows(key):
            if key == name and self.roster.knows(self.AVATAR_SLOT)                     and config is None:
                raise IllegalAction(
                    f"{name!r} is not in the roster; if this is the Avatar, "
                    f"it has to be created first")
            raise IllegalAction(f"{name!r} is not in the roster")
        spec = self.roster.character(key)
        chapter, condition = self.roster.joins_at(key)
        stats = dict(spec["stats"])
        growths = dict(spec.get("growths") or {})
        if config is not None and key == self.AVATAR_SLOT:
            stats, growths = apply_asset_flaw(
                self.avatar_table, stats, growths,
                asset=config.asset, flaw=config.flaw)
        return A.Draft("recruited", name, {
            **draft.payload,
            "level": spec.get("level", 1),
            "class": spec.get("class", ""),
            "stats": stats,
            "growths": growths,
            "inventory": list(spec.get("inventory") or ()),
            "equipped": spec.get("equipped"),
            "mov": spec.get("mov", 5),
            "ranks": dict(spec.get("ranks") or {}),
            "movement_type": spec.get("movement_type", "foot"),
            "condition": condition,
            "joins_chapter": chapter,
        })

    def _validate_run(self, draft) -> None:
        have = self.recruited()
        name = draft.actor
        if draft.kind == "avatar_created":
            if self.avatar() is not None:
                raise IllegalAction(
                    "this run has already created its Avatar")
            gender = draft.payload["gender"]
            if gender not in AV_GENDERS:
                raise IllegalAction(
                    f"{gender!r} is not a gender; expected one of "
                    f"{', '.join(AV_GENDERS)}")
            try:
                apply_asset_flaw(self.avatar_table, {}, {},
                                 asset=draft.payload["asset"],
                                 flaw=draft.payload["flaw"])
            except AvatarError as exc:
                raise IllegalAction(str(exc)) from exc
            return
        if draft.kind == "recruited":
            if name in have:
                raise IllegalAction(f"{name} has already been recruited")
            declared = draft.payload["joins_chapter"]
            asked = draft.payload.get("chapter")
            if declared and asked and declared != asked:
                raise IllegalAction(
                    f"{name} joins in chapter {declared}, not {asked}")
            return
        if draft.kind == "corrected":
            return
        if name not in have:
            raise IllegalAction(f"{name} is not recruited yet")
        if draft.kind == "support_grew":
            partner = draft.payload["partner"]
            if partner not in have:
                raise IllegalAction(f"{partner} is not recruited yet")
            if partner == name:
                raise IllegalAction(f"{name} cannot support themselves")
            to = draft.payload["to"]
            current = self.support_level(name, partner)
            order = A.SUPPORT_ORDER
            if to not in order[1:]:
                raise IllegalAction(
                    f"{to!r} is not a support rank; expected one of "
                    f"{', '.join(order[1:])}")
            if order.index(to) != order.index(current) + 1:
                raise IllegalAction(
                    f"{name} and {partner} are at {current}; the next rank "
                    f"is {order[order.index(current) + 1]}, not {to}")
            return
        if draft.kind == "equipped":
            sheet = self.sheet(name)
            if draft.payload["item"] not in sheet.inventory:
                raise IllegalAction(
                    f"{name} is not holding {draft.payload['item']!r}")

    # ------------------------------------------------------------ reading
    def _entries(self) -> List[Entry]:
        """Run entries with corrections applied, in order.

        A `corrected` entry replaces an earlier one's payload. Applied here
        rather than at write time so the original stays in the log and the
        mistake stays visible.
        """
        fixes: Dict[int, Dict[str, Any]] = {}
        for e in self.log.entries:
            if e.kind == "corrected":
                seq = e.payload.get("seq")
                patch = {k: v for k, v in e.payload.items() if k != "seq"}
                fixes[seq] = {**fixes.get(seq, {}), **patch}
        out = []
        for e in self.log.entries:
            if e.kind not in A.RUN_KINDS or e.kind == "corrected":
                continue
            if e.seq in fixes:
                e = Entry(e.seq, e.kind, e.turn, e.side, e.actor, e.source,
                          {**e.payload, **fixes[e.seq]})
            out.append(e)
        return out

    def support_level(self, a: str, b: str) -> str:
        """Their support rank, folded. Symmetric, and none until it is not."""
        level = "none"
        for e in self._entries():
            if e.kind != "support_grew":
                continue
            pair = {e.actor, e.payload["partner"]}
            if pair == {a, b}:
                level = e.payload["to"]
        return level

    def recruited(self) -> List[str]:
        return [e.actor for e in self._entries() if e.kind == "recruited"]

    def sheet(self, name: str) -> CharacterSheet:
        return self._fold(name, stop_at_level=None)

    def sheet_at(self, name: str, *, level: int) -> CharacterSheet:
        """The sheet as it was when this character reached `level`.

        The question the stat prefill actually asks, answered by folding a
        prefix rather than by having stored it at the time.
        """
        return self._fold(name, stop_at_level=level)

    def _fold(self, name: str, stop_at_level: Optional[int]) -> CharacterSheet:
        sheet: Optional[CharacterSheet] = None
        for e in self._entries():
            if e.actor != name:
                continue
            if e.kind == "recruited":
                p = e.payload
                sheet = CharacterSheet(
                    name=name, level=p["level"], class_name=p["class"],
                    stats={k: int(p["stats"].get(k, 0)) for k in STATS},
                    inventory=list(p["inventory"]), equipped=p["equipped"],
                    mov=p["mov"], movement_type=p["movement_type"],
                    ranks=dict(p.get("ranks") or {}),
                    growths=dict(p.get("growths") or {}),
                    total_levels=p["level"])
                sheet.reach = self.roster.reach_of(sheet.equipped)
            elif sheet is None:
                continue
            elif e.kind == "level_up":
                if stop_at_level is not None and sheet.level >= stop_at_level:
                    break
                sheet.level += 1
                sheet.total_levels += 1
                for stat, gain in e.payload["gains"].items():
                    sheet.stats[stat] = sheet.stats.get(stat, 0) + int(gain)
            elif e.kind == "class_changed":
                sheet.class_name = e.payload["to"]
                for stat, gain in e.payload["gains"].items():
                    sheet.stats[stat] = sheet.stats.get(stat, 0) + int(gain)
                if e.payload.get("resets_level"):
                    sheet.level = 1
            elif e.kind == "item_gained":
                sheet.inventory.append(e.payload["item"])
            elif e.kind == "item_lost":
                item = e.payload["item"]
                if item in sheet.inventory:
                    sheet.inventory.remove(item)
                if sheet.equipped == item:
                    sheet.equipped = None
                    sheet.reach = ()
            elif e.kind == "equipped":
                sheet.equipped = e.payload["item"]
                sheet.reach = self.roster.reach_of(sheet.equipped)
        if sheet is None:
            raise IllegalAction(f"{name} is not recruited yet")
        return sheet

    # -------------------------------------------------------- preparation
    def prepare(self, chapter, names: Sequence[str]) -> List[Dict[str, Any]]:
        """The preparation screen: your characters onto the map's spawns.

        The run supplies who and what they are; the chapter supplies where
        they may stand and which enemies are there. Neither knows the other's
        business, which is the whole point of keeping them apart.
        """
        from .chapter import ChapterError

        have = self.recruited()
        missing = [n for n in names if n not in have]
        if missing:
            raise IllegalAction(
                f"not recruited yet: {', '.join(missing)}")
        tiles = chapter.spawn_tiles()
        if len(names) > len(tiles):
            raise ChapterError(
                f"chapter {chapter.number} has {len(tiles)} spawn points, "
                f"asked to deploy {len(names)}")
        specs = []
        for i, name in enumerate(names):
            spec = self.sheet(name).deploy_spec()
            spec["side"] = "player"
            spec["tile"] = tiles[i]
            # Only the levels between units actually on this map. A support
            # with someone left at home cannot affect this battle, and
            # carrying it would make the entry a copy of the whole run.
            spec["supports"] = {
                other: self.support_level(name, other)
                for other in names
                if other != name and self.support_level(name, other) != "none"}
            specs.append(spec)
        return specs + chapter.enemy_specs()
