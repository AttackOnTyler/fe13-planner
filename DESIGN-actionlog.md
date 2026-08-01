# The action log — proposed alphabet

Draft for argument, not a decision. Prototype 2's spine.

---

## The one property everything hangs off

**Turn and phase are derived, never stored.**

```
turn  = number of `turn_began` entries
side  = side of the last `turn_began`
```

Prototype 1 stored `battles.phase` in a column, wrote `'player'` to it in two
places and `'enemy'` in none. With the log as the spine that bug cannot be
written: there is no field to forget to update. The same applies to "has this
unit acted" — it is `any(e.actor == unit for e in entries_this_turn)`, not a
`moved` flag that six different routes each had to remember to set.

If a fact can drift, it should be a fold over the log rather than a column.

---

## Entry shape

```
id          monotonic, per battle
seq         position in the log
turn        which turn it belongs to
side        player | enemy | neutral
kind        see below
actor       unit name, or "" for framing entries
payload     kind-specific
source      simulated | observed | authored
created_at
```

### `source` is the field that makes the archive worth keeping

- **`simulated`** — the tool rolled the dice. Planning, "what if I stand here".
- **`observed`** — it happened in your actual game and you entered the result.
- **`authored`** — it came from chapter data (a reinforcement wave arriving).

This is what turns replays into a dataset. Model calibration trains on
`observed` rows only; `simulated` rows are predictions to score *against*
them. Without this distinction the archive is just a pile of the model
agreeing with itself.

---

## The alphabet

### Framing

| kind | payload |
|---|---|
| `battle_started` | chapter ref, ruleset snapshot, master seed |
| `deployed` | `[{unit, tile, partner, support_level, inventory}]` — the prep-phase decision, logged because it *is* a decision |
| `turn_began` | `{n, side}` |
| `phase_ended` | `{side}` |
| `reinforcements_arrived` | `[{enemy, tile}]` — `authored`, driven by chapter data |
| `battle_ended` | `{outcome, turn}` |

### A unit's turn — exactly one entry per unit per turn

`unit_acted` / `enemy_acted` (identical shape; the side differs)

```
actor:  "Chrom"
from:   [1,4]
to:     [2,4]
trades: [ {item, to} ]        # does not end the turn; zero or more
action: one of ↓
```

| action | payload |
|---|---|
| `attack` | `target`, `range`, `strikes: [{by, hit, damage, crit, proc, dual_strike, dual_guard}]` |
| `wait` | — |
| `pair` | `{into}` — the mover rides, the stationary unit leads |
| `separate` | `{partner, to}` |
| `use_item` | `{item, effect}` |
| `staff` | `{target, item, effect}` |
| `interact` | `{object}` — visit, seize, open, unlock |

**`strikes` records what happened, not what should happen.** Every blow that
landed or missed, with its damage and whether a proc fired. That is what makes
a replay exact and model-independent: fix a bug in the resolver tomorrow and
last month's replays still say what actually occurred.

The alternative — storing only a seed and re-simulating — was tempting and is
wrong. It makes the archive worthless the moment the model changes, which is
precisely when you most want to check the model against reality.

### Meta

| kind | payload |
|---|---|
| `rewound` | `{to_turn}` |
| `noted` | `{text}` — attach a reason to a moment |

---

## Rewind is an append, not a truncation

Prototype 1 deleted the log rows after the rewind point. That threw away the
branch — and the branch is data. It is the attempt that went wrong, which is
the most interesting kind.

Proposal: the log is **append-only forever**. `rewound {to_turn}` is an entry.
The fold skips entries superseded by a later rewind when computing *current*
state, but every branch stays on disk and remains queryable. This is how a
chess engine keeps variations, and it is the difference between "I lost Lissa
here" being a memory and being a row.

Cost: the fold is slightly more than `for e in entries`. Worth it.

---

## Legality is one pure function

```
legal_actions(state) -> [Action]
append(log, action)  -> validates against legal_actions, or refuses
```

Prototype 1 had `already_acted` checks scattered across six routes and missed
four of them, which is how pair→separate walked a unit across the board. With
one gate there is one place to be wrong, and one place to test.

The UI's job becomes: render `legal_actions`. A button that should not exist
cannot be rendered, so it cannot be clicked.

**Staging a move never touches the log.** It is a UI-local proposal — exactly
what prototype 1 eventually retrofitted, but here it falls out for free
because the log only accepts committed actions.

---

## Worked example — turn 1 of Premonition

```
1  battle_started   authored   chapter=P seed=4419
2  deployed         authored   Chrom@1,4  Robin@2,3
3  turn_began       —          {n:1, side:player}
4  unit_acted       simulated  Chrom 1,4→2,4  pair {into: Robin}
5  unit_acted       simulated  Robin 2,3→6,3  attack Validar
                                 strikes:[{by:Robin, hit:true, damage:16},
                                          {by:Validar, hit:true, damage:19},
                                          {by:Chrom, dual_strike:true, damage:11}]
6  phase_ended      —          {side: player}
7  turn_began       —          {n:1, side:enemy}
8  enemy_acted      simulated  Validar 12,4→12,4  wait
9  phase_ended      —          {side: enemy}
10 turn_began       —          {n:2, side:player}
```

Read off it, with no stored state anywhere:

- turn = 2, side = player (last `turn_began`)
- Chrom is riding Robin (entry 4, no `separate` since)
- Validar is on 22 HP (fold the `strikes`)
- Robin has acted this turn? No — entry 5 was turn 1
- Rewind to turn 1 = fold entries 1‑3

---

## Open questions

1. **Composite `unit_acted`, or atomic `moved` / `attacked` entries?** I argue
   composite: it matches what the game commits, makes "one action per unit"
   structural, and makes rewind-one-unit clean. Atomic is a more orthodox
   event log but reintroduces the staged-move ambiguity.
2. **Path or just `from`/`to`?** Vanilla FE13 has no zone of control and no
   damage in transit, so destination is sufficient. Storing the full path
   costs little and might matter for a future "did you walk through a threat
   zone" check.
3. **One `enemy_acted` per enemy, or one `enemy_phase` per phase?** I argue
   per enemy, symmetric with the player side — it makes the AI's choices
   individually inspectable, which is what policy calibration needs.
4. **Does `deployed` belong in the battle log or the run log?** It is a
   prep-phase decision that the team builder will want to reason about across
   chapters, which argues for the run.
5. **Where does weapon durability tick?** It is a consequence of `strikes`,
   so it could be derived rather than logged — but only if every weapon's uses
   are known, which they are not yet.
