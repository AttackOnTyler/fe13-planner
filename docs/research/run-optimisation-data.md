# What data does whole-run optimisation need, and how much of it exists?

Research for issue #4. Every claim below carries the URL of the source that
owns it. Findings are sorted into three tiers, matching `HANDOFF.md` §2:

| Tier | Meaning |
|---|---|
| **SOURCED** | A citable primary source publishes the numbers. Safe to transcribe. |
| **PARTIAL** | A source exists but does not carry every field the optimiser needs. The gap is named explicitly. |
| **UNDOCUMENTED** | Nobody has published it. Must be observed, calibrated, or left as a policy switch. |

Nothing in this document is an inferred number presented as a sourced one. Where
a number is missing, it says so.

**How the claims here were checked.** Every Serenes Forest quote, every table
shape, every `<td>` count, the four-tuple support analysis, the
`chargrowth13-2.js` contents, the `classes.xml` / `skills.xml` / `units.xml`
values, and the Chrom growth arithmetic against the repo were verified by direct
fetch and parse while writing this. The shop, gold and enemy-coverage figures in
§13–16 come from a dedicated sourcing pass that reported its own verification.
Where a source is described but its contents were **not** audited in depth — the
ROM-dump repositories in §18 Tier C — the text says so rather than implying a
completeness that was not checked.

---

## Availability table

| # | Item | Verdict | Source | Machine-readable? |
|---|---|---|---|---|
| 1 | Character growth rates | **SOURCED** | [Growth Rates — base](https://serenesforest.net/awakening/characters/growth-rates/base/) / [full](https://serenesforest.net/awakening/characters/growth-rates/full/) | HTML tables; **already in repo** (`data/roster.json`), verified correct |
| 2 | Class growth modifiers | **SOURCED** | [Class Growth Rates](https://serenesforest.net/awakening/classes/growth-rates/) | HTML tables; **already in repo** (`data/classes.json`) |
| 3 | Class base stats | **SOURCED** | [Class Base Stats](https://serenesforest.net/awakening/classes/base-stats/) | HTML tables; **not yet in repo** |
| 4 | Class stat caps | **SOURCED** | [Class Max Stats](https://serenesforest.net/awakening/classes/maximum-stats/), [per-character](https://serenesforest.net/awakening/characters/maximum-stats/complete/) | HTML tables; **not yet in repo** |
| 5 | Promotion stat gains | **SOURCED** (as a rule, not a table) | [Class Changing](https://serenesforest.net/awakening/classes/class-changing/) | Derived from #3 — no promotion-bonus table exists or is needed |
| 6 | Reclassing rules & class sets | **SOURCED** | [Class Changing](https://serenesforest.net/awakening/classes/class-changing/), [Class Sets](https://serenesforest.net/awakening/characters/class-sets/) | HTML tables |
| 7 | Class skill lists + learn levels | **SOURCED** | [Skills](https://serenesforest.net/awakening/miscellaneous/skills/) | HTML tables |
| 8 | Second/Master Seal availability per chapter | **SOURCED** | [Item Locations › Items](https://serenesforest.net/awakening/miscellaneous/item-locations/items/), [Shops](https://serenesforest.net/awakening/miscellaneous/shops/) | HTML tables |
| 9 | Recruitment / join chapter | **SOURCED** | [Recruitment › Main Story](https://serenesforest.net/awakening/characters/recruitment/main-story/) | HTML tables (196 `<td>`); **not yet in repo** |
| 10 | Paralogue unlock rules | **SOURCED** | [Gaiden Chapters](https://serenesforest.net/awakening/miscellaneous/gaiden-chapters/) | HTML |
| 11 | Child inheritance — skills, class sets, max-stat mods | **SOURCED** | [Children & Inheritance](https://serenesforest.net/awakening/characters/children/), [FE Wiki Inheritance](https://fireemblemwiki.org/wiki/Inheritance) | HTML |
| 12 | Child inheritance — **base stats and growths formula** | **SOURCED, but community-derived** | [FE Wiki Inheritance](https://fireemblemwiki.org/wiki/Inheritance) — reverse-engineered, not datamined | — |
| 13 | Shop & merchant inventories per chapter | **SOURCED** | [Shops](https://serenesforest.net/awakening/miscellaneous/shops/), [Merchants](https://serenesforest.net/awakening/miscellaneous/merchants/) | HTML tables (no prices); **also as JSON** via [JagenBot](https://github.com/DepressedOiram/JagenBot/tree/main/database/fe13) (MIT) |
| 14 | Item prices | **SOURCED** | [Inventory › Items](https://serenesforest.net/awakening/inventory/items/) and sibling weapon pages | HTML tables |
| 15 | Gold income | **PARTIAL** | Bullion drops per chapter in [Item Locations](https://serenesforest.net/awakening/miscellaneous/item-locations/items/); [Renown](https://serenesforest.net/awakening/miscellaneous/renown/) | Derivable, not published as an income table |
| 16 | Enemy rosters per chapter per difficulty | **SOURCED for Lunatic**, PARTIAL elsewhere on Serenes | [Serenes enemy data](https://wiki.serenesforest.net/index.php/Awakening_Enemy_Data) (Lunatic complete, **zero** main-story Normal/Hard pages); [FE Wiki API](https://fireemblemwiki.org/w/api.php) covers all three with drops | MediaWiki / wikitext via API |
| 17a | Support pairings & marriage candidates | **SOURCED** | [Supports](https://serenesforest.net/awakening/characters/supports/) | HTML; marriage flagged in markup |
| 17b | **Support point thresholds for C/B/A/S** | **SOURCED** | [Support Growth](https://serenesforest.net/awakening/characters/supports/support-growth/) | HTML tables (743 `<td>`), per pair |
| 17c | **Support points per action, and the per-map cap** | **SOURCED but single-sourced** | [Support Basics](https://serenesforest.net/awakening/characters/supports/support-basics/) | HTML; uncited on the page — treat as provisional |
| 18 | Machine-readable game data | **SOURCED** | [Serenes' own calculator JS](https://serenesforest.net/app/java/chargrowth13-2.js), [awakeningaverages](https://github.com/legicode/awakeningaverages), [fire-editor-awakening](https://github.com/Dani88alv/fire-editor-awakening) | JS object literals / XML with in-game IDs |
| 19 | Avatar asset & flaw modifiers (growths + caps) | **SOURCED** | growths only in [calculator JS](https://serenesforest.net/app/java/chargrowth13-2.js); bases & caps in HTML | JS / HTML |

**Headline: the item the ticket flagged as least documented and most important —
support point accumulation — turns out to be fully documented.** It lives on two
Serenes sub-pages that are not linked from the Awakening index
(`supports/support-basics/` and `supports/support-growth/`). The canonical
Supports page carries only pair lists, which is why a first look concludes the
data does not exist. It does, it is tabulated per pair, and it scrapes. See §17b.

**Nothing on the list is a hard blocker.** The genuine gaps are narrower than
expected: the *provenance* of the support accrual rates, the child stat formula,
and enemy-roster coverage on non-Lunatic difficulties.

> **URL-path note.** Awakening lives under `serenesforest.net/awakening/`, not
> `serenesforest.net/fire-emblem-awakening/`. The latter prefix is used for Fates
> and Echoes. Several pages are index stubs whose real tables live one level
> deeper (`recruitment/main-story/`, `item-locations/items/`,
> `supports/support-basics/`, `supports/support-growth/`) — fetching the index
> alone returns no data and will read as a missing source when it is not. **This
> is precisely how the support-point data came to be believed missing.** When a
> Serenes page looks empty, check for child pages before concluding anything.
>
> **Two citation traps.** `serenesforest.net/awakening/miscellaneous/skirmishes/`
> and `.../arena/` return HTTP 200 but serve **Fire Emblem Engage and Fates**
> content respectively (confirmed via `<link rel="canonical">`). FE13 has no arena
> and no Serenes skirmishes page. Check the breadcrumb before citing. Also:
> Bullions live on `/awakening/inventory/items/`, not
> `/awakening/inventory/stones-miscellaneous/`.

---

## Detail

### 1–2. Character growth rates and class growth modifiers — SOURCED, already in the repo

Serenes Forest publishes growth rates in **two forms**, and the difference
matters:

- **Base** (<https://serenesforest.net/awakening/characters/growth-rates/base/>)
  — the character's *personal* growths alone.
- **Full** (<https://serenesforest.net/awakening/characters/growth-rates/full/>)
  — personal growths pre-combined with each class the character can access,
  one column set per class.

The class modifiers that turn one into the other are at
<https://serenesforest.net/awakening/classes/growth-rates/>. All three are real
HTML `<table>` markup and scrape cleanly over plain HTTP. *(The `full` page
carries a "requires JavaScript" notice and a naive text extraction can come back
empty — the data is nonetheless present in the served HTML. Verified directly.)*

**The repo stores base growths plus a class table, which is the right choice**
— it keeps growths valid across reclassing instead of baking in one class.

> **Best single source found in this whole investigation.**
> <https://serenesforest.net/app/java/chargrowth13-2.js> (HTTP 200, 61,627 bytes)
> is the JavaScript powering Serenes Forest's *own* growth calculator. It is
> **first-party to the site and already machine-readable** — plain JS object
> literals, no scraping, no HTML parsing. Verified by direct fetch, it contains:
>
> - `char_growths` — every character, `[HP, Str, Mag, Skl, Spd, Lck, Def, Res]`
>   (`'Chrom': [45,40,10,40,40,70,35,20]`, `'Avatar': [40,40,35,35,35,55,30,20]`)
> - `classes` — per class `{Growths: [8], promoted: bool}`
>   (`'Lord/Great Lord': [40,20,0,20,20,0,10,5]`)
> - `class_sets` — every character's full reclass set
> - `mods` / `mods1` — Avatar **asset** and **flaw** growth modifiers
>
> Every value spot-checked against the repo matched exactly. **Prefer this file to
> scraping the growth pages.**

**Avatar asset/flaw growth modifiers are ONLY in that JS file** — they appear in
no HTML table on the site. The rule is `full = char + class + asset − flaw`,
where the asset table gives the primary stat **+15** (HP **+30**) and the flaw
table gives the primary stat **10** (HP **20**), subtracted. So an HP asset is
+30 growth but an HP flaw is only −20 — the two are deliberately asymmetric.
`data/avatar.json` should be checked against this.

*(Distinct from the **base stat** asset/flaw rule, which is published in HTML at
<https://serenesforest.net/awakening/characters/base-stats/main-story/>: HP asset/flaw
`+5/-3`, Luck `+4/-2`, any other stat `+2/-1`.)*

**Verified end to end.** Chrom's base growths on Serenes read
`45/40/10/40/40/70/35/20` (HP/Str/Mag/Skl/Spd/Lck/Def/Res). `data/roster.json`
holds exactly those. The Lord row of `data/classes.json` holds
`40/20/0/20/20/0/10/5`. Their sum is `85/60/10/60/60/70/45/25` — which is
precisely Chrom's Lord column on the *full* page. The repo's existing growth data
and its composition model both check out against two independent Serenes pages.

This work is **already done in this repo**. On the `restructure` branch:

- `data/roster.json` — 36 characters with base stats, growths, weapon ranks,
  starting inventory, starting skills. Its `source` field reads *"Serenes Forest
  > Fire Emblem: Awakening > Characters > Growth Rates and Base Stats,
  transcribed 2026-08-01."*
- `data/classes.json` — 50 classes of growth modifiers, sourced to *"Classes >
  Growth Rates"*.

Both files carry an `unmodelled` array naming what they deliberately omit. That
convention should be preserved by anything added below.

Avatar growths vary with asset/flaw; `data/avatar.json` already models this.

### 3–5. Class base stats, caps, and promotion gains — SOURCED, not yet transcribed

- **Class base stats**: <https://serenesforest.net/awakening/classes/base-stats/>
  (scrapable, ~550 `<td>`). Columns: **Class, HP, Str, Mag, Skl, Spd, Def, Res,
  Mov, Weapon ranks**. Note there is **no Luck column** — consistent with the
  class *growth* table also having none, which `data/classes.json` already
  records. Verified rows: Mercenary `18/5/0/8/7/5/0`, Mov 5, Sword; Hero
  `22/8/1/11/10/8/3`, Mov 6, Sword and Axe.
- **Class maximum stats**: <https://serenesforest.net/awakening/classes/maximum-stats/>
  gives caps in three tables — non-promoted, promoted, special. Example rows
  verbatim: *Myrmidon 60 HP / 24 Str / 22 Mag / 27 Skl / 28 Spd / 30 Lck / 22 Def
  / 24 Res*; *Swordmaster 80 / 38 / 34 / 44 / 46 / 45 / 33 / 38*. That page notes
  *"The class maximum stats vary slightly, depending on the character"* and links
  to per-character caps at
  <https://serenesforest.net/awakening/characters/maximum-stats/complete/>.
- **Personal max-stat modifiers**:
  <https://serenesforest.net/awakening/characters/maximum-stats/modifiers/>
  (highly scrapable, 1764 `<td>`) gives the per-character `Str/Mag/Skl/Spd/Lck/
  Def/Res` deltas *"added to the class maximum stats to obtain a character's
  actual maximum stats"* — e.g. Chrom `+1/–/+1/+1/-1/-1/–`, Lissa
  `-2/+2/-1/+2/-1/+1/–`. It covers initial, children, DLC and SpotPass
  characters, handles the Avatar's asset/flaw separately, and states the child
  rule independently as *"(their father's modifiers + their mother's modifiers
  +1)"* — a second source agreeing with §11.
- **Promotion stat gains**: there is no table of promotion bonuses, because
  Awakening does not have any. The rule is published at
  <https://serenesforest.net/awakening/classes/class-changing/>:

  > "All stat changes as a result of changing classes are simply the difference
  > between the base stats of the new class and the initial class."

  So promotion gains are *computed* from class base stats (#3), not looked up.
  Worked example from the verified rows above — a Mercenary promoting to Hero
  gains exactly `+4 HP, +3 Str, +1 Mag, +3 Skl, +3 Spd, +3 Def, +3 Res, +1 Mov`,
  because that is the class-base difference and nothing else.

  This is a rule, not a data set — which makes item #3 the load-bearing
  transcription job. Get class base stats in and promotion planning falls out
  for free.

The same page confirms the long-term accounting the optimiser depends on:

  > "when a character changes from a promoted to a non-promoted class, they may
  > receive a significant decrease to their stats" … "the game keeps track of all
  > stat gains, so their long-term growth is unaffected."

`sql/schema.sql` already reserves columns for all of this (`classes.b_*`,
`classes.c_*`), and they are unpopulated.

### 6. Reclassing rules and class sets — SOURCED

From <https://serenesforest.net/awakening/classes/class-changing/>, verbatim:

- Master Seal: a Level 10+ non-promoted unit upgrades to one of two promoted
  classes.
- Second Seal: reclass to one of three non-promoted classes when Level 10+
  non-promoted, **or at any level in a promoted class**. Additionally: *"if the
  character is Level 10 or higher in their promoted class (or Level 30 in a
  special class), in addition to the non-promoted classes, they can also reclass
  to the corresponding promoted classes."*
- *"After a character changes class, their displayed Level will be reset to 1 and
  their internal Level adjusted accordingly."*
- Skills are retained across class changes. A weapon type unusable in the new
  class does not carry over, *"but gained Weapon Exp is remembered"*.

Per-character reclass sets are at
<https://serenesforest.net/awakening/characters/class-sets/> — a two-column
Character/Options table. The Avatar accesses *"every regular class (according to
gender)"*. The table lists **base classes only**; promoted options follow from
the rule above rather than being enumerated. Children have a dedicated section.

Three further rules from the same page, all verbatim, that a planner must not
miss:

> "Finally, when a character is at their **maximum Level**, they may also reclass
> to their current class again (e.g. Cavalier to Cavalier)."

> "The **Dread Scroll** and **Wedding Bouquet** items function exactly like Second
> Seals, but always reclass the character to a Dread Fighter or Bride
> respectively."

> "The Avatar is a special case, as he/she can use a Second Seal to reclass to
> every class (gender permitting), **except** special classes like Lord, Dancer,
> Villager, Taguel, Manakete, Lodestar or Conqueror."

> **Two corrections to premises in the ticket.**
>
> 1. **There is no "level 15 to promote" rule.** Awakening's threshold is a flat
>    **level 10** for both seals. No Serenes page and no datamined structure
>    mentions 15. This is not an undocumented rule — it does not exist.
> 2. **There is no class stat *modifier* table in FE13.** Fates-style class
>    modifiers do not exist here; class **base stats** serve that role via the
>    differential rule in §5. Looking for a modifier table will waste time.
>    (The one thing that *is* called a modifier — the per-character max-stat
>    delta — is a different mechanism, covered in §4.)

This is everything a class-change planner needs, and none of it is in the repo.

### 7. Class skill lists and learn levels — SOURCED

<https://serenesforest.net/awakening/miscellaneous/skills/> is a single scrapable
HTML table (~610 `<td>`) with columns **Skill | Effect | Activation | Class |
Level**. Verified verbatim by parsing the raw HTML:

| Skill | Activation | Class | Level |
|---|---|---|---|
| Vantage | – | Myrmidon | 10 |
| Astra | Skill/2% | Swordmaster | 5 |
| Galeforce | – | Dark Flier | 15 |

This is exactly the class → skill → level mapping the optimiser needs, and it
includes the activation rate string for proc skills.

**A structural regularity, verified rather than assumed.** Tallying the Level
column across the whole table gives only **four distinct values in the entire
game** — Lv 1 (19 entries), Lv 5 (21), Lv 10 (15), Lv 15 (25). Unpromoted classes
teach at 1 and 10; promoted classes at 5 and 15. `classes.xml` (§18) corroborates
the structure: it stores exactly `skill1` and `skill2` per class and contains
**no level field at all** (verified — zero occurrences of "level" in the file),
so the level is a function of class tier rather than stored data.

Still transcribe the Level column rather than generating it — the per-level
counts are not symmetric, so a few classes do not fit the naive reading.

**On "personal skills": the premise in the ticket needs correcting.** Awakening
has no Fates/Three Houses-style personal skill system. What are loosely called
personal skills are (a) skills of a character-exclusive *class* — Lord
(Chrom/Lucina), Tactician/Grandmaster (Avatar/Morgan), Taguel, Manakete, Dancer,
Villager, Conqueror — and (b) starting skills listed per character in the
**Skills** column of
<https://serenesforest.net/awakening/characters/base-stats/main-story/>
(e.g. Donnel/Aptitude, Lissa/Miracle, Gaius/Locktouch). Only two are genuinely
skills the Fire Emblem Wiki names as such: Aversa's **Shadowgift** and Walhart's
**Conquest** — described verbatim on
<https://fireemblemwiki.org/wiki/Inheritance> as *"their personal skills,
Shadowgift and Conquest, respectively"*.

`sql/schema.sql`'s `skills` table and `sql/seed.sql` already encode the *combat
maths* of the proc skills (Sol, Luna, Astra, Lethality, Aether, Ignis, Vengeance,
Pavise, Aegis) with sourced proc divisors. What is missing is the
**class → skill → level** mapping, which is the piece skill planning and child
inheritance both need.

### 8. Second Seal and Master Seal availability — SOURCED, and unusually good

<https://serenesforest.net/awakening/miscellaneous/item-locations/items/> gives
per-chapter acquisition for every item. Verbatim:

> **Master Seal** — Enemy loot: Ch 10, Ch 11, Ch 12, Ch 14, Ch 15, Ch 16 (x2),
> Par 6, Par 7, Par 14, Par 15, Harvest Scramble | Chest: Ch 17 | Village: Ch 8 |
> Armoury: Ch 12, Par 8, Par 12, Par 13 | Merchant: Pro, Ch 1-10, Par 1-3

> **Second Seal** — Enemy loot: Ch 12, Par 5, Par 9 | Chest: Ch 18, Ch 20, Par 12,
> Par 16 | Village: Ch 8, Ch 15 | Armoury: Ch 16, Par 6, Par 10, Par 16 |
> Merchant: Pro, Ch 1-10, Par 1-3 | Other: 100 Renown

Both seals cost **2500G** (<https://serenesforest.net/awakening/inventory/items/>,
columns Icon / Name / Uses / Worth / Description). The 100-Renown Second Seal is
confirmed independently at
<https://serenesforest.net/awakening/miscellaneous/renown/>.

This is a complete, citable seal-availability schedule. It is directly usable for
promotion-timing and reclass-budget planning.

### 9. Recruitment and join chapters — SOURCED

The canonical list is
<https://serenesforest.net/awakening/characters/recruitment/main-story/>, with
columns **Name | Class | Chapter | Recruitment** in three sections (Initial,
Children, SpotPass). It is real HTML table markup and scrapes cleanly (196
`<td>`, verified directly).

**Watch the URL.** The parent page
`…/characters/recruitment/` is an index stub and returns *zero* table cells over
plain HTTP; only the `main-story/` child carries the data. Einherjar/DLC
recruitment is elsewhere again, at
<https://serenesforest.net/awakening/miscellaneous/downloadable-content/>.

Crucially the table carries the **condition**, not just the chapter — which is
what a run planner actually needs, because several units are missable. Verbatim
rows:

- `Kellam | Knight | 3 | NPC, talk with Chrom`
- `Gaius | Thief | 6 | Enemy, talk with Chrom`
- `Donnel | Villager | Paralogue 1 | End of chapter if he gained a Level`
- `Severa | Mercenary | Paralogue 10 | NPC, let her talk to Holland, the enemy Villager`
- `Laurent | Mage | Paralogue 14 | Have Chrom or Miriel visit the south-western village`
- `Walhart | Conqueror | Paralogue 19 | End of chapter, if Chrom fought him in this chapter`
- `Emmeryn | Sage | Paralogue 20 | End of chapter, if she survived this chapter`

This is a real, currently-open gap in the repo. `data/roster.json` says so
explicitly in its own `unmodelled` list:

> "No join chapters. The pasted tables never say when anyone joins, and a
> plausible chapter number would be invented data. Only the Avatar's is known
> (Premonition)."

Confirmed: of 36 characters in `data/roster.json`, exactly one (`Avatar`) has a
`joins` field. **Every deployment, benching and support-scheduling decision needs
this field, and it is one scrape away.** It is the cheapest high-value item on
this entire list — and, contrary to the file's own note, the source *does* say
when everyone joins; the transcription simply used the growth-rate and base-stat
pages, which do not.

The old prototype's `awakening-team-builder-v2.jsx` (see §Team builder, below)
already carries a join label and ordering for all 49 units, which can be used to
cross-check a transcription — but it is one person's notes, not a citable source,
so Serenes must be the authority.

### 10. Paralogue unlock rules — SOURCED

<https://serenesforest.net/awakening/miscellaneous/gaiden-chapters/> gives the
unlock condition for every paralogue:

- Paralogues 1–4 unlock on completing Chapters 3, 5, 7 and 9 respectively.
- Paralogues 5–16 are the child paralogues, each gated on a *specific mother*
  being **married**: Lissa, Olivia, Maribelle, Sully, Sumia, Cordelia, Cherche,
  the Avatar, Panne, Miriel, Tharja and Nowi.
- Paralogues 17–23 unlock after Chapter 18 or Chapter 25, with the later ones
  requiring SpotPass data.

**Correction to the framing in the ticket.** The ticket asks "which support rank
between *which parents*" opens each child paralogue. The source shows the
condition is **keyed to the mother alone**: the column reads literally *"Lissa is
married to somebody"*. There are twelve child paralogues and twelve gated
mothers, and **any eligible husband satisfies the condition**. Do not model the
unlock as a `(mother, father)` pair key — it is a single `mother → married?`
predicate. The father choice determines the child's *stats, skills and class
set*, not whether the paralogue opens.

**Two conditions must both hold**, and this is easy to miss: the marriage must
exist **and** Chapter 13 must be cleared — Paralogues 5–16 sit under an "After
Chapter 13" section header on the source page. Once both hold, the paralogue
appears immediately.

**There is no deadline on the marriages themselves** (except Chrom's). Verbatim
from <https://fireemblemwiki.org/wiki/Inheritance>: *"Children become recruitable
after Lucina joins the Shepherds, but there is no specific chapter before which
the parents must marry. The exception is Chrom."* So the only hard scheduling
constraint in the whole child system is Chrom's end-of-Chapter-11 auto-marriage —
everything else is soft, and the optimiser can defer it.

A further wrinkle the page records in footnotes: some paralogues are unlocked but
not yet *reachable* on the world map, and need an intervening chapter or
paralogue to travel to. Verbatim: `*1: or Paralogues 9 and 10`,
`*2: or Paralogue 12`, `*3: or Paralogue 6 and/or 12`, `*4: or Paralogue 5 or 10`,
`*5: or Paralogue 5`. A scheduler that models unlock without reachability will
produce plans the player cannot execute.

Non-child paralogues: 1–4 (Donnel, Anna), 17 (Tiki), and 18–23 (SpotPass).

**Marriage is S rank**, sourced from
<https://serenesforest.net/awakening/characters/children/>, verbatim: *"Opposite
gender characters who obtain an 'S' support level will marry and their children
will join up in paralogues after a certain point in the game."*

**Chrom is a special case** with a hard deadline (Fire Emblem Wiki, verbatim):
*"Chrom … automatically marries whoever he has the highest support level with at
the end of Chapter 11, if he has not already done so; if he has not gained enough
support points with any of his potential brides, or they are already married, he
will instead marry an un-named village maiden."* This is the single most
schedule-sensitive fact in the whole run — and it is stated in terms of *support
points*, the one quantity nobody has published (§17).

So: this item is fully sufficient for child-paralogue scheduling **except** that
you cannot predict *when* an S rank will land. That is item 17.

### 11–12. Child inheritance — SOURCED, with the stat formula community-derived

From <https://serenesforest.net/awakening/characters/children/>, verbatim:

- **Skills**: *"The children inherit the last active Skill from each of their
  parents."* — i.e. the **bottom-most equipped skill in each parent's five-slot
  active list, one from each parent, two in total**. Not "the last two skills".
- **Timing**: inheritance is locked *"at the moment you enter the mission
  required to recruit the child"* (Fire Emblem Wiki adds: *"For Lucina, this
  occurs at the end of Chapter 13."*). Parents' skill loadouts can therefore be
  re-equipped right up to entering the map — a real and exploitable scheduling
  freedom the optimiser should model.
- **Max stat modifiers**: *"Children characters inherit the sum of their parent's
  maximum stat modifiers, **+1**."*
- **Class sets**: *"In general, children inherit all the regular class options
  from both their parents"*, with gender-exclusive classes substituted per a
  table on the page.

The consolidated write-up is <https://fireemblemwiki.org/wiki/Inheritance>,
which publishes the actual formulas, verbatim:

```
Growth rates:  (Father's base growth rates + Mother's base growth rates
                + Child's base growth rates) / 3
Base stats:    (Father's personal stats + Mother's personal stats
                + Child's personal stats) / 3
Max stat mods: (Father's max stat modifiers + Mother's max stat modifiers)
                + child bonus     [0 for a Morgan whose parent is itself a
                                   child unit, 1 otherwise]
```

where "personal stats" means current stats minus class base stats.

> **Sourcing caveat, and it matters.** These formulas are **community
> reverse-engineering, not a datamine.** The wiki's own footnotes cite Serenes
> Forest *stat tables* as their basis, not any ROM or binary. Under `HANDOFF.md`
> §2 this is a **modelling choice**, not a sourced constant. It should be
> recorded as such, with a calibration check against a real playthrough.
>
> Practical note: `fireemblemwiki.org` returns HTTP 403 to automated fetchers.
> It loads normally in a browser and over `curl` with a browser user-agent.

**This validates and slightly reframes what the repo already has.**
`data/roster.json` records the children as inheritance modifiers with growths as
*"the absolute component of (Father + Mother + Child) / 3"* — which now has a
citable origin. The correct fix is not to change the numbers but to **label them
as a modelling choice rather than a sourced one**, since the file currently
presents them in the same register as the Serenes-sourced fields.

Other inheritance facts, all verbatim from the Fire Emblem Wiki:

- Children inherit skills *"regardless of whether or not the child can access the
  class that learns the inherited skill"* — so male children can inherit
  Galeforce and Demoiselle. This widens the planning space considerably.
- **Hard-coded exceptions**: Chrom always passes Aether to Lucina; a son by Chrom
  inherits Rightful King, another daughter Aether. Robin × Lucina → Morgan always
  inherits Aether; Robin × Chrom's line → Rightful King; Robin × Aversa →
  Shadowgift; Robin × Walhart → Conquest.
- **Never inheritable**: Special Dance (Olivia's children), and all DLC skills.
- **Reclass sets**: *"Children will inherit all of their parents' reclassing
  options, gender permitting… Conqueror and Dancer can never be inherited. Only
  Lucina can inherit Lord from Chrom."*
- **Morgan's base class**: *"When Morgan is recruited in Paralogue 12, they will
  be in the original base class of his father/her mother. If Robin married Chrom,
  Lucina, Olivia, or Walhart, Morgan will instead begin in the Tactician class."*
- **Hair colour**: inherited from the father, except Lucina (fixed) and female
  Morgan (mother's).

**Children join at Level 10, unpromoted, flat — no level scaling.** Confirmed
from the Children section of
<https://serenesforest.net/awakening/characters/base-stats/main-story/>: Owain
Myrmidon 10, Inigo Mercenary 10, Kjelle Knight 10, Lucina Lord 10, Morgan
"Varies" 10. Whether *paralogue enemies* scale to your progress is
**UNDOCUMENTED** — no primary source found.

### 13–15. Shops, merchants, and gold — SOURCED for stock, PARTIAL for income

- **Shops** (<https://serenesforest.net/awakening/miscellaneous/shops/>): a
  three-column Location / Chapter / Items table. Examples verbatim: *Southtown
  (Pro.)* — Bronze Sword, Bronze Lance, Bronze Axe, Bronze Bow, Fire;
  *Ylisstol (Ch. 6)* — Heal, Mend, Vulnerary, Magic Tonic, Resistance Tonic;
  *Carrion Isle (Ch. 13)* — Elfire, Elthunder, Elwind, Nosferatu, Reeking Box.
  Second Seals stock at Port Ferox (Ch. 12), The Mila Tree (Ch. 16) and several
  paralogues; Master Seals at Port Ferox (Ch. 12), Duelling Grounds (Par. 8) and
  others. **Gap: this page carries no prices.** Prices come from the inventory
  pages (#14), so the join is a two-source one.
> **Items are difficulty-invariant, and this is a real modelling simplification.**
> The shops, merchants and item-location pages contain **zero** mentions of
> Lunatic (verified by grep across the fetched HTML). Shop stock, merchant stock,
> chest and village contents, and enemy *drop items* are the same on all three
> difficulties. Only enemy stats and counts vary. So the entire item/economy layer
> needs no difficulty axis — only the enemy layer does.

> **Note:** there is **no base-camp convoy shop** in FE13. The convoy is storage
> only. Nothing needs modelling there.

- **Merchants** (<https://serenesforest.net/awakening/miscellaneous/merchants/>):
  stock is per-chapter and documented, but is *"three extra items randomly
  selected from a pre-determined list"* on top of the local shop, one of each.
  **The random component is a genuine planning limit** — merchant stock is a
  distribution, not a schedule, and an optimiser must treat it as such rather
  than assuming availability. The rare pool is enumerated on the page: Hammerne,
  Seraph Robe, Energy Drop, Spirit Dust, Secret Book, Speedwing, Goddess Icon,
  Dracoshield, Talisman, Arms Scroll. Rift Doors summon merchants on demand
  (1000G, <https://serenesforest.net/awakening/inventory/items/>); Risen
  occupying a location block access to its merchant.

  **Stock is fixed per location, not time-varying.** It improves across the game
  only because later locations stock better tiers — armoury Bronze (Pro) → Iron →
  Steel (Ch 9) → Silver (Ch 17) → Brave (Ch 25), merchants one tier ahead. There
  is no restock mechanic to model.
- **Gold income — PARTIAL.** There is no published "gold per chapter" table,
  because Awakening has no chapter-completion gold reward. Income is (a) selling
  loot at half Worth, (b) Bullions. Bullion locations *are* published per chapter
  at <https://serenesforest.net/awakening/miscellaneous/item-locations/items/>,
  verbatim:

  > **Bullion (M)** — Enemy loot: Ch 5, Ch 7, Ch 10, Ch 16 (x2), Ch 24, Par 11,
  > Par 13, Par 15, Par 20 | Chest: Ch 14, Ch 18, Par 8, Par 10, Par 12, Par 16 |
  > Event: Par 6 (Inigo), Par 7 (NPC), Par 11 (NPC)

  > **Bullion (L)** — Enemy loot: Ch 12, Ch 20, Par 9, Par 18 | Chest: Ch 11,
  > Ch 17, Ch 21, Par 4 | Village: Ch 15, Par 14 | Event: Par 22 | Other: 1000 Renown

  Bullion sale values are sourced: S sells for 1,000G, M for 5,000G, L for
  10,000G (<https://serenesforest.net/awakening/inventory/items/>).

  So a per-chapter gold *budget* is **derivable and citable** — it is just not
  published pre-computed. Enemy-drop loot value additionally depends on the enemy
  roster (#16).

  The rest of the income model, each sourced:

  - **Starting purse 5,000G**; sell price is **Worth ÷ 2** (÷ 4 for the handful of
    event-tile/Barracks "lost items", per the footnote on the items page).
  - **Despoil**, verbatim from the skills page: `Despoil | Obtain Bullion (S) from
    the enemy if the user defeats the enemy | Luck% | Barbarian | 1` — i.e.
    Luck% chance of 1,000G per kill. A real, plannable income source.
  - **Verified negative results**, which matter as much as the positives: event
    tiles give no gold (<https://serenesforest.net/awakening/miscellaneous/hidden-treasure/>
    lists only relationships, lost items, EXP and weapon EXP); the Barracks gives
    no gold; Renown gives no gold directly; villages and chests give items, not
    gold. **Awakening's gold economy is essentially "sell Bullions and loot".**
  - **Difficulty scaling of income: no evidence it exists.** The only
    difficulty-dependent gold figure found anywhere is a *sink* — the Reeking Box
    costs 4,800G on Hard and above and is free on Normal. Model income as
    difficulty-invariant.
  - **Skirmish gold is PARTIAL**: Bullion (S) drops are confirmed, but the
    item-locations page explicitly excludes randomly-obtained skirmish and Double
    Duel items, so drop rates are undocumented.

- **DLC** is documented under
  <https://serenesforest.net/awakening/miscellaneous/downloadable-content/>, which
  is an index splitting into Japan / North America / Europe sub-trees. DLC maps
  are the game's uncapped gold and EXP faucets and would dominate any optimiser
  that allowed them. The existing team builder scopes itself to a
  **cartridge-only run**, and this document assumes the same; if DLC is ever in
  scope it is a separate sourcing exercise.

- **Renown** (<https://serenesforest.net/awakening/miscellaneous/renown/>): full
  threshold → item table, and earning rates (10 per chapter, 10 per skirmish, 50
  per SpotPass/StreetPass team defeated). `sql/schema.sql` already has a
  `renown_rewards` table waiting for it.

### 16. Enemy data per chapter per difficulty — PARTIAL

<https://wiki.serenesforest.net/index.php/Awakening_Enemy_Data> indexes per
chapter *and* per difficulty, URL pattern
`Awakening_[NM|HM|LM]_Enemy_Data:_Chapter_[n]` (and `…:_Paralogue_[n]`). Spot
check of `Awakening_LM_Enemy_Data:_Chapter_1` confirms a full roster with Name,
Class, Level, all eight stats, Mov, weapon rank, equipment and skills.

**The coverage gap is sharper than "patchy".** Of 220 links on that index, 119
are redlinks. Broken down:

| Mode | Pages existing | Missing |
|---|---|---|
| Lunatic | 68 | **0** |
| Normal | 15 | 53 |
| Hard | 4 | 64 |

**Every existing Normal/Hard page is SpotPass or DLC** — there is not one
Normal or Hard page for any main-story chapter or paralogue. Lunatic is complete
(Premonition → Endgame, Par 1–23, SpotPass, DLC). Since this tool targets
Lunatic/Lunatic+, that is close to a non-issue.

**Second gap: no drop column.** The Serenes enemy pages carry no item-drop field,
so they must be joined by hand against the item-location pages (§8).
Reinforcements are not separated out either.

**Fire Emblem Wiki fills both gaps**, and is the better source if you want
per-chapter data. Its `/wiki/*` paths reject automated fetchers, but the API
works:

```
https://fireemblemwiki.org/w/api.php?action=parse&page=Shepherds%20(chapter)&prop=wikitext&format=json&formatversion=2
```

That returns structured wikitext with `Chapter data | Character data | Item data
| Shop data | Event tiles | Enemy data | Boss data`. Enemy data is wrapped in
`{{Tab|tab1=Normal|tab2=Hard|tab3=Lunatic(+)}}`, stats appear as ranges where
growths are random (`hp=17~18`), **drops are flagged inline**
(`type=drop`), and `{{ChapData}}` carries per-difficulty enemy counts. Licence is
GFDL 1.3, so attribution is required if any of it is redistributed.

Reinforcements remain user-entered/observed regardless, which the repo's chapter
format already treats as first-class (`chapters/*.json`, per `HANDOFF.md` §3).

### 17a. Support *pairings* — SOURCED and machine-extractable

Before the bad news, the good: **who can support whom, and who can marry, is
fully documented and scrapable.**

<https://serenesforest.net/awakening/characters/supports/> is a real HTML table
(113 `<td>`) giving each character's complete support partner list. Marriage
candidates are marked in the markup with
`<span style="color: #cc0000;">…</span>`, so the marriage sub-graph can be
extracted mechanically rather than transcribed. Verified raw markup for Chrom:

```html
Frederick, Lissa, <span style="color: #cc0000;">Sully</span>, Vaike,
<span style="color: #cc0000;">Sumia</span>, <span style="color: #cc0000;">Maribelle</span>,
Gaius, <span style="color: #cc0000;"> Olivia</span>
```

That yields Chrom's marriage candidates as Sully, Sumia, Maribelle and Olivia —
which independently confirms the `CHROM_S` list hard-coded in the old team
builder. The support *graph* is solved.

`units.xml` in the save editor (§18) carries the same support lists as data, as a
cross-check.

### 17b. SUPPORT POINTS — SOURCED. The ticket's premise was wrong.

**This item was expected to be the blocker. It is not. It is one of the
best-documented things on the list.** The data was missed because it lives on two
sub-pages that are not linked from the Awakening index and are easy to conclude
do not exist:

- <https://serenesforest.net/awakening/characters/supports/support-basics/>
- <https://serenesforest.net/awakening/characters/supports/support-growth/>

Both are real HTML tables (42 and **743** `<td>` respectively) and scrape cleanly.
The canonical Supports page — the one the index links — carries only pair lists,
which is why a first look says "undocumented".

#### Points per action — verbatim from Support Basics

| Action | Points |
|---|---|
| "Fight an enemy with a Support Unit present (e.g. while paired up)" | **+6/9** |
| "Fight an enemy while adjacent to an ally (not the Support Unit)" | **+2/9** |
| "Use a staff on or dance for an ally" | **+2/9** |
| "Activate a Dual Strike or a Dual Guard (random chance)" | **+2/9** |
| "Pair up and trigger an event tile (random chance)" | **+1** |
| "Converse in the Barracks (random chance)" | **+1** |
| "Use a 'Seed of Trust' item while paired up" | **+1** |

Points are fractions in ninths and are **rounded to the nearest integer at the
end of the map**.

#### Per-map cap — verbatim

> "Each pair can gain a maximum of **3** support points per map."

and, where one unit is building several supports at once, the gains are ranked
**per unit**:

> "the support points are reduced to **2** for the pair with the second-highest
> points, **1** for the pair with the third-highest points and **0** for pairs
> with less points."

Ties break by in-game support-list order. **This cap is the single most important
fact for pair-up scheduling** — it means support growth is bounded at roughly 3
points per map per pair, so an S rank at 14–18 points has a hard floor of about
5–7 maps of dedicated pairing. That is a schedulable quantity.

#### Thresholds — per pair, fully tabulated

Support Growth gives, for **every** character, the cumulative points needed for
C/B/A/S against each partner. Verbatim samples:

| Character | Partner | C | B | A | S |
|---|---|---|---|---|---|
| Chrom | Any male | 3 | 8 | 15 | – |
| Chrom | Sumia | 2 | 6 | 10 | 14 |
| Frederick | Avatar (M), Henry, Virion, Chrom | 3 | 8 | 15 | – |
| Frederick | Maribelle | 2 | 6 | 10 | 14 |

Chrom's marriage candidates, verbatim from Support Basics: Sumia `2/6/10/14`,
Sully `3/7/11/16`, Maribelle `3/7/11/16`, Avatar `4/8/13/18`, Olivia `4/8/13/–`.

**Thresholds are not per-pair-arbitrary — they fall into exactly four speed
classes.** Verified by scraping and tallying every row on the page:

| Tuple (C/B/A/S) | Rows | Reading |
|---|---|---|
| `4/8/13/18` | 47 | slow — and this is the *default* for opposite-sex pairs, not a penalty |
| `3/8/15/–` | 47 | non-romantic (no S available) |
| `2/6/10/14` | 34 | fast |
| `3/7/11/16` | 20 | medium |

148 rows, four tuples, no others. **The whole table compresses to a single
per-pair class label**, which is a much smaller thing to model than four numbers
per pair.

#### Three premises in the ticket that do not correspond to real mechanics

1. **There is no "standing adjacent at end of turn" gain.** Awakening has no
   end-of-turn tick at all. Every combat-derived source requires *entering
   combat*. A planner that models per-turn adjacency will be wrong.
2. **Killing the enemy is not required and grants nothing extra.** Entering
   combat is the trigger.
3. **There is no "finish a chapter paired" bonus.**

Also note the framing "pair-up vs adjacent" is not quite the real distinction.
The **Support Unit** earns +6/9 whether it is the pair-up partner *or* merely the
adjacent ally with the highest support level (per
<https://serenesforest.net/awakening/miscellaneous/dual-system/>: if not paired,
the Support Unit is *"the adjacent ally whom they share the highest support
level with"*). Pair Up does not raise the rate — it **guarantees which unit holds
the slot**. Third parties merely adjacent earn the 3×-lower +2/9.

#### Sourcing grade — read this before hard-coding anything

| Claim | Grade |
|---|---|
| Per-pair C/B/A/S thresholds | **SOURCED.** Published in full, and their four-tuple structure independently re-derived here by scraping all 148 rows. |
| One S per unit; opposite-gender only; S implies marriage | **SOURCED** — Serenes Supports and Children pages. |
| The +6/9, +2/9, +1 action rates | ⚠️ **Single-sourced to Serenes Forest, and the page carries no credit line** (verified: unlike the shops and item-location pages, which credit *FEA Perfect Guidebook* and the FEA 2ch wiki, Support Basics cites nothing). Treat as provisional. |
| The 3-per-map cap and the 3/2/1/0 ranking | ⚠️ **Same page, same caveat.** Provisional. |
| "Thresholds vary by difficulty" | **Unsupported.** Nothing on any page suggests it, and the thresholds are published as flat per-pair values. Do not model it. |

The practical reading: **the thresholds are safe to hard-code; the accrual rates
and the cap should be entered as `assume.*`-style provisional constants with a
calibration harness**, exactly as `HANDOFF.md` §2 prescribes.

> I did not find a datamined confirmation of the *rates* — no support-gain table
> appears in any of the extracted data files surveyed in §18, all of which cover
> units, classes, skills and items rather than engine constants. That is an
> absence of evidence, not evidence of absence: I did not examine `code.bin`, and
> cannot say whether such a table exists somewhere unexamined.

One observable consequence worth keeping, because it is a good calibration test:
a single dance is 2/9 ≈ 0.22, which **rounds to zero**. Actions do not
accumulate value across maps.

### 18. Machine-readable sources — SOURCED for most of the above

Almost none of this needs hand-transcribing. Sources in descending order of
"ready to use".

**Tier A — decoded and ready.**

- **<https://serenesforest.net/app/java/chargrowth13-2.js>** — first-party to
  Serenes Forest. Character growths, class growths, reclass sets, Avatar
  asset/flaw growth modifiers. See §1–2. **Start here.**
- **<https://raw.githubusercontent.com/legicode/awakeningaverages/main/data.js>**
  — ~109 KB of plain JS `Map` literals: `charGrowths`, `classGrowths`,
  `classCaps`, `classBases`, `classPools` (gender-aware reclass sets),
  `promotions`, `childBases`, `charBonuses` (Hard/Lunatic base-stat bonuses),
  `assetGrowths`/`flawGrowths`/`assetCaps`/`flawCaps`, stone effects, `genders`,
  `defaultParents`. Its asset/flaw tables match Serenes' `chargrowth13-2.js`
  exactly, so the two independently cross-validate.

**Tier B — save-editor databases (real in-game IDs).**
<https://github.com/Dani88alv/fire-editor-awakening>, under
`src/main/resources/com/danius/fireeditor/database/`:

- `skills.xml` — 106 skills with IDs, plus `inherit="false"` flags (Special
  Dance, all DLC skills, Aggressor, Rally Heart, Bond, Resistance +10) and
  `forceGender` (Rightful King = M, Aether = F). **This directly encodes the
  inheritance exceptions in §11 as data**, which is better than transcribing
  prose.
- `classes.xml` — class ID, `skill1`/`skill2`, promotion targets, base stats,
  max stats, `exclusive` flags.
- `units.xml` — 58 units: personal max-stat additions, male/female class sets,
  five skill slots, full support lists, hair colour, and `parent="<unitId>"`
  links for all 13 children.
- `savefile/units/extrablock/ChildBlock.java` documents the save block holding
  each child's father, mother and all four grandparents with stat modifiers.

> ⚠️ **Known data bug — guard against it on import.** `units.xml` gives Cynthia
> `parent="13"`, but unit 13 is Lon'qu; it should be 12 (Sumia). Every other
> child's `parent` is correct, and Cynthia's `color` matches Sumia's exactly,
> confirming the intent. Validate on load, loudly, per the repo's existing
> convention.

**Tier B2 — shop and item data as JSON.**
<https://github.com/DepressedOiram/JagenBot/tree/main/database/fe13> (MIT).
`shop.json` (64 KB, 169 entries) keys every location to its `shop` and `merchant`
stock; `item.json` (125 KB, 189 entries) gives `price`/`sell` plus the inverse
index of which shops and merchants carry each item. `char.json` splits base
stats, weapon ranks and skills by **normal/hard/lunatic**. Cross-validated
against Serenes: Master Seal armoury `portferox/duelinggrounds/theruinsoftime/
lawsend` = Serenes' `Ch 12, Par 8, Par 12, Par 13`, and both merchant lists are
the same 14 locations. Mirror: `izumi-niche/OifeyBot` (byte-identical
`shop.json`). **No enemy rosters** — use the Fire Emblem Wiki API (§16).

**Tier C — raw ROM dumps and struct schemas.** Only needed to settle a
disagreement between the sources above. These exist and are FE13-specific;
I confirmed the repositories but did **not** audit their contents in depth, so
treat the descriptions as pointers rather than verified inventories.

- <https://github.com/thane98/paragon> — the canonical FE13/14/15 editor,
  **schemas only, no game data** (`Data/FE13/Types/*.yml` byte layouts). One
  structural fact worth carrying: FE13 has **no `ShopData` table** — shop stock
  lives in `ChapterData.shop_1..5` / `merchant_1..9`, and difficulty scaling
  lives in `PersonData.hard_bonus` / `lunatic_bonus`. So "roster per difficulty"
  is always a join, never a table.
- <https://github.com/Nyaaaa2314/FEARC> — raw `dispos` dumps (~102 files) with
  spawns, inventory and drop flags. ⚠️ **No license declared — do not
  redistribute its contents.**
- <https://github.com/SciresM/FEAT> — extractor for 3DS Fire Emblem RomFS, if
  dumping from a cartridge directly.
- <https://github.com/tom-overton/awakening-item-editor> — useful for its
  `IIDtoName.txt` JP→EN join key.

**Tier D — scraper reference.** <https://github.com/khazixi/awakening-db>: its
`schema.sql` contains `skills(skill, effect, activation, class, level)` —
precisely the class → skill → level mapping of §7 — plus `basestats`,
`classbase`, `characterclasses` and `character_assets`, and its `main.go`
enumerates the canonical Serenes URL set.

**Gaps, stated plainly:**

- No public repository holds a fully decoded FE13 `GameData.bin` as JSON/CSV.
  There is no FE13 equivalent of a clean assets-json project.
- No repository found contains machine-readable **recruitment** or **paralogue
  unlock** data. Both must come from Serenes. Neither is large.

> ⚠️ **Sources disagree on at least one point — check before trusting any single
> one.** Game data splits male and female Lord maximum stats — verified directly
> in `classes.xml`: `Lord (M) = 60/27/20/25/26/30/26/25` vs
> `Lord (F) = 60/25/20/26/28/30/25/25` — whereas Serenes publishes a single
> `Lord` row. If Chrom's caps ever matter exactly, prefer the game data.

---

## What the old team builder already encodes — judgement, not data

`C:\Users\tyler\Projects\fe13-team-builder\awakening-team-builder-v2.jsx`, 1,161
lines, covers all 49 units. Mapping it against the list above:

| Item | Encoded in the JSX? | As what |
|---|---|---|
| Growth rates | No | — |
| Class growth modifiers | No | — |
| Class skill lists / learn levels | **Qualitatively** | Skills named in prose (`"Dual Guard+ at Great Knight 15"`, `"Sage first for Tome Faire at level 15"`) and as opaque capability tags (`sol`, `nos`, `gf`, `dg`, `ds`, `chm`, `dsup`, `hex`). No class→skill→level table. |
| Promotion / reclass paths | **Qualitatively** | Every role carries a `path` string (`"Mercenary → Hero"`, `"Thief → Fighter → Hero"`) and an investment grade `inv: low\|med\|high`. These are *recommended* paths, not the legal reclass set, and there are no stat consequences attached. |
| Seal availability | **Implicitly only** | Prose such as *"Master Seal on arrival"*, *"Prime target for the early Second Seal"*. No schedule, no count, no budget. |
| Support points | No | — |
| Support *reachability* | **Yes, as a rule set** | `pairRank(a,b)` returns `none\|A\|S` from `GENDER`, `CHROM_S`, `AVATAR_ONLY` and `NO_SUPPORT` lists. This is *who can reach S*, never *when*. Its `CHROM_S` list is independently confirmed correct by the Serenes marriage-candidate markup (§17a). |
| Recruitment / join chapter | **Yes, as labels** | `join: "Ch. 8"` plus a numeric `order` and a `pre12` boolean, for all 49 units. Uncited, but a usable cross-check for a Serenes transcription. |
| Paralogue unlock rules | **Partially** | Children carry `join: "Paralogue 9"`. The parent-marriage gate is prose only (*"Inherits Galeforce if Sumia or Robin reaches it before the end of Chapter 13"*). |
| Child inheritance | **Qualitatively** | Extensive prose on who should father whom and which skill arrives fastest (*"Virion promotes straight to Sniper and passes Bow Faire early; Stahl takes so long the skill arrives after Inigo is already outclassed"*). No formula, no skill-slot model. |
| Shops / gold | No | — |
| Pair-up stat fit | **Qualitatively** | `GIVES` (which stats each unit contributes) and `NEEDS` (what each build lacks) as stat-name lists, scored by `scoreSupport()` with hand-tuned weights. `GIVES` is a coarse restatement of the real per-class pair-up table, which the repo already models *numerically* in `fe2/pairup.py`. |

**The summary the ticket asks for**: the JSX is entirely judgement. It encodes
*preferences over* the data — which unit should take which role, which father is
worth the wait, which path repays its investment — and almost none of the data
itself. The two places it holds something the repo does not are (a) join
chapters, as uncited labels, and (b) the S-rank reachability rules, which are a
genuinely useful piece of logic. Everything else is theorycraft that the
optimiser should *replace with computation*, not import.

Note also that `fe2/pairup.py` already supersedes the JSX's `GIVES` table with
the real sourced per-class pair-up bonuses and the Dual Support rank table.

---

## What the repo already has

Worth stating plainly, because it changes what "blocked" means:

| Already in `restructure` | Where |
|---|---|
| Character base stats, growths, ranks, starting kit (36 units) | `data/roster.json` — verified correct in §1 |
| Class growth modifiers (50 classes) | `data/classes.json` — verified correct in §1 |
| Children as inheritance modifiers | `data/roster.json` → `children` |
| Avatar asset/flaw | `data/avatar.json` |
| Per-class Pair Up bonuses + Dual Support rank table | `fe2/pairup.py` — sourced, tested |
| Proc-skill activation maths | `sql/seed.sql` |
| Support **rank effects** (C/B/A/S → stat and hit/avoid/crit bonuses) | `fe2/pairup.py` |
| Support **rank tracking** as an observed event | `fe2/actions.py::support_grew`, `fe2/run.py::support_level` |
| Empty tables awaiting data | `sql/schema.sql`: `shop_items`, `renown_rewards`, `classes.b_*`/`c_*` |

The architecture is already correct on the hardest point. `support_grew` records a
rank change rather than deriving it, and `run.py` enforces only that supports
climb one rank at a time and never fall. **So the missing accrual numbers block
*prediction*, not *tracking*** — and now that the numbers exist, prediction
becomes a layer on top of a model that already holds the state.

---

## RECOMMENDATION

### Buildable now — no new research needed

1. **Recruitment and join-chapter scheduling.** Scrape
   `characters/recruitment/main-story/` into `data/roster.json`'s empty `joins`
   fields. 35 rows, includes the missable-unit conditions. This is the highest
   value-per-hour item in the whole list and it unblocks every deployment and
   benching decision.
2. **Class change and promotion planning.** Load class base stats and caps
   (§3–4), and promotion gains fall out of the published differential rule — no
   promotion table needed. Fill the `classes.b_*` / `classes.c_*` columns that
   `sql/schema.sql` already reserves.
3. **Skill planning and child skill inheritance.** The class → skill → level
   table (§7) plus the "last active skill from each parent" rule and the
   `inherit="false"` flags from `skills.xml` (§18) make this fully computable,
   including the *timing* freedom — inheritance locks only when you enter the
   paralogue.
4. **Seal budgeting.** Per-chapter Second/Master Seal availability is completely
   tabulated (§8), prices are known, Renown is known. A "can I afford this
   reclass, and when does the seal arrive" planner is buildable today.
5. **Paralogue and marriage scheduling.** Unlock rules are exact (§10). Combined
   with §17b, "which mothers must be married by when" is now a solvable
   constraint problem rather than a judgement call.
6. **Pair-up scheduling to hit support thresholds — the ticket's marquee
   feature.** With per-pair thresholds (§17b), the 3-points-per-map cap, and the
   3/2/1/0 per-unit ranking, you can compute a *lower bound on maps required* for
   any target S rank, and detect when a plan is infeasible against Chrom's
   end-of-Chapter-11 marriage deadline. This was the thing the ticket assumed was
   blocked. It is not.

### Buildable, but mark the constants provisional

7. **Support accrual simulation.** Use the §17b rates, but register them as
   `assume.*` provisional constants with a calibration harness, because the rates
   and the cap are single-sourced and uncited. The thresholds themselves are
   safe. This exactly matches `HANDOFF.md` §2, and the existing `support_grew`
   log gives you the calibration data for free: every recorded rank-up is a
   labelled test case.
8. **Child stat projection.** The `(Father + Mother + Child) / 3` formulas are
   citable but community-derived. Same treatment: implement, label as a modelling
   choice, calibrate against the user's real playthrough. **Also re-label the
   existing note in `data/roster.json`, which currently presents this formula in
   the same register as the sourced fields.**

### Genuinely blocked, and none of it blocks the optimiser's core

9. **Enemy rosters on Normal and Hard — on Serenes only.** Lunatic is *complete*
   there (68/68); Normal and Hard have **no** main-story pages at all. But this
   is recoverable rather than blocked: the Fire Emblem Wiki API carries all three
   difficulties with drops flagged inline. Since the tool targets
   Lunatic/Lunatic+ anyway, this is a non-issue today.
10. **Reinforcement waves.** Not published anywhere, on any difficulty. Already
    the user's job by design (`chapters/*.json`).
11. **Exact cap-clamping semantics on reclass.** "The game keeps track of all
    stat gains" is qualitative; what happens to the stored value when a stat is
    capped and later reclassed out is not specified. Observable, not published.
12. **Merchant rare-item stock.** Genuinely random — three items from a
    pre-determined list. This is a distribution, not a schedule, and an optimiser
    must not assume availability.
13. **Paralogue enemy level scaling.** No primary source found either way.

### Sequencing

The cheapest path to a working run optimiser is: **recruitment chapters → class
bases and caps → class skill table → support thresholds**. Those four unlock
items 1–6 above, all four are scrapable rather than hand-transcribed, and none
requires a decision about unverified numbers. Everything requiring judgement
(items 7–8) can be deferred behind provisional constants without blocking the
build.

The old team builder should be treated as a **source of preferences to test
against, not data to import** — its only genuinely useful pieces are the
S-reachability rules (now independently confirmed) and its join-chapter labels
(now superseded by a citable source).
