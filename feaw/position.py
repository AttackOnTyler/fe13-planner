"""Canonical position serialisation and a recorded-outcome store.

A NOTE ON THE STOCKFISH ANALOGY. Stockfish does not derive win probability
from recorded games -- its strength is search plus an evaluation function.
The thing that *does* work the way you described is an opening book or a
position explorer: a table keyed by position, holding what actually happened
from there. That is the right model here, and it fits Lunatic+ unusually
well, because soft-resetting means you replay the same position dozens of
times. Your own reset history is the dataset. Nobody else's is needed.

So this module gives you:
  * a canonical, deterministic string for a mid-map position (FEN-like),
  * two hashes -- exact, and a bucketed one that lets near-identical
    positions share statistics,
  * a store that answers "from this position, how often did the chapter get
    cleared, and how often did I lose someone?"

The bucketed hash matters. Exact HP will almost never repeat across resets,
so an exact-only index would never accumulate more than one sample per key.
Bucketing HP into fractions of maximum makes positions that are tactically
the same collide on purpose.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

FORMAT_VERSION = "fe13pos/1"

# Fraction-of-max HP buckets. Coarse on purpose: what matters tactically is
# "can be one-rounded", not whether a unit is on 17 or 18 HP.
HP_BUCKETS = (0.0, 0.25, 0.5, 0.75, 1.0)


def _bucket(current: int, maximum: int) -> int:
    if maximum <= 0:
        return 0
    frac = current / maximum
    for i, edge in enumerate(HP_BUCKETS):
        if frac <= edge:
            return i
    return len(HP_BUCKETS) - 1


@dataclass
class PositionUnit:
    name: str
    x: int
    y: int
    hp: int
    hp_max: int
    class_name: str = ""
    partner: str = ""
    support_level: str = "none"
    weapon: str = ""
    skills: Sequence[str] = field(default_factory=tuple)

    def token(self, bucketed: bool = False) -> str:
        hp = _bucket(self.hp, self.hp_max) if bucketed else self.hp
        skills = "+".join(sorted(self.skills))
        return (f"{self.name}:{self.x},{self.y}:{hp}:{self.class_name}"
                f":{self.partner}:{self.support_level}:{self.weapon}:{skills}")


@dataclass
class Position:
    """Everything that determines what happens next, and nothing else."""
    chapter: str
    turn: int
    phase: str = "player"           # player | enemy
    difficulty: str = "lunatic+"
    reroll_id: int = 0
    players: Sequence[PositionUnit] = field(default_factory=tuple)
    enemies: Sequence[PositionUnit] = field(default_factory=tuple)
    objects_open: Sequence[str] = field(default_factory=tuple)  # visited/opened
    gold: int = 0

    def serialise(self, bucketed: bool = False) -> str:
        """Deterministic string. Ordering is canonicalised, not incidental."""
        head = (f"{FORMAT_VERSION}|ch={self.chapter}|t={self.turn}"
                f"|ph={self.phase}|d={self.difficulty}")
        # Players sort by name: identity is stable across resets.
        ps = "|".join(u.token(bucketed) for u in sorted(self.players,
                                                        key=lambda u: u.name))
        # Enemies are interchangeable, so sort by position then description.
        es = "|".join(sorted(u.token(bucketed) for u in self.enemies))
        objs = "+".join(sorted(self.objects_open))
        gold = "" if bucketed else f"|g={self.gold}"
        return f"{head}{gold}|P[{ps}]|E[{es}]|O[{objs}]"

    def exact_hash(self) -> str:
        return hashlib.sha1(self.serialise(False).encode()).hexdigest()[:16]

    def bucket_hash(self) -> str:
        """Shared by positions that are tactically the same."""
        return hashlib.sha1(self.serialise(True).encode()).hexdigest()[:16]

    def to_json(self) -> str:
        return json.dumps({
            "chapter": self.chapter, "turn": self.turn, "phase": self.phase,
            "difficulty": self.difficulty, "reroll_id": self.reroll_id,
            "gold": self.gold, "objects_open": list(self.objects_open),
            "players": [u.__dict__ for u in self.players],
            "enemies": [u.__dict__ for u in self.enemies],
        }, sort_keys=True)

    @classmethod
    def from_json(cls, blob: str) -> "Position":
        d = json.loads(blob)
        return cls(
            chapter=d["chapter"], turn=d["turn"], phase=d["phase"],
            difficulty=d.get("difficulty", "lunatic+"),
            reroll_id=d.get("reroll_id", 0), gold=d.get("gold", 0),
            objects_open=tuple(d.get("objects_open", ())),
            players=tuple(PositionUnit(**u) for u in d["players"]),
            enemies=tuple(PositionUnit(**u) for u in d["enemies"]),
        )


def from_map_state(chapter: str, turn: int, players, enemies,
                   phase: str = "player", **kw) -> Position:
    """Build a Position from ai.UnitOnMap / threat.EnemyOnMap lists."""
    def conv(entry, name=None):
        lead = entry.pair.lead
        partner = entry.pair.support
        return PositionUnit(
            name=name or getattr(entry, "name", None) or getattr(
                entry, "label", "") or lead.name,
            x=entry.pos[0], y=entry.pos[1], hp=lead.hp, hp_max=lead.hp_max,
            class_name=lead.class_name, partner=partner.name if partner else "",
            support_level=entry.pair.level, weapon=lead.weapon.name,
            skills=tuple(sorted(lead.skills)))
    return Position(chapter=chapter, turn=turn, phase=phase,
                    players=tuple(conv(p) for p in players),
                    enemies=tuple(conv(e) for e in enemies), **kw)


# ------------------------------------------------------------------- store
OUTCOMES = ("cleared", "unit_lost", "reset", "abandoned")


@dataclass
class PositionStats:
    samples: int = 0
    cleared: int = 0
    unit_lost: int = 0
    reset: int = 0
    mean_turns_to_clear: Optional[float] = None
    lost_units: Dict[str, int] = field(default_factory=dict)

    @property
    def clear_rate(self) -> float:
        return self.cleared / self.samples if self.samples else 0.0

    @property
    def loss_rate(self) -> float:
        return self.unit_lost / self.samples if self.samples else 0.0

    def summary(self) -> str:
        if not self.samples:
            return "no history from this position"
        worst = max(self.lost_units.items(), key=lambda kv: kv[1])[0] \
            if self.lost_units else None
        s = (f"{self.samples} attempts, {self.clear_rate*100:.0f}% cleared, "
             f"{self.loss_rate*100:.0f}% lost someone")
        if worst:
            s += f" (usually {worst})"
        return s


class PositionStore:
    """Records what happened from each position, and reads it back."""

    def __init__(self, con: sqlite3.Connection):
        self.con = con

    def record(self, position: Position, outcome: str, *,
               turns_to_clear: Optional[int] = None,
               unit_lost: str = "", note: str = "") -> None:
        if outcome not in OUTCOMES:
            raise ValueError(f"outcome must be one of {OUTCOMES}")
        self.con.execute(
            "INSERT OR IGNORE INTO positions "
            "(exact_hash, bucket_hash, chapter, turn, phase, blob) "
            "VALUES (?,?,?,?,?,?)",
            (position.exact_hash(), position.bucket_hash(), position.chapter,
             position.turn, position.phase, position.to_json()))
        self.con.execute(
            "INSERT INTO position_outcomes "
            "(exact_hash, bucket_hash, outcome, turns_to_clear, unit_lost, note) "
            "VALUES (?,?,?,?,?,?)",
            (position.exact_hash(), position.bucket_hash(), outcome,
             turns_to_clear, unit_lost, note))
        self.con.commit()

    def stats(self, position: Position, exact: bool = False) -> PositionStats:
        """History from this position. Bucketed by default -- see module docs."""
        col = "exact_hash" if exact else "bucket_hash"
        key = position.exact_hash() if exact else position.bucket_hash()
        rows = self.con.execute(
            f"SELECT outcome, turns_to_clear, unit_lost FROM position_outcomes "
            f"WHERE {col} = ?", (key,)).fetchall()
        st = PositionStats(samples=len(rows))
        clear_turns: List[int] = []
        for outcome, turns, lost in rows:
            if outcome == "cleared":
                st.cleared += 1
                if turns is not None:
                    clear_turns.append(turns)
            elif outcome == "unit_lost":
                st.unit_lost += 1
                if lost:
                    st.lost_units[lost] = st.lost_units.get(lost, 0) + 1
            elif outcome == "reset":
                st.reset += 1
        if clear_turns:
            st.mean_turns_to_clear = sum(clear_turns) / len(clear_turns)
        return st

    def similar(self, position: Position, limit: int = 10
                ) -> List[Tuple[str, int, int]]:
        """Other recorded positions from the same chapter and turn."""
        return self.con.execute(
            "SELECT p.bucket_hash, p.turn, COUNT(o.id) "
            "FROM positions p LEFT JOIN position_outcomes o "
            "  ON o.bucket_hash = p.bucket_hash "
            "WHERE p.chapter = ? AND p.bucket_hash != ? "
            "GROUP BY p.bucket_hash ORDER BY p.turn LIMIT ?",
            (position.chapter, position.bucket_hash(), limit)).fetchall()
