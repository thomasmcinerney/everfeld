# Everfeld

Everfeld is a standalone headless Python and SQLite server engine for an offline
high-rate (`255/120`, `100x` experience, `20x` drops) 2D MMORPG populated by a
simulated private-server community. Every resident—simulated or human—acts through
the same tick-based map server, and simulated players are held to a strict realism
model: no off-screen awareness, no hidden monster HP reads, no global market
summaries in pricing, and human-shaped reaction timing, click scatter, schedules,
and habits.

## Capabilities

- **High-rate `255/120` mechanics (`everfeld/stats.py`, `everfeld/items.py`)**:
  - Exact nonlinear stat step costs (`7,141` normal / `7,193` ascended points at
    base level `255`; raising a single stat to `255` costs `3,608`, leaving two
    maxed stats deliberately out of reach).
  - Measured build breakpoints: instant variable cast at `150` total DEX, `196`
    attack speed cap, uneven status immunity stops (`100` VIT for stun/poison/silence/bleed,
    `100` INT for sleep, `255` LUK for curse, `VIT+INT >= 200` pairs for blind, and
    slotted `Frostward Card` for freeze).
  - Element × weapon-size damage matrices, slotted cards, and risky `+1..+10`
    refining above `+4`.
- **People, not bots (`everfeld/person.py`, `everfeld/knowledge.py`, `everfeld/hands.py`)**:
  - Occupation-driven weekly availability, time zones, network latency profiles,
    16 continuous traits, mood/tilt, and per-class PvE/PvP skill curves that grow
    against real resistance and decay with absence.
  - Decentralized street pricing (`ask_price`) across five temperaments (`undercut`,
    `round`, `stubborn`, `panic`, `joke`) driven purely by personal `PriceBelief`
    and stalls physically seen on Haven's Vending Street.
  - Human input model with right-skewed reaction delays (`>= 180ms` + ping),
    attention states (`focused`, `relaxed`, `distracted`, `away`), click scatter,
    corpse over-swings, and QWERTY-adjacency chat typos.
- **2D map world & SQLite telemetry (`everfeld/world.py`, `everfeld/activities.py`, `everfeld/store.py`)**:
  - Five connected maps (`haven` `72x44` town with Vending Street and named service
    NPCs, `sunmeadow`, `cinder_cavern`, `abyssal_keep`, and `pvp_arena`) with
    Bresenham wall occlusion, bounded BFS pathfinding, loot-ownership timers, MVP
    boss respawns, and 24/7 autotrade merchant stalls.
- **Automated Realism & Anti-Tell Gate (`everfeld/gate.py`)**:
  - Enforces population census checks (`X01`, `B01`–`B08`) alongside anti-bot-tell
    and conservation checks (`T01`–`T06`).

## Requirements

- Python 3.9 or newer (standard library and `sqlite3` only; compatible with `pytest`
  and `python3 -m unittest`).

## Quick start

Run the automated test suite:

```sh
python3 -m unittest discover -s tests -v
```

Run the full population and anti-bot-tell QA gate:

```sh
python3 -m everfeld gate --people 60 --ticks 180 --seed 42
```

Simulate a session window and inspect batch summary, autotrade stalls, or individual
residents:

```sh
python3 -m everfeld sim --people 60 --ticks 180 --seed 42
python3 -m everfeld vending --people 60 --ticks 120 --seed 42
python3 -m everfeld person 0 --seed 42
python3 -m everfeld breakpoints
```

## Current limitations

- No interactive terminal UI, live map visualizer, or resident CLI client is
  implemented yet; all inspection is currently batch CLI/JSON output.
- Personal-space discomfort (`elbowroom`) around town arrival pads, service NPCs,
  and filled Vending Street lanes uses basic random spacing rather than a unified
  discomfort formula.
- `pvp_arena` is wired as a `noteleport` room off Haven, but PvP combat styles,
  lounger/sitter manners, chase-reach timeouts, and revenge hunts are not yet
  implemented.
- Guild charters, Castle Siege battles, party matchmaking, multi-client support
  pairs, and dynamic gear-refining progression are not yet implemented.

## Project layout

```text
everfeld/
├── LICENSE
├── README.md
├── pyproject.toml
├── everfeld/
│   ├── __init__.py
│   ├── __main__.py
│   ├── activities.py    # Moment-to-moment Hunt, Restock, Vend, Browse, and TownLife loops
│   ├── cli.py           # Batch CLI entry points (sim, gate, vending, person, breakpoints)
│   ├── gate.py          # RealismGate (X01, B01-B08 census + T01-T06 anti-tell checks)
│   ├── hands.py         # Skewed reaction timing, click scatter, corpse swings, QWERTY typos
│   ├── items.py         # Equipment, consumables, monster cards, worth floor, and Inventory
│   ├── knowledge.py     # Subjective KnowledgeStore, PriceBelief, and 5-temperament ask_price
│   ├── person.py        # Occupations, schedules, ping, traits, skill curves, and characters
│   ├── sim.py           # WorldSimulation tick loop, schedules, and zeny conservation ledger
│   ├── stats.py         # 255/120 stat budgets, 196 ASPD, 150 DEX cast, immunity breakpoints
│   ├── store.py         # SQLite persistence for population, presence censuses, and logs
│   └── world.py         # 2D maps, portals, NPCs, Bresenham occlusion, spawns, and ScreenSnapshot
└── tests/
    ├── test_gate_and_cli.py
    ├── test_hands_and_tells.py
    ├── test_pricing_and_knowledge.py
    ├── test_stats_and_breakpoints.py
    └── test_world_and_combat.py
```

## License

MIT. See [LICENSE](LICENSE).
