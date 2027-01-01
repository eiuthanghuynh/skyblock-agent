#!/usr/bin/env python3
"""Garden, Composter, Jacob's/Anita, Greenhouse (0.27.2), Mutations, and Garden Chips planner."""

from copy import deepcopy
import datetime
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
from sb_constants import GARDEN_XP  # noqa: E402
import sb_prices  # noqa: E402

_MC_COLOR_RE = re.compile(r"§[0-9a-fk-orA-FK-OR]")

CURRENCY_NAME = "Brass"

COMPOSTER_MAX_SB_XP = 305
COMPOSTER_MAX_TIER = 25
COMPOSTER_BASE_OM_PER_COMPOST = 4000
COMPOSTER_BASE_FUEL_PER_COMPOST = 2000
COMPOSTER_BASE_TIME_SEC = 600
COMPOSTER_TRACKS: tuple[str, ...] = (
    "speed",
    "multi_drop",
    "fuel_cap",
    "organic_matter_cap",
    "cost_reduction",
)

# 61 SB XP per track across all 5 tracks = 305 SB XP total.
_TRACK_SB_XP_CURVE: tuple[int, ...] = (
    (1,) * 7 + (2,) * 6 + (3,) * 6 + (4,) * 6
)
COMPOSTER_TIER_SB_XP: dict[str, tuple[int, ...]] = {
    track: _TRACK_SB_XP_CURVE for track in COMPOSTER_TRACKS
}

GREENHOUSE_UNLOCK_GARDEN_LEVEL = 7
GREENHOUSE_UNIQUE_CROP_BONUS_CAP = 10
GREENHOUSE_MAX_GROWTH_SPEED_PCT = 25
GREENHOUSE_MAX_YIELD_PCT = 25
GREENHOUSE_GRID_SIZE = 10
GREENHOUSE_MAX_SLOTS = 100
GREENHOUSE_DEFAULT_UNLOCKED_TILES: frozenset[tuple[int, int]] = frozenset(
    (r, c)
    for r in range(3, 7)
    for c in range(3, 7)
    if (r, c) not in {(3, 3), (3, 6), (6, 3), (6, 6)}
)
EXCLUDED_MUTATION_IDS: frozenset[str] = frozenset({"DEAD_PLANT"})

JACOBS_BRACKETS: dict[str, int] = {
    "diamond": 2,
    "platinum": 5,
    "gold": 10,
    "silver": 30,
    "bronze": 60,
}
FARMING_CAP_GOLD_UNIQUE_REQUIRED = 10
MAX_LARVA_CONSUMED = 5
TOTAL_PLOTS = 24

# Exact verified 5x5 Garden Plot Grid (from skyhanni/neurepo/constants/garden.json)
# (x, y) where x in 0..4 (col left->right), y in 0..4 (row top->bottom).
GARDEN_PLOT_GRID_COORDS: dict[int, tuple[int, int]] = {
    21: (0, 0), 13: (1, 0), 9: (2, 0), 14: (3, 0), 22: (4, 0),
    15: (0, 1), 5: (1, 1), 1: (2, 1), 6: (3, 1), 16: (4, 1),
    10: (0, 2), 2: (1, 2), 0: (2, 2), 3: (3, 2), 11: (4, 2),
    17: (0, 3), 7: (1, 3), 4: (2, 3), 8: (3, 3), 18: (4, 3),
    23: (0, 4), 19: (1, 4), 12: (2, 4), 20: (3, 4), 24: (4, 4),
}
_COORDS_TO_PLOT_ID: dict[tuple[int, int], int] = {
    coord: pid for pid, coord in GARDEN_PLOT_GRID_COORDS.items()
}

API_PLOT_KEY_TO_ID: dict[str, int] = {
    "beginner_1": 2,
    "beginner_2": 1,
    "beginner_3": 4,
    "beginner_4": 3,
    "intermediate_1": 5,
    "intermediate_2": 7,
    "intermediate_3": 6,
    "intermediate_4": 8,
    "advanced_1": 15,
    "advanced_2": 10,
    "advanced_3": 17,
    "advanced_4": 13,
    "advanced_5": 19,
    "advanced_6": 9,
    "advanced_7": 12,
    "advanced_8": 14,
    "advanced_9": 20,
    "advanced_10": 16,
    "advanced_11": 11,
    "advanced_12": 18,
    "expert_1": 21,
    "expert_2": 23,
    "expert_3": 22,
    "expert_4": 24,
}
PLOT_ID_TO_API_KEY: dict[int, str] = {
    **{pid: key for key, pid in API_PLOT_KEY_TO_ID.items()},
    0: "barn",
}

_PRESET_LIMITATION_NOTE = (
    "Hypixel does not store preset filenames after pasting a plot. "
    "Set each plot's Desk Icon or Name in /desk -> Configure Plots so crops are tracked directly."
)

_MC_ICON_TO_CROP: dict[str, str] = {
    "minecraft:wheat": "Wheat",
    "minecraft:hay_block": "Wheat",
    "minecraft:wheat_seeds": "Wheat",
    "minecraft:carrot": "Carrot",
    "minecraft:carrots": "Carrot",
    "minecraft:golden_carrot": "Carrot",
    "minecraft:potato": "Potato",
    "minecraft:potatoes": "Potato",
    "minecraft:baked_potato": "Potato",
    "minecraft:pumpkin": "Pumpkin",
    "minecraft:carved_pumpkin": "Pumpkin",
    "minecraft:jack_o_lantern": "Pumpkin",
    "minecraft:melon": "Melon",
    "minecraft:melon_slice": "Melon",
    "minecraft:melon_block": "Melon",
    "minecraft:sugar_cane": "Sugar Cane",
    "minecraft:reeds": "Sugar Cane",
    "minecraft:cactus": "Cactus",
    "minecraft:cocoa_beans": "Cocoa Beans",
    "minecraft:cocoa": "Cocoa Beans",
    "minecraft:ink_sack:3": "Cocoa Beans",
    "minecraft:red_mushroom": "Mushroom",
    "minecraft:brown_mushroom": "Mushroom",
    "minecraft:mushroom_stew": "Mushroom",
    "minecraft:nether_wart": "Nether Wart",
    "minecraft:nether_stalk": "Nether Wart",
    "minecraft:sunflower": "Sunflower",
    "minecraft:double_plant": "Sunflower",
    "minecraft:cornflower": "Moonflower",
    "minecraft:blue_orchid": "Moonflower",
    "minecraft:rose_bush": "Wild Rose",
    "minecraft:poppy": "Wild Rose",
    "minecraft:red_rose": "Wild Rose",
    "WHEAT": "Wheat",
    "ENCHANTED_WHEAT": "Wheat",
    "ENCHANTED_HAY_BALE": "Wheat",
    "CARROT_ITEM": "Carrot",
    "CARROT": "Carrot",
    "POTATO_ITEM": "Potato",
    "POTATO": "Potato",
    "PUMPKIN": "Pumpkin",
    "MELON": "Melon",
    "MELON_BLOCK": "Melon",
    "SUGAR_CANE": "Sugar Cane",
    "CACTUS": "Cactus",
    "INK_SACK:3": "Cocoa Beans",
    "INK_SACK-3": "Cocoa Beans",
    "COCOA": "Cocoa Beans",
    "MUSHROOM_COLLECTION": "Mushroom",
    "RED_MUSHROOM": "Mushroom",
    "BROWN_MUSHROOM": "Mushroom",
    "NETHER_STALK": "Nether Wart",
    "NETHER_WART": "Nether Wart",
    "DOUBLE_PLANT": "Sunflower",
    "SUNFLOWER": "Sunflower",
    "MOONFLOWER": "Moonflower",
    "WILD_ROSE": "Wild Rose",
}

_PLOT_NAME_CROP_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bwheat\b", re.IGNORECASE), "Wheat"),
    (re.compile(r"\bcarrots?\b", re.IGNORECASE), "Carrot"),
    (re.compile(r"\bpotato(?:es)?\b", re.IGNORECASE), "Potato"),
    (re.compile(r"\bpumpkins?\b", re.IGNORECASE), "Pumpkin"),
    (re.compile(r"\bmelons?\b", re.IGNORECASE), "Melon"),
    (re.compile(r"\b(?:sugar\s*cane|cane)\b", re.IGNORECASE), "Sugar Cane"),
    (re.compile(r"\bcactus(?:es)?\b", re.IGNORECASE), "Cactus"),
    (re.compile(r"\bcocoa(?:\s*beans?)?\b", re.IGNORECASE), "Cocoa Beans"),
    (re.compile(r"\b(?:mushrooms?|shrooms?)\b", re.IGNORECASE), "Mushroom"),
    (re.compile(r"\b(?:nether\s*wart|warts?)\b", re.IGNORECASE), "Nether Wart"),
    (re.compile(r"\bsunflowers?\b", re.IGNORECASE), "Sunflower"),
    (re.compile(r"\bmoonflowers?\b", re.IGNORECASE), "Moonflower"),
    (re.compile(r"\bwild\s*roses?\b", re.IGNORECASE), "Wild Rose"),
)

_GREENHOUSE_CROP_MIN_REQS: dict[str, int] = {
    "DOUBLE_PLANT": 11,
    "MOONFLOWER": 11,
    "WILD_ROSE": 12,
}
_GREENHOUSE_TIER_CROP_IDS: frozenset[str] = frozenset(_GREENHOUSE_CROP_MIN_REQS)

_CROP_DEFS: tuple[dict[str, Any], ...] = (
    {"id": "WHEAT", "name": "Wheat", "garden_req": 1, "personal_best": 1_000_000},
    {"id": "CARROT_ITEM", "name": "Carrot", "garden_req": 2, "personal_best": 3_000_000},
    {"id": "POTATO_ITEM", "name": "Potato", "garden_req": 3, "personal_best": 3_000_000},
    {"id": "PUMPKIN", "name": "Pumpkin", "garden_req": 4, "personal_best": 1_000_000},
    {"id": "SUGAR_CANE", "name": "Sugar Cane", "garden_req": 5, "personal_best": 2_000_000},
    {"id": "MELON", "name": "Melon", "garden_req": 6, "personal_best": 5_000_000},
    {"id": "CACTUS", "name": "Cactus", "garden_req": 7, "personal_best": 2_000_000},
    {"id": "INK_SACK:3", "name": "Cocoa Beans", "garden_req": 8, "personal_best": 3_000_000},
    {"id": "MUSHROOM_COLLECTION", "name": "Mushroom", "garden_req": 9, "personal_best": 1_000_000},
    {"id": "NETHER_STALK", "name": "Nether Wart", "garden_req": 10, "personal_best": 3_000_000},
    {"id": "DOUBLE_PLANT", "name": "Sunflower", "garden_req": 11, "personal_best": 2_000_000},
    {"id": "MOONFLOWER", "name": "Moonflower", "garden_req": 11, "personal_best": 2_000_000},
    {"id": "WILD_ROSE", "name": "Wild Rose", "garden_req": 12, "personal_best": 2_000_000},
)

_CROP_ALIASES: dict[str, str] = {
    "WHEAT": "WHEAT",
    "CARROT": "CARROT_ITEM",
    "CARROT_ITEM": "CARROT_ITEM",
    "POTATO": "POTATO_ITEM",
    "POTATO_ITEM": "POTATO_ITEM",
    "PUMPKIN": "PUMPKIN",
    "SUGAR_CANE": "SUGAR_CANE",
    "MELON": "MELON",
    "CACTUS": "CACTUS",
    "COCOA": "INK_SACK:3",
    "COCOA_BEANS": "INK_SACK:3",
    "INK_SACK:3": "INK_SACK:3",
    "INK_SACK-3": "INK_SACK:3",
    "MUSHROOM": "MUSHROOM_COLLECTION",
    "MUSHROOM_COLLECTION": "MUSHROOM_COLLECTION",
    "NETHER_WART": "NETHER_STALK",
    "NETHER_STALK": "NETHER_STALK",
    "SUNFLOWER": "DOUBLE_PLANT",
    "DOUBLE_PLANT": "DOUBLE_PLANT",
    "MOONFLOWER": "MOONFLOWER",
    "WILD_ROSE": "WILD_ROSE",
}

_CROP_UPGRADE_BRASS_COSTS: tuple[int, ...] = (5, 10, 20, 50, 100, 500, 1000, 2000, 4000)

# 40 unique Greenhouse Mutations in 0.27.2 / 0.28 (DEAD_PLANT explicitly excluded).
_MUTATIONS_40: tuple[dict[str, str], ...] = (
    {"id": "PHANTOMLEAF", "name": "Phantomleaf", "rarity": "LEGENDARY"},
    {"id": "TIMESTALK", "name": "Timestalk", "rarity": "LEGENDARY"},
    {"id": "GODSEED", "name": "Godseed", "rarity": "LEGENDARY"},
    {"id": "JERRYFLOWER", "name": "Jerryflower", "rarity": "LEGENDARY"},
    {"id": "DEVOURER", "name": "Devourer", "rarity": "LEGENDARY"},
    {"id": "GLASSCORN", "name": "Glasscorn", "rarity": "LEGENDARY"},
    {"id": "ALL_IN_ALOE", "name": "All-in Aloe", "rarity": "LEGENDARY"},
    {"id": "ZOMBUD", "name": "Zombud", "rarity": "EPIC"},
    {"id": "THUNDERLING", "name": "Thunderling", "rarity": "EPIC"},
    {"id": "TURTLELLINI", "name": "Turtlellini", "rarity": "EPIC"},
    {"id": "STARTLEVINE", "name": "Startlevine", "rarity": "EPIC"},
    {"id": "STOPLIGHT_PETAL", "name": "Stoplight Petal", "rarity": "EPIC"},
    {"id": "PUFFERCLOUD", "name": "Puffercloud", "rarity": "EPIC"},
    {"id": "SHELLFRUIT", "name": "Shellfruit", "rarity": "EPIC"},
    {"id": "CHORUS_FRUIT", "name": "Chorus Fruit", "rarity": "EPIC"},
    {"id": "PLANTBOY_ADVANCE", "name": "PlantBoy Advance", "rarity": "EPIC"},
    {"id": "SNOOZLING", "name": "Snoozling", "rarity": "RARE"},
    {"id": "SOGGYBUD", "name": "Soggybud", "rarity": "RARE"},
    {"id": "MAGIC_JELLYBEAN", "name": "Magic Jellybean", "rarity": "RARE"},
    {"id": "NOCTILUME", "name": "Noctilume", "rarity": "RARE"},
    {"id": "DO_NOT_EAT_SHROOM", "name": "Do-not-eat-shroom", "rarity": "RARE"},
    {"id": "FLESHTRAP", "name": "Fleshtrap", "rarity": "RARE"},
    {"id": "CHEESEBITE", "name": "Cheesebite", "rarity": "RARE"},
    {"id": "CHLORONITE", "name": "Chloronite", "rarity": "RARE"},
    {"id": "BLASTBERRY", "name": "Blastberry", "rarity": "RARE"},
    {"id": "THORNSHADE", "name": "Thornshade", "rarity": "UNCOMMON"},
    {"id": "CREAMBLOOM", "name": "Creambloom", "rarity": "UNCOMMON"},
    {"id": "DUSKBLOOM", "name": "Duskbloom", "rarity": "UNCOMMON"},
    {"id": "CINDERSHADE", "name": "Cindershade", "rarity": "UNCOMMON"},
    {"id": "COALROOT", "name": "Coalroot", "rarity": "UNCOMMON"},
    {"id": "CHOCOBERRY", "name": "Chocoberry", "rarity": "UNCOMMON"},
    {"id": "WITHERBLOOM", "name": "Witherbloom", "rarity": "COMMON"},
    {"id": "SHADEVINE", "name": "Shadevine", "rarity": "COMMON"},
    {"id": "VEILSHROOM", "name": "Veilshroom", "rarity": "COMMON"},
    {"id": "LONELILY", "name": "Lonelily", "rarity": "COMMON"},
    {"id": "SCOURROOT", "name": "Scourroot", "rarity": "COMMON"},
    {"id": "DUSTGRAIN", "name": "Dustgrain", "rarity": "COMMON"},
    {"id": "GLOOMGOURD", "name": "Gloomgourd", "rarity": "COMMON"},
    {"id": "ASHWREATH", "name": "Ashwreath", "rarity": "COMMON"},
    {"id": "CHOCONUT", "name": "Choconut", "rarity": "COMMON"},
)

# 10 BZ-tradeable Garden Chips (excludes TUTORIAL_GARDEN_CHIP).
_GARDEN_CHIPS: tuple[dict[str, str], ...] = (
    {"id": "CROPSHOT_GARDEN_CHIP", "name": "Cropshot Chip", "short_key": "cropshot"},
    {"id": "EVERGREEN_GARDEN_CHIP", "name": "Evergreen Chip", "short_key": "evergreen"},
    {"id": "HYPERCHARGE_GARDEN_CHIP", "name": "Hypercharge Chip", "short_key": "hypercharge"},
    {"id": "MECHAMIND_GARDEN_CHIP", "name": "Mechamind Chip", "short_key": "mechamind"},
    {"id": "OVERDRIVE_GARDEN_CHIP", "name": "Overdrive Chip", "short_key": "overdrive"},
    {"id": "QUICKDRAW_GARDEN_CHIP", "name": "Quickdraw Chip", "short_key": "quickdraw"},
    {"id": "RAREFINDER_GARDEN_CHIP", "name": "Rarefinder Chip", "short_key": "rarefinder"},
    {"id": "SOWLEDGE_GARDEN_CHIP", "name": "Sowledge Chip", "short_key": "sowledge"},
    {"id": "SYNTHESIS_GARDEN_CHIP", "name": "Synthesis Chip", "short_key": "synthesis"},
    {"id": "VERMIN_VAPORIZER_GARDEN_CHIP", "name": "Vermin Vaporizer Chip", "short_key": "vermin_vaporizer"},
)

_CHIP_RARITY_COSTS: dict[str, int] = {
    "rare": 1,
    "epic": 4,
    "legendary": 16,
    "total": 21,
}

# 19 Sowdust upgrade steps (Lv 1 -> Lv 20) summing to 25,000,000 non-tradeable Sowdust/chip.
_CHIP_SOWDUST_CURVE: tuple[int, ...] = (
    100_000, 200_000, 300_000, 400_000, 550_000,
    700_000, 850_000, 1_000_000, 1_150_000, 1_300_000,
    1_450_000, 1_600_000, 1_750_000, 1_900_000, 2_050_000,
    2_200_000, 2_350_000, 2_500_000, 2_650_000,
)

_DEFAULT_GREENHOUSE_DESK_COSTS: dict[str, dict[str, Any]] = {
    "plot_2": {
        "slot": 2,
        "label": "Greenhouse #2",
        "brass": 0,
        "ETHEREAL_VINE": 100,
        "ENCHANTED_COMPOST": 10,
        "items": {"ETHEREAL_VINE": 100, "ENCHANTED_COMPOST": 10},
    },
    "plot_3": {
        "slot": 3,
        "label": "Greenhouse #3",
        "brass": 0,
        "ETHEREAL_VINE": 150,
        "ENCHANTED_COMPOST": 20,
        "items": {"ETHEREAL_VINE": 150, "ENCHANTED_COMPOST": 20},
    },
}

_DEFAULT_GREENHOUSE_UPGRADES: dict[str, list[dict[str, Any]]] = {
    "GROWTH_SPEED": [
        {"brass": 50, "items": {"COMPOST": 5}},
        {"brass": 100, "items": {"COMPOST": 5}},
        {"brass": 250, "items": {"COMPOST": 5}},
        {"brass": 500, "items": {"COMPOST": 5}},
        {"brass": 1000, "items": {"ENCHANTED_COMPOST": 1}},
        {"brass": 2000, "items": {"ENCHANTED_COMPOST": 2}},
        {"brass": 3000, "items": {"ENCHANTED_COMPOST": 3}},
        {"brass": 4000, "items": {"ENCHANTED_COMPOST": 4}},
        {"brass": 5000, "items": {"ENCHANTED_COMPOST": 5}},
    ],
    "YIELD": [
        {"brass": 50, "items": {"COMPOST": 5}},
        {"brass": 100, "items": {"COMPOST": 5}},
        {"brass": 250, "items": {"COMPOST": 5}},
        {"brass": 500, "items": {"COMPOST": 5}},
        {"brass": 1000, "items": {"ENCHANTED_COMPOST": 1}},
        {"brass": 2000, "items": {"ENCHANTED_COMPOST": 2}},
        {"brass": 3000, "items": {"ENCHANTED_COMPOST": 3}},
        {"brass": 4000, "items": {"ENCHANTED_COMPOST": 4}},
        {"brass": 5000, "items": {"ENCHANTED_COMPOST": 5}},
    ],
    "PLOT_LIMIT": [
        {"brass": 0, "items": {"ENCHANTED_COMPOST": 10, "ETHEREAL_VINE": 100}},
        {"brass": 0, "items": {"ENCHANTED_COMPOST": 20, "ETHEREAL_VINE": 150}},
    ],
}

_DEFAULT_COMPOSTER_UPGRADES: dict[str, list[dict[str, Any]]] = {
    "speed": [
        {"brass": 100, "items": {"ENCHANTED_WHEAT": 128}},
        {"brass": 150, "items": {"ENCHANTED_GOLDEN_CARROT": 2}},
        {"brass": 200, "items": {"ENCHANTED_WHEAT": 256}},
        {"brass": 250, "items": {"ENCHANTED_GOLDEN_CARROT": 4}},
        {"brass": 300, "items": {"ENCHANTED_WHEAT": 512}},
        {"brass": 350, "items": {"ENCHANTED_GOLDEN_CARROT": 8}},
        {"brass": 400, "items": {"ENCHANTED_HAY_BALE": 8}},
        {"brass": 500, "items": {"ENCHANTED_GOLDEN_CARROT": 16, "CROPIE": 3}},
        {"brass": 600, "items": {"ENCHANTED_HAY_BALE": 12, "CROPIE": 6}},
        {"brass": 700, "items": {"ENCHANTED_GOLDEN_CARROT": 32, "CROPIE": 12}},
        {"brass": 800, "items": {"ENCHANTED_HAY_BALE": 16, "CROPIE": 24}},
        {"brass": 900, "items": {"ENCHANTED_GOLDEN_CARROT": 40, "CROPIE": 48}},
        {"brass": 1000, "items": {"ENCHANTED_HAY_BALE": 24, "CROPIE": 96}},
        {"brass": 1200, "items": {"ENCHANTED_GOLDEN_CARROT": 48, "SQUASH": 3}},
        {"brass": 1400, "items": {"ENCHANTED_HAY_BALE": 32, "SQUASH": 6}},
        {"brass": 1600, "items": {"ENCHANTED_GOLDEN_CARROT": 64, "SQUASH": 12}},
        {"brass": 1800, "items": {"ENCHANTED_HAY_BALE": 40, "SQUASH": 24}},
        {"brass": 2000, "items": {"ENCHANTED_GOLDEN_CARROT": 96, "SQUASH": 48}},
        {"brass": 2250, "items": {"ENCHANTED_HAY_BALE": 48, "SQUASH": 96}},
        {"brass": 2500, "items": {"ENCHANTED_GOLDEN_CARROT": 128, "FERMENTO": 3}},
        {"brass": 2750, "items": {"ENCHANTED_HAY_BALE": 64, "FERMENTO": 6}},
        {"brass": 3000, "items": {"ENCHANTED_GOLDEN_CARROT": 192, "FERMENTO": 12}},
        {"brass": 3300, "items": {"ENCHANTED_HAY_BALE": 96, "CONDENSED_FERMENTO": 2}},
        {"brass": 3600, "items": {"ENCHANTED_GOLDEN_CARROT": 256, "CONDENSED_FERMENTO": 4}},
        {"brass": 4000, "items": {"ENCHANTED_HAY_BALE": 128, "CONDENSED_FERMENTO": 8}},
    ],
    "multi_drop": [
        {"brass": 100, "items": {"ENCHANTED_BAKED_POTATO": 1}},
        {"brass": 150, "items": {"ENCHANTED_PUMPKIN": 64}},
        {"brass": 200, "items": {"ENCHANTED_BAKED_POTATO": 2}},
        {"brass": 250, "items": {"POLISHED_PUMPKIN": 1}},
        {"brass": 300, "items": {"ENCHANTED_BAKED_POTATO": 4}},
        {"brass": 350, "items": {"POLISHED_PUMPKIN": 2}},
        {"brass": 400, "items": {"ENCHANTED_BAKED_POTATO": 8}},
        {"brass": 500, "items": {"POLISHED_PUMPKIN": 4, "CROPIE": 3}},
        {"brass": 600, "items": {"ENCHANTED_BAKED_POTATO": 16, "CROPIE": 6}},
        {"brass": 700, "items": {"POLISHED_PUMPKIN": 8, "CROPIE": 12}},
        {"brass": 800, "items": {"ENCHANTED_BAKED_POTATO": 32, "CROPIE": 24}},
        {"brass": 900, "items": {"POLISHED_PUMPKIN": 16, "CROPIE": 48}},
        {"brass": 1000, "items": {"ENCHANTED_BAKED_POTATO": 48, "CROPIE": 96}},
        {"brass": 1200, "items": {"POLISHED_PUMPKIN": 24, "SQUASH": 3}},
        {"brass": 1400, "items": {"ENCHANTED_BAKED_POTATO": 64, "SQUASH": 6}},
        {"brass": 1600, "items": {"POLISHED_PUMPKIN": 32, "SQUASH": 12}},
        {"brass": 1800, "items": {"ENCHANTED_BAKED_POTATO": 80, "SQUASH": 24}},
        {"brass": 2000, "items": {"POLISHED_PUMPKIN": 48, "SQUASH": 48}},
        {"brass": 2250, "items": {"ENCHANTED_BAKED_POTATO": 112, "SQUASH": 96}},
        {"brass": 2500, "items": {"POLISHED_PUMPKIN": 64, "FERMENTO": 3}},
        {"brass": 2750, "items": {"ENCHANTED_BAKED_POTATO": 144, "FERMENTO": 6}},
        {"brass": 3000, "items": {"POLISHED_PUMPKIN": 96, "FERMENTO": 12}},
        {"brass": 3300, "items": {"ENCHANTED_BAKED_POTATO": 176, "CONDENSED_FERMENTO": 2}},
        {"brass": 3600, "items": {"POLISHED_PUMPKIN": 128, "CONDENSED_FERMENTO": 4}},
        {"brass": 4000, "items": {"ENCHANTED_BAKED_POTATO": 224, "CONDENSED_FERMENTO": 8}},
    ],
    "fuel_cap": [
        {"brass": 100, "items": {"ENCHANTED_SUGAR_CANE": 1}},
        {"brass": 150, "items": {"ENCHANTED_MELON_BLOCK": 4}},
        {"brass": 200, "items": {"ENCHANTED_SUGAR_CANE": 2}},
        {"brass": 250, "items": {"ENCHANTED_MELON_BLOCK": 8}},
        {"brass": 300, "items": {"ENCHANTED_SUGAR_CANE": 4}},
        {"brass": 350, "items": {"ENCHANTED_MELON_BLOCK": 16}},
        {"brass": 400, "items": {"ENCHANTED_SUGAR_CANE": 8}},
        {"brass": 500, "items": {"ENCHANTED_MELON_BLOCK": 32, "CROPIE": 3}},
        {"brass": 600, "items": {"ENCHANTED_SUGAR_CANE": 16, "CROPIE": 6}},
        {"brass": 700, "items": {"ENCHANTED_MELON_BLOCK": 40, "CROPIE": 12}},
        {"brass": 800, "items": {"ENCHANTED_SUGAR_CANE": 32, "CROPIE": 24}},
        {"brass": 900, "items": {"ENCHANTED_MELON_BLOCK": 48, "CROPIE": 48}},
        {"brass": 1000, "items": {"ENCHANTED_SUGAR_CANE": 40, "CROPIE": 96}},
        {"brass": 1200, "items": {"ENCHANTED_MELON_BLOCK": 64, "SQUASH": 3}},
        {"brass": 1400, "items": {"ENCHANTED_SUGAR_CANE": 48, "SQUASH": 6}},
        {"brass": 1600, "items": {"ENCHANTED_MELON_BLOCK": 96, "SQUASH": 12}},
        {"brass": 1800, "items": {"ENCHANTED_SUGAR_CANE": 64, "SQUASH": 24}},
        {"brass": 2000, "items": {"ENCHANTED_MELON_BLOCK": 128, "SQUASH": 48}},
        {"brass": 2250, "items": {"ENCHANTED_SUGAR_CANE": 96, "SQUASH": 96}},
        {"brass": 2500, "items": {"ENCHANTED_MELON_BLOCK": 192, "FERMENTO": 3}},
        {"brass": 2750, "items": {"ENCHANTED_SUGAR_CANE": 144, "FERMENTO": 6}},
        {"brass": 3000, "items": {"ENCHANTED_MELON_BLOCK": 288, "FERMENTO": 12}},
        {"brass": 3300, "items": {"ENCHANTED_SUGAR_CANE": 192, "CONDENSED_FERMENTO": 2}},
        {"brass": 3600, "items": {"ENCHANTED_MELON_BLOCK": 384, "CONDENSED_FERMENTO": 4}},
        {"brass": 4000, "items": {"ENCHANTED_SUGAR_CANE": 256, "CONDENSED_FERMENTO": 8}},
    ],
    "organic_matter_cap": [
        {"brass": 100, "items": {"ENCHANTED_CACTUS": 1}},
        {"brass": 150, "items": {"ENCHANTED_COOKIE": 3}},
        {"brass": 200, "items": {"ENCHANTED_CACTUS": 2}},
        {"brass": 250, "items": {"ENCHANTED_COOKIE": 6}},
        {"brass": 300, "items": {"ENCHANTED_CACTUS": 4}},
        {"brass": 350, "items": {"ENCHANTED_COOKIE": 12}},
        {"brass": 400, "items": {"ENCHANTED_CACTUS": 7}},
        {"brass": 500, "items": {"ENCHANTED_COOKIE": 24, "CROPIE": 3}},
        {"brass": 600, "items": {"ENCHANTED_CACTUS": 10, "CROPIE": 6}},
        {"brass": 700, "items": {"ENCHANTED_COOKIE": 48, "CROPIE": 12}},
        {"brass": 800, "items": {"ENCHANTED_CACTUS": 16, "CROPIE": 24}},
        {"brass": 900, "items": {"ENCHANTED_COOKIE": 64, "CROPIE": 48}},
        {"brass": 1000, "items": {"ENCHANTED_CACTUS": 24, "CROPIE": 96}},
        {"brass": 1200, "items": {"ENCHANTED_COOKIE": 96, "SQUASH": 3}},
        {"brass": 1400, "items": {"ENCHANTED_CACTUS": 32, "SQUASH": 6}},
        {"brass": 1600, "items": {"ENCHANTED_COOKIE": 128, "SQUASH": 12}},
        {"brass": 1800, "items": {"ENCHANTED_CACTUS": 40, "SQUASH": 24}},
        {"brass": 2000, "items": {"ENCHANTED_COOKIE": 160, "SQUASH": 48}},
        {"brass": 2250, "items": {"ENCHANTED_CACTUS": 48, "SQUASH": 96}},
        {"brass": 2500, "items": {"ENCHANTED_COOKIE": 208, "FERMENTO": 3}},
        {"brass": 2750, "items": {"ENCHANTED_CACTUS": 64, "FERMENTO": 6}},
        {"brass": 3000, "items": {"ENCHANTED_COOKIE": 256, "FERMENTO": 12}},
        {"brass": 3300, "items": {"ENCHANTED_CACTUS": 96, "CONDENSED_FERMENTO": 2}},
        {"brass": 3600, "items": {"ENCHANTED_COOKIE": 320, "CONDENSED_FERMENTO": 4}},
        {"brass": 4000, "items": {"ENCHANTED_CACTUS": 128, "CONDENSED_FERMENTO": 8}},
    ],
    "cost_reduction": [
        {"brass": 100, "items": {"ENCHANTED_BROWN_MUSHROOM": 32}},
        {"brass": 150, "items": {"MUTANT_NETHER_STALK": 1}},
        {"brass": 200, "items": {"ENCHANTED_HUGE_MUSHROOM_2": 2}},
        {"brass": 250, "items": {"MUTANT_NETHER_STALK": 2}},
        {"brass": 300, "items": {"ENCHANTED_HUGE_MUSHROOM_1": 4}},
        {"brass": 350, "items": {"MUTANT_NETHER_STALK": 4}},
        {"brass": 400, "items": {"ENCHANTED_HUGE_MUSHROOM_2": 8}},
        {"brass": 500, "items": {"MUTANT_NETHER_STALK": 8, "CROPIE": 3}},
        {"brass": 600, "items": {"ENCHANTED_HUGE_MUSHROOM_1": 16, "CROPIE": 6}},
        {"brass": 700, "items": {"MUTANT_NETHER_STALK": 16, "CROPIE": 12}},
        {"brass": 800, "items": {"ENCHANTED_HUGE_MUSHROOM_2": 24, "CROPIE": 24}},
        {"brass": 900, "items": {"MUTANT_NETHER_STALK": 32, "CROPIE": 48}},
        {"brass": 1000, "items": {"ENCHANTED_HUGE_MUSHROOM_1": 32, "CROPIE": 96}},
        {"brass": 1200, "items": {"MUTANT_NETHER_STALK": 48, "SQUASH": 3}},
        {"brass": 1400, "items": {"ENCHANTED_HUGE_MUSHROOM_2": 48, "SQUASH": 6}},
        {"brass": 1600, "items": {"MUTANT_NETHER_STALK": 64, "SQUASH": 12}},
        {"brass": 1800, "items": {"ENCHANTED_HUGE_MUSHROOM_1": 64, "SQUASH": 24}},
        {"brass": 2000, "items": {"MUTANT_NETHER_STALK": 80, "SQUASH": 48}},
        {"brass": 2250, "items": {"ENCHANTED_HUGE_MUSHROOM_2": 96, "SQUASH": 96}},
        {"brass": 2500, "items": {"MUTANT_NETHER_STALK": 112, "FERMENTO": 3}},
        {"brass": 2750, "items": {"ENCHANTED_HUGE_MUSHROOM_1": 128, "FERMENTO": 6}},
        {"brass": 3000, "items": {"MUTANT_NETHER_STALK": 160, "FERMENTO": 12}},
        {"brass": 3300, "items": {"ENCHANTED_HUGE_MUSHROOM_2": 160, "CONDENSED_FERMENTO": 2}},
        {"brass": 3600, "items": {"MUTANT_NETHER_STALK": 224, "CONDENSED_FERMENTO": 4}},
        {"brass": 4000, "items": {"ENCHANTED_HUGE_MUSHROOM_1": 192, "CONDENSED_FERMENTO": 8}},
    ],
}

_DEFAULT_ORGANIC_MATTER: dict[str, float] = {
    "CROPIE": 2500.0,
    "SQUASH": 10000.0,
    "FERMENTO": 20000.0,
    "HELIANTHUS": 30000.0,
    "FLOWERING_BOUQUET": 6000.0,
    "WHEAT": 1.0,
    "CARROT_ITEM": 0.29,
    "POTATO_ITEM": 0.33,
    "PUMPKIN": 1.0,
    "MELON": 0.2,
    "RED_MUSHROOM": 1.0,
    "INK_SACK:3": 0.4,
    "SUGAR_CANE": 0.5,
    "NETHER_STALK": 0.33,
    "SEEDS": 1.0,
    "BROWN_MUSHROOM": 1.0,
    "CACTUS": 0.5,
    "DOUBLE_PLANT": 0.5,
    "WILD_ROSE": 0.5,
    "ENCHANTED_WHEAT": 160.0,
    "ENCHANTED_HAY_BALE": 25600.0,
    "BOX_OF_SEEDS": 25600.0,
}

_DEFAULT_FUEL: dict[str, int] = {
    "BIOFUEL": 3000,
    "VOLTA": 10000,
    "OIL_BARREL": 10000,
    "SUNFLOWER_OIL": 20000,
}

_DEFAULT_ANITA_CAP_TIERS: dict[int, dict[str, int]] = {
    1: {"gold_medals": 1, "jacob_tickets": 0},
    2: {"gold_medals": 1, "jacob_tickets": 50},
    3: {"gold_medals": 1, "jacob_tickets": 50},
    4: {"gold_medals": 1, "jacob_tickets": 100},
    5: {"gold_medals": 1, "jacob_tickets": 100},
    6: {"gold_medals": 2, "jacob_tickets": 150},
    7: {"gold_medals": 2, "jacob_tickets": 150},
    8: {"gold_medals": 2, "jacob_tickets": 200},
    9: {"gold_medals": 2, "jacob_tickets": 250},
    10: {"gold_medals": 3, "jacob_tickets": 500},
}

_DEFAULT_ANITA_TIERS: dict[int, dict[str, int]] = {
    1: {"gold_medals": 1, "jacob_tickets": 0},
    2: {"gold_medals": 1, "jacob_tickets": 50},
    3: {"gold_medals": 1, "jacob_tickets": 50},
    4: {"gold_medals": 2, "jacob_tickets": 100},
    5: {"gold_medals": 2, "jacob_tickets": 100},
    6: {"gold_medals": 3, "jacob_tickets": 150},
    7: {"gold_medals": 3, "jacob_tickets": 150},
    8: {"gold_medals": 4, "jacob_tickets": 200},
    9: {"gold_medals": 4, "jacob_tickets": 200},
    10: {"gold_medals": 5, "jacob_tickets": 250},
    11: {"gold_medals": 6, "jacob_tickets": 300},
    12: {"gold_medals": 7, "jacob_tickets": 350},
    13: {"gold_medals": 8, "jacob_tickets": 400},
    14: {"gold_medals": 9, "jacob_tickets": 450},
    15: {"gold_medals": 10, "jacob_tickets": 1000},
}

_DEFAULT_SKYMART: dict[str, dict[str, Any]] = {
    "DEDICATION;1": {"display": "Dedication I", "price": 250, "currency": "Brass"},
    "GREEN_THUMB;1": {"display": "Green Thumb I", "price": 1500, "currency": "Brass"},
    "SOWLEDGE_GARDEN_CHIP": {"display": "Sowledge Chip", "price": 200, "currency": "Brass"},
    "CROPSHOT_GARDEN_CHIP": {"display": "Cropshot Chip", "price": 200, "currency": "Brass"},
    "LOTUS_BRACELET": {"display": "Lotus Bracelet", "price": 50, "currency": "Brass"},
    "LOTUS_BELT": {"display": "Lotus Belt", "price": 100, "currency": "Brass"},
    "LOTUS_NECKLACE": {"display": "Lotus Necklace", "price": 150, "currency": "Brass"},
    "LOTUS_CLOAK": {"display": "Lotus Cloak", "price": 200, "currency": "Brass"},
    "BLOSSOM_BRACELET": {"display": "Blossom Bracelet", "price": 400, "currency": "Brass"},
    "BLOSSOM_BELT": {"display": "Blossom Belt", "price": 600, "currency": "Brass"},
    "BLOSSOM_NECKLACE": {"display": "Blossom Necklace", "price": 800, "currency": "Brass"},
    "BLOSSOM_CLOAK": {"display": "Blossom Cloak", "price": 1000, "currency": "Brass"},
    "YELLOW_BANDANA": {"display": "Yellow Bandana", "price": 500, "currency": "Brass"},
    "SKYMART_BROCHURE": {"display": "Skymart Brochure", "price": 100, "currency": "Brass"},
    "BIOFUEL": {"display": "Biofuel", "price": 20000, "currency": "coins"},
}

_LOCKED_UNLOCK_CHECKLIST: tuple[str, ...] = (
    "Reach SkyBlock Level 5 / Farming V and talk to Sam on the Hub to unlock The Garden.",
    "Complete Sam's starter visitor request to earn initial Brass and unlock Crop Milestones.",
    "Unlock beginner plots (+3 Farming Fortune per unlocked plot) using Compost and Brass.",
    "Unlock the Composter to convert Organic Matter (4,000 base) + Fuel (2,000 base) into Compost (305 SB XP across upgrades).",
    "Reach Garden 7 to unlock the Greenhouse (40 unique Mutations, 10 Garden Chips, unique-crop bonus cap 10).",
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


def _strip_mc(text: object) -> str:
    return _MC_COLOR_RE.sub("", str(text or "")).strip()


def _normalize_currency(raw: object) -> str:
    val = str(raw or "").strip().lower()
    if val in ("copper", "brass", ""):
        return CURRENCY_NAME
    return str(raw).strip()


def _read_json_file(path: Path | None) -> Any:
    if path is None or not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except (OSError, json.JSONDecodeError, ValueError):
        return None


def _normalize_crop_id(raw: object) -> str:
    key = str(raw or "").strip().upper().replace("-", ":")
    return _CROP_ALIASES.get(key, key)


def _normalize_chip_id(raw: object) -> str | None:
    key = str(raw or "").strip().upper()
    if not key or key == "TUTORIAL_GARDEN_CHIP":
        return None
    for chip in _GARDEN_CHIPS:
        if key == chip["id"] or key == chip["short_key"].upper():
            return chip["id"]
    if not key.endswith("_GARDEN_CHIP"):
        cand = f"{key}_GARDEN_CHIP"
        for chip in _GARDEN_CHIPS:
            if cand == chip["id"]:
                return chip["id"]
    return None


def _normalize_bz_item_id(item_id: str) -> str:
    raw = str(item_id or "").strip().upper()
    if raw == "INK_SACK-3":
        return "INK_SACK:3"
    if raw == "INK_SACK-2":
        return "INK_SACK:2"
    return raw


def _normalize_composter_tier_entry(raw_entry: dict[str, Any]) -> dict[str, Any]:
    brass = _extract_brass(raw_entry)
    items: dict[str, int] = {}
    nested_items = raw_entry.get("items")
    if isinstance(nested_items, dict):
        for k, v in nested_items.items():
            qty = _safe_nonneg_int(v, 0)
            if qty > 0:
                items[_normalize_bz_item_id(str(k))] = qty
    else:
        for k, v in raw_entry.items():
            if k in ("copper", "brass", "upgrade"):
                continue
            qty = _safe_nonneg_int(v, 0)
            if qty > 0:
                items[_normalize_bz_item_id(str(k))] = qty
    return {"brass": brass, "items": items}


def load_garden_catalog(instance_dir: Path | None = None) -> dict[str, Any]:
    """Load Garden 0.28 baseline catalog and overlay read-only modpack repo files when present."""
    catalog: dict[str, Any] = {
        "currency": CURRENCY_NAME,
        "sources": ["embedded_0.28"],
        "crops": deepcopy(list(_CROP_DEFS)),
        "crop_upgrade_brass_costs": list(_CROP_UPGRADE_BRASS_COSTS),
        "mutations": deepcopy(list(_MUTATIONS_40)),
        "greenhouse_rules": {
            "unlock_garden_level": GREENHOUSE_UNLOCK_GARDEN_LEVEL,
            "unique_crop_bonus_cap": GREENHOUSE_UNIQUE_CROP_BONUS_CAP,
            "max_growth_speed_bonus_pct": GREENHOUSE_MAX_GROWTH_SPEED_PCT,
            "max_yield_bonus_pct": GREENHOUSE_MAX_YIELD_PCT,
            "unwatered_behavior": "halt_growth",
            "unwatered_note": "Unwatered plants halt growth rather than die (minimum mutation value + decay timer).",
        },
        "greenhouse_desk_costs": deepcopy(_DEFAULT_GREENHOUSE_DESK_COSTS),
        "greenhouse_upgrades": deepcopy(_DEFAULT_GREENHOUSE_UPGRADES),
        "garden_chips": deepcopy(list(_GARDEN_CHIPS)),
        "chip_rarity_costs": dict(_CHIP_RARITY_COSTS),
        "chip_sowdust_curve": list(_CHIP_SOWDUST_CURVE),
        "chip_sowdust_per_chip": sum(_CHIP_SOWDUST_CURVE),
        "chip_sowdust_total": sum(_CHIP_SOWDUST_CURVE) * len(_GARDEN_CHIPS),
        "composter": {
            "base_organic_matter": COMPOSTER_BASE_OM_PER_COMPOST,
            "base_fuel": COMPOSTER_BASE_FUEL_PER_COMPOST,
            "base_time_seconds": COMPOSTER_BASE_TIME_SEC,
            "max_tier": COMPOSTER_MAX_TIER,
            "tracks": list(COMPOSTER_TRACKS),
            "total_sb_xp": COMPOSTER_MAX_SB_XP,
            "tier_sb_xp": {k: list(v) for k, v in COMPOSTER_TIER_SB_XP.items()},
            "upgrades": deepcopy(_DEFAULT_COMPOSTER_UPGRADES),
            "organic_matter": dict(_DEFAULT_ORGANIC_MATTER),
            "fuel": dict(_DEFAULT_FUEL),
        },
        "jacobs_brackets": dict(JACOBS_BRACKETS),
        "farming_cap_gold_unique_required": FARMING_CAP_GOLD_UNIQUE_REQUIRED,
        "anita_cap_tiers": deepcopy(_DEFAULT_ANITA_CAP_TIERS),
        "anita_tiers": deepcopy(_DEFAULT_ANITA_TIERS),
        "skymart": deepcopy(_DEFAULT_SKYMART),
        "garden_xp": list(GARDEN_XP),
        "total_plots": TOTAL_PLOTS,
    }

    if instance_dir is None:
        return catalog

    pv_path = mc_local.resolve_modpack_repo_file(instance_dir, "pv/garden_data.json")
    pv_data = _read_json_file(pv_path)
    if isinstance(pv_data, dict):
        catalog["sources"].append("pv/garden_data.json")
        muts_raw = pv_data.get("mutations")
        if isinstance(muts_raw, list) and muts_raw:
            seen_m: set[str] = set()
            parsed_muts: list[dict[str, str]] = []
            for entry in muts_raw:
                if not isinstance(entry, dict):
                    continue
                mid = str(entry.get("id") or "").strip().upper()
                if not mid or mid in EXCLUDED_MUTATION_IDS or mid in seen_m:
                    continue
                seen_m.add(mid)
                parsed_muts.append(
                    {
                        "id": mid,
                        "name": _strip_mc(entry.get("name") or mid),
                        "rarity": str(entry.get("rarity") or "COMMON").strip().upper(),
                    }
                )
            if parsed_muts:
                catalog["mutations"] = parsed_muts

        comp_raw = pv_data.get("composter_data")
        if isinstance(comp_raw, dict):
            for track_key, track_obj in comp_raw.items():
                tname = str(track_key or "").strip().lower()
                if tname not in COMPOSTER_TRACKS or not isinstance(track_obj, dict):
                    continue
                ups = track_obj.get("upgrades")
                if isinstance(ups, list) and ups:
                    catalog["composter"]["upgrades"][tname] = [
                        _normalize_composter_tier_entry(u)
                        for u in ups
                        if isinstance(u, dict)
                    ]

        gh_up = pv_data.get("greenhouse_upgrades")
        if isinstance(gh_up, dict):
            for uk, uobj in gh_up.items():
                if not isinstance(uobj, dict) or not isinstance(uobj.get("upgrades"), list):
                    continue
                norm_list = [
                    _normalize_composter_tier_entry(u)
                    for u in uobj["upgrades"]
                    if isinstance(u, dict)
                ]
                if norm_list:
                    catalog["greenhouse_upgrades"][str(uk).strip().upper()] = norm_list
            plot_lim = catalog["greenhouse_upgrades"].get("PLOT_LIMIT") or []
            if len(plot_lim) >= 2:
                for slot_idx, key_name in ((0, "plot_2"), (1, "plot_3")):
                    items = dict(plot_lim[slot_idx].get("items") or {})
                    catalog["greenhouse_desk_costs"][key_name] = {
                        "slot": slot_idx + 2,
                        "label": f"Greenhouse #{slot_idx + 2}",
                        "brass": _safe_nonneg_int(plot_lim[slot_idx].get("brass"), 0),
                        "ETHEREAL_VINE": _safe_nonneg_int(items.get("ETHEREAL_VINE"), 0),
                        "ENCHANTED_COMPOST": _safe_nonneg_int(items.get("ENCHANTED_COMPOST"), 0),
                        "items": items,
                    }

        chips_raw = pv_data.get("chips")
        if isinstance(chips_raw, list) and len(chips_raw) == 19:
            curve = [_safe_nonneg_int(v, 0) for v in chips_raw]
            if sum(curve) > 0:
                catalog["chip_sowdust_curve"] = curve
                catalog["chip_sowdust_per_chip"] = sum(curve)
                catalog["chip_sowdust_total"] = sum(curve) * len(catalog["garden_chips"])

        misc_raw = pv_data.get("misc")
        if isinstance(misc_raw, dict):
            parsed_cap = _parse_anita_tier_list(misc_raw.get("farming_level_cap"))
            if parsed_cap:
                catalog["anita_cap_tiers"].update(parsed_cap)
            parsed_ff = _parse_anita_tier_list(misc_raw.get("extra_farming_fortune"))
            if parsed_ff:
                catalog["anita_tiers"].update(parsed_ff)

    neu_garden_path = mc_local.resolve_modpack_repo_file(
        instance_dir,
        "skyhanni/neurepo/constants/garden.json",
        "constants/garden.json",
    )
    neu_garden = _read_json_file(neu_garden_path)
    if isinstance(neu_garden, dict):
        catalog["sources"].append("neurepo/constants/garden.json")
        raw_cu = neu_garden.get("crop_upgrades")
        if isinstance(raw_cu, list) and raw_cu:
            catalog["crop_upgrade_brass_costs"] = [_safe_nonneg_int(v, 0) for v in raw_cu]
        raw_cr = neu_garden.get("crop_requirements")
        if isinstance(raw_cr, dict):
            req_overrides: dict[str, int] = {}
            for k, v in raw_cr.items():
                cid = _normalize_crop_id(str(k))
                req_lvl = _safe_nonneg_int(v, 0)
                if req_lvl > 0:
                    req_overrides[cid] = req_lvl
            for cdef in catalog["crops"]:
                if cdef["id"] in req_overrides:
                    min_req = _GREENHOUSE_CROP_MIN_REQS.get(cdef["id"], 1)
                    cdef["garden_req"] = max(min_req, req_overrides[cdef["id"]])

    skymart_path = mc_local.resolve_modpack_repo_file(
        instance_dir,
        "skyhanni/neurepo/constants/skymart.json",
        "constants/skymart.json",
    )
    skymart_raw = _read_json_file(skymart_path)
    if isinstance(skymart_raw, dict):
        catalog["sources"].append("neurepo/constants/skymart.json")
        parsed_sm: dict[str, dict[str, Any]] = {}
        for item_id, entry in skymart_raw.items():
            if not isinstance(entry, dict):
                continue
            cid = str(item_id or "").strip()
            if not cid:
                continue
            parsed_sm[cid] = {
                "display": _strip_mc(entry.get("display") or cid),
                "price": _safe_nonneg_int(entry.get("price"), 0),
                "currency": _normalize_currency(entry.get("currency")),
            }
        if parsed_sm:
            catalog["skymart"] = parsed_sm

    sh_garden_path = mc_local.resolve_modpack_repo_file(
        instance_dir,
        "skyhanni/shrepo/constants/Garden.json",
    )
    sh_garden = _read_json_file(sh_garden_path)
    if isinstance(sh_garden, dict):
        catalog["sources"].append("shrepo/constants/Garden.json")
        om_raw = sh_garden.get("organic_matter")
        if isinstance(om_raw, dict):
            om_map: dict[str, float] = {}
            for k, v in om_raw.items():
                val = _safe_nonneg_float(v, 0.0)
                if val > 0:
                    om_map[_normalize_bz_item_id(str(k))] = val
            if om_map:
                catalog["composter"]["organic_matter"].update(om_map)
        fuel_raw = sh_garden.get("fuel")
        if isinstance(fuel_raw, dict):
            fuel_map: dict[str, int] = {}
            for k, v in fuel_raw.items():
                val = _safe_nonneg_int(v, 0)
                if val > 0:
                    fuel_map[_normalize_bz_item_id(str(k))] = val
            if fuel_map:
                catalog["composter"]["fuel"].update(fuel_map)

    anita_path = mc_local.resolve_modpack_repo_file(
        instance_dir,
        "skyhanni/shrepo/constants/AnitaUpgradeCosts.json",
        "constants/AnitaUpgradeCosts.json",
    )
    anita_raw = _read_json_file(anita_path)
    if isinstance(anita_raw, dict) and isinstance(anita_raw.get("level_price"), dict):
        catalog["sources"].append("shrepo/constants/AnitaUpgradeCosts.json")
        parsed_anita: dict[int, dict[str, int]] = {}
        for k, v in anita_raw["level_price"].items():
            if not isinstance(v, dict):
                continue
            tier_num = _safe_nonneg_int(k, 0)
            if tier_num > 0:
                parsed_anita[tier_num] = {
                    "gold_medals": _safe_nonneg_int(v.get("gold_medals"), 0),
                    "jacob_tickets": _safe_nonneg_int(v.get("jacob_tickets"), 0),
                }
        if parsed_anita:
            catalog["anita_tiers"].update(parsed_anita)

    return catalog


def _parse_anita_tier_list(raw_list: object) -> dict[int, dict[str, int]]:
    if not isinstance(raw_list, list):
        return {}
    out: dict[int, dict[str, int]] = {}
    for idx, entry in enumerate(raw_list, start=1):
        if not isinstance(entry, dict):
            continue
        g_raw = entry.get("gold_medals") if entry.get("gold_medals") is not None else entry.get("gold_medal")
        t_raw = entry.get("jacob_tickets") if entry.get("jacob_tickets") is not None else entry.get("JACOBS_TICKET")
        out[idx] = {
            "gold_medals": _safe_nonneg_int(g_raw, 0),
            "jacob_tickets": _safe_nonneg_int(t_raw, 0),
        }
    return out


def _extract_brass(garden: dict[str, Any]) -> int:
    for key in ("brass", "copper"):
        raw = garden.get(key)
        if raw is None or isinstance(raw, bool):
            continue
        if isinstance(raw, (int, float)):
            if not math.isfinite(raw) or raw < 0:
                continue
            return int(raw)
        try:
            parsed = float(str(raw).strip())
        except (TypeError, ValueError):
            continue
        if math.isfinite(parsed) and parsed >= 0:
            return int(parsed)
    return 0


def _compute_composter_state(garden: dict[str, Any], catalog: dict[str, Any]) -> dict[str, Any]:
    comp_raw = garden.get("composter")
    comp = comp_raw if isinstance(comp_raw, dict) else {}
    om = _safe_nonneg_float(comp.get("organic_matter"), 0.0)
    fuel_raw = comp.get("fuel_units")
    if fuel_raw is None or isinstance(fuel_raw, bool):
        fuel_raw = comp.get("fuel")
    fuel = _safe_nonneg_float(fuel_raw, 0.0)

    up_raw = comp.get("upgrades")
    up_in = up_raw if isinstance(up_raw, dict) else {}
    up_norm_in = {str(k).strip().lower(): v for k, v in up_in.items()}

    upgrades: dict[str, int] = {}
    sb_xp_earned = 0
    tier_xp_map = catalog["composter"]["tier_sb_xp"]
    for track in COMPOSTER_TRACKS:
        lvl = min(COMPOSTER_MAX_TIER, _safe_nonneg_int(up_norm_in.get(track), 0))
        upgrades[track] = lvl
        curve = tier_xp_map.get(track) or ()
        sb_xp_earned += sum(curve[:lvl])

    sb_xp_earned = min(COMPOSTER_MAX_SB_XP, sb_xp_earned)
    sb_xp_remaining = max(0, COMPOSTER_MAX_SB_XP - sb_xp_earned)

    cost_red_lvl = upgrades["cost_reduction"]
    speed_lvl = upgrades["speed"]
    mult = max(0.0, 1.0 - 0.01 * cost_red_lvl)
    eff_om = int(round(COMPOSTER_BASE_OM_PER_COMPOST * mult))
    eff_fuel = int(round(COMPOSTER_BASE_FUEL_PER_COMPOST * mult))
    eff_time = round(COMPOSTER_BASE_TIME_SEC / (1.0 + 0.2 * speed_lvl), 1)
    multi_drop_chance = round(upgrades["multi_drop"] * 0.03, 4)

    return {
        "organic_matter": om,
        "fuel": fuel,
        "upgrades": upgrades,
        "sb_xp_earned": sb_xp_earned,
        "sb_xp_max": COMPOSTER_MAX_SB_XP,
        "sb_xp_remaining": sb_xp_remaining,
        "effective_om_per_compost": eff_om,
        "effective_fuel_per_compost": eff_fuel,
        "effective_time_seconds": eff_time,
        "multi_drop_chance": multi_drop_chance,
    }


def _compute_chips_state(garden: dict[str, Any], catalog: dict[str, Any]) -> dict[str, Any]:
    chips_raw = garden.get("garden_chips")
    chips_in = chips_raw if isinstance(chips_raw, dict) else {}
    levels: dict[str, int] = {c["id"]: 0 for c in catalog["garden_chips"]}
    for k, v in chips_in.items():
        cid = _normalize_chip_id(str(k))
        if cid is not None and cid in levels:
            lvl = min(20, _safe_nonneg_int(v, 0))
            if lvl > levels[cid]:
                levels[cid] = lvl

    curve = catalog["chip_sowdust_curve"]
    total_per_chip = catalog["chip_sowdust_per_chip"]
    rows: list[dict[str, Any]] = []
    total_levels = 0
    total_chips_remaining = 0
    total_sowdust_remaining = 0

    for chip_def in catalog["garden_chips"]:
        cid = chip_def["id"]
        lvl = levels[cid]
        total_levels += lvl
        if lvl <= 0:
            rarity = "Unowned"
            chips_owned = 0
        elif lvl <= 5:
            rarity = "Rare"
            chips_owned = 1
        elif lvl <= 10:
            rarity = "Epic"
            chips_owned = 5
        else:
            rarity = "Legendary"
            chips_owned = 21

        chips_rem = max(0, 21 - chips_owned)
        # Level 1 requires 0 Sowdust (redeeming 1 Rare chip unlocks Lv 1); Lv 2..20 consume curve[0..18].
        sowdust_spent = sum(curve[: max(0, lvl - 1)])
        sowdust_rem = max(0, total_per_chip - sowdust_spent)
        total_chips_remaining += chips_rem
        total_sowdust_remaining += sowdust_rem
        rows.append(
            {
                "id": cid,
                "name": chip_def["name"],
                "level": lvl,
                "max_level": 20,
                "rarity": rarity,
                "chips_owned": chips_owned,
                "chips_total": 21,
                "chips_remaining": chips_rem,
                "sowdust_spent": sowdust_spent,
                "sowdust_remaining": sowdust_rem,
            }
        )

    return {
        "rows": rows,
        "total_levels": total_levels,
        "max_levels": 20 * len(catalog["garden_chips"]),
        "chips_remaining": total_chips_remaining,
        "chips_total": 21 * len(catalog["garden_chips"]),
        "sowdust_remaining": total_sowdust_remaining,
        "sowdust_total": catalog["chip_sowdust_total"],
    }


def _normalize_greenhouse_slots(raw: object) -> list[dict[str, int]]:
    if not isinstance(raw, (list, tuple)):
        return []
    seen: set[tuple[int, int]] = set()
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        x = entry.get("x")
        z = entry.get("z")
        if (
            isinstance(x, int)
            and not isinstance(x, bool)
            and isinstance(z, int)
            and not isinstance(z, bool)
            and 0 <= x < GREENHOUSE_GRID_SIZE
            and 0 <= z < GREENHOUSE_GRID_SIZE
        ):
            seen.add((z, x))
    return [{"x": x, "z": z} for z, x in sorted(seen)]


def _normalize_positive_ms(raw: object) -> int | None:
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, (int, float)) and math.isfinite(raw) and raw > 0:
        iv = int(raw)
        return iv if iv > 0 else None
    return None


def _parse_bounded_int(raw: object, cap: int) -> int | None:
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, int):
        return min(cap, max(0, raw))
    if isinstance(raw, float):
        if not math.isfinite(raw):
            return None
        return min(cap, max(0, int(raw)))
    try:
        parsed = float(str(raw).strip())
    except (TypeError, ValueError):
        return None
    if not math.isfinite(parsed):
        return None
    return min(cap, max(0, int(parsed)))


def _pick_greenhouse_upgrade(g_val: object, gh_val: object, cap: int) -> int:
    g_int = _parse_bounded_int(g_val, cap)
    gh_int = _parse_bounded_int(gh_val, cap)
    if g_int is not None and g_int > 0:
        return g_int
    if gh_int is not None and gh_int > 0:
        return gh_int
    if g_int is not None:
        return g_int
    if gh_int is not None:
        return gh_int
    return 0


def _compute_greenhouse_state(
    garden: dict[str, Any], level: int, enabled: bool, catalog: dict[str, Any]
) -> dict[str, Any]:
    gh_raw = garden.get("greenhouse")
    gh = gh_raw if isinstance(gh_raw, dict) else {}
    up_raw = gh.get("upgrades")
    up_in = up_raw if isinstance(up_raw, dict) else {}
    up_norm = {str(k).strip().upper(): v for k, v in up_in.items()}
    g_up_raw = garden.get("garden_upgrades")
    g_up_in = g_up_raw if isinstance(g_up_raw, dict) else {}
    g_up_norm = {str(k).strip().upper(): v for k, v in g_up_in.items()}

    upgrades = {
        "growth_speed": _pick_greenhouse_upgrade(g_up_norm.get("GROWTH_SPEED"), up_norm.get("GROWTH_SPEED"), 9),
        "yield": _pick_greenhouse_upgrade(g_up_norm.get("YIELD"), up_norm.get("YIELD"), 9),
        "plot_limit": _pick_greenhouse_upgrade(g_up_norm.get("PLOT_LIMIT"), up_norm.get("PLOT_LIMIT"), 2),
    }

    slots_raw = garden.get("greenhouse_slots")
    if slots_raw is None:
        slots_raw = gh.get("greenhouse_slots")
    greenhouse_slots = _normalize_greenhouse_slots(slots_raw)

    valid_mut_ids = {m["id"]: m for m in catalog["mutations"]}
    raw_discovered = garden.get("discovered_greenhouse_crops")
    discovered_set: set[str] = set()
    discovered_raw_set: set[str] = set()
    if isinstance(raw_discovered, (list, tuple, set)):
        for entry in raw_discovered:
            if not isinstance(entry, str):
                continue
            mid = entry.strip().upper()
            if not mid or mid in EXCLUDED_MUTATION_IDS:
                continue
            discovered_raw_set.add(mid)
            if mid in valid_mut_ids:
                discovered_set.add(mid)
    discovered_list = sorted(discovered_set)
    discovered_raw_list = sorted(discovered_raw_set)

    raw_analyzed = garden.get("analyzed_greenhouse_crops")
    analyzed_list: list[str] = []
    seen_a: set[str] = set()
    if isinstance(raw_analyzed, list):
        for entry in raw_analyzed:
            if not isinstance(entry, str):
                continue
            mid = entry.strip().upper()
            if not mid or mid in EXCLUDED_MUTATION_IDS or mid in seen_a:
                continue
            if mid in valid_mut_ids:
                seen_a.add(mid)
                analyzed_list.append(mid)

    missing_mutations = [m for m in catalog["mutations"] if m["id"] not in seen_a]
    unlocked = bool(enabled and level >= GREENHOUSE_UNLOCK_GARDEN_LEVEL)
    if unlocked:
        unlocked_tile_set = set(GREENHOUSE_DEFAULT_UNLOCKED_TILES) | {
            (s["z"], s["x"]) for s in greenhouse_slots
        }
        unlocked_slots_count = min(
            GREENHOUSE_MAX_SLOTS,
            max(len(GREENHOUSE_DEFAULT_UNLOCKED_TILES), len(unlocked_tile_set)),
        )
    else:
        unlocked_slots_count = 0

    raw_growth_ts = garden.get("last_growth_stage_time")
    if raw_growth_ts is None:
        raw_growth_ts = gh.get("last_growth_stage_time")
    last_growth_stage_time = _normalize_positive_ms(raw_growth_ts)

    return {
        "unlocked": unlocked,
        "unlock_garden_level": GREENHOUSE_UNLOCK_GARDEN_LEVEL,
        "unlocked_slots_count": unlocked_slots_count,
        "max_slots": GREENHOUSE_MAX_SLOTS,
        "greenhouse_slots": greenhouse_slots,
        "upgrades": upgrades,
        "discovered_mutations": discovered_list,
        "discovered_raw": discovered_raw_list,
        "discovered_count": len(discovered_list),
        "analyzed_mutations": analyzed_list,
        "analyzed_count": len(analyzed_list),
        "total_mutations": len(catalog["mutations"]),
        "missing_count": len(missing_mutations),
        "missing_mutations": missing_mutations,
        "last_growth_stage_time": last_growth_stage_time,
        "unique_crop_bonus_cap": GREENHOUSE_UNIQUE_CROP_BONUS_CAP,
        "rules": dict(catalog["greenhouse_rules"]),
        "desk_costs": deepcopy(catalog["greenhouse_desk_costs"]),
    }


def _compute_jacobs_state(garden: dict[str, Any]) -> dict[str, Any]:
    jc_raw = garden.get("jacobs_contest")
    jc = jc_raw if isinstance(jc_raw, dict) else {}

    medals_raw = jc.get("medals_inv")
    medals_in = medals_raw if isinstance(medals_raw, dict) else {}
    medals_inv = {
        b: _safe_nonneg_int(medals_in.get(b), 0)
        for b in ("bronze", "silver", "gold")
    }

    perks_raw = jc.get("perks")
    perks_in = perks_raw if isinstance(perks_raw, dict) else {}
    farming_cap_tier = min(10, _safe_nonneg_int(perks_in.get("farming_level_cap"), 0))
    extra_ff_tier = min(15, _safe_nonneg_int(perks_in.get("double_drops"), 0))

    ub_raw = jc.get("unique_brackets")
    ub_in = ub_raw if isinstance(ub_raw, dict) else {}
    brackets_out: dict[str, list[str]] = {}
    for b in ("diamond", "platinum", "gold", "silver", "bronze"):
        raw_list = ub_in.get(b)
        if isinstance(raw_list, list):
            normed = sorted(
                {_normalize_crop_id(c) for c in raw_list if isinstance(c, str) and c.strip()}
            )
            brackets_out[b] = normed
        else:
            brackets_out[b] = []

    gold_plus = set(brackets_out["gold"]) | set(brackets_out["platinum"]) | set(brackets_out["diamond"])
    pb_raw = jc.get("personal_bests")
    personal_bests: dict[str, int] = {}
    if isinstance(pb_raw, dict):
        for k, v in pb_raw.items():
            cid = _normalize_crop_id(k)
            val = _safe_nonneg_int(v, 0)
            if cid and val > personal_bests.get(cid, 0):
                personal_bests[cid] = val

    return {
        "medals_inv": medals_inv,
        "farming_cap_tier": farming_cap_tier,
        "farming_cap_max": 10,
        "farming_level_cap": 50 + farming_cap_tier,
        "extra_ff_tier": extra_ff_tier,
        "extra_ff_max": 15,
        "unique_brackets": brackets_out,
        "unique_gold_count": len(gold_plus),
        "farming_cap_gold_required": FARMING_CAP_GOLD_UNIQUE_REQUIRED,
        "personal_bests": personal_bests,
        "brackets_pct": dict(JACOBS_BRACKETS),
    }


def _read_skyhanni_garden_supplement(detail: dict[str, Any], instance_dir: Path | None) -> dict[str, Any]:
    if instance_dir is None or not isinstance(detail, dict):
        return {}
    meta = detail.get("meta")
    if not isinstance(meta, dict):
        return {}
    uuid = str(meta.get("uuid") or "").strip()
    profile_name = str(meta.get("profile_name") or "").strip()
    if not uuid or not profile_name:
        return {}
    raw = mc_local.read_skyhanni_profile_section(instance_dir, uuid, profile_name, "garden")
    if not isinstance(raw, dict) or not raw:
        return {}
    drops_raw = raw.get("visitorDrops")
    if isinstance(drops_raw, dict):
        brass_drop = _safe_nonneg_int(
            drops_raw.get("brass") if drops_raw.get("brass") is not None else drops_raw.get("copper"),
            0,
        )
        return {"visitor_drops_brass": brass_drop}
    return {}


def build_garden_inspect(
    detail: dict | None,
    instance_dir: Path | None = None,
    *,
    plots_grid: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build structured Garden inspect summary (supports locked profiles and legacy copper key)."""
    d = detail if isinstance(detail, dict) else {}
    g_raw = d.get("garden")
    g = g_raw if isinstance(g_raw, dict) else {}
    catalog = load_garden_catalog(instance_dir)

    enabled = bool(g.get("enabled") is True)
    level = max(1 if enabled else 0, min(15, _safe_nonneg_int(g.get("level"), 1 if enabled else 0)))
    xp = _safe_nonneg_float(g.get("xp"), 0.0)
    brass = _extract_brass(g)

    composter = _compute_composter_state(g, catalog)
    greenhouse = _compute_greenhouse_state(g, level, enabled, catalog)
    chips = _compute_chips_state(g, catalog)
    jacobs = _compute_jacobs_state(g)
    sh_supp = _read_skyhanni_garden_supplement(d, instance_dir)

    unlocked_plots_raw = g.get("unlocked_plots_ids")
    if isinstance(unlocked_plots_raw, list):
        unlocked_plots_ids = [str(p) for p in unlocked_plots_raw if isinstance(p, str) and p.strip()]
    else:
        unlocked_plots_ids = []
    unlocked_plots = max(len(unlocked_plots_ids), _safe_nonneg_int(g.get("unlocked_plots"), 0))
    unlocked_plots = min(TOTAL_PLOTS, unlocked_plots)

    crops_collected_raw = g.get("crop_milestones")
    crops_collected_in = crops_collected_raw if isinstance(crops_collected_raw, dict) else {}
    crops_collected_norm: dict[str, int] = {}
    for k, v in crops_collected_in.items():
        cid = _normalize_crop_id(k)
        crops_collected_norm[cid] = crops_collected_norm.get(cid, 0) + _safe_nonneg_int(v, 0)

    crop_up_raw = g.get("crop_upgrade_levels")
    crop_up_in = crop_up_raw if isinstance(crop_up_raw, dict) else {}
    crop_up_norm: dict[str, int] = {}
    for k, v in crop_up_in.items():
        cid = _normalize_crop_id(k)
        crop_up_norm[cid] = min(9, max(crop_up_norm.get(cid, 0), _safe_nonneg_int(v, 0)))

    crops_rows: list[dict[str, Any]] = []
    for cdef in catalog["crops"]:
        cid = cdef["id"]
        highest_b = None
        for b in ("diamond", "platinum", "gold", "silver", "bronze"):
            if cid in jacobs["unique_brackets"][b]:
                highest_b = b
                break
        crops_rows.append(
            {
                "id": cid,
                "name": cdef["name"],
                "garden_req": _safe_nonneg_int(cdef.get("garden_req"), 1),
                "collected": crops_collected_norm.get(cid, 0),
                "upgrade_level": crop_up_norm.get(cid, 0),
                "personal_best": jacobs["personal_bests"].get(cid, 0),
                "highest_bracket": highest_b,
            }
        )

    active_comm_raw = g.get("active_commissions")
    active_comm = active_comm_raw if isinstance(active_comm_raw, dict) else {}

    raw_skin = g.get("selected_barn_skin")
    selected_barn_skin = str(raw_skin).strip() if isinstance(raw_skin, str) and raw_skin.strip() else None

    if plots_grid is None:
        plots_grid = build_garden_plots_grid(d, instance_dir=instance_dir)

    return {
        "enabled": enabled,
        "currency": CURRENCY_NAME,
        "level": level,
        "xp": xp,
        "brass": brass,
        "visitors": {
            "served": _safe_nonneg_int(g.get("visitors_served"), 0),
            "unique": _safe_nonneg_int(g.get("unique_visitors"), 0),
            "active_commissions_count": len(active_comm),
            "active_commissions": active_comm,
        },
        "plots": {
            "unlocked_count": unlocked_plots,
            "total_plots": TOTAL_PLOTS,
            "unlocked_ids": unlocked_plots_ids,
            "farming_fortune_bonus": 3 * unlocked_plots,
        },
        "plots_grid": plots_grid,
        "crops": crops_rows,
        "composter": composter,
        "greenhouse": greenhouse,
        "chips": chips,
        "jacobs": jacobs,
        "larva_consumed": min(MAX_LARVA_CONSUMED, _safe_nonneg_int(g.get("larva_consumed"), 0)),
        "max_larva_consumed": MAX_LARVA_CONSUMED,
        "selected_barn_skin": selected_barn_skin,
        "skyhanni_supplement": sh_supp,
        "unlock_checklist": [] if enabled else list(_LOCKED_UNLOCK_CHECKLIST),
        "sources": list(catalog["sources"]),
    }


def format_garden_inspect(insp: dict[str, Any], flt: str | None = None) -> str:
    """Render Garden inspect summary in clean human-readable text."""
    lines: list[str] = []
    enabled = bool(insp.get("enabled"))
    lines.append(
        f"=== Garden | Enabled: {enabled} | Level: {insp.get('level', 0)} ({insp.get('xp', 0):,.0f} XP) ==="
    )
    lines.append(f"Currency: {insp.get('currency', CURRENCY_NAME)} ({insp.get('brass', 0):,})")
    if not enabled:
        lines.append("Garden Unlock Checklist:")
        for step in insp.get("unlock_checklist") or _LOCKED_UNLOCK_CHECKLIST:
            lines.append(f"  - {step}")
        return "\n".join(lines)

    vis = insp.get("visitors") or {}
    plots = insp.get("plots") or {}
    lines.append(
        f"Brass: {insp.get('brass', 0):,} | Visitors: {vis.get('served', 0):,} ({vis.get('unique', 0)} unique) | "
        f"Active Requests: {vis.get('active_commissions_count', 0)}"
    )
    lines.append(
        f"Plots: {plots.get('unlocked_count', 0)}/{plots.get('total_plots', TOTAL_PLOTS)} "
        f"(+{plots.get('farming_fortune_bonus', 0)} FF) | "
        f"Larva: {insp.get('larva_consumed', 0)}/{insp.get('max_larva_consumed', MAX_LARVA_CONSUMED)} | "
        f"Barn Skin: {insp.get('selected_barn_skin') or 'default'}"
    )
    pgrid = insp.get("plots_grid")
    if isinstance(pgrid, dict):
        pest_list = pgrid.get("pest_plots") or []
        pest_str = ", ".join(f"#{pid}" for pid in pest_list) if pest_list else "none"
        crop_counts: dict[str, int] = {}
        for row in pgrid.get("grid") or []:
            for cell in row or []:
                crop = cell.get("detected_crop") if isinstance(cell, dict) else None
                if crop:
                    crop_counts[crop] = crop_counts.get(crop, 0) + 1
        crops_str = (
            ", ".join(f"{name} x{cnt}" for name, cnt in sorted(crop_counts.items()))
            if crop_counts
            else "none (set /desk icons)"
        )
        lines.append(
            f"Plot Grid: {pgrid.get('unlocked_count', 0)}/{TOTAL_PLOTS} unlocked | "
            f"Pests: {pest_str} | Identified Crops: {crops_str}"
        )

    comp = insp.get("composter") or {}
    ups = comp.get("upgrades") or {}
    lines.append(
        f"Composter: OM {comp.get('organic_matter', 0):,.0f} | Fuel {comp.get('fuel', 0):,.0f} | "
        f"SB XP {comp.get('sb_xp_earned', 0)}/{comp.get('sb_xp_max', COMPOSTER_MAX_SB_XP)} "
        f"({comp.get('sb_xp_remaining', 0)} remaining)"
    )
    lines.append(
        "  Upgrades: " + ", ".join(f"{k}={ups.get(k, 0)}/25" for k in COMPOSTER_TRACKS)
        + f" | Cost/Compost: {comp.get('effective_om_per_compost', 4000):,} OM + {comp.get('effective_fuel_per_compost', 2000):,} Fuel"
    )

    gh = insp.get("greenhouse") or {}
    gh_ups = gh.get("upgrades") or {}
    default_slots = len(GREENHOUSE_DEFAULT_UNLOCKED_TILES) if gh.get("unlocked") else 0
    slots_unlocked = gh.get("unlocked_slots_count")
    if slots_unlocked is None:
        slots_unlocked = default_slots
    lines.append(
        f"Greenhouse (Garden {gh.get('unlock_garden_level', 7)}+): Unlocked={gh.get('unlocked', False)} | "
        f"Slots: {slots_unlocked}/{gh.get('max_slots', GREENHOUSE_MAX_SLOTS)} | "
        f"Discovered: {gh.get('discovered_count', 0)}/{gh.get('total_mutations', 40)} | "
        f"Analyzed: {gh.get('analyzed_count', 0)}/{gh.get('total_mutations', 40)} | "
        f"Upgrades: Speed={gh_ups.get('growth_speed', 0)}/9, Yield={gh_ups.get('yield', 0)}/9, Plots={gh_ups.get('plot_limit', 0)}/2"
    )

    chips = insp.get("chips") or {}
    lines.append(
        f"Garden Chips: {chips.get('total_levels', 0)}/{chips.get('max_levels', 200)} Lv | "
        f"Sowdust Remaining: {chips.get('sowdust_remaining', 0):,}/{chips.get('sowdust_total', 250_000_000):,}"
    )

    jac = insp.get("jacobs") or {}
    medals = jac.get("medals_inv") or {}
    lines.append(
        f"Jacob's: Medals (G:{medals.get('gold', 0)} S:{medals.get('silver', 0)} B:{medals.get('bronze', 0)}) | "
        f"Unique Gold+: {jac.get('unique_gold_count', 0)}/{jac.get('farming_cap_gold_required', 10)} | "
        f"Farming Cap: Lv {jac.get('farming_level_cap', 50)} (Anita {jac.get('farming_cap_tier', 0)}/10, Extra FF {jac.get('extra_ff_tier', 0)}/15)"
    )

    flt_low = flt.strip().lower() if isinstance(flt, str) and flt.strip() else None
    crops = [
        c for c in (insp.get("crops") or [])
        if not flt_low or flt_low in f"{c.get('id', '')} {c.get('name', '')}".lower()
    ]
    if crops:
        lines.append(f"Crops ({len(crops)}):")
        for c in sorted(crops, key=lambda r: r.get("collected", 0), reverse=True):
            bracket = f" [{c['highest_bracket'].upper()}]" if c.get("highest_bracket") else ""
            lines.append(
                f"  - {c['name']}: {c['collected']:,} collected | Upgrade Lv {c['upgrade_level']}/9{bracket}"
            )
    return "\n".join(lines)


def _safe_buy_price(prices: Any, item_id: str, buy_mode: str) -> float | None:
    if prices is None or not hasattr(prices, "buy_price"):
        return None
    val, _src = prices.buy_price(_normalize_bz_item_id(item_id), mode=buy_mode)
    if val is None or isinstance(val, bool) or not math.isfinite(float(val)) or float(val) <= 0:
        return None
    return float(val)


def _safe_sell_price(prices: Any, item_id: str, sell_mode: str) -> float | None:
    if prices is None or not hasattr(prices, "sell_price"):
        return None
    val, _src = prices.sell_price(_normalize_bz_item_id(item_id), mode=sell_mode)
    if val is None or isinstance(val, bool) or not math.isfinite(float(val)) or float(val) <= 0:
        return None
    return float(val)


def _price_items_dict(
    items: dict[str, int], prices: Any, *, ironman: bool, buy_mode: str
) -> float | None:
    if ironman:
        return None
    total = 0.0
    for iid, qty in items.items():
        if qty <= 0:
            continue
        unit = _safe_buy_price(prices, iid, buy_mode)
        if unit is None:
            return None
        total += unit * qty
    return round(total, 2)


def compute_garden_roi(
    detail: dict | None,
    prices: Any,
    *,
    ironman: bool = False,
    buy_mode: str = "instant",
    top: int = 15,
    instance_dir: Path | None = None,
) -> dict[str, Any]:
    """Compute Garden ROI: Composter profit/SB XP, Skymart Brass ROI, Crop upgrades, and Jacob's/Anita path."""
    if buy_mode not in ("instant", "order"):
        raise ValueError(f"Unsupported buy_mode: {buy_mode!r}")
    if isinstance(top, bool) or int(top) < 0:
        raise ValueError(f"top must be >= 0, got {top!r}")
    top_n = int(top)

    catalog = load_garden_catalog(instance_dir)
    insp = build_garden_inspect(detail, instance_dir=instance_dir)
    sell_mode = "offer" if buy_mode == "order" else "instant"

    comp_state = insp["composter"]
    eff_om = comp_state["effective_om_per_compost"]
    eff_fuel = comp_state["effective_fuel_per_compost"]
    eff_time_sec = comp_state["effective_time_seconds"]
    avg_yield_mult = 1.0 + comp_state["multi_drop_chance"]

    om_options: list[dict[str, Any]] = []
    for iid, om_val in sorted(catalog["composter"]["organic_matter"].items()):
        if om_val <= 0:
            continue
        unit_coin = None if ironman else _safe_buy_price(prices, iid, buy_mode)
        coins_per_om = round(unit_coin / om_val, 4) if unit_coin is not None else None
        om_options.append(
            {
                "item_id": iid,
                "om_per_item": om_val,
                "unit_price": unit_coin,
                "coins_per_om": coins_per_om,
            }
        )
    if ironman:
        om_options.sort(key=lambda r: (-r["om_per_item"], r["item_id"]))
    else:
        om_options.sort(key=lambda r: (r["coins_per_om"] is None, r["coins_per_om"] or 0.0, r["item_id"]))

    fuel_options: list[dict[str, Any]] = []
    for iid, fuel_val in sorted(catalog["composter"]["fuel"].items()):
        if fuel_val <= 0:
            continue
        unit_coin = None if ironman else _safe_buy_price(prices, iid, buy_mode)
        coins_per_fuel = round(unit_coin / fuel_val, 4) if unit_coin is not None else None
        fuel_options.append(
            {
                "item_id": iid,
                "fuel_per_item": fuel_val,
                "unit_price": unit_coin,
                "coins_per_fuel": coins_per_fuel,
            }
        )
    if ironman:
        fuel_options.sort(key=lambda r: (-r["fuel_per_item"], r["item_id"]))
    else:
        fuel_options.sort(key=lambda r: (r["coins_per_fuel"] is None, r["coins_per_fuel"] or 0.0, r["item_id"]))

    best_om = om_options[0] if om_options else None
    best_fuel = fuel_options[0] if fuel_options else None
    compost_sell_price = None if ironman else _safe_sell_price(prices, "COMPOST", sell_mode)

    om_cost_per_compost = (
        round(best_om["coins_per_om"] * eff_om, 2)
        if (not ironman and best_om and best_om["coins_per_om"] is not None)
        else None
    )
    fuel_cost_per_compost = (
        round(best_fuel["coins_per_fuel"] * eff_fuel, 2)
        if (not ironman and best_fuel and best_fuel["coins_per_fuel"] is not None)
        else None
    )
    profit_per_compost = None
    profit_per_hour = None
    if (
        not ironman
        and compost_sell_price is not None
        and om_cost_per_compost is not None
        and fuel_cost_per_compost is not None
    ):
        profit_per_compost = round(
            compost_sell_price * avg_yield_mult - om_cost_per_compost - fuel_cost_per_compost,
            2,
        )
        composts_per_hour = 3600.0 / max(1.0, eff_time_sec)
        profit_per_hour = round(profit_per_compost * composts_per_hour, 2)

    composter_next_tiers: list[dict[str, Any]] = []
    tier_xp_map = catalog["composter"]["tier_sb_xp"]
    for track in COMPOSTER_TRACKS:
        cur = comp_state["upgrades"][track]
        if cur >= COMPOSTER_MAX_TIER:
            continue
        track_list = catalog["composter"]["upgrades"].get(track) or []
        if cur >= len(track_list):
            continue
        nxt = track_list[cur]
        sb_xp = tier_xp_map[track][cur]
        coin_cost = _price_items_dict(nxt["items"], prices, ironman=ironman, buy_mode=buy_mode)
        coins_per_sb_xp = (
            round(coin_cost / sb_xp, 2)
            if (not ironman and coin_cost is not None and sb_xp > 0)
            else None
        )
        composter_next_tiers.append(
            {
                "track": track,
                "current_tier": cur,
                "next_tier": cur + 1,
                "brass": nxt["brass"],
                "items": dict(nxt["items"]),
                "sb_xp": sb_xp,
                "coin_cost": coin_cost,
                "coins_per_sb_xp": coins_per_sb_xp,
            }
        )
    if ironman:
        composter_next_tiers.sort(key=lambda r: (-r["sb_xp"], r["brass"], r["track"]))
    else:
        composter_next_tiers.sort(
            key=lambda r: (
                r["coins_per_sb_xp"] is None,
                r["coins_per_sb_xp"] if r["coins_per_sb_xp"] is not None else float("inf"),
                r["brass"],
                r["track"],
            )
        )

    skymart_rows: list[dict[str, Any]] = []
    for item_id, entry in catalog["skymart"].items():
        if _normalize_currency(entry.get("currency")) != CURRENCY_NAME:
            continue
        brass_price = _safe_nonneg_int(entry.get("price"), 0)
        if brass_price <= 0:
            continue
        sell_val = None if ironman else _safe_sell_price(prices, item_id, sell_mode)
        cpb = round(sell_val / brass_price, 2) if sell_val is not None else None
        skymart_rows.append(
            {
                "item_id": item_id,
                "name": entry["display"],
                "brass": brass_price,
                "sell_price": sell_val,
                "coins_per_brass": cpb,
            }
        )
    if ironman:
        skymart_rows.sort(key=lambda r: (r["brass"], r["item_id"]))
    else:
        skymart_rows.sort(
            key=lambda r: (
                r["coins_per_brass"] is None,
                -(r["coins_per_brass"] or 0.0),
                r["brass"],
                r["item_id"],
            )
        )

    crop_upgrades: list[dict[str, Any]] = []
    up_costs = catalog["crop_upgrade_brass_costs"]
    for c in insp["crops"]:
        cur_lvl = c["upgrade_level"]
        if cur_lvl >= len(up_costs):
            continue
        nxt_brass = up_costs[cur_lvl]
        crop_upgrades.append(
            {
                "crop_id": c["id"],
                "name": c["name"],
                "current_level": cur_lvl,
                "next_level": cur_lvl + 1,
                "brass": nxt_brass,
                "ff_gain": 5,
                "brass_per_ff": round(nxt_brass / 5.0, 2),
            }
        )
    crop_upgrades.sort(key=lambda r: (r["brass_per_ff"], r["crop_id"]))

    jac = insp["jacobs"]
    missing_gold_crops = [
        c["name"]
        for c in insp["crops"]
        if c["highest_bracket"] not in ("gold", "platinum", "diamond")
    ]
    anita_next_cap = None
    if jac["farming_cap_tier"] < 10:
        nxt_t = jac["farming_cap_tier"] + 1
        t_cost = catalog["anita_cap_tiers"].get(nxt_t) or {}
        anita_next_cap = {
            "tier": nxt_t,
            "target_farming_cap": 50 + nxt_t,
            "gold_medals": _safe_nonneg_int(t_cost.get("gold_medals"), 0),
            "jacob_tickets": _safe_nonneg_int(t_cost.get("jacob_tickets"), 0),
        }

    anita_next_extra_ff = None
    if jac["extra_ff_tier"] < 15:
        nxt_ff_t = jac["extra_ff_tier"] + 1
        ff_cost = catalog["anita_tiers"].get(nxt_ff_t) or {}
        anita_next_extra_ff = {
            "tier": nxt_ff_t,
            "target_extra_ff": 4 * nxt_ff_t,
            "gold_medals": _safe_nonneg_int(ff_cost.get("gold_medals"), 0),
            "jacob_tickets": _safe_nonneg_int(ff_cost.get("jacob_tickets"), 0),
        }

    limit = None if top_n == 0 else top_n
    return {
        "enabled": insp["enabled"],
        "ironman": bool(ironman),
        "currency": CURRENCY_NAME,
        "buy_mode": buy_mode,
        "level": insp["level"],
        "brass": insp["brass"],
        "unlock_checklist": insp["unlock_checklist"],
        "composter": {
            **comp_state,
            "compost_sell_price": compost_sell_price,
            "best_om": best_om,
            "best_fuel": best_fuel,
            "om_cost_per_compost": om_cost_per_compost,
            "fuel_cost_per_compost": fuel_cost_per_compost,
            "profit_per_compost": profit_per_compost,
            "profit_per_hour": profit_per_hour,
            "next_upgrades": composter_next_tiers[:limit] if limit is not None else composter_next_tiers,
        },
        "skymart_rows": skymart_rows[:limit] if limit is not None else skymart_rows,
        "crop_upgrades": crop_upgrades[:limit] if limit is not None else crop_upgrades,
        "jacobs": {
            **jac,
            "missing_gold_crops": missing_gold_crops,
            "anita_next_cap": anita_next_cap,
            "anita_next_extra_ff": anita_next_extra_ff,
        },
        "stale_sources": list(getattr(prices, "stale_sources", []) or []),
    }


def format_garden_roi(res: dict[str, Any]) -> str:
    """Format Garden ROI report in human-readable text (Ironman-safe, Brass currency)."""
    lines: list[str] = []
    mode_tag = "IRONMAN" if res.get("ironman") else "NORMAL"
    lines.append(
        f"=== Garden ROI ({mode_tag} | Currency: {res.get('currency', CURRENCY_NAME)} | "
        f"Lv {res.get('level', 0)} | {res.get('brass', 0):,} Brass) ==="
    )
    if not res.get("enabled"):
        lines.append("Garden Unlock Checklist:")
        for step in res.get("unlock_checklist") or _LOCKED_UNLOCK_CHECKLIST:
            lines.append(f"  - {step}")
        return "\n".join(lines)

    comp = res.get("composter") or {}
    lines.append(
        f"Composter: SB XP {comp.get('sb_xp_earned', 0)}/{comp.get('sb_xp_max', COMPOSTER_MAX_SB_XP)} "
        f"({comp.get('sb_xp_remaining', 0)} remaining) | "
        f"{comp.get('effective_om_per_compost', 4000):,} OM + {comp.get('effective_fuel_per_compost', 2000):,} Fuel / Compost"
    )
    if not res.get("ironman"):
        sell_p = comp.get("compost_sell_price")
        p_hr = comp.get("profit_per_hour")
        lines.append(
            f"  Compost Sell: {sb_prices.fmt_coins(sell_p)} | "
            f"Profit/Compost: {sb_prices.fmt_coins(comp.get('profit_per_compost'))} | "
            f"Est: {sb_prices.fmt_coins(p_hr)} coins/hr"
        )
    else:
        lines.append("  Ironman mode: raw Organic Matter & Fuel counts shown (market coin rates omitted).")

    nxt_ups = comp.get("next_upgrades") or []
    if nxt_ups:
        lines.append("Next Composter Upgrades:")
        for u in nxt_ups:
            items_str = ", ".join(f"{qty}x {iid}" for iid, qty in sorted((u.get("items") or {}).items()))
            xp_tag = f"+{u['sb_xp']} SB XP" if u.get("sb_xp", 0) > 0 else "0 SB XP"
            if res.get("ironman"):
                lines.append(
                    f"  - {u['track']} {u['current_tier']}->{u['next_tier']}: {u['brass']:,} Brass + {items_str} ({xp_tag})"
                )
            else:
                lines.append(
                    f"  - {u['track']} {u['current_tier']}->{u['next_tier']}: {u['brass']:,} Brass + {items_str} "
                    f"({xp_tag} | {sb_prices.fmt_coins(u.get('coin_cost'))} | {sb_prices.fmt_coins(u.get('coins_per_sb_xp'))}/XP)"
                )

    sm_rows = res.get("skymart_rows") or []
    if sm_rows:
        lines.append("Skymart Brass Shop:")
        for r in sm_rows:
            if res.get("ironman"):
                lines.append(f"  - {r['name']}: {r['brass']:,} Brass")
            else:
                lines.append(
                    f"  - {r['name']}: {r['brass']:,} Brass -> {sb_prices.fmt_coins(r.get('sell_price'))} "
                    f"({sb_prices.fmt_coins(r.get('coins_per_brass'))} coins/Brass)"
                )

    crop_ups = res.get("crop_upgrades") or []
    if crop_ups:
        lines.append("Cheapest Crop Fortune Upgrades (+5 FF/tier):")
        for cu in crop_ups[:5]:
            lines.append(
                f"  - {cu['name']} Lv {cu['current_level']}->{cu['next_level']}: {cu['brass']:,} Brass ({cu['brass_per_ff']:.1f} Brass/FF)"
            )

    jac = res.get("jacobs") or {}
    lines.append(
        f"Jacob's Farming 60 Path: {jac.get('unique_gold_count', 0)}/{jac.get('farming_cap_gold_required', 10)} unique Gold+ crops | "
        f"Cap Lv {jac.get('farming_level_cap', 50)}/60"
    )
    if jac.get("anita_next_cap"):
        anc = jac["anita_next_cap"]
        lines.append(
            f"  Next Anita Cap (Farming {anc['target_farming_cap']}): "
            f"{anc['gold_medals']} Gold Medal(s) + {anc['jacob_tickets']} Jacob's Ticket(s)"
        )
    if jac.get("anita_next_extra_ff"):
        anf = jac["anita_next_extra_ff"]
        lines.append(
            f"  Next Anita Extra FF (+{anf['target_extra_ff']} FF, Tier {anf['tier']}/15): "
            f"{anf['gold_medals']} Gold Medal(s) + {anf['jacob_tickets']} Jacob's Ticket(s)"
        )
    return "\n".join(lines)


def compute_greenhouse_plan(
    detail: dict | None,
    prices: Any,
    *,
    ironman: bool = False,
    buy_mode: str = "instant",
    top: int = 15,
    instance_dir: Path | None = None,
) -> dict[str, Any]:
    """Compute Greenhouse (0.27.2) Mutation, Desk upgrade, and 10 Garden Chip / 25M Sowdust plan."""
    if buy_mode not in ("instant", "order"):
        raise ValueError(f"Unsupported buy_mode: {buy_mode!r}")
    if isinstance(top, bool) or int(top) < 0:
        raise ValueError(f"top must be >= 0, got {top!r}")
    top_n = int(top)

    catalog = load_garden_catalog(instance_dir)
    insp = build_garden_inspect(detail, instance_dir=instance_dir)
    gh = insp["greenhouse"]
    chips_state = insp["chips"]

    unlock_checklist: list[str] = []
    if not insp["enabled"]:
        unlock_checklist = list(_LOCKED_UNLOCK_CHECKLIST)
    elif not gh["unlocked"]:
        unlock_checklist = [
            f"Reach Garden 7 (currently Garden {insp['level']}) to unlock the Greenhouse.",
            f"Collect up to {GREENHOUSE_UNIQUE_CROP_BONUS_CAP} unique crop types (+{GREENHOUSE_MAX_GROWTH_SPEED_PCT}% Growth Speed / +{GREENHOUSE_MAX_YIELD_PCT}% Yield cap).",
            "Unlock Greenhouse #2 (100 Ethereal Vines + 10 Compost Bundles) and Greenhouse #3 (150 Ethereal Vines + 20 Compost Bundles).",
        ]

    desk_upgrades: list[dict[str, Any]] = []
    plot_limit_lvl = gh["upgrades"]["plot_limit"]
    for idx, desk_key in enumerate(("plot_2", "plot_3"), start=1):
        desk = catalog["greenhouse_desk_costs"][desk_key]
        items = dict(desk.get("items") or {})
        coin_cost = _price_items_dict(items, prices, ironman=ironman, buy_mode=buy_mode)
        desk_upgrades.append(
            {
                "tier": idx,
                "label": desk["label"],
                "unlocked": plot_limit_lvl >= idx,
                "brass": _safe_nonneg_int(desk.get("brass"), 0),
                "items": items,
                "coin_cost": coin_cost,
            }
        )

    other_upgrades: list[dict[str, Any]] = []
    for up_key, cur_key in (("GROWTH_SPEED", "growth_speed"), ("YIELD", "yield")):
        cur_lvl = gh["upgrades"][cur_key]
        tiers = catalog["greenhouse_upgrades"].get(up_key) or []
        if cur_lvl < len(tiers):
            nxt = tiers[cur_lvl]
            coin_cost = _price_items_dict(nxt["items"], prices, ironman=ironman, buy_mode=buy_mode)
            other_upgrades.append(
                {
                    "upgrade": up_key,
                    "current_level": cur_lvl,
                    "next_level": cur_lvl + 1,
                    "max_level": len(tiers),
                    "brass": nxt["brass"],
                    "items": dict(nxt["items"]),
                    "coin_cost": coin_cost,
                }
            )

    chip_rows_out: list[dict[str, Any]] = []
    total_chip_coin_cost = 0.0
    all_chips_priced = not ironman
    for crow in chips_state["rows"]:
        unit_price = None if ironman else _safe_buy_price(prices, crow["id"], buy_mode)
        cost_rem = (
            round(unit_price * crow["chips_remaining"], 2)
            if (not ironman and unit_price is not None)
            else None
        )
        if cost_rem is None:
            all_chips_priced = False
        else:
            total_chip_coin_cost += cost_rem
        chip_rows_out.append(
            {
                **crow,
                "unit_price": unit_price,
                "coin_cost_remaining": cost_rem,
                "sowdust_tradeable": False,
            }
        )

    chip_rows_out.sort(
        key=lambda r: (
            r["chips_remaining"] == 0,
            r["coin_cost_remaining"] is None,
            r["coin_cost_remaining"] if r["coin_cost_remaining"] is not None else float("inf"),
            r["sowdust_remaining"],
            r["id"],
        )
    )

    missing_muts = gh["missing_mutations"]
    limit = None if top_n == 0 else top_n
    return {
        "enabled": insp["enabled"],
        "greenhouse_unlocked": gh["unlocked"],
        "ironman": bool(ironman),
        "currency": CURRENCY_NAME,
        "buy_mode": buy_mode,
        "garden_level": insp["level"],
        "brass": insp["brass"],
        "unlock_checklist": unlock_checklist,
        "rules": dict(gh["rules"]),
        "upgrades": dict(gh["upgrades"]),
        "desk_upgrades": desk_upgrades,
        "other_upgrades": other_upgrades,
        "mutations": {
            "analyzed_count": gh["analyzed_count"],
            "total_count": gh["total_mutations"],
            "missing_count": gh["missing_count"],
            "unique_crop_bonus_cap": gh["unique_crop_bonus_cap"],
            "missing": missing_muts[:limit] if limit is not None else missing_muts,
        },
        "chips": {
            "rows": chip_rows_out[:limit] if limit is not None else chip_rows_out,
            "total_levels": chips_state["total_levels"],
            "max_levels": chips_state["max_levels"],
            "chips_remaining": chips_state["chips_remaining"],
            "chips_total": chips_state["chips_total"],
            "sowdust_remaining": chips_state["sowdust_remaining"],
            "sowdust_total": chips_state["sowdust_total"],
            "rarity_costs": dict(catalog["chip_rarity_costs"]),
            "total_coin_cost_remaining": round(total_chip_coin_cost, 2) if all_chips_priced else None,
        },
        "stale_sources": list(getattr(prices, "stale_sources", []) or []),
    }


def format_greenhouse_plan(res: dict[str, Any]) -> str:
    """Format Greenhouse (0.27.2) plan in human-readable text."""
    lines: list[str] = []
    mode_tag = "IRONMAN" if res.get("ironman") else "NORMAL"
    lines.append(
        f"=== Greenhouse Plan ({mode_tag} | Garden Lv {res.get('garden_level', 0)} | "
        f"{res.get('brass', 0):,} {res.get('currency', CURRENCY_NAME)}) ==="
    )
    if res.get("unlock_checklist"):
        lines.append("Greenhouse Unlock Checklist:")
        for step in res["unlock_checklist"]:
            lines.append(f"  - {step}")

    muts = res.get("mutations") or {}
    rules = res.get("rules") or {}
    lines.append(
        f"Mutations: {muts.get('analyzed_count', 0)}/{muts.get('total_count', 40)} analyzed "
        f"({muts.get('missing_count', 0)} missing) | Unique Crop Cap: {muts.get('unique_crop_bonus_cap', 10)} "
        f"(+{rules.get('max_growth_speed_bonus_pct', 25)}% Speed / +{rules.get('max_yield_bonus_pct', 25)}% Yield)"
    )
    if rules.get("unwatered_note"):
        lines.append(f"  Rule: {rules['unwatered_note']}")

    lines.append("Greenhouse Desk Upgrades:")
    for d in res.get("desk_upgrades") or []:
        status = "UNLOCKED" if d.get("unlocked") else "LOCKED"
        items_str = ", ".join(f"{qty}x {iid}" for iid, qty in sorted((d.get("items") or {}).items()))
        if res.get("ironman"):
            lines.append(f"  - {d['label']} [{status}]: {items_str}")
        else:
            lines.append(
                f"  - {d['label']} [{status}]: {items_str} ({sb_prices.fmt_coins(d.get('coin_cost'))})"
            )

    for ou in res.get("other_upgrades") or []:
        items_str = ", ".join(f"{qty}x {iid}" for iid, qty in sorted((ou.get("items") or {}).items()))
        if res.get("ironman"):
            lines.append(
                f"  - {ou['upgrade']} {ou['current_level']}->{ou['next_level']}/{ou['max_level']}: "
                f"{ou['brass']:,} Brass + {items_str}"
            )
        else:
            lines.append(
                f"  - {ou['upgrade']} {ou['current_level']}->{ou['next_level']}/{ou['max_level']}: "
                f"{ou['brass']:,} Brass + {items_str} ({sb_prices.fmt_coins(ou.get('coin_cost'))})"
            )

    chips = res.get("chips") or {}
    lines.append(
        f"Garden Chips (1 Rare -> +4 Epic -> +16 Legendary = 21 total | 25M non-tradeable Sowdust/chip): "
        f"{chips.get('total_levels', 0)}/{chips.get('max_levels', 200)} Lv | "
        f"Sowdust Remaining: {chips.get('sowdust_remaining', 0):,}/{chips.get('sowdust_total', 250_000_000):,}"
    )
    for c in chips.get("rows") or []:
        if res.get("ironman"):
            lines.append(
                f"  - {c['name']}: Lv {c['level']}/20 ({c['rarity']}) | "
                f"+{c['chips_remaining']} chips | {c['sowdust_remaining']:,} Sowdust"
            )
        else:
            lines.append(
                f"  - {c['name']}: Lv {c['level']}/20 ({c['rarity']}) | "
                f"+{c['chips_remaining']} chips ({sb_prices.fmt_coins(c.get('coin_cost_remaining'))}) | "
                f"{c['sowdust_remaining']:,} Sowdust"
            )

    missing_list = muts.get("missing") or []
    if missing_list:
        lines.append(f"Missing Mutations (top {len(missing_list)}):")
        for m in missing_list:
            lines.append(f"  - {m['name']} ({m['id']}, {m['rarity']})")
    return "\n".join(lines)


_CROP_ID_TO_NAME: dict[str, str] = {c["id"]: c["name"] for c in _CROP_DEFS}


def _map_icon_to_crop(icon: object) -> str | None:
    if not isinstance(icon, str):
        return None
    raw = icon.strip()
    if not raw:
        return None
    low = raw.lower()
    if low in _MC_ICON_TO_CROP:
        return _MC_ICON_TO_CROP[low]
    upper = raw.upper()
    if upper in _MC_ICON_TO_CROP:
        return _MC_ICON_TO_CROP[upper]
    no_ns = low.removeprefix("minecraft:")
    if f"minecraft:{no_ns}" in _MC_ICON_TO_CROP:
        return _MC_ICON_TO_CROP[f"minecraft:{no_ns}"]
    if no_ns.upper() in _MC_ICON_TO_CROP:
        return _MC_ICON_TO_CROP[no_ns.upper()]
    return None


def _map_name_to_crop(name: object) -> str | None:
    if not isinstance(name, str):
        return None
    cleaned = _strip_mc(name).strip()
    if not cleaned or cleaned.isdigit():
        return None
    if re.fullmatch(r"plot\s*#?\d+", cleaned, re.IGNORECASE):
        return None
    for pat, crop_name in _PLOT_NAME_CROP_PATTERNS:
        if pat.search(cleaned):
            return crop_name
    return None


def identify_plot_role(icon: str = "", name: str = "", *, is_barn: bool = False, is_greenhouse: bool = False) -> str:
    """Map deskIcon/icon or custom plot name to canonical crop name, greenhouse, barn, or unassigned."""
    if is_barn:
        return "barn"
    if is_greenhouse:
        return "greenhouse"
    crop = _map_icon_to_crop(icon) or _map_name_to_crop(name)
    if crop:
        return crop
    cleaned_name = _strip_mc(name).strip().lower() if isinstance(name, str) else ""
    if "greenhouse" in cleaned_name:
        return "greenhouse"
    return "unassigned"


def _parse_farm_coord_xz(raw_loc: object) -> tuple[float, float] | None:
    if isinstance(raw_loc, str):
        parts = [p.strip() for p in re.split(r"[:,;\s]+", raw_loc.strip()) if p.strip()]
        if len(parts) < 3:
            return None
        try:
            wx = float(parts[0])
            wz = float(parts[2])
        except (TypeError, ValueError):
            return None
        if math.isfinite(wx) and math.isfinite(wz):
            return wx, wz
        return None
    if isinstance(raw_loc, dict):
        x_raw = raw_loc.get("x")
        z_raw = raw_loc.get("z")
        if isinstance(x_raw, bool) or isinstance(z_raw, bool) or x_raw is None or z_raw is None:
            return None
        try:
            wx = float(x_raw)
            wz = float(z_raw)
        except (TypeError, ValueError):
            return None
        if math.isfinite(wx) and math.isfinite(wz):
            return wx, wz
    return None


def _extract_farm_coord_crops(sh_garden: dict[str, Any]) -> dict[int, str]:
    """Infer plot_id -> crop name from SkyHanni 96x96 cropLastFarmedLocations / cropStartLocations."""
    out: dict[int, str] = {}
    for key in ("cropLastFarmedLocations", "cropStartLocations"):
        raw_map = sh_garden.get(key)
        if not isinstance(raw_map, dict):
            continue
        for crop_key, loc_val in sorted(raw_map.items()):
            cid = _normalize_crop_id(crop_key)
            crop_name = _CROP_ID_TO_NAME.get(cid)
            if not crop_name:
                continue
            xz = _parse_farm_coord_xz(loc_val)
            if xz is None:
                continue
            wx, wz = xz
            x_col = int(math.floor((wx + 240.0) / 96.0))
            y_row = int(math.floor((wz + 240.0) / 96.0))
            if 0 <= x_col <= 4 and 0 <= y_row <= 4:
                pid = _COORDS_TO_PLOT_ID[(x_col, y_row)]
                if pid != 0:
                    out.setdefault(pid, crop_name)
    return out


def _extract_skyhanni_plot_maps(
    sh_garden: dict[str, Any],
) -> tuple[dict[int, dict[str, Any]], dict[int, str], dict[int, str]]:
    plot_data: dict[int, dict[str, Any]] = {}
    raw_pd = sh_garden.get("plotData")
    if isinstance(raw_pd, dict):
        for k, v in raw_pd.items():
            if not isinstance(v, dict):
                continue
            raw_pid = v.get("id", k)
            if isinstance(raw_pid, bool):
                continue
            try:
                pid_f = float(raw_pid)
            except (TypeError, ValueError):
                continue
            if not math.isfinite(pid_f) or pid_f != int(pid_f):
                continue
            pid = int(pid_f)
            if 0 <= pid <= 24:
                plot_data[pid] = v

    plot_icons: dict[int, str] = {}
    raw_pi = sh_garden.get("plotIcon")
    raw_list = raw_pi.get("plotList") if isinstance(raw_pi, dict) else None
    if isinstance(raw_list, dict):
        for k, v in raw_list.items():
            if isinstance(k, bool):
                continue
            try:
                pid = int(k)
            except (TypeError, ValueError):
                continue
            if 0 <= pid <= 24 and isinstance(v, str) and v.strip():
                plot_icons[pid] = v.strip()

    farm_coord_crops = _extract_farm_coord_crops(sh_garden)
    return plot_data, plot_icons, farm_coord_crops


def build_garden_plots_grid(
    detail: dict | None,
    instance_dir: Path | None = None,
    *,
    now_ms: int | None = None,
) -> dict[str, Any]:
    """Merge Hypixel API unlocked_plots_ids with SkyBlockAPI, SkyHanni, and Skyblocker plot caches."""
    d = detail if isinstance(detail, dict) else {}
    g_raw = d.get("garden")
    g = g_raw if isinstance(g_raw, dict) else {}
    meta_raw = d.get("meta")
    meta = meta_raw if isinstance(meta_raw, dict) else {}

    uuid = str(meta.get("uuid") or "").strip()
    profile_name = str(meta.get("profile_name") or "").strip()
    profile_id = str(meta.get("profile_id") or "").strip()
    enabled = bool(g.get("enabled") is True)

    if now_ms is not None and not isinstance(now_ms, bool):
        cur_ms = int(now_ms)
    else:
        cur_ms = int(datetime.datetime.now(datetime.timezone.utc).timestamp() * 1000)

    api_unlocked_ids: set[int] = set()
    raw_unlocked = g.get("unlocked_plots_ids")
    if isinstance(raw_unlocked, list):
        for raw_key in raw_unlocked:
            if not isinstance(raw_key, str):
                continue
            pid = API_PLOT_KEY_TO_ID.get(raw_key.strip().lower())
            if pid is not None:
                api_unlocked_ids.add(pid)

    sbapi_plots: dict[int, dict[str, Any]] = {}
    sh_garden: dict[str, Any] = {}
    skyblocker_plots: list[dict | None] = []
    if instance_dir is not None:
        if uuid and profile_name:
            sbapi_plots = mc_local.read_skyblockapi_plots(instance_dir, uuid, profile_name)
            sh_garden = mc_local.read_skyhanni_profile_section(instance_dir, uuid, profile_name, "garden")
        if profile_id:
            skyblocker_plots = mc_local.read_skyblocker_garden_plots(instance_dir, profile_id)

    sh_plot_data, sh_plot_icons, farm_coord_crops = _extract_skyhanni_plot_maps(sh_garden)

    sources_used: list[str] = []
    if g:
        sources_used.append("api")
    if sbapi_plots:
        sources_used.append("skyblockapi")
    if sh_plot_data or sh_plot_icons or farm_coord_crops:
        sources_used.append("skyhanni")
    if any(isinstance(x, dict) for x in skyblocker_plots):
        sources_used.append("skyblocker")

    grid: list[list[dict[str, Any]]] = []
    unlocked_count = 0
    locked_count = 0
    pest_plots: list[int] = []
    greenhouse_plots: list[int] = []
    uncleared_plots: list[int] = []
    total_pests = 0
    identified_crops_count = 0

    for y in range(5):
        row_cells: list[dict[str, Any]] = []
        for x in range(5):
            pid = _COORDS_TO_PLOT_ID[(x, y)]
            api_key = PLOT_ID_TO_API_KEY.get(pid, "")
            sbapi = sbapi_plots.get(pid) or {}
            sh_pd = sh_plot_data.get(pid) or {}
            sh_icon = sh_plot_icons.get(pid, "")
            sbk = skyblocker_plots[y * 5 + x] if len(skyblocker_plots) == 25 else None
            sbk_dict = sbk if isinstance(sbk, dict) else {}

            if pid == 0:
                locked = False
            elif not enabled:
                locked = True
            elif api_unlocked_ids:
                locked = pid not in api_unlocked_ids
            elif "locked" in sbapi:
                locked = sbapi.get("locked") is True
            elif "locked" in sh_pd:
                locked = sh_pd.get("locked") is True
            else:
                locked = True

            raw_name = sbapi.get("name") or sh_pd.get("name") or sbk_dict.get("name") or ""
            cleaned_name = _strip_mc(raw_name).strip()
            if not cleaned_name:
                cleaned_name = "Barn" if pid == 0 else str(pid)

            desk_icon = str(sbapi.get("desk_icon") or sh_icon or sbk_dict.get("icon") or "").strip()

            is_greenhouse = bool(
                not locked
                and pid != 0
                and (
                    sbapi.get("is_greenhouse") is True
                    or sh_pd.get("greenhouse") is True
                    or "greenhouse" in cleaned_name.lower()
                )
            )
            uncleared = bool(not locked and pid != 0 and sh_pd.get("uncleared") is True)

            if pid == 0:
                status = "barn"
            elif locked:
                status = "locked"
            elif is_greenhouse:
                status = "greenhouse"
            elif uncleared:
                status = "uncleared"
            else:
                status = "unlocked"

            pests = max(
                _safe_nonneg_int(sbapi.get("pest"), 0),
                _safe_nonneg_int(sh_pd.get("pests"), 0),
            )
            spray_raw = sh_pd.get("sprayExpiryTime")
            spray_active = bool(
                isinstance(spray_raw, (int, float))
                and not isinstance(spray_raw, bool)
                and math.isfinite(float(spray_raw))
                and float(spray_raw) > cur_ms
            )

            detected_crop: str | None = None
            crop_source = "none"
            if pid != 0 and not locked and not is_greenhouse:
                c_desk = _map_icon_to_crop(sbapi.get("desk_icon"))
                c_name = _map_name_to_crop(sbapi.get("name")) or _map_name_to_crop(sh_pd.get("name"))
                c_sh_icon = _map_icon_to_crop(sh_icon)
                c_coord = farm_coord_crops.get(pid)
                c_sbk = _map_icon_to_crop(sbk_dict.get("icon")) or _map_name_to_crop(sbk_dict.get("name"))
                if c_desk:
                    detected_crop, crop_source = c_desk, "desk_icon"
                elif c_name:
                    detected_crop, crop_source = c_name, "plot_name"
                elif c_sh_icon:
                    detected_crop, crop_source = c_sh_icon, "skyhanni_icon"
                elif c_coord:
                    detected_crop, crop_source = c_coord, "farm_coords"
                elif c_sbk:
                    detected_crop, crop_source = c_sbk, "skyblocker"

            if pid != 0:
                if locked:
                    locked_count += 1
                else:
                    unlocked_count += 1
                if pests > 0:
                    pest_plots.append(pid)
                    total_pests += pests
                if is_greenhouse:
                    greenhouse_plots.append(pid)
                if uncleared:
                    uncleared_plots.append(pid)
                if detected_crop is not None:
                    identified_crops_count += 1

            row_cells.append(
                {
                    "plot_id": pid,
                    "x": x,
                    "y": y,
                    "api_key": api_key,
                    "status": status,
                    "name": cleaned_name,
                    "desk_icon": desk_icon,
                    "detected_crop": detected_crop,
                    "crop_source": crop_source,
                    "pests": pests,
                    "spray_active": spray_active,
                    "is_greenhouse": is_greenhouse,
                }
            )
        grid.append(row_cells)

    return {
        "grid": grid,
        "unlocked_count": unlocked_count,
        "locked_count": locked_count,
        "pest_plots": sorted(pest_plots),
        "total_pests": total_pests,
        "greenhouse_plots": sorted(greenhouse_plots),
        "uncleared_plots": sorted(uncleared_plots),
        "identified_crops_count": identified_crops_count,
        "sources_used": sources_used,
        "preset_limitation_note": _PRESET_LIMITATION_NOTE,
    }


_EARLY_SUPERFARM_LANES: tuple[dict[str, Any], ...] = (
    {"axis": "row", "index": 1, "label": "Row y=1", "plot_ids": [15, 5, 1, 6, 16]},
    {"axis": "row", "index": 3, "label": "Row y=3", "plot_ids": [17, 7, 4, 8, 18]},
    {"axis": "col", "index": 1, "label": "Col x=1", "plot_ids": [13, 5, 2, 7, 19]},
    {"axis": "col", "index": 3, "label": "Col x=3", "plot_ids": [14, 6, 3, 8, 20]},
)

_ALL_SUPERFARM_LANES: tuple[dict[str, Any], ...] = _EARLY_SUPERFARM_LANES + (
    {"axis": "row", "index": 0, "label": "Row y=0", "plot_ids": [21, 13, 9, 14, 22]},
    {"axis": "row", "index": 4, "label": "Row y=4", "plot_ids": [23, 19, 12, 20, 24]},
    {"axis": "col", "index": 0, "label": "Col x=0", "plot_ids": [21, 15, 10, 17, 23]},
    {"axis": "col", "index": 4, "label": "Col x=4", "plot_ids": [22, 16, 11, 18, 24]},
)

_BARN_ADJACENT_GREENHOUSE_CANDIDATES: tuple[int, ...] = (1, 2, 3, 4, 5, 6, 7, 8)
_STARTER_RING_PLOTS: frozenset[int] = frozenset({1, 2, 3, 4})


def _rank_priority_crops(insp: dict[str, Any]) -> list[dict[str, Any]]:
    level = _safe_nonneg_int(insp.get("level"), 0)
    req_map = {c["id"]: c["garden_req"] for c in _CROP_DEFS}
    order_map = {c["id"]: idx for idx, c in enumerate(_CROP_DEFS)}
    rows: list[dict[str, Any]] = []
    for c in insp.get("crops") or []:
        cid = c["id"]
        g_req = _safe_nonneg_int(c.get("garden_req"), req_map.get(cid, 1))
        if cid in _GREENHOUSE_CROP_MIN_REQS:
            g_req = max(_GREENHOUSE_CROP_MIN_REQS[cid], g_req)
        missing_gold = c.get("highest_bracket") not in ("gold", "platinum", "diamond")
        rows.append(
            {
                "id": cid,
                "name": c["name"],
                "garden_req": g_req,
                "unlocked": g_req <= max(1, level),
                "missing_gold": missing_gold,
                "collected": _safe_nonneg_int(c.get("collected"), 0),
                "_order": order_map.get(cid, 99),
            }
        )
    rows.sort(
        key=lambda r: (
            0 if r["unlocked"] else 1,
            0 if r["missing_gold"] else 1,
            r["collected"],
            r["garden_req"],
            r["_order"],
        )
    )
    for r in rows:
        r.pop("_order", None)
    return rows


def compute_garden_plot_plan(
    detail: dict | None,
    *,
    ironman: bool = False,
    instance_dir: Path | None = None,
    now_ms: int | None = None,
) -> dict[str, Any]:
    """Build 2-layer 5x5 Garden plot plan: current_grid + stage-aware recommended_grid."""
    d = detail if isinstance(detail, dict) else {}
    current_grid = build_garden_plots_grid(d, instance_dir=instance_dir, now_ms=now_ms)
    insp = build_garden_inspect(d, instance_dir=instance_dir, plots_grid=current_grid)
    cells_by_id: dict[int, dict[str, Any]] = {
        cell["plot_id"]: cell
        for row in current_grid["grid"]
        for cell in row
    }

    enabled = bool(insp.get("enabled"))
    level = _safe_nonneg_int(insp.get("level"), 0)
    unlocked_count = current_grid["unlocked_count"]
    priority_crops = _rank_priority_crops(insp)
    unlocked_crops = [c for c in priority_crops if c["unlocked"]] or priority_crops

    if not enabled:
        stage = "locked"
    elif unlocked_count <= 8:
        stage = "early"
    elif unlocked_count < TOTAL_PLOTS:
        stage = "mid"
    else:
        stage = "late"

    superfarm_lane: dict[str, Any] | None = None
    unlock_next_ids: set[int] = set()
    reserved_gh_ids: set[int] = set()
    gh_needs_off_lane_unlock = False
    plot_crop_targets: dict[int, str] = {}

    existing_gh_ids = set(current_grid["greenhouse_plots"])
    gh_upgrades = (insp.get("greenhouse") or {}).get("upgrades") or {}
    gh_target_slots = (
        min(3, 1 + _safe_nonneg_int(gh_upgrades.get("plot_limit"), 0))
        if (enabled and level >= GREENHOUSE_UNLOCK_GARDEN_LEVEL)
        else 0
    )

    if not enabled:
        unlock_next_ids = set(_STARTER_RING_PLOTS)
    else:
        unlocked_non_gh = {
            pid for pid, cell in cells_by_id.items()
            if pid != 0 and cell["status"] != "locked" and not cell["is_greenhouse"]
        }
        lane_pool = _EARLY_SUPERFARM_LANES if stage == "early" else _ALL_SUPERFARM_LANES

        def _lane_score(lane: dict[str, Any]) -> tuple[int, int, int]:
            pids = lane["plot_ids"]
            has_unlocked = sum(1 for pid in pids if pid in unlocked_non_gh)
            has_gh_conflict = sum(1 for pid in pids if pid in existing_gh_ids)
            missing_cnt = sum(1 for pid in pids if cells_by_id[pid]["status"] == "locked")
            return (has_unlocked, -has_gh_conflict, -missing_cnt)

        best_lane = max(lane_pool, key=_lane_score)
        best_pids = list(best_lane["plot_ids"])
        lane_unlocked = [pid for pid in best_pids if cells_by_id[pid]["status"] != "locked" and not cells_by_id[pid]["is_greenhouse"]]
        lane_missing = [pid for pid in best_pids if cells_by_id[pid]["status"] == "locked"]
        unlock_next_ids.update(lane_missing)

        if level >= GREENHOUSE_UNLOCK_GARDEN_LEVEL and not existing_gh_ids and unlocked_non_gh:
            best_lane_set = set(best_pids)
            off_lane_unlocked = [pid for pid in unlocked_non_gh if pid not in best_lane_set]
            max_reservable = len(off_lane_unlocked)
            need_gh = min(gh_target_slots, max_reservable)
            if need_gh <= 0:
                gh_needs_off_lane_unlock = True
            else:
                # Prefer Barn-adjacent plots outside the primary Superfarm lane, unassigned first.
                barn_rank = {pid: idx for idx, pid in enumerate(_BARN_ADJACENT_GREENHOUSE_CANDIDATES)}
                candidates = sorted(
                    off_lane_unlocked,
                    key=lambda pid: (
                        0 if pid in barn_rank else 1,
                        1 if cells_by_id[pid]["detected_crop"] is not None else 0,
                        barn_rank.get(pid, pid + 100),
                    ),
                )
                reserved_gh_ids = set(candidates[:need_gh])

        # Preserve existing eligible planted crop on the chosen Superfarm lane to avoid unnecessary teardown
        unlocked_crop_names = {c["name"] for c in unlocked_crops}
        missing_gold_names = {c["name"] for c in unlocked_crops if c["missing_gold"]}
        crop_rank = {c["name"]: idx for idx, c in enumerate(unlocked_crops)}
        planted_on_lane: dict[str, int] = {}
        for pid in lane_unlocked:
            if pid in reserved_gh_ids:
                continue
            existing = cells_by_id[pid]["detected_crop"]
            if existing and existing in unlocked_crop_names:
                planted_on_lane[existing] = planted_on_lane.get(existing, 0) + 1

        if planted_on_lane:
            top_crop_name = min(
                planted_on_lane,
                key=lambda name: (
                    0 if name in missing_gold_names else 1,
                    -planted_on_lane[name],
                    crop_rank.get(name, 999),
                ),
            )
        else:
            top_crop_name = unlocked_crops[0]["name"] if unlocked_crops else "Wheat"

        superfarm_lane = {
            "axis": best_lane["axis"],
            "index": best_lane["index"],
            "label": best_lane["label"],
            "plot_ids": best_pids,
            "unlocked_in_lane": lane_unlocked,
            "missing_plot_ids": lane_missing,
            "target_crop": top_crop_name,
        }

        # Assign primary crop to unlocked Superfarm lane plots, then secondary priority crops to other unlocked farming plots
        for pid in lane_unlocked:
            if pid not in reserved_gh_ids:
                plot_crop_targets[pid] = top_crop_name

        other_unlocked = sorted(
            pid for pid in unlocked_non_gh
            if pid not in plot_crop_targets and pid not in reserved_gh_ids
        )
        secondary_crops = [c for c in unlocked_crops if c["name"] != top_crop_name] or unlocked_crops
        for idx, pid in enumerate(other_unlocked):
            existing_crop = cells_by_id[pid]["detected_crop"]
            if existing_crop and any(
                c["name"] == existing_crop and c["missing_gold"] for c in unlocked_crops
            ):
                plot_crop_targets[pid] = existing_crop
            elif secondary_crops:
                plot_crop_targets[pid] = secondary_crops[idx % len(secondary_crops)]["name"]

    recommended_grid: list[list[dict[str, Any]]] = []
    next_actions: list[str] = []
    for y in range(5):
        rec_row: list[dict[str, Any]] = []
        for x in range(5):
            cur = current_grid["grid"][y][x]
            pid = cur["plot_id"]
            cur_status = cur["status"]
            cur_crop = cur["detected_crop"]

            if pid == 0:
                rec_role = "barn"
                rec_crop: str | None = None
                rec_action = "keep"
                reason = "Garden Barn center hub."
            elif pid in unlock_next_ids:
                rec_role = "starter_unlock" if not enabled else "superfarm_lane"
                rec_crop = superfarm_lane["target_crop"] if superfarm_lane else None
                rec_action = "unlock_next"
                if not enabled:
                    reason = "Starter Ring around Barn: unlock Beginner Plots 1-4 first."
                else:
                    reason = f"Unlock next to complete 5-plot Superfarm lane ({superfarm_lane['label']})."
            elif cur_status == "locked":
                rec_role = "locked"
                rec_crop = None
                rec_action = "keep"
                reason = "Keep locked until current 5-plot Superfarm lane is complete."
            elif cur["pests"] > 0:
                rec_role = "greenhouse" if (pid in existing_gh_ids or pid in reserved_gh_ids) else (
                    "superfarm_lane" if (superfarm_lane and pid in superfarm_lane["plot_ids"]) else "farming"
                )
                rec_crop = None if rec_role == "greenhouse" else plot_crop_targets.get(pid, cur_crop)
                rec_action = "pest_clear"
                reason = f"Clear {cur['pests']} pest(s) immediately to restore full Farming Fortune."
                next_actions.append(f"Plot #{pid}: clear {cur['pests']} pest(s).")
            elif cur_status == "uncleared":
                rec_role = "greenhouse" if pid in reserved_gh_ids else (
                    "superfarm_lane" if (superfarm_lane and pid in superfarm_lane["plot_ids"]) else "farming"
                )
                rec_crop = None if rec_role == "greenhouse" else plot_crop_targets.get(pid, cur_crop)
                rec_action = "clear"
                reason = "Clear uncleared plot debris before pasting farm preset."
                next_actions.append(f"Plot #{pid}: clear plot debris.")
            elif pid in existing_gh_ids:
                rec_role = "greenhouse"
                rec_crop = None
                rec_action = "keep"
                reason = "Active Greenhouse plot (keep watered for Mutation growth)."
            elif pid in reserved_gh_ids:
                rec_role = "greenhouse"
                rec_crop = None
                rec_action = "greenhouse"
                reason = f"Garden {level} >= 7: convert Barn-adjacent plot to Greenhouse."
                next_actions.append(f"Plot #{pid}: reserve/convert as Greenhouse plot.")
            else:
                target_crop = plot_crop_targets.get(pid, cur_crop)
                is_lane = bool(superfarm_lane and pid in superfarm_lane["plot_ids"])
                rec_role = "superfarm_lane" if is_lane else "farming"
                rec_crop = target_crop
                if target_crop and cur_crop == target_crop:
                    rec_action = "keep"
                    reason = f"Matches priority crop ({target_crop})."
                elif target_crop:
                    rec_action = "plant"
                    reason = f"Plant/paste {target_crop} (missing Jacob's Gold / lowest milestone)."
                    next_actions.append(f"Plot #{pid}: plant {target_crop}.")
                else:
                    rec_action = "keep"
                    reason = "Unlocked farming plot."

            rec_row.append(
                {
                    "plot_id": pid,
                    "x": x,
                    "y": y,
                    "api_key": cur["api_key"],
                    "current_status": cur_status,
                    "current_crop": cur_crop,
                    "recommended_role": rec_role,
                    "recommended_crop": rec_crop,
                    "recommended_action": rec_action,
                    "reason": reason,
                }
            )
        recommended_grid.append(rec_row)

    if unlock_next_ids:
        ordered_unlocks = sorted(unlock_next_ids)
        next_actions.append(
            "Unlock next plots: " + ", ".join(f"#{pid}" for pid in ordered_unlocks)
        )
    if gh_needs_off_lane_unlock:
        next_actions.append(
            "Unlock an off-lane plot for Greenhouse instead of tearing up the Superfarm lane."
        )

    return {
        "command": "garden-plots",
        "enabled": enabled,
        "ironman": bool(ironman),
        "stage": stage,
        "garden_level": level,
        "unlocked_count": unlocked_count,
        "total_plots": TOTAL_PLOTS,
        "current_grid": current_grid,
        "recommended_grid": recommended_grid,
        "superfarm_lane": superfarm_lane,
        "greenhouse_reservation": {
            "target_slots": gh_target_slots,
            "current_greenhouse_plots": sorted(existing_gh_ids),
            "recommended_greenhouse_plots": sorted(reserved_gh_ids),
        },
        "priority_crops": priority_crops[:5],
        "next_actions": next_actions,
        "unlock_checklist": list(insp.get("unlock_checklist") or []),
        "preset_limitation_note": _PRESET_LIMITATION_NOTE,
    }


def _short_cell_tag(cell: dict[str, Any], *, recommended: bool) -> str:
    pid = cell["plot_id"]
    if pid == 0:
        return "[00:BARN   ]"
    if not recommended:
        status = cell["status"]
        if status == "locked":
            return f"[{pid:02d}:LOCKED ]"
        if status == "greenhouse":
            return f"[{pid:02d}:GH     ]"
        if cell["pests"] > 0:
            return f"[{pid:02d}:PESTx{cell['pests']:<2}]"
        if status == "uncleared":
            return f"[{pid:02d}:UNCLEAR]"
        crop = (cell.get("detected_crop") or "OPEN")[:7].upper()
        return f"[{pid:02d}:{crop:<7}]"

    action = cell["recommended_action"]
    if action == "unlock_next":
        return f"[{pid:02d}:UNLOCK ]"
    if cell["recommended_role"] == "locked":
        return f"[{pid:02d}:LOCKED ]"
    if action == "pest_clear":
        return f"[{pid:02d}:PEST!  ]"
    if action == "clear":
        return f"[{pid:02d}:CLEAR! ]"
    if action == "greenhouse" or cell["recommended_role"] == "greenhouse":
        return f"[{pid:02d}:GH     ]"
    crop = (cell.get("recommended_crop") or "KEEP")[:7].upper()
    return f"[{pid:02d}:{crop:<7}]"


def format_garden_plot_plan(res: dict[str, Any]) -> str:
    """Format 2-layer 5x5 Garden Plot Grid & stage-aware recommendations in clean text."""
    lines: list[str] = []
    mode_tag = "IRONMAN" if res.get("ironman") else "NORMAL"
    stage = str(res.get("stage") or "early").upper()
    lines.append(
        f"=== Garden 5x5 Plots ({mode_tag} | Stage: {stage} | Garden Lv {res.get('garden_level', 0)} | "
        f"{res.get('unlocked_count', 0)}/{res.get('total_plots', TOTAL_PLOTS)} Unlocked) ==="
    )

    cur_grid = res.get("current_grid") or {}
    lines.append("Current 5x5 Layout:")
    for row in cur_grid.get("grid") or []:
        lines.append("  " + " ".join(_short_cell_tag(c, recommended=False) for c in row))

    lines.append("Recommended 5x5 Layout:")
    for row in res.get("recommended_grid") or []:
        lines.append("  " + " ".join(_short_cell_tag(c, recommended=True) for c in row))

    lane = res.get("superfarm_lane")
    if isinstance(lane, dict):
        pids_str = ", ".join(f"#{pid}" for pid in lane.get("plot_ids") or [])
        miss_str = ", ".join(f"#{pid}" for pid in lane.get("missing_plot_ids") or []) or "none (complete!)"
        lines.append(
            f"Superfarm 5-Plot Lane ({lane.get('label')}): [{pids_str}] | Target Crop: {lane.get('target_crop')} | Missing Unlocks: {miss_str}"
        )

    gh_res = res.get("greenhouse_reservation") or {}
    if gh_res.get("target_slots", 0) > 0:
        cur_gh = gh_res.get("current_greenhouse_plots") or []
        rec_gh = gh_res.get("recommended_greenhouse_plots") or []
        lines.append(
            f"Greenhouse Reservation (Garden 7+, target {gh_res.get('target_slots')}): "
            f"Active={cur_gh or 'none'} | Reserve={rec_gh or 'none'}"
        )

    actions = res.get("next_actions") or []
    if actions:
        lines.append("Next Actions:")
        for act in actions[:8]:
            lines.append(f"  - {act}")

    if res.get("unlock_checklist"):
        lines.append("Garden Unlock Checklist:")
        for step in res["unlock_checklist"]:
            lines.append(f"  - {step}")

    note = res.get("preset_limitation_note") or _PRESET_LIMITATION_NOTE
    lines.append(f"Note: {note}")
    return "\n".join(lines)
