# How large is the whole-turn search space? — measured

Spike for [issue #5](https://github.com/AttackOnTyler/fe13-planner/issues/5).
Reproduce with `.venv/Scripts/python.exe spikes/search_space/measure.py`
(deterministic — every map is seeded).

## What is sourced and what is invented

**Sourced**, through `fe2` and `data/`: the movement flood fill and action
legality (`fe2.rules`), the forecast maths (`fe2.forecast`), weapon lines and
reach bands (`data/weapons.json`), character mov and starting equipment
(`data/roster.json`), and the Premonition chapter tile for tile.

**Invented**, marked `MODELLING CHOICE` at every use in the source:

- the synthetic mid-game map — its 24×20 size, its wall-spine-with-two-gaps
  layout, and the movement costs of forest/mountain/fort. Awakening's real
  terrain cost table is not in this repo.
- mid-game stat lines (roster bases + a flat bump) and the synthetic enemy
  roster.

Premonition exists in the repo but has **two deploy slots and one enemy**, so
it cannot show a mid-game branching factor. Hence the synthetic map. The
counts below scale with map openness, `mov`, and enemy count — none of which
are sourced — so treat them as **order of magnitude, not as measurements of
Awakening**.

## The headline

At contact — 10 player units, 16 enemies, both sides engaged across the
chokepoint, which is the turn that actually costs:

| | candidate turns |
| --- | --- |
| raw product of every (tile, action) per unit | **6.3 × 10¹⁶** |
| 1. threat-relevant tiles + 3 safe-wait representatives | 7.86 × 10¹⁴ (80× smaller) |
| 2. + terrain domination | 9.16 × 10¹² (6,872× smaller) |
| 3. + drop attacks that cannot dent and cannot be countered | 9.16 × 10¹² (no further cut) |
| × pair-up, once it can be offered at all (see below) | **≈ 4.5 × 10¹⁴** |

Against that, **cost per evaluated turn is 5.0 ms**, so:

| budget | turns evaluable |
| --- | --- |
| 5 s | 1,000 |
| 30 s | 6,000 |
| 5 min | 60,000 |

**The gap is about ten orders of magnitude.** Every pruning rule measured
here, applied together, does not close it and is not close to closing it.

## Where exhaustive enumeration dies

Deployment-size sweep, at contact, 16 enemies:

| player units | raw | pruned | pruned ÷ 12,000 turns/min |
| --- | --- | --- | --- |
| 4 | 4.18 × 10⁶ | 7.65 × 10⁴ | ~6 minutes |
| 6 | 1.40 × 10¹⁰ | 5.06 × 10⁷ | ~70 hours |
| 8 | 3.07 × 10¹³ | 3.25 × 10¹⁰ | ~5 years |
| 10 | 6.30 × 10¹⁶ | 9.16 × 10¹² | ~1,400 years |
| 12 | 5.00 × 10¹⁹ | 1.04 × 10¹⁵ | ~160,000 years |

Each extra deployed unit multiplies the pruned space by roughly 100×.
**Exhaustive whole-turn enumeration caps out at about four units**, and even
four misses a 5-second budget by 75×. Awakening deploys 10–14.

## Five findings that were not obvious going in

### 1. Pruning is weakest exactly when the fight is hot

Threat-range filtering cuts the space **71,000×** on turn 1, when the sides
are apart — and only **80×** at contact. The rule works by discarding tiles
no enemy can reach, and at contact almost every tile is reachable by someone.

Worse, it inverts with enemy count. Same 10 units, at contact:

| enemies | pruned space | tiles under threat |
| --- | --- | --- |
| 6 | 3.13 × 10¹¹ | 116 |
| 10 | 3.81 × 10¹² | 148 |
| 16 | 9.16 × 10¹² | 166 |
| 24 | 1.36 × 10¹⁴ | 194 |

**More enemies makes the pruned space bigger, by 434× across that range.**
Any plan that leans on threat-range pruning gets slower on exactly the
chapters that need help.

### 2. Terrain domination is the only prune that pays at contact

Beyond threat filtering it removes a further **86×** (7.86 × 10¹⁴ → 9.16 ×
10¹²), and it is the one rule that does not degrade as the fight closes. The
rule: two tiles are interchangeable if they attack the same enemies at the
same ranges *and* are exposed to the same enemies; keep only the Pareto-best
(Def, Avo) of each class.

"Drop attacks that cannot dent and cannot be countered" removed **nothing**
at any deployment size — at mid-game stat lines there is no such attack. It
is not worth implementing.

### 3. The action-log spine is not the bottleneck — evaluation is

| | per candidate turn |
| --- | --- |
| `log.replay` of a 74-entry turn-6 log | 0.130 ms |
| `copy.deepcopy(state)` | 0.670 ms |
| light copy (shallow units, shared stats) | 0.115 ms |
| enemy-phase threat flood fills, 16 enemies | 4.00 ms |
| expected-case enemy phase (forecasts + damage distributions) | 4.87 ms |

Folding the log costs **2.6% of a node**. `fe2`'s "nothing is ever stored"
design survives a search workload without modification, and a light copy
saves only 0.015 ms over it. The cost is the forecasts — up to 16 enemies ×
10 candidate targets × 37 µs.

Bears directly on [#11, prototype 3's state model](https://github.com/AttackOnTyler/fe13-planner/issues/11):
the fold does not have to be traded away for speed.

### 4. Precomputing threat is sound and free, but only helps before contact

Computing each enemy's threat range with the player side taken off the board
yields a **superset** of the true threat — a player unit can only ever shrink
an enemy's reach by blocking it. So the safety filter stays conservative,
which is the direction it must err. And the result does not change when a
player unit moves, so it precomputes once per turn instead of per candidate.

That takes a turn-1 node from 5.13 ms to 0.19 ms — **a 27× win**. At contact
it is only 1.8×, because the forecasts, not the flood fills, dominate.

### 5. The space does not factorise, and ordering costs 3.6 million×

- **Interaction components were `[10]` in every scenario measured.** Units
  whose reachable sets overlap or who can attack a common enemy cannot be
  solved independently, and a clustered deployment never splits. "Solve each
  unit separately" is not available.
- A naive sequential expansion — unit A, then B, then C — visits up to
  **k! = 3.6 × 10⁶** orderings of the same final assignment. Any search must
  canonicalise on the final (tile, action) assignment rather than on the
  sequence that produced it.

## A defect found in fe2 while measuring

**`fe2` cannot offer a pair-up, at all.** `Rules.reachable` filters out every
occupied tile:

```python
return {t: c for t, c in dist.items() if t == unit.pos or t not in occupied}
```

and `Rules.actions_from` only returns a `pair` action when handed a tile that
*is* occupied. An interface that renders `reachable()` then `actions_from()`
— which is exactly what `fe2.rules`'s docstring says the interface does — can
never draw a pair button. Verified directly:

```
Robin tile (5,6) in Chrom reachable? False
kinds offered across all reachable tiles: {'wait'}
kinds if you ask about Robin tile directly: {'pair'}
```

`tests/test_rules.py::test_actions_from_a_tile_is_what_the_ui_renders` passes
because it calls `actions_from` on the ally's tile directly, bypassing
`reachable`. `test_actions_offered_never_include_an_illegal_one` iterates
`reachable()`, so it never sees a pair either. The two tests between them
leave the gap uncovered.

This is prototype-2 prior art, not prototype-3 code, so it is a note rather
than a bug to fix here — but it means **every count above excludes pair-up**.
Measured separately, restoring it multiplies the pruned contact space by
**49×**, to ≈ 4.5 × 10¹⁴. It also changes the *shape* of the space, not just
its size: pairing removes a unit from the board.

## What this rules out, and what it leaves

**Ruled out:** generating complete player turns and ranking them
exhaustively, at any deployment size a real chapter uses, under any
combination of the prunings measured here.

**Not rescued by a faster language.** A 100× faster evaluator (49 µs/turn,
about what a compiled or vectorised implementation would give) buys 6 × 10⁶
turns in five minutes — still eight orders short. Language choice decides how
*deep* a heuristic search goes, not whether enumeration is viable. That is a
partial answer to the map's fog item "Whether Python survives the search
workload": for this decision, it is not the deciding factor.

**What the numbers do support:** the per-unit branching factor after pruning
is small — **10 to 49 options per unit** at contact. That is the size a
best-first, beam, or sampling search over incremental per-unit assignment
would face, with the safety filter applied as a hard constraint as each unit
is placed rather than at the end.

Choosing among those is [#12, the search algorithm and its thinking-time
budget](https://github.com/AttackOnTyler/fe13-planner/issues/12), which this
ticket blocks — not a decision this spike should make.

## Limitations

- One synthetic map, one seed, one contact geometry. The 80× vs 71,000×
  spread between turn 1 and contact shows how much geometry moves these
  numbers.
- Enemy target selection in the expected-case evaluation is "attack whoever
  you can take the most HP off" — a placeholder. [#16](https://github.com/AttackOnTyler/fe13-planner/issues/16)
  is the real answer, and a more expensive model raises the 4.87 ms.
- Enemies are point stat estimates. Real enemies are distributions
  ([#14](https://github.com/AttackOnTyler/fe13-planner/issues/14)), which will
  raise the per-forecast cost.
- Reinforcements ([#20](https://github.com/AttackOnTyler/fe13-planner/issues/20))
  are not in the evaluation at all.
- Timings are single-threaded CPython 3.13 on the dev machine.
