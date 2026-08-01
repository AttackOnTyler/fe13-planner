# The action log — the spine of prototype 2

Decided: composite entries, full path, one entry per enemy. The two questions
left open resolved into principles rather than preferences — see §7 and §8.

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

`unit_acted` / `enemy_acted` — identical shape, one entry per acting unit.
The enemy phase is *not* one entry: every enemy's choice has to be
individually inspectable, because comparing what the AI did against what the
policy predicted is the entire calibration mechanism, and it needs per-enemy
resolution to say which switch was wrong.

```
actor:  "Chrom"
path:   [[1,4],[2,4]]         # every tile stepped through, origin first
trades: [ {item, to} ]        # does not end the turn; zero or more
action: one of ↓
```

**Composite, one entry per unit per turn.** This is what the game actually
commits, so "one action per unit" is structural rather than enforced — there
is no way to express a second action for a unit in a turn, which is the class
of bug that let pair→separate walk a unit across the board.

**The whole path, not just the destination.** Vanilla FE13 has no zone of
control and takes no damage in transit, so `to` would be sufficient *today*.
The path is kept because it is free to record and impossible to reconstruct
later: it answers "did I walk through a threat zone", it is what a replay
should animate, and reinforcements arriving mid-path are a real FE13 event
that would otherwise be unexplainable in the log.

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
4  unit_acted       simulated  Chrom  path:[[1,4],[2,4]]
                                 pair {into: Robin}
5  unit_acted       observed   Robin  path:[[2,3],[3,3],[4,3],[5,3],[6,3]]
                                 attack {target: Validar, range: 1,
                                   strikes:[
                                     {by:Robin,   hit:true,  damage:16, spent_use:true},
                                     {by:Validar, hit:true,  damage:19},
                                     {by:Chrom,   hit:true,  damage:11, dual_strike:true}]}
6  phase_ended      —          {side: player}
7  turn_began       —          {n:1, side:enemy}
8  enemy_acted      simulated  Validar path:[[12,4]]  wait
9  phase_ended      —          {side: enemy}
10 turn_began       —          {n:2, side:player}
```

Read off it, with no stored state anywhere:

- turn = 2, side = player (last `turn_began`)
- Chrom is riding Robin (entry 4, no `separate` since)
- Validar is on 12 HP — 39 less Robin's 16 and Chrom's Dual Strike 11
- Robin is on 19 HP, and holds one fewer Thunder use
- Robin has acted this turn? No — entry 5 was turn 1
- Rewind to turn 1 = fold entries 1‑3

Note entry 5 is `observed`: that engagement was played in the real game and
the results typed in. Entry 4 is `simulated` — the tool decided it. A
calibration pass reads only entry 5, and scores what the model *would* have
predicted for it.

---

## 7. One log per run; battles are spans within it

The question "does `deployed` live in the battle log or the run log" dissolves
once you notice a battle log must be **self-contained enough to replay the
battle** — which is impossible without knowing who deployed where. So
`deployed` has to be in the battle's entries.

But the team builder needs a cross-chapter view, and shopping, promotion,
reclassing and support conversations happen *between* battles and belong
nowhere in a battle log.

So: **one append-only log per run.** A battle is the span between
`battle_started` and `battle_ended`. Replaying a battle is folding that slice;
the team builder's "who has been fielded, who is starved of EXP" is folding
the whole thing. One spine, both views, no synchronisation between two logs
that could disagree.

Between-battle entries then have obvious homes: `purchased`, `promoted`,
`reclassed`, `support_grew`, `forged`.

## 8. Record every roll; derive everything computable

Weapon durability looked like a judgement call and is not. Uses remaining is
arithmetic over the strikes already recorded — *except* that Armsthrift
preserves a use on a roll, and a roll cannot be derived. So each strike
carries `spent_use: bool`, and remaining uses is
`starting_uses − count(strikes where spent_use)`.

That generalises into the rule for every future question of this shape:

> **If the game rolled dice for it, record it. If it is arithmetic over
> things already recorded, derive it.**

Derived (never stored): turn, side, whose turn it is, current HP, positions,
uses remaining, who is paired with whom, EXP totals, weapon rank progress.

Recorded: hit/miss, damage rolls, crits, which proc fired, Dual Strike and
Dual Guard, Armsthrift, level-up stat gains, the Lunatic+ skill draw.

The failure mode this avoids is prototype 1's, where `cur_hp`, `moved`,
`riding`, `partner` and `phase` were all stored *and* computable, and drifted
apart the moment a route forgot one of them.

## 9. Still open

- **Weapon uses are not sourced.** Durability derives from a starting number
  the resolver does not have for most weapons. It comes from the same place
  Rapier's stats do: entered from the game's own screen.
- **Level-up timing.** FE13 rolls the stat gain at the moment EXP crosses 100,
  mid-combat. Recording it on the `unit_acted` entry that caused it is
  probably right, but worth confirming against how it actually displays.
