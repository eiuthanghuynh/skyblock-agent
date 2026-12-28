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
    "spider": [5, 25, 200, 1_000, 5_000, 20_000, 100_000, 400_000, 1_000_000],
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
