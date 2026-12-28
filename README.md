# Skyblock Agent

A lightweight, **Python stdlib-only** CLI toolkit for Hypixel SkyBlock progression tracking, combining the **Official Hypixel API v2** with a **read-only local Minecraft log watcher**, an **idempotent SQLite WAL event ledger**, and **local mod snapshot readers**.

## Features

- **Zero external dependencies:** Pure Python 3.13 standard library (no `pip install`).
- **Official Hypixel API v2 only:** Strict API-key sync with fail-fast errors (no third-party profile mirrors).
- **2-tier low-token output:** Writes a compact summary (`profile/state.md`) plus a full local detail cache (`tools/.cache/profile_detail.json`) queried on demand by `sb_inspect.py`.
- **Read-only local telemetry:** Never writes to or locks your Minecraft instance directory.
  - Parses `logs/latest.log` and `logs/*.log.gz` with per-mechanic reset windows (**ET midnight** for HOTM Commissions & Fetchur, **24h rolling** charge/cooldown for Experiments & Puzzler, and **UTC** for Starlyn/ledger buckets), Chat Patches repeat suffixes `(N)`, and per-profile isolation.
  - Reads local mod JSON snapshots (SkyHanni, SkyBlockAPI `election.json`/`forge.json`/`attribute_data.json`, SkyOcean `chests.json`, MarketGuard `profit_tracker.json`) when present, with independent Croesus `<72h` Dungeon and Kuudra FIFO queues.
- **Off-topic smart tips (`sb_tip.py`):** Combines curated Patch `0.28` SkyBlock tips (`tools/tips_catalog.json` with composite `all`/`any` `done_when` predicates) with live blind-spot detectors (`dyn_*`), cooldown tracking, `done_when` auto-skipping, 60-day stale-tip soft-guarding, and permanent dismissals in `data/ledger.db`.
- **Background watcher:** Silent Windows background tailing (`pythonw.exe`) with PID lock, graceful stop, log rotation detection, and UTF-8 boundary safety.
- **Grounded lookups:** `sb_lookup.py` queries Official Hypixel public APIs (Bazaar, Live AH including Pet level buckets, Items, Election), local read-only NEU/Skyblocker item repos before remote fetches, Patch `0.28` Pet lookup overrides/wiki fallbacks, and 3-day cached rendered `hypixelskyblock.minecraft.wiki` sections (`--full` + `Linked pages`) & patch `History`, plus 13-anchor `audit-freshness` checks against canonical Patch `0.28` constants (`tools/sb_constants.py`).

## Quick Start

1. **Copy the example config** to `profile/config.json` and fill in your IGN, UUID, profile name, and (optional) Minecraft instance folder:
   ```powershell
   Copy-Item profile/config.example.json profile/config.json
   ```
2. **Set your Hypixel API key** (stored locally in `.env`, git-ignored):
   ```powershell
   python tools/sb_sync.py --set-key YOUR_HYPIXEL_API_KEY
   ```
3. **Sync your profile:**
   ```powershell
   python tools/sb_sync.py
   ```
   Or run local log backfill & mod snapshot summary offline (no API key required):
   ```powershell
   python tools/sb_sync.py --local-only
   ```

## CLI Reference

### Inspect Profile & Local Telemetry (`tools/sb_inspect.py`)
```powershell
python tools/sb_inspect.py <section> [--filter <keyword>] [--days N] [--exclude-topic <topics>] [--no-tip]
```
- **API-backed sections:** `hotm` (includes Forge slots), `hotf`, `gear` (with separated `Wardrobe` and `Equipment Wardrobe`), `accessories`, `museum`, `chests`, `garden` (reports `Brass` currency alongside legacy `copper` key and separated `Greenhouse` / `Composter`), `rift` (Secured Timecharms, Montezuma Cats, Zone Progress, and Rift Inventory/Armor/Equipment/Enderchest — automatically merges non-transferrable Rift accessories from Skyblocker `collected_accessories.json` and future API `rift.accessories` into `Rift Inventory`), `crimson`, `minions`, `collections`, `pets`
- **Offline-live sections (no API key needed):**
  - `briefing [--exclude-topic <topics>] [--no-tip]` — Compact session check-in: incremental log backfill, today's ET/UTC/24h dailies & reset countdowns, active Mayor/Minister (`election.json`), Cookie/GodPot timers, offline Forge slots, Croesus `<72h` unopened Dungeon & Kuudra chests, MarketGuard pending orders/profit, and 1 off-topic tip (omitted with `--no-tip`)
  - `dailies` — Backfills logs and prints today's daily checklist (ET midnight HOTM Commissions & Fetchur, 24h rolling Experiments & Puzzler, UTC HOTF Starlyn / Miria's Contests & Rift Infusions)
  - `history --days 7` — Multi-day UTC table plus snapshot velocity and HOTM ETA
  - `local` — Watcher status, SkyHanni computed stats, placed minions, 7 Kings, Bazaar orders, Crystal Nucleus, Personal Compactor filters, Cookie/GodPot timers, offline SkyBlockAPI Forge slots, Croesus unopened Dungeon & Kuudra chests (`<72h` in separate queues), and MarketGuard pending orders/profit
  - `island-chests --filter minion` — Searches Private Island chests recorded by SkyOcean (empty slots automatically filtered)

### Background Log Watcher (`tools/sb_watch.py`)
```powershell
python tools/sb_watch.py status          # Check PID, heartbeat, and today's UTC counts
python tools/sb_watch.py run             # Run watcher in the foreground
python tools/sb_watch.py stop            # Stop running watcher gracefully
python tools/sb_watch.py install-task    # Register Windows Task Scheduler logon task (Admin)
python tools/sb_watch.py uninstall-task  # Remove the scheduled task (Admin)
```

To run silently in the background for the current session without Administrator privileges:
```powershell
Start-Process pythonw -ArgumentList "tools/sb_watch.py","run" -WindowStyle Hidden
```

### Live Game Lookups (`tools/sb_lookup.py`)
```powershell
python tools/sb_lookup.py mayor
python tools/sb_lookup.py bazaar <query>
python tools/sb_lookup.py ah <item_id> [--refresh]
python tools/sb_lookup.py item <query>
python tools/sb_lookup.py pet <name> [--rarity LEGENDARY] [--level 100] [--price] [--refresh]
python tools/sb_lookup.py wiki <query> [--section "<name>"] [--full] [--include-dialogue] [--chars N] [--refresh]
python tools/sb_lookup.py rift-guide [--zone <zone>] [--query <text>] [--refresh]
python tools/sb_lookup.py history <query> [--limit 8]
python tools/sb_lookup.py audit-freshness [--offline] [--refresh] [--stale-days 60]
```
- `item` / `pet` check local read-only `skyhanni/neurepo` and Skyblocker item repos before hitting remote NEU GitHub raw files; `pet` also resolves aliases (`Iron Golem` -> `GOLEM`), falls back to the Official Wiki when `petnums.json` omits a pet (e.g., `Gold Golem`), and applies verified Patch `0.28` overrides (`Baby Yeti`, `Copper Golem`).
- `wiki` caches rendered wiki pages for 3 days in `tools/.cache/wiki/` (`--refresh` bypasses cache); `--full` reads all content sections (skipping boilerplate and `Dialogue` unless `--include-dialogue`, default `6000` chars) and lists in-body `Linked pages` for follow-up inspection.
- `rift-guide` lists NEU Rift Guide objectives across the 9 Rift zones with optional `--zone` and `--query` filters.
- `audit-freshness` verifies **13 canonical Patch `0.28` wiki anchors** in `tools/sb_constants.py` against Official Wiki pages (`--offline` skips network calls; `--refresh` bypasses the 3-day wiki cache) and flags curated tips in `tools/tips_catalog.json` older than `--stale-days` (default `60`).

### Optimizers (`tools/sb_opt.py`)
```powershell
python tools/sb_opt.py missing-mp [--top 15] [--buy-mode instant|order] [--budget 10M] [--include-soulbound] [--include-locked] [--include-unavailable] [--refresh]
python tools/sb_opt.py donatable-museum [--max-value 2M] [--show-partial] [--include-equipped] [--refresh]
python tools/sb_opt.py cheapest-minions [--top 15] [--buy-mode instant|order] [--refresh]
python tools/sb_opt.py forge-profit [--top 15] [--buy-mode instant|order] [--sell-mode offer|instant] [--min-profit 0] [--max-hours 0] [--all-tiers] [--min-listings 1] [--refresh]
python tools/sb_opt.py rift-checklist [--area <name>] [--guides] [--show-found] [--refresh]
python tools/sb_opt.py rift-mark <done|clear> <id...> [--kind auto|guide|soul] [--refresh]
python tools/sb_opt.py cheapest-attributes [--top 15] [--budget 10M] [--alignment Combat|Forest|Water] [--buy-mode instant|order] [--include-locked] [--refresh]
```
- `missing-mp` includes **Abicase contact-aware MP** (`+1` MP per 2 Abiphone Contacts, up to `+42` contact bonus / `50` total MP) and filters out legacy admin-only accessories (`ARGOFAY_TRINKET`).
- `cheapest-minions` excludes legacy generators (`FISHING_GENERATOR`) and parses **`npc_shop` Tier XII minion recipes** (including the Patch `0.28` `COPPER_GENERATOR_12` fallback).
- `forge-profit` enforces Patch `0.28` Forge HOTM overrides (`FORGE_HOTM_OVERRIDES`).
- `rift-checklist` surfaces Secured Timecharms, deterministic `[x]`/`[~]`/`[ ]`/`[?]` NEU Rift Guide (`/riftguide`) evaluation (including the expanded Patch `0.28` guide tasks), Rift accessory predecessor deduplication, and missing Enigma Souls with normalized `--area` zone filtering, `--guides` live-cached Official Wiki 52 Enigma Soul obtain guides, `Unresolved API souls` delta reporting, and copy-ready SkyHanni `/shnav` navigation blocks.
- `rift-mark` records or clears persistent SQLite overrides in `data/ledger.db` for `[?]` `/riftguide` tasks or pre-mod Enigma Souls (automatically superseded once API or mod data proves completion).
- **Live pricing & local recipe cache (`tools/sb_prices.py`):** Uses Official Hypixel Bazaar (15-min TTL) + Official Live AH BIN scanner (5-min TTL, including per-level-bucket Pet BINs) with CoflNet historical reference fallback, and reads NEU / SkyHanni / Skyblocker mod repos strictly read-only.
- **Offline graceful degradation:** `rift-checklist`, `rift-mark`, and `cheapest-attributes` work from local Skyblocker / SkyBlockAPI / Bazaar caches and SQLite overrides even before `profile_detail.json` is synced; the other four subcommands require a synced `profile_detail.json` (`python tools/sb_sync.py`).

### Off-Topic Smart Tips (`tools/sb_tip.py`)
```powershell
python tools/sb_tip.py [--exclude-topic <topics>] [--topic <topic>] [--cooldown-days 21] [--count 1] [--dry-run]
python tools/sb_tip.py dismiss <tip_id>
python tools/sb_tip.py list [--include-dismissed]
python tools/sb_tip.py reset [--all]
```
- **60-day stale-tip soft-guard:** Curated tips in `tools/tips_catalog.json` older than 60 days since `verified` (or missing a valid `verified` date) are deprioritized behind fresh/dynamic tips and suffixed with `[cần kiểm chứng ...]` when emitted.

### Session Delta Notes (`tools/sb_delta.py`)
```powershell
python tools/sb_delta.py add "<progress note>"
```

## Project Layout

```text
skyblock-agent/
├── profile/
│   └── config.example.json   # Copy to profile/config.json (kept local)
├── tools/
│   ├── mc_local.py           # Read-only log parser & mod JSON readers
│   ├── nbt_parser.py         # Pure-Python NBT/GZip decoder for Hypixel inventories
│   ├── sb_constants.py       # Canonical Patch 0.28 constants, fee formulas, & wiki anchors
│   ├── sb_delta.py           # In-session progress delta helper
│   ├── sb_inspect.py         # Section-based profile & offline-live inspector
│   ├── sb_ledger.py          # SQLite WAL event ledger & velocity snapshots
│   ├── sb_lookup.py          # Live Mayor/Bazaar/AH/Item/Pet/Wiki/History lookup CLI
│   ├── sb_opt.py             # Progression optimizers (MP, Museum, Minions, Forge, Rift, Attributes)
│   ├── sb_prices.py          # TTL-cached Bazaar, Official Live AH (items & pets), & NEU loaders
│   ├── sb_rift_state.py      # Rift accessories, /riftguide evaluator, & Wiki Enigma soul guides
│   ├── sb_sync.py            # Official Hypixel API v2 sync + Forge parser
│   ├── sb_tip.py             # Off-topic smart tip engine (2026 catalog + live blind-spots)
│   ├── sb_watch.py           # Background log watcher & Task Scheduler CLI
│   ├── tips_catalog.json     # Curated 2026 SkyBlock tips with done_when predicates
│   ├── test_constants.py     # Unit tests for Patch 0.28 constants, fee formulas, and wiki anchors
│   ├── test_local.py         # Unit tests for ledger, parser, watcher, offline views
│   ├── test_lookup.py        # Unit tests for pet lookup, rendered wiki HTML, and patch history
│   ├── test_opt.py           # Unit tests for optimizers
│   ├── test_prices.py        # Unit tests for Live AH (items & pets), NBT, and crafting catalog
│   ├── test_rift_state.py    # Unit tests for Rift accessories, /riftguide evaluator, Enigma guides, & rift-mark
│   ├── test_sync.py          # Unit tests for NBT, Forge, API sync, state rendering
│   └── test_tip.py           # Unit tests for tip catalog, dynamic tips, cooldown, and CLI
├── .gitignore
└── README.md
```

## Running Tests

```powershell
python tools/test_constants.py
python tools/test_sync.py
python tools/test_local.py
python tools/test_prices.py
python tools/test_opt.py
python tools/test_lookup.py
python tools/test_tip.py
python tools/test_rift_state.py
```

## License

Personal project — use at your own discretion.
