-- FE13 Lunatic+ Planner -- schema v0
-- Two zones: REFERENCE (game data, immutable per patch) and RUN (your playthrough).
PRAGMA foreign_keys = ON;

-- =========================================================
-- CONFIG: every tunable combat constant lives here, never in code.
-- provenance: 'confirmed' | 'provisional' | 'calibrated'
-- =========================================================
CREATE TABLE IF NOT EXISTS config (
    key         TEXT PRIMARY KEY,
    value       REAL NOT NULL,
    provenance  TEXT NOT NULL DEFAULT 'provisional',
    notes       TEXT
);

-- =========================================================
-- REFERENCE DATA
-- =========================================================
CREATE TABLE IF NOT EXISTS classes (
    id            INTEGER PRIMARY KEY,
    name          TEXT NOT NULL UNIQUE,
    tier          INTEGER NOT NULL DEFAULT 1,   -- 1 base, 2 promoted, 3 special
    mov           INTEGER NOT NULL DEFAULT 5,
    crit_bonus    INTEGER NOT NULL DEFAULT 0,   -- Swordmaster/Assassin etc.
    is_mounted    INTEGER NOT NULL DEFAULT 0,
    is_flying     INTEGER NOT NULL DEFAULT 0,
    is_armored    INTEGER NOT NULL DEFAULT 0,
    is_dragon     INTEGER NOT NULL DEFAULT 0,
    is_beast      INTEGER NOT NULL DEFAULT 0,
    -- class bases & growths (added to personal)
    b_hp INTEGER DEFAULT 0, b_str INTEGER DEFAULT 0, b_mag INTEGER DEFAULT 0,
    b_skl INTEGER DEFAULT 0, b_spd INTEGER DEFAULT 0, b_lck INTEGER DEFAULT 0,
    b_def INTEGER DEFAULT 0, b_res INTEGER DEFAULT 0,
    g_hp INTEGER DEFAULT 0, g_str INTEGER DEFAULT 0, g_mag INTEGER DEFAULT 0,
    g_skl INTEGER DEFAULT 0, g_spd INTEGER DEFAULT 0, g_lck INTEGER DEFAULT 0,
    g_def INTEGER DEFAULT 0, g_res INTEGER DEFAULT 0,
    c_hp INTEGER DEFAULT 60, c_str INTEGER DEFAULT 40, c_mag INTEGER DEFAULT 40,
    c_skl INTEGER DEFAULT 40, c_spd INTEGER DEFAULT 40, c_lck INTEGER DEFAULT 45,
    c_def INTEGER DEFAULT 40, c_res INTEGER DEFAULT 40
);

CREATE TABLE IF NOT EXISTS weapons (
    id          INTEGER PRIMARY KEY,
    name        TEXT NOT NULL UNIQUE,
    wtype       TEXT NOT NULL,      -- sword|lance|axe|bow|tome|stave|dagger|stone|beaststone
    rank        TEXT,               -- E..S
    mt          INTEGER NOT NULL DEFAULT 0,
    hit         INTEGER NOT NULL DEFAULT 0,
    crit        INTEGER NOT NULL DEFAULT 0,
    -- NB: Awakening removed weapon weight entirely. There is no Wt column and
    -- no reaver weapons in FE13; attack speed is simply Speed.
    min_range   INTEGER NOT NULL DEFAULT 1,
    max_range   INTEGER NOT NULL DEFAULT 1,
    uses        INTEGER,
    price       INTEGER,
    is_magic    INTEGER NOT NULL DEFAULT 0,   -- targets Res (incl. Levin Sword)
    is_brave    INTEGER NOT NULL DEFAULT 0,   -- two consecutive attacks
    effective   TEXT,               -- csv tags: mounted,armored,flying,dragon,beast
    stat_mods   TEXT,               -- json e.g. {"str":2,"spd":-1}
    -- 1 for the rows seed.sql ships, 0 for anything entered in the editor.
    -- The seeded set is a starter list, not the game's armoury: Rapier,
    -- Falchion and every staff are missing on purpose rather than guessed at.
    builtin     INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS skills (
    id          INTEGER PRIMARY KEY,
    name        TEXT NOT NULL UNIQUE,
    kind        TEXT NOT NULL,      -- proc|passive|always_on|command
    proc_stat   TEXT,               -- skl|lck
    proc_div    REAL,               -- rate = proc_stat / proc_div
    lunatic_plus INTEGER NOT NULL DEFAULT 0,  -- member of the L+ reroll pool
    notes       TEXT
);

CREATE TABLE IF NOT EXISTS chapters (
    id            INTEGER PRIMARY KEY,
    number        TEXT NOT NULL,    -- 'P','1','2','PARA1','X1' ...
    name          TEXT NOT NULL,
    kind          TEXT NOT NULL DEFAULT 'main', -- main|paralogue|xenologue
    deploy_slots  INTEGER,
    objective     TEXT,
    turn_limit    INTEGER,
    width         INTEGER, height INTEGER
);

-- Interactive map features: villages, chests, doors, breakable walls, and
-- objective tiles. Villages/chests are what make "rush the seize point" and
-- "clear the map" genuinely different routes.
CREATE TABLE IF NOT EXISTS map_objects (
    id            INTEGER PRIMARY KEY,
    chapter_id    INTEGER NOT NULL REFERENCES chapters(id),
    kind          TEXT NOT NULL,   -- village|chest|door|destructible|seize|escape|shop|armory|boss_throne
    x             INTEGER NOT NULL, y INTEGER NOT NULL,
    label         TEXT,
    reward        TEXT,            -- item name or gold amount granted
    turns_until_lost INTEGER,      -- raiders burn the village after N player phases
    requires      TEXT,            -- 'door key' | 'lockpick' | 'thief' | ''
    blocks_movement INTEGER NOT NULL DEFAULT 0
);

-- The brush palette. Seeded from threat.DEFAULT_TERRAIN (builtin = 1), which
-- is a sketch rather than a sourced table -- so user rows added here are not
-- second-class data, they are usually *better* data: a value read off the
-- actual game beats a value I guessed. `map_tiles` still stores its own copy
-- of the numbers at paint time, so editing a terrain type does not silently
-- rewrite maps you have already painted.
CREATE TABLE IF NOT EXISTS terrain_types (
    name        TEXT PRIMARY KEY,
    def_bonus   INTEGER NOT NULL DEFAULT 0,
    avo_bonus   INTEGER NOT NULL DEFAULT 0,
    heal_pct    INTEGER NOT NULL DEFAULT 0,
    hazard_dmg  INTEGER NOT NULL DEFAULT 0,
    move_cost_foot    INTEGER NOT NULL DEFAULT 1,
    move_cost_mounted INTEGER NOT NULL DEFAULT 1,
    move_cost_armored INTEGER NOT NULL DEFAULT 1,
    builtin     INTEGER NOT NULL DEFAULT 0,
    sort_order  INTEGER NOT NULL DEFAULT 100,
    -- Appearance is data, not CSS. The grid emits a generated stylesheet from
    -- these two columns, so a terrain you invent is drawn the same way a
    -- builtin is. colour is #rrggbb; pattern is solid|striped|hatched.
    color       TEXT,
    pattern     TEXT NOT NULL DEFAULT 'solid'
);

-- =========================================================
-- THE ROSTER AND ITS HISTORY
--
-- One model, four layers, each owning exactly one thing:
--
--   characters      WHO exists in the game.        Reference. Run-independent.
--   runs            WHICH playthrough.             Ruleset, gold, renown.
--   unit_snapshots  WHAT a character looked like   (character, run, level).
--                   at a level, in a run.          The averaging source.
--   chapter_players WHERE they deploy.             Per chapter, with partner.
--   battles         ONE attempt at a chapter.      Live HP and positions.
--
-- The join that makes the whole thing pay off: pick a character and a level,
-- and unit_snapshots answers "what were they, last time I had them here" by
-- averaging your own recorded runs at that level +/- 1. Nobody else's data is
-- needed and none of it is guessed -- it is your run, played back at you.
-- =========================================================
CREATE TABLE IF NOT EXISTS characters (
    name          TEXT PRIMARY KEY,
    class_name    TEXT NOT NULL DEFAULT '',
    join_chapter  TEXT NOT NULL DEFAULT '',
    join_level    INTEGER,
    movement_type TEXT NOT NULL DEFAULT 'foot',
    mov           INTEGER NOT NULL DEFAULT 5,
    notes         TEXT NOT NULL DEFAULT '',
    -- 'user' means you typed it while playing, which is the only provenance
    -- this project will assert without a citation. A sourced import would set
    -- 'sourced' and name where it came from in notes.
    provenance    TEXT NOT NULL DEFAULT 'user',
    sort_order    INTEGER NOT NULL DEFAULT 100
);

CREATE TABLE IF NOT EXISTS unit_snapshots (
    id          INTEGER PRIMARY KEY,
    run_id      INTEGER REFERENCES runs(id) ON DELETE CASCADE,
    character   TEXT NOT NULL,
    chapter_num TEXT NOT NULL DEFAULT '',
    level       INTEGER NOT NULL,
    class_name  TEXT NOT NULL DEFAULT '',
    hp INTEGER, str INTEGER, mag INTEGER, skl INTEGER,
    spd INTEGER, lck INTEGER, def INTEGER, res INTEGER,
    weapon_name TEXT NOT NULL DEFAULT '',
    skills      TEXT NOT NULL DEFAULT '[]',
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_snap_char_level
    ON unit_snapshots(character, level);

-- =========================================================
-- ITEMS, INVENTORY AND THE CONVOY
--
-- `weapons` holds combat statistics. `items` is the catalog of everything a
-- unit can CARRY, which includes weapons (mirrored in automatically) plus
-- vulneraries, staves, keys, seals and stat boosters. Two tables rather than
-- one because a weapon's Mt/Hit/crit are combat data the resolver reads, and
-- an item's uses and heal amount are logistics the resolver never sees.
--
-- The convoy is not a special case: it is an inventory row with an empty
-- owner. That means trading to the convoy and trading to a unit are the same
-- operation with a different destination, which is the point.
-- =========================================================
CREATE TABLE IF NOT EXISTS items (
    name        TEXT PRIMARY KEY,
    kind        TEXT NOT NULL DEFAULT 'other',
                -- weapon|consumable|staff|key|seal|booster|other
    uses        INTEGER,            -- NULL means unlimited
    heal        INTEGER NOT NULL DEFAULT 0,
    price       INTEGER,
    notes       TEXT NOT NULL DEFAULT '',
    builtin     INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS inventories (
    id          INTEGER PRIMARY KEY,
    run_id      INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    owner       TEXT NOT NULL DEFAULT '',   -- character name; '' is the convoy
    item_name   TEXT NOT NULL,
    uses_left   INTEGER,
    equipped    INTEGER NOT NULL DEFAULT 0,
    slot        INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_inventory_owner
    ON inventories(run_id, owner);

-- =========================================================
-- PLAYING A CHAPTER
-- A chapter is a *setup*, authored once in the map editor. A battle is one
-- attempt at it, and it is where game state lives: current HP, who has moved,
-- what turn it is. Soft-resetting is starting a new battle, which is why
-- history keys on the position rather than on the battle row.
-- =========================================================
CREATE TABLE IF NOT EXISTS battles (
    id          INTEGER PRIMARY KEY,
    chapter_id  INTEGER NOT NULL REFERENCES chapters(id),
    run_id      INTEGER REFERENCES runs(id),
    label       TEXT NOT NULL DEFAULT 'attempt',
    turn        INTEGER NOT NULL DEFAULT 1,
    phase       TEXT NOT NULL DEFAULT 'player',   -- player|enemy
    status      TEXT NOT NULL DEFAULT 'active',   -- active|cleared|lost
    seed        INTEGER NOT NULL DEFAULT 1,
    -- A staged, uncommitted move. Fire Emblem lets you walk a unit to a tile,
    -- look at what it could do from there, and back out -- the turn is only
    -- spent when you pick an action. Storing the destination rather than
    -- applying it is what makes that possible, and it keeps the log free of
    -- the dozen tiles you considered and rejected.
    pending_unit TEXT NOT NULL DEFAULT '',
    pending_x   INTEGER,
    pending_y   INTEGER,
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS battle_units (
    id          INTEGER PRIMARY KEY,
    battle_id   INTEGER NOT NULL REFERENCES battles(id),
    side        TEXT NOT NULL,                    -- player|enemy
    source_id   INTEGER,                          -- chapter_players / enemies row
    name        TEXT NOT NULL,
    x           INTEGER NOT NULL, y INTEGER NOT NULL,
    cur_hp      INTEGER NOT NULL,
    moved       INTEGER NOT NULL DEFAULT 0,
    alive       INTEGER NOT NULL DEFAULT 1,
    -- Pair Up formed DURING the battle, as opposed to chapter_players.partner
    -- which is how they deployed. `riding` is distinct from dead: a carried
    -- unit is off the board but perfectly well.
    partner     TEXT NOT NULL DEFAULT '',
    support_lv  TEXT NOT NULL DEFAULT 'none',
    riding      INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_battle_units ON battle_units(battle_id);

-- The state at the START of a player phase, taken every turn. Rewinding a
-- turn is the single most useful thing a planner can do -- you take the turn,
-- watch the enemy phase, and want the turn back. Distinct from restarting the
-- battle, which throws away every turn.
CREATE TABLE IF NOT EXISTS battle_snapshots (
    id            INTEGER PRIMARY KEY,
    battle_id     INTEGER NOT NULL REFERENCES battles(id),
    turn          INTEGER NOT NULL,
    units         TEXT NOT NULL,     -- json of battle_units at that moment
    log_watermark INTEGER NOT NULL DEFAULT 0,
    created_at    TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_battle_snapshots
    ON battle_snapshots(battle_id, turn);

CREATE TABLE IF NOT EXISTS battle_log (
    id          INTEGER PRIMARY KEY,
    battle_id   INTEGER NOT NULL REFERENCES battles(id),
    turn        INTEGER NOT NULL,
    phase       TEXT NOT NULL,
    actor       TEXT NOT NULL DEFAULT '',
    verb        TEXT NOT NULL,
    detail      TEXT NOT NULL DEFAULT '',
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_battle_log ON battle_log(battle_id, id);

-- Undo stack for the map editor. One row per mutating edit, holding the state
-- as it was BEFORE that edit, so restoring the newest row undoes the last
-- thing you did. Whole-map snapshots rather than inverse operations: a
-- snapshot cannot be subtly wrong the way a hand-written inverse can, and at
-- these map sizes the storage is not worth the bug surface. Trimmed to
-- db.UNDO_DEPTH per chapter.
CREATE TABLE IF NOT EXISTS map_snapshots (
    id          INTEGER PRIMARY KEY,
    chapter_id  INTEGER NOT NULL REFERENCES chapters(id),
    created_at  TEXT NOT NULL DEFAULT (datetime('now')),
    label       TEXT NOT NULL DEFAULT 'edit',
    tiles       TEXT NOT NULL,
    objects     TEXT NOT NULL,
    enemies     TEXT NOT NULL,
    players     TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_snapshots_chapter
    ON map_snapshots(chapter_id, id DESC);

CREATE TABLE IF NOT EXISTS map_tiles (
    chapter_id  INTEGER NOT NULL REFERENCES chapters(id),
    x           INTEGER NOT NULL, y INTEGER NOT NULL,
    terrain     TEXT NOT NULL DEFAULT 'plain',
    def_bonus   INTEGER NOT NULL DEFAULT 0,
    avo_bonus   INTEGER NOT NULL DEFAULT 0,
    heal_pct    INTEGER NOT NULL DEFAULT 0,
    hazard_dmg  INTEGER NOT NULL DEFAULT 0,
    -- Move cost is per movement class, since horses and armour cannot climb.
    move_cost_foot    INTEGER NOT NULL DEFAULT 1,
    move_cost_mounted INTEGER NOT NULL DEFAULT 1,
    move_cost_armored INTEGER NOT NULL DEFAULT 1,
    impassable  INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (chapter_id, x, y)
);

-- Enemy roster as shipped by the game (difficulty-scoped).
CREATE TABLE IF NOT EXISTS enemies (
    id          INTEGER PRIMARY KEY,
    chapter_id  INTEGER NOT NULL REFERENCES chapters(id),
    difficulty  TEXT NOT NULL DEFAULT 'lunatic+',
    label       TEXT,               -- 'Myrm A', 'Boss'
    -- class_id links the reference table when known; class_name lets the
    -- level editor record a class before anyone has entered its row.
    class_id    INTEGER REFERENCES classes(id),
    class_name  TEXT NOT NULL DEFAULT '',
    level       INTEGER NOT NULL,
    hp INTEGER, str INTEGER, mag INTEGER, skl INTEGER,
    spd INTEGER, lck INTEGER, def INTEGER, res INTEGER,
    weapon_id   INTEGER REFERENCES weapons(id),
    inventory   TEXT,               -- json list of weapon ids
    x INTEGER, y INTEGER,
    spawn_turn  INTEGER NOT NULL DEFAULT 0,
    mov         INTEGER NOT NULL DEFAULT 5,
    movement_type TEXT NOT NULL DEFAULT 'foot',
    ai          TEXT NOT NULL DEFAULT 'aggressive', -- aggressive|stationary|guard|charge_on_trigger
    aggro_range INTEGER,
    is_boss     INTEGER NOT NULL DEFAULT 0,
    pair_with   INTEGER REFERENCES enemies(id),
    fixed_skills TEXT,               -- json: class skills the enemy always has
    skills      TEXT                 -- json: this map load's Lunatic+ draw
);

CREATE TABLE IF NOT EXISTS shop_items (
    id          INTEGER PRIMARY KEY,
    chapter_id  INTEGER REFERENCES chapters(id),
    shop_kind   TEXT NOT NULL,      -- armory|vendor|merchant|anna|dlc
    weapon_id   INTEGER REFERENCES weapons(id),
    item_name   TEXT,               -- for non-weapon items
    price       INTEGER NOT NULL,
    stock       INTEGER,            -- NULL = unlimited
    unlock_order INTEGER            -- position in the progressive unlock list
);

CREATE TABLE IF NOT EXISTS renown_rewards (
    threshold   INTEGER PRIMARY KEY,
    item_name   TEXT NOT NULL,
    quantity    INTEGER NOT NULL DEFAULT 1,
    notes       TEXT
);

-- =========================================================
-- RUN STATE
-- =========================================================
-- The ruleset lives here, not on `chapters`: difficulty is a property of a
-- playthrough. difficulty is one of normal|hard|lunatic|lunatic+ and decides
-- whether enemies draw Lunatic+ skills at all; mode is classic|casual.
-- dlc_owned changes what is available (classes, items, grinding maps), not how
-- an engagement resolves -- it is an input to the routing layer.
CREATE TABLE IF NOT EXISTS runs (
    id          INTEGER PRIMARY KEY,
    name        TEXT NOT NULL,
    difficulty  TEXT NOT NULL DEFAULT 'lunatic+',
    mode        TEXT NOT NULL DEFAULT 'classic',
    dlc_owned   INTEGER NOT NULL DEFAULT 0,
    -- Exactly one run is active; the header switches it. Snapshots are still
    -- averaged ACROSS runs, because a character at level 12 in your second
    -- attempt is evidence about level 12 in your third.
    active      INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT NOT NULL DEFAULT (datetime('now')),
    gold        INTEGER NOT NULL DEFAULT 0,
    renown      INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS run_units (
    id          INTEGER PRIMARY KEY,
    run_id      INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    name        TEXT NOT NULL,
    class_id    INTEGER NOT NULL REFERENCES classes(id),
    level       INTEGER NOT NULL DEFAULT 1,
    exp         INTEGER NOT NULL DEFAULT 0,
    internal_level INTEGER NOT NULL DEFAULT 0,   -- for EXP formula after promotion
    hp INTEGER, str INTEGER, mag INTEGER, skl INTEGER,
    spd INTEGER, lck INTEGER, def INTEGER, res INTEGER,
    cur_hp      INTEGER,
    -- PERSONAL growths (class growths added at runtime)
    p_hp INTEGER DEFAULT 0, p_str INTEGER DEFAULT 0, p_mag INTEGER DEFAULT 0,
    p_skl INTEGER DEFAULT 0, p_spd INTEGER DEFAULT 0, p_lck INTEGER DEFAULT 0,
    p_def INTEGER DEFAULT 0, p_res INTEGER DEFAULT 0,
    skills        TEXT,         -- json list of equipped skill names
    weapon_ranks  TEXT,         -- json {"sword":"B","tome":"C"}
    inventory     TEXT,         -- json list of weapon ids
    equipped    INTEGER REFERENCES weapons(id),
    status      TEXT NOT NULL DEFAULT 'alive',  -- alive|dead|benched|unrecruited
    died_chapter INTEGER,
    UNIQUE (run_id, name)
);

CREATE TABLE IF NOT EXISTS supports (
    run_id      INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    unit_a      INTEGER NOT NULL REFERENCES run_units(id),
    unit_b      INTEGER NOT NULL REFERENCES run_units(id),
    rank        TEXT NOT NULL DEFAULT 'none',   -- none|C|B|A|S
    points      INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (run_id, unit_a, unit_b)
);

-- The L+ skill reroll: enemies draw from the pool on map load / soft reset.
CREATE TABLE IF NOT EXISTS enemy_skill_rolls (
    run_id      INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    chapter_id  INTEGER NOT NULL REFERENCES chapters(id),
    -- Every enemy and boss draws TWO skills from the pool on map load.
    reroll_id   INTEGER NOT NULL DEFAULT 0,     -- bump on soft reset
    enemy_id    INTEGER NOT NULL REFERENCES enemies(id),
    skill_name  TEXT NOT NULL,
    PRIMARY KEY (run_id, chapter_id, reroll_id, enemy_id, skill_name)
);

-- Append-only record of what actually happened.
CREATE TABLE IF NOT EXISTS turn_log (
    id          INTEGER PRIMARY KEY,
    run_id      INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    chapter_id  INTEGER NOT NULL REFERENCES chapters(id),
    reroll_id   INTEGER NOT NULL DEFAULT 0,
    turn        INTEGER NOT NULL,
    phase       TEXT NOT NULL,      -- player|enemy|other
    seq         INTEGER NOT NULL,
    actor_kind  TEXT NOT NULL,      -- unit|enemy
    actor_id    INTEGER,
    action      TEXT NOT NULL,      -- json {type:move/attack/stave/pair/wait,...}
    predicted   TEXT,               -- json: sim forecast at decision time
    observed    TEXT,               -- json: what really happened (for calibration)
    UNIQUE (run_id, chapter_id, reroll_id, turn, phase, seq)
);

CREATE TABLE IF NOT EXISTS level_ups (
    id          INTEGER PRIMARY KEY,
    run_id      INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    unit_id     INTEGER NOT NULL REFERENCES run_units(id),
    turn_log_id INTEGER REFERENCES turn_log(id),
    from_level  INTEGER NOT NULL,
    gains       TEXT NOT NULL       -- json {"str":1,"spd":1}
);

CREATE TABLE IF NOT EXISTS gold_ledger (
    id          INTEGER PRIMARY KEY,
    run_id      INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    chapter_id  INTEGER REFERENCES chapters(id),
    delta       INTEGER NOT NULL,
    reason      TEXT
);

-- Player units placed in the level editor (scratch, distinct from run_units).
CREATE TABLE IF NOT EXISTS chapter_players (
    id          INTEGER PRIMARY KEY,
    chapter_id  INTEGER NOT NULL REFERENCES chapters(id) ON DELETE CASCADE,
    name        TEXT NOT NULL,
    class_name  TEXT NOT NULL DEFAULT '',
    level       INTEGER NOT NULL DEFAULT 1,
    hp INTEGER, str INTEGER, mag INTEGER, skl INTEGER,
    spd INTEGER, lck INTEGER, def INTEGER, res INTEGER,
    weapon_name TEXT,
    mov         INTEGER NOT NULL DEFAULT 5,
    movement_type TEXT NOT NULL DEFAULT 'foot',
    partner     TEXT NOT NULL DEFAULT '',
    support_level TEXT NOT NULL DEFAULT 'none',
    skills      TEXT,
    x INTEGER, y INTEGER
);

-- =========================================================
-- POSITION STORE
-- Your own reset history is the dataset. A position is keyed twice: exactly,
-- and bucketed (HP folded into fractions of max) so that tactically identical
-- positions share statistics instead of each holding a single sample.
-- =========================================================
CREATE TABLE IF NOT EXISTS positions (
    exact_hash  TEXT PRIMARY KEY,
    bucket_hash TEXT NOT NULL,
    chapter     TEXT NOT NULL,
    turn        INTEGER NOT NULL,
    phase       TEXT NOT NULL,
    blob        TEXT NOT NULL,      -- full json, for replay and diffing
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS position_outcomes (
    id             INTEGER PRIMARY KEY,
    exact_hash     TEXT NOT NULL,
    bucket_hash    TEXT NOT NULL,
    outcome        TEXT NOT NULL,   -- cleared | unit_lost | reset | abandoned
    turns_to_clear INTEGER,
    unit_lost      TEXT,
    note           TEXT,
    recorded_at    TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_positions_bucket ON positions(bucket_hash);
CREATE INDEX IF NOT EXISTS idx_positions_chapter ON positions(chapter, turn);
CREATE INDEX IF NOT EXISTS idx_outcomes_bucket ON position_outcomes(bucket_hash);
CREATE INDEX IF NOT EXISTS idx_map_objects ON map_objects(chapter_id, kind);
CREATE INDEX IF NOT EXISTS idx_enemies_chapter ON enemies(chapter_id, difficulty);
CREATE INDEX IF NOT EXISTS idx_turnlog_run ON turn_log(run_id, chapter_id, turn);
