# Handoff — read this before touching anything

A Fire Emblem: Awakening Lunatic/Lunatic+ planning tool. Prototype 1 was
abandoned after a post-mortem; **prototype 2 lives in `fe2/`** and is where all
new work goes.

Read in this order: this file, then `AUTOPSY.md` (why prototype 1 failed),
then `DESIGN-actionlog.md` (the design prototype 2 implements).

---

## 1. How the user wants to be worked with

They chose these explicitly after prototype 1 went wrong. They are not
preferences to be traded away when convenient.

1. **Play it before saying it works.** Nothing is reported as done until it has
   been exercised the way it will actually be used. For UI, that means real
   clicks in a browser — *POSTing to a route does not test the button.* That
   single mistake caused most of prototype 1's defects to survive a green
   suite. For a library, run it end to end on real data and show the output.
2. **Design the model with them first.** For anything structural, agree the
   data model and interaction shape before writing code. They have strong,
   correct instincts about Fire Emblem and have caught real modelling errors.
3. **Smaller steps, they drive.** One change, verified, handed back. Ask which
   slice comes next rather than choosing.
4. **Write the failing test first.** Tests before implementation, and *show
   them failing* before writing code. For a reported bug, a reproducing test
   comes before the fix.

Also true of them: they read the output carefully, they push back when a model
is wrong, and they prefer being told a limitation to discovering it.

---

## 2. The sourcing discipline — never violate this

Every number is one of three things, and the difference is load-bearing:

| Tier | Meaning |
|---|---|
| **Sourced** | Published formula, cited. Serenes Forest *Calculations* / *Dual System* / *Pair Up* |
| **Modelling choice** | Ours, defensible, unverified. Named `assume.*`, marked provisional |
| **Unconfirmed behaviour** | Nobody has documented it. A policy switch plus a calibration harness |

**If you cannot cite it, do not hard-code it.** Prototype 1 shipped five wrong
constants this way. When game data is missing — class bases, Rapier's stats,
promotion gains, inventory size — the correct move is to build an editor or
record what the game displayed, never to invent a plausible number.

The user is playing the game and can read values off the screen. The battle
forecast screen is a free oracle: it shows Hit, Damage, Crit and doubling for
every matchup, which are labelled test cases.

---

## 3. Prototype 2 — what exists

`fe2/`, 1400 lines, 108 tests, all passing. No UI at all yet.

```
fe2/actions.py   the action alphabet; helpers return a Draft
fe2/log.py       append-only entries, effective() for rewind, replay() fold,
                 one legality gate
fe2/state.py     what a log folds to (battle position). Never stored
fe2/rules.py     Grid/Terrain, weighted flood fill, actions_from(), validate()
fe2/chapter.py   chapter files: ASCII map, spawn points, enemies, reinforcements
fe2/roster.py    authored reference: who joins when, with what
fe2/run.py       the second fold — character sheets — plus preparation
```

### The principles it is built on

- **If a fact can drift, fold it.** Turn, side, HP, positions, who has acted,
  current stats, uses remaining — all derived on read. Prototype 1 stored
  `phase`, `moved`, `riding`, `cur_hp` *and* could compute them; they drifted
  the first time a route forgot one. `battles.phase` was written `'player'`
  twice and `'enemy'` never, so the indicator could never work.
- **Record every die roll; derive everything computable.** Hit/miss, damage,
  crits, procs, Dual Strike, Armsthrift, level-up gains are recorded. Turn,
  HP, EXP, weapon uses are derived.
- **One legality gate.** `Log.append` validates, `Rules.validate` adds
  geometry. The UI renders `legal_actors()` / `actions_from()`, and a test
  pins that anything offerable survives an append — so a button that cannot be
  clicked cannot be drawn.
- **Composite entries.** One `unit_acted` per unit per turn, so a second
  action is *unrepresentable*, not merely rejected.
- **Rewind is an append**, never a truncation. The abandoned branch is the
  most interesting data there is.
- **`source` on every entry** — `simulated` / `observed` / `authored`.
  Calibration learns only from `observed`; `simulated` rows are predictions to
  score against them.

### Ownership boundaries — the user corrected these, do not blur them

- **A chapter** owns terrain, objects, **enemies**, reinforcements, and spawn
  *points* (one with `role: "captain"`, where Chrom stands). It knows nothing
  about your roster. The same map is replayed by different rosters at
  different levels.
- **The run** owns characters: levels, stat gains, inventory, class changes.
- **Preparation** is the join. Run supplies who; chapter supplies where.
- **One log per run.** A battle is the span between `battle_started` and
  `battle_ended`; between-battle entries (recruited, level_up, class_changed)
  sit in the same timeline.

### Chapters are files, not database rows

`chapters/*.json`, authored once and locked. The tile grid is ASCII so a map
is legible and a one-character diff is a one-tile change:

```
________#########________     _ floor   # wall
___________aaa___________     a altar   | pillar
________|__aaa__|________     b barrier
bbbbb_______________bbbbb
```

`chapters/p-premonition--invisible-ties.json` is the user's real 25×25
Premonition, imported from prototype 1. Validation is loud and at load.

---

## 4. What prototype 2 does NOT do yet

- **No combat.** `attack` records strikes; nothing *generates* them. This is
  the obvious next slice: port the sourced maths from `feaw/combat.py`.
- **No EXP, no AI, no enemy phase, no UI.**
- **`fe2/roster.py` has no real data.** No FE13 characters; growth rates are
  declared and unfilled. The user enters this.
- Objects are recorded but not interpreted (a `seize` tile does nothing).
- Reinforcements have a format and a query but no turn loop to fire them.
- Weapon starting uses are unsourced; level-up timing needs confirming against
  how the game displays it.

---

## 5. Prototype 1 — present but superseded

`feaw/`, `web/`, `sql/`, `tests/test_{combat,threat,ai,planning,web,play,items,roster}.py`
— 229 tests, still passing. **Do not delete it and do not break it.**

- `fe13.db` holds the user's real data and is gitignored.
- `feaw/combat.py`, `rng.py`, `pairup.py`, `exp.py` are the *asset*: sourced,
  correct, and modified in zero of the twelve prototype-1 commits. Port from
  here rather than rewriting.
- `feaw/ai.py` is the one unconfirmed layer — a policy object with switches
  and a calibration harness. Read its docstring before trusting it.
- `tools/import_prototype1.py` lifts chapters out of the old database.

---

## 6. What the user wants eventually

Stated in their own words, roughly in order of ambition:

- Track game state **and** analyse it, with replay and restore — "like chess
  engines allow you to do", to test a move before committing to it in game.
- Calculate **least-lethal** play within a few passes of simulation. They know
  the RNG makes it unsolvable; the goal is better than they would do by hand.
- **Save replays to bolster the model** of expected outcomes. This is what
  `source: observed` exists for.
- A **map editor** so they can enter chapters themselves, including
  reinforcement waves. They will build the maps; you build the editor.
- A **team builder** for a 12–13 unit standard: prep-phase selection, stat and
  level targets per character, skills needed for child inheritance, support
  focus, promotion timing, purchases per chapter. **This is whole-run
  optimisation and should come last** — it needs recruitment chapters, support
  growth rates, class skill lists and promotion gains, none of which exist yet.
- In-chapter suggestions: item trades, EXP allocation, weapon EXP.

---

## 7. Verifying the combat maths

The user asked how to confirm `combat.py` is accurate and complete. Three
mechanisms, in order of value:

1. **Golden forecast tests.** Record real matchups from the game's battle
   preview — stats, weapons, ranks, terrain, pair-up → the four displayed
   numbers — and assert the tool reproduces each exactly.
2. **Outcome distribution tests.** Compare logged results against predicted
   distributions with a binomial interval. Catches 2RN-vs-1RN and proc-rate
   errors the forecast cannot show.
3. **Coverage audit.** Known gaps: breaker skills (±50 Hit/Avo, decisive),
   weapon durability, weapon EXP/rank progression, Nosferatu drain, Galeforce,
   rally skills, stat boosters, promotion stat recalculation, Miracle, staves,
   status effects, dragonstones. Only 8 skills are checked in the resolver;
   FE13 has over 100.

---

## 8. Running it

```bash
uv sync --extra dev
uv run pytest                     # 337 passed
uv run python tests/test_log.py   # each file also has a PASS/FAIL runner
```

Prototype 1's app, if needed for reference:

```bash
uv run python web/app.py          # http://127.0.0.1:5000
```
