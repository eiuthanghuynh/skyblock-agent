<div align="center">

<img src="assets/banner.jpg" alt="Skyblock Agent — Unofficial Hypixel SkyBlock Companion &amp; AI Agent Coaching" width="100%" />

<p>
  <strong>An unofficial Hypixel SkyBlock companion &amp; AI agent coaching toolkit — sync your real profile, track daily resets automatically, and find the cheapest upgrades right from your terminal.</strong>
</p>

<p>
  <img src="https://img.shields.io/badge/Status-Unofficial%20Community%20Tool-64748B?style=flat-square" alt="Unofficial Community Tool" />
  <img src="https://img.shields.io/badge/Python-3.11%2B-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python 3.11+" />
  <img src="https://img.shields.io/badge/Dependencies-None%20(stdlib)-10B981?style=flat-square" alt="Zero Dependencies" />
  <img src="https://img.shields.io/badge/Hypixel%20API-Official%20v2-F59E0B?style=flat-square" alt="Official Hypixel API v2" />
  <img src="https://img.shields.io/badge/Minecraft%20Instance-Read--Only-0EA5E9?style=flat-square" alt="Read-Only Minecraft Instance" />
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-22C55E?style=flat-square" alt="MIT License" /></a>
</p>

<p>
  <a href="#quick-start">Quick Start</a> •
  <a href="#what-it-does">What It Does</a> •
  <a href="#using-with-an-ai-agent">AI Agent Skills</a> •
  <a href="#common-commands">Commands</a> •
  <a href="#configuration">Configuration</a> •
  <a href="#project-structure">Project Structure</a>
</p>

</div>

---

## Why Skyblock Agent?

> [!NOTE]
> **Unofficial Project:** Skyblock Agent is an independent, fan-made community tool. It is **not affiliated with, endorsed by, or associated with Hypixel Inc. or Mojang AB**. All Hypixel & SkyBlock trademarks belong to their respective owners.

Keeping track of SkyBlock progression usually means juggling half a dozen browser tabs, spreadsheets, outdated forum guides, and mod menus. **Skyblock Agent** brings your live profile, local Minecraft logs, market prices, and Official Wiki facts together into one lightweight Python toolkit.

- **Zero setup friction** — Built with the Python standard library only. No `pip install`, no Docker, no heavy database server.
- **Always grounded in real data** — Pulls your account straight from the Official Hypixel API v2, live Bazaar, and live Auction House.
- **Safe with your game files** — Reads Minecraft logs and mod configs strictly **read-only**. It never modifies or locks your Minecraft folder.
- **Built for both humans and AI assistants** — Use the commands directly in your terminal, or pair them with an AI coding assistant for personalized progression coaching.

---

## Table of Contents

- [What It Does](#what-it-does)
- [Quick Start](#quick-start)
- [Using with an AI Agent](#using-with-an-ai-agent)
- [Common Commands](#common-commands)
- [How It Works](#how-it-works)
- [Configuration](#configuration)
- [Project Structure](#project-structure)
- [Testing & Contributing](#testing--contributing)
- [License & Links](#license--links)

---

## What It Does

| Area | What You Get |
| :--- | :--- |
| **Profile Sync** | Pulls purse & bank, skills, Slayers, Catacombs, HOTM/HOTF trees, Forge slots, gear & wardrobes, Museum, Garden (Brass, Composter & Greenhouse), Glacite (Fossils & Corpses), Foraging & Safari, Fishing (Trophy Fish & Frogs), Rift, Crimson Isle (Dojo & Matriarch), Minions, and Collections from Official Hypixel API v2. |
| **Daily & Mod Tracking** | Watches your Minecraft chat logs (read-only) to track ET-midnight dailies (HOTM Commissions, Fetchur), 24-hour cooldowns (Experiments, Puzzler), Starlyn Contests, Rift infusions, and unclaimed Croesus Dungeon & Kuudra chests (`<72h`). |
| **Upgrade Optimizers** | Ranks your cheapest **Accessory Power (MP)** upgrades (with a 4-layer Accessory Family Guard, offline built-in fallback, Abicase contacts, and Museum free-withdraw check), cheapest **Minion** tiers toward your next slot, **Museum** donations sitting in storage, best **Forge** coins/hr flips & **Bits Shop** ROI (with real `1d/7d/30d` sales-demand liquidity), **Garden & Greenhouse** ROI, **5×5 Garden Plot Grid** & **10×10 Greenhouse Mutation Layout** planners + visual PNG/SVG renderers + SkyShards Designer links, **HOTM 10 / Mining Gear**, **HOTF 8 & Whispers**, **Trophy Fishing & Lotus Frogs**, **Dungeon & Slayer RNG Meter EV**, **Bestiary** tier-ups, **Pet Score** / Taming 51-60 sacrifices, **Essence** shops & gear starring, **Hunting Attribute Shards**, and cross-system **cheapest SkyBlock XP** (with `--mode auto\|normal\|ironman` and `--format text\|json\|md`). |
| **Rift Progress Helper** | Tracks secured Timecharms, Montezuma cats, Enigma Cloak, `/riftguide` objectives, and missing Enigma Souls with Official Wiki obtain guides and copy-ready coordinates. |
| **Live Market & Wiki Lookup** | Queries live Bazaar & Auction House BIN prices (with active listing counts and `1d/7d/30d` completed sales demand), current Mayor perks, item recipes, pet stats, Official SkyBlock Wiki pages, and recent patch history. |
| **Freshness Guard** | Checks cached wiki pages (3-day TTL), flags aging tips (60-day soft-guard), and verifies core game constants against the Official Wiki with one command. |

---

## Quick Start

**Prerequisites:** Python `3.11+` and an official Hypixel API key from the [Hypixel Developer Dashboard](https://developer.hypixel.net/).

### 1. Clone the repository

```bash
git clone https://github.com/eiuthanghuynh/skyblock-agent.git
cd skyblock-agent
```

No `pip install` needed — every script uses Python's built-in standard library.

### 2. Create your profile config

Copy the example config and fill in your Minecraft IGN, UUID, profile name, and (optionally) your Minecraft instance folder:

```bash
# macOS / Linux
cp profile/config.example.json profile/config.json

# Windows PowerShell
Copy-Item profile\config.example.json profile\config.json
```

### 3. Save your Hypixel API key

```bash
python tools/sb_sync.py --set-key YOUR_HYPIXEL_API_KEY
```

Your key is saved locally in `.env` (already listed in `.gitignore`) and never committed to Git.

### 4. Sync your profile and view your briefing

```bash
# Sync live profile data from Official Hypixel API v2 (add --diff for progression delta)
python tools/sb_sync.py --diff

# Get a quick daily check-in (dailies, timers, Mayor, Croesus chests, Forge, and a helpful tip)
python tools/sb_inspect.py briefing
```

> [!TIP]
> **Using without an API key?** You can still run `python tools/sb_sync.py --local-only`, `python tools/sb_inspect.py briefing`, and all market/wiki lookups (`tools/sb_lookup.py`) completely without a Hypixel API key.

---

## Using with an AI Agent

This repository ships with two ready-to-use **Agent Skills** under `.agents/skills/` so AI coding assistants stay strictly grounded in your real profile and live game data instead of guessing from outdated memory:

| Skill | File | What It Enforces |
| :--- | :--- | :--- |
| **`skyblock-agent`** | [`.agents/skills/skyblock-agent/SKILL.md`](.agents/skills/skyblock-agent/SKILL.md) | Full coaching workflow: sync & inspect your real profile, run `sb_opt.py` optimizers (including content-aware Attribute Shard plans) before recommending upgrades, verify pets/items/patch history, generate 5-section Rift Pre-Entry Runbooks, and format copy-ready SkyHanni `/shnav` coordinates. |
| **`skyblock-lookup`** | [`.agents/skills/skyblock-lookup/SKILL.md`](.agents/skills/skyblock-lookup/SKILL.md) | Anti-hallucination verification workflow: check live Mayor, Bazaar, Auction House BIN supply, NEU pet stats, and Official Wiki pages/patch history before stating any game stat or price. |

**How to use them:**
1. Clone this repo and complete [Quick Start](#quick-start).
2. Open the folder in any Agent Skills-compatible assistant (such as Antigravity, Codex, Cursor, or Claude Code) — `.agents/skills/` is discovered automatically.
3. Ask naturally (e.g., *"Sync my profile and tell me the cheapest upgrades to 400 MP"* or *"Give me a Rift runbook for my next Timecharm"*). The agent will run the Python tools and ground every answer in your live data.

---

## Common Commands

### Daily Check-In & Profile Inspection

```bash
# Quick session overview (dailies, resets, Mayor, Cookie/GodPot, Forge, Croesus, tip)
python tools/sb_inspect.py briefing

# Inspect specific parts of your synced profile
python tools/sb_inspect.py dailies
python tools/sb_inspect.py gear
python tools/sb_inspect.py garden
python tools/sb_inspect.py glacite
python tools/sb_inspect.py foraging
python tools/sb_inspect.py safari
python tools/sb_inspect.py fishing
python tools/sb_inspect.py crimson
python tools/sb_inspect.py hotm
python tools/sb_inspect.py rift
python tools/sb_inspect.py history --days 7

# Check your live Hunting Box attribute shards (syphoned levels & owned counts)
python tools/sb_inspect.py attributes --owned-only

# Check Fairy Souls (offline-capable + mod auto-pathfind), Bestiary, and Essence
python tools/sb_inspect.py fairy-souls
python tools/sb_inspect.py bestiary
python tools/sb_inspect.py essence

# Search items stored in your Private Island chests (requires SkyOcean mod)
python tools/sb_inspect.py island-chests --filter "enchanted"
```

### Find the Cheapest Upgrades & Best Profits

```bash
# Cheapest missing accessories ranked by coins per Accessory Power (MP)
# (4-layer family guard: skips lower tiers when higher tier is owned or in Museum)
python tools/sb_opt.py missing-mp --budget 10M

# Inspect accessories (flags duplicates [DUP] and redundant [LOWER-TIER OF ...])
python tools/sb_inspect.py accessories

# Un-donated Museum items and full armor sets already sitting in your storage
python tools/sb_opt.py donatable-museum

# Cheapest minion tiers to craft toward your next Minion Slot (compact chains by default, or --flat)
python tools/sb_opt.py cheapest-minions --top 15

# Best Bits Shop coins-per-bit ROI (Fame Rank, Booster Cookie & 1d/7d/30d demand aware)
python tools/sb_opt.py bits-roi --top 15

# Most profitable Forge recipes (coins/hour after tax, Quick Forge & 1d/7d/30d demand)
python tools/sb_opt.py forge-profit --max-hours 24

# Cheapest Hunting Attribute Shard upgrades per +1 SkyBlock XP
python tools/sb_opt.py cheapest-attributes --budget 5M

# Content-aware Hunting Attribute Shard plan for an activity (Dungeons, Mining, Slayer, etc.)
python tools/sb_opt.py shard-plan --content dungeons --budget 10M

# Bestiary tier-up planner, Pet Score / Taming 51-60 sacrifices, Essence shops & cross-system SkyBlock XP
python tools/sb_opt.py bestiary-plan --top 15
python tools/sb_opt.py cheapest-pets --budget 10M
python tools/sb_opt.py essence-shop --top 15
python tools/sb_opt.py cheapest-sbxp --budget 10M

# Island & endgame planners (Garden, Greenhouse, 5x5 Plots, 10x10 Greenhouse Layout, Mining/HOTM, Foraging/HOTF, Trophy Fishing, Dungeons, Slayers)
python tools/sb_opt.py garden-roi --top 15
python tools/sb_opt.py greenhouse-plan --top 15
python tools/sb_opt.py garden-plots --render
python tools/sb_opt.py greenhouse-layout --goal discover --render
python tools/sb_opt.py greenhouse-layout --target "all_in_aloe" --expand 2 --render
python tools/sb_opt.py greenhouse-layout --audit-presets
python tools/sb_opt.py hotm-plan --goal powder
python tools/sb_opt.py mining-gear --top 12
python tools/sb_opt.py hotf-plan --goal whispers
python tools/sb_opt.py trophy-fishing --scope all
python tools/sb_opt.py dungeon-plan --floor F7
python tools/sb_opt.py slayer-plan --boss wolf_t5

# Rift progress checklist + Official Wiki guides for missing Enigma Souls
python tools/sb_opt.py rift-checklist --area "Wyld" --guides
```

### Live Market, Pets & Official Wiki Lookups

```bash
# Current Mayor, Minister, upcoming election candidates & SkyBlock calendar events
python tools/sb_lookup.py mayor
python tools/sb_lookup.py calendar --hours 24

# Live Bazaar, Auction House BIN prices, and 1d/7d/30d completed sales volume
python tools/sb_lookup.py bazaar "refined mithril"
python tools/sb_lookup.py ah HYPERION
python tools/sb_lookup.py volume "GOD_POTION_2"

# Verified item recipes and pet stats (with optional live AH prices)
python tools/sb_lookup.py item "AOTD"
python tools/sb_lookup.py pet "Baby Yeti" --price

# Read clean Official Wiki pages and check recent patch history
python tools/sb_lookup.py wiki "The Rift" --full
python tools/sb_lookup.py history "Baby Yeti Pet"

# Verify tips, cache freshness, and core game constants against the Official Wiki
python tools/sb_lookup.py audit-freshness
```

### Optional: Background Log Watcher

Keep your daily counters updated automatically while you play:

```bash
python tools/sb_watch.py run            # Start tailing Minecraft logs in the foreground
python tools/sb_watch.py status         # Check watcher status and today's dailies
python tools/sb_watch.py stop           # Stop the watcher cleanly
python tools/sb_watch.py install-task   # Register login task (Task Scheduler / launchd / systemd)
python tools/sb_watch.py uninstall-task # Remove the registered login task
```

<details>
<summary><strong>Full CLI reference (all subcommands &amp; options)</strong></summary>

#### `tools/sb_sync.py` — Profile Sync
| Flag | Description |
| :--- | :--- |
| `--set-key <KEY>` | Save `HYPIXEL_API_KEY` into local `.env` and exit. |
| `--local-only` | Backfill local Minecraft logs and print local mod summary without calling Hypixel API. |
| `--diff` | Print progression delta compared against the previous cached snapshot (`profile_detail.prev.json`). |
| `--ign <IGN>` | Override Minecraft username from `profile/config.json`. |
| `--profile <NAME>` | Override SkyBlock profile cute name (e.g., `Banana`). |

#### `tools/sb_inspect.py` — Profile & Telemetry Inspector
- **Sections:** `briefing`, `dailies`, `history`, `local`, `island-chests`, `gear`, `accessories`, `attributes`, `bestiary`, `essence`, `fairy-souls`, `skills`, `dungeons`, `slayers`, `hotm`, `hotf`, `glacite`, `foraging`, `safari`, `fishing`, `museum`, `chests`, `garden`, `rift`, `crimson`, `minions`, `collections`, `pets`
- **Flags:** `--filter <keyword>`, `--days <N>` (default `7`), `--exclude-topic <topics>`, `--no-tip`, `--owned-only` (for `attributes`), `--all` (show all items without truncation, e.g. all sacks in `chests`, all Bestiary families, all Essence balances), `--format text|json` (default `text`)
- **Upgraded & New Island Sections:** `garden` (Brass, 305 SB XP Composter, Greenhouse 40 Mutations & 10 Chips, Jacob's/Anita), `glacite` (8 Fossils = 80 SB XP, 4 Frozen Corpses, Golemforge `0.28` reference), `foraging` (Starlyn PBs, Tree Gifts, Hina/Helia reference), `safari` (Critters & Sparkling captures), `fishing` (18 CI Trophy Fish, 12 Lotus Atoll Frogs with `0.28` pity, Outpost & Seven Seas), `crimson` (Matriarch Pearls, 7 Dojo tests / 7k Black Belt, 5 Kuudra Emissary keys, 87 Abiphone contacts).

#### `tools/sb_opt.py` — Optimizers
Global/shared flags (accepted before or after the subcommand): `--mode auto|normal|ironman` (default `auto`, detects Ironman/Stranded from profile), `--format text|json|md` (default `text`), `--refresh`.

| Subcommand | Key Options |
| :--- | :--- |
| `missing-mp` | `--budget 10M`, `--top 15`, `--buy-mode instant\|order`, `--include-soulbound`, `--include-locked`, `--include-unavailable`, `--mode`, `--format`, `--refresh` |
| `donatable-museum` | `--max-value 2M`, `--show-partial`, `--include-equipped`, `--mode`, `--format`, `--refresh` |
| `cheapest-minions` | `--top 15`, `--buy-mode instant\|order`, `--flat`, `--mode`, `--format`, `--refresh` |
| `forge-profit` | `--top 15`, `--buy-mode instant\|order`, `--sell-mode offer\|instant`, `--min-profit 0`, `--max-hours 0`, `--all-tiers`, `--min-listings 1`, `--mode`, `--format`, `--refresh` |
| `bits-roi` | `--top 15`, `--fame-rank <RANK>`, `--buy-mode instant\|order`, `--sell-mode offer\|instant`, `--include-all`, `--mode`, `--format`, `--refresh` |
| `bestiary-plan` | `--island <zone>`, `--top 15` (`0` = all), `--include-maxed`, `--mode`, `--format`, `--refresh` |
| `cheapest-pets` | `--budget COINS`, `--top 15` (`0` = all), `--taming-cap` (Taming 51-60 sacrifices), `--include-untradeable`, `--include-max-level`, `--mode`, `--format`, `--refresh` |
| `essence-shop` | `--top 15` (`0` = all), `--shop <name>`, `--buy-mode instant\|order`, `--gear`, `--gear-filter <kw>`, `--include-maxed`, `--mode`, `--format`, `--refresh` |
| `cheapest-sbxp` | `--budget COINS`, `--top 20` (`0` = all), `--buy-mode instant\|order`, `--include-locked`, `--mode`, `--format`, `--refresh` |
| `garden-roi` | `--top 15` (`0` = all), `--buy-mode instant\|order`, `--mode`, `--format`, `--refresh` |
| `greenhouse-plan` | `--top 15` (`0` = all), `--buy-mode instant\|order`, `--mode`, `--format`, `--refresh` |
| `greenhouse-layout` | `--goal discover\|sb-xp\|profit\|target`, `--target <mutations>`, `--expand N`, `--preset <name>`, `--audit-presets`, `--render [PATH]`, `--mode`, `--format`, `--refresh` |
| `garden-plots` | `--render [PATH]` (zero-dep `.svg` or optional Pillow `.png`), `--mode`, `--format`, `--refresh` |
| `hotm-plan` | `--goal powder\|gemstone\|glacite`, `--top 15` (`0` = all), `--mode`, `--format`, `--refresh` |
| `mining-gear` | `--top 12` (`0` = all), `--buy-mode instant\|order`, `--mode`, `--format`, `--refresh` |
| `hotf-plan` | `--goal whispers\|fortune\|safari`, `--top 15` (`0` = all), `--mode`, `--format`, `--refresh` |
| `trophy-fishing` | `--scope all\|fish\|frogs`, `--mode`, `--format`, `--refresh` |
| `dungeon-plan` | `--floor F1..F7\|M1..M7`, `--stored-xp N`, `--target <drop>`, `--buy-mode instant\|order`, `--top 12` (`0` = all), `--mode`, `--format`, `--refresh` |
| `slayer-plan` | `--boss <boss>[_t4\|_t5]`, `--stored-xp N`, `--target <drop>`, `--buy-mode instant\|order`, `--top 12` (`0` = all), `--mode`, `--format`, `--refresh` |
| `rift-checklist` | `--area <zone>`, `--guides`, `--show-found`, `--mode`, `--format`, `--refresh` |
| `rift-mark` | `done\|clear <item_id...> [--kind auto\|guide\|soul]`, `--format` |
| `cheapest-attributes` | `--top 15`, `--budget 5M`, `--alignment Combat\|Forest\|Water`, `--buy-mode instant\|order`, `--include-locked`, `--mode`, `--format`, `--refresh` |
| `shard-plan` | `--content <domain>`, `[SHARD ...]`, `--target-level 5`, `--budget COINS`, `--buy-mode instant\|order`, `--include-locked`, `--include-maxed`, `--top 15`, `--mode`, `--format`, `--refresh` |

#### `tools/sb_lookup.py` — Market, Wiki & Freshness Lookup
| Subcommand | Key Options |
| :--- | :--- |
| `mayor` | No flags — prints current Mayor, Minister, and election candidates. |
| `calendar` | `--hours <N>` (default `24`), `--all-yearly` — live SkyBlock epoch time, upcoming events & Mayor/Minister modifiers. |
| `bazaar <query>` | `--limit <N>` |
| `ah <query>` | `--refresh` (bypasses 5-minute live AH cache; includes `Sold(1d/7d/30d)` demand) |
| `volume <item>` | `--refresh`, `--no-network` — `1d/7d/30d` completed sales, daily avg, trend & demand tier (`[HIGH]`/`[MEDIUM]`/`[LOW-DEMAND]`/`[ILLIQUID]`/`[HARD-TO-SELL]`) |
| `item <query>` | Official Hypixel Items API + local NEU/Skyblocker repo (falls back to GitHub). |
| `pet <query>` | `--rarity COMMON..MYTHIC`, `--level <N>`, `--price`, `--refresh` |
| `wiki <query>` | `--section "<name>"`, `--full`, `--include-dialogue`, `--chars <N>`, `--refresh` |
| `rift-guide` | `--zone <zone>`, `--query <text>`, `--refresh` |
| `history <query>` | `--limit <N>` (default `8`) |
| `audit-freshness` | `--offline`, `--refresh`, `--stale-days 60` |

#### `tools/sb_tip.py` & `tools/sb_delta.py` — Tips & Session Notes
- `python tools/sb_tip.py [--exclude-topic <topics>] [--topic <topic>] [--count 1] [--dry-run] [--cooldown-days 21]`
- `python tools/sb_tip.py dismiss <tip_id>` / `list` / `reset`
- `python tools/sb_delta.py add "<note>"` / `list` / `clear`

</details>

---

## How It Works

Skyblock Agent keeps everything fast and local by combining three read-only data sources into a small local cache and SQLite database:

```mermaid
flowchart LR
    API["Official Hypixel API v2<br/>(Profile, Museum, Garden, BZ, AH)"] --> SYNC["tools/sb_sync.py<br/>&amp; tools/sb_prices.py"]
    MODS["Minecraft Instance (Read-Only)<br/>Logs + Mod JSON Configs"] --> LOCAL["tools/mc_local.py<br/>&amp; tools/sb_watch.py"]
    WIKI["Official SkyBlock Wiki<br/>&amp; NEU / SkyHanni Repos"] --> LOOKUP["tools/sb_lookup.py"]

    SYNC --> STORE[("Local Storage<br/>profile/state.md · tools/.cache/<br/>data/ledger.db")]
    LOCAL --> STORE
    LOOKUP --> STORE

    STORE --> CLI["Inspect · Optimize · Tips<br/>sb_inspect · sb_opt · sb_tip"]
```

- **Smart caching** keeps repeated lookups instant (5 min for live AH, 15 min for Bazaar, 3 days for Wiki pages) — pass `--refresh` anytime to fetch fresh data.
- **Accurate daily reset windows** track Eastern Time midnight (`04:00/05:00 UTC` with DST) for HOTM Commissions & Fetchur, 24-hour rolling cooldowns for Experiments & Puzzler, and UTC day boundaries for logs and snapshots.

---

## Configuration

### `profile/config.json`

Copy `profile/config.example.json` to `profile/config.json`:

```json
{
  "ign": "YourMinecraftIGN",
  "uuid": "00000000000040008000000000000001",
  "mode": "Normal",
  "profile_id": "11111111-1111-4111-8111-111111111111",
  "profile_name": "Banana",
  "mc_instance_dir": "C:\\Path\\To\\Your\\Minecraft\\Instance"
}
```

| Field | Required | Description |
| :--- | :---: | :--- |
| `ign` | Yes | Your Minecraft username. |
| `uuid` | Yes | Your Mojang UUID (with or without hyphens). |
| `mode` | Yes | Game mode (`Normal`, `Ironman`, or `Stranded`). |
| `profile_id` | Yes | SkyBlock profile UUID to sync. |
| `profile_name` | Yes | SkyBlock profile cute name (e.g., `Banana`, `Mango`). |
| `mc_instance_dir` | Optional | Path to your Minecraft/Modrinth profile folder for read-only log & mod telemetry. |

### Environment Variables

| Variable | Where to Set | Description |
| :--- | :--- | :--- |
| `HYPIXEL_API_KEY` | `.env` (via `--set-key`) or shell env | Official Hypixel API v2 key. Developer keys expire after 72 hours; personal app keys do not expire. |

### Supported Optional Mods & Hybrid Data (Read-Only)

If `mc_instance_dir` is set, Skyblock Agent automatically reads extra data and modpack catalogs (`skyhanni/neurepo`, `skyhanni/shrepo`, `meowdding-repo-cache`, `skyblocker/item-repo`) that the Hypixel API does not expose (without ever modifying mod files):

- **SkyHanni** — Croesus unclaimed Dungeon & Kuudra chests (`<72h`), placed minions, Personal Compactor filters, active Bazaar orders, Crystal Nucleus, Cookie/GodPot timers, Slayer RNG meter, CI Trophy Fish, Garden 5×5 plot icons/pests/spray timers, and local NEU/SH repos.
- **Skyblocker** — Collected Enigma Soul coordinates, Rift accessories, and Garden plot fallback cache.
- **SkyOcean** — Private Island chest contents and `[x, y, z]` coordinates.
- **SkyBlockAPI** — Offline Forge slot status, local Mayor/Election state, live Hunting Box attribute shards (`attribute_data.json`), Slayer RNG meter XP (`slayer.json`), Lotus Atoll Trophy Frog catches (`trophy_fish.json`), and Garden 5×5 plot desk icons/pests (`plots.json`).
- **Feesh** — Optional local fishing tracker supplement (`feesh`).
- **MarketGuard** *(when installed)* — Pending Bazaar/AH orders and profit summary (automatically skipped if removed/disabled from `mods/`).

**API-Blind Notes:** Progression systems not exposed by Hypixel API v2 (Golemforge 3 chapters / 19 tasks, active Mining Commissions, Hina/Helia chapters, per-frog catch & pity counts, Fishing Outpost / Angler Marvin, Greenhouse active plot timers, and exact Slayer RNG Meter XP without local mod enrichment) are explicitly flagged with disclaimers rather than guessed.

---

## Project Structure

```text
skyblock-agent/
├── .agents/
│   └── skills/
│       ├── skyblock-agent/SKILL.md   # Full AI coaching & tool-grounding skill
│       └── skyblock-lookup/SKILL.md  # Live API, market & Wiki lookup skill
├── assets/
│   └── banner.jpg                    # README hero banner
├── profile/
│   └── config.example.json           # Template for your local profile/config.json
├── tools/
│   ├── sb_sync.py                    # Official Hypixel API v2 profile sync & --diff delta
│   ├── sb_inspect.py                 # Briefing, dailies, history & section inspector (--format json)
│   ├── sb_opt.py                     # Upgrade, profit, XP, museum & island optimizers (--mode, --format)
│   ├── sb_lookup.py                  # Live market, item, pet, wiki & freshness CLI
│   ├── sb_watch.py                   # Background read-only watcher (Task Scheduler/launchd/systemd)
│   ├── sb_tip.py                     # Smart off-topic tip engine + 60-day soft-guard
│   ├── sb_delta.py                   # Manual in-session progress notes
│   ├── sb_constants.py               # Verified SkyBlock tables, taxes & wiki anchors
│   ├── sb_prices.py                  # Live Bazaar/AH pricing & recipe catalog compiler
│   ├── sb_volume.py                  # Real 1d/7d/30d market sales-volume & demand-tier engine (SkyCoflNet + BZ)
│   ├── sb_bestiary.py                # Bestiary family tier-up & milestone planner
│   ├── sb_bits.py                    # Bits Shop ROI & Fame Rank multiplier engine
│   ├── sb_calendar.py                # SkyBlock epoch calendar & event lookahead
│   ├── sb_combat.py                  # Crimson Isle, Dungeon & Slayer RNG Meter EV, Sven T5 (0.28)
│   ├── sb_essence.py                 # 11-shop Essence XP & gear star-cost planner
│   ├── sb_fishing.py                 # 18 Trophy Fish, 12 Lotus Atoll Trophy Frogs (0.28 pity), Outpost
│   ├── sb_foraging.py                # HOTF 8, Forest/Desert Whispers, Starlyn & Safari Critters
│   ├── sb_garden.py                  # Garden Brass, Composter (305 SB XP), Jacob's, Greenhouse (0.27.2) & 5x5 Plots
│   ├── sb_garden_render.py           # Visual 5x5 Garden Plot Grid renderer (zero-dep SVG + optional Pillow PNG)
│   ├── sb_greenhouse.py              # Canonical 40-mutation Greenhouse catalog, SkyShards codec, 10x10 layout planner & preset auditor
│   ├── sb_greenhouse_render.py       # Authentic Minecraft/Hypixel GUI 10x10 Greenhouse renderer (official sprites + zero-dep SVG fallback)
│   ├── mc_sprites.py                 # Read-only Minecraft jar texture/font extractor & official Hypixel 3D skull renderer
│   ├── sb_ironman.py                 # Ironman / Stranded mode detection & utility planners
│   ├── sb_mining.py                  # Glacite (Fossils/Corpses), HOTM 10, Mining Gear & Golemforge (0.28)
│   ├── sb_pets.py                    # Pet stats, Pet Score, Taming 51-60 & Patch 0.28 overrides
│   ├── sb_sbxp.py                    # Cross-system cheapest SkyBlock XP aggregator
│   ├── sb_shards.py                  # Content-aware Hunting Attribute Shard advisor engine
│   ├── sb_rift_state.py              # Rift guide evaluator, accessories & Enigma guides
│   ├── sb_ledger.py                  # Local SQLite ledger (events, snapshots, overrides)
│   ├── mc_local.py                   # Read-only log parser, modpack repo & mod config reader
│   ├── nbt_parser.py                 # Pure-Python Minecraft NBT inventory decoder
│   ├── tips_catalog.json             # Curated SkyBlock tips catalog
│   └── test_*.py                     # Unit test suite (25 test modules)
├── LICENSE                           # MIT License
└── .gitignore                        # Ignores .env, data/, caches, and logs
```

> Runtime files (`profile/config.json`, `profile/state.md`, `.env`, `data/ledger.db`, `tools/.cache/`) are generated locally and ignored by Git.

---

## Testing & Contributing

### Running Tests

Run the full unit test suite with strict warning checks (zero external dependencies or network access required):

```bash
python -W error -m unittest discover -s tools -p "test_*.py"
```

Run an offline freshness check on tips and local cache, or a full live check against the Official Wiki:

```bash
python tools/sb_lookup.py audit-freshness --offline
python tools/sb_lookup.py audit-freshness
```

### Contributing

Contributions are welcome! To keep the toolkit reliable and easy to maintain:

1. Fork the repository and create a feature branch (`git checkout -b feat/your-change`).
2. Keep the codebase **Python 3.11+ standard library only** (no third-party packages).
3. Verify any new game mechanics or numbers against the [Official Hypixel SkyBlock Wiki](https://hypixelskyblock.minecraft.wiki/).
4. Add or update unit tests under `tools/test_*.py` and ensure `python -W error -m unittest discover -s tools -p "test_*.py"` passes cleanly.
5. Open a Pull Request describing what changed and why.

---

## License & Links

- **License:** Distributed under the [MIT License](LICENSE).
- **Disclaimer:** Unofficial community tool — not affiliated with or endorsed by Hypixel Inc.
- **Useful Links:**
  - [Hypixel Developer Dashboard](https://developer.hypixel.net/) — Manage your official API key
  - [Official Hypixel SkyBlock Wiki](https://hypixelskyblock.minecraft.wiki/) — Authoritative mechanics & patch history
  - [Issue Tracker](https://github.com/eiuthanghuynh/skyblock-agent/issues) — Report bugs or outdated game mechanics
