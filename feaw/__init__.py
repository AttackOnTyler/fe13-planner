"""FE13 Lunatic+ plan verifier — the pure library.

Nothing in here imports Flask, and `combat.py` never imports `db.py`. The
resolver is pure and testable; the database and the web layer are details that
sit above it. Import the submodules you need:

    from feaw import analysis, threat, ai
    from feaw.entities import Combatant, Pair, Weapon, Config

Submodules are deliberately *not* eagerly imported here. `db` pulls in sqlite3
and reads `sql/`, and a caller that only wants the combat maths should not pay
for that.
"""
from __future__ import annotations

__all__ = [
    "ai", "analysis", "combat", "db", "entities", "exp", "pairup",
    "position", "rng", "targets", "team", "threat",
]

__version__ = "0.1.0"
