# Awakening enemy AI: what is documented, and what is folklore

Research for wayfinder issue #3. Target of the research: `feaw/ai.py`, the one layer
in this project that was never backed by a published formula.

**Date of research:** 2026-08-04.

## Bottom line

Awakening's AI is **half datamined and half folklore, and it is not the half the community
talks about.** Which behaviour each enemy runs — activation condition, movement mode,
attack/heal precedence, non-combat mission — is authored per spawn, and the full
enumeration has been recovered from the save format. What each behaviour *does* once the
enemy is awake — the target score, the tile score, the aggro radius — has never been
extracted for Awakening, Fates, Echoes or Engage. Nobody has decompiled it.

So the skeleton is sourceable and the scoring is not:

| Question | Best available tier |
| --- | --- |
| Which AI behaviour a given enemy runs | **T1** — four named slots per spawn, full value list recovered (§1) |
| What wakes a stationary enemy | **T1** on the *kinds* of trigger, **T3** on the radius (§3) |
| Movement with nothing reachable | **T1** — hold / nearest / fixed position / chase; no patrol (§4) |
| Healer, thief, village behaviour | **T1** — authored per spawn, destinations are literal coordinates (§7) |
| Random enemy skills | **T1** on the mechanism's shape, **T3** on the distribution (§6) |
| **Target selection** | **T3** — no formula published, and the sources contradict (§2) |
| **Enemy action order** | **T3** — genuinely nobody's answer (§8) |
| Pair-up, Dual Guard, terrain in scoring | **T3** throughout (§5) |

Consequence for the engine: the worst-case filter is unaffected. The expected-case ranking
rests entirely on a scoring function that does not exist in public, so it has to ship as a
**fitted model with a stated confidence** — never as a prediction (§10.5).

---

## 0. How to read this document

Every claim carries a tier. The tiers are not decorative — the project once shipped five
wrong constants because a widely-repeated number was written down as if it were a
measured one.

| Tier | Meaning |
| --- | --- |
| **T1 — SOURCED** | Derived from the game's own data or binary: datamined tables, save-format maps, editor type definitions that describe real records. Citable, and checkable by someone with a ROM. |
| **T2 — COMMUNITY CONSENSUS** | Widely repeated by players, never checked against game data. Forum posts, wikis asserting behaviour without evidence, strategy blogs, TV Tropes. Often *right*, never *verified*. |
| **T3 — UNCONFIRMED** | Nobody has established it, or the sources contradict each other and none has evidence. |

A wiki page is **not** T1 merely because it is a wiki. `serenesforest.net`'s enemy-stat
tables are T1 (they transcribe game data); its prose about how enemies "tend to" behave
would be T2. The single most important discipline in this document is refusing to promote
T2 to T1 because it sounds authoritative.

### Access caveat

One heavily-cited source could **not** be read: `forums.serenesforest.net` topic 40909,
"The Official AI Topic", the single most-cited Awakening AI thread. It is 403 to every
method tried and **has no Wayback snapshot**. The one quote attributed to it here came
from a search-engine extract and is flagged inline; it is T2, so nothing load-bearing
rests on it, but a human should read it by hand before relying on the wording.
`fireemblemwiki.org` is likewise 403 site-wide.

Everything quoted from `tvtropes.org`, `fireemblem.fandom.com`, `serenesforest.net`,
`wiki.serenesforest.net`, `gamefaqs.gamespot.com`, `fireemblemwod.com` and the tumblr
strategy blogs **was** read in full. (GameFAQs and TV Tropes refuse a plain fetch but
serve normally to `curl` with a browser user-agent; Fandom answers `?action=raw`. Worth
recording, because the next person will hit the same walls.)

The wider point: the richest surviving evidence for Awakening's AI is in GitHub
repositories, not in the forums the community treats as canonical. The forums are where
the folklore lives; the repositories are where the facts are.

---

## 1. The finding that reframes the question

The common belief — repeated in this project's own `feaw/ai.py` docstring — is that
"Awakening's AI has never been cleanly datamined in public". That is **half wrong**, and
the half that is wrong is important.

**T1 — Awakening stores a per-unit AI configuration in four named slots, and the
enumeration of legal values has been recovered.**

Awakening's chapter deployment files (`data/dispos/**/*.bin.lz`) give every spawned unit
four AI fields plus four parameter fields. Paragon's FE13 type definition lists them
explicitly, grouped in the editor under a box literally titled `AI`:

```yaml
- id: action        - id: action_param
- id: mission       - id: mission_param
- id: attack        - id: attack_param
- id: move          - id: move_param
```

- Record layout: <https://github.com/thane98/paragon/blob/main/Data/FE13/Types/Dispo.yml>
- The `AI` group box: <https://github.com/thane98/paragon/blob/main/Data/FE13/UI/Modules/Spawn.yml>
- Dispos file location: <https://github.com/thane98/paragon/blob/main/Data/FE13/Stores/Multis.yml>

The same four values are carried per-unit **in the save file**, at offsets `0xC`–`0xF` of
the unit's end block, with four parameters each at `0x10`–`0x2F`. `fire-editor-awakening`
maps them, and — crucially — documents the ID→label table and observed parameter values:

- ID tables: <https://github.com/Dani88alv/fire-editor-awakening/blob/master/src/main/java/com/danius/fireeditor/data/MiscDb.java>
- Offsets and parameter notes: <https://github.com/Dani88alv/fire-editor-awakening/blob/master/src/main/java/com/danius/fireeditor/savefile/units/mainblock/RawBlockEnd.java>

**T1 — The recovered FE13 AI vocabulary, verbatim from the source above.**

*Action (`0xC`) — the activation condition. This is the aggro field.*

| ID | Label | Observed parameter |
| --- | --- | --- |
| `0x00` | `AI_AC_Null` | |
| `0x01` | `AI_AC_Everytime` | |
| `0x02` | `AI_AC_AttackRange` | `numeric` |
| `0x03` | `AI_AC_AttackRangeExcludePerson` | `V_Default,PID_サイリ` |
| `0x04` | `AI_AC_BandRange` | |
| `0x0A` | `AI_AC_Turn` | |
| `0x0B` | `AI_AC_FlagTrue` | `FLAG_敵突撃`, `FLAG_セレナ敵対` (Severa), `FLAG_変化壁１開` … |
| `0x0D` | `AI_AC_TurnAttackRange` | |
| `0x0E` | `AI_AC_TurnBandRange` | |
| `0x0F` | `AI_AC_TurnAttackRangeHealRange` | |
| `0x10` | `AI_AC_FlagTrueAttackRange` | `FLAG_敵突撃` |
| `0x14` | `AI_AC_FlagTrueAttackRangeExcludePerson` | `FLAG_敵突撃,PID_サイリ` |

*Attack (`0xE`) — what the unit does once active.*

`AI_AT_Null`, `AI_AT_Attack`, `AI_AT_MustAttack`, `AI_AT_Heal`, `AI_AT_AttackToHeal`,
`AI_AT_AttackToMustHeal`, `AI_AT_MustAttackToMustHeal`, `AI_AT_Person` (param: unit ID),
`AI_AT_ExcludePerson` (param: unit ID), `AI_AT_X002Anna`, `AI_AT_X017Enemy`.

*Move (`0xF`).*

`AI_MV_Null`, `AI_MV_NearestEnemy`, `AI_MV_NearestEnemyExcludePerson`, `AI_MV_Person`,
`AI_MV_Position` (param `pos(1,16)`), `AI_MV_EscapeSlow`, `AI_MV_TrasureToEscape`
(param `pos(5,17),0,pos(20,21)` — *sic*, the typo is in the game data label),
`AI_MV_VillageToAttack` (`pos(18,5),V_Max`), `AI_MV_VillageNoThroughToAttack`,
`AI_MV_Irregular` (Mirage), `AI_MV_X009Boss`, `AI_MV_X010Serena`, `AI_MV_X017Enemy`.

*Mission (`0xD`).*

`AI_MI_Null`, `AI_MI_Talk`, `AI_MI_Treasure` (`pos(5,17)`), `AI_MI_Village` (`pos(18,3)`),
`AI_MI_EscapeSlow`, `AI_MI_X009Boss`, `AI_MI_X010Serena`.

**T1 — But the *scoring* is in code, not in data.** Awakening has no AI script file.
Paragon defines `Data/FE14/Types/AIData.yml` for Fates' `GameData/AIData.bin.lz` — a real
table of AI declarations — and lists it in FE14's store manifest. There is no FE13
equivalent, and FE13's `Stores/Singles.yml` lists no AI file
(<https://github.com/thane98/paragon/blob/main/Data/FE13/Stores/Singles.yml>). The label
is a *reference to an engine routine*. Even in Engage, three games later, where the AI
command table ships as data (`AI.xml`, 708 rows), each entry is just a name plus an
opcode index (`Code`, `Mind`) into engine-side code
(<https://github.com/laqieer/FE17-DOC/blob/main/fe_assets_gamedata/AI.xml>).

**So the correct framing is:** *which* behaviour each Awakening enemy runs is fully
datamined and per-unit. *What each behaviour does* — the target scoring, the tile scoring,
the trigger radius — is not published for any game in the family. Nobody has decompiled
it. Every statement about the target-selection formula in this document is T2 or T3.

Corroborating detail: Paragon renders FE13's `team` field as a dropdown with known values,
but renders the four AI fields as plain free-text strings. The leading FE13 editor does
not know the AI vocabulary — the save editor recovered it independently.

---

## 2. Target selection

**The exact formula is not known. T3.** No published source derives Awakening's target
score from game code or memory. What exists is observation, and the observers disagree.

### 2.1 Kills first

**T2 — An enemy that can kill a player unit this phase will take the kill, in preference
to any other action.** This is the most consistently repeated claim across every source
and the one nobody contradicts. It is still observation.

- TV Tropes, series-wide: "the AI generally tends to prioritize causing fatalities above
  all else, meaning they attack all things in range and especially target units with HP
  below a certain threshold (ignoring the probability of actually hitting or causing
  damage to any given unit) or if they have a crit chance (even if that chance is in the
  low single digits)". <https://tvtropes.org/pmwiki/pmwiki.php/ArtificialStupidity/FireEmblem>
- Fandom's Enemy Phase page, series-wide: "If they have an attack that can kill a Player
  Unit or Ally Unit, barring any actual successes attributed to Hit Rate, they will
  prioritize that first." <https://fireemblem.fandom.com/wiki/Enemy_Phase>

Note both sources are *series-wide generalisations*, not Awakening measurements.

### 2.2 Kill chance vs. hit rate

**T2 — Hit rate is not used to gate the kill decision; a 2%-to-kill is taken over a
99%-to-chip.** Same two citations as above ("barring any actual successes attributed to
Hit Rate", "ignoring the probability of actually hitting"). Widely believed, never
measured — **and contradicted within a single Awakening thread**: *Ownagepuffs* says "The
AI disregards hit rates" while *juanyiyi* says "The AI takes into account possible hit
chance over more damage"
(<https://gamefaqs.gamespot.com/boards/643003-fire-emblem-awakening/71406794>). Downgrade
this one in your head: it is closer to T3 than the confident phrasing in `feaw/ai.py`
suggests.

**T3 — Whether a 0%-displayed-hit target is skipped.** Fates is *reported* to skip
zero-damage targets while earlier games do not — TV Tropes explicitly frames this as
Conquest "subverting" the series rule, which implies Awakening does *not* skip. This
directly contradicts `feaw/ai.py`'s `avoid_zero_hit = True` default. Nobody has evidence
either way for FE13.

### 2.3 Absolute damage vs. proportional damage

**T3.** `feaw/ai.py` defaults to `damage_metric = "percent"` on the strength of reports
that "28 of 29 HP is preferred over 40 of 50". No citable source for that specific
comparison was found in this pass; the accessible sources say only "the target that will
take the most damage" (<https://jchuong.github.io/fire-emblem-ai-analysis>, explicitly
self-described speculation) or "the highest damage output"
(<https://fireemblem.fandom.com/wiki/Enemy_Phase>). Both phrasings read as *absolute*.
**This switch is currently defaulted against the only wording that can be cited.**

### 2.4 Counter-avoidance — the sharpest contradiction in the literature

`feaw/ai.py` defaults `avoid_counters = False` and treats counter-avoidance as a
tiebreaker. The two most-cited secondary sources say the opposite, and say it strongly:

- Fandom, priority #2 after kills: "If they can attack a Player Unit without suffering a
  counterattack, they will prioritize them next. For example, an Enemy Archer would
  prioritize attacking a Player Unit Myrmidon with an Iron Sword over a Mage wielding a
  Fire tome." <https://fireemblem.fandom.com/wiki/Enemy_Phase>
- TV Tropes: "The AI is programmed to avoid counterattacks if possible—if it can attack a
  unit without receiving a counter, it will almost always do so, unless it can kill
  something." <https://tvtropes.org/pmwiki/pmwiki.php/ArtificialStupidity/FireEmblem>

Against that stands an explicit, Awakening-specific rebuttal from a player on the GameFAQs
AI thread — *MalcolmMasher*:

> "Awakening enemies will not prioritize avoiding counterattacks… enemies with Javelins or
> Hand Axes will happily tear into your frail Mages and get countered."
> <https://gamefaqs.gamespot.com/boards/643003-fire-emblem-awakening/71406794>

**T3 — genuinely unresolved.** Both camps are T2; neither has data; and note the asymmetry
that makes the disagreement plausible rather than sloppy — the two sources asserting
counter-avoidance are *series-wide* pages, while the source denying it is talking about
Awakening specifically. This must remain a switch, and it is the switch most worth
calibrating first, because it changes which unit gets hit in almost every crowded turn.

### 2.5 What happens when the AI can do no damage at all

**T3.** `feaw/ai.py` implements "go for the highest-rated unit, denying EXP". No source
for that was found. The accessible sources say only that enemies attack anyway
("Enemies will attack anything else if there are any other condition or outcome, even if
they would die as a result", Fandom, ibid.), and TV Tropes describes units that "insist on
attacking anyway" with zero hit and zero damage. Neither describes a *ranking* among
useless targets.

### 2.6 Gang-ups and kill coordination

**T2 — On Lunatic, enemies coordinate to secure kills, including against units not
currently in range.** Fandom's Lunatic Mode page: "Enemy AI is improved drastically" and
"Enemies on Lunatic will also look for ways to kill weaker units even if they are not in
their attack range." <https://fireemblem.fandom.com/wiki/Lunatic_Mode>

Note that this page asserts a *difficulty-dependent AI change* with no evidence, and the
T1 data model gives it no obvious home: activation, mission, attack and move are per-spawn
fields, and difficulty gates *which units spawn* (`spawn_flags_1` Normal/Hard,
`spawn_flags_2` Lunatic — <https://github.com/thane98/paragon/blob/main/Data/FE13/UI/Modules/Spawn.yml>),
not which routine they run. A Lunatic-specific AI *routine* is unevidenced. A Lunatic
chapter simply assigning more aggressive `AI_AC_*`/`AI_MV_*` values to its spawns would
produce the same player experience. **T3 on the mechanism.**

`plan_enemy_phase`'s current behaviour — resolve enemies against a running HP total so
chip damage sets up a later kill — is a *reasonable* emergent model and does not require
the AI to coordinate. The `coordinate_kills` reordering (killers act first) is the part
that is unsourced.

---

## 3. Aggro: what wakes a stationary enemy

This is the best-answered question in the document, because it is the one the data
actually settles.

**T1 — Activation is a per-spawn authored condition. There is no single global rule.**
The `AI_AC_*` slot *is* the trigger, and Awakening's shipped data uses at least these
distinct kinds:

| Trigger kind | Label |
| --- | --- |
| Always active | `AI_AC_Everytime` |
| Player enters my attack range | `AI_AC_AttackRange` (takes a `numeric` parameter) |
| …ignoring one named unit | `AI_AC_AttackRangeExcludePerson` |
| Player enters my **group's** range | `AI_AC_BandRange` |
| Turn number reached | `AI_AC_Turn` |
| Event flag set | `AI_AC_FlagTrue` (e.g. `FLAG_敵突撃`, "enemy charge") |
| Combinations | `AI_AC_TurnAttackRange`, `AI_AC_TurnBandRange`, `AI_AC_FlagTrueAttackRange`, `AI_AC_TurnAttackRangeHealRange`, `AI_AC_FlagTrueAttackRangeExcludePerson` |
| Never | `AI_AC_Null` |

Source: `RawBlockEnd.java` / `MiscDb.java`, linked in §1.

Three consequences for the planner:

1. **Group aggro is real and authored, not emergent.** `AI_AC_BandRange` and
   `AI_AC_TurnBandRange` exist in FE13 data. "Waking one wakes the cluster" is a genuine
   per-spawn setting. (The T2 chapter-level observation that on Lunatic Chapter 3 "all of
   them come after you once you enter their range … different from lower difficulties,
   where going into the range of one side wouldn't trigger the other" is exactly what a
   difficulty-gated `BandRange` spawn set would look like —
   <https://fire-emblem-strategy.tumblr.com/post/92935786721/early-lunatic-guide-chapter-3>.)
2. **Scripted zone triggers are real.** `AI_AC_FlagTrue` takes event-flag names as
   parameters; chapter event scripts set the flags.
3. **A planner cannot infer a chapter's aggro behaviour from unit stats.** It has to be
   authored per spawn, per chapter, exactly as the game does.

**T3 — What the `AI_AC_AttackRange` parameter means.** It is documented only as
`numeric`. Nobody has published whether it is a tile radius, a tolerance added to
movement+attack range, or something else. So the trigger *radius* — the actual number the
planner needs — is unknown even though the trigger *kind* is known.

**T3 — Whether attacking a passive enemy wakes it.** The FE13 enumeration contains no
`AI_AC_Attacked`; Engage does have one. But FE13's table has unassigned IDs
(Action `0x05`–`0x09`, `0x0C`, `0x11`–`0x13`) that simply were not observed in shipped
data, so absence is not proof. Community consensus says yes: "Passive units often become
aggressive after they've been attacked (even unsuccessfully, although siege tomes don't
seem to affect their AI)" — but that post is series-wide and does not mention Awakening
(<https://fire-emblem-strategy.tumblr.com/post/77011202995/enemy-ai>). **Contradictory.**

**T3 — Line of sight.** No AI value, field, parameter or source found that implies FE13
uses line of sight for aggro. Nothing supports it; nothing refutes it.

**T3 — Whether activation latches (do woken enemies go back to sleep?).** FE13's move
vocabulary contains no retreat / return-to-post value, which leans "no". Engage later
*adds* `AI_MV_Retreat`, `AI_MV_AttackRangeToWait`, `AI_MV_WaitToNearestEnemy`, and encodes
activation as a one-way state transition — but that is Engage, not Awakening.

---

## 4. Movement when nothing is reachable

**T1 — The base movement modes are: hold (`AI_MV_Null`), advance on the nearest player
unit (`AI_MV_NearestEnemy`, plus an `ExcludePerson` variant), chase a named unit
(`AI_MV_Person`), or walk to a fixed coordinate (`AI_MV_Position`, parameter `pos(x,y)`).**
Source as §1.

**T1 — There is no patrol AI in Awakening.** No value in the observed set describes a
route loop. The only multi-waypoint parameters belong to *mission* movement —
`AI_MV_TrasureToEscape || pos(5,17),0,pos(20,21)`, i.e. go loot, then go leave. That is a
scripted objective path, not a patrol.

**T1 — FE13 chapter scripts can suppress a unit's attacking mid-chapter.** Exalt's FE13
function list contains `ev::UnitSetDontAttack(p0, p1)`, `ev::UnitSetDontAttackForce`,
`ev::ForceUnitSetDontAttack` and `ev::ForceUnitSetDontAttackForce`
(<https://github.com/thane98/exalt-rs/blob/main/std/fe13/functions.exl>). So AI behaviour
is not purely static per spawn — events can switch a unit's aggression off (and,
presumably, back on) partway through a chapter.

**T3 — Whether a woken chaser has a leash.** Fates and Echoes expose richer AI event
commands (`ev::AiSetMoveLimit`, `ev::AiSetActive`, `ev::AiSetPriority`, and a stored home
position via `ev::AiSetDisposPosition` / `AiGetDisposX` / `AiGetDisposY`); FE13's known
list has no equivalent. **But that list is a known-functions list, not a proven-complete
opcode table, and no decompiled FE13 chapter scripts are published anywhere.** Do not
treat the absence as a finding.

**T1 — Chapters load additional dispos files mid-chapter.** The same FE13 function list
does contain `ev::Dispos(p0, p1)`, `ev::DisposLoad(p0)`, `ev::DisposWait()` and
`ev::DisposFree()`. Reinforcement waves are therefore additional spawn tables, each with
its own four AI fields per unit — reinforcements are not a special case of the AI, they
are ordinary spawns that arrive late.

**T2 — The folk taxonomy.** Two overlapping community models circulate. Neither was ever
checked against data, but both map suggestively onto the real vocabulary:

- Two types, "defensive" and "blitz": "The defensive AI moves to attack enemies in range
  and blitz aggressively moves towards the player units to get into attacking range."
  Author's own disclaimer: "I am not an AI expert, game design expert or work at
  Intelligent Systems or Nintendo … I want to discuss my speculation."
  <https://jchuong.github.io/fire-emblem-ai-analysis>
- Four types — Aggressive / Zoned / Passive / Mission — with "Zoned … the overwhelming
  majority are this type". <https://fire-emblem-strategy.tumblr.com/post/77011202995/enemy-ai>

The four-type taxonomy is essentially a folk rediscovery of `AI_MV_NearestEnemy` /
`AI_AC_AttackRange` / `AI_MV_Null` / `AI_MI_*`. That is reassuring, not confirming.

**T2 — Awakening has ambush (same-turn) reinforcements on the higher difficulties.** The
strongest available evidence is a published Awakening mod titled **"No Ambush
Reinforcements"** whose entire stated purpose is to remove the behaviour
(<https://gamebanana.com/mods/370284>; the title is confirmed, the body text did not
render for automated reading, and it is reported to list Hard / Lunatic / Lunatic+ as its
applicable difficulties). A working patch is stronger evidence than a forum assertion, but
the author documents neither the file nor the field changed, so this is not datamined.
Same-turn reinforcements are a first-order risk input for a turn-ranking engine and
deserve their own calibration; a plan that is safe against the visible board and fatal
against an ambush wave is the exact failure this project exists to prevent.

---

## 5. Pair-up, Dual Guard and terrain in enemy target choice

### 5.1 Pair-up

**T2, and narrower than it is usually stated.** The claim in `feaw/ai.py` — "the AI does
not read your Pair Up partner" — traces to one sentence in TV Tropes' Awakening section:

> "The AI pays no attention to a player unit's pair-up partner. They will gladly rush
> towards that unarmed Troubadour, completely oblivious to the fact she'll be replaced by
> a General by the time they get there."
> <https://tvtropes.org/pmwiki/pmwiki.php/ArtificialStupidity/FireEmblem>

Read it carefully. That sentence describes the AI failing to anticipate a **Switch** — the
lead swapping on the player's next turn. It does **not** establish that the AI ignores the
support unit's *Dual Support stat bonuses* when scoring the current lead. Those are two
different claims, and `feaw/ai.py`'s `reads_pair_up_partner = False` implements the
stronger one by stripping the partner entirely before computing damage.

**T3 — whether enemy damage estimates include the lead's Dual Support bonuses.** Nobody
has established it. This matters a lot: Dual Support alters Def/Res/Avo, so it changes
both the predicted damage *and* the kill check.

**T1 — Awakening's dispos format, as published, exposes no enemy pair-up field.**
Paragon's FE13 `Spawn` record has none
(<https://github.com/thane98/paragon/blob/main/Data/FE13/Types/Dispo.yml>), while Fates'
dispos has an explicit `PairUp` column
(<https://github.com/RainThunder/fefates-tools/tree/master/Dispos/A001>). The FE13 record
still carries `unknown_1`, `unknown_2`, `unknown_3` and four `end_section_*` byte blobs,
so **the FE13 dispos format is not fully decoded** and this is not evidence that FE13
enemies never pair up — only that, if they do, the encoding is unpublished. **T3 —
whether and how enemy pair-ups are represented in FE13 chapter data.** If the planner is
to model enemy pair-ups (and the enemy Dual Strikes they enable), it must treat that as
authored chapter input, not as something derivable.

### 5.2 Dual Guard

Dual Guard's own activation rate *is* sourced (Serenes Forest, transcribing game data):

> Dual Guard rate = (Lead & Support unit's combined Def or Res / 4) + [0–10 depending on
> support level], +10 if either has Dual Guard+.
> <https://serenesforest.net/awakening/miscellaneous/dual-system/>

**T3 — whether the AI accounts for Dual Guard when scoring a target.** No source in either
direction. Given that Dual Guard is a probabilistic damage *nullifier*, a kill-seeking AI
that ignored it would systematically overestimate its own kill chance against paired
units — which is exactly the kind of error worth exploiting, and exactly the kind of
assumption that must not be guessed.

### 5.3 Terrain

**T1 — Awakening has no terrain-seeking AI mode.** The observed `AI_MV_*` set contains no
terrain value. Engage later adds `AI_MV_Terrain` and `AI_MV_TerrainDestroy`. Whatever
terrain weighting FE13 does is inside generic tile scoring, not an authored mode.

**T2 — the one Awakening-specific terrain claim.** "If the AI has a 1-2 range weapon and
your unit is adjacent to positive terrain (woods, fort), it will go to the terrain and
attack on one range instead of 2" — Serenes Forest topic 40909 (search extract; the forum
blocks automated reads). <https://forums.serenesforest.net/topic/40909-the-official-ai-topic/>

**T3 — everything else about terrain in tile choice**: whether the AI weighs its own
Avo/Def bonus when picking an attack tile, whether it avoids bad terrain, and whether it
paths around damaging terrain. No datamined tile-scoring function has been published.

**T1 — "boss stays on the throne" is a data flag, not AI.** FE13's `spawn_flags_2`
carries both a `Boss (?)` bit and a `Can't move` bit
(<https://github.com/thane98/paragon/blob/main/Data/FE13/UI/Modules/Spawn.yml>), and the
save's unit trait flags independently include "Boss/Leader" and "Movement Ban"
(`MiscDb.java`, linked in §1). Separately, a boss can just be given `AI_MV_Null`. Two
independent mechanisms produce an immobile boss — so immobility must be modelled as a
per-spawn property, never inferred from "is a boss".

---

## 6. Lunatic+ skill assignment

### 6.1 The skill pool, from the game's own skill table

**T1 — Awakening's skill table contains a contiguous block of enemy-only "+" skills at IDs
94–98: `Hawkeye`, `Luna+`, `Vantage+`, `Pavise+`, `Aegis+`.** `Counter` is a separate,
ordinary skill at ID 81.

```xml
<skill id="81" name="Counter"/>
…
<skill id="94" name="Hawkeye"/>
<skill id="95" name="Luna+"/>
<skill id="96" name="Vantage+"/>
<skill id="97" name="Pavise+"/>
<skill id="98" name="Aegis+"/>
```

Source: <https://github.com/Dani88alv/fire-editor-awakening/blob/master/src/main/resources/com/danius/fireeditor/database/skills.xml>

The contiguity is meaningful — it is the shape of a table the game can index into — but
**the table does not say these five are the Lunatic+ draw pool**, nor that `Counter` is in
it. That the pool is {Hawkeye, Luna+, Vantage+, Pavise+, Aegis+, Counter} is **T2**: it is
the universally-repeated player list, consistent with the ID block, but the draw itself is
in code.

### 6.2 Random enemy skills are a parameterised, difficulty-scoped data system

**T1 — FE13's `Person` record carries per-difficulty random-skill parameters.** Paragon's
FE13 `Person` type defines three parallel groups of `set` / `chance` / `count` bytes:

```yaml
normal_random_skill_set / _chance / _count / _padding    (u8 each)
hard_random_skill_set   / _chance / _count / _padding
lunatic_random_skill_set/ _chance / _count / _padding
```

<https://github.com/thane98/paragon/blob/main/Data/FE13/Types/Person.yml>

**T1 — And the *pool* is attached to the class.** FE13's `Job` record carries
`lower_enemy_skill_1` … `lower_enemy_skill_4` and `upper_enemy_skill_1`,
`upper_enemy_skill_2`, all references into the skill table — an enemy-only skill pool per
class, split unpromoted ("lower") / promoted ("upper")
(<https://github.com/thane98/paragon/blob/main/Data/FE13/Types/Job.yml>).

Read together, these say the shape of the mechanism plainly: **a random enemy skill draw
exists in data, with a selectable set, a probability, and a count, tuned separately for
each difficulty, drawing from class-scoped pools.** That is a far more specific answer
than "the game rolls some skills".

**T2 — The random-skill system runs on *all* difficulties, not just Lunatic+.** On the
GameFAQs board, *MalcolmMasher*:

> "Random enemy skills are also normal for Awakening; enemies can get any skill available
> to their current class, or (if promoted) any class they could have promoted from, with a
> few exceptions. (Lethality, in particular, is never randomly generated.) Yes, this does
> mean that it is possible to reroll chapters until they become easier or harder, although
> this is usually only significant in Lunatic+."

and *Shadowstalker7*: "It's worth noting that the Lunatics have fixed stats, so the skills
are the major variance. Normal and Hard have the +/-1 stat variance."
<https://gamefaqs.gamespot.com/boards/643003-fire-emblem-awakening/80326772>

That description — "any skill available to their current class, or any class they could
have promoted from" — is exactly what `lower_enemy_skill_*` / `upper_enemy_skill_*` encode.
Player observation and datamined field layout independently agree, which is the strongest
corroboration anywhere in this document.

**⚠️ T3 — Which system Lunatic+ actually rides.** There is **no `lunatic_plus_*` field
group**. Lunatic+ either reuses the `lunatic_*` parameters, or its "+" skills are layered
by a separate code path. The field layout is T1; the attribution to Lunatic+ is **not**.
Do not report `lunatic_random_skill_chance` as "the Lunatic+ skill chance" — that is
precisely the T2→T1 promotion this project is guarding against.

**T1 (negative) — nobody has ever datamined the Lunatic+ distribution.** The most rigorous
Lunatic+ researchers had to assume uniformity. From the resetless-Lunatic+ run thread,
*Kuroi Tsubasa Tenshi*:

> "If the chance for skill distribution is completely even **(did anyone look at the
> distribution chances when the ROM was cracked?)**, that's only about a 2.4% chance for
> Luna+/Hawkeye in tandem, but each Myrm … has around a 28.5% to get Luna+."
> <https://forums.serenesforest.net/topic/52170-resetless-lunatic-run-completed-deathless-with-complete-guide/page/2/>
> (via Wayback snapshot `20241128060820`)

**Any per-skill probability figure you see quoted for Lunatic+ is T3.** The people who
computed those odds said in writing that they were guessing at the distribution.

### 6.3 What the save format settles

**T1 — Enemy units are full unit records in the mid-chapter save, skills included.**
Awakening's in-chapter save contains a `TINU` unit block split into groups, enumerated by
`fire-editor-awakening` as **Blue Units (player), Red Units (enemy), Green Units (ally)**,
plus Units / Dead Units / Other
(<https://github.com/Dani88alv/fire-editor-awakening/blob/master/src/main/java/com/danius/fireeditor/savefile/units/UnitBlock.java>).
Each such unit carries the same main block as a player unit — including the skill bitfield
(`RawSkill.java`) and the four AI slots (`RawBlockEnd.java`, §1).

Two consequences follow directly from that, and they are the ones the planner cares about:

1. **A specific enemy's skill set is saved state, not a per-battle roll.** Once the chapter
   is running, that enemy's skills are fixed bits in the save.
2. **Suspending and resuming cannot re-roll anything.** The suspend save round-trips the
   enemy's skills verbatim.

**T2 — Restarting the chapter re-rolls generic enemies' Lunatic+ skills.** This is the
universally-repeated player practice, and the mechanism above is consistent with it
(assignment happens when the map is built from dispos, and the result is then persisted).
A walkthrough states it plainly:

> "Reset the maps: If there are enemies with annoying skills like Counter, you can exit and
> re-enter the map. In this way, the skills of generic enemies change to others or
> disappear."
> — <https://www.fireemblemwod.com/fe13/guia/ENG_consejos-lunatic.htm>

Note the scope: **generic** enemies. Nothing located establishes the same for bosses.

**T2 — A Casual battle save pins the generated instance; returning to the prep screen
breaks the pin.** *MalcolmMasher*, same thread as above:

> "one workaround is to play on Casual and create a battle save at the start of the
> chapter, so that you're always dealing with the same instance of the chapter. **Won't
> help if you need to go back to the prep screen, though.**"

**T3 — Classic-mode suspend-and-resume.** No source. The save-format argument in §6.3 says
it *cannot* re-roll, but nobody has tested it.

**T3 — The RNG source, and whether the seed is saved.** Two posters in one thread flatly
disagree: "RNG manipulation should be possible in this. The seed (and position) is saved
with the in battle saves (on casual at least)" versus "I wouldn't be surprised if even on
Casual mode the battle saves don't save the rng"
(<https://gamefaqs.gamespot.com/boards/643003-fire-emblem-awakening/65377655>). Fire Emblem
Wiki's RNG article has no Awakening section at all.

**T2 — the cleanest framing the sources jointly support:** the enemy roster is generated
as a per-entry **chapter instance** — stat variance, ordinary random class skills, and
(with the Lunatic+ flag set) the "+" skills — and any exit that re-enters the chapter
regenerates it. Consistent with all the T1 data above, and independently described by
three communities, but still consensus rather than measurement.

### 6.4 What this means for the planner

Do not roll Lunatic+ skills. **Ask the player what they see.** The roll is unmodellable
(no distribution has ever been extracted), but the *result* is visible on the enemy unit
screen before the player commits to anything, and it is stable for the life of the chapter
instance. A planner that asks for the observed skills gets exact input; a planner that
simulates the draw gets a fabricated distribution wearing a confidence interval.

The one place a distribution would be needed is "should I reset this chapter?" — and that
question cannot be answered honestly today.


---

## 7. Staff users, thieves and chests

### 7.1 What the data settles

**T1 — Healing is an authored per-spawn mode, with an explicit attack/heal precedence.**
Awakening's attack-AI vocabulary contains four healing variants, and their names encode the
precedence directly:

| Label | Reading |
| --- | --- |
| `AI_AT_Heal` | heal only |
| `AI_AT_AttackToHeal` | attack first, heal otherwise |
| `AI_AT_AttackToMustHeal` | attack first, otherwise heal unconditionally |
| `AI_AT_MustAttackToMustHeal` | attack unconditionally, otherwise heal unconditionally |

Source: `RawBlockEnd.java` / `MiscDb.java`, linked in §1. So "does an enemy healer with no
valid heal target attack?" is **not one behaviour** — it is whichever of these four the
chapter author assigned to that spawn.

**T1 — Healing also appears in the activation vocabulary**, as
`AI_AC_TurnAttackRangeHealRange` (`0x0F`) — an activation condition that includes a heal
range term alongside turn and attack range.

**T1 — Treasure-looting units exist in Awakening's AI data, with a loot-then-flee path.**
`AI_MI_Treasure` takes a map position (`pos(5,17)`), and `AI_MV_TrasureToEscape` takes
`pos(5,17),0,pos(20,21)` — go to the treasure, then go to the escape tile. Village
destruction is the same shape: `AI_MI_Village` (`pos(18,3)`), with movement
`AI_MV_VillageToAttack` (`pos(18,5),V_Max`) and `AI_MV_VillageNoThroughToAttack`. Also
present: `AI_MI_Talk` (self-recruiting units that seek a conversation) and
`AI_MI_EscapeSlow` / `AI_MV_EscapeSlow`.

The source records concrete observed parameter values for each of these, which is why they
can be taken as in-use rather than merely defined — but **which chapters use which mission
labels was not established here**, and would need a pass over the dispos files.

For the planner this means **mission units are a first-class category** whose movement is
goal-directed rather than target-directed, and whose destination is a literal coordinate
in chapter data. They are exactly predictable *if* the chapter data is entered, and
unpredictable otherwise. A brigand walking to `pos(18,3)` is not choosing a target at all,
so any target-scoring model applied to it is answering the wrong question.

### 7.2 What the data does not settle

**T3 — Heal target choice.** No published source establishes the HP threshold, the
priority among wounded allies, or whether the healer weighs distance. The parameter format
for the heal-related labels is undocumented. Worth noting as a pointer rather than a
finding: Engage's dispos exposes per-unit `AI_HealRateA` and `AI_HealRateB` attributes
alongside `AI_BattleRate`, i.e. the series does author healing thresholds per unit —
whether FE13 does, and where, is unknown. (Verified in
<https://github.com/laqieer/FE17-DOC/blob/main/fe_assets_gamedata/dispos/M022.xml>, whose
per-unit AI attributes are `AI_ActionName`, `AI_ActionVal`, `AI_MindName`, `AI_MindVal`,
`AI_AttackName`, `AI_AttackVal`, `AI_MoveName`, `AI_MoveVal`, `AI_BandNo`, `AI_Priority`,
`AI_MoveLimit`, `AI_BattleRate`, `AI_HealRateA`, `AI_HealRateB`, `AI_Flag`.)

**T3 — Heal-target priority.** Absolute missing HP vs. HP fraction, boss preference,
nearest-ally tiebreak — no source of any tier. ⚠️ The widely-repeated "the AI heals the
unit with the most missing HP" is from the **Fire Emblem Heroes** wiki
(<https://feheroes.fandom.com/wiki/AI>) — a different game with a different AI. Do not
apply it to FE13.

**T3 — What the "Must" prefix means.** `AI_AT_AttackToHeal` vs `AI_AT_AttackToMustHeal`
vs `AI_AT_MustAttackToMustHeal` are distinct values with distinct behaviour, and nobody
has documented the difference. By analogy with `AI_AT_MustAttack` it plausibly means
"do it even when unfavourable" — but that is inference, not a finding.

**T2, and the two main sources contradict each other on where healing sits in the
priority order.** Both from
<https://gamefaqs.gamespot.com/boards/643003-fire-emblem-awakening/66215425>:

> *legendrider*: "If a healing unit (valkyrie, falcon knight, etc.) cannot make an attack
> on you, they'll try to heal units instead, if they are able." — with healing placed
> **second**, above all attacking.
>
> *Devil_Killer_JC*, posting explicitly as a correction ("That almost looks right.
> However…"): "If staff using unit cannot attack, it will heal others if needed." —
> healing placed **last**, below every attack option.

They agree only on the degenerate case: a staff user that *cannot* attack will heal. Note
also that legendrider's "under half health" clause is about **vulneraries and concoctions
on ordinary enemies**, not staves — a conflation worth not repeating.

### 7.3 The question that dissolves: Awakening has no status staves

**T1 — Awakening's entire staff list is 12 items, all beneficial.** Staves are weapon type
`type1="5"` and occupy an unbroken block of item IDs 133–144:

`Heal`, `Mend`, `Physic`, `Recover`, `Fortify`, `Goddess Staff`, `Rescue`, `Ward`,
`Hammerne`, `Kneader`, `Balmwood Staff`, `Catharsis`.

Source: <https://github.com/Dani88alv/fire-editor-awakening/blob/master/src/main/resources/com/danius/fireeditor/database/items.xml>,
corroborated by <https://serenesforest.net/awakening/inventory/staves/>.

There is **no Silence, Sleep, Freeze, Enfeeble, Hexing Rod, Entrap or Berserk** in
Awakening. The three non-healing staves (Rescue, Ward, Hammerne) all target allies. So
"how does an enemy staff user pick a status-staff victim" **has no answer in FE13 because
the item class does not exist**, and the famous series-wide folklore —

> "In some games, if the AI uses status staves while multiple units are in range, it will
> always target the unit lowest in the deployment order."
> — <https://tvtropes.org/pmwiki/pmwiki.php/ArtificialStupidity/FireEmblem>

— is not merely unverified for Awakening, it is **inapplicable**. The planner should not
carry a status-staff model at all.

### 7.4 Enemy staff users are rare, late, and armed

**T1 — Almost every enemy staff user in Awakening also carries a full combat weapon.**
From the datamined Lunatic enemy tables (<https://wiki.serenesforest.net/index.php/Awakening_Enemy_Data>):
Ch 16 has a single Falcon Knight with "Silver Lance+, Mend"; Ch 17's boss Pheros carries
Fortify *and* Bolganone+; Ch 22's boss Lepus has "Silver Axe++, Recover"; Ch 25 fields
Tricksters with "Silver Sword++, Physic"; Endgame has War Monks, Valkyries and Sages all
carrying Physic alongside a forged weapon. Chapters 13, 15, 18, 19, 21, 23 and 24 contain
**no** staff-carrying enemies at all.

The only weapon-less enemy staff users in the whole game are two Apotheosis (DLC) War
Clerics carrying Fortify alone — i.e. the sole plausible `AI_AT_Heal` (heal-only) case.
Everything in the main story is consistent with `AI_AT_AttackToHeal`.

**Planner consequence:** a "harmless enemy healer" is essentially a fiction in Awakening's
main story. Modelling enemy staff users as non-combatants would systematically
under-predict damage.

### 7.5 Thieves, chests, doors

**T1 — Awakening has no Steal mechanic in either direction.** Serenes Forest's skill list
carries a dedicated "Enemy-only Skills" section (Dragonskin, Hit Rate +10, Rightful God,
Vantage+, Luna+, Hawkeye, Pavise+, Aegis+) containing no Steal; the Thief's skill is
Locktouch, "Open doors and chests without the need of keys"
(<https://serenesforest.net/awakening/miscellaneous/skills/>). Enemies cannot take items
off your units. *(Trap for the next researcher: `serenesforest.net/awakening/characters/skills/`
serves FE4 content, which does list Steal.)*

**T1 — Enemy thieves exist, and their chest and escape tiles are literal coordinates in
chapter data.** Thief-class enemies with Locktouch appear in Ch 6, 11, 17, 20 and
Paralogue 12, plus the *Infinite Regalia* and *Golden Gaffe* DLC (per-chapter pages under
<https://wiki.serenesforest.net/index.php/Awakening_Enemy_Data>). Their behaviour is the
`AI_MI_Treasure` / `AI_MV_TrasureToEscape` pair from §7.1, whose parameters *are* the
chest coordinate and the escape coordinate. This is fully predictable given chapter data —
no scoring model required.

**T2 — Observed timings match.** Fire Emblem WoD, Ch 17: "the enemy thief only wants to
get the chest 2. Which he steals at least on turn 8, and will flee through the indicated
arrow on turn 12." Ch 20: "The only enemy thief goes for the right treasure room, arrives
on enemy turn 4 to take the treasure number 4 only, and leaves at least on turn 6."
(<https://www.fireemblemwod.com/fe13/guia/ENG_capitulo-17.htm>,
<https://www.fireemblemwod.com/fe13/guia/ENG_capitulo-20.htm>)

**T2 — Killing a looting thief returns the item; a Rescue staff can also pull it back
before it escapes.** Same source, Paralogue 1x and 12x.

**T3 — What happens to an item carried off the map.** "Lost forever" is universal
assumption, never verified. Likewise **T3 — whether a thief carrying two looted items
drops both.** The often-cited "steal one back first" rule is explicitly scoped to games
*with* Steal, and the same post says of Awakening only that "enemy thieves must be
prevented from opening multiple chests at all costs"
(<https://www.tumblr.com/fire-emblem-strategy/74853231767/the-thief-class-assets-high-skill-speed-and>).
Do not build a rule on the FE13 corollary.

**T3 — Whether enemy AI opens doors.** Enemy Ruffians have Locktouch, so they are capable,
and Door/Chest/Master Keys exist largely as enemy loot
(<https://serenesforest.net/awakening/miscellaneous/item-locations/items/>). But there is
no door-specific mission value in the observed table — and the table has gaps. No source
either way.


---

## 8. Enemy action order

**This is the one question nobody has cracked.** It is a genuine gap in community
knowledge, not a search failure.

**T2 — *Faction* phase order is fixed.** "Phase order is fixed, and each faction will
always take their actions in the same order each turn. If a new faction appears mid-battle,
adding a new phase, that phase will be inserted into the standard turn order rotation."
<https://fireemblem.fandom.com/wiki/Turn> — a wiki assertion, no data.

**T2 — Individual enemies act in a fixed, repeatable order.** The only direct statement is
series-wide and evidence-free: enemies "always make their moves in the exact same order"
(<https://tvtropes.org/pmwiki/pmwiki.php/ArtificialStupidity/FireEmblem>). Consistent with
universal player experience; never demonstrated for Awakening.

**T3 — What the order actually is.** The plausible candidate is the spawn index: FE13's
dispos file is a list of factions, each holding an ordered `SpawnTable` of `Spawn` records
(<https://github.com/thane98/paragon/blob/main/Data/FE13/Types/Dispo.yml>), and iterating
that list is the obvious implementation. **This is an inference from data layout, not a
finding.** No source states it, and no experiment establishing it was located.

Two things weigh against assuming it naively:

- Engage's dispos carries an explicit per-unit `AI_Priority` attribute
  (<https://github.com/laqieer/FE17-DOC/blob/main/fe_assets_gamedata/dispos/M022.xml>),
  showing that the
  series does at some point make ordering an authored property rather than a list order.
  Whether FE13 has an equivalent hidden in `unknown_1/2/3` or the `end_section_*` blobs is
  unknown.
- Mid-chapter `ev::DisposLoad` waves (§4) append units, so "spawn index" is not a single
  static ordering across a chapter.

**T3 — Whether the enemy phase replays identically after a reset.** Sources in a single
thread flatly contradict each other, and none of them separates "same action order" from
"same RNG rolls": *NettoSaito* — "No matter how many times you reload that save, they are
always going to make the very same moves"; *iammaxhailme* — "I restarted, burning a
different number of RNs, and I still missed"; *spyke252* — "saving mid-battle also saves
the next 100 or so random rolls"
(<https://gamefaqs.gamespot.com/boards/643003-fire-emblem-awakening/65472345>).

**T2 — the AI re-plans mid-phase, and coordinates gang-up kills.** The most specific
account located, *juanyiyi*:

> "The AI calculates it's moves at the start of it's turn and changes them in the progress
> of it. It prioritizes multiple units attacking one unit if the combined damage will kill
> it. For example: 3 barbs attack Fred and if the 3 hit he dies. If the string is
> interrupted by something like one of them missing, the AI will go back to it's usual
> behavior of going for damage."
> <https://gamefaqs.gamespot.com/boards/643003-fire-emblem-awakening/66276082>

**This is the single most consequential T2 claim in the document**, because it says the
enemy phase is *not* a sequence of independent decisions, and — critically — that the plan
is **contingent on dice already rolled**. `plan_enemy_phase` currently computes assignments
once, deterministically, then `simulate_enemy_phase` rolls combat against that fixed plan.
If juanyiyi is right, the assignment itself must be resolved *inside* each Monte Carlo
trial, because a miss early in the phase changes who the later enemies attack. That is a
structural difference, not a tuning parameter, and it makes the expected-case distribution
wider than the current model can produce.

**Why order matters more than it looks.** `plan_enemy_phase` resolves enemies against a
running HP total, so the order *is* the model: it decides who chips and who kills. An
order error does not merely reorder the animation, it changes which unit dies. It is also
the cheapest thing here to calibrate — the order is directly observable in any logged
enemy phase and requires inferring nothing about scoring.


---

## 9. Corrections to `feaw/ai.py`

The module's docstring should be revised. Specific items:

1. **"Awakening's AI has never been cleanly datamined in public" — wrong as stated.**
   The AI *assignment* is datamined and per-unit (§1). The AI *scoring* is not. Say the
   second thing.
2. **`avoid_zero_hit = True` is defaulted against the sources.** Both accessible T2
   sources describe FE13-era enemies attacking regardless; skipping zero-damage targets is
   described as a *Fates* change (§2.2). Flip the default or, better, mark it as needing
   calibration.
3. **`avoid_counters = False` is a real coin-flip, not a settled call.** Both major
   secondary sources put counter-avoidance at priority #2, immediately after kills (§2.4).
   The docstring presents this as "one camp says"; it is closer to "the written sources
   say yes, play experience says no".
4. **`damage_metric = "percent"` has no citable support.** Every reachable wording says
   "most damage" / "highest damage output", which reads absolute (§2.3).
5. **`reads_pair_up_partner = False` implements a stronger claim than its source.** The
   source is about failing to anticipate a Switch, not about ignoring Dual Support stat
   bonuses (§5.1).
6. **`target_highest_rating_when_harmless = True` has no source at all.** No sighted
   material describes a ranking among targets the enemy cannot damage (§2.5).
7. **`kill_check_ignores_luna_plus = True` was not corroborated in this pass** — no
   citable statement of that claim was located. Treat as T3, not as a reported behaviour.
8. **Activation is missing from the model entirely.** `plan_enemy_phase` assumes every
   enemy acts. The T1 data says activation is a per-spawn condition with at least twelve
   distinct values (§3). This is the largest structural gap between the model and the
   game, and it is the one part where the game's own vocabulary is available to copy.
9. **`simulate_enemy_phase` plans once, then rolls.** If the AI re-plans mid-phase in
   response to misses (§8, T2), the plan has to be recomputed *inside* each trial. As
   written, the simulation cannot produce the tail where an early miss redirects three
   later enemies onto a different unit — and that tail is exactly what a risk-ranking
   engine exists to find. Structural, not a constant.
10. **Mission units are scored as if they were attackers.** `enumerate_options` gives every
    armed enemy an attack option. A `AI_MI_Village` brigand walking to a coordinate is not
    choosing a target at all (§7.1). Mission units need their own path, or they will be
    predicted to attack units they were never going to look at.

---

## 10. Behaviours that must become POLICY SWITCHES

A policy switch is a configurable assumption with (a) a documented default, (b) the tier
of that default, and (c) a calibration harness that measures it against logged play. The
existing `AIPolicy` + `score_policy` + `rank_policies` machinery is the right shape; what
follows is what it must cover, and which entries are currently mislabelled as knowledge.

### 10.1 Must stay switches — no source exists, and none is likely

| Switch | Question it answers | Current default | Tier of default |
| --- | --- | --- | --- |
| `avoid_counters` / `prefer_no_counter_tiebreak` | Is counter-avoidance a ranked priority, a tiebreak, or absent? | tiebreak only | **T3** — written sources say ranked, play says absent |
| `damage_metric` | Proportional or absolute damage? | `percent` | **T3**, and defaulted against the only citable wording |
| `avoid_zero_hit` | Skip targets it cannot hit or damage? | skip | **T3**, and defaulted against the sources |
| `kill_check_ignores_hit` | Does hit rate gate the kill preference? | ignored | **T2** |
| `kill_check_ignores_luna_plus` | Is Luna+ counted when scouting for a kill? | ignored | **T3** — no citation found |
| `kill_check_includes_dual_strike` | Is enemy Dual Strike counted in the kill check? | no | **T3** |
| `reads_pair_up_partner` | Does the damage estimate include Dual Support bonuses? | no | **T3** — source proves a weaker claim |
| `reads_dual_guard` *(new)* | Is the defender's Dual Guard rate discounted from expected damage? | — | **T3** |
| `target_highest_rating_when_harmless` | Ranking among undamageable targets | on | **T3** — no source at all |
| `coordinate_kills` | Do enemies reorder so a killer acts last/first? | on | **T3** on the mechanism |
| `prefer_closer_tile` | Tile tiebreak | on | **T3** |
| `terrain_seeking` *(new)* | Does the AI step onto good terrain to attack at range 1? | — | **T2**, one forum claim |
| `enemy_order` *(new)* | Enemy resolution order (see §8) | index order | **T3** — inference from dispos list layout; T2 only that *some* fixed order exists |
| `heal_threshold` *(new)* | HP fraction at which an enemy healer heals rather than attacks | — | **T3** |
| `heal_vs_attack_priority` *(new)* | Does a staff user that *can* attack still prefer healing? | — | **T3** — the two accounts contradict each other outright |
| `replan_within_phase` *(new)* | Recompute assignments after each engagement inside a trial? | plan once | **T3** — one detailed T2 account says yes (§8) |
| `lunatic_plus_pool` *(new)* | Which skills can be rolled, and how many per enemy | — | **T2** on the pool, **T3** on the count and the draw — and better replaced by asking the player (§6.4) |

### 10.2 Must become *chapter data*, not switches

These are T1 per-spawn properties. Guessing them globally is the wrong shape; the planner
should carry them per spawn point, mirroring the game:

- **Activation condition** (`AI_AC_*` kind + parameter) — at minimum: always / on entering
  my attack range / on entering my band's range / on turn N / on event flag / never.
- **Band membership**, so `BandRange` group-aggro can be represented.
- **Movement mode** — hold / nearest enemy / fixed position / chase named unit.
- **Mission** — none / village / treasure / talk / escape.
- **Immobility**, from the `Can't move` spawn flag, independent of "is a boss".
- **Difficulty gating of the spawn itself** (`spawn_flags_1` Normal/Hard,
  `spawn_flags_2` Lunatic).
- **Same-turn reinforcement behaviour** per difficulty.
- **Enemy pair-ups**, since the dispos encoding is unpublished (§5.1).
- **Actual enemy skills per unit**, entered from what the player sees on the unit screen
  this run — not rolled by the planner. Random enemy skills occur on **every** difficulty,
  not just Lunatic+ (§6.2). The roll is unmodellable; the *result* is observable, and the
  planner should ask for it rather than guess.

### 10.3 Questions that dissolve — do not build these

Two of the brief's questions turned out to have no subject matter in Awakening, and both
are worth recording so nobody researches them again:

- **Status staves do not exist in FE13** (§7.3). No Silence, Sleep, Freeze, Enfeeble,
  Hexing Rod, Entrap or Berserk. Do not model status-staff victim selection.
- **Enemies cannot steal from player units** (§7.5). There is no Steal skill in the game
  at all. Enemy looting is confined to authored chest and village missions.

And one belief to actively unlearn: the "harmless enemy healer" is nearly fictional in
Awakening's main story — almost every enemy staff user carries a full combat weapon
(§7.4).

### 10.4 Calibration harness requirements

`score_policy` currently scores a policy on *target match* and *tile match*. To settle the
switches above it needs three additions:

1. **Per-switch attribution.** Ranking whole policies tells you which combination wins,
   not which switch is carrying it. Sweep one switch at a time against a fixed baseline
   and report the marginal accuracy of each.
2. **Discriminating positions.** Most turns do not distinguish `percent` from `absolute`,
   or counter-avoidance on from off. The harness should flag logged enemy phases where the
   candidate policies actually *disagree*, and tell the user which ones to record more of.
   A handful of discriminating turns is worth a hundred agreeing ones.
3. **Activation observations.** Log which enemies acted at all, not only who they hit. That
   is the only way to fit activation conditions, and activation is the single largest
   modelling gap (§9.8).

### 10.5 What this means for expected-case ranking

The worst-case filter is unaffected — it needs only reachability and damage, both of which
this project already sources properly. The expected-case ranking rests on a target-scoring
function that **nobody has published for any game in this family**. It should therefore be
presented to the user as a *fitted model with a stated confidence*, never as a prediction.
Until the harness has been run against real logged phases, the honest UI statement is
"ranked under assumption set X, fitted on N observed enemy actions, target accuracy Y%" —
and if N is zero, expected-case ranking should say so rather than quietly using defaults.
