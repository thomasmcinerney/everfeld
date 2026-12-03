# Everfeld

**Everfeld** is a deterministic, pure-Python 2D fantasy RPG world simulation and autonomous resident community engine. It models an interconnected shard of zones, instanced dungeons, tactical combat, tradeskills, faction quests, guilds, conservation-checked gold economics, and human-like simulated players whose perception is strictly bounded by line-of-sight `ScreenSnapshot` viewports and sensorimotor reaction latencies.

Zero external runtime dependencies are required beyond the Python standard library (`>= 3.9`, `sqlite3`, `unittest`).

---

## Architecture Overview

| Module | Responsibility |
| :--- | :--- |
| `everfeld/stats.py` | Character attributes (`strength`, `agility`, `vitality`, `intellect`, `dexterity`, `spirit`), level `1..100` & mastery `1..50` curves, elemental matrix, status resistances, and build archetypes |
| `everfeld/skills.py` | Class abilities across `recruit`, `warrior`, `mage`, `ranger`, `cleric`, `rogue`, and `artisan`, resource costs, cooldowns, combo windows, active auras, and circular/line/cone AoE footprints |
| `everfeld/items.py` | Equipment, consumables, materials, trophies, rune socketing, durability wear & repair, and blacksmith forge tempering (`+0` to `+10`) |
| `everfeld/crafting.py` | Gathering professions (`mining`, `herbalism`) and station crafting (`blacksmithing`, `alchemy`, `runecraft`, `cooking`), quality rolls (`standard`, `fine`, `masterwork`), and equipment salvage |
| `everfeld/world.py` | Eight interconnected 2D tile maps (`haven`, `sunmeadow`, `whisperwood`, `cinder_cavern`, `frostpeak_pass`, `sunken_crypt`, `abyssal_keep`, `training_grounds`), Bresenham line-of-sight, terrain-weighted A* pathfinding, portals, resource nodes, and `ScreenSnapshot` |
| `everfeld/combat.py` | Tick-based combat resolution, accuracy/evasion, glancing & critical hits, threat tables, crowd control diminishing returns, damage-over-time ticking, monster AI leashing/kiting, and party reward sharing |
| `everfeld/quests.py` | Multi-step quest chains, repeatable commissions, faction standings (`haven_guard`, `merchant_league`, `iron_forge`, `wardens_circle`), and reputation merchant/forge discounts |
| `everfeld/dungeons.py` | Seeded procedural dungeon generator (`ember_vault`, `glacial_sanctum`, `sunken_catacombs`, `abyssal_spire`), room-corridor connectivity, floor traps & disarm rolls, lever-locked boss chambers, shrines, chests, and multi-phase boss encounters |
| `everfeld/guilds.py` | Cooperative 5-player parties (`round_robin` / `need_before_greed` loot) and persistent guilds with ranks, treasury & item vault withdrawal limits, supply projects, and daily hall upkeep |
| `everfeld/economy.py` | Conservation-verified `GoldLedger` across all mints & sinks, `TownBank` vaults, atomic two-party `TradeEscrow`, and player-run stalls along Haven's Market Row |
| `everfeld/knowledge.py` | Subjective `PriceBelief` formation, isolated `ask_price(belief, temperament, rng)` pricing across 5 seller temperaments, zone hazard impressions, remembered resource spots, and peer trust |
| `everfeld/hands.py` | Shifted log-normal human reaction latencies (`>= 180ms` floor), Markov attention drift, pointer scatter, post-kill extra swings, WPM chat typing with QWERTY typos, and hard minor chat safety filtering |
| `everfeld/person.py` | Simulated human `Person` profiles, circadian weekday/weekend schedules, network ping regions, 16 personality traits, main/alt `CharacterRecord` rosters, and absence rust |
| `everfeld/activities.py` | Autonomous resident state machines (`hunting`, `gathering`, `crafting_run`, `market_browsing`, `town_upkeep`, `dungeon_delve`, `social_idle`) operating exclusively through `ScreenSnapshot` and `HandController` |
| `everfeld/store.py` | `WorldDatabase` SQLite persistence, WAL telemetry tables, analytical queries, and JSON world checkpoints |
| `everfeld/sim.py` | `WorldSimulation` tick/hour/day loop, circadian logins/logouts, offline Market Row stalls, party matchmaking, and sovereign human-player avatar hooks |
| `everfeld/gate.py` | 16-check automated QA gate verifying safety (`X01`), anti-tells (`T01`–`T06`), behavioral realism (`B01`–`B07`), gold conservation (`E01`), and dungeon connectivity (`D01`) |
| `everfeld/cli.py` | Command-line batch inspection interface (`sim`, `gate`, `market`, `roster`, `zones`, `dungeons`, `mechanics`) |

---

## Quick Start

Run the full unit test suite:

```bash
python3 -m unittest discover -s tests -v
```

Run the 16-check realism, safety, and economy conservation gate:

```bash
python3 -m everfeld gate
```

Run a multi-day world simulation or inspect subsystems:

```bash
python3 -m everfeld sim --seed 42 --pop 48 --days 3
python3 -m everfeld market --seed 42 --hours 24
python3 -m everfeld roster --seed 42 --hours 24 --limit 10
python3 -m everfeld zones
python3 -m everfeld dungeons --difficulty heroic
python3 -m everfeld mechanics --char-class mage --level 60 --mastery 30
```

---

## License

MIT License — Copyright (c) 2026 Thomas McInerney.
