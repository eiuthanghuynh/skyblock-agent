#!/usr/bin/env python3
"""Foraging (0.28): Galatea, Torrhus Canyon, HOTF 8 Planner, Critter Safari, and Hina/Helia."""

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
from sb_constants import HOTF_XP  # noqa: E402
import sb_mining  # noqa: E402

HOTF_MAX_TIER = 8
HOTF_MAX_XP = HOTF_XP[-1]  # 547,000
HOTF_TOKENS_MAX = 15
HOTF_PERK_COUNT = 36

FORAGING_BASE_CAP = 50
FORAGING_COLLECTION_CAP = 3
FORAGING_AGATHA_CAP = 2
FORAGING_MIRIA_CAP = 2
FORAGING_MAX_CAP = 57

DAILY_STARLYN_CAP = 3
DAILY_STARLYN_HOTF_XP = 1_200
DAILY_STARLYN_WHISPERS_HOTF8 = 1_200
DAILY_TREE_GIFTS_CAP = 250
DAILY_TREES_CUT_CAP = 250
MAX_UNCLAIMED_CONTEST_REWARDS = 28

SAFARI_REQ_FORAGING = 12
SAFARI_REQ_HUNTING = 15
SAFARI_REQ_HOTF = 4
SAFARI_BIOMES: tuple[str, ...] = ("CAVERN", "FOREST", "HAUNTED", "ICY")
SAFARI_MILESTONES_028: tuple[int, ...] = (5, 25, 50, 100, 150, 250, 350, 450, 600, 750)

HINA_CHAPTERS = 7
HELIA_CHAPTERS = 7
HELIA_TASKS = 63

API_BLIND_DISCLAIMER = (
    "Hypixel API blind spots: Hina (7 Chapters, Moonglade Marsh) and Helia "
    "(7 Chapters / 63 tasks, Torrhus Canyon) progression are NOT exposed in Hypixel API v2; "
    "daily Starlyn Contest completions (3/day bonus) are also not directly exposed in profile API."
)

CENTER_OF_THE_FOREST_WARNING = (
    "NON-REFUNDABLE: Center of the Forest Lv 3-5 cannot be refunded on HOTF reset "
    "— verify Whisper spend (Lv3 100k Forest, Lv4 200k Desert, Lv5 300k Desert) before investing!"
)

_TREE_GIFT_MILESTONES_028: dict[str, list[int]] = {
    "fig": [10, 15, 75, 150, 250, 500, 1500],
    "mangrove": [10, 15, 75, 150, 250, 500, 1500],
    "helix": [10, 15, 75, 150, 250, 500, 1500],
}

_FORAGING_MISC_028: dict[str, Any] = {
    "fig_reward_formula": "level * 4",
    "fig_personal_best": 100_000,
    "fig_fortune": 50,
    "mangrove_reward_formula": "level * 4",
    "mangrove_personal_best": 100_000,
    "mangrove_fortune": 50,
    "helix_reward_formula": "level * 4",
    "helix_personal_best": 100_000,
    "helix_fortune": 50,
    "agatha_power": 5,
    "miria_power": 5,
}

# 36 HOTF 8 baseline perks (T1-3 Forest Whispers, T4-8 Desert Whispers).
_DEFAULT_HOTF_PERKS: tuple[dict[str, Any], ...] = (
    # Tier 1 (hotflayout y=7)
    {"id": "sweep", "name": "Sweep", "tier": 1, "x": 3, "max_level": 50, "whisper": "FOREST", "cost_formula": "floor((level + 1)^3)", "cost_style": "math", "type": "PERK"},
    # Tier 2 (hotflayout y=6)
    {"id": "damage_boost", "name": "Damage Boost", "tier": 2, "x": 1, "max_level": 1, "whisper": "NONE", "cost_formula": "0", "cost_style": "math", "type": "ABILITY"},
    {"id": "luck_of_the_forest", "name": "Luck of the Forest", "tier": 2, "x": 2, "max_level": 40, "whisper": "FOREST", "cost_formula": "floor((level + 1)^3.07)", "cost_style": "math", "type": "PERK"},
    {"id": "foraging_fortune", "name": "Foraging Fortune", "tier": 2, "x": 3, "max_level": 50, "whisper": "FOREST", "cost_formula": "floor((level + 1)^3.05)", "cost_style": "math", "type": "PERK"},
    {"id": "collector", "name": "Collector", "tier": 2, "x": 4, "max_level": 50, "whisper": "FOREST", "cost_formula": "floor((level + 1)^2.9)", "cost_style": "math", "type": "PERK"},
    {"id": "axe_toss", "name": "Axe Toss", "tier": 2, "x": 5, "max_level": 1, "whisper": "NONE", "cost_formula": "0", "cost_style": "math", "type": "ABILITY"},
    # Tier 3 (hotflayout y=5)
    {"id": "deep_waters", "name": "Deep Waters", "tier": 3, "x": 1, "max_level": 50, "whisper": "FOREST", "cost_formula": "floor((level + 1)^2.9)", "cost_style": "math", "type": "PERK"},
    {"id": "hunters_luck", "name": "Hunter's Luck", "tier": 3, "x": 3, "max_level": 50, "whisper": "FOREST", "cost_formula": "floor((level + 1)^3.2)", "cost_style": "math", "type": "PERK"},
    {"id": "galateas_might", "name": "Galatea's Might", "tier": 3, "x": 5, "max_level": 50, "whisper": "FOREST", "cost_formula": "floor((level + 1)^3.2)", "cost_style": "math", "type": "PERK"},
    # Tier 4 (hotflayout y=4)
    {"id": "lottery", "name": "Lottery", "tier": 4, "x": 0, "max_level": 1, "whisper": "NONE", "cost_formula": "0", "cost_style": "math", "type": "UNLEVELABLE"},
    {"id": "foraging_madness", "name": "Foraging Madness", "tier": 4, "x": 1, "max_level": 1, "whisper": "NONE", "cost_formula": "0", "cost_style": "math", "type": "UNLEVELABLE"},
    {"id": "iron_lungs", "name": "Iron Lung", "tier": 4, "x": 2, "max_level": 50, "whisper": "DESERT", "cost_formula": "floor((level + 1)^2.9)", "cost_style": "math", "type": "PERK"},
    {"id": "250_gifts", "name": "250 Gifts", "tier": 4, "x": 3, "max_level": 40, "whisper": "DESERT", "cost_formula": "floor((level + 1)^3.07)", "cost_style": "math", "type": "PERK"},
    {"id": "daily_wishes", "name": "Daily Wishes", "tier": 4, "x": 4, "max_level": 100, "whisper": "DESERT", "cost_formula": "floor(200 + (level * 18))", "cost_style": "math", "type": "PERK"},
    {"id": "early_bird", "name": "Early Bird", "tier": 4, "x": 5, "max_level": 1, "whisper": "NONE", "cost_formula": "0", "cost_style": "math", "type": "UNLEVELABLE"},
    {"id": "precision_cutting", "name": "Precision Cutting", "tier": 4, "x": 6, "max_level": 1, "whisper": "NONE", "cost_formula": "0", "cost_style": "math", "type": "UNLEVELABLE"},
    # Tier 5 (hotflayout y=3)
    {"id": "tree_whisperer", "name": "Tree Whisperer", "tier": 5, "x": 1, "max_level": 1, "whisper": "NONE", "cost_formula": "0", "cost_style": "math", "type": "UNLEVELABLE"},
    {"id": "center_of_the_forest", "name": "Center of the Forest", "tier": 5, "x": 3, "max_level": 5, "whisper": "VARIES", "cost_formula": "(list.at (list.new 0 50000 100000 200000 300000 0) level)", "cost_style": "sexp", "type": "CORE"},
    {"id": "free_trial", "name": "Free Trial", "tier": 5, "x": 5, "max_level": 1, "whisper": "NONE", "cost_formula": "0", "cost_style": "math", "type": "UNLEVELABLE"},
    # Tier 6 (hotflayout y=2)
    {"id": "homing_axe", "name": "Homing Axe", "tier": 6, "x": 0, "max_level": 1, "whisper": "NONE", "cost_formula": "0", "cost_style": "math", "type": "UNLEVELABLE"},
    {"id": "forest_fisher", "name": "Forest Fisher", "tier": 6, "x": 1, "max_level": 40, "whisper": "DESERT", "cost_formula": "floor((level + 1)^3.07)", "cost_style": "math", "type": "PERK"},
    {"id": "strength_boost", "name": "Strength Boost", "tier": 6, "x": 2, "max_level": 50, "whisper": "DESERT", "cost_formula": "floor((level + 1)^3.1)", "cost_style": "math", "type": "PERK"},
    {"id": "starlyn_supreme", "name": "Starlyn Supreme", "tier": 6, "x": 3, "max_level": 100, "whisper": "DESERT", "cost_formula": "floor((level + 1)^2.6)", "cost_style": "math", "type": "PERK"},
    {"id": "speed_boost", "name": "Speed Boost", "tier": 6, "x": 4, "max_level": 50, "whisper": "DESERT", "cost_formula": "floor((level + 1)^3.1)", "cost_style": "math", "type": "PERK"},
    {"id": "efficient_forager", "name": "Efficient Forager", "tier": 6, "x": 5, "max_level": 100, "whisper": "DESERT", "cost_formula": "floor((level + 1)^2.6)", "cost_style": "math", "type": "PERK"},
    {"id": "maniac_slicer", "name": "Maniac Slicer", "tier": 6, "x": 6, "max_level": 1, "whisper": "NONE", "cost_formula": "0", "cost_style": "math", "type": "ABILITY"},
    # Tier 7 (hotflayout y=1)
    {"id": "half_empty", "name": "Half Empty", "tier": 7, "x": 1, "max_level": 25, "whisper": "DESERT", "cost_formula": "floor((level + 1)^4.1)", "cost_style": "math", "type": "PERK"},
    {"id": "ricochet", "name": "Ricochet", "tier": 7, "x": 3, "max_level": 10, "whisper": "DESERT", "cost_formula": "floor((level + 1)^5.5)", "cost_style": "math", "type": "PERK"},
    {"id": "half_full", "name": "Half Full", "tier": 7, "x": 5, "max_level": 25, "whisper": "DESERT", "cost_formula": "floor((level + 1)^4.1)", "cost_style": "math", "type": "PERK"},
    # Tier 8 (hotflayout y=0)
    {"id": "monster_hunter", "name": "Monster Hunter", "tier": 8, "x": 0, "max_level": 1, "whisper": "NONE", "cost_formula": "0", "cost_style": "math", "type": "UNLEVELABLE"},
    {"id": "forest_speed", "name": "Forest Speed", "tier": 8, "x": 1, "max_level": 50, "whisper": "DESERT", "cost_formula": "floor((level + 1)^3.4)", "cost_style": "math", "type": "PERK"},
    {"id": "essence_fortune", "name": "Essence Fortune", "tier": 8, "x": 2, "max_level": 50, "whisper": "DESERT", "cost_formula": "floor((level + 1)^3.2)", "cost_style": "math", "type": "PERK"},
    {"id": "timber", "name": "Timber", "tier": 8, "x": 3, "max_level": 10, "whisper": "DESERT", "cost_formula": "floor((level + 7)^5)", "cost_style": "math", "type": "PERK"},
    {"id": "two_for_one", "name": "Two For One", "tier": 8, "x": 4, "max_level": 100, "whisper": "DESERT", "cost_formula": "floor((level + 1)^2.45)", "cost_style": "math", "type": "PERK"},
    {"id": "forest_strength", "name": "Forest Strength", "tier": 8, "x": 5, "max_level": 50, "whisper": "DESERT", "cost_formula": "floor((level + 1)^3.4)", "cost_style": "math", "type": "PERK"},
    {"id": "beekeeper", "name": "Beekeeper", "tier": 8, "x": 6, "max_level": 1, "whisper": "NONE", "cost_formula": "0", "cost_style": "math", "type": "UNLEVELABLE"},
)

_HOTF_ARCHETYPES: dict[str, tuple[tuple[str, str], ...]] = {
    "whispers": (
        ("daily_wishes", "Level Daily Wishes (+Whispers from first daily Fig/Mangrove/Helix log cut)."),
        ("250_gifts", "Level 250 Gifts (+20 Whispers & +% loot on first 250 Tree Gifts/day)."),
        ("tree_whisperer", "Enable Tree Whisperer (+200 Forest/Desert Whispers per Tree Gift)."),
        ("monster_hunter", "Enable Monster Hunter (+25 Whispers per Critter hunted)."),
        ("luck_of_the_forest", "Level Luck of the Forest (+Tree Gift loot -> faster Whisper procs)."),
        ("foraging_fortune", "Level Foraging Fortune (Forest Whispers T2 baseline)."),
        ("sweep", "Level Sweep (Forest Whispers T1 baseline -> faster tree clears)."),
        ("early_bird", "Enable Early Bird (+20 Sweep, +100 Fortune on first 250 trees/day)."),
        ("two_for_one", "Level Two For One (+chance to fell entire tree at once)."),
        ("efficient_forager", "Level Efficient Forager (+Foraging Wisdom toward HOTF/skill grind)."),
        ("starlyn_supreme", "Level Starlyn Supreme (+Starlyn Contest points for 3 daily +1,200 XP/Whisper bonuses)."),
        ("center_of_the_forest", "Upgrade Center of the Forest (+Tokens/Ability Lv/Whispers; NON-REFUNDABLE Lv 3-5)."),
    ),
    "fortune": (
        ("foraging_fortune", "Level Foraging Fortune (+3 Foraging Fortune/level, Forest Whispers)."),
        ("sweep", "Level Sweep (+1 Sweep/level, Forest Whispers)."),
        ("foraging_madness", "Enable Foraging Madness (+10 Sweep, +50 Foraging Fortune)."),
        ("early_bird", "Enable Early Bird (+20 Sweep, +100 Foraging Fortune for first 250 trees/day)."),
        ("precision_cutting", "Enable Precision Cutting (+10 Sweep on marked tree particle)."),
        ("half_full", "Level Half Full (+Foraging Fortune & Sweep near Half Empty players)."),
        ("half_empty", "Level Half Empty (+Foraging Fortune & Sweep near Half Full players)."),
        ("forest_strength", "Level Forest Strength (% of Strength as Foraging Fortune & Sweep)."),
        ("forest_speed", "Level Forest Speed (% of Speed as Foraging Fortune & Sweep)."),
        ("strength_boost", "Level Strength Boost (+Strength on Foraging Islands for Forest Strength)."),
        ("speed_boost", "Level Speed Boost (+Speed on Foraging Islands for Forest Speed)."),
        ("timber", "Level Timber (+0.1 Timber/level)."),
        ("two_for_one", "Level Two For One (+entire tree fell chance)."),
        ("ricochet", "Level Ricochet (+axe bounce chance)."),
        ("luck_of_the_forest", "Level Luck of the Forest (+Tree Gift loot)."),
        ("collector", "Level Collector (+double Berry/Island resource chance)."),
        ("lottery", "Enable Lottery (random daily +50 tree Fortune or +5% Sweep buff)."),
        ("efficient_forager", "Level Efficient Forager (+Foraging Wisdom)."),
        ("starlyn_supreme", "Level Starlyn Supreme (+Starlyn Contest points)."),
        ("center_of_the_forest", "Upgrade Center of the Forest (+% Sweep & Tokens; NON-REFUNDABLE Lv 3-5)."),
        ("axe_toss", "Axe Toss ability (removes throwing axe Sweep penalty for 10s)."),
        ("maniac_slicer", "Maniac Slicer ability (converts Mana into temporary Sweep)."),
        ("homing_axe", "Enable Homing Axe (permanent throwing axe homing on Galatea)."),
    ),
    "safari": (
        ("hunters_luck", "Level Hunter's Luck (+1 Hunter Fortune/level, Forest Whispers)."),
        ("monster_hunter", "Enable Monster Hunter (+25 Forest/Desert Whispers per Critter hunted)."),
        ("free_trial", "Enable Free Trial (first Tree Gift/day grants a Basic Safari Ticket)."),
        ("two_for_one", "Level Two-for-one / Two For One (+chance for extra Safari Ticket from Miria's Contest)."),
        ("beekeeper", "Enable Beekeeper (Honeycomb trees attract Critters 20% faster + 25% double Critter chance)."),
        ("galateas_might", "Level Galatea's Might (+Combat Stats on Foraging Islands)."),
        ("deep_waters", "Level Deep Waters (+Pressure Resistance while underwater)."),
        ("iron_lungs", "Level Iron Lung (+Respiration while diving in Galatea/Torrhus Canyon)."),
        ("forest_fisher", "Level Forest Fisher (+Fishing Speed & Sea Creature Chance on Foraging Islands)."),
        ("speed_boost", "Level Speed Boost (+Speed for traversing Safari biomes)."),
        ("strength_boost", "Level Strength Boost (+Strength for Critter/mob hunts)."),
        ("damage_boost", "Damage Boost ability (double Damage to Galatea creatures for 10s)."),
        ("daily_wishes", "Level Daily Wishes (Desert Whisper income for Safari-branch perks)."),
        ("250_gifts", "Level 250 Gifts (extra Whispers + drops on first 250 Tree Gifts/day)."),
        ("center_of_the_forest", "Upgrade Center of the Forest (+Tokens/Ability Lv; NON-REFUNDABLE Lv 3-5)."),
    ),
}

# 37 Critters across 4 Safari biomes in 0.28.
_SAFARI_CRITTERS_028: tuple[dict[str, str], ...] = (
    # CAVERN (9)
    {"id": "CAVERNFISH", "name": "Cavernfish", "attribute": "attribute:c41", "biome": "CAVERN"},
    {"id": "FLITTER", "name": "Flitter", "attribute": "attribute:c37", "biome": "CAVERN"},
    {"id": "SHYWORM", "name": "Shyworm", "attribute": "attribute:c46", "biome": "CAVERN"},
    {"id": "DRIFTLING", "name": "Driftling", "attribute": "attribute:u58", "biome": "CAVERN"},
    {"id": "CHUCKWALLA", "name": "Chuckwalla", "attribute": "attribute:r75", "biome": "CAVERN"},
    {"id": "ROCKMITE", "name": "Rockmite", "attribute": "attribute:r69", "biome": "CAVERN"},
    {"id": "SCRAPPY", "name": "Scrappy", "attribute": "attribute:r72", "biome": "CAVERN"},
    {"id": "SNOOZLE", "name": "Snoozle", "attribute": "attribute:r66", "biome": "CAVERN"},
    {"id": "GEMZIE", "name": "Gemzie", "attribute": "attribute:e45", "biome": "CAVERN"},
    # FOREST (9)
    {"id": "FOXTROT", "name": "Foxtrot", "attribute": "attribute:c49", "biome": "FOREST"},
    {"id": "BLUEBIRD", "name": "Bluebird", "attribute": "attribute:u46", "biome": "FOREST"},
    {"id": "HONEYBUG", "name": "Honeybug", "attribute": "attribute:u52", "biome": "FOREST"},
    {"id": "TREEFROG", "name": "Treefrog", "attribute": "attribute:u43", "biome": "FOREST"},
    {"id": "WOODCHUCKER", "name": "Woodchucker", "attribute": "attribute:u61", "biome": "FOREST"},
    {"id": "FLUFFLING", "name": "Fluffling", "attribute": "attribute:r82", "biome": "FOREST"},
    {"id": "HIDEONFLOOR", "name": "Hideonfloor", "attribute": "attribute:r76", "biome": "FOREST"},
    {"id": "PARAKEET", "name": "Parakeet", "attribute": "attribute:r67", "biome": "FOREST"},
    {"id": "MACAW", "name": "Macaw", "attribute": "attribute:l22", "biome": "FOREST"},
    # HAUNTED (10)
    {"id": "AREITA", "name": "Areita", "attribute": "attribute:u45", "biome": "HAUNTED"},
    {"id": "BLOODBAT", "name": "Bloodbat", "attribute": "attribute:u64", "biome": "HAUNTED"},
    {"id": "DUPLICO", "name": "Duplico", "attribute": "attribute:u48", "biome": "HAUNTED"},
    {"id": "GAZER", "name": "Gazer", "attribute": "attribute:u51", "biome": "HAUNTED"},
    {"id": "LITTERBUG", "name": "Litterbug", "attribute": "attribute:u49", "biome": "HAUNTED"},
    {"id": "SOLSNATCHER", "name": "Solsnatcher", "attribute": "attribute:u55", "biome": "HAUNTED"},
    {"id": "GIMMIEGOLD", "name": "Gimmiegold", "attribute": "attribute:r77", "biome": "HAUNTED"},
    {"id": "HIDEONWALL", "name": "Hideonwall", "attribute": "attribute:r79", "biome": "HAUNTED"},
    {"id": "HIDEYHO", "name": "Hideyho", "attribute": "attribute:r73", "biome": "HAUNTED"},
    {"id": "DOOMSPIRAL", "name": "Doomspiral", "attribute": "attribute:l21", "biome": "HAUNTED"},
    # ICY (9)
    {"id": "STRONGARM", "name": "Strongarm", "attribute": "attribute:c42", "biome": "ICY"},
    {"id": "TEPID", "name": "Tepid", "attribute": "attribute:c38", "biome": "ICY"},
    {"id": "POLARIS", "name": "Polaris", "attribute": "attribute:u42", "biome": "ICY"},
    {"id": "SHUDDERSQUID", "name": "Shuddersquid", "attribute": "attribute:u53", "biome": "ICY"},
    {"id": "BILLYGOAT", "name": "Billygoat", "attribute": "attribute:r78", "biome": "ICY"},
    {"id": "MANTIS_SHRIMP", "name": "Mantis Shrimp", "attribute": "attribute:r74", "biome": "ICY"},
    {"id": "NOZZLENOSE", "name": "Nozzlenose", "attribute": "attribute:r80", "biome": "ICY"},
    {"id": "TROODON", "name": "Troodon", "attribute": "attribute:r86", "biome": "ICY"},
    {"id": "WUMPA", "name": "Wumpa", "attribute": "attribute:l60", "biome": "ICY"},
)

_DEFAULT_STARLYN_REWARDS: dict[str, dict[str, Any]] = {
    "common": {"min_points": 25, "coupons": 10, "essence": 10, "foraging_exp": 10_000, "hotf_exp": 100},
    "uncommon": {"min_points": 250, "coupons": 15, "essence": 20, "foraging_exp": 20_000, "hotf_exp": 200},
    "rare": {"min_points": 1_000, "coupons": 20, "essence": 30, "foraging_exp": 30_000, "hotf_exp": 350},
    "epic": {"min_points": 2_000, "coupons": 25, "essence": 40, "foraging_exp": 40_000, "hotf_exp": 500},
    "legendary": {"min_points": 3_000, "coupons": 30, "essence": 50, "foraging_exp": 50_000, "hotf_exp": 750},
    "mythic": {"min_points": 5_000, "coupons": 35, "essence": 60, "foraging_exp": 50_000, "hotf_exp": 750},
    "divine": {"min_points": 8_000, "coupons": 40, "essence": 70, "foraging_exp": 50_000, "hotf_exp": 750},
    "special": {"min_points": 12_000, "coupons": 45, "essence": 80, "foraging_exp": 50_000, "hotf_exp": 750},
}

_DEFAULT_TREE_GIFT_BONUS_DROPS: dict[str, list[str]] = {
    "uncommon_drops": ["STRETCHING_STICKS", "DEEP_ROOT"],
    "enchanted_books": ["ULTIMATE_FIRST_IMPRESSION;1", "ULTIMATE_MISSILE;1", "KARMA;1"],
    "boosters": ["SWEEP_BOOSTER", "FORAGING_WISDOM_BOOSTER"],
    "shards": ["ATTRIBUTE_SHARD_CHOP;1", "ATTRIBUTE_SHARD_REPTILOID;1"],
}

_FORAGING_GEAR_EXACT_IDS: frozenset[str] = frozenset(
    {
        "FIG_AXE",
        "FIGSTONE_AXE",
        "HELIX_CHOPPER",
        "TREECAPITATOR_AXE",
        "JUNGLE_AXE",
        "DAVIDS_CLOAK",
        "MANGROVE_GRIPPERS",
        "MANGROVE_LOCKET",
        "SAFARI_BELT",
        "TORRHUS_BELT",
        "TORRHUS_TALISMAN",
        "TORRHUS_RING",
        "TORRHUS_ARTIFACT",
        "ABYSMAL_LASSO",
        "ENTANGLER_LASSO",
        "EVERSTRETCH_LASSO",
        "VINERIP_LASSO",
        "BASIC_FISHING_NET",
        "MEDIUM_FISHING_NET",
        "GIGANTIC_FISHING_NET",
    }
)

_FORAGING_GEAR_PREFIXES: tuple[str, ...] = (
    "FIG_",
    "MANGROVE_",
    "CANOPY_",
    "HELIX_ARMOR_",
    "HUNTAXE",
)

_LOCKED_FORAGING_CHECKLIST: tuple[str, ...] = (
    "Reach Foraging 12 (Galatea / Moonglade Marsh access) and unlock HOTF Tier 1 (547,000 XP to HOTF 8).",
    "Complete Hina's Chapters (7 Chapters, Moonglade Marsh — API-blind) and Starlyn Contests (first 3/day give +1,200 HOTF XP or 1,200 Whispers at HOTF 8).",
    "Unlock Foraging 57 cap: 50 base + 3 collection milestones + 2 Agatha + 2 Miria.",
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


def _extract_skill_info(detail: dict[str, Any], skill_name: str) -> tuple[int, float]:
    """Read skill level & XP from detail['skills'] or detail['leveling']['skills']."""
    candidates: list[dict[str, Any]] = []
    if isinstance(detail.get("skills"), dict):
        candidates.append(detail["skills"])
    leveling = detail.get("leveling")
    if isinstance(leveling, dict) and isinstance(leveling.get("skills"), dict):
        candidates.append(leveling["skills"])

    target = skill_name.lower()
    for skills_map in candidates:
        for k, v in skills_map.items():
            if str(k).strip().lower() != target:
                continue
            if isinstance(v, dict):
                return _safe_nonneg_int(v.get("level"), 0), _safe_nonneg_float(v.get("xp"), 0.0)
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                return _safe_nonneg_int(v, 0), 0.0
    return 0, 0.0


def _extract_identity(detail: dict[str, Any]) -> tuple[str, str]:
    meta = detail.get("meta") if isinstance(detail.get("meta"), dict) else {}
    return str(meta.get("uuid") or "").strip(), str(meta.get("profile_name") or "").strip()


# ---------------------------------------------------------------------------
# Hybrid 0.28 Catalog Loader
# ---------------------------------------------------------------------------


def load_foraging_catalog(instance_dir: Path | None = None) -> dict[str, Any]:
    """Load Foraging/HOTF/Safari 0.28 baseline catalog and overlay modpack repo files."""
    perks: dict[str, dict[str, Any]] = {
        p["id"]: deepcopy(p) for p in _DEFAULT_HOTF_PERKS
    }
    critters: list[dict[str, str]] = [dict(c) for c in _SAFARI_CRITTERS_028]
    catalog: dict[str, Any] = {
        "sources": ["embedded_0.28"],
        "hotf_max_tier": HOTF_MAX_TIER,
        "hotf_max_xp": HOTF_MAX_XP,
        "hotf_tokens_max": HOTF_TOKENS_MAX,
        "hotf_perk_count": HOTF_PERK_COUNT,
        "hotf_xp": list(HOTF_XP),
        "hotf_perks": perks,
        "hotf_archetypes": deepcopy(_HOTF_ARCHETYPES),
        "foraging_cap": {
            "base_cap": FORAGING_BASE_CAP,
            "collection_milestones_max": FORAGING_COLLECTION_CAP,
            "agatha_max": FORAGING_AGATHA_CAP,
            "miria_max": FORAGING_MIRIA_CAP,
            "total_cap": FORAGING_MAX_CAP,
        },
        "daily_caps": {
            "starlyn_contests": DAILY_STARLYN_CAP,
            "starlyn_hotf_xp": DAILY_STARLYN_HOTF_XP,
            "starlyn_whispers_hotf8": DAILY_STARLYN_WHISPERS_HOTF8,
            "tree_gifts": DAILY_TREE_GIFTS_CAP,
            "trees_cut": DAILY_TREES_CUT_CAP,
            "unclaimed_contest_rewards": MAX_UNCLAIMED_CONTEST_REWARDS,
        },
        "tree_gift_milestones": deepcopy(_TREE_GIFT_MILESTONES_028),
        "foraging_misc": deepcopy(_FORAGING_MISC_028),
        "starlyn_rewards": deepcopy(_DEFAULT_STARLYN_REWARDS),
        "tree_gift_bonus_drops": deepcopy(_DEFAULT_TREE_GIFT_BONUS_DROPS),
        "safari_milestones": list(SAFARI_MILESTONES_028),
        "safari_critters": critters,
        "hina": {
            "location": "Moonglade Marsh",
            "chapters": HINA_CHAPTERS,
            "api_exposed": False,
        },
        "helia": {
            "location": "Torrhus Canyon",
            "chapters": HELIA_CHAPTERS,
            "tasks": HELIA_TASKS,
            "api_exposed": False,
        },
        "api_blind_disclaimer": API_BLIND_DISCLAIMER,
    }

    if instance_dir is None:
        return catalog

    # Prefer meowdding-repo-cache/foraging/hotf.json over incomplete neurepo/constants/hotflayout.json.
    hotf_path = mc_local.resolve_modpack_repo_file(
        instance_dir, "meowdding-repo-cache/foraging/hotf.json"
    )
    hotf_raw = _read_json_file(hotf_path)
    if isinstance(hotf_raw, list) and hotf_raw:
        catalog["sources"].append("meowdding-repo-cache/foraging/hotf.json")
        for entry in hotf_raw:
            if not isinstance(entry, dict):
                continue
            pid = str(entry.get("id") or "").strip()
            if not pid:
                continue
            existing = perks.get(pid, {"id": pid})
            ptype = str(entry.get("type") or existing.get("type") or "PERK").upper()
            if ptype in ("TIER", "SPACER"):
                continue
            loc = entry.get("location")
            if isinstance(loc, list) and len(loc) == 2:
                lx, ly = loc[0], loc[1]
                if isinstance(lx, int) and not isinstance(lx, bool):
                    existing["x"] = lx
                if isinstance(ly, int) and not isinstance(ly, bool) and 0 <= ly <= 7:
                    existing["tier"] = ly + 1
            if entry.get("name"):
                existing["name"] = str(entry["name"])
            existing["type"] = ptype
            if pid == "center_of_the_forest":
                existing["max_level"] = 5
                existing["whisper"] = "VARIES"
                # Preserve the 5-level CotF cost schedule from embedded baseline.
            else:
                if entry.get("max_level") is not None:
                    existing["max_level"] = max(1, _safe_nonneg_int(entry.get("max_level"), 1))
                tier_val = _safe_nonneg_int(existing.get("tier"), 1)
                if ptype in ("UNLEVELABLE", "ABILITY"):
                    existing["whisper"] = "NONE"
                    existing["cost_formula"] = "0"
                    existing["cost_style"] = "math"
                else:
                    # 0.28 rule: T1-3 use FOREST, T4-8 use DESERT (fixes upstream T8 forest_strength typo).
                    existing["whisper"] = "FOREST" if tier_val <= 3 else "DESERT"
                    cf = entry.get("cost_formula")
                    if isinstance(cf, str) and cf.strip():
                        existing["cost_formula"] = cf.strip()
                        existing["cost_style"] = "math"
            if entry.get("reward_formula") is not None:
                existing["reward_formula"] = entry.get("reward_formula")
            perks[pid] = existing
    else:
        # Fallback to hotflayout.json ONLY if meowdding hotf.json is absent; keep embedded cost formulas when empty.
        hl_path = mc_local.resolve_modpack_repo_file(
            instance_dir, "skyhanni/neurepo/constants/hotflayout.json"
        )
        hl_raw = _read_json_file(hl_path)
        hl_hotf = hl_raw.get("hotf") if isinstance(hl_raw, dict) else None
        hl_perks = hl_hotf.get("perks") if isinstance(hl_hotf, dict) else None
        if isinstance(hl_perks, dict) and hl_perks:
            catalog["sources"].append("neurepo/constants/hotflayout.json")
            for pid, raw_entry in hl_perks.items():
                if not isinstance(raw_entry, dict):
                    continue
                perk_id = str(pid or "").strip()
                if not perk_id:
                    continue
                existing = perks.get(perk_id, {"id": perk_id, "type": "PERK", "cost_style": "math"})
                raw_y = raw_entry.get("y")
                if isinstance(raw_y, int) and not isinstance(raw_y, bool) and 0 <= raw_y <= 7:
                    existing["tier"] = 8 - raw_y
                raw_x = raw_entry.get("x")
                if isinstance(raw_x, int) and not isinstance(raw_x, bool):
                    existing["x"] = raw_x
                if raw_entry.get("name"):
                    existing["name"] = str(raw_entry["name"])
                if raw_entry.get("maxLevel") is not None:
                    existing["max_level"] = max(1, _safe_nonneg_int(raw_entry.get("maxLevel"), 1))
                if raw_entry.get("isAbility"):
                    existing["type"] = "ABILITY"
                raw_cost = str(raw_entry.get("cost") or "").strip()
                if raw_cost and raw_cost != "0":
                    existing["cost_formula"] = raw_cost
                    existing["cost_style"] = "sexp"
                tier_val = _safe_nonneg_int(existing.get("tier"), 1)
                if perk_id == "center_of_the_forest":
                    existing["whisper"] = "VARIES"
                elif existing.get("type") in ("ABILITY", "UNLEVELABLE"):
                    existing["whisper"] = "NONE"
                else:
                    existing["whisper"] = "FOREST" if tier_val <= 3 else "DESERT"
                perks[perk_id] = existing

    pv_foraging_path = mc_local.resolve_modpack_repo_file(
        instance_dir, "meowdding-repo-cache/pv/foraging.json"
    )
    pv_foraging = _read_json_file(pv_foraging_path)
    if isinstance(pv_foraging, dict) and pv_foraging:
        catalog["sources"].append("meowdding-repo-cache/pv/foraging.json")
        if isinstance(pv_foraging.get("misc"), dict):
            catalog["foraging_misc"].update(pv_foraging["misc"])
        if isinstance(pv_foraging.get("tree_gifts"), dict):
            for tname, tvals in pv_foraging["tree_gifts"].items():
                if isinstance(tvals, list):
                    catalog["tree_gift_milestones"][str(tname).lower()] = [
                        _safe_nonneg_int(v, 0) for v in tvals if not isinstance(v, bool)
                    ]

    pv_safari_path = mc_local.resolve_modpack_repo_file(
        instance_dir, "meowdding-repo-cache/pv/safari.json"
    )
    pv_safari = _read_json_file(pv_safari_path)
    if isinstance(pv_safari, dict) and pv_safari:
        catalog["sources"].append("meowdding-repo-cache/pv/safari.json")
        raw_ms = pv_safari.get("milestones")
        if isinstance(raw_ms, list) and raw_ms:
            catalog["safari_milestones"] = [
                _safe_nonneg_int(v, 0) for v in raw_ms if not isinstance(v, bool)
            ]
        raw_critters = pv_safari.get("critters")
        if isinstance(raw_critters, list) and raw_critters:
            parsed_critters: list[dict[str, str]] = []
            for c in raw_critters:
                if not isinstance(c, dict):
                    continue
                cid = str(c.get("id") or "").strip().upper()
                if not cid:
                    continue
                parsed_critters.append(
                    {
                        "id": cid,
                        "name": str(c.get("name") or cid.replace("_", " ").title()),
                        "attribute": str(c.get("attribute") or ""),
                        "biome": str(c.get("biome") or "UNKNOWN").strip().upper(),
                    }
                )
            if parsed_critters:
                catalog["safari_critters"] = parsed_critters

    starlyn_path = mc_local.resolve_modpack_repo_file(
        instance_dir, "skyhanni/shrepo/constants/foraging/StarlynContestRewards.json"
    )
    starlyn_raw = _read_json_file(starlyn_path)
    if isinstance(starlyn_raw, dict) and starlyn_raw:
        catalog["sources"].append("shrepo/constants/foraging/StarlynContestRewards.json")
        catalog["starlyn_rewards"] = starlyn_raw

    tg_drops_path = mc_local.resolve_modpack_repo_file(
        instance_dir, "skyhanni/shrepo/constants/foraging/TreeGiftBonusDrops.json"
    )
    tg_drops_raw = _read_json_file(tg_drops_path)
    if isinstance(tg_drops_raw, dict) and tg_drops_raw:
        catalog["sources"].append("shrepo/constants/foraging/TreeGiftBonusDrops.json")
        catalog["tree_gift_bonus_drops"] = tg_drops_raw

    return catalog


# ---------------------------------------------------------------------------
# Shared Helpers
# ---------------------------------------------------------------------------


def _extract_whisper_bucket(
    hotf: dict[str, Any],
    key: str,
    sbapi_whispers: dict[str, Any],
    short_key: str,
) -> dict[str, int]:
    raw = hotf.get(key)
    avail = _safe_nonneg_int(raw.get("available"), 0) if isinstance(raw, dict) else 0
    spent = _safe_nonneg_int(raw.get("spent"), 0) if isinstance(raw, dict) else 0
    total = _safe_nonneg_int(raw.get("total"), 0) if isinstance(raw, dict) else 0
    total = max(total, avail + spent)

    if total == 0 and isinstance(sbapi_whispers, dict) and sbapi_whispers:
        tot_map = sbapi_whispers.get("total")
        spent_map = sbapi_whispers.get("spent")
        avail_map = sbapi_whispers.get("available")
        sb_tot = _safe_nonneg_int(tot_map.get(short_key), 0) if isinstance(tot_map, dict) else 0
        sb_spent = _safe_nonneg_int(spent_map.get(short_key), 0) if isinstance(spent_map, dict) else 0
        sb_avail = _safe_nonneg_int(avail_map.get(short_key), 0) if isinstance(avail_map, dict) else 0
        if sb_tot > 0 or sb_avail > 0 or sb_spent > 0:
            total = max(sb_tot, sb_avail + sb_spent)
            spent = sb_spent
            avail = sb_avail if sb_avail > 0 else max(0, total - spent)
    return {"available": avail, "spent": spent, "total": total}


def _norm_hotf_key(raw: object) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(raw or "").strip().lower())


def _collect_hotf_nodes_and_toggles(
    hotf: dict[str, Any],
    sbapi_hotf: dict[str, Any],
    catalog_perks: dict[str, dict[str, Any]] | None = None,
) -> tuple[dict[str, int], dict[str, bool]]:
    perks_src = catalog_perks if isinstance(catalog_perks, dict) else {p["id"]: p for p in _DEFAULT_HOTF_PERKS}
    alias_to_id: dict[str, str] = {}
    for pid, pdata in perks_src.items():
        alias_to_id[_norm_hotf_key(pid)] = pid
        if isinstance(pdata, dict) and pdata.get("name"):
            alias_to_id[_norm_hotf_key(pdata["name"])] = pid

    raw_nodes = hotf.get("nodes") if isinstance(hotf.get("nodes"), dict) else {}
    nodes: dict[str, int] = {}
    for k, v in raw_nodes.items():
        lvl = _safe_nonneg_int(v, 0)
        if lvl <= 0:
            continue
        k_str = str(k).strip()
        if k_str.startswith(("toggle_", "tier_", "spacer")) or k_str in ("enabled",):
            continue
        canon = alias_to_id.get(_norm_hotf_key(k_str))
        if canon:
            nodes[canon] = max(nodes.get(canon, 0), lvl)

    raw_toggles = hotf.get("toggles") if isinstance(hotf.get("toggles"), dict) else {}
    toggles = {str(k): bool(v) for k, v in raw_toggles.items() if isinstance(v, bool)}

    if isinstance(sbapi_hotf, dict) and isinstance(sbapi_hotf.get("perks"), dict):
        for pid, pinfo in sbapi_hotf["perks"].items():
            if not isinstance(pinfo, dict):
                continue
            key = str(pid).strip()
            if not key:
                continue
            canon = alias_to_id.get(_norm_hotf_key(key))
            if not canon:
                continue
            lvl = _safe_nonneg_int(pinfo.get("level"), 0)
            if pinfo.get("unlocked") is not False and lvl > 0:
                nodes[canon] = max(nodes.get(canon, 0), lvl)
            if canon not in toggles and f"toggle_{canon}" not in toggles and pinfo.get("disabled"):
                toggles[canon] = False
    return nodes, toggles


def _is_foraging_gear_item(item: dict[str, Any]) -> bool:
    iid = str(item.get("id") or "").strip().upper()
    if not iid:
        return False
    if iid in _FORAGING_GEAR_EXACT_IDS:
        return True
    return any(iid.startswith(pref) for pref in _FORAGING_GEAR_PREFIXES)


def _extract_foraging_gear(detail: dict[str, Any]) -> list[dict[str, Any]]:
    gear = detail.get("gear") if isinstance(detail.get("gear"), dict) else {}
    found: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    containers = (
        "inventory",
        "armor",
        "equipment",
        "wardrobe",
        "equipment_wardrobe",
        "ender_chest",
        "personal_vault",
    )
    for loc in containers:
        entries = gear.get(loc)
        if not isinstance(entries, list):
            continue
        for it in entries:
            if not isinstance(it, dict) or not _is_foraging_gear_item(it):
                continue
            iid = str(it.get("id") or "").strip().upper()
            dedup = (iid, loc)
            if dedup in seen:
                continue
            seen.add(dedup)
            found.append(
                {
                    "id": iid,
                    "name": str(it.get("name") or iid),
                    "location": loc,
                    "reforge": it.get("reforge"),
                    "recomb": _safe_nonneg_int(it.get("recomb"), 0),
                }
            )
    bps = gear.get("backpacks")
    if isinstance(bps, dict):
        for slot, items in sorted(bps.items(), key=lambda kv: str(kv[0])):
            if not isinstance(items, list):
                continue
            loc = f"backpack:{slot}"
            for it in items:
                if not isinstance(it, dict) or not _is_foraging_gear_item(it):
                    continue
                iid = str(it.get("id") or "").strip().upper()
                dedup = (iid, loc)
                if dedup in seen:
                    continue
                seen.add(dedup)
                found.append(
                    {
                        "id": iid,
                        "name": str(it.get("name") or iid),
                        "location": loc,
                        "reforge": it.get("reforge"),
                        "recomb": _safe_nonneg_int(it.get("recomb"), 0),
                    }
                )
    return found


def _read_local_foraging_supplements(
    detail: dict[str, Any], instance_dir: Path | None
) -> dict[str, Any]:
    if instance_dir is None:
        return {
            "sbapi_hotf": {},
            "sbapi_whispers": {},
            "galatea_items": {},
            "skyhanni_foraging": {},
        }
    uuid, pname = _extract_identity(detail)
    sbapi_hotf = mc_local.read_skyblockapi_hotf(instance_dir, uuid, pname)
    sbapi_whispers = mc_local.read_skyblockapi_whispers(instance_dir, uuid, pname)
    galatea_items = (
        mc_local.read_skyocean_galatea_items(instance_dir, uuid, pname)
        if uuid and pname
        else {}
    )
    skyhanni_foraging = (
        mc_local.read_skyhanni_profile_section(instance_dir, uuid, pname, "foraging")
        if uuid and pname
        else {}
    )
    return {
        "sbapi_hotf": sbapi_hotf if isinstance(sbapi_hotf, dict) else {},
        "sbapi_whispers": sbapi_whispers if isinstance(sbapi_whispers, dict) else {},
        "galatea_items": galatea_items if isinstance(galatea_items, dict) else {},
        "skyhanni_foraging": skyhanni_foraging if isinstance(skyhanni_foraging, dict) else {},
    }


def _next_perk_whisper_cost(
    perk: dict[str, Any], cur_level: int, *, hotf_tier: int
) -> tuple[str, int | None]:
    max_lvl = _safe_nonneg_int(perk.get("max_level"), 1)
    if cur_level >= max_lvl:
        return (str(perk.get("whisper") or "NONE"), None)
    pid = perk.get("id")
    ptype = str(perk.get("type") or "PERK").upper()
    if ptype in ("UNLEVELABLE", "ABILITY"):
        return ("NONE", 0)
    formula = str(perk.get("cost_formula") or "0").strip()
    if not formula or formula == "0":
        return ("NONE", 0)

    style = str(perk.get("cost_style") or "math")
    if pid == "center_of_the_forest":
        whisper = "NONE" if cur_level == 0 else ("FOREST" if cur_level < 3 else "DESERT")
        arg_lvl = cur_level
    else:
        if cur_level == 0:
            # Unlocking Lv 1 uses 1 Token of the Forest (0 Whispers)
            return ("NONE", 0)
        tier_val = _safe_nonneg_int(perk.get("tier"), 1)
        whisper = "FOREST" if tier_val <= 3 else "DESERT"
        # meowdding hotf.json uses next_level = cur_level + 1 (Wiki Sweep 1->2 = 27, 49->50 = 132,651; sum = 1,758,267)
        arg_lvl = cur_level if style == "sexp" else cur_level + 1

    val = sb_mining.eval_sexp_formula(formula, arg_lvl, hotm=hotf_tier)
    return (whisper, max(0, int(math.floor(val))))


# ---------------------------------------------------------------------------
# Foraging Inspect (Galatea, Torrhus Canyon, HOTF 8, Daily Caps, Hina/Helia)
# ---------------------------------------------------------------------------


def build_foraging_inspect(
    detail: dict | None,
    instance_dir: Path | None = None,
) -> dict[str, Any]:
    """Build structured Foraging (0.28) inspect state for Galatea, Torrhus Canyon, HOTF, and Gear."""
    catalog = load_foraging_catalog(instance_dir)
    d = detail if isinstance(detail, dict) else {}
    sup = _read_local_foraging_supplements(d, instance_dir)

    hotf = d.get("hotf") if isinstance(d.get("hotf"), dict) else {}
    foraging = d.get("foraging") if isinstance(d.get("foraging"), dict) else {}
    foraging_lvl, foraging_xp = _extract_skill_info(d, "foraging")

    hotf_tier = min(HOTF_MAX_TIER, _safe_nonneg_int(hotf.get("tier"), 0))
    hotf_xp = _safe_nonneg_float(hotf.get("xp"), 0.0)
    forest_whispers = _extract_whisper_bucket(hotf, "forest_whispers", sup["sbapi_whispers"], "forest")
    desert_whispers = _extract_whisper_bucket(hotf, "desert_whispers", sup["sbapi_whispers"], "desert")
    nodes, toggles = _collect_hotf_nodes_and_toggles(hotf, sup["sbapi_hotf"], catalog["hotf_perks"])

    cotf_level = min(5, _safe_nonneg_int(nodes.get("center_of_the_forest"), 0))
    extra_cap = min(7, _safe_nonneg_int(foraging.get("extra_level_cap"), 0))
    current_cap = FORAGING_BASE_CAP + extra_cap

    # Daily caps (Starlyn 3/day, 250 Tree Gifts / trees cut, 28 unclaimed rewards cap)
    sh_foraging = sup["skyhanni_foraging"]
    daily_starlyn_raw = hotf.get("daily_starlyn_contests")
    if daily_starlyn_raw is None:
        daily_starlyn_raw = foraging.get("daily_starlyn")
    if daily_starlyn_raw is None:
        daily_starlyn_raw = sh_foraging.get("starlynDaily")
    daily_starlyn = _safe_nonneg_int(daily_starlyn_raw, 0) if daily_starlyn_raw is not None else None

    daily_trees_cut = _safe_nonneg_int(hotf.get("daily_trees_cut"), 0)
    daily_trees_cut_day = _safe_nonneg_int(hotf.get("daily_trees_cut_day"), 0)
    daily_log_cut = _safe_nonneg_int(hotf.get("daily_log_cut"), 0)
    daily_log_cut_day = _safe_nonneg_int(hotf.get("daily_log_cut_day"), 0)
    daily_gifts = _safe_nonneg_int(hotf.get("daily_gifts"), 0)

    raw_pbs = foraging.get("starlyn_pbs") if isinstance(foraging.get("starlyn_pbs"), dict) else {}
    starlyn_pbs = {
        str(k).lower(): _safe_nonneg_int(v, 0)
        for k, v in raw_pbs.items()
    }
    for tree_key in ("fig", "mangrove", "helix"):
        starlyn_pbs.setdefault(tree_key, 0)

    raw_tg = foraging.get("tree_gifts") if isinstance(foraging.get("tree_gifts"), dict) else {}
    tree_gift_rows: dict[str, dict[str, Any]] = {}
    for tree_key in ("fig", "mangrove", "helix"):
        cnt = _safe_nonneg_int(raw_tg.get(tree_key), 0)
        milestones = catalog["tree_gift_milestones"].get(tree_key) or [10, 15, 75, 150, 250, 500, 1500]
        reached = sum(1 for m in milestones if cnt >= m)
        nxt = next((m for m in milestones if cnt < m), None)
        tree_gift_rows[tree_key] = {
            "count": cnt,
            "milestones_reached": reached,
            "milestones_total": len(milestones),
            "next_milestone": nxt,
            "milestones": list(milestones),
        }

    raw_ff = foraging.get("fish_family")
    if isinstance(raw_ff, dict):
        fish_family_count = len(raw_ff)
        fish_family: Any = raw_ff
    elif isinstance(raw_ff, list):
        fish_family = [str(x) for x in raw_ff if x is not None]
        fish_family_count = len(fish_family)
    else:
        fish_family = []
        fish_family_count = 0

    foraging_gear = _extract_foraging_gear(d)
    galatea_raw = sup["galatea_items"]
    huntaxe_raw = galatea_raw.get("huntaxeItem") if isinstance(galatea_raw, dict) else None
    absorbed_weapon = (
        {
            "id": str(huntaxe_raw.get("id") or ""),
            "mc_id": str(huntaxe_raw.get("mc_id") or ""),
            "name": str(huntaxe_raw.get("name") or ""),
            "count": _safe_nonneg_int(huntaxe_raw.get("count"), 1),
            "note": "Absorbed weapon hint from SkyOcean galatea_items.json (huntaxeItem) — NOT the complete tool inventory.",
        }
        if isinstance(huntaxe_raw, dict) and (huntaxe_raw.get("id") or huntaxe_raw.get("name"))
        else None
    )
    toolkit_raw = galatea_raw.get("toolkitItems") if isinstance(galatea_raw, dict) else []
    skyocean_toolkit = list(toolkit_raw) if isinstance(toolkit_raw, list) else []

    early_profile = foraging_lvl < 12 or (hotf_tier == 0 and hotf_xp == 0 and not nodes)
    unlock_checklist = list(_LOCKED_FORAGING_CHECKLIST) if early_profile else []

    return {
        "early_profile": early_profile,
        "unlock_checklist": unlock_checklist,
        "foraging_level": foraging_lvl,
        "foraging_xp": foraging_xp,
        "level_cap": {
            "base_cap": FORAGING_BASE_CAP,
            "collection_milestones_max": FORAGING_COLLECTION_CAP,
            "agatha_max": FORAGING_AGATHA_CAP,
            "miria_max": FORAGING_MIRIA_CAP,
            "total_cap": FORAGING_MAX_CAP,
            "extra_level_cap_unlocked": extra_cap,
            "current_cap": current_cap,
            "breakdown": "50 + 3 collection + 2 Agatha + 2 Miria = 57",
        },
        "hotf": {
            "tier": hotf_tier,
            "max_tier": HOTF_MAX_TIER,
            "xp": hotf_xp,
            "max_xp": HOTF_MAX_XP,
            "xp_to_max": max(0.0, float(HOTF_MAX_XP) - hotf_xp),
            "selected_ability": str(hotf.get("selected_ability") or "None"),
            "tokens_spent": _safe_nonneg_int(hotf.get("tokens_spent"), 0),
            "tokens_max": HOTF_TOKENS_MAX,
            "perk_count": len(catalog["hotf_perks"]),
            "unlocked_perks_count": len(nodes),
            "center_of_the_forest_level": cotf_level,
            "center_of_the_forest_warning": CENTER_OF_THE_FOREST_WARNING,
            "forest_whispers": forest_whispers,
            "desert_whispers": desert_whispers,
            "nodes": nodes,
            "toggles": toggles,
            "loadout": sup["sbapi_hotf"].get("current_loadout") or sup["sbapi_whispers"].get("current_loadout") or None,
        },
        "daily_caps": {
            "starlyn_contests_done": daily_starlyn,
            "starlyn_contests_cap": DAILY_STARLYN_CAP,
            "starlyn_hotf_xp_each": DAILY_STARLYN_HOTF_XP,
            "starlyn_whispers_at_hotf8": DAILY_STARLYN_WHISPERS_HOTF8,
            "daily_gifts": daily_gifts,
            "tree_gifts_cap": DAILY_TREE_GIFTS_CAP,
            "daily_trees_cut": daily_trees_cut,
            "trees_cut_cap": DAILY_TREES_CUT_CAP,
            "daily_trees_cut_day": daily_trees_cut_day,
            "daily_log_cut": daily_log_cut,
            "daily_log_cut_day": daily_log_cut_day,
            "unclaimed_rewards_cap": MAX_UNCLAIMED_CONTEST_REWARDS,
        },
        "starlyn_pbs": starlyn_pbs,
        "tree_gifts": tree_gift_rows,
        "tree_gift_bonus_drops": dict(catalog["tree_gift_bonus_drops"]),
        "fish_family": fish_family,
        "fish_family_count": fish_family_count,
        "foraging_gear": foraging_gear,
        "absorbed_weapon": absorbed_weapon,
        "skyocean_toolkit": skyocean_toolkit,
        "hina": dict(catalog["hina"]),
        "helia": dict(catalog["helia"]),
        "api_blind_disclaimer": API_BLIND_DISCLAIMER,
        "catalog_sources": list(catalog["sources"]),
    }


def format_foraging_inspect(insp: dict[str, Any], flt: str | None = None) -> str:
    """Format Foraging 0.28 inspect report for human-readable output."""
    cap = insp.get("level_cap") or {}
    h = insp.get("hotf") or {}
    fw = h.get("forest_whispers") or {}
    dw = h.get("desert_whispers") or {}
    dc = insp.get("daily_caps") or {}

    lines: list[str] = [
        f"=== Foraging (Lv {insp.get('foraging_level', 0)}/{cap.get('current_cap', 50)} | Max Cap {cap.get('total_cap', 57)}) ===",
        f"Cap Breakdown: {cap.get('breakdown', '50 + 3 collection + 2 Agatha + 2 Miria = 57')} "
        f"(Unlocked extra cap: +{cap.get('extra_level_cap_unlocked', 0)}/7)",
    ]
    if insp.get("unlock_checklist"):
        lines.append("Early-Profile Foraging Unlock Checklist:")
        for step in insp["unlock_checklist"]:
            lines.append(f"  - {step}")

    lines.append(
        f"HOTF: Tier {h.get('tier', 0)}/{h.get('max_tier', 8)} "
        f"({int(h.get('xp', 0)):,}/{h.get('max_xp', HOTF_MAX_XP):,} XP) | "
        f"Ability: {h.get('selected_ability', 'None')} | "
        f"Tokens Spent: {h.get('tokens_spent', 0)}/{h.get('tokens_max', HOTF_TOKENS_MAX)} | "
        f"Perks: {h.get('unlocked_perks_count', 0)}/{h.get('perk_count', 36)}"
    )
    lines.append(
        f"  Forest Whispers (T1-3): {fw.get('available', 0):,} avail + {fw.get('spent', 0):,} spent = {fw.get('total', 0):,} total"
    )
    lines.append(
        f"  Desert Whispers (T4-8): {dw.get('available', 0):,} avail + {dw.get('spent', 0):,} spent = {dw.get('total', 0):,} total"
    )
    lines.append(
        f"  Center of the Forest: Lv {h.get('center_of_the_forest_level', 0)}/5 "
        f"({h.get('center_of_the_forest_warning', CENTER_OF_THE_FOREST_WARNING)})"
    )

    starlyn_done = dc.get("starlyn_contests_done")
    starlyn_str = f"{starlyn_done}/{dc.get('starlyn_contests_cap', 3)}" if starlyn_done is not None else f"?/{dc.get('starlyn_contests_cap', 3)} (API-blind)"
    lines.append(
        f"Daily Caps: Starlyn Contests {starlyn_str} (+1,200 HOTF XP or 1,200 Whispers at HOTF 8) | "
        f"Tree Gifts {dc.get('daily_gifts', 0)}/{dc.get('tree_gifts_cap', 250)} | "
        f"Trees Cut {dc.get('daily_trees_cut', 0)}/{dc.get('trees_cut_cap', 250)} | "
        f"Unclaimed Rewards Cap: {dc.get('unclaimed_rewards_cap', 28)} (Agatha + Miria)"
    )

    pbs = insp.get("starlyn_pbs") or {}
    lines.append(
        "Starlyn PBs: " + ", ".join(f"{k.title()} {v:,}" for k, v in sorted(pbs.items()))
    )
    lines.append("Tree Gift Milestones:")
    for tname, trow in (insp.get("tree_gifts") or {}).items():
        if flt and flt.lower() not in tname.lower():
            continue
        nxt = trow.get("next_milestone")
        nxt_str = f"next {nxt:,}" if nxt is not None else "MAXED"
        lines.append(
            f"  - {tname.title()}: {trow.get('count', 0):,} "
            f"({trow.get('milestones_reached', 0)}/{trow.get('milestones_total', 7)}, {nxt_str})"
        )

    gear_rows = [
        g for g in (insp.get("foraging_gear") or [])
        if not flt or flt.lower() in f"{g.get('id', '')} {g.get('name', '')}".lower()
    ]
    lines.append(f"Foraging & Hunting Gear (from synced gear, {len(gear_rows)}):")
    if not gear_rows:
        lines.append("  - None detected in synced gear.")
    else:
        for g in gear_rows:
            lines.append(f"  - {g['name']} ({g['id']} in {g['location']})")

    aw = insp.get("absorbed_weapon")
    if aw:
        lines.append(
            f"  Absorbed Weapon (SkyOcean huntaxeItem hint): {aw.get('name')} ({aw.get('id')}) "
            "— absorbed weapon only, NOT complete tool inventory"
        )

    hina = insp.get("hina") or {}
    helia = insp.get("helia") or {}
    lines.append(
        f"NPC Quest Reference (API-blind): "
        f"Hina ({hina.get('location', 'Moonglade Marsh')}, {hina.get('chapters', 7)} Chapters) | "
        f"Helia ({helia.get('location', 'Torrhus Canyon')}, {helia.get('chapters', 7)} Chapters / {helia.get('tasks', 63)} tasks)"
    )
    lines.append(f"Disclaimer: {insp.get('api_blind_disclaimer', API_BLIND_DISCLAIMER)}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Critter Safari Inspect
# ---------------------------------------------------------------------------


def build_safari_inspect(
    detail: dict | None,
    instance_dir: Path | None = None,
) -> dict[str, Any]:
    """Build structured Critter Safari inspect state (37 critters, 4 biomes, 10 milestones)."""
    catalog = load_foraging_catalog(instance_dir)
    d = detail if isinstance(detail, dict) else {}

    foraging_lvl, _ = _extract_skill_info(d, "foraging")
    hunting_lvl, _ = _extract_skill_info(d, "hunting")
    hotf = d.get("hotf") if isinstance(d.get("hotf"), dict) else {}
    hotf_tier = min(HOTF_MAX_TIER, _safe_nonneg_int(hotf.get("tier"), 0))
    safari = d.get("safari") if isinstance(d.get("safari"), dict) else {}

    raw_disc = safari.get("discovered_critters")
    disc_set = {
        str(x).strip().upper()
        for x in (raw_disc if isinstance(raw_disc, (list, tuple, set)) else ())
        if isinstance(x, str) and str(x).strip()
    }
    raw_spark = safari.get("discovered_sparkling_critters")
    spark_set = {
        str(x).strip().upper()
        for x in (raw_spark if isinstance(raw_spark, (list, tuple, set)) else ())
        if isinstance(x, str) and str(x).strip()
    }
    total_spark_captured = _safe_nonneg_int(safari.get("total_captured_sparkling_critters"), 0)

    raw_biome_caps = safari.get("biome_captures")
    biome_captures: dict[str, int] = {b: 0 for b in SAFARI_BIOMES}
    if isinstance(raw_biome_caps, dict):
        for bk, bv in raw_biome_caps.items():
            bkey = str(bk).strip().upper()
            biome_captures[bkey] = _safe_nonneg_int(bv, 0)

    raw_tickets = safari.get("tickets")
    tickets = (
        {str(k).strip().lower(): _safe_nonneg_int(v, 0) for k, v in raw_tickets.items()}
        if isinstance(raw_tickets, dict)
        else {}
    )

    raw_claimed = safari.get("milestone_claimed_tiers")
    claimed_indices: set[int] = set()
    claimed_num_values: set[int] = set()
    if isinstance(raw_claimed, (list, tuple, set)):
        for entry in raw_claimed:
            if isinstance(entry, bool):
                continue
            if isinstance(entry, (int, float)) and math.isfinite(entry):
                val = int(entry)
                if val > 0:
                    claimed_num_values.add(val)
            elif isinstance(entry, str):
                digits = "".join(ch for ch in entry if ch.isdigit())
                if digits:
                    val = int(digits)
                    if val > 0:
                        if "tier" in entry.lower():
                            claimed_indices.add(val)
                        else:
                            claimed_num_values.add(val)

    milestones_seq = list(catalog["safari_milestones"])
    milestones_set = set(milestones_seq)
    if claimed_num_values:
        if any(v > len(milestones_seq) for v in claimed_num_values) or claimed_num_values.issubset(milestones_set):
            claimed_thresholds = claimed_num_values
        else:
            claimed_thresholds = set()
            claimed_indices.update(claimed_num_values)
    else:
        claimed_thresholds = set()

    biomes_out: dict[str, dict[str, Any]] = {
        b: {
            "biome": b,
            "total": 0,
            "discovered": 0,
            "sparkling_discovered": 0,
            "captures": biome_captures.get(b, 0),
            "critters": [],
        }
        for b in SAFARI_BIOMES
    }
    missing_critters: list[dict[str, str]] = []
    missing_sparkling: list[dict[str, str]] = []
    disc_matched = 0
    spark_matched = 0

    for c in catalog["safari_critters"]:
        cid = c["id"]
        biome = c["biome"]
        if biome not in biomes_out:
            biomes_out[biome] = {
                "biome": biome,
                "total": 0,
                "discovered": 0,
                "sparkling_discovered": 0,
                "captures": biome_captures.get(biome, 0),
                "critters": [],
            }
        is_disc = cid in disc_set
        is_spark = cid in spark_set
        if is_disc:
            disc_matched += 1
        else:
            missing_critters.append(dict(c))
        if is_spark:
            spark_matched += 1
        else:
            missing_sparkling.append(dict(c))

        b_obj = biomes_out[biome]
        b_obj["total"] += 1
        if is_disc:
            b_obj["discovered"] += 1
        if is_spark:
            b_obj["sparkling_discovered"] += 1
        b_obj["critters"].append(
            {
                **c,
                "discovered": is_disc,
                "sparkling_discovered": is_spark,
            }
        )

    total_captures = sum(biome_captures.get(b, 0) for b in SAFARI_BIOMES)
    milestones_list: list[dict[str, Any]] = []
    claimed_count = 0
    next_milestone: int | None = None
    for idx, thresh in enumerate(milestones_seq, start=1):
        claimed = (thresh in claimed_thresholds) or (idx in claimed_indices)
        if claimed:
            claimed_count += 1
        elif next_milestone is None:
            next_milestone = thresh
        milestones_list.append(
            {
                "tier": idx,
                "threshold": thresh,
                "claimed": claimed,
                "reached_by_captures": total_captures >= thresh,
            }
        )

    requirements_met = (
        foraging_lvl >= SAFARI_REQ_FORAGING
        and hunting_lvl >= SAFARI_REQ_HUNTING
        and hotf_tier >= SAFARI_REQ_HOTF
    )
    unlock_checklist: list[str] = []
    if not requirements_met:
        unlock_checklist = [
            f"Reach Foraging {SAFARI_REQ_FORAGING} (current: {foraging_lvl}/{SAFARI_REQ_FORAGING}).",
            f"Reach Hunting {SAFARI_REQ_HUNTING} (current: {hunting_lvl}/{SAFARI_REQ_HUNTING}).",
            f"Reach HOTF {SAFARI_REQ_HOTF} (current: {hotf_tier}/{SAFARI_REQ_HOTF}).",
            "Unlock Critter Safari in Torrhus Canyon (37 critters across Cavern, Forest, Haunted, Icy; 10 milestones 5..750).",
        ]

    helia = dict(catalog["helia"])
    return {
        "requirements_met": requirements_met,
        "early_profile": not requirements_met,
        "requirements": {
            "foraging": {"current": foraging_lvl, "required": SAFARI_REQ_FORAGING, "met": foraging_lvl >= SAFARI_REQ_FORAGING},
            "hunting": {"current": hunting_lvl, "required": SAFARI_REQ_HUNTING, "met": hunting_lvl >= SAFARI_REQ_HUNTING},
            "hotf": {"current": hotf_tier, "required": SAFARI_REQ_HOTF, "met": hotf_tier >= SAFARI_REQ_HOTF},
        },
        "unlock_checklist": unlock_checklist,
        "total_critters": len(catalog["safari_critters"]),
        "discovered_count": disc_matched,
        "discovered_sparkling_count": spark_matched,
        "total_captured_sparkling_critters": total_spark_captured,
        "total_biome_captures": total_captures,
        "biomes": biomes_out,
        "missing_critters": missing_critters,
        "missing_sparkling": missing_sparkling,
        "milestones": milestones_list,
        "milestones_claimed_count": claimed_count,
        "milestones_total": len(milestones_list),
        "next_milestone": next_milestone,
        "tickets": tickets,
        "helia": helia,
        "api_blind_disclaimer": API_BLIND_DISCLAIMER,
        "catalog_sources": list(catalog["sources"]),
    }


def format_safari_inspect(insp: dict[str, Any], flt: str | None = None) -> str:
    """Format Critter Safari inspect report for human-readable output."""
    reqs = insp.get("requirements") or {}
    lines: list[str] = [
        f"=== Critter Safari ({insp.get('discovered_count', 0)}/{insp.get('total_critters', 37)} discovered | "
        f"Sparkling: {insp.get('discovered_sparkling_count', 0)} discovered / "
        f"{insp.get('total_captured_sparkling_critters', 0):,} captured) ===",
        f"Requirements: Foraging {reqs.get('foraging', {}).get('current', 0)}/12 | "
        f"Hunting {reqs.get('hunting', {}).get('current', 0)}/15 | "
        f"HOTF {reqs.get('hotf', {}).get('current', 0)}/4 "
        f"({'UNLOCKED' if insp.get('requirements_met') else 'LOCKED'})",
    ]
    if insp.get("unlock_checklist"):
        lines.append("Critter Safari Unlock Checklist:")
        for step in insp["unlock_checklist"]:
            lines.append(f"  - {step}")

    tickets = insp.get("tickets") or {}
    if tickets:
        lines.append("Safari Tickets: " + ", ".join(f"{k}: {v}" for k, v in sorted(tickets.items())))

    lines.append(
        f"Milestones: {insp.get('milestones_claimed_count', 0)}/{insp.get('milestones_total', 10)} claimed "
        f"(Captures: {insp.get('total_biome_captures', 0):,} | Next: {insp.get('next_milestone') or 'MAXED'})"
    )
    lines.append("Biome Breakdown:")
    for bname, bobj in (insp.get("biomes") or {}).items():
        if flt and flt.lower() not in bname.lower() and not any(
            flt.lower() in f"{c.get('id', '')} {c.get('name', '')}".lower()
            for c in (bobj.get("critters") or [])
        ):
            continue
        lines.append(
            f"  - {bname}: {bobj.get('discovered', 0)}/{bobj.get('total', 0)} critters | "
            f"Sparkling {bobj.get('sparkling_discovered', 0)}/{bobj.get('total', 0)} | "
            f"Captures {bobj.get('captures', 0):,}"
        )
        missing_in_biome = [c["name"] for c in (bobj.get("critters") or []) if not c.get("discovered")]
        if missing_in_biome:
            lines.append(f"      Missing: {', '.join(missing_in_biome)}")

    helia = insp.get("helia") or {}
    lines.append(
        f"Torrhus Canyon / Helia (API-blind): {helia.get('chapters', 7)} Chapters / {helia.get('tasks', 63)} tasks"
    )
    lines.append(f"Disclaimer: {insp.get('api_blind_disclaimer', API_BLIND_DISCLAIMER)}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# HOTF 8 Planner
# ---------------------------------------------------------------------------


def compute_hotf_plan(
    detail: dict | None,
    *,
    goal: str = "whispers",
    top: int = 15,
    instance_dir: Path | None = None,
) -> dict[str, Any]:
    """Plan HOTF 8 perk priorities and Forest/Desert Whisper upgrades for whispers|fortune|safari."""
    goal_norm = str(goal or "").strip().lower()
    if goal_norm not in ("whispers", "fortune", "safari"):
        raise ValueError(f"Unsupported HOTF goal {goal!r}; expected whispers|fortune|safari")
    if top is None or isinstance(top, bool) or not isinstance(top, int) or top < 0:
        raise ValueError(f"top must be >= 0, got {top!r}")
    top_n = top

    catalog = load_foraging_catalog(instance_dir)
    d = detail if isinstance(detail, dict) else {}
    sup = _read_local_foraging_supplements(d, instance_dir)
    hotf = d.get("hotf") if isinstance(d.get("hotf"), dict) else {}

    hotf_tier = min(HOTF_MAX_TIER, _safe_nonneg_int(hotf.get("tier"), 0))
    hotf_xp = _safe_nonneg_float(hotf.get("xp"), 0.0)
    xp_to_max = max(0.0, float(HOTF_MAX_XP) - hotf_xp)
    next_tier_xp = float(HOTF_XP[hotf_tier]) if hotf_tier < HOTF_MAX_TIER else float(HOTF_MAX_XP)

    whispers = {
        "FOREST": _extract_whisper_bucket(hotf, "forest_whispers", sup["sbapi_whispers"], "forest"),
        "DESERT": _extract_whisper_bucket(hotf, "desert_whispers", sup["sbapi_whispers"], "desert"),
    }
    nodes, toggles = _collect_hotf_nodes_and_toggles(hotf, sup["sbapi_hotf"], catalog["hotf_perks"])

    perks = catalog["hotf_perks"]
    recs: list[dict[str, Any]] = []
    archetype = catalog["hotf_archetypes"][goal_norm]
    for rank, (pid, reason) in enumerate(archetype, start=1):
        perk = perks.get(pid)
        if not perk:
            continue
        max_lvl = _safe_nonneg_int(perk.get("max_level"), 1)
        cur_lvl = min(nodes.get(pid, 0), max_lvl)
        wtype, next_cost = _next_perk_whisper_cost(perk, cur_lvl, hotf_tier=hotf_tier)
        ptier = _safe_nonneg_int(perk.get("tier"), 1)
        unlocked = hotf_tier >= ptier
        avail = whispers.get(wtype, {}).get("available", 0) if wtype in whispers else 0
        affordable = bool(
            unlocked
            and next_cost is not None
            and (wtype == "NONE" or avail >= next_cost)
        )
        disabled = toggles.get(pid) is False or toggles.get(f"toggle_{pid}") is False
        is_cotf = pid == "center_of_the_forest"
        non_refundable = bool(is_cotf and cur_lvl >= 2 and cur_lvl < max_lvl)
        warning = CENTER_OF_THE_FOREST_WARNING if is_cotf else None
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
                "whisper": wtype,
                "next_cost": next_cost,
                "unlocked_by_hotf": unlocked,
                "affordable_now": affordable,
                "disabled": disabled,
                "non_refundable": non_refundable,
                "warning": warning,
                "reason": reason,
            }
        )

    foraging_lvl, _ = _extract_skill_info(d, "foraging")
    early_profile = hotf_tier < 4 or foraging_lvl < 12
    unlock_checklist = list(_LOCKED_FORAGING_CHECKLIST) if early_profile else []

    limit = None if top_n == 0 else top_n
    return {
        "goal": goal_norm,
        "hotf_tier": hotf_tier,
        "hotf_xp": hotf_xp,
        "hotf_max_tier": HOTF_MAX_TIER,
        "hotf_max_xp": HOTF_MAX_XP,
        "hotf_tokens_max": HOTF_TOKENS_MAX,
        "hotf_perk_count": len(perks),
        "next_tier_xp": next_tier_xp,
        "xp_to_max": xp_to_max,
        "selected_ability": str(hotf.get("selected_ability") or "None"),
        "tokens_spent": _safe_nonneg_int(hotf.get("tokens_spent"), 0),
        "whispers": whispers,
        "center_of_the_forest_level": min(5, _safe_nonneg_int(nodes.get("center_of_the_forest"), 0)),
        "center_of_the_forest_warning": CENTER_OF_THE_FOREST_WARNING,
        "daily_caps": dict(catalog["daily_caps"]),
        "hina": dict(catalog["hina"]),
        "helia": dict(catalog["helia"]),
        "early_profile": early_profile,
        "unlock_checklist": unlock_checklist,
        "recommendations": recs[:limit] if limit is not None else recs,
        "api_blind_disclaimer": API_BLIND_DISCLAIMER,
        "catalog_sources": list(catalog["sources"]),
    }


def format_hotf_plan(res: dict[str, Any]) -> str:
    """Format HOTF 8 plan for human-readable output."""
    lines: list[str] = [
        f"=== HOTF Plan ({res.get('goal', 'whispers').upper()} | HOTF {res.get('hotf_tier', 0)}/{res.get('hotf_max_tier', 8)} | "
        f"{int(res.get('hotf_xp', 0)):,}/{res.get('hotf_max_xp', HOTF_MAX_XP):,} XP | {res.get('hotf_perk_count', 36)} perks) ===",
        f"Ability: {res.get('selected_ability', 'None')} | Tokens Spent: {res.get('tokens_spent', 0)}/{res.get('hotf_tokens_max', HOTF_TOKENS_MAX)} | "
        f"XP to HOTF 8: {int(res.get('xp_to_max', 0)):,}",
    ]
    whispers = res.get("whispers") or {}
    lines.append(
        "Whispers (avail / total): "
        + ", ".join(
            f"{k.title()} {v.get('available', 0):,}/{v.get('total', 0):,}"
            for k, v in whispers.items()
        )
    )
    lines.append(
        f"Warning: {res.get('center_of_the_forest_warning', CENTER_OF_THE_FOREST_WARNING)} "
        f"(Current Center of the Forest Lv {res.get('center_of_the_forest_level', 0)}/5)"
    )
    if res.get("unlock_checklist"):
        lines.append("Early-Profile Unlock Checklist:")
        for step in res["unlock_checklist"]:
            lines.append(f"  - {step}")
    lines.append("Prioritized Perks:")
    for r in res.get("recommendations") or []:
        if r.get("maxed"):
            cost_str = "MAXED"
        elif r.get("next_cost") == 0 or r.get("whisper") == "NONE":
            cost_str = "0 Whispers"
        else:
            cost_str = f"{r.get('next_cost', 0):,} {r.get('whisper', '')} Whispers"
        flags: list[str] = []
        if not r.get("unlocked_by_hotf"):
            flags.append(f"LOCKED(HOTF {r['tier']})")
        elif r.get("affordable_now") and not r.get("maxed"):
            flags.append("AFFORDABLE")
        if r.get("non_refundable"):
            flags.append("NON-REFUNDABLE")
        if r.get("disabled"):
            flags.append("DISABLED")
        flag_str = f" [{' | '.join(flags)}]" if flags else ""
        lines.append(
            f"  {r['rank']}. {r['name']} (T{r['tier']}) Lv {r['current_level']}/{r['max_level']} | Next: {cost_str}{flag_str} — {r['reason']}"
        )
    hina = res.get("hina") or {}
    helia = res.get("helia") or {}
    lines.append(
        f"NPC Reference (API-blind): Hina ({hina.get('location', 'Moonglade Marsh')}, {hina.get('chapters', 7)} Chapters) | "
        f"Helia ({helia.get('location', 'Torrhus Canyon')}, {helia.get('chapters', 7)} Chapters / {helia.get('tasks', 63)} tasks)"
    )
    lines.append(f"Disclaimer: {res.get('api_blind_disclaimer', API_BLIND_DISCLAIMER)}")
    return "\n".join(lines)
