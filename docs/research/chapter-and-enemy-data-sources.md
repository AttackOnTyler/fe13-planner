# FE13 chapter and enemy data: is there a trustworthy source?

Research for issue [#2](https://github.com/AttackOnTyler/fe13-planner/issues/2). Investigated 2026-08-04.

**Short answer: yes — but not one source.** The complete board exists in the game's own
files and is fully readable with an actively maintained, GPL-licensed toolchain
(Paragon + Exalt). A separately-compiled community dataset (Fire Emblem Wiki) covers
every chapter at every difficulty with stats, inventory, skills and reinforcement turns,
but carries **no coordinates and no terrain grid**. Neither source has ever been shipped
as a downloadable dataset — both require work to produce one. The hand-authoring
nightmare scenario is **off the table**; the hybrid is real.

Every claim below is tagged:

- **[SOURCED]** — published and citable, URL given.
- **[MODELLING CHOICE]** — ours, defensible, unverified.
- **[UNCONFIRMED]** — nobody has documented it publicly, as far as this search found.

Where a source is a write-up *of* another source rather than the thing itself, it is
labelled **(secondary)**.

---

## 1. Method, and its one real limit

"Primary" here means the game's own data structures, or the tool definitions that parse
them byte-for-byte. Where I cite Paragon, I am citing a machine-readable schema that
must match the ROM to function — not somebody's prose about the ROM.

**Limit, stated up front:** this investigation had **no ROM, no 3DS and no emulator
available**, so I could not perform the spot-check-against-the-actual-game that issue #2
asks for. What I did instead was a **cross-source agreement check** between two datasets
compiled independently, in different languages, from different extractions (§7). That is
weaker than running the game. It should be redone with a real dump before the importer
is trusted. **[MODELLING CHOICE]** — treating cross-source agreement as a proxy for
in-game verification.

---

## 2. Source inventory

### A. The game files themselves, via Paragon — the primary source

[thane98/paragon](https://github.com/thane98/paragon) is "a toolkit for editing and
creating editors for FE13, FE14, and FE15"
([README](https://github.com/thane98/paragon/blob/poetry/README.md)). It is
**GPL-3.0**, 72 stars, last pushed **2026-04-13**, latest release **v2.3.14 on
2026-01-24** (`gh api repos/thane98/paragon`,
[releases](https://github.com/thane98/paragon/releases)). Actively maintained.
**[SOURCED]**

Paragon does not ship game data. It ships **YAML type definitions that decode it**, and
those definitions are the best public documentation of the FE13 formats that exists.
The FE13 file map
([`Data/FE13/Stores/Multis.yml`](https://github.com/thane98/paragon/blob/poetry/Data/FE13/Stores/Multis.yml)):

| Store | romfs path | Contents |
|---|---|---|
| `dispos` | `data/dispos/**/*.bin.lz` | Spawns per chapter, grouped into factions |
| `person` | `data/person/**/*.bin.lz` | Per-chapter unit definitions (class, level, growths, skills) |
| `grids` | `data/terrain/**/*.bin.lz` | Terrain grid |
| `map_configs` | `map/data/*.bin` | Map config |
| `landscape` | `data/landscape/**/*.bin.lz` | Landscape |

Chapter → file resolution is a plain string substitution on the chapter ID
([`fe13_chapters.py`](https://github.com/thane98/paragon/blob/poetry/paragon/core/services/fe13_chapters.py)):
`CID_X` → `data/dispos/X.bin.lz`, `data/person/X.bin.lz`, `data/terrain/X.bin.lz`,
`map/data/X.bin`, `scripts/X.cmb`. **[SOURCED]**

Independently corroborated by an unrelated MIT-licensed project: the Awakening
Randomizer opens `/data/dispos/P001.bin.lz`, `/data/dispos/001.bin.lz` …
`/data/dispos/X001.bin.lz` and `/data/person/static.bin.lz`
([`FileChecker.java`](https://github.com/rambon99/Fire-Emblem-Awakening-Randomizer/blob/main/main/Program/FileChecker.java),
[`BinFiles.java`](https://github.com/rambon99/Fire-Emblem-Awakening-Randomizer/blob/main/main/Structure/BinFiles.java)).
Chapter file basenames are `P001`/`P002` (premonition/prologue), `001`–`0NN` (main
story), `X0NN` (paralogues)
([`Chapters.xml`](https://github.com/rambon99/Fire-Emblem-Awakening-Randomizer/blob/main/main/Data/Chapters.xml)).
**[SOURCED]**

**What a dispos Spawn record contains**
([`Data/FE13/Types/Dispo.yml`](https://github.com/thane98/paragon/blob/poetry/Data/FE13/Types/Dispo.yml),
0x74 bytes per spawn, grouped under named `Faction` records):

- `pid` — the character/unit ID, which points into the chapter's person file
- `team` — 0 Player / 1 Enemy / 2 Ally
  ([`Data/FE13/UI/Modules/Spawn.yml`](https://github.com/thane98/paragon/blob/poetry/Data/FE13/UI/Modules/Spawn.yml))
- `coord_1`, `coord_2` — **two** 2-byte coordinate pairs
- `spawn_condition` (string) and four `spawn_flags` bytes
- `item_1` … `item_5` plus a 4-byte bitflag block per item — **a full five-slot inventory**
- **AI: `action`/`action_param`, `mission`/`mission_param`, `attack`/`attack_param`,
  `move`/`move_param`** — eight string fields, grouped in Paragon's UI under a group box
  literally titled "AI"

**Difficulty is encoded per spawn, in one file.** Paragon's FE13 spawn UI names the
bitflags: `spawn_flags_1` bit 6 = **Normal**, bit 7 = **Hard**; `spawn_flags_2` bit 0 =
**Lunatic**. Other named bits: Forced Unit, Deployment Slot, Recruit at End of Chapter,
New Player Unit (?), Boss (?), Can't move
([`Spawn.yml`](https://github.com/thane98/paragon/blob/poetry/Data/FE13/UI/Modules/Spawn.yml)).
So a single `dispos` file per chapter carries **all three difficulties' rosters**,
difficulty-tagged at the spawn level. **[SOURCED]**

**What a person record contains**
([`Data/FE13/Types/Person.yml`](https://github.com/thane98/paragon/blob/poetry/Data/FE13/Types/Person.yml),
568 bytes): `pid`, `job` (class), `level`, `autolevel_type`, `player_growths`,
`enemy_growths`, `modifiers`, six weapon-rank bytes, `army` — and the per-difficulty
block:

- `hard_bonus`, `lunatic_bonus` (u8 each)
- `skill_1`…`skill_5`, plus `hard_skill_1/2` and `lunatic_skill_1/2`
- `normal_random_skill_set` / `_chance` / `_count`, and the same triplet again for
  `hard_` and `lunatic_`

Class-side inputs are in
[`Data/FE13/Types/Job.yml`](https://github.com/thane98/paragon/blob/poetry/Data/FE13/Types/Job.yml):
`base_stats`, `player_growths`, `enemy_growths`, `max_stats`, `pair_up_bonuses`, class
skills and `lower_enemy_skill_*`. **[SOURCED]**

**This is the single most important structural fact in this document:** FE13 does not
store a flat per-difficulty stat block for each enemy. It stores a class, a level, an
autolevel type, growth bytes, and a difficulty bonus — and **derives** the stats. There
is no table anywhere in the ROM you can read "Lunatic Chapter 5 Barbarian has 38 HP"
out of. Someone, at some point, has to reimplement the autolevel routine. **[SOURCED]**
(that the fields are these; the algorithm itself is §6).

**Terrain** ([`Data/FE13/Types/Grid.yml`](https://github.com/thane98/paragon/blob/poetry/Data/FE13/Types/Grid.yml)):
a 1032-byte record — `map_width` (i32), `map_height` (i32), and a **fixed 1024-byte
grid**, indexed by Paragon as `raw[row * 32 + col]` over a 32×32 field
([`fe13_chapters.py`](https://github.com/thane98/paragon/blob/poetry/paragon/core/services/fe13_chapters.py),
`terrain_to_colors`). Each byte is an index into the global tile table
([`Data/FE13/Types/Terrain.yml`](https://github.com/thane98/paragon/blob/poetry/Data/FE13/Types/Terrain.yml)):
`Tile` = 28 bytes with `tid`, display `name`, a `category` pointer, and
`footstep_sound`. **The tile grid is fully available.** **[SOURCED]**

**Terrain costs are the hole in it.** The same file defines `TerrainCosts` as a
284-byte record whose entire body is `tmp: bytes[284]` — i.e. Paragon reads the block
but has never decoded it. Movement cost, avoid, defence bonus and healing per tile type
are **not** parsed by the best FE13 tool in existence. **[UNCONFIRMED]** — no public
decode of FE13's `TerrainCostData` was found.

Also present: `Chapter` records in `GameData.bin.lz` carrying `cid`, `ceid`, name,
description, parent, `requirement`, `chapter_type`, and shop/merchant inventories
([`Data/FE13/Types/Chapter.yml`](https://github.com/thane98/paragon/blob/poetry/Data/FE13/Types/Chapter.yml)).
Notably **no turn limit, no victory condition, and no dispos/terrain pointer** — the
file linkage is by naming convention only. There is **no difficulty table in
`GameData`** at all
([`Data/FE13/Types/GameData.yml`](https://github.com/thane98/paragon/blob/poetry/Data/FE13/Types/GameData.yml)
lists 22 tables; none is difficulty-related). **[SOURCED]**

### B. Chapter event scripts, via Exalt — where reinforcement turns actually live

[thane98/Exalt](https://github.com/thane98/Exalt), **GPL-3.0**, 18 stars, last pushed
**2021-12-08** — "a script editor for 3DSFE" that decompiles the `.cmb` scripts into a
readable language. Older and less maintained than Paragon. **[SOURCED]**

Paragon bundles Exalt's FE13 standard library, and the declared engine functions include
`ev::DisposLoad(p0)`, `ev::Dispos(p0, p1)`, `ev::DisposWait()`, `ev::DisposIsWait()`,
`ev::DisposFree()`, **`ev::TurnGet()`** and **`ev::DifficultyGet()`**
([`resources/exalt/std/fe13/functions.exl`](https://github.com/thane98/paragon/blob/poetry/resources/exalt/std/fe13/functions.exl)).
**[SOURCED]**

The consequence: **reinforcement waves and their arrival turns are not a data table.
They are imperative code** — a chapter script that branches on turn number and
difficulty and then loads a dispos faction. Any importer that wants reinforcement
timing must either decompile and statically analyse `scripts/*.cmb` per chapter, or take
the turn numbers from a community source. **[SOURCED]** that the mechanism is scripted;
**[UNCONFIRMED]** whether anyone has published a systematic extraction of FE13
reinforcement triggers from those scripts.

### C. Fire Emblem Wiki (fireemblemwiki.org) — the best community dataset, all difficulties

Licensed **CC BY-SA 3.0**
([Fire Emblem Wiki:Copyrights](https://fireemblemwiki.org/wiki/Fire_Emblem_Wiki:Copyrights)) —
so it is legally reusable with attribution. It runs MediaWiki with an **open
`api.php`**, so wikitext is machine-harvestable; the human-facing pages 403 some
fetchers but `https://fireemblemwiki.org/w/api.php?action=parse&page=…&prop=wikitext`
works. **[SOURCED]**

[Category:Chapters of Fire Emblem Awakening](https://fireemblemwiki.org/wiki/Category:Chapters_of_Fire_Emblem_Awakening)
contains **50 chapter articles** (premonition, 25 main-story, paralogues, endgames),
plus a separate DLC category. Structure of a chapter article, e.g.
[Awakening (chapter)](https://fireemblemwiki.org/wiki/Awakening_(chapter)) and
[The Exalt and the King](https://fireemblemwiki.org/wiki/The_Exalt_and_the_King):

- **Chapter data**, tabbed Normal / Hard / Lunatic: victory condition, defeat condition,
  ally count, enemy count with a separate reinforcement count, the map image, and
  **`col=` and `row=` — the map's grid dimensions**.
- **Enemy data**, tabbed **Normal / Hard / Lunatic(+)**: per unit — name, class, level,
  **quantity**, HP/Str/Mag/Skl/Spd/Lck/Def/Res, Mov, full inventory with **drop flags**,
  skills, and a free-text `notes` field that carries the AI in prose
  ("Immediately begins moving unprovoked", "Begins moving unprovoked on turn 6").
- **Reinforcements**, per difficulty, with turn numbers and spawn origin in prose:
  "Turns 2–5 *(Lunatic)*/3–6 *(Normal/Hard)* — 1 Wyvern Lord with a Spear from the
  furthest northeastern fort". **[SOURCED]**
- **Boss data**, tabbed per difficulty, with weapon ranks.
- **Event tiles**, given as explicit coordinates: "Column 17, row 13".

Coverage sample — 20 chapter articles fetched via the API, counting
`ChapUnitCellFE13` templates and `tab3=Lunatic` tabs:

| Chapter | enemy blocks | Lunatic tab | reinf. section | grid |
|---|---|---|---|---|
| Invisible Ties (premonition) | 1 | – | – | 25 col |
| Shepherds | 18 | yes | – | 15 col |
| Sickle to Sword | 25 | yes | – | 18 col |
| The Exalt and the King | 32 | yes | yes | 16 col |
| Emmeryn | 55 | yes | yes | 20 col |
| Mad King Gangrel | 62 | yes | yes | 20 col |
| The Conqueror | 101 | yes | yes | 29 col |
| To Slay a God | 129 | yes | yes | 29 col |
| Grima | 63 | yes | yes | 25 col |
| Disowned by Time (paralogue) | 79 | yes | yes | 16 col |

*(full sample of 20 in the commit history of this investigation; every non-premonition
chapter sampled had a populated Lunatic tab and grid dimensions.)* No FE13 chapter
article sampled appears in
[Category:Articles missing stat data](https://fireemblemwiki.org/wiki/Category:Articles_missing_stat_data).
**[SOURCED]**

**Lunatic+ is explicitly covered, and explicitly non-deterministic.** From
[Warrior Realm](https://fireemblemwiki.org/wiki/Warrior_Realm): *"Lunatic+ mode is set
up exactly the same as Lunatic mode, only varying by enemies having two additional
skills at random from the following pool"* — Pass, Hawkeye, Luna+, Vantage+, Counter,
Aegis+, Pavise+. This is why the wiki tabs it as "Lunatic(+)" rather than giving it its
own table. **[SOURCED]**, and it matches the ROM structure exactly: the
`lunatic_random_skill_set` / `_chance` / `_count` fields in `Person.yml`.

**Maps are screenshots, not data.** `File:Cm fe13 24.png` is described as *"Map of
Chapter 24 on Normal mode… Taken using Luma3DS's built-in screen capture function"*
([file page](https://fireemblemwiki.org/wiki/File:Cm_fe13_24.png)), under a generic
`{{Copyright}}` (game-asset) tag rather than CC BY-SA. Per-difficulty variants exist:
`Cm fe13 24.png` / `Cm fe13 24 h.png` / `Cm fe13 24 l.png`. Both the Normal and Lunatic
images are **156×126 px**, against the article's stated `col=26, row=21` — exactly
**6 px per tile** ([Normal](https://cdn.fireemblemwiki.org/9/9a/Cm_fe13_24.png),
[Lunatic](https://cdn.fireemblemwiki.org/4/4e/Cm_fe13_24_l.png)). Viewing them, the
images show terrain **with unit markers placed** — blue diamonds for player, red for
enemy. **[SOURCED]**

That means enemy *positions* are technically recoverable from these images at 6 px/tile,
and terrain types are recoverable by colour classification — but only as
"an enemy stands here", with no link to *which* stat block, and terrain only as a lossy
guess. **[MODELLING CHOICE]** if we ever do it; do not mistake it for data.

### D. Serenes Forest — Lunatic only, and the main site says so

The Awakening index at [serenesforest.net/awakening](https://serenesforest.net/awakening/)
lists **"Enemy Data (On Hold)"**, linking out to the wiki. The main site carries Boss
Data, character/class base stats, growths and max stats, item locations and a world map —
**no chapter enemy tables and no terrain tables**. **[SOURCED]**

The wiki ([EmblemWiki](https://wiki.serenesforest.net/index.php/Awakening_Enemy_Data))
does hold real tables, but the difficulty split is lopsided. Enumerated via its
`allpages` API:

| Prefix | Pages | Coverage |
|---|---|---|
| `Awakening LM Enemy Data:` | **104** | Prologue, Chapters 1–25, Endgame/Final, all 13 paralogues, SpotPass, DLC |
| `Awakening NM Enemy Data:` | **19** | SpotPass and DLC **only** — no main story, no paralogues |
| `Awakening HM Enemy Data:` | **7** | SpotPass and DLC **only** |
| `Awakening Enemy Data:` (untagged) | 18 | Chapter 1, Premonition, DLC/SpotPass fragments |

So Serenes is, for practical purposes, a **Lunatic-only** dataset for the campaign.
The index page's Normal and Hard links are largely redlinks. **[SOURCED]**

Field coverage, e.g.
[Awakening LM Enemy Data: Chapter 5](https://wiki.serenesforest.net/index.php/Awakening_LM_Enemy_Data:_Chapter_5):
Name, Class, LV, HP, Str, Mag, Skl, Spd, Luck, Def, Res, Mov, Weapon Rank, Equipment,
Skills — split into a "Starting" table plus **reinforcement tables headed by turn
number** (Turn 3, Turn 5, Turn 6). **No coordinates, no AI.** Random skills are marked
as such: *"Random — Strength +2, Tantivy, or Nothing"*. **[SOURCED]**

**These pages are secondary.** Each carries an explicit upstream credit. Chapter 5 says
*"Source: http://kamikouryaku.com/fe/kakusei/"*; the DLC pages, e.g.
[Apotheosis](https://wiki.serenesforest.net/index.php/Awakening_Enemy_Data:_Apotheosis),
say *"Source: FEA 2ch strategy wiki — http://www18.atwiki.jp/fireemblem3ds/"*.
**They are translations of Japanese community strategy wikis, not extractions.**
**[SOURCED]** (secondary). Last edited **26 August 2014** (Chapter 5) and
**3 June 2013** (Apotheosis) — effectively frozen for a decade. **[SOURCED]**

Licence: no CC notice was found on EmblemWiki's copyright page or footer. **Treat
Serenes wiki content as all-rights-reserved unless clarified.** **[UNCONFIRMED]**

### E. Extraction tooling and the ROM route

- [SciresM/FEAT](https://github.com/SciresM/FEAT) — "Fire Emblem Archive Tool", **GPL-2.0**,
  35 stars, last pushed 2021-06-22. Decompresses the `.bin.lz` archives. Its
  compression routine has been reimplemented in Java inside the randomizer
  (`main/FEATCompression/`,
  [MIT](https://github.com/rambon99/Fire-Emblem-Awakening-Randomizer/blob/main/LICENSE)).
  **[SOURCED]**
- Getting a romfs at all requires dumping your own cartridge/CIA on a hacked 3DS.
  **[SOURCED]** that this is the route (Paragon's own instructions assume "extract the
  romfs so you have the game files in a folder").

**Licensing of the data itself: there is none.** The *tools* are GPL-2.0/GPL-3.0/MIT.
The *extracted content* is Nintendo/Intelligent Systems copyright, and no source found
distributes FE13 romfs data or claims a licence over it. Practical consequence:
**we can ship an importer, we cannot ship the import.** Any baseline we ship must
either be derived from CC BY-SA wiki text (with attribution), or generated on the user's
machine from their own dump. **[SOURCED]** for the licences; **[MODELLING CHOICE]** for
that conclusion.

### F. Things that turned out not to be sources

- **No published FE13 chapter/enemy dataset exists on GitHub.** A search of 30 FE13
  repositories and GitHub-wide code searches for `data/dispos`, `CID_`+dispos and
  spawn-coordinate patterns returned tooling (Paragon, randomizer, save editors) and
  zero extracted-data repositories. **[SOURCED]** (negative result, as of 2026-08-04.)
- **Save editors are the wrong shape.**
  [Dani88alv/fire-editor-awakening](https://github.com/Dani88alv/fire-editor-awakening)
  (GPL-3.0, active 2026-07) edits a *save file* — your units and story flags — not
  chapter dispositions. **[SOURCED]**
- **The Fates format wiki does not cover this.**
  [RainThunder/fefates-tools File Formats](https://github.com/RainThunder/fefates-tools/wiki/File-Formats)
  documents container formats (BIN/LZ/BCH/…) but says nothing about dispos fields, AI or
  coordinates. **[SOURCED]** (negative result.)

---

## 3. Field-by-field: what actually exists, where

| Field the search engine needs | Game files (Paragon) | Fire Emblem Wiki | Serenes (LM) |
|---|---|---|---|
| Class | ✅ `Person.job` | ✅ | ✅ |
| Level | ✅ `Person.level` | ✅ | ✅ |
| Exact stats | ⚠️ **derived, not stored** (§6) | ⚠️ given, but as **ranges** (`52~53`) | ✅ single values |
| Equipped weapon | ✅ `item_1` | ✅ (first inventory entry) | ✅ |
| Full inventory (5 slots) | ✅ `item_1`–`item_5` + bitflags | ✅ incl. **drop** markers | ⚠️ equipment only, drops inconsistent |
| Skills | ✅ fixed + per-difficulty + random-pool params | ✅ incl. "can have 0–1 at random" | ✅ incl. "Random — X, Y, or Nothing" |
| Faction / team | ✅ `team`, `Faction` name, `Person.army` | ✅ implicitly | ✅ implicitly |
| **Starting tile** | ✅ `coord_1`/`coord_2` | ❌ **absent** (map screenshot only) | ❌ **absent** |
| **AI behaviour tag** | ⚠️ 8 fields present, **semantics undocumented** | ⚠️ prose notes only | ❌ |
| Reinforcement wave | ✅ via faction + `spawn_condition` + script | ✅ prose list per difficulty | ✅ turn-headed tables |
| **Reinforcement arrival turn** | ⚠️ **in `.cmb` script code**, not a field | ✅ explicit, per difficulty | ✅ explicit (Lunatic) |
| Map dimensions | ✅ `Grid.map_width/height` | ✅ `col=` / `row=` | ❌ |
| **Tile grid (terrain)** | ✅ 1024-byte grid + tile table | ❌ image only | ❌ |
| **Terrain movement cost / avoid / def** | ❌ `TerrainCosts` **undecoded** | ❌ | ❌ |
| Victory / defeat condition | ❌ not in `Chapter` record | ✅ | ❌ |
| Event tile positions | ⚠️ presumably in map config | ✅ as `Column N, row N` | ❌ |
| Turn limit | ❌ | ⚠️ only where it is a victory condition | ❌ |

---

## 4. Difficulty coverage — the headline

| Difficulty | Game files | Fire Emblem Wiki | Serenes wiki |
|---|---|---|---|
| Normal | ✅ `spawn_flags_1` bit 6 | ✅ tab 1 | ❌ (DLC/SpotPass only) |
| Hard | ✅ `spawn_flags_1` bit 7 | ✅ tab 2 | ❌ (DLC/SpotPass only) |
| Lunatic | ✅ `spawn_flags_2` bit 0 + `lunatic_bonus` + `lunatic_skill_*` | ✅ tab 3 | ✅ complete |
| Lunatic+ | ⚠️ **not a separate difficulty** — a flag over Lunatic that activates random skill draws | ✅ folded into tab 3, pool documented in prose | ❌ |

**Lunatic+ never has a fixed board.** It is Lunatic plus two randomly drawn skills per
enemy from a seven-skill pool
([Warrior Realm](https://fireemblemwiki.org/wiki/Warrior_Realm)). **[SOURCED]**

And the randomness does not start at Lunatic+. Fire Emblem Wiki annotates generic
enemies on **Normal** with *"Can have 0–1 skill(s) at random"*
([Awakening (chapter)](https://fireemblemwiki.org/wiki/Awakening_(chapter))), matching
the `normal_random_skill_chance` / `_count` fields in the ROM. In the 20-chapter sample,
random-skill annotations appear 0–126 times per article. **[SOURCED]**

**Implication for a risk-ranking engine, and it is not a small one:** an FE13 enemy is
not a fixed stat block. It is a distribution over stat blocks — stats varying by
autolevel growth rolls, skills varying by random draw. Any "risk" number the search
engine produces is a risk *over enemy uncertainty as well as combat RNG*.
**[MODELLING CHOICE]** — how we collapse that (worst case? expected case? explicit
range?) is a design decision this research does not settle, and it should be settled
before the ranking is built.

---

## 5. Terrain

**The grid exists and is clean.** `data/terrain/<chapter>.bin.lz` → width, height, and a
1024-byte 32×32 tile-index array over a global tile table with names and categories
([Grid.yml](https://github.com/thane98/paragon/blob/poetry/Data/FE13/Types/Grid.yml),
[Terrain.yml](https://github.com/thane98/paragon/blob/poetry/Data/FE13/Types/Terrain.yml)).
Paragon renders it and lets you paint it, so the decode is exercised in production, not
theoretical. **[SOURCED]**

**Nowhere else has it.** Fire Emblem Wiki gives dimensions and a 6 px/tile screenshot;
Serenes gives nothing. **[SOURCED]**

**The per-tile combat/movement effects are the true gap.** `TerrainCostData` is 284
undecoded bytes even in Paragon. If the search engine needs movement cost per class per
tile, plus terrain avoid/defence bonuses, that is either a fresh reverse-engineering job
or a hand-authored table. **[UNCONFIRMED]** / will become **[MODELLING CHOICE]**.

---

## 6. The autolevel algorithm — the deepest hole

FE13 stores class bases, class growths, enemy growths, character modifiers, a level, an
`autolevel_type`, and `hard_bonus`/`lunatic_bonus`
([Person.yml](https://github.com/thane98/paragon/blob/poetry/Data/FE13/Types/Person.yml),
[Job.yml](https://github.com/thane98/paragon/blob/poetry/Data/FE13/Types/Job.yml)). It
does **not** store the resulting stats.

No public specification of how those inputs combine was found. Searches of Fire Emblem
Wiki (`autolevel`) and Serenes EmblemWiki (`Awakening enemy growth`) returned nothing.
**[UNCONFIRMED]**

Fire Emblem Wiki's stat *ranges* — *"Stats with two figures separated by a ~ are
presented as a range, representing stats that vary due to random growths"*
([Awakening (chapter)](https://fireemblemwiki.org/wiki/Awakening_(chapter))) — are
evidence that the community has empirically bounded the outcome without publishing the
routine. Serenes's single values are, by contrast, one sample or one convention;
which is not stated. **[SOURCED]** for the wiki's own caveat; **[UNCONFIRMED]** for what
Serenes's single numbers actually represent.

**Consequence:** a from-ROM importer cannot produce stats without solving this. A
wiki-derived importer sidesteps it entirely by taking the community's numbers. This is
the strongest argument for the wiki being the *stat* source even if the ROM is the
*position* source.

---

## 7. Verification: the cross-source spot-check I could run

Fire Emblem Wiki (uncited, English, compiled in-house) vs. Serenes EmblemWiki
(translated from `kamikouryaku.com`, Japanese) for the **same unit**: Orton, boss of
Chapter 5, Lunatic.

| | Class | Lv | HP | Str | Mag | Skl | Spd | Lck | Def | Res | Mov | Rank | Weapon | Skill |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| [FE Wiki, Lunatic tab](https://fireemblemwiki.org/wiki/The_Exalt_and_the_King) | Wyvern Rider | 9 | 41 | 18 | 0 | 13 | 12 | 11 | 13 | 1 | 7 | Axe A | Tomahawk (+ Bullion M, drop) | Tantivy |
| [Serenes LM Ch.5](https://wiki.serenesforest.net/index.php/Awakening_LM_Enemy_Data:_Chapter_5) | Wyvern Rider | 9 | 41 | 18 | 0 | 13 | 12 | 11 | 13 | 1 | 7 | Axe A | Tomahawk | Tantivy |

**Exact agreement on all thirteen shared fields.** Two datasets compiled independently,
in different languages, a decade apart, agree to the digit. **[SOURCED]**

One asymmetry worth noting: Fire Emblem Wiki records the **Bullion (M) drop**; the
Serenes row does not. Confirms Fire Emblem Wiki as the richer of the two. **[SOURCED]**

A second, structural check: Fire Emblem Wiki's stated grid for Chapter 24 (`col=26,
row=21`) times 6 px equals exactly the 156×126 px map image it links. The wiki's
dimensions are internally consistent with its own assets. **[SOURCED]**

**Still not done: a check against the running game.** Both wikis could share a common
Japanese ancestor and be wrong together. Recommend one manual verification pass — open
one chapter's `dispos`/`person`/`terrain` in Paragon against a real dump and diff every
enemy against the wiki article — **before** the importer is trusted.

---

## 8. What is missing everywhere — i.e. the editor's mandatory feature list

Nothing outside the ROM has these, and some are missing even there:

1. **Per-enemy starting tile.** Only in `dispos` (`coord_1`/`coord_2`). Absent from both
   wikis. If we import from wiki text, **every unit position is hand-placed.** This is
   the single largest hand-authoring cost.
2. **Which of `coord_1` / `coord_2` is the start tile.** Paragon exposes both and lets
   you set either or both
   ([`coordinate_change_type.py`](https://github.com/thane98/paragon/blob/poetry/paragon/model/coordinate_change_type.py))
   without documenting the difference. **[UNCONFIRMED]** — must be resolved empirically.
3. **AI behaviour semantics.** The eight `action`/`mission`/`attack`/`move` string fields
   are readable; **what their values mean is undocumented for FE13.** A search of
   Fire Emblem Universe (which has "Official AI Documentation" threads for FE7 and FE8)
   found **no FE13 equivalent**. **[UNCONFIRMED]** The wikis reduce AI to prose
   ("begins moving unprovoked on turn 6"), which is roughly a three-state model:
   stationary / aggressive / turn-triggered. **[MODELLING CHOICE]** to adopt that.
4. **Reinforcement triggers as data.** They are script code. Wiki prose gives turns and
   a landmark ("from the northeastern fort") — not tiles.
5. **Terrain movement cost / avoid / defence per tile.** Undecoded everywhere.
6. **The autolevel algorithm** (§6).
7. **Turn limits and non-rout victory conditions** in machine-readable form. Fire Emblem
   Wiki has them in prose; the ROM's `Chapter` record does not carry them.
8. **Lunatic+ skill draws.** Unknowable in principle — resolved per playthrough.

**Therefore the hand-editor must be able to author, at minimum:**

- place and move any unit on the grid (both coordinates, if they differ)
- edit stats as a **value or a range**, never assuming a scalar
- edit a 5-slot inventory with equipped/drop flags
- attach fixed skills **and** declare a random-skill pool with count and chance
- set an AI tag from a small vocabulary, plus a "starts moving on turn N" trigger
- define reinforcement waves: turn (or turn range), per difficulty, with spawn tiles
- paint terrain tiles and edit the movement/avoid/defence cost table per tile type
- set map dimensions, victory/defeat conditions and turn limit
- toggle every one of the above **per difficulty**, with Lunatic+ as a modifier over
  Lunatic rather than a fourth board

---

## 9. RECOMMENDATION

**Hybrid. Two importers, one editor, and the editor is not optional.**

Hand-authoring 25 chapters × 3 difficulties is **not** required — that scenario is
disproven. But no single import gets you a complete board either.

**Import layer 1 — Fire Emblem Wiki, as the default baseline.** Harvest wikitext via
`https://fireemblemwiki.org/w/api.php?action=parse&prop=wikitext`, parsing the
`ChapUnitCellFE13`, `BossStats FE13` and `ChapData` templates plus the Reinforcements
section. This gets you, for **all 50 chapters at all three difficulties**: rosters,
counts, levels, stats (as ranges), inventories with drops, skills, reinforcement turns,
victory conditions and map dimensions. It is **CC BY-SA 3.0**, so shippable with
attribution — the only source in this whole investigation that is. Ship the attribution.

**Import layer 2 — the user's own ROM, optional, for geometry.** A Paragon-compatible
reader for `data/dispos`, `data/person` and `data/terrain` supplies exactly what layer 1
cannot: **the terrain grid and the per-enemy starting tiles**, difficulty-tagged by
spawn flags. Gate it behind "point me at your extracted romfs". Never ship the output.
Reuse Paragon's YAML type definitions as the spec — they are GPL-3.0 and known-good.

**Author by hand — only the residue.** Terrain cost/avoid tables (one global table, not
per chapter — cheap). AI tag vocabulary. And, for anyone without a ROM, unit positions.

**Sequencing, and this matters for the schedule:** build layer 1 first and confirm the
search engine actually works on rough positions before investing in layer 2. If it
doesn't, layer 2's cost is wasted; if it does, layer 2 is a clean upgrade.

**Two decisions the orchestrator must make before ranking is built, neither of which
this research can settle:**

1. **Enemy stats are ranges, not values, and skills are partly random on every
   difficulty including Normal.** Decide now whether "risk" is computed against worst
   case, expected case, or an explicit interval. This changes the core data model, not
   just the display.
2. **Lunatic+ has no fixed board by design.** Either model it as Lunatic plus a
   probabilistic skill overlay, or scope it out of v1. Do not model it as a fourth
   difficulty with its own chapter data — the game does not.

**One verification task, before trusting anything:** diff one chapter — Chapter 5 is the
convenient one, since both wikis and this document already cover it — between a real
Paragon read of the romfs and the Fire Emblem Wiki article, field by field. Everything
above rests on two community datasets agreeing with each other, not on either agreeing
with the game.

---

## Appendix: every source, tiered

| Source | Tier | Licence | Currency |
|---|---|---|---|
| [thane98/paragon](https://github.com/thane98/paragon) FE13 type definitions | SOURCED, primary | GPL-3.0 | pushed 2026-04-13; rel. v2.3.14 2026-01-24 |
| [thane98/Exalt](https://github.com/thane98/Exalt) | SOURCED, primary | GPL-3.0 | pushed 2021-12-08 |
| [SciresM/FEAT](https://github.com/SciresM/FEAT) | SOURCED, primary | GPL-2.0 | pushed 2021-06-22 |
| [rambon99 Awakening Randomizer](https://github.com/rambon99/Fire-Emblem-Awakening-Randomizer) | SOURCED, corroborating | MIT | pushed 2025-02-14 |
| [Fire Emblem Wiki FE13 chapters](https://fireemblemwiki.org/wiki/Category:Chapters_of_Fire_Emblem_Awakening) | SOURCED, community (uncited compilation) | CC BY-SA 3.0 | live |
| [Serenes EmblemWiki `LM Enemy Data`](https://wiki.serenesforest.net/index.php/Awakening_Enemy_Data) | SOURCED, **secondary** (translated from JP wikis) | unstated — assume ARR | last edits 2013–2014 |
| [kamikouryaku.com/fe/kakusei](http://kamikouryaku.com/fe/kakusei/) | upstream of Serenes LM pages | unknown | unknown |
| [FEA 2ch strategy wiki](http://www18.atwiki.jp/fireemblem3ds/) | upstream of Serenes DLC pages | unknown | unknown |
| [serenesforest.net/awakening](https://serenesforest.net/awakening/) main tables | SOURCED (unit/class/item data only) | ARR | live; enemy data "On Hold" |
| [Dani88alv/fire-editor-awakening](https://github.com/Dani88alv/fire-editor-awakening) | SOURCED, not applicable (save editor) | GPL-3.0 | pushed 2026-07-03 |
| FE13 AI tag semantics | **UNCONFIRMED** | — | — |
| FE13 autolevel algorithm | **UNCONFIRMED** | — | — |
| FE13 `TerrainCostData` decode | **UNCONFIRMED** | — | — |
| `coord_1` vs `coord_2` meaning | **UNCONFIRMED** | — | — |
| A published FE13 chapter/enemy dataset | **does not exist** (searched 2026-08-04) | — | — |
