---
name: skyblock-lookup
description: >-
  Grounded Hypixel SkyBlock data lookup workflow using Official Hypixel Public API v2,
  local/remote NEU Repo, and hypixelskyblock.minecraft.wiki MediaWiki API without hallucination.
---

# SkyBlock Grounded Lookup Workflow

Always verify facts in this priority order to stay accurate and token-efficient:

1. **Live Economy & World State (Official Hypixel Public API v2):**
   - Current Mayor, Minister & election: `python tools/sb_lookup.py mayor`
   - Live SkyBlock epoch calendar & upcoming events: `python tools/sb_lookup.py calendar [--hours 24] [--all-yearly]`
   - Live Bazaar prices: `python tools/sb_lookup.py bazaar <keyword> [--limit N]`
   - Official Live AH BIN supply & prices (5-min cached `ah_live.json`) + `1d/7d/30d` sales demand: `python tools/sb_lookup.py ah <item_id> [--refresh]`
   - Real `1d/7d/30d` completed sales volume & demand tiers (SkyCoflNet AH/BZ 6h cache + Hypixel Bazaar `movingWeek`): `python tools/sb_lookup.py volume <item> [--refresh] [--no-network]`

2. **Pet Stats/Perks & Item Stats/Lore/Recipes (Local NEU/Skyblocker Repo + Hypixel Items API):**
   - Pets (NEU `petnums.json` + Patch `0.28` verified overrides/aliases + Official Wiki fallback for brand-new pets; add `--price` for Official Live AH Lvl 1 / Max Lvl BINs):
     `python tools/sb_lookup.py pet "<pet name>" [--rarity LEGENDARY] [--level 100] [--price] [--refresh]`
   - Items (Hypixel Items API + local read-only NEU/Skyblocker item repo with GitHub fallback; auto-redirects cosmetic pet-skin mismatches to real Pet data):
     `python tools/sb_lookup.py item "<item name or ID>"`

3. **Game Mechanics, Tables, Rift Guide & Patch History (`hypixelskyblock.minecraft.wiki`):**
   - Full rendered article + in-body `Linked pages` discovery (3-day cache):
     `python tools/sb_lookup.py wiki "<topic>" --full [--include-dialogue] [--chars 6000] [--refresh]`
   - Specific section lookup (tables & lists preserved):
     `python tools/sb_lookup.py wiki "<topic>" --section "<section name>" [--chars 1600] [--refresh]`
   - Rift Guide objectives across all 9 zones:
     `python tools/sb_lookup.py rift-guide [--zone <zone>] [--query <text>] [--refresh]`
   - Recent patch reworks/nerfs/buffs (flags `2025`/`2026` & rework/nerf/buff entries automatically):
     `python tools/sb_lookup.py history "<topic>" [--limit 8]`
   - Constants & cache freshness check (13 Official Wiki constant anchors + 60-day tip soft-guard):
     `python tools/sb_lookup.py audit-freshness [--offline] [--refresh] [--stale-days 60]`

4. **Profile Sync, Inspection & Progression Optimizers (Cross-Reference):**
   - Profile sync + progression delta: `python tools/sb_sync.py [--diff]` (or `--local-only`)
   - Profile/mod inspection (`glacite`, `foraging`, `safari`, `fishing`, upgraded `garden`/`crimson`, etc.): `python tools/sb_inspect.py <section> [--format text|json]`
   - Deterministic optimizers (`--mode auto|normal|ironman`, `--format text|json|md`): `missing-mp`, `donatable-museum`, `cheapest-minions`, `forge-profit`, `bits-roi`, `bestiary-plan`, `cheapest-pets`, `essence-shop`, `cheapest-sbxp`, `garden-roi`, `greenhouse-plan`, `garden-plots`, `hotm-plan`, `mining-gear`, `hotf-plan`, `trophy-fishing`, `dungeon-plan`, `slayer-plan`, `rift-checklist`, `cheapest-attributes`, `shard-plan`
   - Hybrid modpack repos (`mc_local.resolve_modpack_repo_file` over `neurepo`, `shrepo`, `meowdding-repo-cache`, `skyblocker`) & read-only mod data (`SkyHanni`, `SkyBlockAPI`, `Feesh`) supplement API-blind fields (Golemforge 3ch/19t, active Mining Comms, Hina/Helia chapters, per-frog catch/pity counts, Outpost/Marvin, Greenhouse timers, Slayer RNG Meter XP) with explicit disclaimers.
   - Cross-platform read-only log watcher (`schtasks` / `launchd` / `systemd`): `python tools/sb_watch.py <status|run|stop|install-task|uninstall-task>`

5. **Community Meta & Patch Notes Verification:**
   - Primary: web search targeting `hypixelskyblock.minecraft.wiki`, `hypixel.net` patch notes, or recent Pro/YouTube guides.
   - Reddit/Forum threads are unverified leads ONLY — always cross-check every pet/item recommendation via steps 1–3 (`pet`/`item` + `history`) before presenting it.

## Anti-Hallucination Checklist
- Never invent a stat, pet perk, recipe, slayer/cata/HOTM requirement, or coin price, and never rely on pre-2026 memory for reworked pets/items.
- Always run `sb_lookup.py pet` (or `item`) + `sb_lookup.py history` before recommending any meta-sensitive pet or gear piece.
- Never recommend buying an item/pet on AH when `ActiveBINs=0 (NONE ON AH)` — check live BIN count AND real `1d/7d/30d` sales demand (`sb_lookup.py ah` / `sb_lookup.py volume` / `pet --price`), and warn on `[LOW-DEMAND]`, `[ILLIQUID]`, `[HARD-TO-SELL]`, or `[LOW-LIQ]` items.
- If `sb_lookup.py` returns no match or conflicting info, report that explicitly instead of guessing.
- Treat any optional local `notes/` files as supplementary reference only — always verify claims against live API/Wiki data.
