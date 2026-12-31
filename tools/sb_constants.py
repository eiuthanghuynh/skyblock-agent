#!/usr/bin/env python3
"""Canonical Hypixel SkyBlock Patch 0.28 constants, fee formulas, and wiki verification anchors."""

FORGE_SLOTS_BY_HOTM: dict[int, int] = {
    0: 0,
    1: 0,
    2: 2,
    3: 3,
    4: 4,
    5: 5,
    6: 6,
    7: 7,
    8: 7,
    9: 7,
    10: 7,
}

HOTM_XP: list[int] = [
    0,
    3_000,
    12_000,
    37_000,
    97_000,
    197_000,
    347_000,
    557_000,
    847_000,
    1_247_000,
]

HOTF_XP: list[int] = [
    0,
    3_000,
    12_000,
    37_000,
    97_000,
    197_000,
    347_000,
    547_000,
]

SLAYER_XP_DEFAULT: list[int] = [
    5,
    15,
    200,
    1_000,
    5_000,
    20_000,
    100_000,
    400_000,
    1_000_000,
]

SLAYER_XP_MAP: dict[str, list[int]] = {
    "zombie": [5, 15, 200, 1_000, 5_000, 20_000, 100_000, 400_000, 1_000_000],
    "spider": [10, 25, 200, 1_000, 5_000, 20_000, 100_000, 400_000, 1_000_000],
    "wolf": [10, 30, 250, 1_500, 5_000, 20_000, 100_000, 400_000, 1_000_000],
    "enderman": [10, 30, 250, 1_500, 5_000, 20_000, 100_000, 400_000, 1_000_000],
    "blaze": [10, 30, 250, 1_500, 5_000, 20_000, 100_000, 400_000, 1_000_000],
    "vampire": [20, 75, 240, 840, 2_400],
}

CATA_XP: list[int] = [
    50, 125, 235, 395, 625, 955, 1_425, 2_095, 3_045, 4_385,
    6_275, 8_940, 12_700, 17_960, 25_340, 35_640, 50_040, 70_040, 97_640, 135_640,
    188_140, 259_640, 356_640, 488_640, 668_640, 911_640, 1_239_640, 1_684_640, 2_284_640, 3_084_640,
    4_149_640, 5_559_640, 7_459_640, 9_959_640, 13_259_640, 17_559_640, 23_159_640, 30_359_640, 39_559_640, 51_559_640,
    66_559_640, 85_559_640, 109_559_640, 139_559_640, 177_559_640, 225_559_640, 285_559_640, 360_559_640, 453_559_640, 569_809_640,
]

# Cumulative Garden XP thresholds for levels 1..15 (base_level=1)
GARDEN_XP: list[int] = [
    0,
    70,
    140,
    280,
    520,
    1_120,
    2_620,
    4_620,
    7_120,
    10_120,
    20_120,
    30_120,
    40_120,
    50_120,
    60_120,
]

MINION_SLOT_THRESHOLDS: list[int] = [
    5, 15, 30, 50, 75, 100, 125, 150, 175, 200,
    225, 250, 275, 300, 350, 400, 450, 500, 550, 600,
    650, 700,
]

LEGACY_GENERATOR_TYPES: frozenset[str] = frozenset({"FISHING_GENERATOR"})

MINION_UNLOCK_INFO: dict[str, dict] = {
    "ACACIA": {"kind": "collection", "key": "LOG_2", "tier": 1, "label": "Acacia Log I", "where": "The Park"},
    "BIRCH": {"kind": "collection", "key": "LOG:2", "tier": 1, "label": "Birch Log I", "where": "The Park"},
    "BLAZE": {"kind": "collection", "key": "BLAZE_ROD", "tier": 1, "label": "Blaze Rod I", "where": "Crimson Isle"},
    "CACTUS": {"kind": "collection", "key": "CACTUS", "tier": 1, "label": "Cactus I", "where": "Mushroom Desert"},
    "CARROT": {"kind": "collection", "key": "CARROT_ITEM", "tier": 1, "label": "Carrot I", "where": "Hub / Barn"},
    "CAVESPIDER": {"kind": "collection", "key": "SPIDER_EYE", "tier": 1, "label": "Spider Eye I", "where": "Spider's Den"},
    "CHICKEN": {"kind": "collection", "key": "RAW_CHICKEN", "tier": 1, "label": "Raw Chicken I", "where": "The Barn"},
    "CLAY": {"kind": "collection", "key": "CLAY_BALL", "tier": 1, "label": "Clay Ball I", "where": "Fishing"},
    "COAL": {"kind": "collection", "key": "COAL", "tier": 1, "label": "Coal I", "where": "Coal Mine"},
    "COBBLESTONE": {"kind": "collection", "key": "COBBLESTONE", "tier": 1, "label": "Cobblestone I", "where": "Hub / Private Island"},
    "COCOA": {"kind": "collection", "key": "INK_SACK:3", "tier": 1, "label": "Cocoa Beans I", "where": "Mushroom Desert"},
    "COD": {"kind": "collection", "key": "RAW_FISH", "tier": 1, "label": "Raw Cod I", "where": "Fishing"},
    "COPPER": {"kind": "collection", "key": "COPPER_INGOT", "tier": 1, "label": "Copper Ingot I", "where": "Golemforge"},
    "COW": {"kind": "collection", "key": "LEATHER", "tier": 1, "label": "Leather I", "where": "The Barn"},
    "CREEPER": {"kind": "collection", "key": "SULPHUR", "tier": 1, "label": "Gunpowder I", "where": "Deep Caverns"},
    "DARK_OAK": {"kind": "collection", "key": "LOG_2:1", "tier": 1, "label": "Dark Oak Log I", "where": "The Park"},
    "DIAMOND": {"kind": "collection", "key": "DIAMOND", "tier": 1, "label": "Diamond I", "where": "Deep Caverns"},
    "EMERALD": {"kind": "collection", "key": "EMERALD", "tier": 1, "label": "Emerald I", "where": "Deep Caverns"},
    "ENDERMAN": {"kind": "collection", "key": "ENDER_PEARL", "tier": 1, "label": "Ender Pearl I", "where": "The End"},
    "ENDER_STONE": {"kind": "collection", "key": "ENDER_STONE", "tier": 1, "label": "End Stone I", "where": "The End"},
    "FLOWER": {"kind": "npc", "key": "FLOWER", "tier": 1, "label": "Dark Auction", "where": "Dark Auction"},
    "GHAST": {"kind": "collection", "key": "GHAST_TEAR", "tier": 1, "label": "Ghast Tear I", "where": "Crimson Isle"},
    "GLOWSTONE": {"kind": "collection", "key": "GLOWSTONE_DUST", "tier": 1, "label": "Glowstone Dust I", "where": "Crimson Isle"},
    "GOLD": {"kind": "collection", "key": "GOLD_INGOT", "tier": 1, "label": "Gold Ingot I", "where": "Golemforge"},
    "GRAVEL": {"kind": "collection", "key": "GRAVEL", "tier": 1, "label": "Gravel I", "where": "Spider's Den"},
    "HARD_STONE": {"kind": "collection", "key": "HARD_STONE", "tier": 1, "label": "Hard Stone I", "where": "Crystal Hollows"},
    "ICE": {"kind": "collection", "key": "ICE", "tier": 1, "label": "Ice I", "where": "Jerry's Workshop"},
    "INFERNO": {"kind": "slayer", "key": "blaze", "tier": 3, "label": "Blaze Slayer 3", "where": "Smoldering Tomb"},
    "IRON": {"kind": "collection", "key": "IRON_INGOT", "tier": 1, "label": "Iron Ingot I", "where": "Golemforge"},
    "JUNGLE": {"kind": "collection", "key": "LOG:3", "tier": 1, "label": "Jungle Log I", "where": "The Park"},
    "LAPIS": {"kind": "collection", "key": "INK_SACK:4", "tier": 1, "label": "Lapis Lazuli I", "where": "Deep Caverns"},
    "LILY_PAD": {"kind": "collection", "key": "WATER_LILY", "tier": 1, "label": "Lily Pad I", "where": "Fishing"},
    "MAGMA_CUBE": {"kind": "collection", "key": "MAGMA_CREAM", "tier": 1, "label": "Magma Cream I", "where": "Crimson Isle"},
    "MELON": {"kind": "collection", "key": "MELON", "tier": 1, "label": "Melon Slice I", "where": "The Barn"},
    "MITHRIL": {"kind": "collection", "key": "MITHRIL_ORE", "tier": 1, "label": "Mithril I", "where": "Dwarven Mines"},
    "MUSHROOM": {"kind": "collection", "key": "MUSHROOM_COLLECTION", "tier": 1, "label": "Mushroom I", "where": "Mushroom Desert"},
    "MYCELIUM": {"kind": "collection", "key": "MYCEL", "tier": 1, "label": "Mycelium I", "where": "Crimson Isle - 500 Mage Rep"},
    "NETHER_WARTS": {"kind": "collection", "key": "NETHER_STALK", "tier": 1, "label": "Nether Wart I", "where": "Crimson Isle / Hub"},
    "OAK": {"kind": "collection", "key": "LOG", "tier": 1, "label": "Oak Log I", "where": "Hub Forest"},
    "OBSIDIAN": {"kind": "collection", "key": "OBSIDIAN", "tier": 1, "label": "Obsidian I", "where": "Deep Caverns / The End"},
    "PIG": {"kind": "collection", "key": "PORK", "tier": 1, "label": "Raw Porkchop I", "where": "The Barn"},
    "POTATO": {"kind": "collection", "key": "POTATO_ITEM", "tier": 1, "label": "Potato I", "where": "The Barn"},
    "PUFFERFISH": {"kind": "collection", "key": "RAW_FISH:3", "tier": 1, "label": "Pufferfish I", "where": "Fishing"},
    "PUMPKIN": {"kind": "collection", "key": "PUMPKIN", "tier": 1, "label": "Pumpkin I", "where": "The Barn"},
    "QUARTZ": {"kind": "collection", "key": "QUARTZ", "tier": 1, "label": "Nether Quartz I", "where": "Crimson Isle"},
    "RABBIT": {"kind": "collection", "key": "RABBIT", "tier": 1, "label": "Raw Rabbit I", "where": "Mushroom Desert"},
    "RAW_COD": {"kind": "collection", "key": "RAW_FISH", "tier": 1, "label": "Raw Cod I", "where": "Fishing"},
    "RAW_SALMON": {"kind": "collection", "key": "RAW_FISH:1", "tier": 1, "label": "Raw Salmon I", "where": "Fishing"},
    "REDSTONE": {"kind": "collection", "key": "REDSTONE", "tier": 1, "label": "Redstone Dust I", "where": "Deep Caverns"},
    "RED_SAND": {"kind": "collection", "key": "SAND:1", "tier": 1, "label": "Red Sand I", "where": "Crimson Isle - 500 Barbarian Rep"},
    "REVENANT": {"kind": "slayer", "key": "zombie", "tier": 5, "label": "Zombie Slayer 5", "where": "Hub Crypts"},
    "SALMON": {"kind": "collection", "key": "RAW_FISH:1", "tier": 1, "label": "Raw Salmon I", "where": "Fishing"},
    "SAND": {"kind": "collection", "key": "SAND", "tier": 1, "label": "Sand I", "where": "Mushroom Desert"},
    "SHEEP": {"kind": "collection", "key": "MUTTON", "tier": 1, "label": "Raw Mutton I", "where": "Mushroom Desert"},
    "SKELETON": {"kind": "collection", "key": "BONE", "tier": 1, "label": "Bone I", "where": "Spider's Den"},
    "SLIME": {"kind": "collection", "key": "SLIME_BALL", "tier": 1, "label": "Slimeball I", "where": "Deep Caverns"},
    "SNOW": {"kind": "npc", "key": "SNOW", "tier": 1, "label": "Gifts", "where": "Jerry's Workshop"},
    "SPIDER": {"kind": "collection", "key": "STRING", "tier": 1, "label": "String I", "where": "Spider's Den"},
    "SPONGE": {"kind": "collection", "key": "SPONGE", "tier": 1, "label": "Sponge I", "where": "Fishing"},
    "SPRUCE": {"kind": "collection", "key": "LOG:1", "tier": 1, "label": "Spruce Log I", "where": "The Park"},
    "SQUID": {"kind": "collection", "key": "INK_SACK", "tier": 1, "label": "Ink Sac I", "where": "Fishing"},
    "SUGAR_CANE": {"kind": "collection", "key": "SUGAR_CANE", "tier": 1, "label": "Sugar Cane I", "where": "Mushroom Desert"},
    "SUNFLOWER": {"kind": "collection", "key": "DOUBLE_PLANT", "tier": 2, "label": "Sunflower II", "where": "Hub / Garden"},
    "SVEN": {"kind": "slayer", "key": "wolf", "tier": 4, "label": "Wolf Slayer 4", "where": "Howling Cave"},
    "TARANTULA": {"kind": "slayer", "key": "spider", "tier": 5, "label": "Spider Slayer 5", "where": "Spider's Den"},
    "TROPICAL_FISH": {"kind": "collection", "key": "RAW_FISH:2", "tier": 1, "label": "Tropical Fish I", "where": "Fishing"},
    "VAMPIRE": {"kind": "collection", "key": "HEMOVIBE", "tier": 1, "label": "Hemovibe I", "where": "The Rift"},
    "VOIDLING": {"kind": "slayer", "key": "enderman", "tier": 4, "label": "Enderman Slayer 4", "where": "Void Sepulture"},
    "WHEAT": {"kind": "collection", "key": "WHEAT", "tier": 1, "label": "Wheat I", "where": "Hub Farm"},
    "ZOMBIE": {"kind": "collection", "key": "ROTTEN_FLESH", "tier": 1, "label": "Rotten Flesh I", "where": "Graveyard"},
}

IGNORED_ADMIN_ACCESSORIES: frozenset[str] = frozenset({"ARGOFAY_TRINKET"})

FORGE_HOTM_OVERRIDES: dict[str, int] = {
    "GOLDEN_PLATE": 3,
    "PERFECT_JASPER_GEM": 5,
    "PERFECT_ONYX_GEM": 7,
    "PERFECT_AQUAMARINE_GEM": 7,
    "PERFECT_CITRINE_GEM": 7,
    "PERFECT_PERIDOT_GEM": 7,
    "BASE_CAMP_TRAVEL_SCROLL": 7,
}

COSMETIC_SKILLS: set[str] = {"runecrafting", "social"}

ESSENCE_PERK_SB_XP: tuple[int, ...] = (2, 2, 3, 5, 7, 8, 8, 8, 9, 10)

MINION_TIER_SB_XP: dict[int, int] = {
    1: 1,
    2: 1,
    3: 1,
    4: 1,
    5: 1,
    6: 1,
    7: 2,
    8: 3,
    9: 4,
    10: 6,
    11: 12,
    12: 24,
}

# Accessory Power (MP) by rarity — SPECIAL and VERY_SPECIAL accessories grant 0 AP
MP_BY_RARITY: dict[str, int] = {
    "COMMON": 3,
    "UNCOMMON": 5,
    "RARE": 8,
    "EPIC": 12,
    "LEGENDARY": 16,
    "MYTHIC": 22,
    "DIVINE": 28,
    "SPECIAL": 0,
    "VERY_SPECIAL": 0,
}

HUNTING_REQ_BY_RARITY: dict[str, int] = {
    "COMMON": 0,
    "UNCOMMON": 5,
    "RARE": 10,
    "EPIC": 15,
    "LEGENDARY": 20,
}

DEFAULT_ATTRIBUTE_LEVELLING: dict[str, list[int]] = {
    "COMMON": [1, 3, 5, 6, 7, 8, 10, 14, 18, 24],
    "UNCOMMON": [1, 2, 3, 4, 5, 6, 7, 8, 12, 16],
    "RARE": [1, 2, 3, 3, 4, 4, 5, 6, 8, 12],
    "EPIC": [1, 1, 2, 2, 3, 3, 4, 4, 5, 7],
    "LEGENDARY": [1, 1, 1, 2, 2, 2, 3, 3, 4, 5],
}

CROESUS_WINDOW_HOURS: int = 72
CROESUS_WINDOW_MS: int = CROESUS_WINDOW_HOURS * 3600 * 1000

LVL_200_PETS: tuple[str, ...] = ("GOLDEN_DRAGON", "JADE_DRAGON", "ROSE_DRAGON")

BAZAAR_BASE_TAX: float = 0.0125


def ah_bin_fees(price: float) -> tuple[float, float]:
    """Return (creation_fee, claim_tax) for an Auction House BIN listing."""
    p = float(price)
    if p <= 0.0:
        return (0.0, 0.0)

    if p < 10_000_000.0:
        creation_fee = p * 0.01
    elif p <= 100_000_000.0:
        creation_fee = p * 0.02
    else:
        creation_fee = p * 0.025

    if p <= 1_000_000.0:
        claim_tax = 0.0
    else:
        claim_tax = min(p * 0.01, p - 1_000_000.0)

    return (creation_fee, claim_tax)


def ah_bin_net_proceeds(price: float) -> float:
    """Return net coins received from an AH BIN sale after creation fee and claim tax."""
    p = float(price)
    if p <= 0.0:
        return 0.0
    creation_fee, claim_tax = ah_bin_fees(p)
    return p - creation_fee - claim_tax


CONSTANTS_METADATA: list[dict] = [
    {
        "id": "garden_xp",
        "wiki_page": "The Garden",
        "verified": "2026-12-28",
        "description": "Garden Level 1-15 cumulative XP table ending at 60,120.",
        "anchors": [r"60,120"],
    },
    {
        "id": "croesus_window",
        "wiki_page": "Croesus",
        "verified": "2026-12-28",
        "description": "Croesus holds unopened dungeon chests for 72 hours.",
        "anchors": [r"72\s+hours"],
    },
    {
        "id": "maddox_batphone",
        "wiki_page": "Maddox Batphone",
        "verified": "2026-12-28",
        "description": "Maddox Batphone unlocks at Zombie Slayer III.",
        "anchors": [r"Zombie\s+Slayer\s+III"],
    },
    {
        "id": "minion_slots",
        "wiki_page": "Minions",
        "verified": "2026-12-28",
        "description": "Crafted minion slot thresholds extend to 700 unique minions.",
        "anchors": [r"\b700\b"],
    },
    {
        "id": "accessory_power_special",
        "wiki_page": "Accessory Power",
        "verified": "2026-12-28",
        "description": "SPECIAL and VERY SPECIAL accessories grant 0 Accessory Power.",
        "anchors": [r"SPECIAL\s*\|\s*0"],
    },
    {
        "id": "hotm_xp",
        "wiki_page": "Heart of the Mountain",
        "verified": "2026-12-28",
        "description": "HOTM Tier 10 requires 1,247,000 cumulative XP.",
        "anchors": [r"1,247,000"],
    },
    {
        "id": "hotf_xp",
        "wiki_page": "Heart of the Forest",
        "verified": "2026-12-28",
        "description": "HOTF Tier 8 requires 547,000 cumulative XP.",
        "anchors": [r"547,000"],
    },
    {
        "id": "garden_brass",
        "wiki_page": "Brass",
        "verified": "2026-12-28",
        "description": "Garden currency was renamed from Copper to Brass.",
        "anchors": [r"Brass\s+is\s+a\s+Currency"],
    },
    {
        "id": "fairy_souls_total",
        "wiki_page": "Fairy Souls",
        "verified": "2026-12-28",
        "description": "Total collectible Fairy Souls stands at 295.",
        "anchors": [r"295\s+Fairy\s+Souls"],
    },
    {
        "id": "auto_slayer",
        "wiki_page": "Slayer",
        "verified": "2026-12-28",
        "description": "Auto-Slayer unlocks at Slayer VI on Zombie, Spider, and Wolf Slayers.",
        "anchors": [r"Auto-Slayer\s*\|\s*(?:Ⅵ|VI|6)", r"Zombie,\s+Spider\s+and\s+Wolf\s+Slayers"],
    },
    {
        "id": "abicase_scaling",
        "wiki_page": "Abicases",
        "verified": "2026-12-28",
        "description": "Abicases grant +1 Accessory Power per 2 Abiphone Contacts.",
        "anchors": [r"\+1\s+Accessory\s+Power\s+for\s+every\s+2\s+Abiphone\s+Contacts"],
    },
    {
        "id": "commissions_et_reset",
        "wiki_page": "Commissions",
        "verified": "2026-12-28",
        "description": "First 4 Daily Commissions reset at midnight Hypixel Server Time (ET).",
        "anchors": [r"first\s+4\s+Commissions", r"midnight\s+Hypixel\s+Server\s+Time\s*\(ET\)"],
    },
    {
        "id": "drain_vitality",
        "wiki_page": "Drain",
        "verified": "2026-12-28",
        "description": "Drain (formerly Syphon) regenerates Vitality per hit.",
        "anchors": [r"regenerates\s+.*Vitality", r"V\s*\|\s*2\.5"],
    },
]
