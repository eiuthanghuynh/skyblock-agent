#!/usr/bin/env python3
"""Mining, HOTM 10 Planner, Glacite Tunnels (Fossils/Corpses), Mining Gear, and Golemforge (0.28)."""

from copy import deepcopy
import json
import math
from pathlib import Path
import re
import sys
from typing import Any

if sys.stdout is not None and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import mc_local  # noqa: E402
from sb_constants import HOTM_XP  # noqa: E402
import sb_prices  # noqa: E402

HOTM_MAX_TIER = 10
HOTM_MAX_XP = HOTM_XP[-1]  # 1,247,000
HOTM_PERK_COUNT = 46

FOSSIL_SB_XP_EACH = 10
FOSSIL_TOTAL_SB_XP = 80
FOSSIL_POWDER_EACH = 30_000
FOSSIL_ALL_BONUS_POWDER = 60_000

CORPSE_SPAWN_BASE_MIN = 1
CORPSE_SPAWN_BASE_MAX = 3
CORPSE_SPAWN_MAX_UPGRADED = 4

GOLEMFORGE_CHAPTERS = 3
GOLEMFORGE_TASKS = 19
GOLEMFORGE_SB_XP = 30
COPPER_COLLECTION_MAX_TIER = 9

API_BLIND_DISCLAIMER = (
    "Hypixel API blind spots: Golemforge chapter/task completion (3 chapters / 19 tasks = 30 SB XP) "
    "and active Mining Commissions are NOT exposed by the Hypixel API; only COPPER_INGOT collection "
    "and commission milestone rewards are visible."
)

_FOSSILS_028: tuple[dict[str, Any], ...] = (
    {"id": "CLAW_FOSSIL", "name": "Claw Fossil", "pet": "MOLE", "sb_xp": 10, "glacite_powder": 30_000},
    {"id": "CLUBBED_FOSSIL", "name": "Clubbed Fossil", "pet": "ANKYLOSAURUS", "sb_xp": 10, "glacite_powder": 30_000},
    {"id": "FOOTPRINT_FOSSIL", "name": "Footprint Fossil", "pet": "TYRANNOSAURUS", "sb_xp": 10, "glacite_powder": 30_000},
    {"id": "HELIX", "name": "Helix Fossil", "pet": "AMMONITE", "sb_xp": 10, "glacite_powder": 30_000},
    {"id": "SPINE_FOSSIL", "name": "Spine Fossil", "pet": "SPINOSAURUS", "sb_xp": 10, "glacite_powder": 30_000},
    {"id": "TUSK_FOSSIL", "name": "Tusk Fossil", "pet": "MAMMOTH", "sb_xp": 10, "glacite_powder": 30_000},
    {"id": "UGLY_FOSSIL", "name": "Ugly Fossil", "pet": "GOBLIN", "sb_xp": 10, "glacite_powder": 30_000},
    {"id": "WEBBED_FOSSIL", "name": "Webbed Fossil", "pet": "PENGUIN", "sb_xp": 10, "glacite_powder": 30_000},
)

_FOSSIL_ALIASES: dict[str, str] = {
    "CLAW": "CLAW_FOSSIL",
    "CLAW_FOSSIL": "CLAW_FOSSIL",
    "CLUBBED": "CLUBBED_FOSSIL",
    "CLUBBED_FOSSIL": "CLUBBED_FOSSIL",
    "FOOTPRINT": "FOOTPRINT_FOSSIL",
    "FOOTPRINT_FOSSIL": "FOOTPRINT_FOSSIL",
    "HELIX": "HELIX",
    "HELIX_FOSSIL": "HELIX",
    "SPINE": "SPINE_FOSSIL",
    "SPINE_FOSSIL": "SPINE_FOSSIL",
    "TUSK": "TUSK_FOSSIL",
    "TUSK_FOSSIL": "TUSK_FOSSIL",
    "UGLY": "UGLY_FOSSIL",
    "UGLY_FOSSIL": "UGLY_FOSSIL",
    "WEBBED": "WEBBED_FOSSIL",
    "WEBBED_FOSSIL": "WEBBED_FOSSIL",
}

_FROZEN_CORPSES_028: tuple[dict[str, Any], ...] = (
    {
        "id": "lapis",
        "name": "Lapis Corpse",
        "key_id": None,
        "key_name": "Free (No Key)",
        "mineshaft_scope": "All Mineshafts",
        "loot_highlights": ["Glacite Powder", "Mithril/Gemstone/Glacite items", "Bejewelled Collar"],
        "ironman_key_note": "Free to loot in any Glacite Mineshaft (no key required).",
    },
    {
        "id": "umber",
        "name": "Umber Corpse",
        "key_id": "UMBER_KEY",
        "key_name": "Umber Key",
        "mineshaft_scope": "All Mineshafts",
        "loot_highlights": ["Glacite Powder", "Refined Umber", "Suspicious Scrap", "Umber items"],
        "ironman_key_note": "Forge 1x Umber Key (192x Enchanted Umber + 1x Bejeweled Handle).",
    },
    {
        "id": "tungsten",
        "name": "Tungsten Corpse",
        "key_id": "TUNGSTEN_KEY",
        "key_name": "Tungsten Key",
        "mineshaft_scope": "All Mineshafts",
        "loot_highlights": ["Glacite Powder", "Refined Tungsten", "Suspicious Scrap", "Tungsten items"],
        "ironman_key_note": "Forge 1x Tungsten Key (192x Enchanted Tungsten + 1x Bejeweled Handle).",
    },
    {
        "id": "vanguard",
        "name": "Vanguard Corpse",
        "key_id": "SKELETON_KEY",
        "key_name": "Skeleton Key",
        "mineshaft_scope": "Fairy Mineshaft only (FAIR_1)",
        "loot_highlights": ["Shattered Locket", "Frostbitten Dye", "High Glacite Powder", "+1 Fairy Soul nearby"],
        "ironman_key_note": "Forge 1x Skeleton Key (1x Perfect Plate + 2x Glacite Amalgamation + 3x Bejeweled Handle). Fairy Mineshaft only.",
    },
)

_DEFAULT_CORPSE_MILESTONES: dict[str, Any] = {
    "max_milestone": 7,
    "milestones": [
        {"lapis": 10},
        {"lapis": 25, "tungsten": 1, "umber": 1},
        {"lapis": 50, "tungsten": 5, "umber": 5},
        {"lapis": 100, "tungsten": 10, "umber": 10, "vanguard": 1},
        {"lapis": 250, "tungsten": 25, "umber": 25, "vanguard": 5},
        {"lapis": 500, "tungsten": 50, "umber": 50, "vanguard": 10},
        {"lapis": 1000, "tungsten": 100, "umber": 100, "vanguard": 20},
    ],
}

# 46 HOTM 10 baseline perks (tiers 1..10; daily_grind is explicitly 0-powder).
_DEFAULT_HOTM_PERKS: tuple[dict[str, Any], ...] = (
    # Tier 1 (y=9 in hotmlayout)
    {"id": "mining_speed", "name": "Mining Speed", "tier": 1, "x": 3, "max_level": 50, "powder": "MITHRIL", "cost_formula": "floor((level + 1)^3)", "cost_style": "math", "type": "PERK"},
    # Tier 2 (y=8)
    {"id": "mining_speed_boost", "name": "Mining Speed Boost", "tier": 2, "x": 1, "max_level": 1, "powder": "NONE", "cost_formula": "0", "cost_style": "math", "type": "ABILITY"},
    {"id": "precision_mining", "name": "Precision Mining", "tier": 2, "x": 2, "max_level": 1, "powder": "NONE", "cost_formula": "0", "cost_style": "math", "type": "UNLEVELABLE"},
    {"id": "mining_fortune", "name": "Mining Fortune", "tier": 2, "x": 3, "max_level": 50, "powder": "MITHRIL", "cost_formula": "floor((level + 1)^3.05)", "cost_style": "math", "type": "PERK"},
    {"id": "titanium_insanium", "name": "Titanium Insanium", "tier": 2, "x": 4, "max_level": 50, "powder": "MITHRIL", "cost_formula": "floor((level + 1)^3.1)", "cost_style": "math", "type": "PERK"},
    {"id": "pickobulus", "name": "Pickobulus", "tier": 2, "x": 5, "max_level": 1, "powder": "NONE", "cost_formula": "0", "cost_style": "math", "type": "ABILITY"},
    # Tier 3 (y=7)
    {"id": "luck_of_the_cave", "name": "Luck of the Cave", "tier": 3, "x": 1, "max_level": 45, "powder": "MITHRIL", "cost_formula": "floor((level + 1)^3.07)", "cost_style": "math", "type": "PERK"},
    {"id": "efficient_miner", "name": "Efficient Miner", "tier": 3, "x": 3, "max_level": 100, "powder": "MITHRIL", "cost_formula": "floor((level + 1)^2.6)", "cost_style": "math", "type": "PERK"},
    {"id": "quick_forge", "name": "Quick Forge", "tier": 3, "x": 5, "max_level": 20, "powder": "MITHRIL", "cost_formula": "floor((level + 1)^3.2)", "cost_style": "math", "type": "PERK"},
    # Tier 4 (y=6)
    {"id": "sky_mall", "name": "Sky Mall", "tier": 4, "x": 0, "max_level": 1, "powder": "NONE", "cost_formula": "0", "cost_style": "math", "type": "UNLEVELABLE"},
    {"id": "old_school", "name": "Old-School", "tier": 4, "x": 1, "max_level": 20, "powder": "GEMSTONE", "cost_formula": "floor((level + 1)^4)", "cost_style": "math", "type": "PERK"},
    {"id": "professional", "name": "Professional", "tier": 4, "x": 2, "max_level": 140, "powder": "GEMSTONE", "cost_formula": "floor((level + 1)^2.3)", "cost_style": "math", "type": "PERK"},
    {"id": "mole", "name": "Mole", "tier": 4, "x": 3, "max_level": 200, "powder": "GEMSTONE", "cost_formula": "floor((level + 1)^2.17883)", "cost_style": "math", "type": "PERK"},
    {"id": "gem_lover", "name": "Gem Lover", "tier": 4, "x": 4, "max_level": 20, "powder": "GEMSTONE", "cost_formula": "floor((level + 1)^4)", "cost_style": "math", "type": "PERK"},
    {"id": "seasoned_mineman", "name": "Seasoned Mineman", "tier": 4, "x": 5, "max_level": 100, "powder": "GEMSTONE", "cost_formula": "floor((level + 1)^2.3)", "cost_style": "math", "type": "PERK"},
    {"id": "front_loaded", "name": "Front Loaded", "tier": 4, "x": 6, "max_level": 1, "powder": "NONE", "cost_formula": "0", "cost_style": "math", "type": "UNLEVELABLE"},
    # Tier 5 (y=5)
    {"id": "daily_grind", "name": "Daily Grind", "tier": 5, "x": 1, "max_level": 1, "powder": "NONE", "cost_formula": "0", "cost_style": "math", "type": "UNLEVELABLE"},
    {"id": "core_of_the_mountain", "name": "Core of the Mountain", "tier": 5, "x": 3, "max_level": 10, "powder": "VARIES", "cost_formula": "(list.at (list.new 0 50000 100000 200000 300000 400000 500000 750000 1000000 1250000 0) level)", "cost_style": "sexp", "type": "CORE"},
    {"id": "daily_powder", "name": "Daily Powder", "tier": 5, "x": 5, "max_level": 1, "powder": "NONE", "cost_formula": "0", "cost_style": "math", "type": "UNLEVELABLE"},
    # Tier 6 (y=4)
    {"id": "anomalous_desire", "name": "Anomalous Desire", "tier": 6, "x": 0, "max_level": 1, "powder": "NONE", "cost_formula": "0", "cost_style": "math", "type": "ABILITY"},
    {"id": "blockhead", "name": "Blockhead", "tier": 6, "x": 1, "max_level": 20, "powder": "GEMSTONE", "cost_formula": "floor((level + 1)^4)", "cost_style": "math", "type": "PERK"},
    {"id": "subterranean_fisher", "name": "Subterranean Fisher", "tier": 6, "x": 2, "max_level": 40, "powder": "GEMSTONE", "cost_formula": "floor((level + 1)^3.7)", "cost_style": "math", "type": "PERK"},
    {"id": "keep_it_cool", "name": "Keep It Cool", "tier": 6, "x": 3, "max_level": 50, "powder": "GEMSTONE", "cost_formula": "floor((level + 1)^3.07)", "cost_style": "math", "type": "PERK"},
    {"id": "lonesome_miner", "name": "Lonesome Miner", "tier": 6, "x": 4, "max_level": 45, "powder": "GEMSTONE", "cost_formula": "floor((level + 1)^3.07)", "cost_style": "math", "type": "PERK"},
    {"id": "great_explorer", "name": "Great Explorer", "tier": 6, "x": 5, "max_level": 20, "powder": "GEMSTONE", "cost_formula": "floor((level + 1)^4)", "cost_style": "math", "type": "PERK"},
    {"id": "maniac_miner", "name": "Maniac Miner", "tier": 6, "x": 6, "max_level": 1, "powder": "NONE", "cost_formula": "0", "cost_style": "math", "type": "ABILITY"},
    # Tier 7 (y=3)
    {"id": "speedy_mineman", "name": "Speedy Mineman", "tier": 7, "x": 1, "max_level": 50, "powder": "GEMSTONE", "cost_formula": "floor((level + 1)^3.2)", "cost_style": "math", "type": "PERK"},
    {"id": "powder_buff", "name": "Powder Buff", "tier": 7, "x": 3, "max_level": 50, "powder": "GEMSTONE", "cost_formula": "floor((level + 1)^3.2)", "cost_style": "math", "type": "PERK"},
    {"id": "fortunate_mineman", "name": "Fortunate Mineman", "tier": 7, "x": 5, "max_level": 50, "powder": "GEMSTONE", "cost_formula": "floor((level + 1)^3.2)", "cost_style": "math", "type": "PERK"},
    # Tier 8 (y=2)
    {"id": "miners_blessing", "name": "Miner's Blessing", "tier": 8, "x": 0, "max_level": 1, "powder": "NONE", "cost_formula": "0", "cost_style": "math", "type": "UNLEVELABLE"},
    {"id": "no_stone_unturned", "name": "No Stone Unturned", "tier": 8, "x": 1, "max_level": 50, "powder": "GLACITE", "cost_formula": "floor((level + 1)^3.05)", "cost_style": "math", "type": "PERK"},
    {"id": "strong_arm", "name": "Strong Arm", "tier": 8, "x": 2, "max_level": 100, "powder": "GLACITE", "cost_formula": "floor((level + 1)^2.3)", "cost_style": "math", "type": "PERK"},
    {"id": "steady_hand", "name": "Steady Hand", "tier": 8, "x": 3, "max_level": 100, "powder": "GLACITE", "cost_formula": "floor((level + 1)^2.6)", "cost_style": "math", "type": "PERK"},
    {"id": "warm_heart", "name": "Warm Heart", "tier": 8, "x": 4, "max_level": 50, "powder": "GLACITE", "cost_formula": "floor((level + 1)^3.1)", "cost_style": "math", "type": "PERK"},
    {"id": "surveyor", "name": "Surveyor", "tier": 8, "x": 5, "max_level": 20, "powder": "GLACITE", "cost_formula": "floor((level + 1)^4)", "cost_style": "math", "type": "PERK"},
    {"id": "mineshaft_mayhem", "name": "Mineshaft Mayhem", "tier": 8, "x": 6, "max_level": 1, "powder": "NONE", "cost_formula": "0", "cost_style": "math", "type": "UNLEVELABLE"},
    # Tier 9 (y=1)
    {"id": "metal_head", "name": "Metal Head", "tier": 9, "x": 1, "max_level": 20, "powder": "GLACITE", "cost_formula": "floor((level + 1)^4)", "cost_style": "math", "type": "PERK"},
    {"id": "rags_to_riches", "name": "Rags to Riches", "tier": 9, "x": 3, "max_level": 50, "powder": "GLACITE", "cost_formula": "floor((level + 1)^3.05)", "cost_style": "math", "type": "PERK"},
    {"id": "eager_adventurer", "name": "Eager Adventurer", "tier": 9, "x": 5, "max_level": 100, "powder": "GLACITE", "cost_formula": "floor((level + 1)^2.3)", "cost_style": "math", "type": "PERK"},
    # Tier 10 (y=0)
    {"id": "gemstone_infusion", "name": "Gemstone Infusion", "tier": 10, "x": 0, "max_level": 1, "powder": "NONE", "cost_formula": "0", "cost_style": "math", "type": "ABILITY"},
    {"id": "crystalline", "name": "Crystalline", "tier": 10, "x": 1, "max_level": 50, "powder": "GLACITE", "cost_formula": "floor((level + 1)^3.3)", "cost_style": "math", "type": "PERK"},
    {"id": "gifts_from_the_departed", "name": "Gifts from the Departed", "tier": 10, "x": 2, "max_level": 100, "powder": "GLACITE", "cost_formula": "floor((level + 1)^2.45)", "cost_style": "math", "type": "PERK"},
    {"id": "mining_master", "name": "Mining Master", "tier": 10, "x": 3, "max_level": 10, "powder": "GLACITE", "cost_formula": "floor((level + 7)^5)", "cost_style": "math", "type": "PERK"},
    {"id": "dead_mans_chest", "name": "Dead Man's Chest", "tier": 10, "x": 4, "max_level": 50, "powder": "GLACITE", "cost_formula": "floor((level + 1)^3.2)", "cost_style": "math", "type": "PERK"},
    {"id": "vanguard_seeker", "name": "Vanguard Seeker", "tier": 10, "x": 5, "max_level": 50, "powder": "GLACITE", "cost_formula": "floor((level + 1)^3.1)", "cost_style": "math", "type": "PERK"},
    {"id": "sheer_force", "name": "Sheer Force", "tier": 10, "x": 6, "max_level": 1, "powder": "NONE", "cost_formula": "0", "cost_style": "math", "type": "ABILITY"},
)

_HOTM_ARCHETYPES: dict[str, tuple[tuple[str, str], ...]] = {
    "powder": (
        ("great_explorer", "Max Great Explorer (auto-open Crystal Hollows chests + chance)."),
        ("mole", "Level Mole for Hard Stone Mining Spread when powder chest-grinding."),
        ("powder_buff", "Level Powder Buff (+% powder from all sources)."),
        ("efficient_miner", "Level Efficient Miner for faster Mithril / Hard Stone clearing."),
        ("daily_powder", "Enable Daily Powder (0-powder unlock) for first-commission bonus."),
        ("daily_grind", "Enable Daily Grind (0-powder unlock) for daily island commission powder."),
        ("gifts_from_the_departed", "Level Gifts from the Departed (+corpse loot & Glacite powder value)."),
        ("fortunate_mineman", "Level Fortunate Mineman for Mining Fortune across ores/gemstones."),
        ("speedy_mineman", "Level Speedy Mineman for overall Mining Speed."),
        ("mining_speed", "Level Mining Speed (Mithril Powder baseline)."),
        ("mining_fortune", "Level Mining Fortune (Mithril Powder baseline)."),
        ("core_of_the_mountain", "Upgrade Core of the Mountain for extra tokens, base powder & mineshaft chance."),
    ),
    "gemstone": (
        ("mining_master", "Max Mining Master (+Pristine for Gemstone drops)."),
        ("professional", "Level Professional (+Mining Speed on Gemstones)."),
        ("gem_lover", "Level Gem Lover (+Gemstone Fortune)."),
        ("fortunate_mineman", "Level Fortunate Mineman (+Mining Fortune)."),
        ("speedy_mineman", "Level Speedy Mineman (+Mining Speed)."),
        ("mining_speed", "Level Mining Speed (Mithril Powder)."),
        ("mining_fortune", "Level Mining Fortune (Mithril Powder)."),
        ("lonesome_miner", "Level Lonesome Miner (+Mining Stats on Crystal Hollows / Dwarven Mines)."),
        ("crystalline", "Level Crystalline (+Fortune while mining Gemstones in Glacite/CH)."),
        ("gemstone_infusion", "Select Gemstone Infusion or Maniac Miner pickaxe ability for Gemstone bursts."),
        ("maniac_miner", "Alternative Gemstone burst ability (Maniac Miner)."),
        ("mining_speed_boost", "Early-game Gemstone / Mithril Mining Speed Boost ability."),
        ("core_of_the_mountain", "Upgrade Core of the Mountain for +1 Pickaxe Ability Level and Tokens."),
    ),
    "glacite": (
        ("dead_mans_chest", "Level Dead Man's Chest (+Frozen Corpse spawn chance up to 4 max)."),
        ("vanguard_seeker", "Level Vanguard Seeker (+chance for Fairy/Vanguard Mineshaft)."),
        ("gifts_from_the_departed", "Level Gifts from the Departed (+Frozen Corpse loot roll multiplier)."),
        ("surveyor", "Level Surveyor (+Glacite Mineshaft spawn chance)."),
        ("warm_heart", "Level Warm Heart (+Cold Resistance inside Glacite Tunnels/Mineshafts)."),
        ("no_stone_unturned", "Level No Stone Unturned (+Suspicious Scrap / Fossil Excavator luck)."),
        ("eager_adventurer", "Level Eager Adventurer (+Mining Speed in Glacite Mineshafts)."),
        ("rags_to_riches", "Level Rags to Riches (+Mining Fortune in Glacite Mineshafts)."),
        ("strong_arm", "Level Strong Arm (+Mining Speed on Tungsten & Umber)."),
        ("steady_hand", "Level Steady Hand (+Mining Spread on Gemstones in Glacite)."),
        ("crystalline", "Level Crystalline (+Gemstone Fortune)."),
        ("mining_master", "Max Mining Master (+Pristine)."),
        ("mineshaft_mayhem", "Enable Mineshaft Mayhem for random Mineshaft buffs."),
        ("sheer_force", "Sheer Force pickaxe ability (+200 Mining Spread for Mineshafts/Tungsten)."),
        ("core_of_the_mountain", "Upgrade Core of the Mountain (CotM 9 gives +10% Mineshaft spawn chance)."),
    ),
}

_DRILL_LADDER: tuple[dict[str, Any], ...] = (
    {"id": "MITHRIL_DRILL_1", "name": "Mithril Drill SX-R226", "tier": 1, "hotm_req": 3, "ironman_note": "Forge (HOTM 3): 1x Drill Engine + 1x Fuel Tank + 3x Refined Mithril."},
    {"id": "MITHRIL_DRILL_2", "name": "Mithril Drill SX-R326", "tier": 2, "hotm_req": 4, "ironman_note": "Forge (HOTM 4): Mithril Drill SX-R226 + Golden Plates + Mithril Plates."},
    {"id": "GEMSTONE_GAUNTLET", "name": "Gemstone Gauntlet", "tier": 3, "hotm_req": 6, "ironman_note": "Forge (HOTM 6): 8x Flawless Ruby Gemstone + 16x Enchanted Gold Block."},
    {"id": "TITANIUM_DRILL_1", "name": "Titanium Drill DR-X355", "tier": 4, "hotm_req": 5, "ironman_note": "Forge (HOTM 5): 1x Drill Engine + 1x Fuel Tank + 6x Golden Plate + 10x Refined Titanium."},
    {"id": "TITANIUM_DRILL_2", "name": "Titanium Drill DR-X455", "tier": 5, "hotm_req": 5, "ironman_note": "Forge (HOTM 5): DR-X355 + 10x Refined Diamond + 16x Refined Titanium + 6x Mithril Plate."},
    {"id": "TITANIUM_DRILL_3", "name": "Titanium Drill DR-X555", "tier": 6, "hotm_req": 5, "ironman_note": "Forge (HOTM 5): DR-X455 + 20x Refined Diamond + 32x Refined Titanium + 2x Plasma."},
    {"id": "TITANIUM_DRILL_4", "name": "Titanium Drill DR-X655", "tier": 7, "hotm_req": 5, "ironman_note": "Forge (HOTM 5): DR-X555 + 10x Corleonite + 5x Flawless Ruby + 30x Refined Diamond + 1x Gemstone Mixture."},
    {"id": "DIVAN_DRILL", "name": "Divan's Drill", "tier": 8, "hotm_req": 7, "ironman_note": "Forge (HOTM 7): Titanium Drill DR-X655 + 1x Divan's Alloy + 50,000,000 coins."},
)

_ARMOR_LADDER: tuple[dict[str, Any], ...] = (
    {"id": "GLACITE", "name": "Glacite Armor", "tier": 1, "pieces": ("GLACITE_HELMET", "GLACITE_CHESTPLATE", "GLACITE_LEGGINGS", "GLACITE_BOOTS"), "ironman_note": "Drop from Ice Walkers in Dwarven Mines."},
    {"id": "YOG", "name": "Armor of Yog", "tier": 2, "pieces": ("ARMOR_OF_YOG_HELMET", "ARMOR_OF_YOG_CHESTPLATE", "ARMOR_OF_YOG_LEGGINGS", "ARMOR_OF_YOG_BOOTS"), "ironman_note": "Craft from Yoggies + Hard Stone (Crystal Hollows)."},
    {"id": "SORROW", "name": "Sorrow Armor", "tier": 3, "pieces": ("SORROW_HELMET", "SORROW_CHESTPLATE", "SORROW_LEGGINGS", "SORROW_BOOTS"), "ironman_note": "Craft from Sorrows dropped by Ghosts in The Mist."},
    {"id": "DIVAN", "name": "Armor of Divan", "tier": 4, "pieces": ("DIVAN_HELMET", "DIVAN_CHESTPLATE", "DIVAN_LEGGINGS", "DIVAN_BOOTS"), "ironman_note": "Forge (HOTM 6): Divan's Fragments (Crystal Nucleus) + Gemstone Mixtures + Flawless Ruby."},
)

_DRILL_PARTS_LADDER: dict[str, tuple[dict[str, Any], ...]] = {
    "fuel_tank": (
        {"id": "MITHRIL_FUEL_TANK", "name": "Mithril-Infused Fuel Tank", "tier": 1, "ironman_note": "Forge (HOTM 3): 10x Refined Diamond + 5x Refined Mithril + 16x Fuel Canister."},
        {"id": "TITANIUM_FUEL_TANK", "name": "Titanium-Infused Fuel Tank", "tier": 2, "ironman_note": "Forge (HOTM 4): Mithril Fuel Tank + 10x Refined Titanium + 30x Fuel Canister."},
        {"id": "GEMSTONE_FUEL_TANK", "name": "Gemstone Fuel Tank", "tier": 3, "ironman_note": "Forge (HOTM 5): Titanium Fuel Tank + 10x Gemstone Mixture + 30x Control Switch."},
        {"id": "PERFECTLY_CUT_FUEL_TANK", "name": "Perfectly-Cut Fuel Tank", "tier": 4, "ironman_note": "Forge (HOTM 6): Gemstone Fuel Tank + 2x Plasma + 25x Gemstone Mixture."},
    ),
    "engine": (
        {"id": "MITHRIL_DRILL_ENGINE", "name": "Mithril-Plated Drill Engine", "tier": 1, "ironman_note": "Forge (HOTM 3): 2x Drill Motor + 5x Refined Mithril + 5x Mithril Plate."},
        {"id": "TITANIUM_DRILL_ENGINE", "name": "Titanium-Plated Drill Engine", "tier": 2, "ironman_note": "Forge (HOTM 4): Mithril Drill Engine + 10x Refined Titanium + 10x Golden Plate."},
        {"id": "RUBY_POLISHED_DRILL_ENGINE", "name": "Ruby-polished Drill Engine", "tier": 3, "ironman_note": "Forge (HOTM 5): Titanium Drill Engine + 10x Superlite Motor + 10x Fine Ruby."},
        {"id": "SAPPHIRE_POLISHED_DRILL_ENGINE", "name": "Sapphire-polished Drill Engine", "tier": 4, "ironman_note": "Forge (HOTM 6): Ruby-polished Drill Engine + 25x Sapphire Crystal/Gemstone Mixture."},
        {"id": "AMBER_POLISHED_DRILL_ENGINE", "name": "Amber-polished Drill Engine", "tier": 5, "ironman_note": "Forge (HOTM 7): Sapphire-polished Drill Engine + 5x Amber Material + 5x Flawless Amber."},
    ),
    "upgrade_module": (
        {"id": "GOBLIN_OMELETTE", "name": "Goblin Omelette", "tier": 1, "ironman_note": "Forge (HOTM 3): 99x Goblin Egg."},
        {"id": "SUNNY_SIDE_GOBLIN_OMELETTE", "name": "Sunny Side Goblin Omelette", "tier": 2, "ironman_note": "Forge (HOTM 5): 99x Yellow Goblin Egg + 1x Fine Topaz."},
        {"id": "BLUE_GOBLIN_OMELETTE", "name": "Blue Cheese Goblin Omelette", "tier": 3, "ironman_note": "Forge (HOTM 6): 99x Blue Goblin Egg + 1x Perfect Sapphire."},
    ),
}

_MINING_EQUIPMENT_LADDER: tuple[dict[str, Any], ...] = (
    {"id": "TITANIUM_NECKLACE", "name": "Titanium Necklace", "slot": "necklace", "ironman_note": "Forge (HOTM 4): 2x Refined Titanium + 16x Enchanted Titanium."},
    {"id": "TITANIUM_CLOAK", "name": "Titanium Cloak", "slot": "cloak", "ironman_note": "Forge (HOTM 4): 2x Refined Titanium + 16x Enchanted Titanium."},
    {"id": "TITANIUM_BELT", "name": "Titanium Belt", "slot": "belt", "ironman_note": "Forge (HOTM 4): 2x Refined Titanium + 16x Enchanted Titanium."},
    {"id": "TITANIUM_GAUNTLET", "name": "Titanium Gauntlet", "slot": "gloves", "ironman_note": "Forge (HOTM 4): 2x Refined Titanium + 16x Enchanted Titanium."},
    {"id": "DWARVEN_HANDWARMERS", "name": "Dwarven Handwarmers", "slot": "gloves", "ironman_note": "Forge (HOTM 7): Glacite Amalgamations + Umber/Tungsten Plates (+Cold Resistance)."},
    {"id": "PENDANT_OF_DIVAN", "name": "Pendant of Divan", "slot": "necklace", "ironman_note": "Forge (HOTM 7): 1x Shattered Locket (Vanguard Corpse) + 2x Divan's Fragment + 10x Perfect Plate."},
)

_LOCKED_MINING_CHECKLIST: tuple[str, ...] = (
    "Reach HOTM 7 (557,000 XP; HOTM 10 max = 1,247,000 XP across 46 perks) to unlock Glacite Tunnels & Mineshafts.",
    "Complete Golemforge (0.28): 3 chapters / 19 tasks = 30 SB XP reference + 9 tiers of COPPER_INGOT collection.",
    "Excavate & donate all 8 Fossils (10 SB XP each = 80 SB XP total + 30k Glacite Powder each, +60k bonus for all 8).",
    "Loot the 4 Frozen Corpses (Lapis free; Umber/Tungsten/Skeleton Keys; 1-3 base / 4 max spawns with Dead Man's Chest + Blue Cheese Goblin Omelette).",
)


def _safe_nonneg_int(val: object, default: int = 0) -> int:
    if val is None or isinstance(val, bool):
        return default
    if isinstance(val, int):
        return max(0, val)
    if isinstance(val, float):
        if not math.isfinite(val):
            return default
        return max(0, int(val))
    try:
        parsed = float(str(val).strip())
    except (TypeError, ValueError):
        return default
    if not math.isfinite(parsed):
        return default
    return max(0, int(parsed))


def _safe_nonneg_float(val: object, default: float = 0.0) -> float:
    if val is None or isinstance(val, bool):
        return default
    try:
        num = float(val)
    except (TypeError, ValueError):
        return default
    if not math.isfinite(num) or num < 0.0:
        return default
    return num


def _read_json_file(path: Path | None) -> Any:
    if path is None or not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except (OSError, json.JSONDecodeError, ValueError):
        return None


# ---------------------------------------------------------------------------
# Safe recursive S-expression & infix math evaluator (ZERO eval())
# ---------------------------------------------------------------------------

_ALLOWED_FORMULA_VARS = frozenset(
    {"level", "level0", "hotm", "hotmlevel", "potm", "effectivelevel", "true", "false"}
)
_MAX_FORMULA_LEN = 2048
_MAX_FORMULA_DEPTH = 64
_MAX_TOKENS = 512
_SEXP_OPS = frozenset(
    {
        "+",
        "-",
        "*",
        "/",
        "pow",
        "floor",
        "ceil",
        "round",
        "round-decimals",
        "min",
        "max",
        "id",
        "if",
        "lt",
        "gt",
        "le",
        "ge",
        "=",
        "list.new",
        "list.at",
    }
)
_MATH_FUNCS = frozenset({"pow", "floor", "ceil", "round", "min", "max"})


def _safe_pow(base: float, exp: float) -> float:
    if not math.isfinite(base) or not math.isfinite(exp):
        raise ValueError("Non-finite power operand")
    if abs(exp) > 1000.0 or (abs(base) > 10.0 and exp > 50.0):
        raise ValueError("Exponent out of safe bounds")
    try:
        out = math.pow(base, exp)
    except (OverflowError, ValueError) as exc:
        raise ValueError(f"Power evaluation error: {exc}") from exc
    if not math.isfinite(out):
        raise ValueError("Non-finite power result")
    return float(out)


def _safe_round(val: float, ndigits: float | None = None) -> float:
    if not math.isfinite(val):
        raise ValueError("Non-finite value for round")
    if ndigits is None:
        return float(round(val))
    if not math.isfinite(ndigits) or abs(ndigits) > 15:
        raise ValueError(f"round precision out of safe bounds: {ndigits!r}")
    return float(round(val, int(ndigits)))


def _lookup_formula_var(name: str, env: dict[str, float]) -> float:
    low = name.lower()
    if low not in _ALLOWED_FORMULA_VARS:
        raise ValueError(f"Unknown or disallowed identifier in formula: {name!r}")
    return env[low]


def _tokenize_sexp(expr: str) -> list[str]:
    tokens: list[str] = []
    i = 0
    n = len(expr)
    while i < n:
        ch = expr[i]
        if ch.isspace():
            i += 1
            continue
        if ch in ("(", ")"):
            tokens.append(ch)
            i += 1
            continue
        if ch == '"':
            j = i + 1
            while j < n and expr[j] != '"':
                j += 1
            if j >= n:
                raise ValueError("Unterminated string literal in formula")
            tokens.append(expr[i : j + 1])
            i = j + 1
            continue
        if ch in ("'", ";", "[", "]", "{", "}"):
            raise ValueError(f"Disallowed character {ch!r} in S-exp formula")
        j = i
        while j < n and not expr[j].isspace() and expr[j] not in ("(", ")"):
            if expr[j] in ("'", ";", "[", "]", "{", "}", '"'):
                raise ValueError(f"Disallowed character {expr[j]!r} in S-exp token")
            j += 1
        tokens.append(expr[i:j])
        if len(tokens) > _MAX_TOKENS:
            raise ValueError("Formula exceeds maximum token limit")
        i = j
    if len(tokens) > _MAX_TOKENS:
        raise ValueError("Formula exceeds maximum token limit")
    return tokens


def _parse_sexp_tokens(tokens: list[str], pos: int = 0, depth: int = 0) -> tuple[Any, int]:
    if depth > _MAX_FORMULA_DEPTH:
        raise ValueError("S-exp formula exceeds maximum nesting depth")
    if pos >= len(tokens):
        raise ValueError("Unexpected end of S-exp formula")
    tok = tokens[pos]
    if tok == ")":
        raise ValueError("Unexpected ')' in S-exp formula")
    if tok == "(":
        items: list[Any] = []
        pos += 1
        while pos < len(tokens) and tokens[pos] != ")":
            node, pos = _parse_sexp_tokens(tokens, pos, depth + 1)
            items.append(node)
        if pos >= len(tokens) or tokens[pos] != ")":
            raise ValueError("Unclosed '(' in S-exp formula")
        if not items:
            raise ValueError("Empty S-exp list '()'")
        return items, pos + 1
    return tok, pos + 1


def _eval_sexp_ast(node: Any, env: dict[str, float], depth: int = 0) -> Any:
    if depth > _MAX_FORMULA_DEPTH:
        raise ValueError("S-exp AST exceeds maximum evaluation depth")
    if isinstance(node, list):
        op = node[0]
        if not isinstance(op, str) or op not in _SEXP_OPS:
            raise ValueError(f"Disallowed S-exp operator/function: {op!r}")
        args = node[1:]
        if op == "if":
            if len(args) != 3:
                raise ValueError("'if' requires 3 arguments")
            cond = _eval_sexp_ast(args[0], env, depth + 1)
            return _eval_sexp_ast(args[1] if bool(cond) else args[2], env, depth + 1)
        if op == "list.new":
            if len(args) > _MAX_TOKENS:
                raise ValueError("'list.new' exceeds maximum arity")
            return [_eval_sexp_ast(a, env, depth + 1) for a in args]
        if op == "list.at":
            if len(args) != 2:
                raise ValueError("'list.at' requires 2 arguments")
            seq = _eval_sexp_ast(args[0], env, depth + 1)
            idx_val = _eval_sexp_ast(args[1], env, depth + 1)
            if not isinstance(seq, list) or isinstance(idx_val, list):
                raise ValueError("'list.at' expects (list, index)")
            idx = int(idx_val)
            if idx < 0 or idx >= len(seq):
                raise ValueError(f"'list.at' index {idx} out of range")
            return seq[idx]

        vals = [_eval_sexp_ast(a, env, depth + 1) for a in args]
        if any(isinstance(v, list) for v in vals):
            raise ValueError(f"Unexpected list operand for {op!r}")

        if op == "+":
            if not vals:
                raise ValueError("'+' requires at least 1 argument")
            return float(sum(vals))
        if op == "-":
            if len(vals) == 1:
                return float(-vals[0])
            if len(vals) >= 2:
                acc = float(vals[0])
                for v in vals[1:]:
                    acc -= float(v)
                return acc
            raise ValueError("'-' requires at least 1 argument")
        if op == "*":
            if not vals:
                raise ValueError("'*' requires at least 1 argument")
            acc = 1.0
            for v in vals:
                acc *= float(v)
            return acc
        if op == "/":
            if len(vals) != 2:
                raise ValueError("'/' requires 2 arguments")
            if vals[1] == 0:
                raise ValueError("Division by zero")
            return float(vals[0] / vals[1])
        if op == "pow":
            if len(vals) != 2:
                raise ValueError("'pow' requires 2 arguments")
            return _safe_pow(float(vals[0]), float(vals[1]))
        if op == "floor":
            if len(vals) != 1:
                raise ValueError("'floor' requires 1 argument")
            return float(math.floor(vals[0]))
        if op == "ceil":
            if len(vals) != 1:
                raise ValueError("'ceil' requires 1 argument")
            return float(math.ceil(vals[0]))
        if op == "round":
            if len(vals) == 1:
                return _safe_round(float(vals[0]))
            if len(vals) == 2:
                return _safe_round(float(vals[0]), float(vals[1]))
            raise ValueError("'round' requires 1 or 2 arguments")
        if op == "round-decimals":
            if len(vals) != 2:
                raise ValueError("'round-decimals' requires 2 arguments")
            return _safe_round(float(vals[0]), float(vals[1]))
        if op == "min":
            if not vals:
                raise ValueError("'min' requires at least 1 argument")
            return float(min(vals))
        if op == "max":
            if not vals:
                raise ValueError("'max' requires at least 1 argument")
            return float(max(vals))
        if op == "id":
            if len(vals) != 1:
                raise ValueError("'id' requires 1 argument")
            return float(vals[0])
        if op == "lt":
            if len(vals) != 2:
                raise ValueError("'lt' requires 2 arguments")
            return 1.0 if vals[0] < vals[1] else 0.0
        if op == "gt":
            if len(vals) != 2:
                raise ValueError("'gt' requires 2 arguments")
            return 1.0 if vals[0] > vals[1] else 0.0
        if op == "le":
            if len(vals) != 2:
                raise ValueError("'le' requires 2 arguments")
            return 1.0 if vals[0] <= vals[1] else 0.0
        if op == "ge":
            if len(vals) != 2:
                raise ValueError("'ge' requires 2 arguments")
            return 1.0 if vals[0] >= vals[1] else 0.0
        if op == "=":
            if len(vals) != 2:
                raise ValueError("'=' requires 2 arguments")
            return 1.0 if vals[0] == vals[1] else 0.0
        raise ValueError(f"Unsupported S-exp operator: {op!r}")

    assert isinstance(node, str)
    if node.startswith('"') and node.endswith('"'):
        inner = node[1:-1].strip()
        try:
            num = float(inner)
        except ValueError as exc:
            raise ValueError(f"Non-numeric string literal in formula: {node!r}") from exc
        if not math.isfinite(num):
            raise ValueError("Non-finite numeric literal")
        return num
    try:
        num = float(node)
    except ValueError:
        return _lookup_formula_var(node, env)
    if not math.isfinite(num):
        raise ValueError("Non-finite numeric literal")
    return num


_MATH_TOKEN_RE = re.compile(
    r"\s*(?:(\d+(?:\.\d+)?)|([A-Za-z_][A-Za-z0-9_]*)|([+\-*/^(),]))"
)


def _tokenize_math(expr: str) -> list[tuple[str, str]]:
    tokens: list[tuple[str, str]] = []
    pos = 0
    n = len(expr)
    while pos < n:
        if expr[pos].isspace():
            pos += 1
            continue
        m = _MATH_TOKEN_RE.match(expr, pos)
        if not m:
            raise ValueError(f"Disallowed syntax near {expr[pos : pos + 16]!r}")
        if m.group(1) is not None:
            tokens.append(("NUM", m.group(1)))
        elif m.group(2) is not None:
            tokens.append(("IDENT", m.group(2)))
        else:
            tokens.append(("SYM", m.group(3)))
        if len(tokens) > _MAX_TOKENS:
            raise ValueError("Formula exceeds maximum token limit")
        pos = m.end()
    return tokens


class _MathParser:
    """Recursive-descent evaluator for safe infix math expressions."""

    def __init__(self, tokens: list[tuple[str, str]], env: dict[str, float]) -> None:
        self.tokens = tokens
        self.env = env
        self.pos = 0

    def peek(self) -> tuple[str, str] | None:
        return self.tokens[self.pos] if self.pos < len(self.tokens) else None

    def consume(self) -> tuple[str, str]:
        tok = self.tokens[self.pos]
        self.pos += 1
        return tok

    def parse(self) -> float:
        if not self.tokens:
            raise ValueError("Empty math expression")
        val = self._parse_add(0)
        if self.pos != len(self.tokens):
            raise ValueError(f"Unexpected trailing token {self.tokens[self.pos]!r}")
        if not math.isfinite(val):
            raise ValueError("Non-finite formula result")
        return float(val)

    def _check_depth(self, depth: int) -> None:
        if depth > _MAX_FORMULA_DEPTH:
            raise ValueError("Math formula exceeds maximum nesting depth")

    def _parse_add(self, depth: int) -> float:
        self._check_depth(depth)
        val = self._parse_mul(depth)
        while (tok := self.peek()) is not None and tok in (("SYM", "+"), ("SYM", "-")):
            self.consume()
            rhs = self._parse_mul(depth)
            val = val + rhs if tok[1] == "+" else val - rhs
        return val

    def _parse_mul(self, depth: int) -> float:
        self._check_depth(depth)
        val = self._parse_unary(depth)
        while (tok := self.peek()) is not None and tok in (("SYM", "*"), ("SYM", "/")):
            self.consume()
            rhs = self._parse_unary(depth)
            if tok[1] == "*":
                val = val * rhs
            else:
                if rhs == 0.0:
                    raise ValueError("Division by zero")
                val = val / rhs
        return val

    def _parse_unary(self, depth: int) -> float:
        self._check_depth(depth)
        tok = self.peek()
        if tok == ("SYM", "+"):
            self.consume()
            return self._parse_unary(depth + 1)
        if tok == ("SYM", "-"):
            self.consume()
            return -self._parse_unary(depth + 1)
        return self._parse_pow(depth)

    def _parse_pow(self, depth: int) -> float:
        self._check_depth(depth)
        base = self._parse_primary(depth)
        if self.peek() == ("SYM", "^"):
            self.consume()
            exp = self._parse_unary(depth + 1)
            return _safe_pow(base, exp)
        return base

    def _parse_primary(self, depth: int) -> float:
        self._check_depth(depth)
        tok = self.peek()
        if tok is None:
            raise ValueError("Unexpected end of math expression")
        kind, text = tok
        if kind == "NUM":
            self.consume()
            val = float(text)
            if not math.isfinite(val):
                raise ValueError("Non-finite literal")
            return val
        if kind == "IDENT":
            self.consume()
            if self.peek() == ("SYM", "("):
                low = text.lower()
                if low not in _MATH_FUNCS:
                    raise ValueError(f"Disallowed function call: {text!r}")
                self.consume()  # '('
                args: list[float] = []
                if self.peek() != ("SYM", ")"):
                    args.append(self._parse_add(depth + 1))
                    while self.peek() == ("SYM", ","):
                        self.consume()
                        args.append(self._parse_add(depth + 1))
                if self.peek() != ("SYM", ")"):
                    raise ValueError(f"Unclosed call to {text!r}")
                self.consume()
                return self._eval_func(low, args)
            return _lookup_formula_var(text, self.env)
        if kind == "SYM" and text == "(":
            self.consume()
            val = self._parse_add(depth + 1)
            if self.peek() != ("SYM", ")"):
                raise ValueError("Unclosed '(' in math expression")
            self.consume()
            return val
        raise ValueError(f"Unexpected token {tok!r} in math expression")

    @staticmethod
    def _eval_func(name: str, args: list[float]) -> float:
        if name == "pow":
            if len(args) != 2:
                raise ValueError("'pow' requires 2 arguments")
            return _safe_pow(args[0], args[1])
        if name == "floor":
            if len(args) != 1:
                raise ValueError("'floor' requires 1 argument")
            return float(math.floor(args[0]))
        if name == "ceil":
            if len(args) != 1:
                raise ValueError("'ceil' requires 1 argument")
            return float(math.ceil(args[0]))
        if name == "round":
            if len(args) == 1:
                return _safe_round(float(args[0]))
            if len(args) == 2:
                return _safe_round(float(args[0]), float(args[1]))
            raise ValueError("'round' requires 1 or 2 arguments")
        if name == "min":
            if not args:
                raise ValueError("'min' requires at least 1 argument")
            return float(min(args))
        if name == "max":
            if not args:
                raise ValueError("'max' requires at least 1 argument")
            return float(max(args))
        raise ValueError(f"Disallowed function: {name!r}")


_SEXP_DETECT_RE = re.compile(r"^\(\s*([A-Za-z_][A-Za-z0-9_.-]*|[+\-*/=])\s+")


def eval_sexp_formula(
    expr: str,
    level: int,
    *,
    hotm: int = 10,
    potm: int = 0,
    effective_level: int | None = None,
) -> float:
    """Safely evaluate a HOTM S-expression or math formula without Python eval()."""
    if not isinstance(expr, str) or not expr.strip():
        raise ValueError("Formula expression must be a non-empty string")
    if len(expr) > _MAX_FORMULA_LEN:
        raise ValueError(f"Formula expression exceeds max length {_MAX_FORMULA_LEN}")
    if isinstance(level, bool) or not isinstance(level, (int, float)) or not math.isfinite(float(level)):
        raise ValueError(f"Invalid level value: {level!r}")
    if isinstance(hotm, bool) or not isinstance(hotm, (int, float)) or not math.isfinite(float(hotm)):
        raise ValueError(f"Invalid hotm value: {hotm!r}")
    if isinstance(potm, bool) or not isinstance(potm, (int, float)) or not math.isfinite(float(potm)):
        raise ValueError(f"Invalid potm value: {potm!r}")

    if effective_level is None:
        eff = float(level)
    else:
        if (
            isinstance(effective_level, bool)
            or not isinstance(effective_level, (int, float))
            or not math.isfinite(float(effective_level))
        ):
            raise ValueError(f"Invalid effective_level value: {effective_level!r}")
        eff = float(effective_level)

    env: dict[str, float] = {
        "level": float(level),
        "level0": float(level),
        "hotm": float(hotm),
        "hotmlevel": float(hotm),
        "potm": float(potm),
        "effectivelevel": eff,
        "true": 1.0,
        "false": 0.0,
    }

    stripped = expr.strip()
    if stripped.startswith("(") and _SEXP_DETECT_RE.match(stripped):
        tokens = _tokenize_sexp(stripped)
        ast_node, next_pos = _parse_sexp_tokens(tokens, 0)
        if next_pos != len(tokens):
            raise ValueError("Unexpected trailing tokens in S-exp formula")
        res = _eval_sexp_ast(ast_node, env)
        if isinstance(res, list) or not math.isfinite(float(res)):
            raise ValueError("S-exp formula did not evaluate to a finite scalar")
        return float(res)

    math_tokens = _tokenize_math(stripped)
    return _MathParser(math_tokens, env).parse()


# ---------------------------------------------------------------------------
# Hybrid 0.28 Catalog Loader
# ---------------------------------------------------------------------------


def load_mining_catalog(instance_dir: Path | None = None) -> dict[str, Any]:
    """Load Mining 0.28 baseline catalog and overlay read-only modpack repo files when present."""
    perks: dict[str, dict[str, Any]] = {
        p["id"]: deepcopy(p) for p in _DEFAULT_HOTM_PERKS
    }
    fossils: dict[str, dict[str, Any]] = {
        f["id"]: deepcopy(f) for f in _FOSSILS_028
    }
    catalog: dict[str, Any] = {
        "sources": ["embedded_0.28"],
        "hotm_max_tier": HOTM_MAX_TIER,
        "hotm_max_xp": HOTM_MAX_XP,
        "hotm_perk_count": HOTM_PERK_COUNT,
        "hotm_xp": list(HOTM_XP),
        "hotm_perks": perks,
        "hotm_archetypes": deepcopy(_HOTM_ARCHETYPES),
        "fossils": fossils,
        "fossil_sb_xp_each": FOSSIL_SB_XP_EACH,
        "fossil_total_sb_xp": FOSSIL_TOTAL_SB_XP,
        "fossil_powder_each": FOSSIL_POWDER_EACH,
        "fossil_all_bonus_powder": FOSSIL_ALL_BONUS_POWDER,
        "frozen_corpses": deepcopy(list(_FROZEN_CORPSES_028)),
        "corpse_spawn_rules": {
            "base_min": CORPSE_SPAWN_BASE_MIN,
            "base_max": CORPSE_SPAWN_BASE_MAX,
            "max_with_upgrades": CORPSE_SPAWN_MAX_UPGRADED,
            "note": "1-3 Frozen Corpses base per Mineshaft; 4 max with Dead Man's Chest + Blue Cheese Goblin Omelette.",
        },
        "corpse_milestones": deepcopy(_DEFAULT_CORPSE_MILESTONES),
        "drill_ladder": deepcopy(list(_DRILL_LADDER)),
        "armor_ladder": deepcopy(list(_ARMOR_LADDER)),
        "drill_parts_ladder": deepcopy(_DRILL_PARTS_LADDER),
        "equipment_ladder": deepcopy(list(_MINING_EQUIPMENT_LADDER)),
        "gemstones": {},
        "gemstone_costs": {},
        "golemforge": {
            "chapters": GOLEMFORGE_CHAPTERS,
            "tasks": GOLEMFORGE_TASKS,
            "sb_xp_total": GOLEMFORGE_SB_XP,
            "collection_id": "COPPER_INGOT",
            "collection_max_tier": COPPER_COLLECTION_MAX_TIER,
            "api_blind_disclaimer": API_BLIND_DISCLAIMER,
        },
    }

    if instance_dir is None:
        return catalog

    # NOTE: Explicitly NEVER treat shrepo/constants/FrozenCorpses.json as loot data (coords only).
    hl_path = mc_local.resolve_modpack_repo_file(
        instance_dir,
        "skyhanni/neurepo/constants/hotmlayout.json",
        "constants/hotmlayout.json",
    )
    hl_raw = _read_json_file(hl_path)
    if isinstance(hl_raw, dict):
        hl_hotm = hl_raw.get("hotm")
        hl_perks = hl_hotm.get("perks") if isinstance(hl_hotm, dict) else None
        if isinstance(hl_perks, dict) and hl_perks:
            catalog["sources"].append("neurepo/constants/hotmlayout.json")
            for pid, raw_entry in hl_perks.items():
                if not isinstance(raw_entry, dict):
                    continue
                perk_id = str(pid or "").strip()
                if not perk_id:
                    continue
                raw_y = raw_entry.get("y")
                tier_val = (10 - int(raw_y)) if isinstance(raw_y, int) and not isinstance(raw_y, bool) and 0 <= raw_y <= 9 else None
                raw_x = raw_entry.get("x")
                x_val = int(raw_x) if isinstance(raw_x, int) and not isinstance(raw_x, bool) else 0
                raw_max = raw_entry.get("maxLevel")
                max_lvl = _safe_nonneg_int(raw_max, 1) or 1
                raw_cost = str(raw_entry.get("cost") or "").strip()
                raw_powder = str(raw_entry.get("powder") or "").strip().upper()

                existing = perks.get(perk_id, {"id": perk_id, "type": "PERK", "cost_style": "sexp"})
                if tier_val is not None:
                    existing["tier"] = tier_val
                existing["x"] = x_val
                existing["name"] = str(raw_entry.get("name") or existing.get("name") or perk_id)
                existing["max_level"] = max_lvl

                if perk_id == "daily_grind":
                    # Fix hotmlayout.json 0-powder bug (erroneous GLACITE tag)
                    existing["powder"] = "NONE"
                    existing["cost_formula"] = "0"
                    existing["cost_style"] = "math"
                    existing["type"] = "UNLEVELABLE"
                elif raw_cost in ("", "0"):
                    existing["powder"] = "NONE"
                    existing["cost_formula"] = "0"
                    existing["cost_style"] = "math"
                else:
                    if perk_id == "core_of_the_mountain":
                        existing["powder"] = "VARIES"
                        # Keep corrected embedded Lv 6->7 (500k) cost_formula
                    else:
                        if raw_powder in ("MITHRIL", "GEMSTONE", "GLACITE"):
                            existing["powder"] = raw_powder
                        existing["cost_formula"] = raw_cost
                        existing["cost_style"] = "sexp"
                perks[perk_id] = existing

    hm_path = mc_local.resolve_modpack_repo_file(
        instance_dir,
        "meowdding-repo-cache/mining/hotm.json",
        "mining/hotm.json",
    )
    hm_raw = _read_json_file(hm_path)
    if isinstance(hm_raw, list) and hm_raw:
        catalog["sources"].append("meowdding-repo-cache/mining/hotm.json")
        for entry in hm_raw:
            if not isinstance(entry, dict):
                continue
            perk_id = str(entry.get("id") or "").strip()
            if not perk_id:
                continue
            existing = perks.get(perk_id, {"id": perk_id})
            ptype = str(entry.get("type") or existing.get("type") or "PERK").upper()
            loc = entry.get("location")
            if isinstance(loc, list) and len(loc) == 2:
                lx, ly = loc[0], loc[1]
                if isinstance(lx, int) and not isinstance(lx, bool):
                    existing["x"] = lx
                if isinstance(ly, int) and not isinstance(ly, bool) and 0 <= ly <= 9:
                    existing["tier"] = ly + 1
            if entry.get("name"):
                existing["name"] = str(entry["name"])
            if entry.get("max_level") is not None:
                existing["max_level"] = max(1, _safe_nonneg_int(entry.get("max_level"), 1))
            existing["type"] = ptype

            if perk_id == "daily_grind" or ptype in ("UNLEVELABLE", "ABILITY"):
                existing["powder"] = "NONE"
                existing["cost_formula"] = "0"
                existing["cost_style"] = "math"
            else:
                cost_obj = entry.get("cost")
                if isinstance(cost_obj, dict) and str(cost_obj.get("kind") or "").upper() in ("MITHRIL", "GEMSTONE", "GLACITE"):
                    existing["powder"] = str(cost_obj["kind"]).upper()
                cf = entry.get("cost_formula")
                if isinstance(cf, str) and cf.strip():
                    existing["cost_formula"] = cf.strip()
                    existing["cost_style"] = "math"
            if entry.get("reward_formula") is not None:
                existing["reward_formula"] = entry.get("reward_formula")
            perks[perk_id] = existing

    fossils_path = mc_local.resolve_modpack_repo_file(
        instance_dir,
        "meowdding-repo-cache/pv/fossils.json",
        "pv/fossils.json",
    )
    fossils_raw = _read_json_file(fossils_path)
    if isinstance(fossils_raw, dict) and fossils_raw:
        catalog["sources"].append("meowdding-repo-cache/pv/fossils.json")
        for fid, fobj in fossils_raw.items():
            canon = _FOSSIL_ALIASES.get(str(fid or "").strip().upper())
            if canon and isinstance(fobj, dict) and canon in fossils:
                if fobj.get("name"):
                    fossils[canon]["name"] = str(fobj["name"])
                if fobj.get("pet"):
                    fossils[canon]["pet"] = str(fobj["pet"]).upper()

    cm_path = mc_local.resolve_modpack_repo_file(
        instance_dir,
        "meowdding-repo-cache/pv/corpse_milestones.json",
        "pv/corpse_milestones.json",
    )
    cm_raw = _read_json_file(cm_path)
    if isinstance(cm_raw, dict) and isinstance(cm_raw.get("milestones"), list):
        catalog["sources"].append("meowdding-repo-cache/pv/corpse_milestones.json")
        catalog["corpse_milestones"] = {
            "max_milestone": _safe_nonneg_int(cm_raw.get("max_milestone"), len(cm_raw["milestones"])),
            "milestones": [
                {str(k).lower(): _safe_nonneg_int(v, 0) for k, v in m.items()}
                for m in cm_raw["milestones"]
                if isinstance(m, dict)
            ],
        }

    gems_path = mc_local.resolve_modpack_repo_file(
        instance_dir,
        "skyhanni/neurepo/constants/gemstones.json",
        "constants/gemstones.json",
    )
    gems_raw = _read_json_file(gems_path)
    if isinstance(gems_raw, dict):
        catalog["sources"].append("neurepo/constants/gemstones.json")
        catalog["gemstones"] = gems_raw

    gemcosts_path = mc_local.resolve_modpack_repo_file(
        instance_dir,
        "skyhanni/neurepo/constants/gemstonecosts.json",
        "constants/gemstonecosts.json",
    )
    gemcosts_raw = _read_json_file(gemcosts_path)
    if isinstance(gemcosts_raw, dict):
        catalog["sources"].append("neurepo/constants/gemstonecosts.json")
        catalog["gemstone_costs"] = gemcosts_raw

    return catalog


# ---------------------------------------------------------------------------
# Helpers for profile inspection & pricing
# ---------------------------------------------------------------------------


def _extract_powder_bucket(hotm: dict[str, Any], key: str) -> dict[str, int]:
    raw = hotm.get(key)
    if not isinstance(raw, dict):
        return {"available": 0, "spent": 0, "total": 0}
    avail = _safe_nonneg_int(raw.get("available"), 0)
    spent = _safe_nonneg_int(raw.get("spent"), 0)
    total = max(_safe_nonneg_int(raw.get("total"), 0), avail + spent)
    return {"available": avail, "spent": spent, "total": total}


def _safe_buy_price(prices: Any, item_id: str, buy_mode: str) -> float | None:
    if prices is None or not hasattr(prices, "buy_price"):
        return None
    val, _src = prices.buy_price(item_id, mode=buy_mode)
    if val is None or isinstance(val, bool):
        return None
    try:
        num = float(val)
    except (TypeError, ValueError):
        return None
    return num if math.isfinite(num) and num > 0 else None


def _build_corpse_rows(
    catalog: dict[str, Any],
    corpses_looted: dict[str, int],
    *,
    prices: Any = None,
    ironman: bool = False,
    buy_mode: str = "instant",
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for c in catalog["frozen_corpses"]:
        cid = c["id"]
        key_id = c.get("key_id")
        looted = _safe_nonneg_int(corpses_looted.get(cid), 0)
        if key_id is None:
            key_buy_price: float | None = 0.0
            roi_note = "Free (no key); always loot for Glacite Powder & corpse milestones."
        elif ironman:
            key_buy_price = None
            roi_note = c["ironman_key_note"]
        else:
            key_buy_price = _safe_buy_price(prices, key_id, buy_mode)
            if cid == "vanguard":
                roi_note = "Fairy Mineshaft only (FAIR_1); high-variance jackpot (Shattered Locket / +1 Fairy Soul)."
            else:
                roi_note = "Compare BZ key cost vs Glacite Powder + Refined Umber/Tungsten + Suspicious Scrap drops."
        rows.append(
            {
                "id": cid,
                "name": c["name"],
                "key_id": key_id,
                "key_name": c["key_name"],
                "mineshaft_scope": c["mineshaft_scope"],
                "looted": looted,
                "key_buy_price": key_buy_price,
                "key_roi_note": roi_note,
                "ironman_key_note": c["ironman_key_note"],
                "loot_highlights": list(c["loot_highlights"]),
            }
        )
    return rows


def _compute_corpse_milestone_progress(
    catalog: dict[str, Any], corpses_looted: dict[str, int]
) -> dict[str, Any]:
    cm = catalog.get("corpse_milestones") or _DEFAULT_CORPSE_MILESTONES
    milestones = cm.get("milestones") or []
    completed = 0
    next_req: dict[str, int] | None = None
    for idx, req in enumerate(milestones, start=1):
        if not isinstance(req, dict):
            continue
        met = all(_safe_nonneg_int(corpses_looted.get(k), 0) >= _safe_nonneg_int(v, 0) for k, v in req.items())
        if met:
            completed = idx
        elif next_req is None:
            next_req = {
                str(k): max(0, _safe_nonneg_int(v, 0) - _safe_nonneg_int(corpses_looted.get(k), 0))
                for k, v in req.items()
            }
    return {
        "current_milestone": completed,
        "max_milestone": _safe_nonneg_int(cm.get("max_milestone"), len(milestones)),
        "next_missing": next_req,
    }


def _read_skyhanni_mining_supplement(
    detail: dict[str, Any] | None, instance_dir: Path | None
) -> dict[str, Any]:
    if instance_dir is None or not isinstance(detail, dict):
        return {}
    meta = detail.get("meta") if isinstance(detail.get("meta"), dict) else {}
    uuid = str(meta.get("uuid") or "").strip()
    pname = str(meta.get("profile_name") or "").strip()
    if not uuid or not pname:
        return {}
    sec = mc_local.read_skyhanni_profile_section(instance_dir, uuid, pname, "mining")
    if not isinstance(sec, dict) or not sec:
        return {}
    out: dict[str, Any] = {}
    exc = sec.get("fossilExcavatorProfitTracker")
    if isinstance(exc, dict):
        out["fossil_excavator_times"] = _safe_nonneg_int(exc.get("timesExcavated"), 0)
        out["glacite_powder_gained"] = _safe_nonneg_int(exc.get("glacitePowderGained"), 0)
        out["fossil_dust_gained"] = _safe_nonneg_int(exc.get("fossilDustGained"), 0)
    return out


# ---------------------------------------------------------------------------
# Glacite Inspect
# ---------------------------------------------------------------------------


def build_glacite_inspect(
    detail: dict | None,
    instance_dir: Path | None = None,
    *,
    prices: Any = None,
    ironman: bool = False,
    buy_mode: str = "instant",
) -> dict[str, Any]:
    """Build structured Glacite Tunnels, Fossils, Frozen Corpses, and Golemforge inspect state."""
    if buy_mode not in ("instant", "order"):
        raise ValueError(f"Unsupported buy_mode: {buy_mode!r}")

    catalog = load_mining_catalog(instance_dir)
    d = detail if isinstance(detail, dict) else {}
    hotm = d.get("hotm") if isinstance(d.get("hotm"), dict) else {}
    glacite = d.get("glacite") if isinstance(d.get("glacite"), dict) else {}
    collections = d.get("collections") if isinstance(d.get("collections"), dict) else {}

    hotm_tier = _safe_nonneg_int(hotm.get("tier"), 0)
    hotm_xp = _safe_nonneg_float(hotm.get("xp"), 0.0)
    glacite_powder = _extract_powder_bucket(hotm, "glacite_powder")

    raw_donated = glacite.get("fossils_donated")
    donated_set: set[str] = set()
    if isinstance(raw_donated, (list, tuple, set)):
        for entry in raw_donated:
            canon = _FOSSIL_ALIASES.get(str(entry or "").strip().upper())
            if canon:
                donated_set.add(canon)

    fossil_rows: list[dict[str, Any]] = []
    missing_fossils: list[dict[str, Any]] = []
    for fid, fobj in catalog["fossils"].items():
        donated = fid in donated_set
        row = {**fobj, "donated": donated}
        fossil_rows.append(row)
        if not donated:
            missing_fossils.append(row)

    donated_count = len(donated_set)
    sb_xp_earned = donated_count * FOSSIL_SB_XP_EACH
    sb_xp_remaining = FOSSIL_TOTAL_SB_XP - sb_xp_earned
    powder_from_donations = donated_count * FOSSIL_POWDER_EACH + (
        FOSSIL_ALL_BONUS_POWDER if donated_count == len(catalog["fossils"]) else 0
    )

    raw_corpses = glacite.get("corpses_looted")
    corpses_looted = (
        {str(k).strip().lower(): _safe_nonneg_int(v, 0) for k, v in raw_corpses.items()}
        if isinstance(raw_corpses, dict)
        else {}
    )
    corpse_rows = _build_corpse_rows(
        catalog, corpses_looted, prices=prices, ironman=ironman, buy_mode=buy_mode
    )
    mineshafts_entered = _safe_nonneg_int(glacite.get("mineshafts_entered"), 0)

    copper_raw = collections.get("COPPER_INGOT")
    copper_info = {
        "amount": _safe_nonneg_int(copper_raw.get("amount"), 0) if isinstance(copper_raw, dict) else 0,
        "tier": _safe_nonneg_int(copper_raw.get("tier"), 0) if isinstance(copper_raw, dict) else 0,
        "max_tier": COPPER_COLLECTION_MAX_TIER,
    }

    glacite_unlocked = (
        hotm_tier >= 7
        or glacite_powder["total"] > 0
        or mineshafts_entered > 0
        or donated_count > 0
        or sum(c["looted"] for c in corpse_rows) > 0
    )
    early_profile = hotm_tier < 7 or glacite_powder["total"] == 0
    unlock_checklist = list(_LOCKED_MINING_CHECKLIST) if early_profile else []

    return {
        "ironman": bool(ironman),
        "glacite_unlocked": glacite_unlocked,
        "early_profile": early_profile,
        "hotm_tier": hotm_tier,
        "hotm_xp": hotm_xp,
        "hotm_max_tier": HOTM_MAX_TIER,
        "hotm_max_xp": HOTM_MAX_XP,
        "glacite_powder": glacite_powder,
        "mineshafts_entered": mineshafts_entered,
        "fossil_dust": _safe_nonneg_int(glacite.get("fossil_dust"), 0),
        "fossils": {
            "donated": sorted(donated_set),
            "donated_count": donated_count,
            "total_count": len(catalog["fossils"]),
            "sb_xp_earned": sb_xp_earned,
            "sb_xp_remaining": sb_xp_remaining,
            "sb_xp_total": FOSSIL_TOTAL_SB_XP,
            "powder_from_donations": powder_from_donations,
            "missing": missing_fossils,
            "rows": fossil_rows,
        },
        "corpses": {
            "rows": corpse_rows,
            "total_looted": sum(c["looted"] for c in corpse_rows),
            "spawn_rules": dict(catalog["corpse_spawn_rules"]),
            "milestones": _compute_corpse_milestone_progress(catalog, corpses_looted),
        },
        "crystals": dict(glacite.get("crystals")) if isinstance(glacite.get("crystals"), dict) else {},
        "biomes": dict(glacite.get("biomes")) if isinstance(glacite.get("biomes"), dict) else {},
        "golemforge": {
            **catalog["golemforge"],
            "copper_ingot": copper_info,
        },
        "api_blind_disclaimer": API_BLIND_DISCLAIMER,
        "unlock_checklist": unlock_checklist,
        "skyhanni_supplement": _read_skyhanni_mining_supplement(detail, instance_dir),
        "catalog_sources": list(catalog["sources"]),
    }


def format_glacite_inspect(insp: dict[str, Any], flt: str | None = None) -> str:
    """Format Glacite Tunnels / Fossils / Frozen Corpses / Golemforge inspect text."""
    mode_tag = "IRONMAN" if insp.get("ironman") else "NORMAL"
    gp = insp.get("glacite_powder") or {}
    lines: list[str] = [
        f"=== Glacite Tunnels ({mode_tag} | HOTM {insp.get('hotm_tier', 0)}/{insp.get('hotm_max_tier', 10)} | "
        f"Glacite Powder {gp.get('available', 0):,} avail / {gp.get('total', 0):,} total) ===",
        f"Mineshafts Entered: {insp.get('mineshafts_entered', 0):,} | Fossil Dust: {insp.get('fossil_dust', 0):,}",
    ]
    if insp.get("unlock_checklist"):
        lines.append("Early-Profile Mining / Glacite Unlock Checklist:")
        for step in insp["unlock_checklist"]:
            lines.append(f"  - {step}")

    f = insp.get("fossils") or {}
    lines.append(
        f"Fossils: {f.get('donated_count', 0)}/{f.get('total_count', 8)} donated | "
        f"SB XP: {f.get('sb_xp_earned', 0)}/{f.get('sb_xp_total', 80)} "
        f"({f.get('sb_xp_remaining', 80)} SB XP remaining, 10 SB XP + 30k Glacite Powder each)"
    )
    for row in f.get("rows") or []:
        if flt and flt.lower() not in f"{row['id']} {row['name']} {row['pet']}".lower():
            continue
        mark = "DONE" if row.get("donated") else "MISSING"
        lines.append(f"  - [{mark}] {row['name']} ({row['pet']} pet, +{row['sb_xp']} SB XP)")

    c = insp.get("corpses") or {}
    sr = c.get("spawn_rules") or {}
    ms = c.get("milestones") or {}
    lines.append(
        f"Frozen Corpses (Spawn: {sr.get('base_min', 1)}-{sr.get('base_max', 3)} base / "
        f"{sr.get('max_with_upgrades', 4)} max | Milestone {ms.get('current_milestone', 0)}/{ms.get('max_milestone', 7)}):"
    )
    for row in c.get("rows") or []:
        if flt and flt.lower() not in f"{row['id']} {row['name']} {row.get('key_id') or ''}".lower():
            continue
        if row.get("key_id") is None:
            key_str = "Free"
        elif insp.get("ironman"):
            key_str = f"{row['key_name']} (Ironman: {row['ironman_key_note']})"
        elif row.get("key_buy_price") is None:
            key_str = f"{row['key_name']} (BZ price unavailable; {row['ironman_key_note']})"
        else:
            key_str = f"{row['key_name']} ({sb_prices.fmt_coins(row['key_buy_price'])} BZ)"
        lines.append(
            f"  - {row['name']} [{row['mineshaft_scope']}]: {row['looted']:,} looted | {key_str}"
        )

    gf = insp.get("golemforge") or {}
    cu = gf.get("copper_ingot") or {}
    lines.append(
        f"Golemforge (0.28): {gf.get('chapters', 3)} chapters / {gf.get('tasks', 19)} tasks = "
        f"{gf.get('sb_xp_total', 30)} SB XP | COPPER_INGOT Tier {cu.get('tier', 0)}/{cu.get('max_tier', 9)} ({cu.get('amount', 0):,})"
    )
    lines.append(f"Disclaimer: {insp.get('api_blind_disclaimer', API_BLIND_DISCLAIMER)}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# HOTM Planner
# ---------------------------------------------------------------------------


def _next_perk_powder_cost(
    perk: dict[str, Any], cur_level: int, *, hotm_tier: int
) -> tuple[str, int | None]:
    max_lvl = _safe_nonneg_int(perk.get("max_level"), 1)
    if cur_level >= max_lvl:
        return (str(perk.get("powder") or "NONE"), None)
    pid = perk.get("id")
    if pid == "daily_grind" or perk.get("type") in ("UNLEVELABLE", "ABILITY"):
        return ("NONE", 0)
    formula = str(perk.get("cost_formula") or "0").strip()
    if not formula or formula == "0":
        return ("NONE", 0)

    style = str(perk.get("cost_style") or "math")
    if pid == "core_of_the_mountain":
        powder = "MITHRIL" if cur_level < 3 else ("GEMSTONE" if cur_level < 7 else "GLACITE")
        arg_lvl = cur_level if style == "sexp" else cur_level + 1
    else:
        powder = str(perk.get("powder") or "NONE")
        arg_lvl = cur_level if style == "sexp" else cur_level + 1

    val = eval_sexp_formula(formula, arg_lvl, hotm=hotm_tier)
    return (powder, max(0, int(math.floor(val))))


def compute_hotm_plan(
    detail: dict | None,
    *,
    goal: str = "powder",
    top: int = 15,
    instance_dir: Path | None = None,
) -> dict[str, Any]:
    """Plan HOTM 10 perk priorities and powder upgrades for powder, gemstone, or glacite."""
    goal_norm = str(goal or "").strip().lower()
    if goal_norm not in ("powder", "gemstone", "glacite"):
        raise ValueError(f"Unsupported HOTM goal {goal!r}; expected powder|gemstone|glacite")
    if top is None or isinstance(top, bool) or not isinstance(top, int) or top < 0:
        raise ValueError(f"top must be >= 0, got {top!r}")
    top_n = top

    catalog = load_mining_catalog(instance_dir)
    d = detail if isinstance(detail, dict) else {}
    hotm = d.get("hotm") if isinstance(d.get("hotm"), dict) else {}

    hotm_tier = _safe_nonneg_int(hotm.get("tier"), 0)
    hotm_xp = _safe_nonneg_float(hotm.get("xp"), 0.0)
    xp_to_max = max(0.0, float(HOTM_MAX_XP) - hotm_xp)
    next_tier_xp = float(HOTM_XP[hotm_tier]) if hotm_tier < HOTM_MAX_TIER else float(HOTM_MAX_XP)

    powders = {
        "MITHRIL": _extract_powder_bucket(hotm, "mithril_powder"),
        "GEMSTONE": _extract_powder_bucket(hotm, "gemstone_powder"),
        "GLACITE": _extract_powder_bucket(hotm, "glacite_powder"),
    }
    raw_nodes = hotm.get("nodes") if isinstance(hotm.get("nodes"), dict) else {}
    nodes = {str(k): _safe_nonneg_int(v, 0) for k, v in raw_nodes.items()}
    raw_toggles = hotm.get("toggles") if isinstance(hotm.get("toggles"), dict) else {}

    perks = catalog["hotm_perks"]
    recs: list[dict[str, Any]] = []
    archetype = catalog["hotm_archetypes"][goal_norm]
    for rank, (pid, reason) in enumerate(archetype, start=1):
        perk = perks.get(pid)
        if not perk:
            continue
        cur_lvl = min(nodes.get(pid, 0), _safe_nonneg_int(perk.get("max_level"), 1))
        max_lvl = _safe_nonneg_int(perk.get("max_level"), 1)
        ptype, next_cost = _next_perk_powder_cost(perk, cur_lvl, hotm_tier=hotm_tier)
        ptier = _safe_nonneg_int(perk.get("tier"), 1)
        unlocked = hotm_tier >= ptier
        avail = powders.get(ptype, {}).get("available", 0) if ptype in powders else 0
        affordable = bool(
            unlocked
            and next_cost is not None
            and (ptype == "NONE" or avail >= next_cost)
        )
        disabled = raw_toggles.get(pid) is False or raw_toggles.get(f"toggle_{pid}") is False
        recs.append(
            {
                "rank": rank,
                "id": pid,
                "name": perk["name"],
                "tier": ptier,
                "type": perk.get("type", "PERK"),
                "current_level": cur_lvl,
                "max_level": max_lvl,
                "maxed": cur_lvl >= max_lvl,
                "powder": ptype,
                "next_cost": next_cost,
                "unlocked_by_hotm": unlocked,
                "affordable_now": affordable,
                "disabled": disabled,
                "reason": reason,
            }
        )

    glacite_total = powders["GLACITE"]["total"]
    early_profile = hotm_tier < 7 or glacite_total == 0
    unlock_checklist = list(_LOCKED_MINING_CHECKLIST) if early_profile else []

    limit = None if top_n == 0 else top_n
    return {
        "goal": goal_norm,
        "hotm_tier": hotm_tier,
        "hotm_xp": hotm_xp,
        "hotm_max_tier": HOTM_MAX_TIER,
        "hotm_max_xp": HOTM_MAX_XP,
        "hotm_perk_count": len(perks),
        "next_tier_xp": next_tier_xp,
        "xp_to_max": xp_to_max,
        "selected_ability": str(hotm.get("selected_ability") or "None"),
        "tokens_spent": _safe_nonneg_int(hotm.get("tokens_spent"), 0),
        "powders": powders,
        "early_profile": early_profile,
        "unlock_checklist": unlock_checklist,
        "recommendations": recs[:limit] if limit is not None else recs,
        "api_blind_disclaimer": API_BLIND_DISCLAIMER,
        "catalog_sources": list(catalog["sources"]),
    }


def format_hotm_plan(res: dict[str, Any]) -> str:
    """Format HOTM 10 plan for human-readable output."""
    lines: list[str] = [
        f"=== HOTM Plan ({res.get('goal', 'powder').upper()} | HOTM {res.get('hotm_tier', 0)}/{res.get('hotm_max_tier', 10)} | "
        f"{int(res.get('hotm_xp', 0)):,}/{res.get('hotm_max_xp', HOTM_MAX_XP):,} XP | {res.get('hotm_perk_count', 46)} perks) ===",
        f"Ability: {res.get('selected_ability', 'None')} | XP to HOTM 10: {int(res.get('xp_to_max', 0)):,}",
    ]
    powders = res.get("powders") or {}
    lines.append(
        "Powders (avail / total): "
        + ", ".join(
            f"{k.title()} {v.get('available', 0):,}/{v.get('total', 0):,}"
            for k, v in powders.items()
        )
    )
    if res.get("unlock_checklist"):
        lines.append("Early-Profile Unlock Checklist:")
        for step in res["unlock_checklist"]:
            lines.append(f"  - {step}")
    lines.append("Prioritized Perks:")
    for r in res.get("recommendations") or []:
        if r.get("maxed"):
            cost_str = "MAXED"
        elif r.get("next_cost") == 0 or r.get("powder") == "NONE":
            cost_str = "0 powder"
        else:
            cost_str = f"{r.get('next_cost', 0):,} {r.get('powder', '')}"
        flags: list[str] = []
        if not r.get("unlocked_by_hotm"):
            flags.append(f"LOCKED(HOTM {r['tier']})")
        elif r.get("affordable_now") and not r.get("maxed"):
            flags.append("AFFORDABLE")
        if r.get("disabled"):
            flags.append("DISABLED")
        flag_str = f" [{' | '.join(flags)}]" if flags else ""
        lines.append(
            f"  {r['rank']}. {r['name']} (T{r['tier']}) Lv {r['current_level']}/{r['max_level']} | Next: {cost_str}{flag_str} — {r['reason']}"
        )
    lines.append(f"Disclaimer: {res.get('api_blind_disclaimer', API_BLIND_DISCLAIMER)}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Mining Gear Ladder & Corpse Key Planner
# ---------------------------------------------------------------------------


def _iter_all_gear_items(detail: dict[str, Any]) -> list[tuple[dict[str, Any], str]]:
    gear = detail.get("gear") if isinstance(detail.get("gear"), dict) else {}
    out: list[tuple[dict[str, Any], str]] = []
    for key in ("inventory", "armor", "equipment", "wardrobe", "equipment_wardrobe", "ender_chest", "personal_vault"):
        entries = gear.get(key)
        if isinstance(entries, list):
            for it in entries:
                if isinstance(it, dict) and it.get("id"):
                    out.append((it, key))
    bps = gear.get("backpacks")
    if isinstance(bps, dict):
        for slot, items in sorted(bps.items(), key=lambda kv: str(kv[0])):
            if isinstance(items, list):
                for it in items:
                    if isinstance(it, dict) and it.get("id"):
                        out.append((it, f"backpack:{slot}"))
    return out


def _best_gem_quality(gems: dict[str, Any], slot_prefix: str) -> str | None:
    order = {"ROUGH": 1, "FLAWED": 2, "FINE": 3, "FLAWLESS": 4, "PERFECT": 5}
    best_q = None
    best_rank = 0
    for k, v in gems.items():
        if str(k).upper().startswith(slot_prefix.upper()):
            q = str(v or "").strip().upper()
            r = order.get(q, 0)
            if r > best_rank:
                best_rank = r
                best_q = q
    return best_q


def compute_mining_gear_plan(
    detail: dict | None,
    prices: Any,
    *,
    ironman: bool = False,
    buy_mode: str = "instant",
    top: int = 12,
    instance_dir: Path | None = None,
) -> dict[str, Any]:
    """Evaluate owned mining drills, armor, drill parts, gemstone chambers/gems, and corpse keys."""
    if buy_mode not in ("instant", "order"):
        raise ValueError(f"Unsupported buy_mode: {buy_mode!r}")
    if top is None or isinstance(top, bool) or not isinstance(top, int) or top < 0:
        raise ValueError(f"top must be >= 0, got {top!r}")
    top_n = top

    catalog = load_mining_catalog(instance_dir)
    d = detail if isinstance(detail, dict) else {}
    hotm = d.get("hotm") if isinstance(d.get("hotm"), dict) else {}
    glacite = d.get("glacite") if isinstance(d.get("glacite"), dict) else {}
    collections = d.get("collections") if isinstance(d.get("collections"), dict) else {}

    hotm_tier = _safe_nonneg_int(hotm.get("tier"), 0)
    glacite_powder = _extract_powder_bucket(hotm, "glacite_powder")
    early_profile = hotm_tier < 7 or glacite_powder["total"] == 0
    unlock_checklist = list(_LOCKED_MINING_CHECKLIST) if early_profile else []

    all_items = _iter_all_gear_items(d)
    by_id: dict[str, tuple[dict[str, Any], str]] = {}
    for it, loc in all_items:
        iid = str(it.get("id") or "").strip().upper()
        if iid and iid not in by_id:
            by_id[iid] = (it, loc)

    # Detect best owned drill/tool on the ladder
    owned_drill: dict[str, Any] | None = None
    best_drill_tier = 0
    for d_entry in catalog["drill_ladder"]:
        did = d_entry["id"]
        if did in by_id:
            it, loc = by_id[did]
            raw_dp = it.get("drill_parts") if isinstance(it.get("drill_parts"), dict) else {}
            dp_clean = {str(k): str(v).upper() for k, v in raw_dp.items() if v}
            raw_gems = it.get("gems") if isinstance(it.get("gems"), dict) else {}
            if d_entry["tier"] >= best_drill_tier:
                best_drill_tier = d_entry["tier"]
                owned_drill = {
                    "id": did,
                    "name": d_entry["name"],
                    "tier": d_entry["tier"],
                    "location": loc,
                    "drill_parts": dp_clean,
                    "gems": dict(raw_gems),
                }

    # Detect owned mining armor pieces
    armor_ids = {p for aset in catalog["armor_ladder"] for p in aset["pieces"]}
    owned_armor: list[dict[str, Any]] = []
    highest_armor_tier = 0
    for aset in catalog["armor_ladder"]:
        for pid in aset["pieces"]:
            if pid in by_id:
                it, loc = by_id[pid]
                raw_gems = it.get("gems") if isinstance(it.get("gems"), dict) else {}
                arm_entry: dict[str, Any] = {
                    "id": pid,
                    "set_id": aset["id"],
                    "tier": aset["tier"],
                    "location": loc,
                    "gems": dict(raw_gems),
                }
                raw_unlocked = it.get("gem_unlocked_slots")
                if isinstance(raw_unlocked, list):
                    arm_entry["gem_unlocked_slots"] = [
                        str(s).strip().upper()
                        for s in raw_unlocked
                        if isinstance(s, str) and s.strip()
                    ]
                owned_armor.append(arm_entry)
                highest_armor_tier = max(highest_armor_tier, aset["tier"])

    # Drill part upgrades relative to owned drill parts (or all top-tier parts if no drill)
    owned_parts = (owned_drill or {}).get("drill_parts") or {}
    drill_part_upgrades: list[dict[str, Any]] = []
    for part_slot, ladder in catalog["drill_parts_ladder"].items():
        cur_part_id = str(owned_parts.get(part_slot) or "").upper()
        cur_tier = 0
        for p in ladder:
            if p["id"] == cur_part_id:
                cur_tier = p["tier"]
                break
        for p in ladder:
            if p["tier"] > cur_tier:
                cost = None if ironman else _safe_buy_price(prices, p["id"], buy_mode)
                drill_part_upgrades.append(
                    {
                        "slot": part_slot,
                        "id": p["id"],
                        "name": p["name"],
                        "tier": p["tier"],
                        "current_part": cur_part_id or None,
                        "coin_cost": cost,
                        "ironman_note": p["ironman_note"],
                    }
                )

    # Gear & armor & equipment upgrades
    gear_upgrades: list[dict[str, Any]] = []
    for d_entry in catalog["drill_ladder"]:
        if d_entry["tier"] > best_drill_tier:
            cost = None if ironman else _safe_buy_price(prices, d_entry["id"], buy_mode)
            gear_upgrades.append(
                {
                    "category": "drill",
                    "id": d_entry["id"],
                    "name": d_entry["name"],
                    "hotm_req": d_entry["hotm_req"],
                    "owned": False,
                    "coin_cost": cost,
                    "ironman_note": d_entry["ironman_note"],
                }
            )
    divan_set = catalog["armor_ladder"][-1]
    for pid in divan_set["pieces"]:
        if pid not in by_id:
            cost = None if ironman else _safe_buy_price(prices, pid, buy_mode)
            gear_upgrades.append(
                {
                    "category": "armor",
                    "id": pid,
                    "name": pid.replace("_", " ").title(),
                    "hotm_req": 6,
                    "owned": False,
                    "coin_cost": cost,
                    "ironman_note": divan_set["ironman_note"],
                }
            )
    for eq in catalog["equipment_ladder"]:
        if eq["id"] not in by_id:
            cost = None if ironman else _safe_buy_price(prices, eq["id"], buy_mode)
            gear_upgrades.append(
                {
                    "category": "equipment",
                    "id": eq["id"],
                    "name": eq["name"],
                    "hotm_req": 4 if "TITANIUM" in eq["id"] else 7,
                    "owned": False,
                    "coin_cost": cost,
                    "ironman_note": eq["ironman_note"],
                }
            )

    # Gemstone & Chamber recommendations on owned armor and owned drill
    gem_recommendations: list[dict[str, Any]] = []
    chamber_price = None if ironman else _safe_buy_price(prices, "GEMSTONE_CHAMBER", buy_mode)
    for arm in owned_armor:
        if arm["set_id"] == "DIVAN":
            gems = arm["gems"]
            raw_unlocked = arm.get("gem_unlocked_slots")
            if isinstance(raw_unlocked, list):
                unlocked_slots = {
                    str(s).strip().upper()
                    for s in raw_unlocked
                    if isinstance(s, str) and s.strip()
                }
                unlocked_count = len(unlocked_slots)
            else:
                slot_keys = {
                    str(k).strip().upper()
                    for k in gems
                    if str(k).strip().upper().startswith(("JADE", "AMBER", "TOPAZ"))
                    and not str(k).strip().upper().endswith("_GEM")
                }
                unlocked_count = len(slot_keys)
            missing_chambers = max(0, 5 - unlocked_count)
            if missing_chambers > 0:
                gem_recommendations.append(
                    {
                        "target": arm["id"],
                        "id": "GEMSTONE_CHAMBER",
                        "qty": missing_chambers,
                        "coin_cost": round(chamber_price * missing_chambers, 2) if chamber_price is not None else None,
                        "note": "Unlock remaining Gemstone Chambers on Divan armor (5 chambers/piece).",
                    }
                )
            for gem_type, gem_item_id in (("JADE", "PERFECT_JADE_GEM"), ("AMBER", "PERFECT_AMBER_GEM"), ("TOPAZ", "PERFECT_TOPAZ_GEM")):
                best_q = _best_gem_quality(arm["gems"], gem_type)
                if best_q != "PERFECT":
                    gprice = None if ironman else _safe_buy_price(prices, gem_item_id, buy_mode)
                    gem_recommendations.append(
                        {
                            "target": arm["id"],
                            "id": gem_item_id,
                            "qty": 1,
                            "coin_cost": gprice,
                            "note": f"Upgrade {gem_type} slot from {best_q or 'EMPTY'} -> PERFECT.",
                        }
                    )
        elif arm["set_id"] in ("SORROW", "YOG"):
            best_topaz = _best_gem_quality(arm["gems"], "TOPAZ")
            if best_topaz != "PERFECT":
                gprice = None if ironman else _safe_buy_price(prices, "PERFECT_TOPAZ_GEM", buy_mode)
                gem_recommendations.append(
                    {
                        "target": arm["id"],
                        "id": "PERFECT_TOPAZ_GEM",
                        "qty": 1,
                        "coin_cost": gprice,
                        "note": f"Upgrade TOPAZ slot from {best_topaz or 'EMPTY'} -> PERFECT.",
                    }
                )

    if owned_drill is not None:
        drill_gems = owned_drill.get("gems") or {}
        drill_slots = (
            ("JADE", "PERFECT_JADE_GEM"),
            ("AMBER", "PERFECT_AMBER_GEM"),
            ("MINING", "PERFECT_TOPAZ_GEM"),
        )
        for gem_type, gem_item_id in drill_slots:
            best_q = _best_gem_quality(drill_gems, gem_type)
            if gem_type == "MINING" and best_q != "PERFECT":
                alt_q = _best_gem_quality(drill_gems, "TOPAZ")
                if alt_q == "PERFECT":
                    best_q = alt_q
            if best_q != "PERFECT":
                gprice = None if ironman else _safe_buy_price(prices, gem_item_id, buy_mode)
                gem_recommendations.append(
                    {
                        "target": owned_drill["id"],
                        "id": gem_item_id,
                        "qty": 1,
                        "coin_cost": gprice,
                        "note": f"Upgrade {gem_type} slot on {owned_drill['name']} from {best_q or 'EMPTY'} -> PERFECT.",
                    }
                )

    raw_corpses = glacite.get("corpses_looted")
    corpses_looted = (
        {str(k).strip().lower(): _safe_nonneg_int(v, 0) for k, v in raw_corpses.items()}
        if isinstance(raw_corpses, dict)
        else {}
    )
    corpse_keys = _build_corpse_rows(
        catalog, corpses_looted, prices=prices, ironman=ironman, buy_mode=buy_mode
    )

    copper_raw = collections.get("COPPER_INGOT")
    copper_info = {
        "amount": _safe_nonneg_int(copper_raw.get("amount"), 0) if isinstance(copper_raw, dict) else 0,
        "tier": _safe_nonneg_int(copper_raw.get("tier"), 0) if isinstance(copper_raw, dict) else 0,
        "max_tier": COPPER_COLLECTION_MAX_TIER,
    }

    limit = None if top_n == 0 else top_n
    return {
        "ironman": bool(ironman),
        "buy_mode": buy_mode,
        "hotm_tier": hotm_tier,
        "glacite_powder": glacite_powder,
        "early_profile": early_profile,
        "unlock_checklist": unlock_checklist,
        "owned_drill": owned_drill,
        "owned_armor": owned_armor,
        "armor_ids_checked": len(armor_ids),
        "drill_part_upgrades": drill_part_upgrades[:limit] if limit is not None else drill_part_upgrades,
        "gear_upgrades": gear_upgrades[:limit] if limit is not None else gear_upgrades,
        "gem_recommendations": gem_recommendations[:limit] if limit is not None else gem_recommendations,
        "corpse_keys": corpse_keys,
        "golemforge": {
            **catalog["golemforge"],
            "copper_ingot": copper_info,
        },
        "api_blind_disclaimer": API_BLIND_DISCLAIMER,
        "stale_sources": list(getattr(prices, "stale_sources", []) or []),
    }


def format_mining_gear_plan(res: dict[str, Any]) -> str:
    """Format Mining Gear ladder, drill parts, gemstone upgrades, and corpse keys."""
    mode_tag = "IRONMAN" if res.get("ironman") else "NORMAL"
    lines: list[str] = [
        f"=== Mining Gear Plan ({mode_tag} | HOTM {res.get('hotm_tier', 0)}/{HOTM_MAX_TIER}) ==="
    ]
    if res.get("unlock_checklist"):
        lines.append("Early-Profile Unlock Checklist:")
        for step in res["unlock_checklist"]:
            lines.append(f"  - {step}")

    od = res.get("owned_drill")
    if od:
        parts_str = ", ".join(f"{k}={v}" for k, v in sorted((od.get("drill_parts") or {}).items())) or "none"
        lines.append(f"Owned Drill: {od['name']} ({od['id']} in {od['location']}) | Parts: {parts_str}")
    else:
        lines.append("Owned Drill: None detected in synced gear.")

    oa = res.get("owned_armor") or []
    lines.append(f"Owned Mining Armor Pieces ({len(oa)}): " + (", ".join(a["id"] for a in oa) if oa else "None"))

    lines.append("Drill Part Upgrades:")
    for p in res.get("drill_part_upgrades") or []:
        if res.get("ironman"):
            lines.append(f"  - [{p['slot']}] {p['name']} ({p['id']}): {p['ironman_note']}")
        else:
            lines.append(f"  - [{p['slot']}] {p['name']} ({p['id']}): {sb_prices.fmt_coins(p.get('coin_cost'))}")

    lines.append("Gear & Armor Ladder Upgrades:")
    for u in res.get("gear_upgrades") or []:
        if res.get("ironman"):
            lines.append(f"  - [{u['category']}] {u['name']} (HOTM {u['hotm_req']}): {u['ironman_note']}")
        else:
            lines.append(f"  - [{u['category']}] {u['name']} (HOTM {u['hotm_req']}): {sb_prices.fmt_coins(u.get('coin_cost'))}")

    gems = res.get("gem_recommendations") or []
    if gems:
        lines.append("Gemstone & Chamber Recommendations:")
        for g in gems:
            if res.get("ironman"):
                lines.append(f"  - {g['target']}: {g['qty']}x {g['id']} — {g['note']}")
            else:
                lines.append(f"  - {g['target']}: {g['qty']}x {g['id']} ({sb_prices.fmt_coins(g.get('coin_cost'))}) — {g['note']}")

    lines.append("Frozen Corpse Keys (1-3 base / 4 max):")
    for c in res.get("corpse_keys") or []:
        if c.get("key_id") is None:
            lines.append(f"  - {c['name']}: Free | {c['key_roi_note']}")
        elif res.get("ironman"):
            lines.append(f"  - {c['name']} ({c['key_id']}): {c['ironman_key_note']}")
        else:
            lines.append(f"  - {c['name']} ({c['key_id']}): {sb_prices.fmt_coins(c.get('key_buy_price'))} | {c['key_roi_note']}")

    gf = res.get("golemforge") or {}
    cu = gf.get("copper_ingot") or {}
    lines.append(
        f"Golemforge (0.28): {gf.get('chapters', 3)} chapters / {gf.get('tasks', 19)} tasks = "
        f"{gf.get('sb_xp_total', 30)} SB XP | COPPER_INGOT Tier {cu.get('tier', 0)}/{cu.get('max_tier', 9)}"
    )
    lines.append(f"Disclaimer: {res.get('api_blind_disclaimer', API_BLIND_DISCLAIMER)}")
    return "\n".join(lines)
