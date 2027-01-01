#!/usr/bin/env python3
"""Canonical 40-mutation Greenhouse catalog, SkyShards codec, layout validator, and preset auditor.

Canonical crop & mutation attributes (size, ground, rarity, requirements, special rules,
spawn_weight, growth_stages, requires_watering, positive/negative buffs, drops) are adapted
from the MIT-licensed Campionnn/SkyShards-Greenhouse project (``public/greenhouse/data.json``).
Grid encoding/decoding and URL extraction mirror SkyShards ``designEncoding.ts`` and
Skyblocker ``SkyShardsLayout.java`` / ``GreenhousePaste.java``.
"""

from __future__ import annotations

import base64
from pathlib import Path
import re
import sys
import urllib.parse
import zlib
from typing import Any

if sys.stdout is not None and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

GRID_SIZE = 10
TOTAL_CELLS = 100
MAX_DECOMPRESSED_BYTES = 4096

DEFAULT_UNLOCKED_CELLS: frozenset[tuple[int, int]] = frozenset(
    (r, c)
    for r in range(3, 7)
    for c in range(3, 7)
    if (r, c) not in {(3, 3), (3, 6), (6, 3), (6, 6)}
)

# Immutable palette indices 0..16 (exact SkyShards / Skyblocker order).
CROP_IDS: tuple[str, ...] = (
    "wheat",
    "potato",
    "carrot",
    "pumpkin",
    "melon",
    "cocoa_beans",
    "sugar_cane",
    "cactus",
    "nether_wart",
    "red_mushroom",
    "brown_mushroom",
    "moonflower",
    "sunflower",
    "wild_rose",
    "fire",
    "dead_plant",
    "fermento",
)

# Immutable palette indices 17..56 (exact SkyShards / Skyblocker order).
MUTATION_IDS: tuple[str, ...] = (
    "ashwreath",
    "choconut",
    "dustgrain",
    "gloomgourd",
    "lonelily",
    "scourroot",
    "shadevine",
    "veilshroom",
    "witherbloom",
    "chocoberry",
    "cindershade",
    "coalroot",
    "creambloom",
    "duskbloom",
    "thornshade",
    "blastberry",
    "cheesebite",
    "chloronite",
    "do_not_eat_shroom",
    "fleshtrap",
    "magic_jellybean",
    "noctilume",
    "snoozling",
    "soggybud",
    "chorus_fruit",
    "plantboy_advance",
    "puffercloud",
    "shellfruit",
    "startlevine",
    "stoplight_petal",
    "thunderling",
    "turtlellini",
    "zombud",
    "all_in_aloe",
    "devourer",
    "glasscorn",
    "godseed",
    "jerryflower",
    "phantomleaf",
    "timestalk",
)

# Immutable ground indices 0..5.
GROUND_TYPES: tuple[str, ...] = (
    "farmland",
    "sand",
    "soul_sand",
    "mycelium",
    "netherrack",
    "end_stone",
)

_ALL_PLANT_IDS: tuple[str, ...] = CROP_IDS + MUTATION_IDS
_PLANT_ID_TO_INDEX: dict[str, int] = {pid: idx for idx, pid in enumerate(_ALL_PLANT_IDS)}
_GROUND_TO_INDEX: dict[str, int] = {g: idx for idx, g in enumerate(GROUND_TYPES)}
_FIRST_MUTATION_INDEX = len(CROP_IDS)
_BASE36_ALPHABET = "0123456789abcdefghijklmnopqrstuvwxyz"

CROP_CATALOG: dict[str, dict[str, Any]] = {
    "wheat": {
        "id": "wheat",
        "name": "Wheat",
        "size": 1,
        "ground": "farmland",
        "growth_stages": 8,
        "positive_buffs": ("harvest_boost",),
        "negative_buffs": (),
        "garden_level_req": 1,
        "drops": {"wheat": 72, "seeds": 1},
        "bz_id": "WHEAT",
    },
    "potato": {
        "id": "potato",
        "name": "Potato",
        "size": 1,
        "ground": "farmland",
        "growth_stages": 8,
        "positive_buffs": ("immunity",),
        "negative_buffs": (),
        "garden_level_req": 1,
        "drops": {"potato": 150},
        "bz_id": "POTATO_ITEM",
    },
    "carrot": {
        "id": "carrot",
        "name": "Carrot",
        "size": 1,
        "ground": "farmland",
        "growth_stages": 8,
        "positive_buffs": ("xp_boost",),
        "negative_buffs": (),
        "garden_level_req": 1,
        "drops": {"carrot": 175},
        "bz_id": "CARROT_ITEM",
    },
    "pumpkin": {
        "id": "pumpkin",
        "name": "Pumpkin",
        "size": 1,
        "ground": "farmland",
        "growth_stages": 11,
        "positive_buffs": ("bonus_drops",),
        "negative_buffs": (),
        "garden_level_req": 1,
        "drops": {"pumpkin": 68},
        "bz_id": "PUMPKIN",
    },
    "melon": {
        "id": "melon",
        "name": "Melon",
        "size": 1,
        "ground": "farmland",
        "growth_stages": 11,
        "positive_buffs": ("water_retain",),
        "negative_buffs": (),
        "garden_level_req": 1,
        "drops": {"melon": 320},
        "bz_id": "MELON",
    },
    "cocoa_beans": {
        "id": "cocoa_beans",
        "name": "Cocoa Beans",
        "size": 1,
        "ground": "farmland",
        "growth_stages": 6,
        "positive_buffs": ("immunity",),
        "negative_buffs": (),
        "garden_level_req": 1,
        "drops": {"cocoa_beans": 120},
        "bz_id": "INK_SACK:3",
    },
    "sugar_cane": {
        "id": "sugar_cane",
        "name": "Sugar Cane",
        "size": 1,
        "ground": "sand",
        "growth_stages": 8,
        "positive_buffs": ("improved_xp_boost",),
        "negative_buffs": ("harvest_loss",),
        "garden_level_req": 1,
        "drops": {"sugar_cane": 136},
        "bz_id": "SUGAR_CANE",
    },
    "cactus": {
        "id": "cactus",
        "name": "Cactus",
        "size": 1,
        "ground": "sand",
        "growth_stages": 8,
        "positive_buffs": ("improved_water_retain",),
        "negative_buffs": ("harvest_loss",),
        "garden_level_req": 1,
        "drops": {"cactus": 132},
        "bz_id": "CACTUS",
    },
    "nether_wart": {
        "id": "nether_wart",
        "name": "Nether Wart",
        "size": 1,
        "ground": "soul_sand",
        "growth_stages": 8,
        "positive_buffs": ("improved_harvest_boost",),
        "negative_buffs": ("xp_loss",),
        "garden_level_req": 1,
        "drops": {"nether_wart": 108},
        "bz_id": "NETHER_STALK",
    },
    "red_mushroom": {
        "id": "red_mushroom",
        "name": "Red Mushroom",
        "size": 1,
        "ground": "mycelium",
        "growth_stages": 6,
        "positive_buffs": ("improved_harvest_boost",),
        "negative_buffs": ("water_drain",),
        "garden_level_req": 1,
        "drops": {"red_mushroom": 30},
        "bz_id": "RED_MUSHROOM",
    },
    "brown_mushroom": {
        "id": "brown_mushroom",
        "name": "Brown Mushroom",
        "size": 1,
        "ground": "mycelium",
        "growth_stages": 6,
        "positive_buffs": ("improved_harvest_boost",),
        "negative_buffs": ("water_drain",),
        "garden_level_req": 1,
        "drops": {"brown_mushroom": 30},
        "bz_id": "BROWN_MUSHROOM",
    },
    "moonflower": {
        "id": "moonflower",
        "name": "Moonflower",
        "size": 1,
        "ground": "farmland",
        "growth_stages": 15,
        "positive_buffs": ("bonus_drops",),
        "negative_buffs": (),
        "garden_level_req": 11,
        "drops": {"moonflower": 232},
        "bz_id": "MOONFLOWER",
    },
    "sunflower": {
        "id": "sunflower",
        "name": "Sunflower",
        "size": 1,
        "ground": "farmland",
        "growth_stages": 15,
        "positive_buffs": ("bonus_drops",),
        "negative_buffs": (),
        "garden_level_req": 11,
        "drops": {"sunflower": 232},
        "bz_id": "DOUBLE_PLANT",
    },
    "wild_rose": {
        "id": "wild_rose",
        "name": "Wild Rose",
        "size": 1,
        "ground": "farmland",
        "growth_stages": 15,
        "positive_buffs": ("effect_spread",),
        "negative_buffs": (),
        "garden_level_req": 12,
        "drops": {"wild_rose": 200},
        "bz_id": "WILD_ROSE",
    },
    "fire": {
        "id": "fire",
        "name": "Fire",
        "size": 1,
        "ground": "netherrack",
        "growth_stages": None,
        "positive_buffs": (),
        "negative_buffs": (),
        "garden_level_req": 1,
        "drops": {},
        "bz_id": None,
    },
    "dead_plant": {
        "id": "dead_plant",
        "name": "Dead Plant",
        "size": 1,
        "ground": "farmland",
        "growth_stages": None,
        "positive_buffs": (),
        "negative_buffs": (),
        "garden_level_req": 1,
        "drops": {},
        "bz_id": "DEAD_PLANT",
    },
    "fermento": {
        "id": "fermento",
        "name": "Fermento",
        "size": 1,
        "ground": "farmland",
        "growth_stages": None,
        "positive_buffs": (),
        "negative_buffs": (),
        "garden_level_req": 1,
        "drops": {},
        "bz_id": "FERMENTO",
    },
}

MUTATION_CATALOG: dict[str, dict[str, Any]] = {
    "ashwreath": {
        "id": "ashwreath",
        "name": "Ashwreath",
        "rarity": "common",
        "size": 1,
        "ground": "soul_sand",
        "requirements": (("nether_wart", 2), ("fire", 2)),
        "special": None,
        "spawn_weight": 30.0,
        "growth_stages": 0,
        "requires_watering": False,
        "positive_buffs": ("improved_harvest_boost",),
        "negative_buffs": ("xp_loss",),
        "drops": {"nether_wart": 180},
        "bz_id": "ASHWREATH",
    },
    "choconut": {
        "id": "choconut",
        "name": "Choconut",
        "rarity": "common",
        "size": 1,
        "ground": "farmland",
        "requirements": (("cocoa_beans", 2),),
        "special": None,
        "spawn_weight": 30.0,
        "growth_stages": 0,
        "requires_watering": False,
        "positive_buffs": ("immunity",),
        "negative_buffs": (),
        "drops": {"cocoa_beans": 200},
        "bz_id": "CHOCONUT",
    },
    "dustgrain": {
        "id": "dustgrain",
        "name": "Dustgrain",
        "rarity": "common",
        "size": 1,
        "ground": "farmland",
        "requirements": (("wheat", 2),),
        "special": None,
        "spawn_weight": 30.0,
        "growth_stages": 0,
        "requires_watering": False,
        "positive_buffs": ("harvest_boost",),
        "negative_buffs": (),
        "drops": {"wheat": 100},
        "bz_id": "DUSTGRAIN",
    },
    "gloomgourd": {
        "id": "gloomgourd",
        "name": "Gloomgourd",
        "rarity": "common",
        "size": 1,
        "ground": "farmland",
        "requirements": (("pumpkin", 1), ("melon", 1)),
        "special": None,
        "spawn_weight": 30.0,
        "growth_stages": 0,
        "requires_watering": False,
        "positive_buffs": ("bonus_drops", "water_retain"),
        "negative_buffs": (),
        "drops": {"pumpkin": 34, "melon": 160},
        "bz_id": "GLOOMGOURD",
    },
    "lonelily": {
        "id": "lonelily",
        "name": "Lonelily",
        "rarity": "common",
        "size": 1,
        "ground": "farmland",
        "requirements": (),
        "special": "requires_zero_adjacent",
        "spawn_weight": 0.6,
        "growth_stages": 0,
        "requires_watering": False,
        "positive_buffs": ("bonus_drops",),
        "negative_buffs": (),
        "drops": {"potato": 525, "carrot": 613, "pumpkin": 298},
        "bz_id": "LONELILY",
    },
    "scourroot": {
        "id": "scourroot",
        "name": "Scourroot",
        "rarity": "common",
        "size": 1,
        "ground": "farmland",
        "requirements": (("potato", 1), ("carrot", 1)),
        "special": None,
        "spawn_weight": 30.0,
        "growth_stages": 0,
        "requires_watering": False,
        "positive_buffs": ("xp_boost", "immunity"),
        "negative_buffs": (),
        "drops": {"potato": 102, "carrot": 119},
        "bz_id": "SCOURROOT",
    },
    "shadevine": {
        "id": "shadevine",
        "name": "Shadevine",
        "rarity": "common",
        "size": 1,
        "ground": "farmland",
        "requirements": (("cactus", 1), ("sugar_cane", 1)),
        "special": None,
        "spawn_weight": 30.0,
        "growth_stages": 0,
        "requires_watering": False,
        "positive_buffs": ("improved_xp_boost", "improved_water_retain"),
        "negative_buffs": ("harvest_loss",),
        "drops": {"cactus": 78, "sugar_cane": 104},
        "bz_id": "SHADEVINE",
    },
    "veilshroom": {
        "id": "veilshroom",
        "name": "Veilshroom",
        "rarity": "common",
        "size": 1,
        "ground": "mycelium",
        "requirements": (("red_mushroom", 1), ("brown_mushroom", 1)),
        "special": None,
        "spawn_weight": 30.0,
        "growth_stages": 0,
        "requires_watering": False,
        "positive_buffs": ("improved_harvest_boost",),
        "negative_buffs": ("water_drain",),
        "drops": {"brown_mushroom": 28, "red_mushroom": 28},
        "bz_id": "VEILSHROOM",
    },
    "witherbloom": {
        "id": "witherbloom",
        "name": "Witherbloom",
        "rarity": "common",
        "size": 1,
        "ground": "soul_sand",
        "requirements": (("dead_plant", 4),),
        "special": None,
        "spawn_weight": 30.0,
        "growth_stages": 0,
        "requires_watering": False,
        "positive_buffs": ("effect_spread",),
        "negative_buffs": (),
        "drops": {"wild_rose": 184},
        "bz_id": "WITHERBLOOM",
    },
    "chocoberry": {
        "id": "chocoberry",
        "name": "Chocoberry",
        "rarity": "uncommon",
        "size": 1,
        "ground": "farmland",
        "requirements": (("choconut", 6), ("gloomgourd", 2)),
        "special": None,
        "spawn_weight": 25.0,
        "growth_stages": 6,
        "requires_watering": True,
        "positive_buffs": ("water_retain",),
        "negative_buffs": (),
        "drops": {"cocoa_beans": 440, "pumpkin": 187, "melon": 1760},
        "bz_id": "CHOCOBERRY",
    },
    "cindershade": {
        "id": "cindershade",
        "name": "Cindershade",
        "rarity": "uncommon",
        "size": 1,
        "ground": "soul_sand",
        "requirements": (("ashwreath", 4), ("witherbloom", 4)),
        "special": None,
        "spawn_weight": 25.0,
        "growth_stages": 8,
        "requires_watering": False,
        "positive_buffs": ("effect_spread", "improved_harvest_boost"),
        "negative_buffs": ("xp_loss",),
        "drops": {"nether_wart": 1020, "wild_rose": 680},
        "bz_id": "CINDERSHADE",
    },
    "coalroot": {
        "id": "coalroot",
        "name": "Coalroot",
        "rarity": "uncommon",
        "size": 1,
        "ground": "farmland",
        "requirements": (("ashwreath", 5), ("scourroot", 3)),
        "special": None,
        "spawn_weight": 25.0,
        "growth_stages": 8,
        "requires_watering": True,
        "positive_buffs": ("xp_boost",),
        "negative_buffs": (),
        "drops": {"potato": 510, "carrot": 1190, "nether_wart": 510},
        "bz_id": "COALROOT",
    },
    "creambloom": {
        "id": "creambloom",
        "name": "Creambloom",
        "rarity": "uncommon",
        "size": 1,
        "ground": "farmland",
        "requirements": (("choconut", 8),),
        "special": None,
        "spawn_weight": 25.0,
        "growth_stages": 6,
        "requires_watering": True,
        "positive_buffs": ("immunity",),
        "negative_buffs": (),
        "drops": {"cocoa_beans": 2240},
        "bz_id": "CREAMBLOOM",
    },
    "duskbloom": {
        "id": "duskbloom",
        "name": "Duskbloom",
        "rarity": "uncommon",
        "size": 1,
        "ground": "farmland",
        "requirements": (("moonflower", 2), ("shadevine", 2), ("sunflower", 2), ("dustgrain", 2)),
        "special": None,
        "spawn_weight": 25.0,
        "growth_stages": 8,
        "requires_watering": True,
        "positive_buffs": ("bonus_drops",),
        "negative_buffs": (),
        "drops": {"moonflower": 720, "sunflower": 720, "wheat": 360},
        "bz_id": "DUSKBLOOM",
    },
    "thornshade": {
        "id": "thornshade",
        "name": "Thornshade",
        "rarity": "uncommon",
        "size": 1,
        "ground": "farmland",
        "requirements": (("wild_rose", 4), ("veilshroom", 4)),
        "special": None,
        "spawn_weight": 25.0,
        "growth_stages": 8,
        "requires_watering": True,
        "positive_buffs": ("effect_spread",),
        "negative_buffs": (),
        "drops": {"brown_mushroom": 190, "red_mushroom": 190, "wild_rose": 800},
        "bz_id": "THORNSHADE",
    },
    "blastberry": {
        "id": "blastberry",
        "name": "Blastberry",
        "rarity": "rare",
        "size": 1,
        "ground": "sand",
        "requirements": (("chocoberry", 5), ("ashwreath", 3)),
        "special": None,
        "spawn_weight": 25.0,
        "growth_stages": 6,
        "requires_watering": True,
        "positive_buffs": ("immunity", "improved_harvest_boost"),
        "negative_buffs": ("xp_loss",),
        "drops": {"cocoa_beans": 800, "nether_wart": 1200},
        "bz_id": "BLASTBERRY",
    },
    "cheesebite": {
        "id": "cheesebite",
        "name": "Cheesebite",
        "rarity": "rare",
        "size": 1,
        "ground": "farmland",
        "requirements": (("creambloom", 4), ("fermento", 4)),
        "special": None,
        "spawn_weight": 25.0,
        "growth_stages": 10,
        "requires_watering": True,
        "positive_buffs": ("improved_water_retain",),
        "negative_buffs": ("harvest_loss",),
        "drops": {"brown_mushroom": 253, "red_mushroom": 253, "cactus": 800, "sugar_cane": 1067},
        "bz_id": "CHEESEBITE",
    },
    "chloronite": {
        "id": "chloronite",
        "name": "Chloronite",
        "rarity": "rare",
        "size": 1,
        "ground": "farmland",
        "requirements": (("coalroot", 6), ("thornshade", 2)),
        "special": None,
        "spawn_weight": 25.0,
        "growth_stages": 10,
        "requires_watering": True,
        "positive_buffs": ("immunity",),
        "negative_buffs": (),
        "drops": {"brown_mushroom": 128, "red_mushroom": 128, "wild_rose": 540, "potato": 810, "carrot": 945},
        "bz_id": "CHLORONITE",
    },
    "do_not_eat_shroom": {
        "id": "do_not_eat_shroom",
        "name": "Do-not-eat-shroom",
        "rarity": "rare",
        "size": 1,
        "ground": "farmland",
        "requirements": (("veilshroom", 4), ("scourroot", 4)),
        "special": None,
        "spawn_weight": 25.0,
        "growth_stages": 8,
        "requires_watering": True,
        "positive_buffs": ("improved_harvest_boost",),
        "negative_buffs": ("water_drain",),
        "drops": {"brown_mushroom": 200, "red_mushroom": 200, "potato": 630, "carrot": 735},
        "bz_id": "DO_NOT_EAT_SHROOM",
    },
    "fleshtrap": {
        "id": "fleshtrap",
        "name": "Fleshtrap",
        "rarity": "rare",
        "size": 1,
        "ground": "farmland",
        "requirements": (("cindershade", 4), ("lonelily", 4)),
        "special": None,
        "spawn_weight": 25.0,
        "growth_stages": 14,
        "requires_watering": True,
        "positive_buffs": ("bonus_drops",),
        "negative_buffs": (),
        "drops": {"pumpkin": 289, "potato": 510, "carrot": 595},
        "bz_id": "FLESHTRAP",
    },
    "magic_jellybean": {
        "id": "magic_jellybean",
        "name": "Magic Jellybean",
        "rarity": "rare",
        "size": 1,
        "ground": "sand",
        "requirements": (("sugar_cane", 5), ("duskbloom", 3)),
        "special": None,
        "spawn_weight": 25.0,
        "growth_stages": 120,
        "requires_watering": True,
        "positive_buffs": ("improved_xp_boost",),
        "negative_buffs": ("harvest_loss",),
        "drops": {"moonflower": 600, "sunflower": 600, "sugar_cane": 1200},
        "bz_id": "MAGIC_JELLYBEAN",
    },
    "noctilume": {
        "id": "noctilume",
        "name": "Noctilume",
        "rarity": "rare",
        "size": 2,
        "ground": "farmland",
        "requirements": (("duskbloom", 6), ("lonelily", 6)),
        "special": None,
        "spawn_weight": 25.0,
        "growth_stages": 4,
        "requires_watering": True,
        "positive_buffs": ("effect_spread", "improved_water_retain"),
        "negative_buffs": ("harvest_loss",),
        "drops": {"cactus": 1590, "wild_rose": 2120},
        "bz_id": "NOCTILUME",
    },
    "snoozling": {
        "id": "snoozling",
        "name": "Snoozling",
        "rarity": "rare",
        "size": 3,
        "ground": "farmland",
        "requirements": (("creambloom", 4), ("dustgrain", 3), ("witherbloom", 3), ("duskbloom", 3), ("thornshade", 3)),
        "special": None,
        "spawn_weight": 25.0,
        "growth_stages": 20,
        "requires_watering": True,
        "positive_buffs": ("bonus_drops",),
        "negative_buffs": (),
        "drops": {"moonflower": 4200, "sunflower": 4200, "cactus": 3150, "sugar_cane": 4200},
        "bz_id": "SNOOZLING",
    },
    "soggybud": {
        "id": "soggybud",
        "name": "Soggybud",
        "rarity": "rare",
        "size": 1,
        "ground": "farmland",
        "requirements": (("melon", 2), ("gloomgourd", 2)),
        "special": None,
        "spawn_weight": 25.0,
        "growth_stages": 10,
        "requires_watering": True,
        "positive_buffs": ("water_retain",),
        "negative_buffs": (),
        "drops": {"melon": 1920},
        "bz_id": "SOGGYBUD",
    },
    "chorus_fruit": {
        "id": "chorus_fruit",
        "name": "Chorus Fruit",
        "rarity": "epic",
        "size": 1,
        "ground": "end_stone",
        "requirements": (("chloronite", 5), ("magic_jellybean", 3)),
        "special": None,
        "spawn_weight": 25.0,
        "growth_stages": 12,
        "requires_watering": False,
        "positive_buffs": ("improved_xp_boost",),
        "negative_buffs": ("harvest_loss",),
        "drops": {"potato": 1050, "carrot": 1225, "sugar_cane": 1400},
        "bz_id": "CHORUS_FRUIT",
    },
    "plantboy_advance": {
        "id": "plantboy_advance",
        "name": "PlantBoy Advance",
        "rarity": "epic",
        "size": 2,
        "ground": "farmland",
        "requirements": (("snoozling", 6), ("thunderling", 6)),
        "special": None,
        "spawn_weight": 25.0,
        "growth_stages": 12,
        "requires_watering": False,
        "positive_buffs": ("harvest_boost",),
        "negative_buffs": (),
        "drops": {"moonflower": 4600, "sunflower": 4600, "wheat": 4600},
        "bz_id": "PLANTBOY_ADVANCE",
    },
    "puffercloud": {
        "id": "puffercloud",
        "name": "Puffercloud",
        "rarity": "epic",
        "size": 1,
        "ground": "farmland",
        "requirements": (("snoozling", 2), ("do_not_eat_shroom", 6)),
        "special": None,
        "spawn_weight": 25.0,
        "growth_stages": 14,
        "requires_watering": True,
        "positive_buffs": ("improved_harvest_boost",),
        "negative_buffs": ("water_drain",),
        "drops": {"brown_mushroom": 570, "red_mushroom": 570, "moonflower": 1200, "sunflower": 1200},
        "bz_id": "PUFFERCLOUD",
    },
    "shellfruit": {
        "id": "shellfruit",
        "name": "Shellfruit",
        "rarity": "epic",
        "size": 1,
        "ground": "farmland",
        "requirements": (),
        "special": "explode_turtlellini_with_blastberry",
        "spawn_weight": 0.0,
        "growth_stages": 0,
        "requires_watering": False,
        "positive_buffs": ("immunity", "water_retain"),
        "negative_buffs": (),
        "drops": {"cocoa_beans": 400},
        "bz_id": "SHELLFRUIT",
    },
    "startlevine": {
        "id": "startlevine",
        "name": "Startlevine",
        "rarity": "epic",
        "size": 1,
        "ground": "farmland",
        "requirements": (("blastberry", 4), ("cheesebite", 4)),
        "special": None,
        "spawn_weight": 25.0,
        "growth_stages": 12,
        "requires_watering": True,
        "positive_buffs": ("improved_xp_boost", "improved_water_retain"),
        "negative_buffs": ("harvest_loss",),
        "drops": {"cactus": 2250, "sugar_cane": 3000},
        "bz_id": "STARTLEVINE",
    },
    "stoplight_petal": {
        "id": "stoplight_petal",
        "name": "Stoplight Petal",
        "rarity": "epic",
        "size": 1,
        "ground": "farmland",
        "requirements": (("snoozling", 4), ("noctilume", 4)),
        "special": None,
        "spawn_weight": 25.0,
        "growth_stages": 12,
        "requires_watering": True,
        "positive_buffs": ("effect_spread", "improved_water_retain"),
        "negative_buffs": ("harvest_loss",),
        "drops": {"cactus": 7500, "wild_rose": 10000},
        "bz_id": "STOPLIGHT_PETAL",
    },
    "thunderling": {
        "id": "thunderling",
        "name": "Thunderling",
        "rarity": "epic",
        "size": 1,
        "ground": "farmland",
        "requirements": (("soggybud", 5), ("noctilume", 3)),
        "special": None,
        "spawn_weight": 25.0,
        "growth_stages": 16,
        "requires_watering": False,
        "positive_buffs": ("effect_spread",),
        "negative_buffs": (),
        "drops": {"cactus": 1650, "melon": 4400, "wild_rose": 4400},
        "bz_id": "THUNDERLING",
    },
    "turtlellini": {
        "id": "turtlellini",
        "name": "Turtlellini",
        "rarity": "rare",
        "size": 1,
        "ground": "farmland",
        "requirements": (("soggybud", 4), ("choconut", 4)),
        "special": None,
        "spawn_weight": 25.0,
        "growth_stages": 0,
        "requires_watering": False,
        "positive_buffs": ("immunity", "water_retain"),
        "negative_buffs": (),
        "drops": {"melon": 800},
        "bz_id": "TURTLELLINI",
    },
    "zombud": {
        "id": "zombud",
        "name": "Zombud",
        "rarity": "epic",
        "size": 1,
        "ground": "soul_sand",
        "requirements": (("dead_plant", 4), ("cindershade", 2), ("fleshtrap", 2)),
        "special": None,
        "spawn_weight": 25.0,
        "growth_stages": 16,
        "requires_watering": False,
        "positive_buffs": ("effect_spread", "bonus_drops"),
        "negative_buffs": (),
        "drops": {"pumpkin": 765, "wild_rose": 1800},
        "bz_id": "ZOMBUD",
    },
    "all_in_aloe": {
        "id": "all_in_aloe",
        "name": "All-in Aloe",
        "rarity": "legendary",
        "size": 1,
        "ground": "sand",
        "requirements": (("magic_jellybean", 6), ("plantboy_advance", 2)),
        "special": None,
        "spawn_weight": 25.0,
        "growth_stages": 27,
        "requires_watering": False,
        "positive_buffs": ("harvest_boost",),
        "negative_buffs": (),
        "drops": {"moonflower": 140, "sunflower": 140, "wheat": 140},
        "bz_id": "ALL_IN_ALOE",
    },
    "devourer": {
        "id": "devourer",
        "name": "Devourer",
        "rarity": "legendary",
        "size": 1,
        "ground": "farmland",
        "requirements": (("puffercloud", 4), ("zombud", 4)),
        "special": None,
        "spawn_weight": 20.0,
        "growth_stages": 16,
        "requires_watering": True,
        "positive_buffs": ("improved_harvest_boost", "bonus_drops"),
        "negative_buffs": ("water_drain",),
        "drops": {"brown_mushroom": 1805, "red_mushroom": 1805, "pumpkin": 3230},
        "bz_id": "DEVOURER",
    },
    "glasscorn": {
        "id": "glasscorn",
        "name": "Glasscorn",
        "rarity": "legendary",
        "size": 2,
        "ground": "sand",
        "requirements": (("startlevine", 6), ("chloronite", 6)),
        "special": None,
        "spawn_weight": 20.0,
        "growth_stages": 8,
        "requires_watering": True,
        "positive_buffs": ("immunity", "improved_water_retain"),
        "negative_buffs": ("harvest_loss",),
        "drops": {"potato": 4800, "cactus": 7200},
        "bz_id": "GLASSCORN",
    },
    "godseed": {
        "id": "godseed",
        "name": "Godseed",
        "rarity": "legendary",
        "size": 3,
        "ground": "farmland",
        "requirements": (),
        "special": "all_positive_crop_effects",
        "spawn_weight": 5.0,
        "growth_stages": 40,
        "requires_watering": True,
        "positive_buffs": (
            "improved_harvest_boost",
            "improved_water_retain",
            "improved_xp_boost",
            "immunity",
            "bonus_drops",
            "effect_spread",
        ),
        "negative_buffs": (),
        "drops": {
            "brown_mushroom": 117,
            "cocoa_beans": 492,
            "moonflower": 492,
            "carrot": 862,
            "sunflower": 492,
            "cactus": 369,
            "sugar_cane": 492,
            "pumpkin": 209,
            "wheat": 246,
            "melon": 985,
            "potato": 738,
            "nether_wart": 738,
            "red_mushroom": 117,
            "wild_rose": 492,
        },
        "bz_id": "GODSEED",
    },
    "jerryflower": {
        "id": "jerryflower",
        "name": "Jerryflower",
        "rarity": "legendary",
        "size": 1,
        "ground": "farmland",
        "requirements": (),
        "special": "grow_the_jerryseed",
        "spawn_weight": 0.0,
        "growth_stages": 10,
        "requires_watering": False,
        "positive_buffs": (),
        "negative_buffs": (),
        "drops": {},
        "bz_id": None,
    },
    "phantomleaf": {
        "id": "phantomleaf",
        "name": "Phantomleaf",
        "rarity": "legendary",
        "size": 1,
        "ground": "soul_sand",
        "requirements": (("chorus_fruit", 4), ("shellfruit", 4)),
        "special": None,
        "spawn_weight": 20.0,
        "growth_stages": 15,
        "requires_watering": False,
        "positive_buffs": ("immunity", "xp_boost"),
        "negative_buffs": (),
        "drops": {"potato": 3000, "carrot": 3500},
        "bz_id": "PHANTOMLEAF",
    },
    "timestalk": {
        "id": "timestalk",
        "name": "Timestalk",
        "rarity": "legendary",
        "size": 1,
        "ground": "end_stone",
        "requirements": (("stoplight_petal", 4), ("chorus_fruit", 2), ("shellfruit", 2)),
        "special": None,
        "spawn_weight": 20.0,
        "growth_stages": 14,
        "requires_watering": True,
        "positive_buffs": ("improved_xp_boost", "improved_water_retain"),
        "negative_buffs": ("harvest_loss",),
        "drops": {"cactus": 2700, "sugar_cane": 3600},
        "bz_id": "TIMESTALK",
    },
}

_PLANT_CATALOG: dict[str, dict[str, Any]] = {**CROP_CATALOG, **MUTATION_CATALOG}

_POSITIVE_BUFF_FAMILIES: dict[str, tuple[str, ...]] = {
    "harvest_boost": ("harvest_boost", "improved_harvest_boost"),
    "water_retain": ("water_retain", "improved_water_retain"),
    "xp_boost": ("xp_boost", "improved_xp_boost"),
    "immunity": ("immunity",),
    "bonus_drops": ("bonus_drops",),
    "effect_spread": ("effect_spread",),
}

_LAYOUT_PARAM_RE = re.compile(r"(?:^|[?&])layout=([^&#\s]+)")
_SHARE_PATH_RE = re.compile(r"/share/([^/?#\s]+)")


def _is_valid_grid_coord(val: object) -> bool:
    return isinstance(val, int) and not isinstance(val, bool) and 0 <= val < GRID_SIZE


def _to_base36(n: int) -> str:
    if n < 0:
        raise ValueError(f"Negative base-36 value: {n}")
    if n == 0:
        return "0"
    digits: list[str] = []
    while n:
        n, rem = divmod(n, 36)
        digits.append(_BASE36_ALPHABET[rem])
    return "".join(reversed(digits))


def _classify_host(host: str) -> str:
    h = host.strip().lower()
    if h == "skyshards.com" or h.endswith(".skyshards.com"):
        return "skyshards"
    if h == "skymutations.eu" or h.endswith(".skymutations.eu"):
        return "skymutations"
    return "unknown"


def build_unlocked_mask(
    greenhouse_slots: list[dict] | None, *, include_default: bool = True
) -> set[tuple[int, int]]:
    """Map Hypixel ``{"x": col, "z": row}`` slots to ``(row, col)`` unlocked coordinates."""
    mask: set[tuple[int, int]] = set(DEFAULT_UNLOCKED_CELLS) if include_default else set()
    if not isinstance(greenhouse_slots, list):
        return mask
    for slot in greenhouse_slots:
        if not isinstance(slot, dict):
            continue
        x = slot.get("x")
        z = slot.get("z")
        if _is_valid_grid_coord(x) and _is_valid_grid_coord(z):
            mask.add((z, x))
    return mask


def extract_layout_code(text: str) -> tuple[str, str]:
    """Return ``(site, code)`` where ``site`` is ``'skyshards'``, ``'skymutations'``, or ``'unknown'``."""
    raw = str(text or "").strip()
    if not raw:
        return "unknown", ""

    parsed = urllib.parse.urlparse(raw)
    if parsed.scheme in ("http", "https") and parsed.netloc:
        site = _classify_host(parsed.hostname or "")
        qs = urllib.parse.parse_qs(parsed.query)
        if "layout" in qs and qs["layout"]:
            return site, qs["layout"][0].strip()
        if m := _SHARE_PATH_RE.search(parsed.path):
            return site, m.group(1).strip()
        return site, ""

    head = re.split(r"[/?#\s]", raw, maxsplit=1)[0]
    site = "unknown"
    if "." in head and "://" not in raw:
        schemeless = urllib.parse.urlparse("https://" + raw)
        site = _classify_host(schemeless.hostname or "")

    if m := _LAYOUT_PARAM_RE.search(raw):
        return site, m.group(1).strip()
    if m := _SHARE_PATH_RE.search(raw):
        return site, m.group(1).strip()
    return site, raw


def skyshards_designer_url(code: str) -> str:
    """Build the SkyShards Greenhouse Designer URL for an encoded layout code."""
    return f"https://greenhouse.skyshards.com/designer?layout={code}"


def _encode_cell_token(kind: str, idx: int, two_char: bool) -> str:
    if kind == "empty":
        return ".." if two_char else "."
    if kind == "ground":
        return f"{idx}{idx}" if two_char else str(idx)
    base_ord = ord("a") if kind == "input" else ord("A")
    if not two_char:
        return chr(base_ord + idx)
    return chr(base_ord + idx // 26) + chr(base_ord + idx % 26)


def _decode_cell_token(tok: str, two_char: bool) -> tuple[str, int]:
    if tok == (".." if two_char else "."):
        return "empty", 0
    if not two_char:
        c = tok[0]
        if "0" <= c <= "5":
            return "ground", int(c)
        if "a" <= c <= "z":
            return "input", ord(c) - ord("a")
        if "A" <= c <= "Z":
            return "target", ord(c) - ord("A")
        raise ValueError(f"Invalid grid cell token: {tok!r}")

    c0, c1 = tok[0], tok[1]
    if c0 == c1 and "0" <= c0 <= "5":
        return "ground", int(c0)
    if "a" <= c0 <= "z" and "a" <= c1 <= "z":
        return "input", (ord(c0) - ord("a")) * 26 + (ord(c1) - ord("a"))
    if "A" <= c0 <= "Z" and "A" <= c1 <= "Z":
        return "target", (ord(c0) - ord("A")) * 26 + (ord(c1) - ord("A"))
    raise ValueError(f"Invalid 2-char grid cell token: {tok!r}")


def _validate_plant_entries(
    entries: list[dict] | None, *, require_mutation: bool
) -> list[tuple[str, int, int]]:
    if entries is None:
        return []
    if not isinstance(entries, list):
        raise ValueError("Plant entries must be a list")
    out: list[tuple[str, int, int]] = []
    valid_catalog = MUTATION_CATALOG if require_mutation else _PLANT_CATALOG
    for item in entries:
        if not isinstance(item, dict):
            raise ValueError("Each plant entry must be a dict")
        cid = item.get("crop_id")
        if not isinstance(cid, str) or cid not in valid_catalog:
            raise ValueError(f"Unknown or invalid crop_id: {cid!r}")
        r, c = item.get("row"), item.get("col")
        if not (_is_valid_grid_coord(r) and _is_valid_grid_coord(c)):
            raise ValueError(f"Out-of-bounds cell coordinates for {cid}: ({r!r}, {c!r})")
        out.append((cid, r, c))
    return out


def encode_skyshards_layout(
    inputs: list[dict],
    targets: list[dict],
    ground_tiles: list[dict] | None = None,
) -> str:
    """Encode inputs, targets, and bare ground tiles into a SkyShards base64url raw-deflate code."""
    parsed_inputs = _validate_plant_entries(inputs, require_mutation=False)
    parsed_targets = _validate_plant_entries(targets, require_mutation=True)

    parsed_grounds: list[tuple[int, int, int]] = []
    seen_ground_cells: set[tuple[int, int]] = set()
    if ground_tiles is not None:
        if not isinstance(ground_tiles, list):
            raise ValueError("ground_tiles must be a list")
        for gt in ground_tiles:
            if not isinstance(gt, dict):
                raise ValueError("Each ground tile must be a dict")
            g = gt.get("ground")
            if not isinstance(g, str) or g not in _GROUND_TO_INDEX:
                raise ValueError(f"Unknown ground type: {g!r}")
            r, c = gt.get("row"), gt.get("col")
            if not (_is_valid_grid_coord(r) and _is_valid_grid_coord(c)):
                raise ValueError(f"Out-of-bounds ground tile: ({r!r}, {c!r})")
            if (r, c) in seen_ground_cells:
                raise ValueError(f"Duplicate ground tile at ({r}, {c})")
            seen_ground_cells.add((r, c))
            parsed_grounds.append((_GROUND_TO_INDEX[g], r, c))

    input_palette: list[str] = []
    input_pos: dict[str, int] = {}
    for cid, _, _ in parsed_inputs:
        if cid not in input_pos:
            input_pos[cid] = len(input_palette)
            input_palette.append(cid)

    target_palette: list[str] = []
    target_pos: dict[str, int] = {}
    for cid, _, _ in parsed_targets:
        if cid not in target_pos:
            target_pos[cid] = len(target_palette)
            target_palette.append(cid)

    two_char = len(input_palette) > 26 or len(target_palette) > 26
    cells = [_encode_cell_token("empty", 0, two_char)] * TOTAL_CELLS

    for g_idx, r, c in parsed_grounds:
        cells[r * GRID_SIZE + c] = _encode_cell_token("ground", g_idx, two_char)

    occupied_top_left: set[tuple[int, int]] = set()
    for cid, r, c in parsed_inputs:
        if (r, c) in occupied_top_left:
            raise ValueError(f"Overlapping top-left cell at ({r}, {c})")
        occupied_top_left.add((r, c))
        cells[r * GRID_SIZE + c] = _encode_cell_token("input", input_pos[cid], two_char)

    for cid, r, c in parsed_targets:
        if (r, c) in occupied_top_left:
            raise ValueError(f"Overlapping top-left cell at ({r}, {c})")
        occupied_top_left.add((r, c))
        cells[r * GRID_SIZE + c] = _encode_cell_token("target", target_pos[cid], two_char)

    input_idx_str = ",".join(_to_base36(_PLANT_ID_TO_INDEX[cid]) for cid in input_palette)
    target_idx_str = ",".join(_to_base36(_PLANT_ID_TO_INDEX[cid]) for cid in target_palette)
    payload = f"{input_idx_str}|{target_idx_str}|{''.join(cells)}"

    comp = zlib.compressobj(level=9, wbits=-15)
    raw = comp.compress(payload.encode("utf-8")) + comp.flush()
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _parse_palette_section(section: str, *, require_mutation: bool) -> list[str]:
    if section == "":
        return []
    out: list[str] = []
    min_idx = _FIRST_MUTATION_INDEX if require_mutation else 0
    for tok in section.split(","):
        if not tok:
            raise ValueError("Empty palette index token")
        try:
            idx = int(tok, 36)
        except ValueError as exc:
            raise ValueError(f"Invalid base-36 palette token: {tok!r}") from exc
        if idx < min_idx or idx >= len(_ALL_PLANT_IDS):
            raise ValueError(f"Palette index out of range: {idx}")
        out.append(_ALL_PLANT_IDS[idx])
    return out


def decode_skyshards_layout(code_or_url: str) -> dict[str, Any]:
    """Decode a SkyShards Designer URL or raw code while enforcing ``MAX_DECOMPRESSED_BYTES``."""
    _, code = extract_layout_code(code_or_url)
    if not code:
        raise ValueError("Empty layout code")

    b64_std = code.replace("-", "+").replace("_", "/")
    rem = len(b64_std) % 4
    if rem == 1:
        raise ValueError("Invalid base64url layout code length")
    if rem:
        b64_std += "=" * (4 - rem)

    try:
        compressed = base64.b64decode(b64_std.encode("ascii"), validate=True)
    except Exception as exc:
        raise ValueError("Invalid base64url layout code") from exc

    try:
        decomp = zlib.decompressobj(wbits=-15)
        out = decomp.decompress(compressed, MAX_DECOMPRESSED_BYTES + 1)
        if len(out) > MAX_DECOMPRESSED_BYTES or decomp.unconsumed_tail:
            raise ValueError("Layout payload exceeds limit or truncated")
        tail = decomp.flush()
        if len(out) + len(tail) > MAX_DECOMPRESSED_BYTES or not decomp.eof or decomp.unused_data:
            raise ValueError("Layout payload exceeds limit or truncated")
        payload = (out + tail).decode("utf-8")
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("Corrupt deflate layout payload") from exc

    parts = payload.split("|")
    if len(parts) != 3:
        raise ValueError("Layout payload must have exactly 3 '|' sections")

    input_palette = _parse_palette_section(parts[0], require_mutation=False)
    target_palette = _parse_palette_section(parts[1], require_mutation=True)
    grid_str = parts[2]

    if len(grid_str) not in (TOTAL_CELLS, TOTAL_CELLS * 2):
        raise ValueError(f"Invalid grid length: {len(grid_str)}")
    two_char = len(grid_str) == TOTAL_CELLS * 2
    step = 2 if two_char else 1

    inputs: list[dict[str, Any]] = []
    targets: list[dict[str, Any]] = []
    ground_tiles: list[dict[str, Any]] = []

    for pos in range(TOTAL_CELLS):
        tok = grid_str[pos * step : (pos + 1) * step]
        kind, val = _decode_cell_token(tok, two_char)
        if kind == "empty":
            continue
        row, col = divmod(pos, GRID_SIZE)
        if kind == "ground":
            ground_tiles.append({"ground": GROUND_TYPES[val], "row": row, "col": col})
        elif kind == "input":
            if val >= len(input_palette):
                raise ValueError(f"Input palette reference {val} out of bounds")
            inputs.append({"crop_id": input_palette[val], "row": row, "col": col})
        elif kind == "target":
            if val >= len(target_palette):
                raise ValueError(f"Target palette reference {val} out of bounds")
            targets.append({"crop_id": target_palette[val], "row": row, "col": col})

    return {
        "inputs": inputs,
        "targets": targets,
        "ground_tiles": ground_tiles,
        "grid_size": GRID_SIZE,
    }


def _footprint_cells(row: int, col: int, size: int) -> list[tuple[int, int]]:
    return [(r, c) for r in range(row, row + size) for c in range(col, col + size)]


def _perimeter_cells(row: int, col: int, size: int) -> set[tuple[int, int]]:
    own = set(_footprint_cells(row, col, size))
    out: set[tuple[int, int]] = set()
    for r in range(max(0, row - 1), min(GRID_SIZE, row + size + 1)):
        for c in range(max(0, col - 1), min(GRID_SIZE, col + size + 1)):
            if (r, c) not in own:
                out.add((r, c))
    return out


def _place_entries(
    entries: list[dict],
    *,
    is_target: bool,
    unlocked_mask: set[tuple[int, int]],
    occupied: dict[tuple[int, int], str],
    garden_level: int | None,
    errors: list[str],
    crop_counts: dict[str, int],
    soil_counts: dict[str, int],
    locked_cells: set[tuple[int, int]],
) -> list[dict[str, Any]]:
    placed: list[dict[str, Any]] = []
    catalog = MUTATION_CATALOG if is_target else _PLANT_CATALOG
    role = "target" if is_target else "input"

    for idx, entry in enumerate(entries or ()):
        if not isinstance(entry, dict):
            errors.append(f"Invalid {role} entry at index {idx}")
            continue
        cid = entry.get("crop_id")
        if not isinstance(cid, str) or cid not in catalog:
            errors.append(f"Unknown {role} crop_id: {cid!r}")
            continue

        row, col = entry.get("row"), entry.get("col")
        if not (_is_valid_grid_coord(row) and _is_valid_grid_coord(col)):
            errors.append(f"{role} {cid} has out-of-bounds coordinates ({row!r}, {col!r})")
            continue

        info = catalog[cid]
        size = int(info["size"])
        if row + size > GRID_SIZE or col + size > GRID_SIZE:
            errors.append(
                f"{role} {cid} ({size}x{size}) at ({row}, {col}) extends outside {GRID_SIZE}x{GRID_SIZE} grid"
            )
            continue

        placement_ok = True
        if garden_level is not None and cid in CROP_CATALOG:
            req_lvl = int(CROP_CATALOG[cid]["garden_level_req"])
            if garden_level < req_lvl:
                errors.append(
                    f"{cid} requires Garden Level {req_lvl} (current: {garden_level})"
                )
                placement_ok = False

        cells = _footprint_cells(row, col, size)
        label = f"{role}:{cid}@({row},{col})"
        for cell in cells:
            if cell not in unlocked_mask:
                locked_cells.add(cell)
                errors.append(f"{label} overlaps locked tile {cell}")
                placement_ok = False
            if cell in occupied:
                errors.append(f"{label} overlaps {occupied[cell]} at {cell}")
                placement_ok = False
            else:
                occupied[cell] = label

        if not is_target:
            crop_counts[cid] = crop_counts.get(cid, 0) + 1
        ground = str(info["ground"])
        soil_counts[ground] = soil_counts.get(ground, 0) + len(cells)

        placed.append(
            {
                "plant_idx": idx,
                "crop_id": cid,
                "row": row,
                "col": col,
                "size": size,
                "cells": set(cells),
                "info": info,
                "placement_ok": placement_ok,
            }
        )
    return placed


def _evaluate_target(
    target: dict[str, Any],
    placed_inputs: list[dict[str, Any]],
    errors: list[str],
    warnings: list[str],
) -> bool:
    cid = target["crop_id"]
    row, col, size = target["row"], target["col"], target["size"]
    info = target["info"]
    perim = _perimeter_cells(row, col, size)

    adjacent_inputs = [inp for inp in placed_inputs if inp["cells"] & perim]
    neighbor_counts: dict[str, int] = {}
    for inp in adjacent_inputs:
        ic = inp["crop_id"]
        neighbor_counts[ic] = neighbor_counts.get(ic, 0) + 1

    target_ok = True
    special = info.get("special")

    if special == "requires_zero_adjacent":
        if adjacent_inputs:
            errors.append(
                f"target {cid} at ({row}, {col}) requires 0 adjacent plants, found {len(adjacent_inputs)}"
            )
            target_ok = False
    elif special == "all_positive_crop_effects":
        present_buffs = {
            b for inp in adjacent_inputs for b in inp["info"].get("positive_buffs", ())
        }
        missing_families = [
            fam
            for fam, variants in _POSITIVE_BUFF_FAMILIES.items()
            if not (present_buffs & set(variants))
        ]
        if missing_families:
            errors.append(
                f"target {cid} at ({row}, {col}) missing positive crop buff families: {', '.join(missing_families)}"
            )
            target_ok = False
    elif special in ("explode_turtlellini_with_blastberry", "grow_the_jerryseed"):
        warnings.append(
            f"Non-passive special mutation '{cid}' ({info['name']}) at ({row}, {col}): "
            f"cannot spawn via passive crossbreeding ({special})"
        )

    for req_crop, req_count in info.get("requirements", ()):
        have = neighbor_counts.get(req_crop, 0)
        if have < req_count:
            errors.append(
                f"target {cid} at ({row}, {col}) needs {req_count}x {req_crop} adjacent (found {have})"
            )
            target_ok = False

    return target_ok


def validate_layout(
    unlocked_mask: set[tuple[int, int]],
    inputs: list[dict],
    targets: list[dict],
    *,
    garden_level: int | None = None,
) -> dict[str, Any]:
    """Validate placement bounds, unlocked mask, overlaps, Garden levels, and target rules."""
    errors: list[str] = []
    warnings: list[str] = []
    crop_counts: dict[str, int] = {}
    soil_counts: dict[str, int] = {}
    occupied: dict[tuple[int, int], str] = {}
    locked_cells: set[tuple[int, int]] = set()

    placed_inputs = _place_entries(
        inputs,
        is_target=False,
        unlocked_mask=unlocked_mask,
        occupied=occupied,
        garden_level=garden_level,
        errors=errors,
        crop_counts=crop_counts,
        soil_counts=soil_counts,
        locked_cells=locked_cells,
    )
    placed_targets = _place_entries(
        targets,
        is_target=True,
        unlocked_mask=unlocked_mask,
        occupied=occupied,
        garden_level=garden_level,
        errors=errors,
        crop_counts=crop_counts,
        soil_counts=soil_counts,
        locked_cells=locked_cells,
    )

    satisfied_targets: list[dict[str, Any]] = []
    for target in placed_targets:
        if _evaluate_target(target, placed_inputs, errors, warnings) and target["placement_ok"]:
            satisfied_targets.append(
                {
                    "crop_id": target["crop_id"],
                    "row": target["row"],
                    "col": target["col"],
                    "size": target["size"],
                    "special": target["info"].get("special"),
                    "non_passive": target["info"].get("special")
                    in ("explode_turtlellini_with_blastberry", "grow_the_jerryseed"),
                }
            )

    return {
        "valid": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
        "satisfied_targets": satisfied_targets,
        "crop_counts": crop_counts,
        "soil_counts": soil_counts,
        "locked_tile_violations": sorted(locked_cells),
    }


def audit_greenhouse_presets(
    presets: dict[str, str],
    unlocked_mask: set[tuple[int, int]],
    *,
    discovered: set[str] | None = None,
    analyzed: set[str] | None = None,
    garden_level: int | None = None,
) -> list[dict[str, Any]]:
    """Decode and audit Skyblocker greenhouse preset links against unlocked tiles & progress."""
    disc_norm = {str(x).strip().lower() for x in (discovered or ())}
    anal_norm = {str(x).strip().lower() for x in (analyzed or ())}
    results: list[dict[str, Any]] = []

    for name, link in (presets or {}).items():
        site, _ = extract_layout_code(link)
        if site == "skymutations":
            results.append(
                {
                    "name": name,
                    "link": link,
                    "site": "skymutations",
                    "status": "unsupported_format",
                    "valid": False,
                    "targets": [],
                    "already_discovered_targets": [],
                    "already_analyzed_targets": [],
                    "locked_tile_violations": [],
                    "errors": [],
                    "warnings": ["SkyMutations preset format detected (not decoded locally)."],
                }
            )
            continue

        try:
            decoded = decode_skyshards_layout(link)
        except ValueError as exc:
            results.append(
                {
                    "name": name,
                    "link": link,
                    "site": site,
                    "status": "decode_error",
                    "valid": False,
                    "targets": [],
                    "already_discovered_targets": [],
                    "already_analyzed_targets": [],
                    "locked_tile_violations": [],
                    "errors": [str(exc)],
                    "warnings": [],
                }
            )
            continue

        val = validate_layout(
            unlocked_mask,
            decoded["inputs"],
            decoded["targets"],
            garden_level=garden_level,
        )
        target_ids: list[str] = []
        seen_t: set[str] = set()
        for t in decoded["targets"]:
            tid = t["crop_id"]
            if tid not in seen_t:
                seen_t.add(tid)
                target_ids.append(tid)

        already_disc = [tid for tid in target_ids if tid in disc_norm]
        already_anal = [tid for tid in target_ids if tid in anal_norm]
        warnings = list(val["warnings"])
        if already_disc:
            warnings.append(f"Already discovered target(s): {', '.join(already_disc)}")
        if already_anal:
            warnings.append(f"Already analyzed target(s): {', '.join(already_anal)}")

        results.append(
            {
                "name": name,
                "link": link,
                "site": site,
                "status": "ok" if val["valid"] else "invalid",
                "valid": val["valid"],
                "targets": target_ids,
                "already_discovered_targets": already_disc,
                "already_analyzed_targets": already_anal,
                "locked_tile_violations": val["locked_tile_violations"],
                "errors": val["errors"],
                "warnings": warnings,
                "crop_counts": val["crop_counts"],
                "soil_counts": val["soil_counts"],
            }
        )

    return results


_VALID_GOALS: tuple[str, ...] = ("discover", "sb-xp", "profit", "target")
_IRONMAN_MODES: frozenset[str] = frozenset({"ironman", "stranded", "island", "bingo"})
_RARITY_RANK: dict[str, int] = {
    "common": 0,
    "uncommon": 1,
    "rare": 2,
    "epic": 3,
    "legendary": 4,
}
_NON_PASSIVE_GUIDANCE: dict[str, str] = {
    "shellfruit": (
        "Shellfruit is non-passive: plant and grow a Turtlellini to maturity, then explode it "
        "using a Blastberry (0 grid spawn slots placed)."
    ),
    "jerryflower": (
        "Jerryflower is non-passive: plant a Jerryseed directly on farmland in the Greenhouse "
        "(0 grid spawn slots placed)."
    ),
}
_GODSEED_BUFF_CROPS: dict[str, tuple[str, ...]] = {
    "harvest_boost": ("wheat", "nether_wart", "red_mushroom", "brown_mushroom"),
    "water_retain": ("melon", "cactus"),
    "xp_boost": ("carrot", "sugar_cane"),
    "immunity": ("potato", "cocoa_beans"),
    "bonus_drops": ("pumpkin", "moonflower", "sunflower"),
    "effect_spread": (
        "wild_rose",
        "witherbloom",
        "cindershade",
        "thornshade",
        "noctilume",
        "stoplight_petal",
        "thunderling",
        "zombud",
    ),
}
_MUTATION_NAME_TO_ID: dict[str, str] = {
    re.sub(r"[^a-z0-9]+", "_", info["name"].strip().lower()).strip("_"): mid
    for mid, info in MUTATION_CATALOG.items()
}


def _normalize_goal(goal: str) -> str:
    norm = str(goal or "").strip().lower().replace("_", "-")
    if norm not in _VALID_GOALS:
        raise ValueError(
            f"Unknown goal {goal!r}; expected one of {', '.join(_VALID_GOALS)}"
        )
    return norm


def _normalize_mutation_id(raw: object) -> str | None:
    if not isinstance(raw, str):
        return None
    cleaned = re.sub(r"[\s-]+", "_", raw.strip().lower()).strip("_")
    if cleaned in MUTATION_CATALOG:
        return cleaned
    alnum = re.sub(r"[^a-z0-9]+", "_", raw.strip().lower()).strip("_")
    if alnum in MUTATION_CATALOG:
        return alnum
    return _MUTATION_NAME_TO_ID.get(alnum)


def _normalize_mutation_set(raw: object) -> set[str]:
    out: set[str] = set()
    if not isinstance(raw, (list, tuple, set)):
        return out
    for entry in raw:
        mid = _normalize_mutation_id(entry)
        if mid is not None:
            out.add(mid)
    return out


def _extract_unit_price(prices: Any, item_id: str | None, *, side: str = "sell") -> float | None:
    if prices is None or not item_id:
        return None
    if side == "buy" and hasattr(prices, "buy_price"):
        val, _ = prices.buy_price(item_id)
        return float(val) if val is not None and val > 0 else None
    if side == "sell" and hasattr(prices, "sell_price"):
        val, _ = prices.sell_price(item_id)
        return float(val) if val is not None and val > 0 else None
    if isinstance(prices, dict):
        bazaar = prices.get("bazaar")
        if isinstance(bazaar, dict) and item_id in bazaar:
            entry = bazaar[item_id]
        else:
            entry = prices.get(item_id)
        if isinstance(entry, (int, float)) and not isinstance(entry, bool) and entry > 0:
            return float(entry)
        if isinstance(entry, dict):
            qs = entry.get("quick_status") if isinstance(entry.get("quick_status"), dict) else entry
            keys = ("buyPrice", "buy", "price") if side == "buy" else ("sellPrice", "sell", "buyPrice", "price")
            for k in keys:
                raw = qs.get(k)
                if isinstance(raw, (int, float)) and not isinstance(raw, bool) and raw > 0:
                    return float(raw)
    return None


def _extract_bz_quick_status(prices: Any, item_id: str | None) -> dict[str, Any] | None:
    if prices is None or not item_id:
        return None
    bazaar = getattr(prices, "bazaar", None)
    if bazaar is None and isinstance(prices, dict):
        bazaar = prices.get("bazaar")
    if isinstance(bazaar, dict):
        entry = bazaar.get(item_id)
        if isinstance(entry, dict):
            qs = entry.get("quick_status")
            if isinstance(qs, dict):
                return qs
    return None


def _square_completion_score(
    mask_with_cell: set[tuple[int, int]],
    cell: tuple[int, int],
    target_sizes: tuple[int, ...],
) -> tuple[int, int]:
    r0, c0 = cell
    completed = 0
    progress = 0
    for size in sorted(set(target_sizes), reverse=True):
        if size < 2:
            continue
        weight = size * size
        for tr in range(max(0, r0 - size + 1), min(GRID_SIZE - size + 1, r0 + 1)):
            for tc in range(max(0, c0 - size + 1), min(GRID_SIZE - size + 1, c0 + 1)):
                cells = _footprint_cells(tr, tc, size)
                have = sum(1 for pt in cells if pt in mask_with_cell)
                if have == weight:
                    completed += weight
                elif have >= weight - 2:
                    progress += have
    return completed, progress


def _pick_next_expand_cell(
    active_mask: set[tuple[int, int]],
    target_sizes: tuple[int, ...] = (3, 2),
) -> tuple[int, int] | None:
    frontier: set[tuple[int, int]] = set()
    for r, c in active_mask:
        for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            nr, nc = r + dr, c + dc
            if 0 <= nr < GRID_SIZE and 0 <= nc < GRID_SIZE and (nr, nc) not in active_mask:
                frontier.add((nr, nc))
    if not frontier:
        return None

    centroid_r = sum(r for r, _ in active_mask) / max(1, len(active_mask))
    centroid_c = sum(c for _, c in active_mask) / max(1, len(active_mask))

    best_cell: tuple[int, int] | None = None
    best_score: tuple[int, int, int, int, float, int, int] | None = None
    for cell in sorted(frontier):
        r, c = cell
        cardinals = sum(
            1 for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1)) if (r + dr, c + dc) in active_mask
        )
        neighbors8 = sum(
            1
            for dr in (-1, 0, 1)
            for dc in (-1, 0, 1)
            if (dr or dc) and (r + dr, c + dc) in active_mask
        )
        completed, progress = _square_completion_score(active_mask | {cell}, cell, target_sizes)
        dist = (r - centroid_r) ** 2 + (c - centroid_c) ** 2
        score = (completed, cardinals, progress, neighbors8, -dist, -r, -c)
        if best_score is None or score > best_score:
            best_score = score
            best_cell = cell
    return best_cell


def _select_expand_cells(
    unlocked_mask: set[tuple[int, int]],
    expand_count: int,
    *,
    target_sizes: tuple[int, ...] = (3, 2),
) -> list[tuple[int, int]]:
    if expand_count <= 0:
        return []
    sim_mask = set(unlocked_mask)
    chosen: list[tuple[int, int]] = []
    for _ in range(expand_count):
        nxt = _pick_next_expand_cell(sim_mask, target_sizes=target_sizes)
        if nxt is None:
            break
        sim_mask.add(nxt)
        chosen.append(nxt)
    return chosen


def _candidate_prereq_info(
    mid: str,
    garden_level: int,
    discovered: set[str],
    *,
    is_ironman: bool,
) -> dict[str, Any]:
    info = MUTATION_CATALOG[mid]
    locked_crops: list[tuple[str, int]] = []
    missing_parents: list[str] = []
    parent_mut_count = 0
    total_req_inputs = 0

    for req_id, req_cnt in info.get("requirements", ()):
        total_req_inputs += int(req_cnt)
        if req_id in CROP_CATALOG:
            req_lvl = int(CROP_CATALOG[req_id]["garden_level_req"])
            if garden_level < req_lvl:
                locked_crops.append((req_id, req_lvl))
        elif req_id in MUTATION_CATALOG:
            parent_mut_count += 1
            if req_id not in discovered:
                missing_parents.append(req_id)

    if info.get("special") == "all_positive_crop_effects":
        total_req_inputs = len(_POSITIVE_BUFF_FAMILIES)
        # Effect spread can be satisfied by wild_rose (Lv 12) or an effect_spread mutation.
        spread_ok = any(
            (cid in CROP_CATALOG and garden_level >= int(CROP_CATALOG[cid]["garden_level_req"]))
            or (cid in MUTATION_CATALOG and (not is_ironman or cid in discovered))
            for cid in _GODSEED_BUFF_CROPS["effect_spread"]
        )
        if not spread_ok:
            locked_crops.append(("wild_rose", 12))

    return {
        "locked_crops": locked_crops,
        "missing_parents": missing_parents,
        "parent_mut_count": parent_mut_count,
        "total_req_inputs": total_req_inputs,
    }


def _resolve_godseed_crop(
    family: str,
    garden_level: int,
    discovered: set[str],
    *,
    is_ironman: bool,
) -> str | None:
    for cid in _GODSEED_BUFF_CROPS[family]:
        if cid in CROP_CATALOG:
            if garden_level >= int(CROP_CATALOG[cid]["garden_level_req"]):
                return cid
        elif cid in MUTATION_CATALOG:
            if not is_ironman or cid in discovered:
                return cid
    return None


class _GreenhousePlacer:
    """Greedy + shared-parent 10x10 Greenhouse placement engine."""

    def __init__(
        self,
        active_mask: set[tuple[int, int]],
        garden_level: int,
        discovered: set[str],
        *,
        is_ironman: bool,
    ) -> None:
        self.active_mask = set(active_mask)
        self.garden_level = garden_level
        self.discovered = discovered
        self.is_ironman = is_ironman

        self.inputs: list[dict[str, Any]] = []
        self.input_cells: list[set[tuple[int, int]]] = []
        self.targets: list[dict[str, Any]] = []
        self.occupied: dict[tuple[int, int], str] = {}
        self.reserved_no_inputs: set[tuple[int, int]] = set()
        self.cell_degree: dict[tuple[int, int], int] = {
            (r, c): len(_perimeter_cells(r, c, 1) & self.active_mask)
            for r, c in self.active_mask
        }

    def _can_place_input(self, cells: list[tuple[int, int]]) -> bool:
        return all(
            c in self.active_mask and c not in self.occupied and c not in self.reserved_no_inputs
            for c in cells
        )

    def _commit_input(self, cid: str, row: int, col: int) -> None:
        size = int(_PLANT_CATALOG[cid]["size"])
        cells = _footprint_cells(row, col, size)
        self.inputs.append({"crop_id": cid, "row": row, "col": col})
        self.input_cells.append(set(cells))
        for cell in cells:
            self.occupied[cell] = f"input:{cid}"

    def _commit_target(self, mid: str, row: int, col: int) -> None:
        size = int(MUTATION_CATALOG[mid]["size"])
        cells = _footprint_cells(row, col, size)
        self.targets.append({"crop_id": mid, "row": row, "col": col})
        for cell in cells:
            self.occupied[cell] = f"target:{mid}"

    def _all_input_cells(self) -> set[tuple[int, int]]:
        out: set[tuple[int, int]] = set()
        for cset in self.input_cells:
            out.update(cset)
        return out

    def _place_lonelily(self) -> bool:
        in_cells = self._all_input_cells()
        best: tuple[tuple[int, int, int], tuple[int, int]] | None = None
        for r, c in sorted(self.active_mask):
            if (r, c) in self.occupied:
                continue
            perim = _perimeter_cells(r, c, 1)
            if perim & in_cells:
                continue
            score = (-self.cell_degree[(r, c)], -r, -c)
            if best is None or score > best[0]:
                best = (score, (r, c))
        if best is None:
            return False
        tr, tc = best[1]
        self._commit_target("lonelily", tr, tc)
        self.reserved_no_inputs.update(_perimeter_cells(tr, tc, 1) & self.active_mask)
        return True

    def _place_godseed(self) -> bool:
        best: tuple[tuple[int, int, int, int], tuple[int, int], list[tuple[str, tuple[int, int]]]] | None = None
        for tr in range(GRID_SIZE - 2):
            for tc in range(GRID_SIZE - 2):
                fp = _footprint_cells(tr, tc, 3)
                if any(c not in self.active_mask or c in self.occupied for c in fp):
                    continue
                perim = _perimeter_cells(tr, tc, 3) & self.active_mask
                present_buffs: set[str] = set()
                for idx, inp in enumerate(self.inputs):
                    if self.input_cells[idx] & perim:
                        present_buffs.update(_PLANT_CATALOG[inp["crop_id"]].get("positive_buffs", ()))

                missing_fams = [
                    fam
                    for fam, variants in _POSITIVE_BUFF_FAMILIES.items()
                    if not (present_buffs & set(variants))
                ]
                chosen_crops: list[str] = []
                possible = True
                for fam in missing_fams:
                    cid = _resolve_godseed_crop(
                        fam, self.garden_level, self.discovered, is_ironman=self.is_ironman
                    )
                    if cid is None:
                        possible = False
                        break
                    chosen_crops.append(cid)
                if not possible:
                    continue

                avail = sorted(
                    (c for c in perim if c not in self.occupied and c not in self.reserved_no_inputs),
                    key=lambda pt: (-self.cell_degree[pt], pt[0], pt[1]),
                )
                if len(avail) < len(chosen_crops):
                    continue
                placements = list(zip(chosen_crops, avail[: len(chosen_crops)]))
                reused = len(_POSITIVE_BUFF_FAMILIES) - len(chosen_crops)
                fp_deg = sum(self.cell_degree[c] for c in fp)
                score = (reused, -len(chosen_crops), -fp_deg, -tr * 10 - tc)
                if best is None or score > best[0]:
                    best = (score, (tr, tc), placements)

        if best is None:
            return False
        _, (tr, tc), placements = best
        for cid, (ir, ic) in placements:
            self._commit_input(cid, ir, ic)
        self._commit_target("godseed", tr, tc)
        return True

    def _plan_missing_inputs(
        self,
        missing: list[tuple[str, int]],
        fp_set: set[tuple[int, int]],
        perim: set[tuple[int, int]],
    ) -> list[tuple[str, int, int]] | None:
        if missing and not perim:
            return None
        multi_items: list[str] = []
        single_items: list[str] = []
        for req_cid, need in missing:
            sz = int(_PLANT_CATALOG[req_cid]["size"])
            if sz > 1:
                multi_items.extend([req_cid] * need)
            else:
                single_items.extend([req_cid] * need)

        planned: list[tuple[str, int, int]] = []
        temp_occupied: set[tuple[int, int]] = set(fp_set)

        for req_cid in multi_items:
            sz = int(_PLANT_CATALOG[req_cid]["size"])
            min_r = max(0, min(r for r, _ in perim) - sz + 1)
            max_r = min(GRID_SIZE - sz, max(r for r, _ in perim))
            min_c = max(0, min(c for _, c in perim) - sz + 1)
            max_c = min(GRID_SIZE - sz, max(c for _, c in perim))

            best_multi: tuple[tuple[int, int, int], list[tuple[int, int]], tuple[int, int]] | None = None
            for r in range(min_r, max_r + 1):
                for c in range(min_c, max_c + 1):
                    cells = _footprint_cells(r, c, sz)
                    cset = set(cells)
                    perim_overlap = len(cset & perim)
                    if perim_overlap == 0:
                        continue
                    if cset & temp_occupied:
                        continue
                    if not self._can_place_input(cells):
                        continue
                    score = (perim_overlap, r, c)
                    if best_multi is None or score < best_multi[0]:
                        best_multi = (score, cells, (r, c))
            if best_multi is None:
                return None
            _, cells, (mr, mc) = best_multi
            planned.append((req_cid, mr, mc))
            temp_occupied.update(cells)

        avail_1x1 = sorted(
            (
                c
                for c in perim
                if c not in self.occupied
                and c not in self.reserved_no_inputs
                and c not in temp_occupied
            ),
            key=lambda pt: (
                -sum(
                    1
                    for nb in _perimeter_cells(pt[0], pt[1], 1)
                    if nb in self.active_mask and nb not in self.occupied and nb not in temp_occupied
                ),
                -self.cell_degree[pt],
                pt[0],
                pt[1],
            ),
        )
        if len(avail_1x1) < len(single_items):
            return None
        for req_cid, (ir, ic) in zip(single_items, avail_1x1):
            planned.append((req_cid, ir, ic))
        return planned

    def place_target(self, mid: str) -> bool:
        info = MUTATION_CATALOG[mid]
        special = info.get("special")
        if special == "requires_zero_adjacent":
            return self._place_lonelily()
        if special == "all_positive_crop_effects":
            return self._place_godseed()
        if special in ("explode_turtlellini_with_blastberry", "grow_the_jerryseed"):
            return False

        size = int(info["size"])
        reqs = info.get("requirements", ())
        for req_cid, _ in reqs:
            if req_cid in CROP_CATALOG:
                if self.garden_level < int(CROP_CATALOG[req_cid]["garden_level_req"]):
                    return False

        total_req = sum(int(cnt) for _, cnt in reqs)
        best: tuple[tuple[int, int, int, int, int], tuple[int, int], list[tuple[str, int, int]]] | None = None

        for tr in range(GRID_SIZE - size + 1):
            for tc in range(GRID_SIZE - size + 1):
                fp = _footprint_cells(tr, tc, size)
                if any(c not in self.active_mask or c in self.occupied for c in fp):
                    continue
                fp_set = set(fp)
                perim = _perimeter_cells(tr, tc, size) & self.active_mask

                have: dict[str, int] = {}
                for idx, inp in enumerate(self.inputs):
                    if self.input_cells[idx] & perim:
                        ic = inp["crop_id"]
                        have[ic] = have.get(ic, 0) + 1

                missing: list[tuple[str, int]] = []
                for req_cid, req_cnt in reqs:
                    need = int(req_cnt) - have.get(req_cid, 0)
                    if need > 0:
                        missing.append((req_cid, need))

                planned = self._plan_missing_inputs(missing, fp_set, perim)
                if planned is None:
                    continue

                new_cnt = len(planned)
                reused_cnt = total_req - new_cnt
                fp_deg = sum(self.cell_degree[c] for c in fp)
                in_deg = sum(self.cell_degree[(ir, ic)] for _, ir, ic in planned)
                score = (reused_cnt, -new_cnt, -fp_deg, in_deg, -tr * 10 - tc)
                if best is None or score > best[0]:
                    best = (score, (tr, tc), planned)

        if best is None:
            return False
        _, (tr, tc), planned = best
        for cid, ir, ic in planned:
            self._commit_input(cid, ir, ic)
        self._commit_target(mid, tr, tc)
        return True


def _find_min_expand_for_target(
    mid: str,
    unlocked_mask: set[tuple[int, int]],
    garden_level: int,
    *,
    is_ironman: bool,
    discovered: set[str],
    max_steps: int = 40,
) -> int | None:
    size = int(MUTATION_CATALOG[mid]["size"])
    sim_mask = set(unlocked_mask)
    limit = min(max_steps, TOTAL_CELLS - len(sim_mask))
    for step in range(1, limit + 1):
        nxt = _pick_next_expand_cell(sim_mask, target_sizes=(size,))
        if nxt is None:
            break
        sim_mask.add(nxt)
        placer = _GreenhousePlacer(sim_mask, garden_level, discovered, is_ironman=is_ironman)
        if placer.place_target(mid):
            return step
    return None


def _score_profit_candidates(
    candidates: list[str],
    *,
    prices: Any,
    volume_map: dict[str, dict[str, Any]] | None,
    allow_volume_network: bool,
    refresh_volume: bool,
    volume_cache_path: Path | str | None,
    notes: list[str],
) -> tuple[Any, dict[str, dict[str, Any]]]:
    import sb_prices
    import sb_volume

    eff_prices = prices
    if eff_prices is None and allow_volume_network:
        try:
            eff_prices = sb_prices.load_market_prices()
        except Exception:
            eff_prices = None

    if eff_prices is None:
        notes.append(
            "Bazaar price snapshot unavailable; profit ranking fell back to spawn-weight order."
        )

    vol_items: list[tuple[str, bool, dict | None, int | None]] = []
    seen_bz: set[str] = set()
    for mid in candidates:
        bz_id = MUTATION_CATALOG[mid].get("bz_id")
        if bz_id and bz_id not in seen_bz:
            seen_bz.add(bz_id)
            vol_items.append((bz_id, True, _extract_bz_quick_status(eff_prices, bz_id), None))

    resolved_vol: dict[str, dict[str, Any]] = {}
    if vol_items:
        cache_p = Path(volume_cache_path) if volume_cache_path is not None else None
        resolved_vol = sb_volume.resolve_items_volume_map(
            vol_items,
            volume_map=volume_map,
            allow_network=allow_volume_network,
            refresh=refresh_volume,
            cache_path=cache_p,
        )

    metrics: dict[str, dict[str, Any]] = {}
    skipped_illiquid: list[str] = []
    for mid in candidates:
        mut = MUTATION_CATALOG[mid]
        bz_id = mut.get("bz_id")
        mut_price = _extract_unit_price(eff_prices, bz_id, side="sell") or 0.0
        drops_val = 0.0
        for d_cid, qty in (mut.get("drops") or {}).items():
            d_bz = (CROP_CATALOG.get(d_cid) or {}).get("bz_id")
            d_price = _extract_unit_price(eff_prices, d_bz, side="sell") or 0.0
            drops_val += float(qty) * d_price

        unit_val = mut_price + drops_val
        weight_factor = float(mut.get("spawn_weight") or 0.0) / 30.0
        expected_val = round(unit_val * weight_factor, 2)

        vol_info = resolved_vol.get(bz_id or "") or {}
        demand_tier = str(vol_info.get("demand_tier") or "UNKNOWN")
        hard_to_sell = bool(vol_info.get("hard_to_sell", False))
        vol_summary = str(vol_info.get("summary") or "N/A [NO-VOL-DATA]")
        is_illiquid = demand_tier == "ILLIQUID" or hard_to_sell
        if is_illiquid and expected_val > 0:
            skipped_illiquid.append(f"{mut['name']} ({demand_tier})")

        metrics[mid] = {
            "unit_value": round(unit_val, 2),
            "expected_value": expected_val,
            "demand_tier": demand_tier,
            "hard_to_sell": hard_to_sell,
            "volume_summary": vol_summary,
            "is_illiquid": is_illiquid,
        }

    if skipped_illiquid:
        notes.append(
            "Deprioritized low-liquidity/hard-to-sell Bazaar traps: "
            + ", ".join(skipped_illiquid[:5])
        )
    return eff_prices, metrics


def compute_greenhouse_layout(
    profile: dict[str, Any],
    *,
    goal: str = "discover",
    targets: list[str] | None = None,
    expand: int = 0,
    prices: Any = None,
    volume_map: dict[str, dict[str, Any]] | None = None,
    allow_volume_network: bool = False,
    refresh_volume: bool = False,
    volume_cache_path: Path | str | None = None,
    mc_dir: Path | str | None = None,
    preset_name: str | None = None,
    audit_presets: bool = False,
) -> dict[str, Any]:
    """Compute a goal-driven, parent-sharing 10x10 Greenhouse layout plan."""
    norm_goal = _normalize_goal(goal)
    if isinstance(expand, bool) or not isinstance(expand, int) or expand < 0:
        raise ValueError(f"expand must be a non-negative integer, got {expand!r}")

    prof = profile if isinstance(profile, dict) else {}
    garden = prof.get("garden") if isinstance(prof.get("garden"), dict) else {}
    garden_level = int(garden.get("level") or 0)
    mode = str(prof.get("mode") or "normal").strip().lower()
    is_ironman = mode in _IRONMAN_MODES

    slots_raw = garden.get("greenhouse_slots")
    if slots_raw is None and isinstance(garden.get("greenhouse"), dict):
        slots_raw = garden["greenhouse"].get("greenhouse_slots")
    unlocked_mask = build_unlocked_mask(slots_raw, include_default=True)
    discovered = _normalize_mutation_set(garden.get("discovered_greenhouse_crops"))
    analyzed = _normalize_mutation_set(garden.get("analyzed_greenhouse_crops"))

    warnings: list[str] = []
    notes: list[str] = []

    if garden_level < 7:
        warnings.append(
            f"Greenhouse unlocks at Garden Level 7 (current: Lv {garden_level}); showing starter 12-tile preview."
        )

    effective_goal = norm_goal
    if norm_goal == "profit" and is_ironman:
        effective_goal = "discover"
        warnings.append(
            f"Ironman/Stranded/Bingo mode ('{mode}') cannot sell mutations on Bazaar; switching goal from 'profit' to 'discover'."
        )

    requested_targets: list[str] = []
    if norm_goal == "target":
        if not targets:
            raise ValueError("goal='target' requires at least one target mutation")
        seen_req: set[str] = set()
        for raw_t in targets:
            mid = _normalize_mutation_id(raw_t)
            if mid is None:
                raise ValueError(f"Unknown target mutation: {raw_t!r}")
            if mid not in seen_req:
                seen_req.add(mid)
                requested_targets.append(mid)

    locked_count = TOTAL_CELLS - len(unlocked_mask)
    expand_target_count = min(expand, locked_count)
    target_sizes = (
        tuple(int(MUTATION_CATALOG[m]["size"]) for m in requested_targets)
        if requested_targets
        else (3, 2)
    )
    expand_cells = _select_expand_cells(
        unlocked_mask, expand_target_count, target_sizes=target_sizes
    )
    active_mask = set(unlocked_mask) | set(expand_cells)

    eff_prices = prices if not is_ironman else None
    ethereal_unit_price = _extract_unit_price(eff_prices, "ETHEREAL_VINE", side="buy")
    if len(expand_cells) == 0:
        expand_cost_coins: float | None = 0.0
    elif ethereal_unit_price is not None:
        expand_cost_coins = round(len(expand_cells) * ethereal_unit_price, 2)
    else:
        expand_cost_coins = None

    if expand_cells:
        notes.append(
            f"Expansion preview adds {len(expand_cells)} adjacent cell(s) (baseline estimate: 1 Ethereal Vine per slot; actual slot unlock costs use Ethereal Vines / Brass depending on tier)."
        )

    prereqs: dict[str, dict[str, Any]] = {
        mid: _candidate_prereq_info(mid, garden_level, discovered, is_ironman=is_ironman)
        for mid in MUTATION_IDS
    }

    profit_metrics: dict[str, dict[str, Any]] = {}
    placer = _GreenhousePlacer(active_mask, garden_level, discovered, is_ironman=is_ironman)

    if effective_goal == "target":
        placeable_targets: list[str] = []
        for mid in requested_targets:
            mut = MUTATION_CATALOG[mid]
            if mid in _NON_PASSIVE_GUIDANCE:
                notes.append(_NON_PASSIVE_GUIDANCE[mid])
                continue
            pre = prereqs[mid]
            if pre["locked_crops"]:
                reqs_txt = ", ".join(f"{c} (Garden Lv {lvl})" for c, lvl in pre["locked_crops"])
                warnings.append(
                    f"Cannot place '{mut['name']}': requires {reqs_txt} (current: Lv {garden_level})."
                )
                continue
            if pre["missing_parents"]:
                p_names = ", ".join(MUTATION_CATALOG[p]["name"] for p in pre["missing_parents"])
                if is_ironman:
                    warnings.append(
                        f"Target '{mut['name']}' [NEEDS PARENT: {p_names}] (Ironman: discover parent mutation first)."
                    )
                else:
                    notes.append(f"Target '{mut['name']}' [NEEDS PARENT: {p_names}].")
            placeable_targets.append(mid)

        placed_once: set[str] = set()
        for mid in placeable_targets:
            if placer.place_target(mid):
                placed_once.add(mid)
            else:
                mut = MUTATION_CATALOG[mid]
                min_exp = _find_min_expand_for_target(
                    mid,
                    unlocked_mask,
                    garden_level,
                    is_ironman=is_ironman,
                    discovered=discovered,
                )
                exp_hint = (
                    f" Recommend --expand {min_exp}."
                    if min_exp is not None
                    else " Unlock more Greenhouse slots with --expand."
                )
                warnings.append(
                    f"Target '{mut['name']}' ({mut['size']}x{mut['size']}) does not fit in "
                    f"{len(active_mask)}/{TOTAL_CELLS} tiles with required adjacent inputs.{exp_hint}"
                )

        # Pack additional spawn slots for placeable requested targets.
        pack_list = [m for m in placeable_targets if m in placed_once]
        progressed = True
        while progressed and pack_list:
            progressed = False
            for mid in pack_list:
                if placer.place_target(mid):
                    progressed = True
    else:
        candidates: list[str] = []
        for mid in MUTATION_IDS:
            mut = MUTATION_CATALOG[mid]
            if mut.get("special") in (
                "explode_turtlellini_with_blastberry",
                "grow_the_jerryseed",
            ):
                continue
            pre = prereqs[mid]
            if pre["locked_crops"]:
                continue
            if is_ironman and pre["missing_parents"]:
                continue
            if effective_goal == "discover" and mid in discovered:
                continue
            if effective_goal == "sb-xp" and mid in analyzed:
                continue
            candidates.append(mid)

        if effective_goal == "profit":
            eff_prices, profit_metrics = _score_profit_candidates(
                candidates,
                prices=eff_prices,
                volume_map=volume_map,
                allow_volume_network=allow_volume_network,
                refresh_volume=refresh_volume,
                volume_cache_path=volume_cache_path,
                notes=notes,
            )
            ethereal_unit_price = ethereal_unit_price or _extract_unit_price(
                eff_prices, "ETHEREAL_VINE", side="buy"
            )
            if expand_cells and expand_cost_coins is None and ethereal_unit_price is not None:
                expand_cost_coins = round(len(expand_cells) * ethereal_unit_price, 2)

            candidates.sort(
                key=lambda m: (
                    1 if profit_metrics[m]["is_illiquid"] else 0,
                    -profit_metrics[m]["expected_value"],
                    1 if prereqs[m]["missing_parents"] else 0,
                    -float(MUTATION_CATALOG[m].get("spawn_weight") or 0.0),
                    int(MUTATION_CATALOG[m]["size"]),
                    m,
                )
            )
            # Pack highest-profit liquid mutations greedily.
            for mid in candidates:
                while placer.place_target(mid):
                    pass
        else:
            def _disc_or_xp_key(m: str) -> tuple[Any, ...]:
                pre = prereqs[m]
                mut = MUTATION_CATALOG[m]
                unanalyzed_discovered_boost = (
                    0 if (effective_goal == "sb-xp" and m in discovered and m not in analyzed) else 1
                )
                return (
                    unanalyzed_discovered_boost,
                    len(pre["missing_parents"]),
                    pre["parent_mut_count"],
                    _RARITY_RANK.get(str(mut["rarity"]), 9),
                    -float(mut.get("spawn_weight") or 0.0),
                    pre["total_req_inputs"],
                    int(mut["size"]),
                    m,
                )

            candidates.sort(key=_disc_or_xp_key)
            # Phase 1: Diversity pass (place 1 spawn slot per top candidate that fits).
            placed_distinct: list[str] = []
            for mid in candidates:
                if placer.place_target(mid):
                    placed_distinct.append(mid)

            # Phase 2: Fill remaining capacity with additional slots for placed targets first,
            # then any remaining candidates.
            fill_order = placed_distinct + [m for m in candidates if m not in placed_distinct]
            progressed = True
            while progressed and fill_order:
                progressed = False
                for mid in fill_order:
                    if placer.place_target(mid):
                        progressed = True

    placer.inputs.sort(key=lambda x: (x["row"], x["col"]))
    placer.targets.sort(key=lambda x: (x["row"], x["col"]))

    ground_tiles: list[dict[str, Any]] = []
    validation = validate_layout(
        active_mask,
        placer.inputs,
        placer.targets,
        garden_level=garden_level,
    )

    if placer.inputs or placer.targets:
        skyshards_code = encode_skyshards_layout(placer.inputs, placer.targets, ground_tiles)
        skyshards_url = skyshards_designer_url(skyshards_code)
    else:
        skyshards_code = ""
        skyshards_url = ""

    target_counts: dict[str, int] = {}
    for t in placer.targets:
        tid = t["crop_id"]
        target_counts[tid] = target_counts.get(tid, 0) + 1

    target_summary: list[dict[str, Any]] = []
    for tid, cnt in target_counts.items():
        mut = MUTATION_CATALOG[tid]
        pre = prereqs[tid]
        row: dict[str, Any] = {
            "crop_id": tid,
            "name": mut["name"],
            "rarity": mut["rarity"],
            "size": mut["size"],
            "ground": mut["ground"],
            "slots": cnt,
            "discovered": tid in discovered,
            "analyzed": tid in analyzed,
            "needs_parents": list(pre["missing_parents"]),
        }
        if tid in profit_metrics:
            row.update(profit_metrics[tid])
        if pre["missing_parents"] and effective_goal != "target":
            p_names = ", ".join(MUTATION_CATALOG[p]["name"] for p in pre["missing_parents"])
            notes.append(f"{mut['name']} [NEEDS PARENT: {p_names}]")
        target_summary.append(row)

    preset_audits: list[dict[str, Any]] = []
    if audit_presets or preset_name is not None:
        import mc_local

        raw_presets = mc_local.read_skyblocker_greenhouse_presets(mc_dir)
        filtered_presets = raw_presets
        if preset_name is not None:
            if preset_name in raw_presets:
                filtered_presets = {preset_name: raw_presets[preset_name]}
            else:
                ci_match = {
                    k: v for k, v in raw_presets.items() if k.lower() == preset_name.lower()
                }
                if ci_match:
                    filtered_presets = ci_match
                else:
                    filtered_presets = {}
                    warnings.append(
                        f"Preset '{preset_name}' not found in Skyblocker greenhouse_presets.json."
                    )
        preset_audits = audit_greenhouse_presets(
            filtered_presets,
            unlocked_mask,
            discovered=discovered,
            analyzed=analyzed,
            garden_level=garden_level,
        )

    return {
        "goal": norm_goal,
        "effective_goal": effective_goal,
        "mode": mode,
        "garden_level": garden_level,
        "unlocked_count": len(unlocked_mask),
        "max_slots": TOTAL_CELLS,
        "expand_count": len(expand_cells),
        "unlocked_cells": sorted(unlocked_mask),
        "expand_cells": sorted(expand_cells),
        "expand_cost_coins": expand_cost_coins,
        "ethereal_vine_unit_price": ethereal_unit_price,
        "inputs": placer.inputs,
        "targets": placer.targets,
        "ground_tiles": ground_tiles,
        "skyshards_code": skyshards_code,
        "skyshards_url": skyshards_url,
        "paste_command": "/skyblocker garden greenhouse paste",
        "validation": validation,
        "shopping_list": dict(sorted(validation["crop_counts"].items())),
        "soil_checklist": dict(sorted(validation["soil_counts"].items())),
        "target_summary": target_summary,
        "notes": notes,
        "warnings": warnings,
        "preset_audits": preset_audits,
    }


def _fmt_coins_short(val: float | None) -> str:
    if val is None:
        return "N/A"
    if val >= 1_000_000_000:
        return f"{val / 1_000_000_000:.2f}B"
    if val >= 1_000_000:
        return f"{val / 1_000_000:.2f}M"
    if val >= 1_000:
        return f"{val / 1_000:.1f}k"
    return f"{val:.0f}"


def format_greenhouse_layout(res: dict[str, Any]) -> str:
    """Render a compact, scannable 10x10 Greenhouse layout report with Skyblocker paste info."""
    goal = res.get("goal", "discover")
    eff_goal = res.get("effective_goal", goal)
    goal_label = eff_goal if eff_goal == goal else f"{eff_goal} (from {goal})"
    expand_cnt = int(res.get("expand_count") or 0)
    expand_str = f" (+{expand_cnt} expand)" if expand_cnt > 0 else ""

    lines: list[str] = [
        f"=== Greenhouse 10x10 Layout ({goal_label} | {res.get('mode', 'normal')} | "
        f"Garden Lv {res.get('garden_level', 0)} | Unlocked {res.get('unlocked_count', 12)}/"
        f"{res.get('max_slots', TOTAL_CELLS)}{expand_str}) ==="
    ]

    unlocked_set = {tuple(c) for c in (res.get("unlocked_cells") or ())}
    expand_set = {tuple(c) for c in (res.get("expand_cells") or ())}
    grid = [["#" for _ in range(GRID_SIZE)] for _ in range(GRID_SIZE)]
    for r, c in unlocked_set:
        grid[r][c] = "."
    for r, c in expand_set:
        grid[r][c] = "+"

    legend_targets: dict[str, str] = {}
    legend_inputs: dict[str, str] = {}
    t_chars = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    i_chars = "abcdefghijklmnopqrstuvwxyz"

    for t in res.get("targets") or ():
        tid = t["crop_id"]
        if tid not in legend_targets:
            sym = t_chars[len(legend_targets) % len(t_chars)]
            legend_targets[tid] = sym
        sym = legend_targets[tid]
        sz = int(MUTATION_CATALOG[tid]["size"])
        for dr in range(sz):
            for dc in range(sz):
                grid[t["row"] + dr][t["col"] + dc] = sym

    for inp in res.get("inputs") or ():
        cid = inp["crop_id"]
        if cid not in legend_inputs:
            sym = i_chars[len(legend_inputs) % len(i_chars)]
            legend_inputs[cid] = sym
        sym = legend_inputs[cid]
        sz = int(_PLANT_CATALOG[cid]["size"])
        for dr in range(sz):
            for dc in range(sz):
                grid[inp["row"] + dr][inp["col"] + dc] = sym

    lines.append("")
    lines.append("Grid (row=z 0..9, col=x 0..9):")
    lines.append("    " + " ".join(str(c) for c in range(GRID_SIZE)))
    for r in range(GRID_SIZE):
        lines.append(f"  {r} " + " ".join(grid[r]))

    legend_parts = [".=empty", "+=expand", "#=locked"]
    for tid, sym in legend_targets.items():
        legend_parts.append(f"{sym}={MUTATION_CATALOG[tid]['name']}")
    for cid, sym in legend_inputs.items():
        legend_parts.append(f"{sym}={_PLANT_CATALOG[cid]['name']}")
    lines.append("Legend: " + ", ".join(legend_parts))

    target_summary = res.get("target_summary") or []
    lines.append("")
    lines.append("Target Mutations:")
    if not target_summary:
        lines.append("  (none placed)")
    else:
        for item in target_summary:
            extra: list[str] = [f"{item['size']}x{item['size']}", item["ground"], item["rarity"]]
            if item.get("needs_parents"):
                p_names = ", ".join(MUTATION_CATALOG[p]["name"] for p in item["needs_parents"])
                extra.append(f"NEEDS PARENT: {p_names}")
            if "demand_tier" in item:
                extra.append(f"Vol: {item.get('volume_summary', item['demand_tier'])}")
            lines.append(f"  - {item['slots']}x {item['name']} ({' | '.join(extra)})")

    shopping = res.get("shopping_list") or {}
    soil = res.get("soil_checklist") or {}
    lines.append("")
    lines.append("Shopping Checklist:")
    if not shopping:
        lines.append("  (none)")
    else:
        lines.append(
            "  "
            + ", ".join(
                f"{cnt}x {_PLANT_CATALOG[cid]['name']}" for cid, cnt in shopping.items()
            )
        )

    lines.append("Soil Checklist:")
    if not soil:
        lines.append("  (none)")
    else:
        lines.append("  " + ", ".join(f"{cnt}x {g}" for g, cnt in soil.items()))

    if expand_cnt > 0:
        unit_p = res.get("ethereal_vine_unit_price")
        tot_p = res.get("expand_cost_coins")
        coords = ", ".join(f"({r},{c})" for r, c in (res.get("expand_cells") or ()))
        lines.append("")
        lines.append(
            f"Expansion Preview (+{expand_cnt} slots): {coords} | "
            f"Ethereal Vine: {_fmt_coins_short(unit_p)}/ea | Est: {_fmt_coins_short(tot_p)} coins"
        )

    if res.get("warnings"):
        lines.append("")
        lines.append("Warnings:")
        for w in res["warnings"]:
            lines.append(f"  ! {w}")

    if res.get("notes"):
        lines.append("")
        lines.append("Notes:")
        for n in res["notes"]:
            lines.append(f"  * {n}")

    if res.get("preset_audits"):
        lines.append("")
        lines.append("Skyblocker Preset Audits:")
        for pa in res["preset_audits"]:
            lines.append(
                f"  - {pa['name']}: {pa['status']} (targets={','.join(pa.get('targets') or []) or 'none'})"
            )

    lines.append("")
    lines.append("Skyblocker 1-Click Paste:")
    if res.get("skyshards_url"):
        lines.append(f"  URL: {res['skyshards_url']}")
    else:
        lines.append("  URL: (no layout encoded)")
    lines.append(f"  Copy URL to clipboard -> run: {res.get('paste_command', '/skyblocker garden greenhouse paste')}")
    lines.append("  Tip: /skyblocker garden greenhouse rotate left|right")

    return "\n".join(lines)
