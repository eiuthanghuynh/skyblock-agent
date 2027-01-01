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
import re
import sys
import urllib.parse
import zlib
from typing import Any

if sys.stdout is not None and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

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

    site = "unknown"
    if "skyshards.com" in raw.lower():
        site = "skyshards"
    elif "skymutations.eu" in raw.lower():
        site = "skymutations"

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

    for idx, entry in enumerate(entries):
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

        if garden_level is not None and cid in CROP_CATALOG:
            req_lvl = int(CROP_CATALOG[cid]["garden_level_req"])
            if garden_level < req_lvl:
                errors.append(
                    f"{cid} requires Garden Level {req_lvl} (current: {garden_level})"
                )

        cells = _footprint_cells(row, col, size)
        label = f"{role}:{cid}@({row},{col})"
        placement_ok = True
        if garden_level is not None and cid in CROP_CATALOG:
            if garden_level < int(CROP_CATALOG[cid]["garden_level_req"]):
                placement_ok = False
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
