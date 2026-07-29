# FE13 Lunatic+ Planner

**Running it and using it: see [QUICKSTART.md](QUICKSTART.md).** This file is
the engineering record — what is modelled, what is sourced, and what is still
a guess.


A plan *verifier*, not a solver. You propose a formation; it tells you the
probability it survives and what the bad tail looks like.

```
uv sync --extra dev
uv run pytest                        # 229 passed

uv run python tests/test_combat.py   # 29/29  combat, procs, dual system, EXP
uv run python tests/test_threat.py   # 19/19  movement, threat ranges, Pair Up
uv run python tests/test_ai.py       # 16/16  AI targeting, map objects
uv run python tests/test_planning.py # 19/19  position hashing, breakpoints, team
uv run python tests/test_web.py      # 68/68  editor, palette, weapons, forecast, undo
uv run python tests/test_play.py     # 29/29  staged moves, attacks, enemy phase, rewind
uv run python tests/test_roster.py   # 22/22  characters, runs, snapshots, prefill
uv run python tests/test_items.py    # 27/27  items, convoy, trading, pair/separate, action guards

uv run python demo.py                # combat scenarios + L+ skill draw sweep
uv run python demo_map.py            # danger overlay + safe-tile ranking
uv run python demo_ai.py             # AI targeting vs naive, switch sensitivity

uv run python web/seed_demo.py       # a demo chapter so the editor opens on something
uv run python web/app.py             # http://127.0.0.1:5000
```

Each test file also has a `__main__` runner that prints PASS/FAIL per test, so
the suite is readable without pytest — that is why both forms are listed.

## Corrections made in v1

v0 shipped with guessed constants. All of them are now sourced from Serenes
Forest's Awakening *Calculations* and *Dual System* pages (credited to the FEA
2ch strategy wiki). Five of my v0 defaults were **wrong**, not just unverified:

| v0 (wrong) | v1 (sourced) | Why it mattered |
|---|---|---|
| AS = Spd − max(0, Wt − Str) | **AS = Spd** | Awakening removed weapon weight entirely. v0 slowed down every axe user for no reason. |
| Double at ≥4 AS | **Double at ≥5 Spd** | An exact off-by-one on the most consequential threshold in the game. |
| Triangle flat ±1 Mt / ±15 Hit | **Scales with the advantaged side's weapon rank**: E/D ±5 Hit only, C ±10 Hit, B ±10/±1, A ±15/±1 | Early-game E-rank units get no might swing at all. v0 invented damage. |
| Dual Strike = supportSkl/2 + 10..25 | **(combined Skl / 4) + 20/30/40/50/60** | v0 badly understated it. Even an unsupported pair strikes ~26% of the time, not ~12%. |
| Dual Guard = flat 0..20 by rank | **(combined Def *or Res*) / 4 + 0/2/5/7/10** | Res is used against magic. v0 had no stat term at all. |
| 1 L+ skill per enemy | **2 skills per enemy and boss** | Doubles the size of the reroll space and makes lethal combos like Counter+Luna+ common. |

Also corrected: hit/avoid floor the whole bracket once — `(Skl*3 + Lck)/2`, not
`Skl*1.5 + Lck*0.5` (they disagree by a point on odd lines); terrain bonus
applies to Res as well as Def; only **one** offensive proc fires per attack, by
the priority Lethality > Aether > Astra > Sol > Luna > Ignis > Vengeance;
offensive procs resolve *before* the critical triple and defensive procs
*after*; Dual Guard is rolled when an attack lands, not before the hit check;
Dual Strike rolls once per normal/Brave attack, capped at 4 per fight. There are
no reaver weapons in FE13, so that code is gone.

## What survives from v0

The 2RN true-hit math was right and is confirmed — Awakening uses 2RN
(Fates and Echoes do not). 75 displayed is 87.75% true. Still tested against
200k samples.

## Remaining calibration debt

Exactly two entries, and both are *our* modelling choices rather than missing
game data:

- `assume.pavise_gates_on_melee` — Pavise/Pavise+ halves melee physical damage.
- `assume.aegis_gates_on_ranged` — Aegis/Aegis+ halves magic or range 2+.

The gating category (which weapon types each covers) is the uncertain part, not
the halving itself. `turn_log.predicted` vs `turn_log.observed` exists to settle
this from logged play.

`threat.DEFAULT_TERRAIN` is a sketching convenience, not a claim about the
game's terrain tables. It is now the *seed* for the editable `terrain_types`
palette rather than the last word — correct a value in the app and every tile
painted afterwards uses yours.

Not yet implemented: Miracle; staff and heal actions during the enemy phase;
reinforcement spawn timing and trigger groups; any search over player phases.

## Architecture

```
sql/schema.sql     SQLite: reference data | run state | map data | position store
sql/seed.sql       config constants w/ provenance, skills, weapons, renown
feaw/rng.py        2RN true-hit math (exact + sampler)
feaw/entities.py   Weapon / Combatant / Pair / Config / Ruleset + published tables
feaw/combat.py     triangle, rank bonus, procs, strike order, one engagement
feaw/analysis.py   forecast, Monte Carlo, enemy-phase survival
feaw/exp.py        battle EXP, Lunatic penalty, internal level, growth rolls
feaw/pairup.py     Pair Up stat bonuses + full class modifier table
feaw/threat.py     movement, threat ranges, danger map, safe-tile ranking
feaw/ai.py         enemy target selection, phase planning, policy calibration
feaw/position.py   canonical position serialisation, hashing, outcome store
feaw/targets.py    stat breakpoints and exact binomial odds of reaching them
feaw/team.py       pairing evaluation and deployment selection
feaw/battle.py     playing a chapter: moves, attacks, live enemy phase
feaw/db.py         loaders, ruleset, migrations, roster, snapshots, runs
web/app.py         Flask + htmx level editor and analysis workbench
web/templates/     index + htmx fragments (_grid, _readout, _team, _targets,
                   _history)
web/static/        app.css, vendored htmx.min.js
web/seed_demo.py   writes a sketch chapter so the editor opens on something
tests/             one file per layer, 229 tests
```

`combat.py` never imports `db.py`, and `web/app.py` contains no analysis logic.
The resolver is pure and testable; the database is a detail; the web layer
loads a chapter and hands it to the library. If a number looks wrong it is
wrong in `feaw/`, and there is a test file for it.

## The map layer (v2)

`threat.py` answers the question actually asked every turn: *for each tile I
can reach, which enemies get to me, and what are my odds of being alive at the
end of the enemy phase?* `safest_tiles` ranks every reachable tile by simulated
survival, breaking ties on expected HP and then on how many enemies can touch
it — a 100% tile that eats chip damage is worse than a 100% tile nobody reaches.

Modelled: per-movement-type terrain costs (fliers ignore terrain, horses and
armour cannot climb mountains), body-blocking with allies passable and enemies
not, **Pass**, stationary vs aggressive AI, and range-band preference — a
Javelin user that can engage at 2 will, which denies your counter and changes
the survival maths.

Awakening has no zone of control, so movement is a plain weighted flood fill.

Pair Up stat bonuses are now separate from Dual Support combat bonuses, with
the full class modifier table. The subtle rule: the support level bonus lifts
the *class* modifiers, so it only applies to stats that class already grants —
an A-support Grandmaster gives +2 Str/Mag/Skl/Spd from level but nothing to
Lck/Def/Res. Tested against Serenes' own worked example.

## The AI layer (v3)

**Read this before trusting `ai.py`.** Every other module is backed by
published formulas. This one is not. Awakening's AI has never been cleanly
datamined in public; what exists is player-observed behaviour, and the
observers contradict each other. So `ai.py` is a *policy object with switches*
plus a harness that fits the switches to your own logged turns.

What the sources agree on:

- **Kills come first**, and on Lunatic the AI *coordinates* — weaker enemies
  reposition so a stronger one gets the kill shot. This is why "he survives
  three hits" is not a safety margin.
- Absent a kill, enemies pick the target they damage most, and several
  reports say the comparison is **proportional** — 28 of 29 HP beats 40 of 50.
- **Hit rates are largely ignored** when choosing. A 2% kill beats a 99% chip.
  Targets at literally 0% displayed do seem to be skipped.
- **The AI does not read your Pair Up partner.** It charges the "unarmed
  healer" who is actually fronting a General. That makes bait a real tactic
  and it is modelled (`reads_pair_up_partner`, default off).

What the sources dispute, and is therefore a switch:

| Switch | Default | The disagreement |
|---|---|---|
| `avoid_counters` | off | One camp says enemies prefer targets that can't retaliate; the counter-example is that Javelin and Hand Axe users close to melee and eat counters anyway. `prefer_no_counter_tiebreak` (on) is the weaker version. |
| `kill_check_ignores_luna_plus` | on | A specific claim that the AI doesn't scout kills with Luna+, so Lunatic+ enemies *underestimate their own damage*. If true it is exploitable, which makes it worth testing first. |
| `damage_metric` | percent | Proportional vs raw damage. |
| `target_highest_rating_when_harmless` | on | Reportedly goes for your best unit when nothing can be hurt, denying EXP. |

`ai.rank_policies` scores every switch combination against `turn_log`
observations and tells you which reproduces your actual enemy phases. That is
how this gets settled — not by me picking a side.

`demo_ai.py` prints a **switch sensitivity table**: the same enemy phase
planned under each disputed rule. Where the rows agree, your plan is robust to
our ignorance. Where they diverge, that turn needs logging before you trust the
number.

The AI model also replaces the old pessimistic assumption. Naive said all five
enemies threaten Chrom; the AI model assigns each enemy exactly one target, so
counts move in *both* directions — fewer on the tank, more on whoever the AI
switches to after securing a kill.

## Map data — what exists and what doesn't

Honest status, since this is easy to overstate:

**Mechanisms: done.** Per-movement-class terrain costs, Def/Avo/heal bonuses,
a `hazard_damage` field, and `MapObject` for villages (with a
`turns_until_lost` burn timer), chests, doors, breakable walls, shops, and
seize/escape/throne tiles. Closed doors and intact walls block both your
pathing and enemy threat ranges automatically. `map_objects` and the
per-class `move_cost_*` columns are in the schema.

**Data: not done, but now correctable in the app.** `threat.DEFAULT_TERRAIN`
still holds sketching values I chose rather than verified Awakening tables —
it is the fallback when there is no database at all, and it seeds the
`terrain_types` palette on first open. The editor can add terrains (name, Def,
Avo, heal, per-class move cost, impassable), so a value read off the real game
can go straight in without a code change. Builtins are not editable in place:
rewriting `forest` would retroactively change what an already-painted map
means. Painted tiles store their own numbers at paint time for the same
reason, so editing or deleting a terrain type never rewrites history.

**Zero actual chapters are entered** — no tile layouts, no enemy rosters, no
village or chest contents.
That is data entry, and it is the largest remaining task by hours. It is also
the part that most benefits from being crowdsourced or scraped rather than
typed by either of us.

**The `classes` table is empty too**, and that is deliberate rather than
overlooked. `sql/schema.sql` defines it (Mov, crit bonus, mounted/flying/
armored/dragon/beast tags, class bases and growths) but `sql/seed.sql` does not
populate it, because I have Serenes' Pair Up table and not its class-base
table, and inventing Mov values is exactly the mistake v0 made. The one
consequence: `db.combatant_from_run_unit` joins `classes` and therefore cannot
return a unit yet — it is the loader for the `runs`/`run_units` save-file
layer, which nothing calls. The *editor* path (`chapter_players` / `enemies`)
does not touch `classes` and works. The Pair Up class modifiers that combat
actually needs are sourced and live in `pairup.CLASS_PAIRUP_BONUS`, all 45 of
them, not in SQLite.

## One action per unit, and a build marker (v11)

**Every action now checks whether the unit has already acted.** Attack and
Wait did; Pair, Separate, Use and Trade did not, and that was a real exploit:
pair (spends the rider), separate (puts them down a tile over), pair again --
forever, on turn one. A unit could walk the length of the map without ever
ending its turn. The panel also stops *offering* actions to a spent unit
rather than only rejecting them on submit.

Deliberately still permitted: pairing INTO an ally that has already acted.
That is how Awakening behaves -- the mover spends its turn, the carrier does
not -- and only the actor is guarded.

**Item management reached the Play page.** Deciding what someone is carrying is
a mid-battle decision, and it was only available from the map editor.

**End turn lost its confirmation.** It was guarding an irreversible step that
is no longer irreversible: Rewind takes the turn back.

### `build` in the header

A short commit marker for the code the *server process* is running. Almost
every "I don't see the button you just added" has turned out to be a process
started before the change, and nothing on screen could tell you. If it does
not match `git rev-parse --short=7 HEAD`, restart the server. Falls back to a
file-mtime marker outside a git checkout.

This one is worth stating plainly as a working note: **verifying a route with
an HTTP POST does not verify the button.** Several of these bugs survived a
green test suite because the tests and my checks called the endpoints
directly. The DOM-level checks -- clicking real buttons with `window.confirm`
stubbed -- are what actually caught them.

## Rewinding a turn (v10)

Restarting the battle worked -- it put positions, HP, turn and log back to the
setup -- but it was the wrong granularity and on a map where nothing has taken
damage yet it looks like it did nothing at all.

**Rewind** takes the board back to the start of any turn you have played.
`battle_snapshots` records the state as each player phase begins, and
restoring one truncates the log to that moment rather than leaving ghost
entries: those actions did not happen in the timeline you are now in, and a
log that claims otherwise is worse than no log. Turns *after* the one you went
back to are dropped, because you are on a new branch.

This is the move a planner actually wants -- take the turn, watch the enemy
phase, dislike it, take the turn again -- and it is what the position store
has always been measuring. **Restart chapter** is still there, relabelled and
styled as the destructive option it is.

## Staged moves, and pair-up in the right direction (v9)

Three corrections from playing it, all of them things the tool got wrong
rather than things it lacked.

**A move is staged, not applied.** Clicking a lit tile parks a destination on
the battle row; nothing reaches the board until you pick an action. Before
this, each click *moved* the unit and then recomputed reachability from the
new tile, so a Mov 5 unit could walk the length of the map one hop at a time
and every hop went into the log. Now reachability is always measured from
where the unit actually stands, so a second click re-plans instead of
leapfrogging, and the log records one line when you commit.

**The outlook reads from the tile you are considering**, not the one you are
standing on. Seeing what an enemy phase does to a tile *before* committing to
it is the entire reason for staging the move.

**Pair Up went the wrong way.** Walking Chrom over to Robin and pairing made
Chrom the lead and Robin the passenger, and spent Robin's turn. It is the
unit that MOVES that climbs in: Chrom disappears, Robin keeps the tile and
carries him, and only Chrom's turn is spent. `riding` is why a carried unit is
not in `state.players` at all -- it is off the board, which is also why its
turn flag lives on the row rather than in `BattleState.moved`.

## Items, the convoy and trading (v8)

`weapons` holds combat statistics; `items` is the catalog of what can be
**carried**, and every weapon is mirrored into it automatically -- so adding a
Rapier in the weapon editor makes it carriable without retyping it. Non-weapon
items (vulneraries, staves, keys, seals, boosters) are entered in the same
place.

**The convoy is not a special case.** It is an inventory row with an empty
owner, which means trading to a unit and trading to the convoy are the same
operation with a different destination. Packs hold `assume.inventory_slots`
items; the convoy is unbounded, because it is the overflow that makes a small
pack workable and capping it would just move the annoyance.

An **equipped** item overrides the map editor's weapon field. The editor sets
what a unit deploys with; the pack is what they are actually carrying this
run, and that is the more specific fact.

Trading into a full pack **fails** rather than silently dropping the item.
Losing a Killing Edge to a quiet failure is the kind of thing that goes
unnoticed for ten chapters.

**Pair Up and Separate are real actions now**, not just a deployment setting.
Pairing takes one body off the board (`battle_units.riding`, which is
deliberately distinct from `alive` -- a carried unit is fine, just not
standing anywhere). Separating puts the partner on a free adjacent tile and
strips the Pair Up bonus by *recomputing* the lead from its base stats rather
than subtracting, so it cannot drift. The pairing is battle state, stored on
the battle rather than the chapter, because it changes mid-fight.

Two rules here are **provisional**: `assume.inventory_slots` and
`assume.convoy_access_anywhere`. Both are our reading of Awakening rather than
a citation, and both are switches rather than hard-coded numbers.

### Two footguns fixed while building this

`web/app.py` read `FE13_DB` once at import, so the first thing to import it
froze the path for the whole process. Harmless for the server, quietly wrong
for anything running several databases in one interpreter -- every test module
believed it had its own and they all shared one. It is resolved per call now.

`seed.sql` only runs for a brand-new database, which made it the wrong place
for a config value to live *exclusively*: an older database hit a KeyError on
`assume.inventory_slots`. Defaults now live in `entities.DEFAULT_CONFIG` too,
and `ensure_config_defaults` backfills the table on open so
`provisional_constants()` keeps reporting every modelling choice in play.

## One data model (v7)

Four features people ask for separately -- a character dropdown, stats that
remember previous runs, telling one playthrough from another, and pair-up --
are one model, and building them apart is what makes each of them awkward:

```
characters        WHO exists in the game.       Reference, run-independent.
runs              WHICH playthrough.            Ruleset, gold, renown; one active.
unit_snapshots    WHAT a character was, at a    (character, run, level).
                  level, in a run.              The averaging source.
chapter_players   WHERE they deploy, and with   Per chapter, partner + support.
                  whom.
battles           ONE attempt at a chapter.     Live HP, positions, turn.
```

The join that pays: pick a character and a level, and `estimate_stats` answers
*what were they last time I had them here* by averaging **your own** recorded
runs. Exact-level rows win outright when they exist; only when there are none
does it widen to level ±1, and the form says which happened. With no history
it prefills nothing and says so -- a guessed stat line that looks
authoritative is worse than an empty field.

Snapshots are written when you **place a unit**, so the dataset grows purely
as a side effect of playing. No separate bookkeeping step to forget. They also
pool across runs on purpose: a character at level 12 in your second attempt is
evidence about level 12 in your third, which is only true because runs are
rows in one database rather than separate files.

Averages round **half down**. 20.5 Speed becomes 20, because the tool exists
to avoid overstating what a unit survives, and Python's default banker's
rounding would give 20 here but 22 for 21.5.

**Pair Up finally reaches the map.** `chapter_players.partner` and
`support_level` had been in the schema since v1 and were written by nobody. A
paired unit is one body: the lead holds the tile, the partner is dropped from
the deployed list and rides along, donating stats via `pairup.apply_pair_up`
plus Dual Strike and Dual Guard. So the Team page's recommendations are now
things you can actually field.

Databases that predate all this are backfilled on open -- `backfill_roster`
reads the units you already entered and derives the roster and one snapshot
per placement from them, because those rows were always the evidence.

## Playing a chapter (v6)

Every other module answers a question about a *frozen* position. `battle.py`
lets the position change: select a unit, see where it can go, move it, attack,
end the turn, and the enemy phase rolls for real with damage applied.

The distinction that makes this coherent: **a chapter is a setup, a battle is
one attempt at it.** The map editor authors terrain, spawn points and rosters
once. A battle holds the game state — current HP, who has acted, what turn it
is — and starting a new one *is* the soft reset. Stats and skills are read
from the chapter setup every time state is loaded, so fixing a unit's Speed in
the editor affects the fight you are in without rewriting the chapter.

The number to watch is **"if the enemy phase ran now"**, recomputed after every
single move. That is the whole game on Lunatic: a player phase is finished when
that table is acceptable, not when you have run out of units to move.

Two deliberate properties:

- **One code path.** The enemy phase you are shown beforehand and the one that
  actually happens both come from `ai.plan_enemy_phase`. When they disagree it
  is the dice, not two different models.
- **Seeded.** A battle carries a seed, and an attack is seeded on
  (battle, turn, actor, target). Refreshing the page cannot reroll a fight you
  already fought, and replaying an attempt with the same seed reproduces it —
  which is what makes comparing two plans a comparison rather than noise.

Clearing or wiping closes the battle and records the attempt to the position
store automatically, so the empirical history builds itself while you play
instead of needing two clicks you will forget.

`battle.py` imports no database. It takes the same `UnitOnMap`/`EnemyOnMap`
objects the rest of the library uses, mutates them, and returns events; `db.py`
and `web/app.py` do the storing.

Not modelled yet: pair-up on the map, staves and healing, trading, reinforcement
spawn turns, and objectives other than rout (`BattleState.outcome` only knows
rout — a seize map ends when you say it does).

## Ruleset — which game you are actually playing (v5)

Difficulty is a property of the playthrough, not of Chapter 5, so it lives on
the `runs` row and is set once from the header: **difficulty**
(normal/hard/lunatic/lunatic+), **mode** (classic/casual), and **DLC owned**.
One run per database — a second attempt is a second `FE13_DB` — which stops
position history pooling across runs played under different rules, where a
Lunatic reset and a Lunatic+ reset are not the same position even with
identical units on identical tiles.

Lunatic+ unlocks only after clearing Lunatic, so most runs are not playing it,
and the tool used to assume otherwise. What actually changes below Lunatic+:

- **The draw disappears, not the skills.** Bosses still carry Luna, Pavise,
  Aegis; promoted generics carry class passives. What goes away is the *per
  reset redraw* that `enemy_skill_rolls.reroll_id` exists to store. The enemy
  form swaps the seven-skill Lunatic+ pool for a fixed picker off the `skills`
  table, entered once per enemy. Miracle is excluded from that picker because
  the resolver does not implement it, and offering it would quietly produce
  numbers that ignore it.
- **The position store sharpens.** Its bucketed hash exists because Lunatic+
  smears one position across many skill combinations. Without the draw, resets
  reproduce the same position exactly and empirical rates converge much faster.
- **The robustness check narrows to three rules.** `kill_check_ignores_luna_plus`
  is a question about an enemy that can draw Luna+; where none can, re-planning
  under it always agrees and would pad the check with a question the run cannot
  answer. The readout says so rather than silently reporting `robust`.

`dlc_owned` is recorded and gates nothing in combat, deliberately — DLC changes
what is *available* (classes, items, gold, grinding maps), not how an
engagement resolves. It is an input to the routing layer, which does not exist
yet.

Everything else is unchanged: 2RN true hit, the 5-point doubling threshold, the
triangle by rank, the Dual system, proc priority and AI targeting all still
decide whether Chrom lives. `exp.py` already threaded `difficulty` through
`damage_exp` and `apply_second_seal` — Lunatic and Lunatic+ share the EXP
penalty — and the ruleset is what finally supplies it.

### Schema changes and migration

`sql/schema.sql` is all `CREATE TABLE IF NOT EXISTS`, which skips the whole
table when it already exists, so a column added later never reaches a database
created earlier. `db.migrate()` closes that: it reads `PRAGMA table_info`
before touching anything, applies the `ALTER TABLE`s listed in `db.MIGRATIONS`,
and runs on every open. Append to that list when you add a column; do not
rewrite it. Your chapter data is not at risk from a schema change, but back the
file up anyway — it is one file and there is no undo.

## The workbench (v4)

`uv run python web/app.py` opens a three-column editor: brushes on the left, the map
in the middle, analysis on the right. Everything is htmx — clicking a tile
POSTs and swaps back the redrawn grid, so there is no client-side state to
drift out of sync with the database.

**The grid cell carries two readings at once.** Its fill is how many enemies
can reach that tile; the bar along its bottom edge is the selected unit's
simulated survival if it stood there. Painting terrain, placing enemies with
their Lunatic+ draw, and dropping villages or doors all write straight to
SQLite, and the analysis panel reads back out of it. The server holds no
analysis logic — it loads a chapter, hands it to `threat`/`ai`/`team`/
`targets`, and renders the answer.

The readout also runs the **robustness check** automatically: it re-plans the
enemy phase under each disputed AI rule and tells you whether your plan depends
on one. On the demo chapter it says *fragile — counter-averse changes who gets
attacked*, which is exactly the turn worth logging.

## Position store — and a correction on Stockfish

Stockfish does not get win probability from recorded games; its strength is
search plus an evaluation function. The thing that works the way you described
is an **opening book / position explorer**: a table keyed by position holding
what actually happened from there. That model fits Lunatic+ unusually well,
because soft-resetting means you replay the same position dozens of times.
Your own reset history is the dataset — nobody else's is needed.

`position.py` gives a canonical, order-independent serialisation and **two**
hashes. The exact hash is for replay. The **bucketed** hash folds HP into
fractions of maximum, and it is the one that matters: exact HP almost never
repeats across resets, so an exact-only index would never gather more than one
sample per key. Bucketing makes tactically identical positions collide on
purpose, so 24/24 and 23/24 pool their statistics while 6/24 does not.

Record an attempt from the readout and the position starts answering back:
*"11 attempts, 27% cleared, 45% lost someone (usually Lissa)."*

## Stat targets and team building

`targets.py` answers the question that actually drives the run: *Chrom needs 13
Speed by Chapter 5 or the Myrmidons double him; he is on 9 with a 60% growth
and four levels. What are the odds?* Breakpoints are knife-edged — one point of
Speed flips being doubled — so the output is P(stat ≥ target), computed as an
**exact binomial** over the remaining level-ups, not a simulation. Units get a
readiness verdict: ready / borderline / behind / bench or reclass.

`team.py` scores every **ordered** pairing, because the lead fights and the
partner donates stats and Dual rates — Frederick behind Chrom is a different
unit from Chrom behind Frederick. Weights are visible and editable; a hidden
score you cannot argue with is useless for planning. Deployment selection is
greedy rather than optimal matching, which is within a hair at these roster
sizes and stays explainable.

## Next

1. **Chapter data entry** — Prologue through Chapter 5 in the editor, which is
   enough to validate the whole stack against a real Lunatic+ run. This is the
   single largest gap: zero chapters from the actual game are entered.
2. **Verify the terrain tables** and replace `threat.DEFAULT_TERRAIN` with
   sourced Def, Avo, heal and per-class move costs.
3. **Calibrate the AI** by logging real enemy phases and running
   `ai.rank_policies`. Settle `kill_check_ignores_luna_plus` first — if the AI
   genuinely does not scout with Luna+ it underestimates its own damage, and
   that is exploitable.
4. **Enemy-phase completeness**: healers, reinforcement spawn turns, trigger
   groups.
5. **Chapter-to-chapter routing**: gold, shop unlock order, renown thresholds,
   EXP allocation across the run — including deliberate unit death as a route.
6. **Player-phase search**, last, and only as a suggestion layer over the
   verifier.
