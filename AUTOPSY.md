# Autopsy of prototype 1

Written before starting prototype 2, from the repository rather than from
memory. Thirteen commits: one inherited (`batman`), twelve mine.

---

## 1. The evidence

**Churn, my twelve commits only:**

| Area | Lines changed | Commits touching it |
|---|---:|---:|
| `web/` | 3139 | 12 of 12 |
| `tests/` | 2066 | 11 |
| `feaw/` | 1393 | 11 |
| docs | 701 | — |
| `sql/` | 234 | 9 |

**Tests:** 100 inherited → 229 now.

**The single most telling number:** `feaw/combat.py`, `feaw/rng.py`,
`feaw/pairup.py` and `feaw/exp.py` were modified in **zero** of twelve
commits. The sourced combat core was correct on arrival and never needed
touching. Every defect lived above it.

**Who found the bugs:**

- *Found by me, in verification scripts:* `demo.py` deleting the live
  database, terrain colours not backfilling, a config `KeyError` on older
  databases, `FE13_DB` frozen at import so all test modules shared one file,
  roster backfill recording only one chapter per character.
- *Found by you, playing it:* navigation dead since the first commit, no way
  to create a second chapter, duplicate units on move, analysis reporting
  nothing useful, move spam in the log, repeat movement in one turn, pair-up
  backwards, reset appearing to do nothing, pair/separate walking a unit
  across the board, exhausted units still acting, phase never swapping.

That split is the whole story. **My verification was strong exactly where I
wrote scripts (the data layer) and absent exactly where a person clicks.**

---

## 2. What went right

**The sourcing discipline held.** Confirmed / provisional / policy-switch
survived twelve commits of pressure. When I needed a number I did not have —
FE13 class bases, Rapier's stats, inventory size, convoy reach — I marked it
provisional or built an editor rather than inventing it. Nothing silently
guessed entered the combat maths. Zero commits touched the resolver.

**The pure-library boundary held.** `combat.py` never imported `db.py`.
`battle.py` takes map objects, mutates them, returns events, and stores
nothing. That is why the core stayed testable while everything above churned.

**Migrations, once they existed.** `db.MIGRATIONS` plus the
`ensure_*`/`backfill_*` functions meant your real database survived seven
schema changes without a rebuild, and I could verify each against a copy of
it. This is the pattern most worth carrying forward wholesale.

**Verifying against your real data, not fixtures.** Copying `fe13.db` and
running against it caught the config `KeyError`, the missing terrain colours
and the single-chapter roster backfill — none of which any fixture would have
produced.

**Behavioural test names.** `test_the_unit_that_moves_is_the_one_that_rides`
made it obvious when a test was asserting a bug. Several were.

---

## 3. What went wrong

### 3.1 I verified endpoints, not the interface

The root cause of most of what you found. My checks POSTed to routes with
`urllib` and reported green. A route returning 200 says nothing about whether
a button is wired to it, whether the form is nested, whether the panel offers
the action, or whether the state it produces is legible.

*Proof:* End turn, Restart and Rewind were reported dead. Driving them with
real clicks showed two working and one absent from the running process — a
diagnosis I could not have reached from the endpoints, and should have reached
days earlier.

### 3.2 I built features, not a model

Twelve commits, each a response to one message: staged moves, pair-up, items,
rewind. Each worked alone. The bugs were all at the seams — pair/separate
having no shared notion of "this unit has acted", movement having no notion of
"committed vs proposed" until you found the leapfrog.

*Proof:* `battles.phase` is written in two places, both setting it to
`'player'`, and nowhere to `'enemy'`. I added a phase column to a machine with
no enemy state. It could never have worked; there was no model to make it
work against.

### 3.3 The web layer accreted logic that should not be there

`web/app.py` was the single largest churn item at 3139 lines changed. The
architecture rule said the web layer "loads a chapter and hands it to the
library" — but `battle_state`, `play_cells`, `commit_move`, `persist_state`
and `already_acted` are all game logic sitting in a Flask module, untestable
except through HTTP.

### 3.4 I let you be the test suite

You reported the majority of behavioural defects. Each was findable in under a
minute by playing one turn. I optimised for "the suite is green" over "the
thing works", and the suite was green through every one of them.

### 3.5 Big commits

Averaging ~600 lines changed across four to six areas each. Hard to review,
hard to roll back, and they let a wrong decision (pair-up direction) ship
alongside five right ones.

### 3.6 Tests that encoded the bug

When I fixed pair-up direction, five tests failed *because they asserted the
broken behaviour*. Written after the code, from the code, they documented what
it did rather than what it should do. Two more asserted Frederick's Def for a
Pair Up bonus that a Lord grants to Spd — they would have passed by accident
of the class table.

---

## 4. The rule each failure implies

| Failure | Rule for prototype 2 |
|---|---|
| Verified endpoints, not UI | Nothing is "done" until a turn has been played through the real interface with clicks |
| Features without a model | Agree the state model and interaction shape before writing code |
| Logic in the web layer | Game rules live in the library; the web layer renders and routes, nothing else |
| You found the bugs | I play the change before reporting it |
| Big commits | One change, verified, handed back |
| Tests written from the code | For a reported bug, the failing test comes first |

---

## 5. The thing prototype 1 never decided

It began as a **verifier** — freeze a position, Monte Carlo the enemy phase.
The README is explicit that search was out of scope and verification was the
product.

Then it grew a live battle. Those are different tools with different state
models, and I never chose between them:

- A **verifier** holds one immutable position and answers questions about it.
  No turns, no phases, no "who has acted".
- A **game state tracker** holds a mutable timeline and needs all of that.

The turn/phase confusion, the staged-move retrofit, the pair/separate seam and
the decorative phase column are all the same wound: a timeline bolted onto
something designed to hold a snapshot.

**This is the first thing to decide for prototype 2**, and it is a design
question rather than a coding one.

---

## 6. Open questions for prototype 2

Not decisions — things to talk through.

1. **Is v2 a game state tracker that can analyse, or an analyser that can
   replay?** Everything else follows from this.
2. **What is the unit of state?** Prototype 1 had chapter setup, battle,
   battle_units, snapshots, pending move, run, character, unit_snapshots,
   inventories — nine places state lived, invented one at a time. A single
   explicit model, agreed up front, would have prevented most seam bugs.
3. **Is an immutable action log the right spine?** Rewind, undo, position
   history, calibration and AI logging were four separate mechanisms that all
   wanted the same thing: an ordered list of what happened, replayable from
   the start. One log could serve all four.
4. **How much of `feaw/` carries over?** My recommendation is the sourced
   maths verbatim — it is the asset. But you chose a full restart, so this is
   worth arguing rather than assuming.
5. **What is the smallest thing that is genuinely useful?** Prototype 1 could
   do a great deal and was pleasant at none of it. One chapter, one turn,
   played end to end and *good*, beats twelve features with seams.
6. **How do we keep the sourcing discipline without it slowing entry?** It
   worked, and the editors it forced (terrain, weapons, items, roster) were
   good outcomes. Worth keeping deliberately rather than by accident.
