# Running it, and how to actually use it

Verified from a clean copy on Python 3.13 via [uv](https://docs.astral.sh/uv/).
If a command here fails, that's a bug — nothing in this file is aspirational.

## Install and start

```bash
cd fe13-planner
uv sync --extra dev              # flask is the only runtime dep; pytest for tests
uv run python web/seed_demo.py   # optional: a demo chapter so you land on something
uv run python web/app.py         # http://127.0.0.1:5000
```

No uv? `pip install flask` is genuinely the whole runtime install — everything
else is stdlib — and every `uv run python X` below becomes `python3 X`.

`web/app.py` creates `fe13.db` in the repository root on first run and applies
the schema. To keep runs separate, point it somewhere else:

```bash
FE13_DB=~/runs/lunatic-attempt-3.db uv run python web/app.py
```

```bash
PORT=8080 uv run python web/app.py
```

`FE13_DB` is read per request, so pointing it somewhere else and
restarting is all it takes to keep two runs apart.

htmx is vendored in `web/static/`, so the app works with no internet.

Check the engine independently of the UI:

```bash
uv run pytest                    # 225 passed
```

```bash
uv run python demo.py            # combat + the Lunatic+ skill-draw sweep
```

```bash
uv run python demo_map.py        # danger overlay, safe-tile ranking, chokepoints
```

```bash
uv run python demo_ai.py         # AI targeting vs naive, switch sensitivity
```

## What the screen is

Three columns. **Brushes** left, **map** centre, **analysis** right.

The map is the point. Every cell shows two things at once:

- **Fill colour** — how many enemies can reach that tile. Dark is safe, red is
  five or more.
- **Bar along the bottom** — appears after a tile survey. It is the selected
  unit's simulated chance of being alive at the end of the enemy phase *if it
  stood there*. Green is good, red is not.

Glyphs: player initials, enemy labels, and `V`illage `C`hest `D`oor `S`eize
`E`scape `T`hrone `$`shop `A`rmory `X`breakable. Terrain that isn't plain
carries a coloured dot in its bottom-right corner; impassable tiles are hatched
(walls grey, water blue).

## Workflow 0 — set the ruleset once

Top right of the header: **difficulty**, **mode**, **DLC**. Do this before
anything else, because it changes what the rest of the screen offers.

Lunatic+ only unlocks after you clear Lunatic, so if you have not, pick
`lunatic`. The enemy panel then stops offering the seven Lunatic+ skills — no
enemy in your game can roll them — and offers the fixed skills a boss actually
carries instead. Casual/Classic is recorded; DLC is recorded and currently
gates nothing in the combat maths, because DLC changes what you can *field*,
not how a fight resolves.

One run per database. A second playthrough is a second `FE13_DB`, which keeps
recorded attempts from pooling across runs played under different rules.

## Getting around

The header carries the chapter switcher and **+ New chapter**. Switching
chapters navigates; creating one does not replace what you have. To remove a
chapter, *Danger zone* at the bottom of the brush column — it takes the grid,
terrain, objects, enemies and units with it. Recorded attempts key on the
chapter *number*, so they outlive the row: remake a chapter numbered `2` and
its history comes back.

## Workflow A — build a chapter (once per map)

Do this while looking at the map in-game or in a guide. Fifteen minutes a
chapter, and you never do it again for that chapter.

1. **Create it.** Number, name, grid size, deploy slots. Size is the only thing
   awkward to change later, so count the tiles first.
2. **Paint terrain.** Pick a brush, click tiles. Only paint what isn't plain —
   plain is the default and painting it is wasted clicks. Walls and water are
   impassable; forest and mountain cost more for horses and armour and are free
   for fliers. This is what makes threat ranges correct, so it matters more
   than it looks.

   **Missing a brush? Add it.** *Add a terrain* at the bottom of the brush
   column takes a name, Def, Avo, heal %, move cost, and per-class blocks
   (impassable / no horses / no armour). The common one is indoor maps:
   `floor` at 0/0/0, cost 1. It becomes a brush immediately.

   The nine builtins are sketch values I chose, not sourced tables — hover a
   brush to see its numbers. Anything you read off the real game beats them,
   so correcting the palette is the intended use, not a workaround. Builtins
   are not editable in place (rewriting `forest` would change what maps you
   already painted mean); add a differently-named one instead.
3. **Drop map objects.** Villages (set the reward and the turn it burns),
   chests (set what's inside and whether you need a lockpick), doors and
   breakable walls. Doors block pathing until opened — yours *and* the enemy's.
4. **Place enemies.** Fill the template on the left — stats, weapon, movement,
   Mov, AI mode — then click each tile that has that enemy type. The template
   stays loaded, so a row of eight identical Barbarians is eight clicks. Change
   two numbers for the next type.

   **On Lunatic+, leave the skill checkboxes empty while building.** They
   describe one specific map load, not the chapter — tick them in Workflow B.
   **On any other difficulty they are part of the chapter**: there is no draw,
   so tick a boss's fixed skills now and never touch them again.

   Set AI correctly: `aggressive` charges, `stationary` never moves. Getting
   this wrong is the single biggest source of wrong danger zones.
5. **Save nothing.** Every click already wrote to SQLite.

## Workflow P — actually play the chapter

**Play** is where the game state lives. Map defines the chapter; Play is one
attempt at it.

1. **Start battle.** Copies the setup — positions, HP, rosters — into a live
   battle at turn 1. The seed fixes the dice, so the same attempt replays
   identically and comparing two plans is a comparison rather than noise.
2. **Click a unit** (on the map or in the strip). Reachable tiles light up,
   accounting for terrain cost, your movement class, allies you can pass
   through but not stop on, and enemies who block outright.
3. **Click a lit tile to move there.** Anything in weapon range appears on the
   right; Attack rolls it for real and applies the damage both ways.
4. **Watch "if the enemy phase ran now."** It recomputes after every move.
   This is the whole game on Lunatic — a player phase is done when that table
   is acceptable, not when you have run out of units to move.
5. **End turn.** The enemy phase plans and rolls for real: enemies close,
   swing, and HP comes off. The log records every step.
6. **Didn't like it? Rewind.** Pick a turn and hit Rewind: positions, HP, who
   had acted and the log all go back to the start of that turn. *Restart
   chapter* is the bigger hammer — it throws away every turn.

Clearing the map or losing everyone closes the battle and banks the attempt to
the position store automatically, so history accumulates while you play.

Starting a new battle *is* the soft reset. The old attempt stays as history.

## Workflow B — plan a turn (every reset)

1. **Enter the draw** — *Lunatic+ only.* Soft reset, look at what the enemies
   rolled, tick the two skills on each. Two skills per enemy, always. This is
   the step people skip, and it is the step that decides whether the numbers
   mean anything — Counter and Luna+ on the same Barbarian is a different map.

   On any other difficulty, skip this: there is no redraw, you entered the
   fixed skills in Workflow A, and the position you are looking at is the same
   one you were looking at last reset. That is why recorded attempts converge
   so much faster below Lunatic+.
2. **Place your units** where you are considering putting them.
3. **Run analysis.** Read it in this order:
   - **survives** — anything under ~98% is a unit you can lose. There is no
     safe number below 100 on Classic.
   - **naive vs AI** — where they differ, the AI is concentrating fire. A unit
     with naive 5 / AI 2 is fine; naive 1 / AI 1 at 26% is about to die.
   - **Assignments** — who attacks whom, from which tile, and whether the model
     thinks it's a kill.
   - **Robustness** — `robust` means every disputed AI rule gives the same
     answer and you can trust the plan. `fragile` names the rule it depends on:
     take the turn, then record what really happened.
4. **Survey tiles.** Pick a unit and its Mov, hit Survey. Every reachable tile
   gets a survival bar. This is the fastest way to find the one tile that is
   100% when its neighbours are 40%.
5. **Record the attempt.** Cleared, lost a unit, or reset. This is the part
   that compounds — see below.

## Workflow C — before the chapter

**Stat targets.** Set levels available and how many hits you expect to eat,
then Check. It reads every enemy on the map and tells you the bars they set:
*Chrom needs Spd 13 to avoid being doubled — he's on 9, odds `coin-flip`.*
Odds are exact binomials over the remaining level-ups, not simulations. A unit
that comes back `bench or reclass` is not going to make it on growths alone,
which is your cue to feed it kills, reclass it, or leave it home.

**Team.** Set deploy slots, optionally force units in (`Chrom`), hit Build. It
scores every *ordered* pairing — lead fights, partner donates stats and Dual
rates — so both directions appear and they are genuinely different units.

## Why recording attempts is worth the two clicks

Positions are hashed twice. The exact hash is for replay. The **bucketed** hash
folds HP into quarters, so 24/24 and 23/24 count as the same position while
6/24 doesn't. That's deliberate: exact HP never repeats across resets, so an
exact index would hold one sample per key forever and tell you nothing.

After a dozen attempts the panel starts answering back:

> `d384a974` — 11 attempts, 27% cleared, 45% lost someone (usually Lissa)

That is the empirical number, and where it disagrees with the simulation, the
empirical number is right. Feed the disagreements back by re-running the
robustness check on that turn.

## Gotchas

- **Deleting a tile's contents** is the `erase` brush, which clears terrain,
  objects, enemies and units on that tile.
- **Repainting** replaces rather than stacks, so you can't accidentally get two
  enemies on one square.
- **Position history keys on the chapter *number*, not the row.** Two chapters
  both numbered `2` with identical units share history. That's correct, but it
  surprises you if you make scratch copies — give them distinct numbers.
- **Enemy stats are not validated.** Nothing stops you entering a Barbarian
  with 40 Speed. Garbage in, confidently wrong probabilities out.
- **`DEFAULT_TERRAIN` values are my sketch, not verified Awakening tables.**
  Def and Avo bonuses per terrain are the least trustworthy numbers in the
  project. Correct them in `feaw/threat.py` when you have real values.
- **The AI model is unconfirmed.** Everything else is sourced from published
  formulas; targeting is not. That's what the robustness flag is for.
- **Back up before a schema change.** Your chapters live in one SQLite file and
  there is no undo. `cp fe13.db backups/fe13-$(date +%F).db` costs nothing.
  Running the app applies any new columns automatically (`db.migrate`), and it
  never touches existing rows — but a backup is still the cheap insurance.
- **`demo.py` writes to `demo-scratch.db`, not `fe13.db`.** It used to rebuild
  the live database from empty, which deleted whatever you had entered. If you
  are on an older copy, do not run it.
- **Changing difficulty does not rewrite enemies you already placed.** Skills
  ticked under Lunatic+ stay on those enemies; the picker just stops offering
  them. Clear them by hand if you switch a chapter over.

## Where the numbers come from

The web app contains no analysis logic. It loads a chapter out of SQLite and
hands it to `feaw/threat.py`, `feaw/ai.py`, `feaw/team.py` and
`feaw/targets.py`. If a number looks wrong, it is wrong in the library, and
there is a test file for each one.
