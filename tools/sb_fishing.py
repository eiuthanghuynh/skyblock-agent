#!/usr/bin/env python3
"""Fishing (0.28): 18 Crimson Isle Trophy Fish, 12 Lotus Atoll Trophy Frogs, 0.28 Pity, and Outpost."""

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

_MC_COLOR_RE = re.compile(r"§[0-9a-fk-orA-FK-OR]")

TROPHY_TIERS: tuple[str, ...] = ("bronze", "silver", "gold", "diamond")
TIER_RANKS: dict[str, int] = {tier: idx for idx, tier in enumerate(TROPHY_TIERS, start=1)}

CI_FISH_COUNT = 18
LOTUS_FROG_COUNT = 12

# 0.28 Lotus Atoll Trophy Frog Pity Buff: Diamond base chance doubled (1/500 -> 1/250);
# Diamond pity halved to 300 (11 frogs) / 600 (Common Frog); Gold pity stays 50 / 100.
FROG_DIAMOND_BASE_BEFORE = "1/500"
FROG_DIAMOND_BASE_028 = "1/250"
FROG_DIAMOND_PITY_DEFAULT = 300
FROG_DIAMOND_PITY_COMMON = 600
FROG_GOLD_PITY_DEFAULT = 50
FROG_GOLD_PITY_COMMON = 100

SEVEN_SEAS_SPEED_CAPS_028: dict[str, int] = {
    "The Shallows": 200,
    "The Foam": 250,
    "The Great Blue": 300,
}

GOLDEN_PEARLS_028: tuple[str, ...] = (
    "Pearl of the Swamp",
    "Pearl of the Lotus",
)

OUTPOST_028: dict[str, Any] = {
    "location": "Fishing Outpost",
    "chapters": 3,
    "fishing_req": 5,
    "npc": "Fisherman Gerald",
    "quest_item": "Rusty Ship Engine",
    "navigator_item": "Ship Navigator",
    "api_exposed": False,
}

ANGLER_MARVIN_028: dict[str, Any] = {
    "location": "Hub",
    "sea_creatures": 6,
    "rewards": ["Dolphin Pet", "Charms"],
    "api_exposed": False,
}

API_BLIND_DISCLAIMER = (
    "Hypixel API blind spots: per-frog catch and pity counts are NOT exposed in Hypixel API v2 "
    "(only completed_tasks tier unlocks and total items_fished.trophy_frog are visible; "
    "optional read-only local config/skyblockapi/trophy_fish.json tracks catches made while the mod is active). "
    "Fishing Outpost (3 chapters, Fisherman Gerald -> Rusty Ship Engine, Ship Navigator) and "
    "Angler Marvin Hub Challenge (6 sea creatures) are also NOT exposed in Hypixel API v2."
)

_CI_TROPHY_FISH_028: tuple[dict[str, Any], ...] = (
    {
        "id": "sulphur_skitter",
        "name": "Sulphur Skitter",
        "rate": 30,
        "fillet": [40, 60, 80, 120],
        "condition": "Stand within 4 blocks of a Sulphur block.",
        "cluster_id": "ci_sulphur_area",
    },
    {
        "id": "obfuscated_fish_1",
        "name": "Obfuscated-1",
        "rate": 25,
        "fillet": [16, 24, 32, 48],
        "condition": "Corrupted Bait or killing corrupted Sea Creatures.",
        "cluster_id": "ci_obfuscated_chain",
    },
    {
        "id": "obfuscated_fish_2",
        "name": "Obfuscated-2",
        "rate": 20,
        "fillet": [40, 60, 80, 120],
        "condition": "Use Obfuscated-1 as bait.",
        "cluster_id": "ci_obfuscated_chain",
    },
    {
        "id": "obfuscated_fish_3",
        "name": "Obfuscated-3",
        "rate": 10,
        "fillet": [400, 700, 1000, 1300],
        "condition": "Use Obfuscated-2 as bait.",
        "cluster_id": "ci_obfuscated_chain",
    },
    {
        "id": "gusher",
        "name": "Gusher",
        "rate": 20,
        "fillet": [32, 48, 64, 96],
        "condition": "Blazing Volcano 7-16 minutes after a volcano eruption.",
        "cluster_id": "ci_blazing_volcano",
    },
    {
        "id": "blobfish",
        "name": "Blobfish",
        "rate": 25,
        "fillet": [4, 8, 12, 16],
        "condition": "Caught everywhere in Crimson Isle lava.",
        "cluster_id": "ci_everywhere_passive",
    },
    {
        "id": "steaming_hot_flounder",
        "name": "Steaming-Hot Flounder",
        "rate": 20,
        "fillet": [20, 28, 40, 60],
        "condition": "Bobber within 2 blocks of a geyser in Blazing Volcano.",
        "cluster_id": "ci_blazing_volcano",
    },
    {
        "id": "slugfish",
        "name": "Slugfish",
        "rate": 15,
        "fillet": [40, 60, 80, 120],
        "condition": "Bobber active for at least 20 seconds before reeling in.",
        "cluster_id": "ci_everywhere_passive",
    },
    {
        "id": "flyfish",
        "name": "Flyfish",
        "rate": 8,
        "fillet": [32, 48, 64, 96],
        "condition": "Fish from >= 8 blocks above lava in Blazing Volcano.",
        "cluster_id": "ci_blazing_volcano",
    },
    {
        "id": "lava_horse",
        "name": "Lavahorse",
        "rate": 4,
        "fillet": [12, 16, 20, 40],
        "condition": "Caught everywhere in Crimson Isle lava.",
        "cluster_id": "ci_everywhere_passive",
    },
    {
        "id": "mana_ray",
        "name": "Mana Ray",
        "rate": None,
        "fillet": [40, 60, 80, 120],
        "condition": "Have >= 1,200 Mana (catch chance = Mana / 1000).",
        "cluster_id": "ci_everywhere_passive",
    },
    {
        "id": "volcanic_stonefish",
        "name": "Volcanic Stonefish",
        "rate": 3,
        "fillet": [20, 28, 40, 60],
        "condition": "Caught anywhere in Blazing Volcano.",
        "cluster_id": "ci_blazing_volcano",
    },
    {
        "id": "vanille",
        "name": "Vanille",
        "rate": 8,
        "fillet": [80, 120, 160, 240],
        "condition": "Use an unenchanted Starter Lava Rod.",
        "cluster_id": "ci_starter_lava_rod",
    },
    {
        "id": "skeleton_fish",
        "name": "Skeleton Fish",
        "rate": 2,
        "fillet": [32, 48, 64, 96],
        "condition": "Caught in Burning Desert or Dragontail.",
        "cluster_id": "ci_burning_desert_dragontail",
    },
    {
        "id": "moldfin",
        "name": "Moldfin",
        "rate": 2,
        "fillet": [32, 48, 64, 96],
        "condition": "Caught in Mystic Marsh.",
        "cluster_id": "ci_mystic_marsh",
    },
    {
        "id": "soul_fish",
        "name": "Soul Fish",
        "rate": 2,
        "fillet": [32, 48, 64, 96],
        "condition": "Caught in Stronghold.",
        "cluster_id": "ci_stronghold",
    },
    {
        "id": "karate_fish",
        "name": "Karate Fish",
        "rate": 2,
        "fillet": [40, 60, 80, 120],
        "condition": "Caught in Dojo.",
        "cluster_id": "ci_dojo",
    },
    {
        "id": "golden_fish",
        "name": "Golden Fish",
        "rate": None,
        "fillet": [400, 700, 1000, 1300],
        "condition": "Spawns after 8-12 min of continuous lava fishing.",
        "cluster_id": "ci_everywhere_passive",
    },
)

_LOTUS_FROGS_028: tuple[dict[str, Any], ...] = (
    {
        "id": "COMMON_FROG",
        "name": "Common Frog",
        "rarity": "COMMON",
        "gold_pity": FROG_GOLD_PITY_COMMON,
        "diamond_pity": FROG_DIAMOND_PITY_COMMON,
        "condition": "Caught everywhere on Lotus Atoll.",
        "cluster_id": "atoll_general_rain_sweater",
    },
    {
        "id": "LEAP_FROG",
        "name": "Leap Frog",
        "rarity": "UNCOMMON",
        "gold_pity": FROG_GOLD_PITY_DEFAULT,
        "diamond_pity": FROG_DIAMOND_PITY_DEFAULT,
        "condition": "Caught while midair.",
        "cluster_id": "atoll_airborne",
    },
    {
        "id": "WETLANDS_FROG",
        "name": "Wetlands Frog",
        "rarity": "UNCOMMON",
        "gold_pity": FROG_GOLD_PITY_DEFAULT,
        "diamond_pity": FROG_DIAMOND_PITY_DEFAULT,
        "condition": "Caught during rain on Lotus Atoll.",
        "cluster_id": "atoll_general_rain_sweater",
    },
    {
        "id": "REALITY_HOPPER",
        "name": "Reality Hopper",
        "rarity": "UNCOMMON",
        "gold_pity": FROG_GOLD_PITY_DEFAULT,
        "diamond_pity": FROG_DIAMOND_PITY_DEFAULT,
        "condition": "Caught in Wormholes on Lotus Atoll.",
        "cluster_id": "atoll_special_mechanics",
    },
    {
        "id": "EXPLODING_FROG",
        "name": "Exploding Frog",
        "rarity": "UNCOMMON",
        "gold_pity": FROG_GOLD_PITY_DEFAULT,
        "diamond_pity": FROG_DIAMOND_PITY_DEFAULT,
        "condition": "Combine Lily Pads together until they explode.",
        "cluster_id": "atoll_special_mechanics",
    },
    {
        "id": "BLESSED_FROG",
        "name": "Blessed Frog",
        "rarity": "RARE",
        "gold_pity": FROG_GOLD_PITY_DEFAULT,
        "diamond_pity": FROG_DIAMOND_PITY_DEFAULT,
        "condition": "Active Blessing from throwing a Frogcoin into Lotus Eater's Cave waters.",
        "cluster_id": "atoll_cave_blessed",
    },
    {
        "id": "SEA_FROG",
        "name": "Sea Frog",
        "rarity": "RARE",
        "gold_pity": FROG_GOLD_PITY_DEFAULT,
        "diamond_pity": FROG_DIAMOND_PITY_DEFAULT,
        "condition": "Caught while underwater.",
        "cluster_id": "atoll_underwater",
    },
    {
        "id": "BULLFROG",
        "name": "Bullfrog",
        "rarity": "RARE",
        "gold_pity": FROG_GOLD_PITY_DEFAULT,
        "diamond_pity": FROG_DIAMOND_PITY_DEFAULT,
        "condition": "Caught while wearing a Red Sweater.",
        "cluster_id": "atoll_general_rain_sweater",
    },
    {
        "id": "TREE_FROG",
        "name": "Tree Frog",
        "rarity": "EPIC",
        "gold_pity": FROG_GOLD_PITY_DEFAULT,
        "diamond_pity": FROG_DIAMOND_PITY_DEFAULT,
        "condition": "Caught while standing on leaves.",
        "cluster_id": "atoll_leaves",
    },
    {
        "id": "CAVE_FROG",
        "name": "Cave Frog",
        "rarity": "EPIC",
        "gold_pity": FROG_GOLD_PITY_DEFAULT,
        "diamond_pity": FROG_DIAMOND_PITY_DEFAULT,
        "condition": "Found in the Lotus Eater's Cave.",
        "cluster_id": "atoll_cave_blessed",
    },
    {
        "id": "HIGHLANDS_FROG",
        "name": "Highlands Frog",
        "rarity": "EPIC",
        "gold_pity": FROG_GOLD_PITY_DEFAULT,
        "diamond_pity": FROG_DIAMOND_PITY_DEFAULT,
        "condition": "Found in the Lotus Highlands.",
        "cluster_id": "atoll_highlands",
    },
    {
        "id": "PUDDLE_JUMPER",
        "name": "Puddle Jumper",
        "rarity": "LEGENDARY",
        "gold_pity": FROG_GOLD_PITY_DEFAULT,
        "diamond_pity": FROG_DIAMOND_PITY_DEFAULT,
        "condition": "Caught when flying around the Lotus Atoll.",
        "cluster_id": "atoll_airborne",
    },
)

# Overlapping condition clusters: each cluster groups primary targets plus passive stackables
# that share the same location/weather/armor/bait setup.
_CONDITION_CLUSTERS: tuple[dict[str, Any], ...] = (
    {
        "id": "ci_blazing_volcano",
        "domain": "crimson_isle",
        "title": "Blazing Volcano Stack (Geyser + >=8 Blocks High + Post-Eruption)",
        "setup": "Stand >=8 blocks above a Volcano geyser (7-16 min post-eruption) with >=1,200 Mana and Hunter Armor.",
        "primary_ids": ("volcanic_stonefish", "steaming_hot_flounder", "flyfish", "gusher"),
        "stack_ids": ("blobfish", "lava_horse", "mana_ray", "slugfish", "golden_fish"),
        "ironman_tip": "Craft/upgrade Trophy Hunter Armor at Odger and use Odger's Tooth / Inferno-line Lava Rod; fish 7-16m post-eruption.",
    },
    {
        "id": "ci_obfuscated_chain",
        "domain": "crimson_isle",
        "title": "Obfuscated Bait Chain (Any Crimson Isle Lava)",
        "setup": "Fish with Corrupted Bait -> Obfuscated-1 Bait -> Obfuscated-2 Bait (stack >=1,200 Mana for Mana Ray).",
        "primary_ids": ("obfuscated_fish_1", "obfuscated_fish_2", "obfuscated_fish_3"),
        "stack_ids": ("blobfish", "lava_horse", "mana_ray", "slugfish", "golden_fish"),
        "ironman_tip": "Farm Corrupted Sea Creatures or Sulphur + Fish Bait to craft Corrupted Bait for Obfuscated-1 -> 2 -> 3.",
    },
    {
        "id": "ci_everywhere_passive",
        "domain": "crimson_isle",
        "title": "Crimson Isle Global Passive Stack (>=1,200 Mana + 20s Bobber + 8-12m Session)",
        "setup": "Fish anywhere in Crimson Isle with >=1,200 Mana, hold bobber >=20s when hunting Slugfish, stay 12+ min for Golden Fish.",
        "primary_ids": ("blobfish", "lava_horse", "mana_ray", "slugfish", "golden_fish"),
        "stack_ids": (),
        "ironman_tip": "Use Wise/Mana gear or Magma Lord/Hunter set with mana enchants to pass 1,200 Mana while grinding other zone fish.",
    },
    {
        "id": "ci_sulphur_area",
        "domain": "crimson_isle",
        "title": "Sulphur Block Proximity (<=4 Blocks of Sulphur)",
        "setup": "Stand within 4 blocks of a Sulphur block while stacking >=1,200 Mana and Hunter Armor.",
        "primary_ids": ("sulphur_skitter",),
        "stack_ids": ("blobfish", "lava_horse", "mana_ray", "slugfish", "golden_fish"),
        "ironman_tip": "Mine/check Sulphur spawns near lava edges so you stay <=4 blocks from a Sulphur block.",
    },
    {
        "id": "ci_starter_lava_rod",
        "domain": "crimson_isle",
        "title": "Unenchanted Starter Lava Rod (Vanille)",
        "setup": "Use a clean Starter Lava Rod (0 enchantments) in Crimson Isle lava; pair with any global passive fish.",
        "primary_ids": ("vanille",),
        "stack_ids": ("blobfish", "lava_horse", "mana_ray", "slugfish", "golden_fish"),
        "ironman_tip": "Keep a spare unenchanted Starter Lava Rod from Odger solely for Vanille (never enchant it).",
    },
    {
        "id": "ci_burning_desert_dragontail",
        "domain": "crimson_isle",
        "title": "Burning Desert / Dragontail (Skeleton Fish)",
        "setup": "Fish in Burning Desert or Dragontail lava with >=1,200 Mana and Hunter Armor.",
        "primary_ids": ("skeleton_fish",),
        "stack_ids": ("blobfish", "lava_horse", "mana_ray", "slugfish", "golden_fish"),
        "ironman_tip": "Stack Hunter Armor + Trophy Fish Chance attributes while farming Skeleton Fish.",
    },
    {
        "id": "ci_mystic_marsh",
        "domain": "crimson_isle",
        "title": "Mystic Marsh (Moldfin)",
        "setup": "Fish in Mystic Marsh lava with >=1,200 Mana and Hunter Armor.",
        "primary_ids": ("moldfin",),
        "stack_ids": ("blobfish", "lava_horse", "mana_ray", "slugfish", "golden_fish"),
        "ironman_tip": "Keep Fishing Speed high and avoid Sea Creature Chance if exclusively targeting Trophy Fish.",
    },
    {
        "id": "ci_stronghold",
        "domain": "crimson_isle",
        "title": "Stronghold (Soul Fish)",
        "setup": "Fish in Stronghold lava with >=1,200 Mana and Hunter Armor.",
        "primary_ids": ("soul_fish",),
        "stack_ids": ("blobfish", "lava_horse", "mana_ray", "slugfish", "golden_fish"),
        "ironman_tip": "Pair Stronghold sessions with >=1,200 Mana and 8-12 min Golden Fish timers.",
    },
    {
        "id": "ci_dojo",
        "domain": "crimson_isle",
        "title": "Dojo Lava Pool (Karate Fish)",
        "setup": "Fish in Dojo lava pool with >=1,200 Mana and Hunter Armor.",
        "primary_ids": ("karate_fish",),
        "stack_ids": ("blobfish", "lava_horse", "mana_ray", "slugfish", "golden_fish"),
        "ironman_tip": "Use Dojo pool alongside passive global Trophy Fish so casts always double-dip.",
    },
    {
        "id": "atoll_cave_blessed",
        "domain": "lotus_atoll",
        "title": "Lotus Eater's Cave + Frogcoin Blessing + Rain/Red Sweater",
        "setup": "Throw a Frogcoin into Lotus Eater's Cave waters for Blessing, wear Red Sweater, fish during Rain.",
        "primary_ids": ("CAVE_FROG", "BLESSED_FROG"),
        "stack_ids": ("BULLFROG", "WETLANDS_FROG", "COMMON_FROG"),
        "ironman_tip": "Save Frogcoins for Lotus Eater's Cave sessions and always wear Red Sweater while hunting Cave + Blessed Frogs.",
    },
    {
        "id": "atoll_highlands",
        "domain": "lotus_atoll",
        "title": "Lotus Highlands + Rain + Red Sweater",
        "setup": "Fish in Lotus Highlands while wearing Red Sweater during Rain.",
        "primary_ids": ("HIGHLANDS_FROG",),
        "stack_ids": ("BULLFROG", "WETLANDS_FROG", "COMMON_FROG"),
        "ironman_tip": "Farm Lotus Highlands during Rain with Red Sweater equipped to roll 4 frogs simultaneously.",
    },
    {
        "id": "atoll_leaves",
        "domain": "lotus_atoll",
        "title": "Standing on Leaves + Rain + Red Sweater",
        "setup": "Stand on tree leaves on Lotus Atoll while wearing Red Sweater during Rain.",
        "primary_ids": ("TREE_FROG",),
        "stack_ids": ("BULLFROG", "WETLANDS_FROG", "COMMON_FROG"),
        "ironman_tip": "Stand on canopy leaves near water during Rain with Red Sweater.",
    },
    {
        "id": "atoll_underwater",
        "domain": "lotus_atoll",
        "title": "Underwater + Rain + Red Sweater",
        "setup": "Fish while submerged underwater on Lotus Atoll wearing Red Sweater (add Rain for Wetlands Frog).",
        "primary_ids": ("SEA_FROG",),
        "stack_ids": ("BULLFROG", "WETLANDS_FROG", "COMMON_FROG"),
        "ironman_tip": "Use Respiration / Deep Waters / Water Breathing gear when submerged for Sea Frog + Bullfrog.",
    },
    {
        "id": "atoll_airborne",
        "domain": "lotus_atoll",
        "title": "Midair / Flying (Leap Frog + Puddle Jumper + Rain/Red Sweater)",
        "setup": "Fly or stay midair over Lotus Atoll water while wearing Red Sweater during Rain.",
        "primary_ids": ("LEAP_FROG", "PUDDLE_JUMPER"),
        "stack_ids": ("BULLFROG", "WETLANDS_FROG", "COMMON_FROG"),
        "ironman_tip": "Use Mushroom Soup / Booster Cookie flight or jump-casting to stack Leap Frog and Puddle Jumper together.",
    },
    {
        "id": "atoll_general_rain_sweater",
        "domain": "lotus_atoll",
        "title": "Lotus Atoll Rain + Red Sweater Baseline",
        "setup": "Wear Red Sweater during Rain anywhere on Lotus Atoll to stack Common Frog + Wetlands Frog + Bullfrog.",
        "primary_ids": ("BULLFROG", "WETLANDS_FROG", "COMMON_FROG"),
        "stack_ids": (),
        "ironman_tip": "Always keep Red Sweater equipped while finishing other Lotus Atoll frog grinds.",
    },
    {
        "id": "atoll_special_mechanics",
        "domain": "lotus_atoll",
        "title": "Lotus Atoll Wormholes & Exploding Lily Pads",
        "setup": "Fish in Lotus Atoll Wormholes (Reality Hopper) and combine Lily Pads until they explode (Exploding Frog).",
        "primary_ids": ("REALITY_HOPPER", "EXPLODING_FROG"),
        "stack_ids": ("BULLFROG", "WETLANDS_FROG", "COMMON_FROG"),
        "ironman_tip": "Keep Red Sweater on while fishing Wormholes and merging Lily Pads for passive Bullfrog/Common progress.",
    },
)

_DEFAULT_FISHING_GEAR_CATEGORIES: dict[str, tuple[str, ...]] = {
    "rods": (
        "FISHING_ROD",
        "CHALLENGE_ROD",
        "CHAMP_ROD",
        "LEGEND_ROD",
        "ROD_OF_THE_SEA",
        "DIRT_ROD",
        "GIANT_FISHING_ROD",
        "POLISHED_TOPAZ_ROD",
        "STARTER_LAVA_ROD",
        "MAGMA_ROD",
        "INFERNO_ROD",
        "HELLFIRE_ROD",
        "BINGO_LAVA_ROD",
    ),
    "armor": (
        "ANGLER_HELMET",
        "ANGLER_CHESTPLATE",
        "ANGLER_LEGGINGS",
        "ANGLER_BOOTS",
        "DIVER_HELMET",
        "DIVER_CHESTPLATE",
        "DIVER_LEGGINGS",
        "DIVER_BOOTS",
        "SPONGE_HELMET",
        "SPONGE_CHESTPLATE",
        "SPONGE_LEGGINGS",
        "SPONGE_BOOTS",
        "SHARK_SCALE_HELMET",
        "SHARK_SCALE_CHESTPLATE",
        "SHARK_SCALE_LEGGINGS",
        "SHARK_SCALE_BOOTS",
        "THUNDER_HELMET",
        "THUNDER_CHESTPLATE",
        "THUNDER_LEGGINGS",
        "THUNDER_BOOTS",
        "MAGMA_LORD_HELMET",
        "MAGMA_LORD_CHESTPLATE",
        "MAGMA_LORD_LEGGINGS",
        "MAGMA_LORD_BOOTS",
        "BACKWATER_HELMET",
        "BACKWATER_CHESTPLATE",
        "BACKWATER_LEGGINGS",
        "BACKWATER_BOOTS",
        "SALMON_HELMET_NEW",
        "SALMON_CHESTPLATE_NEW",
        "SALMON_LEGGINGS_NEW",
        "SALMON_BOOTS_NEW",
        "SLUG_BOOTS",
        "FLAMING_CHESTPLATE",
        "TAURUS_HELMET",
        "MOOGMA_LEGGINGS",
        "TIKI_MASK",
        "RED_SWEATER",
    ),
    "trophy_armor": (
        "BRONZE_HUNTER_HELMET",
        "BRONZE_HUNTER_CHESTPLATE",
        "BRONZE_HUNTER_LEGGINGS",
        "BRONZE_HUNTER_BOOTS",
        "SILVER_HUNTER_HELMET",
        "SILVER_HUNTER_CHESTPLATE",
        "SILVER_HUNTER_LEGGINGS",
        "SILVER_HUNTER_BOOTS",
        "GOLD_HUNTER_HELMET",
        "GOLD_HUNTER_CHESTPLATE",
        "GOLD_HUNTER_LEGGINGS",
        "GOLD_HUNTER_BOOTS",
        "DIAMOND_HUNTER_HELMET",
        "DIAMOND_HUNTER_CHESTPLATE",
        "DIAMOND_HUNTER_LEGGINGS",
        "DIAMOND_HUNTER_BOOTS",
    ),
    "belts": (
        "ICHTHYIC_BELT",
        "FINWAVE_BELT",
        "GILLSPLASH_BELT",
        "ANGLER_BELT",
        "BACKWATER_BELT",
        "SPONGE_BELT",
    ),
    "cloaks": (
        "ICHTHYIC_CLOAK",
        "FINWAVE_CLOAK",
        "GILLSPLASH_CLOAK",
        "CLOWNFISH_CLOAK",
        "ANGLER_CLOAK",
        "BACKWATER_CLOAK",
    ),
    "necklaces": (
        "FROZEN_AMULET",
        "THUNDERBOLT_NECKLACE",
        "ANGLER_NECKLACE",
        "BACKWATER_NECKLACE",
        "PRISMARINE_NECKLACE",
        "TERA_SHELL_NECKLACE",
        "MAGMA_LORD_GAUNTLET",
    ),
    "gloves": (
        "ICHTHYIC_GLOVES",
        "FINWAVE_GLOVES",
        "GILLSPLASH_GLOVES",
        "LUMINOUS_BRACELET",
        "BACKWATER_GLOVES",
        "ANGLER_BRACELET",
        "CLAY_BRACELET",
    ),
    "hook": ("COMMON_HOOK", "HOTSPOT_HOOK", "PHANTOM_HOOK", "TREASURE_HOOK"),
    "line": ("SHREDDED_LINE", "SPEEDY_LINE", "TITAN_LINE"),
    "sinker": (
        "CHUM_SINKER",
        "FESTIVE_SINKER",
        "HOTSPOT_SINKER",
        "ICY_SINKER",
        "JUNK_SINKER",
        "PRISMARINE_SINKER",
        "SPONGE_SINKER",
        "STINGY_SINKER",
    ),
}

_LOCKED_FISHING_CHECKLIST: tuple[str, ...] = (
    "Reach Fishing 5 to unlock Fishing Outpost (3 Chapters: Fisherman Gerald -> Rusty Ship Engine + Ship Navigator).",
    "Explore Lotus Atoll (0.28): 12 Trophy Frogs with halved Diamond Pity (300 for 11 frogs, 600 for Common Frog; Gold Pity 50/100) and Seven Seas Fishing Speed caps (The Shallows 200, The Foam 250, The Great Blue 300).",
    "Complete Angler Marvin Hub Challenge (6 sea creatures -> Dolphin + Charms) and collect Golden Pearls (Pearl of the Swamp, Pearl of the Lotus).",
    "Reach Combat 22 for Crimson Isle & Odger's 18 Trophy Fish (keep an unenchanted Starter Lava Rod for Vanille and craft Hunter Armor at Odger).",
)

_TROPHY_FROG_IDS: frozenset[str] = frozenset(f["id"] for f in _LOTUS_FROGS_028)
_CI_FISH_IDS: frozenset[str] = frozenset(f["id"] for f in _CI_TROPHY_FISH_028)
_CI_SQUASHED_TO_ID: dict[str, str] = {
    **{fid.replace("_", "").lower(): fid for fid in _CI_FISH_IDS},
    "obfuscated1": "obfuscated_fish_1",
    "obfuscated2": "obfuscated_fish_2",
    "obfuscated3": "obfuscated_fish_3",
}


def _strip_mc_codes(text: object) -> str:
    return _MC_COLOR_RE.sub("", str(text or "")).strip()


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


def _normalize_ci_fish_id(raw_key: object) -> str | None:
    s = str(raw_key or "").strip().lower()
    if not s:
        return None
    if s in _CI_FISH_IDS:
        return s
    return _CI_SQUASHED_TO_ID.get(s.replace("_", ""))


def _highest_tier_from_counts(tiers_map: dict[str, int]) -> str | None:
    for tier in reversed(TROPHY_TIERS):
        if _safe_nonneg_int(tiers_map.get(tier), 0) > 0:
            return tier
    return None


def _highest_tier_from_set(tiers_set: set[str]) -> str | None:
    for tier in reversed(TROPHY_TIERS):
        if tier in tiers_set:
            return tier
    return None


# ---------------------------------------------------------------------------
# Hybrid 0.28 Catalog Loader
# ---------------------------------------------------------------------------


def load_fishing_catalog(instance_dir: Path | None = None) -> dict[str, Any]:
    """Load Fishing 0.28 baseline catalog and overlay modpack repo files cleanly."""
    trophy_fish: dict[str, dict[str, Any]] = {
        entry["id"]: deepcopy(entry) for entry in _CI_TROPHY_FISH_028
    }
    trophy_frogs: dict[str, dict[str, Any]] = {
        entry["id"]: deepcopy(entry) for entry in _LOTUS_FROGS_028
    }
    gear_cats: dict[str, set[str]] = {
        cat: set(ids) for cat, ids in _DEFAULT_FISHING_GEAR_CATEGORIES.items()
    }
    sources: list[str] = ["embedded_0.28"]

    if instance_dir is not None:
        # CRITICAL NTFS rule: resolve neurepo trophyfish.json and shrepo TrophyFish.json SEPARATELY
        # so Windows case-insensitive lookup never lets one shadow the other.
        neu_tf_path = mc_local.resolve_modpack_repo_file(
            instance_dir, "skyhanni/neurepo/constants/trophyfish.json"
        )
        neu_tf = _read_json_file(neu_tf_path)
        if isinstance(neu_tf, dict) and neu_tf:
            sources.append("neurepo/constants/trophyfish.json")
            for raw_k, raw_v in neu_tf.items():
                fid = _normalize_ci_fish_id(raw_k)
                if fid is None or not isinstance(raw_v, list) or len(raw_v) != 4:
                    continue
                fillet = [_safe_nonneg_int(x, 0) for x in raw_v]
                trophy_fish[fid]["fillet"] = fillet

        sh_tf_path = mc_local.resolve_modpack_repo_file(
            instance_dir, "skyhanni/shrepo/constants/TrophyFish.json"
        )
        sh_tf = _read_json_file(sh_tf_path)
        sh_entries = sh_tf.get("trophy_fish") if isinstance(sh_tf, dict) else None
        if isinstance(sh_entries, dict) and sh_entries:
            sources.append("shrepo/constants/TrophyFish.json")
            for raw_k, raw_v in sh_entries.items():
                fid = _normalize_ci_fish_id(raw_k)
                if fid is None or not isinstance(raw_v, dict):
                    continue
                target = trophy_fish[fid]
                dname = _strip_mc_codes(raw_v.get("displayName"))
                if dname:
                    target["name"] = dname
                desc = _strip_mc_codes(raw_v.get("description"))
                if desc:
                    target["condition"] = desc
                rate_val = raw_v.get("rate")
                if rate_val is None:
                    target["rate"] = None
                elif isinstance(rate_val, (int, float)) and not isinstance(rate_val, bool) and math.isfinite(rate_val):
                    target["rate"] = max(0, int(rate_val))
                fillet_obj = raw_v.get("fillet")
                if isinstance(fillet_obj, dict):
                    target["fillet"] = [
                        _safe_nonneg_int(fillet_obj.get(t), cur)
                        for t, cur in zip(TROPHY_TIERS, target["fillet"])
                    ]

        pv_gear_path = mc_local.resolve_modpack_repo_file(
            instance_dir, "meowdding-repo-cache/pv/gear/fishing.json"
        )
        pv_gear = _read_json_file(pv_gear_path)
        if isinstance(pv_gear, dict) and pv_gear:
            sources.append("meowdding-repo-cache/pv/gear/fishing.json")
            for cat, raw_list in pv_gear.items():
                if not isinstance(raw_list, list):
                    continue
                bucket = gear_cats.setdefault(str(cat), set())
                for item_id in raw_list:
                    if isinstance(item_id, str) and item_id.strip():
                        bucket.add(item_id.strip().upper())

    return {
        "sources": sources,
        "trophy_fish": trophy_fish,
        "trophy_frogs": trophy_frogs,
        "frog_pity_028": {
            "diamond_base_before": FROG_DIAMOND_BASE_BEFORE,
            "diamond_base_028": FROG_DIAMOND_BASE_028,
            "diamond_default": FROG_DIAMOND_PITY_DEFAULT,
            "diamond_common_frog": FROG_DIAMOND_PITY_COMMON,
            "gold_default": FROG_GOLD_PITY_DEFAULT,
            "gold_common_frog": FROG_GOLD_PITY_COMMON,
        },
        "condition_clusters": [deepcopy(c) for c in _CONDITION_CLUSTERS],
        "seven_seas_speed_caps": dict(SEVEN_SEAS_SPEED_CAPS_028),
        "golden_pearls": list(GOLDEN_PEARLS_028),
        "outpost": dict(OUTPOST_028),
        "angler_marvin": dict(ANGLER_MARVIN_028),
        "fishing_gear_ids": {cat: sorted(ids) for cat, ids in gear_cats.items()},
        "api_blind_disclaimer": API_BLIND_DISCLAIMER,
    }


# ---------------------------------------------------------------------------
# Profile & Local Mod Parsers
# ---------------------------------------------------------------------------


def _parse_ci_trophy_fish_from_detail(
    detail: dict[str, Any],
    catalog_fish: dict[str, dict[str, Any]],
    sh_local_tf: dict[str, dict[str, int]],
) -> dict[str, Any]:
    fishing_raw = detail.get("fishing") if isinstance(detail.get("fishing"), dict) else {}
    tf_raw = fishing_raw.get("trophy_fish") if isinstance(fishing_raw.get("trophy_fish"), dict) else {}

    counts_raw = tf_raw.get("counts") if isinstance(tf_raw.get("counts"), dict) else {}
    tiers_raw = tf_raw.get("tiers") if isinstance(tf_raw.get("tiers"), dict) else {}

    norm_counts: dict[str, int] = {}
    for k, v in counts_raw.items():
        fid = _normalize_ci_fish_id(k)
        if fid is not None:
            norm_counts[fid] = _safe_nonneg_int(v, 0)

    norm_tiers: dict[str, dict[str, int]] = {}
    for k, v in tiers_raw.items():
        fid = _normalize_ci_fish_id(k)
        if fid is None or not isinstance(v, dict):
            continue
        norm_tiers[fid] = {t: _safe_nonneg_int(v.get(t), 0) for t in TROPHY_TIERS}

    by_id: dict[str, dict[str, Any]] = {}
    unlocked_species = 0
    silver_or_better = 0
    gold_or_better = 0
    diamond_species = 0
    sum_species_counts = 0

    for fid, meta in catalog_fish.items():
        t_counts = norm_tiers.get(fid, {t: 0 for t in TROPHY_TIERS})
        tier_sum = sum(t_counts.values())
        total = max(norm_counts.get(fid, 0), tier_sum)
        sum_species_counts += total
        highest = _highest_tier_from_counts(t_counts)
        rank = TIER_RANKS.get(highest or "", 0)
        if rank >= 1 or total > 0:
            unlocked_species += 1
        if rank >= 2:
            silver_or_better += 1
        if rank >= 3:
            gold_or_better += 1
        if rank >= 4:
            diamond_species += 1

        local_t = sh_local_tf.get(fid, {})
        local_highest = _highest_tier_from_counts(local_t) if local_t else None
        by_id[fid] = {
            **meta,
            "tiers": t_counts,
            "total_caught": total,
            "highest_tier": highest,
            "local_tiers": local_t,
            "local_highest_tier": local_highest,
        }

    raw_rewards = tf_raw.get("rewards")
    rewards = (
        [r for r in raw_rewards if isinstance(r, (int, str)) and not isinstance(r, bool)]
        if isinstance(raw_rewards, list)
        else []
    )
    raw_last = tf_raw.get("last_caught")
    last_caught = str(raw_last).strip() if isinstance(raw_last, str) and raw_last.strip() else None
    total_caught = max(_safe_nonneg_int(tf_raw.get("total_caught"), 0), sum_species_counts)

    return {
        "total_species": len(catalog_fish),
        "unlocked_species": unlocked_species,
        "silver_or_better_species": silver_or_better,
        "gold_or_better_species": gold_or_better,
        "diamond_species": diamond_species,
        "total_caught": total_caught,
        "rewards": rewards,
        "last_caught": last_caught,
        "by_id": by_id,
    }


def _parse_lotus_frogs_from_detail(
    detail: dict[str, Any],
    catalog_frogs: dict[str, dict[str, Any]],
    sbapi_frogs: dict[str, Any],
    api_frogs_fished_total: int,
) -> dict[str, Any]:
    """Parse 12 Lotus Atoll Trophy Frogs strictly from leveling.completed_tasks + skyblockapi frog enrichment."""
    leveling = detail.get("leveling") if isinstance(detail.get("leveling"), dict) else {}
    raw_tasks = leveling.get("completed_tasks")
    tasks_list = raw_tasks if isinstance(raw_tasks, (list, tuple, set)) else ()

    unlocked_by_frog: dict[str, set[str]] = {fid: set() for fid in catalog_frogs}
    matched_task_ids: dict[str, list[str]] = {fid: [] for fid in catalog_frogs}

    for entry in tasks_list:
        if not isinstance(entry, str):
            continue
        t_up = entry.strip().upper()
        if not t_up.startswith("TROPHY_"):
            continue
        for tier in TROPHY_TIERS:
            suffix = f"_{tier.upper()}"
            if t_up.endswith(suffix):
                frog_type = t_up[len("TROPHY_") : -len(suffix)]
                if frog_type in _TROPHY_FROG_IDS:
                    unlocked_by_frog[frog_type].add(tier)
                    matched_task_ids[frog_type].append(t_up)
                break

    local_frogs_map = (
        sbapi_frogs.get("frogs")
        if isinstance(sbapi_frogs, dict) and isinstance(sbapi_frogs.get("frogs"), dict)
        else {}
    )

    by_id: dict[str, dict[str, Any]] = {}
    unlocked_species = 0
    gold_or_better = 0
    diamond_species = 0

    for fid, meta in catalog_frogs.items():
        api_highest = _highest_tier_from_set(unlocked_by_frog[fid])
        api_rank = TIER_RANKS.get(api_highest or "", 0)
        tiers_unlocked = {t: (TIER_RANKS[t] <= api_rank) for t in TROPHY_TIERS}

        if api_rank >= 1:
            unlocked_species += 1
        if api_rank >= 3:
            gold_or_better += 1
        if api_rank >= 4:
            diamond_species += 1

        raw_local = local_frogs_map.get(fid) if isinstance(local_frogs_map.get(fid), dict) else {}
        local_counts = {t: _safe_nonneg_int(raw_local.get(t.upper(), raw_local.get(t)), 0) for t in TROPHY_TIERS}
        local_total = sum(local_counts.values())
        local_highest = _highest_tier_from_counts(local_counts)

        # Preserve API highest_tier cleanly, while keeping local enrichment separate
        by_id[fid] = {
            **meta,
            "tiers_unlocked": tiers_unlocked,
            "highest_tier": api_highest,
            "completed_task_ids": sorted(matched_task_ids[fid]),
            "local_counts": local_counts,
            "local_total": local_total,
            "local_highest_tier": local_highest,
            "pity_note": (
                f"0.28 Pity: Gold {meta['gold_pity']} / Diamond {meta['diamond_pity']} "
                "(per-frog catch & pity counts NOT in Hypixel API v2)"
            ),
        }

    local_total_frogs = sum(info["local_total"] for info in by_id.values())

    return {
        "total_species": len(catalog_frogs),
        "unlocked_species": unlocked_species,
        "gold_or_better_species": gold_or_better,
        "diamond_species": diamond_species,
        "api_total_frogs_fished": api_frogs_fished_total,
        "local_total_frogs": local_total_frogs,
        "local_mod_present": bool(local_frogs_map),
        "by_id": by_id,
    }


def _scan_fishing_gear(detail: dict[str, Any], catalog: dict[str, Any]) -> dict[str, Any]:
    gear = detail.get("gear") if isinstance(detail.get("gear"), dict) else {}
    gear_ids_by_cat = catalog.get("fishing_gear_ids") or {}
    id_to_cats: dict[str, list[str]] = {}
    for cat, id_list in gear_ids_by_cat.items():
        for iid in id_list:
            id_to_cats.setdefault(str(iid).upper(), []).append(cat)

    containers: list[tuple[str, list[Any]]] = []
    for key in ("armor", "equipment", "inventory", "wardrobe", "equipment_wardrobe", "ender_chest", "personal_vault"):
        raw_list = gear.get(key)
        if isinstance(raw_list, list):
            containers.append((key, raw_list))
    backpacks = gear.get("backpacks")
    if isinstance(backpacks, dict):
        for slot, bp_items in sorted(backpacks.items(), key=lambda kv: str(kv[0])):
            if isinstance(bp_items, list):
                containers.append((f"backpack:{slot}", bp_items))

    found_items: list[dict[str, Any]] = []
    seen_pairs: set[tuple[str, str]] = set()
    hunter_tiers_found: set[str] = set()
    has_red_sweater = False
    has_starter_lava_rod = False

    for container, items in containers:
        for it in items:
            if not isinstance(it, dict):
                continue
            iid = str(it.get("id") or "").strip().upper()
            if not iid or iid not in id_to_cats:
                continue
            if iid == "RED_SWEATER":
                has_red_sweater = True
            if iid == "STARTER_LAVA_ROD":
                has_starter_lava_rod = True
            for tier in ("BRONZE", "SILVER", "GOLD", "DIAMOND"):
                if iid.startswith(f"{tier}_HUNTER_"):
                    hunter_tiers_found.add(tier.lower())
            pair = (iid, container)
            if pair in seen_pairs:
                continue
            seen_pairs.add(pair)
            found_items.append(
                {
                    "id": iid,
                    "name": str(it.get("name") or iid),
                    "container": container,
                    "categories": list(id_to_cats[iid]),
                    "enchants": dict(it.get("enchants") or {}) if isinstance(it.get("enchants"), dict) else {},
                }
            )

    best_hunter_tier = _highest_tier_from_set(hunter_tiers_found)
    return {
        "items": found_items,
        "count": len(found_items),
        "best_hunter_tier": best_hunter_tier,
        "has_red_sweater": has_red_sweater,
        "has_starter_lava_rod": has_starter_lava_rod,
    }


def _read_local_fishing_mods(detail: dict[str, Any], instance_dir: Path | None) -> dict[str, Any]:
    if instance_dir is None:
        return {
            "skyblockapi_trophy_frogs": {},
            "skyhanni_trophy_fish": {},
            "feesh": {},
        }
    uuid, profile_name = _extract_identity(detail)

    sbapi_frogs = mc_local.read_skyblockapi_trophy_frogs(instance_dir, uuid, profile_name)
    if not isinstance(sbapi_frogs, dict):
        sbapi_frogs = {}

    sh_ci = (
        mc_local.read_skyhanni_profile_section(instance_dir, uuid, profile_name, "crimsonIsle")
        if uuid and profile_name
        else {}
    )
    sh_tf_raw = sh_ci.get("trophyFishes") if isinstance(sh_ci, dict) else {}
    sh_tf_norm: dict[str, dict[str, int]] = {}
    if isinstance(sh_tf_raw, dict):
        for raw_k, raw_v in sh_tf_raw.items():
            fid = _normalize_ci_fish_id(raw_k)
            if fid is None or not isinstance(raw_v, dict):
                continue
            tier_map = {
                t: _safe_nonneg_int(raw_v.get(t.upper(), raw_v.get(t)), 0)
                for t in TROPHY_TIERS
            }
            if any(tier_map.values()):
                sh_tf_norm[fid] = tier_map

    feesh_raw = mc_local.read_feesh_data(instance_dir)
    feesh = feesh_raw if isinstance(feesh_raw, dict) else {}

    return {
        "skyblockapi_trophy_frogs": sbapi_frogs,
        "skyhanni_trophy_fish": sh_tf_norm,
        "feesh": feesh,
    }


# ---------------------------------------------------------------------------
# Inspect Builder & Formatter
# ---------------------------------------------------------------------------


def build_fishing_inspect(
    detail: dict | None,
    instance_dir: Path | None = None,
) -> dict[str, Any]:
    """Build structured Fishing inspect state (18 CI Trophy Fish, 12 Lotus Atoll Frogs, 0.28 refs)."""
    catalog = load_fishing_catalog(instance_dir)
    d = detail if isinstance(detail, dict) else {}

    fishing_lvl, fishing_xp = _extract_skill_info(d, "fishing")
    combat_lvl, _ = _extract_skill_info(d, "combat")

    fishing_raw = d.get("fishing") if isinstance(d.get("fishing"), dict) else {}
    raw_items_fished = (
        fishing_raw.get("items_fished")
        if isinstance(fishing_raw.get("items_fished"), dict)
        else {}
    )
    items_fished = {
        "total": _safe_nonneg_int(raw_items_fished.get("total"), 0),
        "normal": _safe_nonneg_int(raw_items_fished.get("normal"), 0),
        "treasure": _safe_nonneg_int(raw_items_fished.get("treasure"), 0),
        "large_treasure": _safe_nonneg_int(raw_items_fished.get("large_treasure"), 0),
        "trophy_fish": _safe_nonneg_int(raw_items_fished.get("trophy_fish"), 0),
        "trophy_frog": _safe_nonneg_int(raw_items_fished.get("trophy_frog"), 0),
    }
    treasure_caught = _safe_nonneg_int(fishing_raw.get("fishing_treasure_caught"), 0)
    sharks_killed = _safe_nonneg_int(fishing_raw.get("fishing_festival_sharks_killed"), 0)

    local_mods = _read_local_fishing_mods(d, instance_dir)
    ci_tf = _parse_ci_trophy_fish_from_detail(
        d,
        catalog["trophy_fish"],
        local_mods["skyhanni_trophy_fish"],
    )
    frogs = _parse_lotus_frogs_from_detail(
        d,
        catalog["trophy_frogs"],
        local_mods["skyblockapi_trophy_frogs"],
        items_fished["trophy_frog"],
    )
    gear = _scan_fishing_gear(d, catalog)

    early_profile = (
        fishing_lvl < 5
        and ci_tf["total_caught"] == 0
        and frogs["unlocked_species"] == 0
        and items_fished["total"] == 0
    )
    unlock_checklist = list(_LOCKED_FISHING_CHECKLIST) if early_profile else []

    return {
        "skills": {
            "fishing": {"level": fishing_lvl, "xp": fishing_xp},
            "combat": {"level": combat_lvl},
        },
        "early_profile": early_profile,
        "unlock_checklist": unlock_checklist,
        "items_fished": items_fished,
        "fishing_treasure_caught": treasure_caught,
        "fishing_festival_sharks_killed": sharks_killed,
        "ci_trophy_fish": ci_tf,
        "lotus_trophy_frogs": frogs,
        "frog_pity_028": dict(catalog["frog_pity_028"]),
        "gear": gear,
        "local_mods": local_mods,
        "seven_seas_speed_caps": dict(catalog["seven_seas_speed_caps"]),
        "golden_pearls": list(catalog["golden_pearls"]),
        "outpost": dict(catalog["outpost"]),
        "angler_marvin": dict(catalog["angler_marvin"]),
        "api_blind_disclaimer": catalog["api_blind_disclaimer"],
        "catalog_sources": list(catalog["sources"]),
    }


def format_fishing_inspect(insp: dict[str, Any], flt: str | None = None) -> str:
    """Format Fishing inspect output cleanly for CLI display."""
    skills = insp.get("skills") or {}
    f_skill = skills.get("fishing") or {}
    c_skill = skills.get("combat") or {}
    fished = insp.get("items_fished") or {}
    ci = insp.get("ci_trophy_fish") or {}
    frogs = insp.get("lotus_trophy_frogs") or {}
    pity = insp.get("frog_pity_028") or {}

    lines: list[str] = [
        f"=== Fishing (Fishing Lv {f_skill.get('level', 0)} | Combat Lv {c_skill.get('level', 0)}) ===",
        f"Items Fished: {fished.get('total', 0):,} (Normal {fished.get('normal', 0):,} | "
        f"Treasure {insp.get('fishing_treasure_caught', 0):,} | Trophy Fish {fished.get('trophy_fish', 0):,} | "
        f"Trophy Frogs {fished.get('trophy_frog', 0):,}) | Festival Sharks: {insp.get('fishing_festival_sharks_killed', 0):,}",
    ]
    if insp.get("unlock_checklist"):
        lines.append("Fishing Unlock Checklist:")
        for step in insp["unlock_checklist"]:
            lines.append(f"  - {step}")

    lines.append(
        f"Crimson Isle Trophy Fish ({ci.get('unlocked_species', 0)}/{ci.get('total_species', 18)} unlocked | "
        f"Gold+ {ci.get('gold_or_better_species', 0)}/18 | Diamond {ci.get('diamond_species', 0)}/18 | "
        f"Total Caught: {ci.get('total_caught', 0):,} | Rewards: {ci.get('rewards') or 'None'})"
    )
    flt_low = flt.lower() if flt else None
    for fid, info in (ci.get("by_id") or {}).items():
        if flt_low and flt_low not in f"{fid} {info.get('name', '')} {info.get('condition', '')}".lower():
            continue
        t = info.get("tiers") or {}
        tier_str = f"B:{t.get('bronze', 0)} S:{t.get('silver', 0)} G:{t.get('gold', 0)} D:{t.get('diamond', 0)}"
        high = (info.get("highest_tier") or "NONE").upper()
        lines.append(f"  - {info.get('name', fid)} [{high}] ({info.get('total_caught', 0):,} | {tier_str})")

    lines.append(
        f"Lotus Atoll Trophy Frogs ({frogs.get('unlocked_species', 0)}/{frogs.get('total_species', 12)} API unlocked | "
        f"Gold+ {frogs.get('gold_or_better_species', 0)}/12 | Diamond {frogs.get('diamond_species', 0)}/12 | "
        f"API Total Frogs Fished: {frogs.get('api_total_frogs_fished', 0):,})"
    )
    lines.append(
        f"  0.28 Pity: Diamond base {pity.get('diamond_base_before', '1/500')} -> {pity.get('diamond_base_028', '1/250')} | "
        f"Diamond Pity {pity.get('diamond_default', 300)} ({pity.get('diamond_common_frog', 600)} Common Frog) | "
        f"Gold Pity {pity.get('gold_default', 50)} ({pity.get('gold_common_frog', 100)} Common Frog)"
    )
    for fid, info in (frogs.get("by_id") or {}).items():
        if flt_low and flt_low not in f"{fid} {info.get('name', '')} {info.get('condition', '')}".lower():
            continue
        high = (info.get("highest_tier") or "NONE").upper()
        local_note = f" | Local SkyBlockAPI: {info.get('local_total', 0)}" if frogs.get("local_mod_present") else ""
        lines.append(
            f"  - {info.get('name', fid)} [{high}] (Pity G:{info.get('gold_pity')}/D:{info.get('diamond_pity')}{local_note})"
        )

    gear = insp.get("gear") or {}
    gear_items = gear.get("items") or []
    lines.append(
        f"Fishing Gear ({gear.get('count', 0)} items | Hunter Tier: {(gear.get('best_hunter_tier') or 'None').upper()} | "
        f"Red Sweater: {gear.get('has_red_sweater', False)})"
    )
    for g in gear_items[:15]:
        if flt_low and flt_low not in f"{g.get('id', '')} {g.get('name', '')}".lower():
            continue
        lines.append(f"  - {g.get('name')} ({g.get('id')}) [{g.get('container')}]")

    caps = insp.get("seven_seas_speed_caps") or {}
    outpost = insp.get("outpost") or {}
    marvin = insp.get("angler_marvin") or {}
    pearls = insp.get("golden_pearls") or []
    lines.append(
        f"0.28 References: Outpost {outpost.get('chapters', 3)} chapters ({outpost.get('npc')} -> {outpost.get('quest_item')}, "
        f"Fishing {outpost.get('fishing_req', 5)} + {outpost.get('navigator_item')}) | "
        f"Angler Marvin ({marvin.get('sea_creatures', 6)} sea creatures -> Dolphin + Charms) | "
        f"Seven Seas Speed Caps: {', '.join(f'{k} {v}' for k, v in caps.items())} | "
        f"Golden Pearls: {', '.join(pearls)}"
    )
    lines.append(f"Disclaimer: {insp.get('api_blind_disclaimer', API_BLIND_DISCLAIMER)}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Trophy-Fishing Planner
# ---------------------------------------------------------------------------


def _next_tier_label(highest_tier: str | None) -> str:
    rank = TIER_RANKS.get(highest_tier or "", 0)
    if rank >= 4:
        return "complete"
    return TROPHY_TIERS[rank]


def compute_trophy_fishing_plan(
    detail: dict | None,
    *,
    ironman: bool = False,
    scope: str = "all",
    instance_dir: Path | None = None,
) -> dict[str, Any]:
    """Plan Trophy Fishing & Lotus Atoll Trophy Frogs with overlapping condition clustering."""
    scope_norm = str(scope or "").strip().lower()
    if scope_norm not in ("all", "fish", "frogs"):
        raise ValueError(f"Unsupported trophy-fishing scope {scope!r}; expected all|fish|frogs")

    catalog = load_fishing_catalog(instance_dir)
    insp = build_fishing_inspect(detail, instance_dir=instance_dir)

    ci_by_id = insp["ci_trophy_fish"]["by_id"]
    frog_by_id = insp["lotus_trophy_frogs"]["by_id"]

    missing_fish: list[dict[str, Any]] = []
    for fid, info in ci_by_id.items():
        if info.get("highest_tier") == "diamond":
            continue
        missing_fish.append(
            {
                "id": fid,
                "name": info["name"],
                "domain": "crimson_isle",
                "highest_tier": info.get("highest_tier"),
                "next_tier": _next_tier_label(info.get("highest_tier")),
                "total_caught": info.get("total_caught", 0),
                "rate": info.get("rate"),
                "fillet": list(info.get("fillet") or []),
                "condition": info.get("condition", ""),
                "cluster_id": info.get("cluster_id", ""),
            }
        )

    missing_frogs: list[dict[str, Any]] = []
    for fid, info in frog_by_id.items():
        if info.get("highest_tier") == "diamond":
            continue
        missing_frogs.append(
            {
                "id": fid,
                "name": info["name"],
                "domain": "lotus_atoll",
                "rarity": info.get("rarity", "COMMON"),
                "highest_tier": info.get("highest_tier"),
                "next_tier": _next_tier_label(info.get("highest_tier")),
                "gold_pity": info["gold_pity"],
                "diamond_pity": info["diamond_pity"],
                "local_total": info.get("local_total", 0),
                "condition": info.get("condition", ""),
                "cluster_id": info.get("cluster_id", ""),
            }
        )

    missing_lookup: dict[str, dict[str, Any]] = {
        **{m["id"]: m for m in missing_fish},
        **{m["id"]: m for m in missing_frogs},
    }

    allowed_domains = (
        {"crimson_isle", "lotus_atoll"}
        if scope_norm == "all"
        else ({"crimson_isle"} if scope_norm == "fish" else {"lotus_atoll"})
    )

    clusters: list[dict[str, Any]] = []
    for cl in catalog["condition_clusters"]:
        if cl["domain"] not in allowed_domains:
            continue
        primary_targets = [missing_lookup[tid] for tid in cl["primary_ids"] if tid in missing_lookup]
        if not primary_targets:
            continue
        stack_targets = [missing_lookup[tid] for tid in cl["stack_ids"] if tid in missing_lookup]
        combined = primary_targets + stack_targets
        clusters.append(
            {
                "id": cl["id"],
                "domain": cl["domain"],
                "title": cl["title"],
                "setup": cl["setup"],
                "primary_count": len(primary_targets),
                "target_count": len(combined),
                "targets": combined,
                "ironman_tip": cl["ironman_tip"] if ironman else None,
            }
        )

    clusters.sort(key=lambda c: (-c["primary_count"], -c["target_count"], c["id"]))

    return {
        "command": "trophy-fishing",
        "scope": scope_norm,
        "ironman": bool(ironman),
        "early_profile": insp["early_profile"],
        "unlock_checklist": list(insp["unlock_checklist"]),
        "summary": {
            "fishing_level": insp["skills"]["fishing"]["level"],
            "combat_level": insp["skills"]["combat"]["level"],
            "ci_unlocked": insp["ci_trophy_fish"]["unlocked_species"],
            "ci_gold_plus": insp["ci_trophy_fish"]["gold_or_better_species"],
            "ci_diamond": insp["ci_trophy_fish"]["diamond_species"],
            "ci_total": insp["ci_trophy_fish"]["total_species"],
            "frogs_unlocked": insp["lotus_trophy_frogs"]["unlocked_species"],
            "frogs_gold_plus": insp["lotus_trophy_frogs"]["gold_or_better_species"],
            "frogs_diamond": insp["lotus_trophy_frogs"]["diamond_species"],
            "frogs_total": insp["lotus_trophy_frogs"]["total_species"],
            "api_total_frogs_fished": insp["lotus_trophy_frogs"]["api_total_frogs_fished"],
            "best_hunter_tier": insp["gear"]["best_hunter_tier"],
            "has_red_sweater": insp["gear"]["has_red_sweater"],
            "has_starter_lava_rod": insp["gear"]["has_starter_lava_rod"],
        },
        "missing_fish": missing_fish if scope_norm in ("all", "fish") else [],
        "missing_frogs": missing_frogs if scope_norm in ("all", "frogs") else [],
        "clusters": clusters,
        "frog_pity_028": dict(insp["frog_pity_028"]),
        "seven_seas_speed_caps": dict(insp["seven_seas_speed_caps"]),
        "golden_pearls": list(insp["golden_pearls"]),
        "outpost": dict(insp["outpost"]),
        "angler_marvin": dict(insp["angler_marvin"]),
        "api_blind_disclaimer": insp["api_blind_disclaimer"],
        "catalog_sources": list(insp["catalog_sources"]),
    }


def format_trophy_fishing_plan(res: dict[str, Any]) -> str:
    """Format Trophy Fishing & Lotus Atoll Trophy Frogs plan for CLI output."""
    summary = res.get("summary") or {}
    pity = res.get("frog_pity_028") or {}
    mode_label = "Ironman" if res.get("ironman") else "Normal"
    scope = str(res.get("scope") or "all").upper()

    lines: list[str] = [
        f"=== Trophy Fishing Planner ({scope} | {mode_label} | Fishing Lv {summary.get('fishing_level', 0)} | Combat Lv {summary.get('combat_level', 0)}) ===",
        f"Crimson Isle Fish: {summary.get('ci_unlocked', 0)}/{summary.get('ci_total', 18)} unlocked | "
        f"Gold+ {summary.get('ci_gold_plus', 0)}/18 | Diamond {summary.get('ci_diamond', 0)}/18 | "
        f"Hunter Armor: {(summary.get('best_hunter_tier') or 'None').upper()}",
        f"Lotus Atoll Frogs: {summary.get('frogs_unlocked', 0)}/{summary.get('frogs_total', 12)} API unlocked | "
        f"Gold+ {summary.get('frogs_gold_plus', 0)}/12 | Diamond {summary.get('frogs_diamond', 0)}/12 | "
        f"Total Fished: {summary.get('api_total_frogs_fished', 0):,} | Red Sweater: {summary.get('has_red_sweater', False)}",
        f"0.28 Lotus Atoll Pity: Diamond base {pity.get('diamond_base_before', '1/500')} -> {pity.get('diamond_base_028', '1/250')} | "
        f"Diamond Pity {pity.get('diamond_default', 300)} ({pity.get('diamond_common_frog', 600)} Common Frog) | "
        f"Gold Pity {pity.get('gold_default', 50)} ({pity.get('gold_common_frog', 100)} Common Frog)",
    ]

    if res.get("unlock_checklist"):
        lines.append("Early-Profile Unlock Checklist:")
        for step in res["unlock_checklist"]:
            lines.append(f"  - {step}")

    clusters = res.get("clusters") or []
    lines.append(f"Overlapping Condition Clusters ({len(clusters)}):")
    if not clusters:
        lines.append("  All targeted Trophy Fish/Frogs have reached Diamond!")
    for idx, cl in enumerate(clusters, start=1):
        lines.append(f"  {idx}. [{cl['domain']}] {cl['title']} ({cl['target_count']} stackable)")
        lines.append(f"     Setup: {cl['setup']}")
        target_labels = [
            f"{t['name']} ({(t.get('highest_tier') or 'none').upper()} -> {t.get('next_tier', 'diamond').upper()})"
            for t in cl.get("targets") or []
        ]
        lines.append(f"     Targets: {', '.join(target_labels)}")
        if cl.get("ironman_tip"):
            lines.append(f"     Ironman Note: {cl['ironman_tip']}")

    caps = res.get("seven_seas_speed_caps") or {}
    outpost = res.get("outpost") or {}
    marvin = res.get("angler_marvin") or {}
    pearls = res.get("golden_pearls") or []
    lines.append(
        f"0.28 References: Outpost {outpost.get('chapters', 3)} chapters ({outpost.get('npc')} -> {outpost.get('quest_item')}, "
        f"Fishing {outpost.get('fishing_req', 5)} + {outpost.get('navigator_item')}) | "
        f"Angler Marvin ({marvin.get('sea_creatures', 6)} sea creatures -> Dolphin + Charms) | "
        f"Seven Seas Speed Caps: {', '.join(f'{k} {v}' for k, v in caps.items())} | "
        f"Golden Pearls: {', '.join(pearls)}"
    )
    lines.append(f"Disclaimer: {res.get('api_blind_disclaimer', API_BLIND_DISCLAIMER)}")
    return "\n".join(lines)
