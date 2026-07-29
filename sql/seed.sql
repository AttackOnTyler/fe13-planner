-- Seed data v1. Constants verified against Serenes Forest > Awakening >
-- Miscellaneous > Calculations and > Dual System (credited to the FEA 2ch
-- strategy wiki). provenance='confirmed' means sourced, not guessed.

INSERT OR REPLACE INTO config (key, value, provenance, notes) VALUES
 ('double.spd_threshold',            5.0, 'confirmed',   'Double when (Spd - enemy Spd) >= 5'),
 ('crit.multiplier',                 3.0, 'confirmed',   'Criticals triple damage'),
 ('effective.multiplier',            3.0, 'confirmed',   'Effective weapons triple Might'),
 ('dual_strike.stat_div',            4.0, 'confirmed',   'combined Skill / 4 + support bonus'),
 ('dual_guard.stat_div',             4.0, 'confirmed',   'combined Def or Res / 4 + support bonus'),
 ('dual_strike.plus_skill_bonus',   10.0, 'confirmed',   'Dual Strike+ skill'),
 ('dual_guard.plus_skill_bonus',    10.0, 'confirmed',   'Dual Guard+ skill'),
 ('dual_support.plus_skill_rank_bonus', 4.0, 'confirmed','Dual Support+ adds 4 support rank'),
 ('support.max_rank',               12.0, 'confirmed',   'Support rank caps at 12'),
 ('dual_strike.max_per_fight',       4.0, 'confirmed',   'One roll per normal/Brave attack'),
 ('lunatic.exp_penalty_after',       3.0, 'confirmed',   'Damage EXP drops after 3 hits on one enemy'),
 -- Modelling choices that are ours, not the game''s. These stay provisional.
 ('assume.pavise_gates_on_melee',    1.0, 'provisional', 'Pavise/+ halves melee physical only'),
 ('assume.aegis_gates_on_ranged',    1.0, 'provisional', 'Aegis/+ halves magic or range 2+'),
 ('assume.lplus_skills_per_enemy',   2.0, 'confirmed',   'Each enemy and boss draws two L+ skills'),
 -- Logistics rules. Both are our reading of how Awakening behaves, not a
 -- citation, so they stay provisional until someone checks them in-game.
 ('assume.inventory_slots',          5.0, 'provisional', 'Items a unit can carry'),
 ('assume.convoy_access_anywhere',   1.0, 'provisional', 'Any deployed unit reaches the convoy without standing next to anyone');

INSERT OR REPLACE INTO skills (name, kind, proc_stat, proc_div, lunatic_plus, notes) VALUES
 -- Offensive procs. Only ONE fires per attack; priority order is
 -- Lethality > Aether > Astra > Sol > Luna > Ignis > Vengeance.
 ('Lethality', 'proc', 'skl', 4.0, 0, 'Instant kill'),
 ('Aether',    'proc', 'skl', 2.0, 0, 'Sol then Luna'),
 ('Astra',     'proc', 'skl', 2.0, 0, 'Five strikes at half damage'),
 ('Sol',       'proc', 'skl', 1.0, 0, 'Heals half damage dealt'),
 ('Luna',      'proc', 'skl', 1.0, 0, 'Halves target Def/Res for that strike'),
 ('Ignis',     'proc', 'skl', 2.0, 0, 'Adds half of the unused offensive stat'),
 ('Vengeance', 'proc', 'skl', 2.0, 0, 'Adds half of missing HP'),
 -- Defensive procs, applied AFTER the critical multiplier.
 ('Pavise',    'proc', 'skl', 1.0, 0, 'Halves melee physical damage'),
 ('Aegis',     'proc', 'skl', 1.0, 0, 'Halves magic/ranged damage'),
 ('Miracle',   'proc', 'lck', 1.0, 0, 'NOT IMPLEMENTED v1'),
 -- Dual system skills.
 ('Dual Strike+', 'passive', NULL, NULL, 0, '+10 Dual Strike rate'),
 ('Dual Guard+',  'passive', NULL, NULL, 0, '+10 Dual Guard rate'),
 ('Dual Support+','passive', NULL, NULL, 0, '+4 support rank'),
 -- Lunatic+ pool. Each enemy draws TWO of these; all are always-on.
 ('Hawkeye',   'always_on', NULL, NULL, 1, 'Attacks never miss'),
 ('Luna+',     'always_on', NULL, NULL, 1, 'Always halves target Def/Res'),
 ('Pavise+',   'always_on', NULL, NULL, 1, 'Always halves melee physical damage'),
 ('Aegis+',    'always_on', NULL, NULL, 1, 'Always halves magic/ranged damage'),
 ('Vantage+',  'always_on', NULL, NULL, 1, 'Always strikes first when defending'),
 ('Counter',   'always_on', NULL, NULL, 1, 'Reflects melee damage taken'),
 ('Pass',      'always_on', NULL, NULL, 1, 'Moves through enemies');

INSERT OR REPLACE INTO weapons (name,wtype,rank,mt,hit,crit,min_range,max_range,uses,price,is_magic,is_brave,effective) VALUES
 ('Bronze Sword','sword','E',3,90,0,1,1,50,460,0,0,NULL),
 ('Iron Sword','sword','E',5,90,0,1,1,46,600,0,0,NULL),
 ('Steel Sword','sword','D',8,80,0,1,1,40,800,0,0,NULL),
 ('Killing Edge','sword','C',9,85,25,1,1,30,1300,0,0,NULL),
 ('Levin Sword','sword','C',7,75,0,1,2,30,2500,1,0,NULL),
 ('Armorslayer','sword','D',8,80,0,1,1,20,1300,0,0,'armored'),
 ('Bronze Lance','lance','E',4,80,0,1,1,50,480,0,0,NULL),
 ('Iron Lance','lance','E',7,80,0,1,1,45,720,0,0,NULL),
 ('Javelin','lance','E',5,65,0,1,2,25,700,0,0,NULL),
 ('Steel Lance','lance','D',10,70,0,1,1,35,960,0,0,NULL),
 ('Beast Killer','lance','C',9,75,0,1,1,20,2200,0,0,'mounted'),
 ('Bronze Axe','axe','E',6,75,0,1,1,50,400,0,0,NULL),
 ('Iron Axe','axe','E',9,70,0,1,1,45,600,0,0,NULL),
 ('Hand Axe','axe','E',7,55,0,1,2,25,660,0,0,NULL),
 ('Steel Axe','axe','D',12,60,0,1,1,35,780,0,0,NULL),
 ('Hammer','axe','D',10,65,0,1,1,20,1000,0,0,'armored'),
 ('Bronze Bow','bow','E',4,85,0,2,2,50,400,0,0,'flying'),
 ('Iron Bow','bow','E',6,85,0,2,2,45,540,0,0,'flying'),
 ('Steel Bow','bow','D',9,75,0,2,2,35,700,0,0,'flying'),
 ('Fire','tome','E',5,90,0,1,2,45,600,1,0,NULL),
 ('Thunder','tome','D',8,80,5,1,2,40,800,1,0,NULL),
 ('Elwind','tome','C',9,85,0,1,2,35,1200,1,0,'flying'),
 ('Nosferatu','tome','B',10,70,0,1,2,15,3000,1,0,NULL);

-- seed.sql only ever runs against a brand-new database, so everything present
-- at this point is a shipped row. Anything the weapon editor adds later keeps
-- builtin = 0 and stays deletable. This starter list is NOT the game's
-- armoury -- Rapier, Falchion, every staff and every reverse weapon are
-- absent because their stats are not sourced here, and guessing them is
-- exactly the v0 mistake. Enter what the game shows you.
UPDATE weapons SET builtin = 1;

INSERT OR REPLACE INTO renown_rewards (threshold,item_name,quantity,notes) VALUES
 (50,'Seed of Trust',3,NULL),(100,'Master Seal',1,NULL),(200,'Second Seal',1,NULL),
 (300,'Rescue',1,'Staff'),(500,'Boots',1,NULL),(750,'Energy Drop',1,NULL),
 (1000,'Goddess Icon',1,NULL);
