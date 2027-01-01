---
name: skyblock-agent
description: >-
  Long-term Hypixel SkyBlock coaching workflow using Official Hypixel API v2
  profile sync (compact state.md + sb_inspect.py), deterministic upgrade optimizers,
  grounded Official Wiki verification, and X -> Y -> Z progression advice.
---

# Skyblock Agent Workflow

Use this skill when giving progression advice, auditing bottlenecks, planning upgrades, or wrapping up a Hypixel SkyBlock play session. Always respond in the user's language.

## Step 1: Load Profile State (Low-Token)
1. Read `profile/state.md` and `profile/goals.md` (if present).
2. To sync fresh data from Official Hypixel API v2 (plus automatic read-only log backfill and local mod snapshots; add `--diff` to print progression changes vs the previous snapshot):
   ```bash
   python tools/sb_sync.py [--diff]
   ```
   - If it exits with HTTP 401/403 (expired 72h Development Key), ask the user to generate a fresh key at `https://developer.hypixel.net/dashboard` and run `python tools/sb_sync.py --set-key <KEY>` in their terminal. For offline daily/mod checks without overwriting `state.md`, use `python tools/sb_sync.py --local-only`.
3. For deep inspection, run ONLY the section needed (pass `--format json` for structured output):
   ```bash
   python tools/sb_inspect.py <skills|dungeons|slayers|hotm|hotf|glacite|foraging|safari|fishing|gear|accessories|attributes|bestiary|essence|fairy-souls|museum|chests|garden|rift|crimson|minions|collections|pets|dailies|history|local|island-chests|briefing> [--filter <kw>] [--days N] [--exclude-topic <topics>] [--no-tip] [--owned-only] [--all] [--format text|json]
   ```
   - **Quick Offline-Live Session Check-In:** `python tools/sb_inspect.py briefing [--exclude-topic <topic>] [--no-tip]` backfills logs and prints today's ET/UTC/24h dailies + reset countdowns, local Election Mayor/Minister, Cookie/GodPot timers, offline Forge slots, Croesus `<72h` (separate Dungeon & Kuudra queues), MarketGuard pending orders/profit, and 1 off-topic tip (omitted with `--no-tip`).
   - **Offline-live sections** (`briefing`, `dailies`, `history`, `local`, `island-chests`, `attributes`, `fairy-souls`) read `data/ledger.db` and Minecraft mod JSONs directly without requiring `profile_detail.json` or an API key (`attributes [--filter <kw>] [--owned-only]` inspects live Hunting Box `syphoned` levels and `owned` shard counts from read-only `SkyBlockAPI`; `fairy-souls [--filter <island>]` shows per-island counts, SkyHanni Fast Fairy Souls status, mod auto-pathfind commands, and the 18 non-coordinate souls). Pass `--all` on `chests`, `bestiary`, or `essence` to inspect untruncated rows.
   - **API-backed `rift` section:** `python tools/sb_inspect.py rift [--filter <kw>]` inspects Secured Timecharms, Montezuma Cats, Zone Progress, and Rift Inventory/Armor/Equipment/Enderchest (automatically merging non-transferrable Rift accessories observed by Skyblocker `collected_accessories.json` and API `rift.accessories` into `Rift Inventory`).
   - **Background Watcher:** `python tools/sb_watch.py <status|run|stop|install-task|uninstall-task>` manages the read-only log watcher and optional cross-platform logon task (Windows Task Scheduler / macOS `launchd` / Linux `systemd`).

## Data Precedence Rules
1. **Official Hypixel API v2** (`profile/state.md` + `tools/.cache/profile_detail.json`) is authoritative for core profile stats, Bank/Purse, Skills, Gear NBT, Museum, Forge, and Collections.
2. **Local SQLite Ledger** (`data/ledger.db` via `sb_inspect.py dailies|history`) is authoritative for daily event counts (ET midnight reset for HOTM Commissions & Fetchur, 24h rolling charge/cooldown for Experiments & Puzzler, UTC for Starlyn/bits) and multi-day history/velocity.
3. **Local Mod JSONs & Hybrid Repo Overlays** (`sb_inspect.py local|island-chests`, `mc_local.resolve_modpack_repo_file`) fill API-absent fields read-only (placed minions, Private Island chests, Personal Compactor filters, active BZ orders, Crystal Nucleus, Cookie/GodPot timers, SkyHanni last-worn-gear stats / Slayer RNG meter / CI Trophy Fish, SkyBlockAPI `slayer.json` / `trophy_fish.json`, Feesh, and read-only `neurepo`/`shrepo`/`meowdding-repo-cache`/`skyblocker` baselines). API-blind progress (Golemforge 3ch/19t, active Mining Comms, Hina/Helia chapters, per-frog catch & pity counts, Fishing Outpost/Angler Marvin, Greenhouse active timers, and Slayer RNG Meter XP without local mod/override) is flagged with explicit disclaimers rather than fabricated.
4. **Session Delta** (`## Session Delta` or explicit user updates in chat) overrides older snapshots.

## Step 2: Verify Live World, Pet/Item Perks, Patch History & Run Optimizers
- **Zero-Assumption Mechanic Gate:** NEVER assert from memory that any SkyBlock feature, bag, UI, or game mechanic *"does not exist"* or still follows a legacy pre-2026 rule — ALWAYS verify via `sb_lookup.py wiki` / `history` or web search (`2026`) before making any negative or system-level claim.
- **2026 Patch `0.26–0.28` Quick Guardrails:** Dungeonbreaker replaced Stonk (`0.23.5`); `0.26` direct enchant removal in Hex/Table & `0.26.1` **Bookshelf Power removed** + **Healing Revamp / `Drain`→`Vitality`** (`Life Steal` + `Drain` no longer mutually exclusive since Dec 14, 2026 — only `Mana Steal` conflicts); Accessory Power renamed in `0.26.1` & `SPECIAL`/`VERY_SPECIAL` = 0 AP in `0.27.3`; skill-specific Personal Compactors moved into Sacks via `/compactor`, Magic Find capped at 500, and `Divine Gift` moved to consumable in `0.27.3`; **`Copper`→`Brass` (`0.28`)**, **`Pet Luck`→`Pet Growth` (`0.28`)**, **`Clover Helmet` disabled/split (`0.28`)**, Maddox Batphone → Zombie Slayer 3 & Mining Remastered / Sven T5 (`0.28`); **ET midnight reset for Comms/Fetchur & 24h charge/cooldown for Experiments/Puzzler**.
- Mayor/Election & Calendar: `python tools/sb_lookup.py mayor` | `python tools/sb_lookup.py calendar [--hours 24] [--all-yearly]`
- Pets (exact current NEU perks/stats with Patch `0.28` Wiki overrides/fallbacks + optional Official Live AH Lvl 1 / Max Lvl BINs):
  `python tools/sb_lookup.py pet "<name>" [--rarity LEGENDARY] [--level 100] [--price] [--refresh]`
- Patch Rework/Nerf Check:
  `python tools/sb_lookup.py history "<topic>" [--limit 8]` (MANDATORY before recommending meta-sensitive pets/weapons/armor to catch 2025–2026 reworks!)
- Bazaar / Live AH / Sales Volume / Items / Wiki / Rift Guide / Freshness Audit:
  - `python tools/sb_lookup.py bazaar|ah|volume|item <query>` (pass `--refresh` on `ah`/`volume` to rescan Official Hypixel Live AH API v2 / SkyCoflNet `1d/7d/30d` sales volume; never recommend buying AH items with `ActiveBINs=0`)
  - `python tools/sb_lookup.py wiki "<query>" [--section "<name>"] [--full] [--include-dialogue] [--chars N] [--refresh]` (3-day cache; `--full` reads all content sections + prints `Linked pages` for follow-up reads)
  - `python tools/sb_lookup.py rift-guide [--zone <zone>] [--query <text>] [--refresh]` (NEU Rift Guide objectives across all 9 Rift zones)
  - `python tools/sb_lookup.py audit-freshness [--offline] [--refresh]` (verifies 13 `tools/sb_constants.py` wiki anchors & flags >60-day tips)
- Deterministic Progression Optimizers (`tools/sb_opt.py`, add `--refresh` to bypass 5-min live AH / 15-min Bazaar cache TTL, `--mode auto|normal|ironman`, and `--format text|json|md` before or after the subcommand):
  - Accessory Power (MP) upgrades (live AH + unlocked Bazaar craft, requirement-gated, Abicase contact-aware):
    `python tools/sb_opt.py missing-mp [--budget 10M] [--buy-mode instant|order] [--include-locked] [--include-unavailable] [--include-soulbound]`
  - Museum donations in storage/wardrobes/chests (live AH first, `[est]` fallback):
    `python tools/sb_opt.py donatable-museum [--max-value 2M] [--show-partial] [--include-equipped]`
  - Next minion slot crafts (compact grouped chains with net buy cost after deducting shared owned mats, Collection/Slayer unlock status, & owned/placed `[x, y, z]` location; pass `--flat` for per-tier table; excludes legacy Fishing Minion):
    `python tools/sb_opt.py cheapest-minions [--top 15] [--buy-mode instant|order] [--flat]`
  - Forge coins/hr (Quick Forge, tiered AH/BZ tax, & real `1d/7d/30d` sales-demand aware):
    `python tools/sb_opt.py forge-profit [--sell-mode offer|instant] [--max-hours 0] [--all-tiers] [--min-listings 1]`
  - Bits Shop coins-per-bit ROI (Fame Rank multiplier, Booster Cookie break-even, & real `1d/7d/30d` sales-demand aware):
    `python tools/sb_opt.py bits-roi [--top 15] [--fame-rank <RANK>] [--buy-mode instant|order] [--sell-mode offer|instant] [--include-all]`
  - Rift Timecharms, deterministic `[x]`/`[~]`/`[ ]`/`[?]` `/riftguide` progress, live-cached Official Wiki 52 Enigma Soul obtain guides, `Unresolved API souls` delta, & SkyHanni `/shnav` copy-ready blocks:
    `python tools/sb_opt.py rift-checklist [--area <name>] [--guides] [--show-found]`
  - Persistent SQLite override in `data/ledger.db` for `[?]` `/riftguide` tasks or pre-mod Enigma Souls (auto-superseded when API/mod proves done):
    `python tools/sb_opt.py rift-mark <done|clear> <id...> [--kind auto|guide|soul]`
  - Hunting Attribute Shard SB XP upgrades (ALWAYS run before recommending Attribute Shard purchases for Hunting / SB XP):
    `python tools/sb_opt.py cheapest-attributes [--top 15] [--budget COINS] [--alignment Combat|Forest|Water] [--buy-mode instant|order] [--include-locked]`
  - Content-aware Hunting Attribute Shard planner (live Hunting Box `syphoned` + `owned`, Lv 5 / `--target-level` & Max 10 Bazaar cost, Hunting Level locks, `%` of `purse + bank`):
    `python tools/sb_opt.py shard-plan [--content <domain>] [SHARD ...] [--target-level 5] [--budget COINS] [--buy-mode instant|order] [--include-locked] [--include-maxed] [--top 15]`
  - Bestiary tier-up & milestone planner (ranks next family tier-ups by kills needed):
    `python tools/sb_opt.py bestiary-plan [--island <zone>] [--top 15] [--include-maxed]`
  - Pet Score & George Taming 51-60 sacrifice planner (live AH + rarity/level XP aware):
    `python tools/sb_opt.py cheapest-pets [--budget COINS] [--top 15] [--taming-cap] [--include-untradeable] [--include-max-level]`
  - Essence Shop coins/SB-XP planner & starable gear cost breakdown across 11 shops:
    `python tools/sb_opt.py essence-shop [--shop <name>] [--top 15] [--buy-mode instant|order] [--gear] [--gear-filter <kw>] [--include-maxed]`
  - Cross-system SkyBlock XP optimizer (aggregates free & coin-buyable SB XP across accessories, museum, minions, attributes, pets, essence, bestiary, 8 Glacite Fossils [80 SB XP], 305 Composter SB XP, and 18 CI Trophy Fish + 12 Lotus Frog tiers):
    `python tools/sb_opt.py cheapest-sbxp [--budget COINS] [--top 20] [--buy-mode instant|order] [--include-locked]`
  - Garden & Greenhouse ROI (Brass currency, 305 SB XP Composter, Skymart Brass ROI, Jacob's/Anita cap vs extra FF split, 40 Mutations, 10 Garden Chips / 250M Sowdust), 5×5 Garden Plot Grid planner & renderer, & 10×10 Greenhouse Mutation Layout planner + SkyShards Designer exporter (zero-dep SVG / optional Pillow PNG):
    `python tools/sb_opt.py garden-roi [--top 15] [--buy-mode instant|order]`
    `python tools/sb_opt.py greenhouse-plan [--top 15] [--buy-mode instant|order]`
    `python tools/sb_opt.py garden-plots [--render [PATH]] [--format text|json|md]`
    `python tools/sb_opt.py greenhouse-layout --goal <discover|sb-xp|profit|target> [--target <mutations>] [--expand N] [--preset <name> | --audit-presets] [--render [PATH]]`
  - Mining HOTM 10, Glacite Fossils/Corpses & Gear (powder goals, Drill/Armor/Equipment/Gemstone Chambers, Frozen Corpse keys, Golemforge `0.28` disclaimer):
    `python tools/sb_opt.py hotm-plan [--goal powder|gemstone|glacite] [--top 15]`
    `python tools/sb_opt.py mining-gear [--top 12] [--buy-mode instant|order]`
  - Foraging HOTF 8, Whispers & Safari Critters (Forest/Desert Whispers, Starlyn PBs, Tree Gifts, Hina/Helia API-blind disclaimer):
    `python tools/sb_opt.py hotf-plan [--goal whispers|fortune|safari] [--top 15]`
  - Trophy Fishing & `0.28` Lotus Atoll Frogs (18 CI Fish, 12 Frogs with halved `0.28` Diamond pity `300`/`600`, overlapping condition clusters, Outpost/Seven Seas):
    `python tools/sb_opt.py trophy-fishing [--scope all|fish|frogs]`
  - Dungeons & Slayers RNG Meter EV + Advisory Readiness Gate (API-backed Dungeon RNG Meter, Aatrox local election + Sven T5 `0.28` drops, Slayer RNG Meter override/mod enrichment):
    `python tools/sb_opt.py dungeon-plan [--floor F1..F7|M1..M7] [--stored-xp N] [--target <drop>] [--buy-mode instant|order] [--top 12]`
    `python tools/sb_opt.py slayer-plan [--boss <boss>[_t4|_t5]] [--stored-xp N] [--target <drop>] [--buy-mode instant|order] [--top 12]`

## Step 3: Build Pragmatic Meta-First Advice (`X -> Y -> Z`)
- **Meta-First, Profile-Second (Anti-Sycophancy):** For any build/gear/pet question:
  1. Establish the **objective current-patch community/pro-player meta** FIRST (primary: Official Wiki + recent Patch Notes + recent Pro/YouTube guides; supplementary on-demand: optional local `notes/` if present; Reddit/Forum leads ONLY after double-checking with `sb_lookup.py pet`/`item` + `history`).
  2. Grade the player's current owned gear honestly against that standard (**Keep for now / Upgrade / Replace**) based on real performance, budget, and unlock requirements — never rationalize keeping weak gear just because it is owned.
  3. Check `Auto Gap Flags` (including Croesus `<72h` chests), `sb_opt.py` outputs, and Museum/HOTM/HOTF status before recommending donations, MP purchases, minion crafts, Forge flips, or upgrades (never suggest donating an item already listed in `sb_inspect.py museum`).
- Separate **[Verified]** facts from **[Strategy — X -> Y -> Z]** recommendations.
- **Real Sales-Volume Investment Gate:**
  - For ANY profit/investment recommendation (`bits-roi`, `forge-profit`, flips, crafting to sell, RNG drop selling), NEVER judge liquidity from active listing count (`ActiveBINs` / order-book size) alone!
  - Always inspect real `1d / 7d / 30d` completed sales volume (`python tools/sb_lookup.py volume <item>`, `bits-roi`, `forge-profit`), explicitly flag `[LOW-DEMAND]`, `[ILLIQUID]`, or `[HARD-TO-SELL]` (high active listings vs low daily sales), and warn players before recommending slow-moving items.
- **Accessory Family Upgrade Gate (MANDATORY):**
  - NEVER recommend buying an accessory from memory, Wiki, or a topical guide (e.g. Garden/Pests `Pesthunter Badge`, Slayer, Dungeon) without first running `python tools/sb_opt.py missing-mp` (or checking `python tools/sb_inspect.py accessories`) to confirm the player does NOT already own a higher tier in the same family (e.g. `Pesthunter Ring` > `Pesthunter Badge`) or have it stored in Museum (`Accessories Stored in Museum` — withdraw free for MP!).
  - If `python tools/sb_inspect.py accessories` flags `[LOWER-TIER OF ...]` or `DUP`, tell the player to remove, sell, or upgrade the redundant accessory.
- **Visual Garden Plot Grid Rule:**
  - Whenever advising a player on Garden plots (what to plant where, 5-plot Superfarm lanes, Greenhouse placement, Pest clearing), run `python tools/sb_opt.py garden-plots --format json` (and optionally `--render [PATH]`) first.
  - Present a **clean visual 5×5 grid** (interactive HTML/SVG diagram inline when the host supports it, OR attach/link the rendered PNG/SVG from `--render`) rather than dumping a cluttered multi-column ASCII table.
  - Remind players clearly that Hypixel does not expose pasted preset names via API; setting Desk Icon or Name once in `/desk -> Configure Plots` keeps modpack detection 100% accurate.
- **Greenhouse 10×10 Layout & Interview Gate:**
  - **Clarifying-Interview Gate (MANDATORY before running `greenhouse-layout`):** Whenever the player asks to optimize or plan their Greenhouse 10×10 layout **without** explicitly specifying a goal or whether they want to unlock more tiles, ask 1–2 crisp questions FIRST:
    1. **Goal:** discover new mutations (`discover`), farm SB XP via analyze (`sb-xp`), maximize Bazaar coin profit (`profit` — Normal only, verified via `sb_volume` `1d/7d/30d`), or hunt specific mutation(s) (`target`)?
    2. **Grid budget:** stay strictly inside current unlocked tiles (`--expand 0`) or preview unlocking extra tiles with *Ethereal Vines* (`--expand N`)?
  - **Platform-agnostic rule:** Use interactive choice/interview tools when available (e.g., `ask_question` / `/grill-me` in Antigravity), or ask the same 1–2 concise questions in plain text on any other agent runtime (Claude Code, Cursor, Codex, etc.).
  - Always run `python tools/sb_opt.py greenhouse-layout --goal <discover|sb-xp|profit|target> [--target ...] [--expand N] [--render <path>]` (and `--audit-presets` or `--preset <name>` when auditing saved Skyblocker presets).
  - Every Greenhouse layout recommendation MUST include:
    1. A crisp visual 10×10 grid (inline HTML/SVG widget if supported, or the rendered `--render` PNG/SVG) — never dump a raw wall of `(x, z)` coordinates.
    2. Exact planting & soil-type shopping checklist (and Garden Lv / prerequisite warnings).
    3. The **1-click SkyShards Designer link** in a standalone copyable block + exact `/skyblocker garden greenhouse paste` command (and `/skyblocker garden greenhouse rotate left|right` orientation tip).
  - Never recommend placing crops on locked tiles (when `--expand 0`), never bypass Garden Lv 11/12 crop locks (`sunflower`/`moonflower`/`wild_rose`), and never write into `mc_instance_dir` or call external SkyShards solve servers.
- **Content Shard Gate:** Whenever advising build, equipment, or gear preparation for any SkyBlock activity (Dungeons/F7, Slayer, Mining, Farming, Foraging, Fishing, Kuudra):
  1. Run `python tools/sb_opt.py shard-plan --content <domain>` (and follow up with specific meta shards if needed, e.g., `python tools/sb_opt.py shard-plan "<ShardA>" "<ShardB>"`) to inspect live Hunting Box (`syphoned` + `owned`), live Bazaar cost (Lv 5 / `--target-level` & Max 10), Hunting Level locks, and `%` of `purse + bank` (check `python tools/sb_inspect.py attributes [--filter <kw>] [--owned-only]` when inspecting owned shards directly).
  2. Include a concise **Attribute Shards** subsection grouped honestly into **Core / Worth Buying Now**, **Consider Later (Budget-Dependent)**, and **Skip / Locked for Now** — explicitly flagging any shards already free in the Hunting Box (`FREE IN BOX`).
- **Rift Pre-Entry Runbook Gate (Zero-Alt-Tab):** Before advising any Rift progression step, quest, NPC, boss, or Timecharm:
  1. Run `python tools/sb_inspect.py rift` and `python tools/sb_lookup.py rift-guide` or `python tools/sb_opt.py rift-checklist [--area ...] [--guides]` to orient the player's current step.
  2. Run `python tools/sb_lookup.py wiki "<target>" --full` and inspect relevant Zone/Item/Mob pages listed in `Linked pages` to verify exact how-to-obtain steps and environmental/mob traversal hazards.
  3. If Official Wiki omits practical traversal routes, traps, or survival counterplay, verify via a targeted web walkthrough check cross-checked against Official Wiki mechanics — NEVER guess or give blind high-level pointers (*"get X -> go to Y"* without explaining *how* to get X and *what hazards* lie on the way to Y).
  4. Output a concise, scannable **5-section Pre-Entry Runbook** (localized to the user's language):
     1. **Required items & exact obtain steps** (cross-checked against Rift inventory/equipment/enderchest)
     2. **Route, coordinates & hazards + safe counterplay**
     3. **What to do at the destination** (NPC / puzzle / boss mechanics)
     4. **Rift Time threshold & safe exit point**
     5. **What to do next with remaining time**
- **Rift Emergency Mode:** When the user signals they are currently inside The Rift / stuck mid-run, skip the 5-section Runbook, preamble, and off-topic tip footer — answer immediately in **3–5 crisp lines** (immediate action + hazard counterplay + copy-ready `/shnav` command).
- **Fairy Souls Mod-First Gate:** Before advising Fairy Soul sweeps, run `python tools/sb_inspect.py fairy-souls` and recommend mod auto-pathfinding first (SkyHanni Fast Fairy Souls via `/sh -> Misc -> Fast Fairy Souls` / `/shsoulsreloadpath`, `/sbmenu -> Quest Log -> Fairy Souls Guide` sync, and Skyblocker Fairy Souls Helper) instead of hand-listing 270+ coordinate blocks; include the 18 non-coordinate/special souls and only emit `/shnav` blocks for specific targeted coordinates.
- **Copy-Ready In-Game Navigation Gate (SkyHanni `/shnav`):** Whenever advising ANY destination coordinates (Rift Runbooks, Emergency Mode, Enigma/Fairy Souls, multi-NPC shops, races, or zone waypoints), NEVER give bare prose `(x, y, z)` alone without a 1-click-copy fenced code block:
  - **Single destination (1 coord):** Standalone 1-line fenced code block containing ONLY `/shnav coords <x> <y> <z>` (spaces only, no commas/parens/comments).
  - **Multiple destinations (2+ coords on the same island):** Put the numbered step legend *outside* the block, emit a standalone fenced code block containing **ONLY pure `x:y:z` lines** (one per line, no labels/commas — required by SkyHanni `/shnavclipboard`), and specify **`/shnavclipboard ordered`** (sequence matters) or **`/shnavclipboard optimized`** (order-free sweep) right beneath it. Split blocks across different islands (all Rift zones share one island).
- **Natural Off-Topic Tip Cadence (`tools/sb_tip.py`):**
  - Occasionally — at session check-in (`sb_inspect.py briefing`), right after a sync, or ~once every 3–5 turns when wrapping up a topic — run `python tools/sb_tip.py --exclude-topic <current_topic>` and append a crisp 1–2 line off-topic tip footer.
  - **NEVER** inject off-topic tips on quick 1-line factual Q&A, urgent debugging, or **Rift Emergency Mode**.
  - If the user already knows or doesn't care about a tip, run `python tools/sb_tip.py dismiss <tip_id>`.

## Step 4: Persist Lightweight Memory
- In-session progress changes: `python tools/sb_delta.py add "<update>"`
- Goal updates: edit `profile/goals.md` (<= 20 lines, if used).
- Milestone wrap-up: append 1 line to `profile/journal.md` (if used).
