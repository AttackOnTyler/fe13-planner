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
from .roster import STATS, Roster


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
        }


class Run:
    """One playthrough. Wraps the log; adds the character-sheet fold."""

    def __init__(self, roster: Roster, log: Optional[Log] = None):
        self.roster = roster
        self.log = log or Log()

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
        if not self.roster.knows(name):
            raise IllegalAction(f"{name!r} is not in the roster")
        spec = self.roster.character(name)
        chapter, condition = self.roster.joins_at(name)
        return A.Draft("recruited", name, {
            **draft.payload,
            "level": spec.get("level", 1),
            "class": spec.get("class", ""),
            "stats": dict(spec["stats"]),
            "inventory": list(spec.get("inventory") or ()),
            "equipped": spec.get("equipped"),
            "mov": spec.get("mov", 5),
            "movement_type": spec.get("movement_type", "foot"),
            "condition": condition,
            "joins_chapter": chapter,
        })

    def _validate_run(self, draft) -> None:
        have = self.recruited()
        name = draft.actor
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
            specs.append(spec)
        return specs + chapter.enemy_specs()
