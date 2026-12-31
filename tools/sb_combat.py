#!/usr/bin/env python3
"""Endgame Combat (0.28): Advisory Readiness Gate, Crimson Isle, Dungeons, and Slayers (Sven T5)."""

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
import sb_prices  # noqa: E402

_MC_COLOR_RE = re.compile(r"§[0-9a-fk-orA-FK-OR]")

# ---------------------------------------------------------------------------
# Canonical 0.28 Constants & Embedded Fallbacks
# ---------------------------------------------------------------------------

SVEN_T5_CHASE_DROPS_028: tuple[str, ...] = (
    "SOUL_OF_THE_OMEGA",
    "EVER_REGENERATING_HEART",
    "NATURE_SPIRIT",
    "POINTY_EYE",
    "PLASMA_NUCLEUS",
    "SLAYENT_RING",
    "BOWL_OF_FRESH_AIR",
)

SVEN_T5_028: dict[str, Any] = {
    "tier": 5,
    "wolf_slayer_req": 7,
    "combat_level_req": 25,
    "sven_t4_clear_req": True,
    "spawn_cost": 100_000,
    "combat_xp_to_spawn": 20_000,
    "slayer_xp": 1_500,
    "location": "Restless Cave (Moonglade Marsh)",
    "boss_hp": 60_000_000,
    "true_damage": 400,
    "alpha_chiefs": 4,
    "chase_drops": list(SVEN_T5_CHASE_DROPS_028),
    "redemption_disabled_028": True,
    "redemption_note": (
        "RNG meter redemption on brand-new Wolf T5 chase drops was disabled on 0.28 release "
        "(use meter for legacy drops or track progress only)."
    ),
}

SLAYER_BOSSES: dict[str, dict[str, Any]] = {
    "zombie": {
        "key": "zombie",
        "display": "Revenant Horror",
        "shrepo_key": "REVENANT",
        "sbapi_key": "REVENANT_HORROR",
        "max_tier": 5,
        "spawn_costs": {1: 2_000, 2: 7_500, 3: 20_000, 4: 50_000, 5: 100_000},
        "xp_gains": {1: 5, 2: 25, 3: 100, 4: 500, 5: 1_500},
        "tier_reqs": {4: {"combat": 15, "slayer": 3}, 5: {"combat": 25, "slayer": 7, "prev_tier": 4}},
        "mp_rec": {4: 350, 5: 550},
    },
    "spider": {
        "key": "spider",
        "display": "Tarantula Broodfather",
        "shrepo_key": "TARANTULA",
        "sbapi_key": "TARANTULA_BROODFATHER",
        "max_tier": 5,
        "spawn_costs": {1: 2_000, 2: 7_500, 3: 20_000, 4: 50_000, 5: 100_000},
        "xp_gains": {1: 5, 2: 25, 3: 100, 4: 500, 5: 1_500},
        "tier_reqs": {4: {"combat": 15, "slayer": 3}, 5: {"combat": 25, "slayer": 7, "prev_tier": 4}},
        "mp_rec": {4: 350, 5: 550},
    },
    "wolf": {
        "key": "wolf",
        "display": "Sven Packmaster",
        "shrepo_key": "SVEN",
        "sbapi_key": "SVEN_PACKMASTER",
        "max_tier": 5,
        "spawn_costs": {1: 2_000, 2: 7_500, 3: 20_000, 4: 50_000, 5: 100_000},
        "xp_gains": {1: 5, 2: 25, 3: 100, 4: 500, 5: 1_500},
        "tier_reqs": {4: {"combat": 15, "slayer": 3}, 5: {"combat": 25, "slayer": 7, "prev_tier": 4}},
        "mp_rec": {4: 400, 5: 650},
    },
    "enderman": {
        "key": "enderman",
        "display": "Voidgloom Seraph",
        "shrepo_key": "VOID",
        "sbapi_key": "VOIDGLOOM_SERAPH",
        "max_tier": 4,
        "spawn_costs": {1: 2_000, 2: 7_500, 3: 20_000, 4: 50_000},
        "xp_gains": {1: 5, 2: 25, 3: 100, 4: 500},
        "tier_reqs": {3: {"combat": 22, "slayer": 3}, 4: {"combat": 25, "slayer": 5, "prev_tier": 3}},
        "mp_rec": {3: 450, 4: 650},
    },
    "blaze": {
        "key": "blaze",
        "display": "Inferno Demonlord",
        "shrepo_key": "INFERNO",
        "sbapi_key": "INFERNO_DEMONLORD",
        "max_tier": 4,
        "spawn_costs": {1: 10_000, 2: 25_000, 3: 60_000, 4: 150_000},
        "xp_gains": {1: 5, 2: 25, 3: 100, 4: 500},
        "tier_reqs": {2: {"combat": 22, "slayer": 2}, 3: {"combat": 24, "slayer": 3}, 4: {"combat": 25, "slayer": 5, "prev_tier": 3}},
        "mp_rec": {2: 500, 3: 650, 4: 750},
    },
    "vampire": {
        "key": "vampire",
        "display": "Riftstalker Bloodfiend",
        "shrepo_key": "VAMPIRE",
        "sbapi_key": "RIFTSTALKER_BLOODFIEND",
        "max_tier": 5,
        "spawn_costs": {1: 2_000, 2: 4_000, 3: 5_000, 4: 7_000, 5: 10_000},
        "xp_gains": {1: 10, 2: 25, 3: 60, 4: 120, 5: 160},
        "tier_reqs": {4: {"slayer": 3}, 5: {"slayer": 4, "prev_tier": 4}},
        "mp_rec": {4: 0, 5: 0},
    },
}

_SLAYER_ALIASES: dict[str, str] = {
    "zombie": "zombie",
    "rev": "zombie",
    "revenant": "zombie",
    "revenant_horror": "zombie",
    "spider": "spider",
    "tara": "spider",
    "tarantula": "spider",
    "tarantula_broodfather": "spider",
    "wolf": "wolf",
    "sven": "wolf",
    "sven_packmaster": "wolf",
    "enderman": "enderman",
    "eman": "enderman",
    "void": "enderman",
    "voidgloom": "enderman",
    "voidgloom_seraph": "enderman",
    "blaze": "blaze",
    "inferno": "blaze",
    "inferno_demonlord": "blaze",
    "vampire": "vampire",
    "vamp": "vampire",
    "riftstalker": "vampire",
    "riftstalker_bloodfiend": "vampire",
}

DUNGEON_FLOORS_ORDER: tuple[str, ...] = (
    "F1", "F2", "F3", "F4", "F5", "F6", "F7",
    "M1", "M2", "M3", "M4", "M5", "M6", "M7",
)

_DUNGEON_FLOOR_SPECS: dict[str, dict[str, Any]] = {
    "F1": {"cata_req": 1, "mp_rec": 150, "stars_rec": 0, "hpb_rec": 0, "is_master": False, "prev_floor": None},
    "F2": {"cata_req": 3, "mp_rec": 180, "stars_rec": 0, "hpb_rec": 0, "is_master": False, "prev_floor": "1"},
    "F3": {"cata_req": 5, "mp_rec": 220, "stars_rec": 3, "hpb_rec": 0, "is_master": False, "prev_floor": "2"},
    "F4": {"cata_req": 9, "mp_rec": 280, "stars_rec": 4, "hpb_rec": 5, "is_master": False, "prev_floor": "3"},
    "F5": {"cata_req": 14, "mp_rec": 350, "stars_rec": 5, "hpb_rec": 10, "is_master": False, "prev_floor": "4"},
    "F6": {"cata_req": 19, "mp_rec": 420, "stars_rec": 5, "hpb_rec": 10, "is_master": False, "prev_floor": "5"},
    "F7": {"cata_req": 24, "mp_rec": 550, "stars_rec": 5, "hpb_rec": 10, "is_master": False, "prev_floor": "6"},
    "M1": {"cata_req": 24, "mp_rec": 600, "stars_rec": 5, "hpb_rec": 10, "is_master": True, "prev_floor": "7"},
    "M2": {"cata_req": 26, "mp_rec": 650, "stars_rec": 5, "hpb_rec": 10, "is_master": True, "prev_floor": "M1"},
    "M3": {"cata_req": 28, "mp_rec": 700, "stars_rec": 5, "hpb_rec": 10, "is_master": True, "prev_floor": "M2"},
    "M4": {"cata_req": 30, "mp_rec": 750, "stars_rec": 5, "hpb_rec": 10, "is_master": True, "prev_floor": "M3"},
    "M5": {"cata_req": 32, "mp_rec": 800, "stars_rec": 5, "hpb_rec": 10, "is_master": True, "prev_floor": "M4"},
    "M6": {"cata_req": 34, "mp_rec": 850, "stars_rec": 5, "hpb_rec": 10, "is_master": True, "prev_floor": "M5"},
    "M7": {"cata_req": 36, "mp_rec": 900, "stars_rec": 5, "hpb_rec": 10, "is_master": True, "prev_floor": "M6"},
}

DUNGEON_S_PLUS_SCORE = 300
DUNGEON_S_SCORE = 270

_DEFAULT_RNGSCORE: dict[str, dict[str, dict[str, int]]] = {
    "catacombs": {
        "F5": {"SHADOW_FURY": 114_300, "LAST_BREATH": 114_300, "SHADOW_ASSASSIN_CHESTPLATE": 45_720, "RECOMBOBULATOR_3000": 11_430},
        "F6": {"GIANTS_SWORD": 160_020, "PRECURSOR_EYE": 266_699, "NECROMANCER_LORD_CHESTPLATE": 53_340, "RECOMBOBULATOR_3000": 10_668},
        "F7": {
            "NECRON_HANDLE": 274_119,
            "SHADOW_WARP_SCROLL": 205_590,
            "WITHER_SHIELD_SCROLL": 205_590,
            "IMPLOSION_SCROLL": 205_590,
            "WITHER_CHESTPLATE": 51_397,
            "RECOMBOBULATOR_3000": 10_279,
            "FUMING_POTATO_BOOK": 10_279,
        },
        "M5": {"MASTER_SKULL_TIER_5": 60_000, "SHADOW_FURY": 114_300, "RECOMBOBULATOR_3000": 8_500},
        "M6": {"GIANTS_SWORD": 135_400, "PRECURSOR_EYE": 270_800, "RECOMBOBULATOR_3000": 8_500},
        "M7": {
            "DARK_CLAYMORE": 216_888,
            "NECRON_HANDLE": 270_000,
            "SHADOW_WARP_SCROLL": 202_500,
            "WITHER_SHIELD_SCROLL": 202_500,
            "IMPLOSION_SCROLL": 202_500,
            "RECOMBOBULATOR_3000": 8_336,
        },
    },
    "slayer": {
        "Revenant Horror": {"WARDEN_HEART": 3_630_000, "SCYTHE_BLADE": 420_000, "SHARD_OF_THE_SHREDDED": 750_000, "FOUL_FLESH": 5_000},
        "Tarantula Broodfather": {"DIGESTED_MOSQUITO": 420_000, "TARANTULA_TALISMAN": 300_000, "FLY_SWATTER": 300_000, "TOXIC_ARROW_POISON": 10_000},
        "Sven Packmaster": {
            "OVERFLUX_CAPACITOR": 500_000,
            "SOUL_OF_THE_OMEGA": 1_666_666,
            "EVER_REGENERATING_HEART": 333_333,
            "NATURE_SPIRIT": 666_666,
            "POINTY_EYE": 666_666,
            "PLASMA_NUCLEUS": 2_500_000,
            "SLAYENT_RING": 333_333,
            "BOWL_OF_FRESH_AIR": 500_000,
            "RED_CLAW_EGG": 250_000,
            "CRITICAL;6": 200_000,
            "HAMSTER_WHEEL": 10_000,
            "GOLDEN_TOOTH": 5_000,
        },
        "Voidgloom Seraph": {"JUDGEMENT_CORE": 885_000, "ENCHANT_RUNE;1": 442_500, "HANDY_BLOOD_CHALICE": 150_000, "SUMMONING_EYE": 50_000},
        "Inferno Demonlord": {"HIGH_CLASS_ARCHFIEND_DICE": 600_000, "DUPLEX;1": 450_000, "SUBZERO_INVERTER": 750_000, "WISP_POTION": 20_000},
        "Riftstalker Bloodfiend": {"THE_ONE;4": 25_000, "MCGRUBBERS_BURGER": 15_000, "CHOCOLATE_CHIP": 3_000},
    },
}

KUUDRA_TIERS_028: tuple[dict[str, Any], ...] = (
    {
        "id": "basic",
        "api_key": "none",
        "name": "Basic",
        "key_id": "KUUDRA_TIER_KEY",
        "rep_req": 0,
        "elle_quest_req": True,
        "combat_armor_req": 22,
        "key_coins": 200_000,
        "faction_mat_qty": 2,
        "nether_stars": 2,
        "mp_rec": 400,
    },
    {
        "id": "hot",
        "api_key": "hot",
        "name": "Hot",
        "key_id": "KUUDRA_HOT_TIER_KEY",
        "rep_req": 1_000,
        "elle_quest_req": False,
        "combat_armor_req": 27,
        "key_coins": 400_000,
        "faction_mat_qty": 4,
        "nether_stars": 2,
        "mp_rec": 550,
    },
    {
        "id": "burning",
        "api_key": "burning",
        "name": "Burning",
        "key_id": "KUUDRA_BURNING_TIER_KEY",
        "rep_req": 3_000,
        "elle_quest_req": False,
        "combat_armor_req": 32,
        "key_coins": 750_000,
        "faction_mat_qty": 8,
        "nether_stars": 2,
        "mp_rec": 700,
    },
    {
        "id": "fiery",
        "api_key": "fiery",
        "name": "Fiery",
        "key_id": "KUUDRA_FIERY_TIER_KEY",
        "rep_req": 7_000,
        "elle_quest_req": False,
        "combat_armor_req": 37,
        "key_coins": 1_500_000,
        "faction_mat_qty": 16,
        "nether_stars": 2,
        "mp_rec": 850,
    },
    {
        "id": "infernal",
        "api_key": "infernal",
        "name": "Infernal",
        "key_id": "KUUDRA_INFERNAL_TIER_KEY",
        "rep_req": 12_000,
        "elle_quest_req": False,
        "combat_armor_req": 42,
        "key_coins": 3_000_000,
        "faction_mat_qty": 32,
        "nether_stars": 2,
        "mp_rec": 1_000,
    },
)

DOJO_BLACK_BELT_SCORE = 7_000
DOJO_TESTS: tuple[dict[str, str], ...] = (
    {"key": "archer", "name": "Mastery", "tip": "Bow precision targets"},
    {"key": "fireball", "name": "Tenacity", "tip": "Survive & dodge fireballs"},
    {"key": "wall_jump", "name": "Stamina", "tip": "Stay on shrinking wall"},
    {"key": "snake", "name": "Swiftness", "tip": "Track the moving snake blocks"},
    {"key": "sword_swap", "name": "Discipline", "tip": "Match sword element to zombies"},
    {"key": "lock_head", "name": "Control", "tip": "Keep crosshair locked on Wither Skeleton"},
    {"key": "mob_kb", "name": "Force", "tip": "Punch green zombies / avoid red"},
)
_DOJO_NAME_TO_KEY: dict[str, str] = {
    **{t["key"]: t["key"] for t in DOJO_TESTS},
    **{t["name"].lower(): t["key"] for t in DOJO_TESTS},
}

ABIPHONE_CATALOG_FALLBACK_COUNT = 87
HEAVY_PEARL_DAILY_LIMIT = 3
HEAVY_PEARL_NORMAL_REMINDER = "~1.2M/day easy profit (3 Heavy Pearls/24h via Bazaar + Perfume reset)"
HEAVY_PEARL_IRONMAN_REMINDER = "strict daily time-gate (3 Heavy Pearls/24h + Perfume reset)"

_COMBAT_PET_IDS: frozenset[str] = frozenset({
    "BABY_YETI", "BLUE_WHALE", "TIGER", "LION", "WITHER_SKELETON",
    "ENDER_DRAGON", "GOLDEN_DRAGON", "BLAZE", "WISP", "JELLYFISH",
    "SHEEP", "BLACK_CAT", "GRIFFIN", "HOUND", "WOLF", "PHOENIX",
    "SPIRIT", "GOLEM", "MEGALODON", "SPIDER", "TARANTULA", "ENDERMAN",
    "SKELETON", "ZOMBIE", "GHOUL", "GUARDIAN", "MAGMA_CUBE",
})
_KEY_ARMOR_ENCHANTS: frozenset[str] = frozenset({"growth", "protection"})
_KEY_WEAPON_ENCHANTS: frozenset[str] = frozenset({
    "sharpness", "smite", "bane_of_arthropods", "critical", "power",
    "giant_killer", "titan_killer", "syphon", "lifesteal", "overload",
    "first_strike", "triple_strike", "drain",
})
_LOCKED_CRIMSON_CHECKLIST: tuple[str, ...] = (
    "Reach Combat Lv 22 to unlock the Crimson Isle.",
    "Speak with Elle at the entrance and join Mage or Barbarian faction.",
    "Complete daily Matriarch Heavy Pearls (3/24h) and faction board quests for reputation.",
    "Build Dojo score toward 7,000 (Black Belt) and unlock Kuudra Basic -> Hot (1k rep).",
)


# ---------------------------------------------------------------------------
# Defensive Coercion & Helpers
# ---------------------------------------------------------------------------


def _strip_mc(text: object) -> str:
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
        f = float(str(val).strip())
    except (TypeError, ValueError):
        return default
    return max(0, int(f)) if math.isfinite(f) else default


def _safe_nonneg_float(val: object, default: float = 0.0) -> float:
    if val is None or isinstance(val, bool):
        return default
    if isinstance(val, (int, float)):
        f = float(val)
        return max(0.0, f) if math.isfinite(f) else default
    try:
        f = float(str(val).strip())
    except (TypeError, ValueError):
        return default
    return max(0.0, f) if math.isfinite(f) else default


def _read_json_file(path: Path | None) -> Any:
    if path is None:
        return None
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            return json.load(handle)
    except (OSError, json.JSONDecodeError, ValueError):
        return None


def _extract_identity(detail: dict | None) -> tuple[str, str, str]:
    meta = detail.get("meta") if isinstance(detail, dict) and isinstance(detail.get("meta"), dict) else {}
    return (
        str(meta.get("uuid") or "").strip(),
        str(meta.get("profile_name") or "").strip(),
        str(meta.get("profile_id") or "").strip(),
    )


def _extract_combat_level(detail: dict | None) -> int:
    if not isinstance(detail, dict):
        return 0
    lev = detail.get("leveling") if isinstance(detail.get("leveling"), dict) else {}
    skills = lev.get("skills") if isinstance(lev.get("skills"), dict) else {}
    c_entry = skills.get("combat")
    if isinstance(c_entry, dict):
        return _safe_nonneg_int(c_entry.get("level"), 0)
    return _safe_nonneg_int(c_entry, 0)


def _extract_mp(detail: dict | None) -> int:
    if not isinstance(detail, dict):
        return 0
    cbt = detail.get("combat") if isinstance(detail.get("combat"), dict) else {}
    acc = detail.get("accessories") if isinstance(detail.get("accessories"), dict) else {}
    return max(_safe_nonneg_int(cbt.get("mp"), 0), _safe_nonneg_int(acc.get("mp"), 0))


def _norm_contact_token(raw: object) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", str(raw or "").strip().lower()).strip("_")
    if s.endswith("_npc"):
        s = s[:-4]
    return s


def _safe_sell_value(prices: Any, item_id: str, *, ironman: bool) -> tuple[float | None, str]:
    if ironman or prices is None or not hasattr(prices, "sell_price"):
        return (None, "ironman" if ironman else "missing")
    val, src = prices.sell_price(item_id, mode="offer", apply_tax=True)
    if val is None or isinstance(val, bool) or not math.isfinite(float(val)) or float(val) <= 0:
        return (None, "missing")
    return (float(val), str(src))


def _safe_buy_value(prices: Any, item_id: str, *, buy_mode: str = "instant", ironman: bool = False) -> tuple[float | None, str]:
    if ironman or prices is None or not hasattr(prices, "buy_price"):
        return (None, "ironman" if ironman else "missing")
    val, src = prices.buy_price(item_id, mode=buy_mode)
    if val is None or isinstance(val, bool) or not math.isfinite(float(val)) or float(val) <= 0:
        return (None, "missing")
    return (float(val), str(src))


# ---------------------------------------------------------------------------
# Catalog Loaders (Explicit NTFS-Safe Repo Paths + Embedded 0.28 Fallbacks)
# ---------------------------------------------------------------------------


def load_combat_catalog(instance_dir: Path | None = None) -> dict[str, Any]:
    """Load rngscore, abiphone, CrimsonIsleReputation, and Slayer constants cleanly."""
    rngscore = deepcopy(_DEFAULT_RNGSCORE)
    slayer_meta = deepcopy(SLAYER_BOSSES)
    abiphone: dict[str, dict[str, Any]] = {}
    cir: dict[str, Any] = {}
    profit_tracker_items: dict[str, list[str]] = {}
    aatrox_xp_mult = 1.25
    sources: list[str] = ["embedded_0.28"]

    if instance_dir is not None:
        rng_path = mc_local.resolve_modpack_repo_file(
            instance_dir, "skyhanni/neurepo/constants/rngscore.json"
        )
        rng_raw = _read_json_file(rng_path)
        if isinstance(rng_raw, dict):
            sources.append("neurepo/constants/rngscore.json")
            for cat_key in ("catacombs", "slayer"):
                sub = rng_raw.get(cat_key)
                if isinstance(sub, dict):
                    dst = rngscore.setdefault(cat_key, {})
                    for group_k, drops in sub.items():
                        if not isinstance(drops, dict):
                            continue
                        cleaned = {
                            str(dk).strip(): _safe_nonneg_int(dv, 0)
                            for dk, dv in drops.items()
                            if str(dk).strip() and _safe_nonneg_int(dv, 0) > 0
                        }
                        if cleaned:
                            existing = dst.get(str(group_k))
                            dst[str(group_k)] = (
                                {**existing, **cleaned} if isinstance(existing, dict) else cleaned
                            )

        abi_path = mc_local.resolve_modpack_repo_file(
            instance_dir, "skyhanni/neurepo/constants/abiphone.json"
        )
        abi_raw = _read_json_file(abi_path)
        if isinstance(abi_raw, dict) and abi_raw:
            sources.append("neurepo/constants/abiphone.json")
            for cname, entry in abi_raw.items():
                if not isinstance(entry, dict):
                    continue
                reqs = entry.get("requirement")
                req_clean = [_strip_mc(r) for r in reqs if str(r).strip()] if isinstance(reqs, list) else []
                abiphone[str(cname)] = {
                    "name": str(cname),
                    "id": str(entry.get("id") or "").strip(),
                    "island": str(entry.get("island") or "unknown").strip(),
                    "requirement": req_clean,
                    "call_names": [str(x) for x in (entry.get("callNames") or []) if isinstance(x, str)],
                }

        cir_path = mc_local.resolve_modpack_repo_file(
            instance_dir, "skyhanni/shrepo/constants/CrimsonIsleReputation.json"
        )
        cir_raw = _read_json_file(cir_path)
        if isinstance(cir_raw, dict) and cir_raw:
            sources.append("shrepo/constants/CrimsonIsleReputation.json")
            cir = cir_raw

        sl_path = mc_local.resolve_modpack_repo_file(
            instance_dir, "skyhanni/shrepo/constants/Slayer.json"
        )
        sl_raw = _read_json_file(sl_path)
        if isinstance(sl_raw, dict) and sl_raw:
            sources.append("shrepo/constants/Slayer.json")
            sc_map = sl_raw.get("spawn_costs") if isinstance(sl_raw.get("spawn_costs"), dict) else {}
            xp_map = sl_raw.get("xp_gains") if isinstance(sl_raw.get("xp_gains"), dict) else {}
            raw_aatrox = sl_raw.get("aatrox_slayer_xp_buff_multiplier")
            if isinstance(raw_aatrox, (int, float)) and not isinstance(raw_aatrox, bool) and math.isfinite(raw_aatrox) and raw_aatrox > 0:
                aatrox_xp_mult = float(raw_aatrox)

            for bkey, binfo in slayer_meta.items():
                shk = binfo["shrepo_key"]
                if isinstance(sc_map.get(shk), dict):
                    for tk, tv in sc_map[shk].items():
                        ti = _safe_nonneg_int(tk, 0)
                        val = _safe_nonneg_int(tv, 0)
                        if ti > 0 and val > 0:
                            binfo["spawn_costs"][ti] = val
                if isinstance(xp_map.get(shk), dict):
                    for tk, tv in xp_map[shk].items():
                        ti = _safe_nonneg_int(tk, 0)
                        val = _safe_nonneg_int(tv, 0)
                        if ti > 0 and val > 0:
                            binfo["xp_gains"][ti] = val

            # CRITICAL 0.28 RULE: shrepo/Slayer.json stops at Sven T4; ALWAYS enforce canonical Sven T5!
            slayer_meta["wolf"]["max_tier"] = 5
            slayer_meta["wolf"]["spawn_costs"][5] = SVEN_T5_028["spawn_cost"]
            slayer_meta["wolf"]["xp_gains"][5] = SVEN_T5_028["slayer_xp"]

        spt_path = mc_local.resolve_modpack_repo_file(
            instance_dir, "skyhanni/shrepo/constants/SlayerProfitTrackerItems.json"
        )
        spt_raw = _read_json_file(spt_path)
        spt_slayers = spt_raw.get("slayers") if isinstance(spt_raw, dict) else None
        if isinstance(spt_slayers, dict):
            sources.append("shrepo/constants/SlayerProfitTrackerItems.json")
            for sk, sv in spt_slayers.items():
                if isinstance(sv, list):
                    profit_tracker_items[str(sk)] = [str(x) for x in sv if isinstance(x, str)]

    return {
        "sources": sources,
        "rngscore": rngscore,
        "slayers": slayer_meta,
        "abiphone": abiphone,
        "crimson_rep": cir,
        "profit_tracker_items": profit_tracker_items,
        "aatrox_xp_mult": aatrox_xp_mult,
    }


# ---------------------------------------------------------------------------
# Gear & Pet Scanning + Advisory Readiness Gate
# ---------------------------------------------------------------------------


def _scan_combat_gear_and_pets(detail: dict | None) -> dict[str, Any]:
    d = detail if isinstance(detail, dict) else {}
    gear = d.get("gear") if isinstance(d.get("gear"), dict) else {}
    armor = [it for it in (gear.get("armor") or []) if isinstance(it, dict) and it.get("id")]
    wardrobe = [it for it in (gear.get("wardrobe") or []) if isinstance(it, dict) and it.get("id")]
    inv = [it for it in (gear.get("inventory") or []) if isinstance(it, dict) and it.get("id")]

    armor_pool = armor + wardrobe
    max_armor_stars = max((_safe_nonneg_int(it.get("stars"), 0) for it in armor_pool), default=0)
    min_equipped_stars = min((_safe_nonneg_int(it.get("stars"), 0) for it in armor), default=0) if armor else max_armor_stars
    max_armor_hpb = max((_safe_nonneg_int(it.get("hpb"), 0) for it in armor_pool), default=0)
    min_equipped_hpb = min((_safe_nonneg_int(it.get("hpb"), 0) for it in armor), default=0) if armor else max_armor_hpb
    has_armor_enchants = any(
        isinstance(it.get("enchants"), dict)
        and any(str(ek).lower() in _KEY_ARMOR_ENCHANTS for ek in it["enchants"])
        for it in armor_pool
    )
    has_armor_reforge = any(bool(str(it.get("reforge") or "").strip()) for it in armor_pool)

    weapons = [
        it for it in inv
        if isinstance(it.get("enchants"), dict)
        and (
            any(str(ek).lower() in _KEY_WEAPON_ENCHANTS for ek in it["enchants"])
            or _safe_nonneg_int(it.get("stars"), 0) > 0
        )
    ]
    if not weapons:
        weapons = [it for it in inv if str(it.get("id") or "").upper() not in ("", "SKYBLOCK_MENU")]

    max_weapon_stars = max((_safe_nonneg_int(it.get("stars"), 0) for it in weapons), default=0)
    max_weapon_hpb = max((_safe_nonneg_int(it.get("hpb"), 0) for it in weapons), default=0)
    has_weapon_enchants = any(
        isinstance(it.get("enchants"), dict)
        and any(str(ek).lower() in _KEY_WEAPON_ENCHANTS for ek in it["enchants"])
        for it in weapons
    )
    has_weapon_reforge = any(bool(str(it.get("reforge") or "").strip()) for it in weapons)

    pets_raw = ((d.get("pets") or {}).get("list") if isinstance(d.get("pets"), dict) else None) or []
    best_combat_pet: dict[str, Any] | None = None
    best_pet_rank = -1
    tier_rank = {"COMMON": 1, "UNCOMMON": 2, "RARE": 3, "EPIC": 4, "LEGENDARY": 5, "MYTHIC": 6}
    for pet in pets_raw:
        if not isinstance(pet, dict):
            continue
        ptype = str(pet.get("type") or "").strip().upper()
        if ptype not in _COMBAT_PET_IDS:
            continue
        ptier = str(pet.get("tier") or "COMMON").strip().upper()
        plvl = _safe_nonneg_int(pet.get("level"), 1)
        score = tier_rank.get(ptier, 0) * 1000 + plvl
        if score > best_pet_rank:
            best_pet_rank = score
            best_combat_pet = {"type": ptype, "tier": ptier, "level": plvl}

    return {
        "armor_count": len(armor_pool),
        "max_armor_stars": max_armor_stars,
        "min_equipped_stars": min_equipped_stars,
        "max_armor_hpb": max_armor_hpb,
        "min_equipped_hpb": min_equipped_hpb,
        "has_armor_enchants": has_armor_enchants,
        "has_armor_reforge": has_armor_reforge,
        "max_weapon_stars": max_weapon_stars,
        "max_weapon_hpb": max_weapon_hpb,
        "has_weapon_enchants": has_weapon_enchants,
        "has_weapon_reforge": has_weapon_reforge,
        "best_combat_pet": best_combat_pet,
    }


def _normalize_dungeon_floor(raw: str) -> str:
    s = str(raw or "").strip().upper()
    if s.startswith("CATACOMBS_"):
        s = s.removeprefix("CATACOMBS_")
    elif s.startswith("MASTER_CATACOMBS_"):
        s = "M" + s.removeprefix("MASTER_CATACOMBS_").lstrip("FM")
    if s.isdigit():
        s = f"F{s}"
    if s not in _DUNGEON_FLOOR_SPECS:
        raise ValueError(f"Unsupported dungeon floor {raw!r}; expected F1..F7 or M1..M7")
    return s


def _parse_slayer_target(target_id: str) -> tuple[str, int]:
    raw = str(target_id or "").strip().lower()
    m = re.match(r"^([a-z_]+?)[_\-\s]*t?([1-5])$", raw)
    if m and m.group(1) in _SLAYER_ALIASES:
        boss_key = _SLAYER_ALIASES[m.group(1)]
        tier = int(m.group(2))
        max_t = SLAYER_BOSSES[boss_key]["max_tier"]
        return boss_key, min(tier, max_t)
    if raw in _SLAYER_ALIASES:
        boss_key = _SLAYER_ALIASES[raw]
        return boss_key, SLAYER_BOSSES[boss_key]["max_tier"]
    raise ValueError(f"Unsupported slayer target {target_id!r}")


def _normalize_kuudra_tier(target_id: str) -> dict[str, Any]:
    raw = str(target_id or "").strip().lower()
    aliases = {"t1": "basic", "none": "basic", "t2": "hot", "t3": "burning", "t4": "fiery", "t5": "infernal"}
    norm = aliases.get(raw, raw)
    for t in KUUDRA_TIERS_028:
        if t["id"] == norm:
            return t
    raise ValueError(f"Unsupported Kuudra tier {target_id!r}; expected basic|hot|burning|fiery|infernal")


def evaluate_readiness(
    detail: dict | None,
    target_kind: str,
    target_id: str,
    *,
    ironman: bool = False,
) -> dict[str, Any]:
    """3-tier advisory readiness gate (READY / BORDERLINE / UNDERGEARED); never hides RNG EV."""
    d = detail if isinstance(detail, dict) else {}
    kind = str(target_kind or "").strip().lower()
    cbt = d.get("combat") if isinstance(d.get("combat"), dict) else {}
    crm = d.get("crimson") if isinstance(d.get("crimson"), dict) else {}
    combat_lvl = _extract_combat_level(d)
    mp = _extract_mp(d)
    scan = _scan_combat_gear_and_pets(d)

    hard_gaps: list[str] = []
    soft_gaps: list[str] = []
    gap_codes: list[str] = []
    ironman_notes: list[str] = []
    checks: dict[str, Any] = {
        "combat_level": combat_lvl,
        "mp": mp,
        "best_combat_pet": scan["best_combat_pet"],
        "armor_stars": scan["min_equipped_stars"],
        "max_armor_stars": scan["max_armor_stars"],
        "max_weapon_stars": scan["max_weapon_stars"],
        "armor_hpb": scan["min_equipped_hpb"],
        "max_armor_hpb": scan["max_armor_hpb"],
        "max_weapon_hpb": scan["max_weapon_hpb"],
    }

    def _add_hard(code: str, msg: str) -> None:
        gap_codes.append(code)
        hard_gaps.append(msg)

    def _add_soft(code: str, msg: str) -> None:
        gap_codes.append(code)
        soft_gaps.append(msg)

    target_label = target_id
    mp_req = 400
    stars_req = 0
    hpb_req = 0
    pet_lvl_req = 60

    if kind == "dungeon":
        floor = _normalize_dungeon_floor(target_id)
        target_label = f"Catacombs {floor}"
        spec = _DUNGEON_FLOOR_SPECS[floor]
        cata_lvl = _safe_nonneg_int(cbt.get("catacombs_level"), 0)
        checks["catacombs_level"] = cata_lvl
        checks["catacombs_req"] = spec["cata_req"]
        if cata_lvl < spec["cata_req"]:
            _add_hard("cata_level", f"Catacombs Lv {cata_lvl} < required Lv {spec['cata_req']} for {floor}")
        if spec["is_master"]:
            f_comps = cbt.get("floor_completions") if isinstance(cbt.get("floor_completions"), dict) else {}
            if _safe_nonneg_int(f_comps.get("7"), 0) <= 0:
                _add_hard("f7_clear", "Requires Floor 7 completion to unlock Master Mode")
        mp_req = spec["mp_rec"]
        stars_req = spec["stars_rec"]
        hpb_req = spec["hpb_rec"]
        pet_lvl_req = 80 if spec["cata_req"] >= 24 else 50
        if ironman:
            ironman_notes.append(
                "Ironman Dungeon path: craft/star Dragon -> Shadow Assassin -> Frozen Blaze/Necron with self-farmed Essence; Spirit Sceptre/Juju Shortbow are reliable milestone weapons."
            )

    elif kind == "slayer":
        boss_key, tier = _parse_slayer_target(target_id)
        binfo = SLAYER_BOSSES[boss_key]
        target_label = f"{binfo['display']} T{tier}"
        slayers = cbt.get("slayers") if isinstance(cbt.get("slayers"), dict) else {}
        s_entry = slayers.get(boss_key) if isinstance(slayers.get(boss_key), dict) else {}
        s_lvl = _safe_nonneg_int(s_entry.get("level"), 0)
        kills_map = s_entry.get("kills_by_tier") if isinstance(s_entry.get("kills_by_tier"), dict) else {}
        checks["slayer_level"] = s_lvl
        checks["kills_by_tier"] = dict(kills_map)

        reqs = binfo["tier_reqs"].get(tier, {})
        c_req = reqs.get("combat", 0)
        s_req = reqs.get("slayer", 0)
        prev_t = reqs.get("prev_tier")
        if c_req and combat_lvl < c_req:
            _add_hard("combat_level", f"Combat Lv {combat_lvl} < required Lv {c_req} for {target_label}")
        if s_req and s_lvl < s_req:
            code = "wolf_slayer" if boss_key == "wolf" else "slayer_level"
            _add_hard(code, f"{binfo['display']} Slayer Lv {s_lvl} < required Lv {s_req}")
        if prev_t:
            prev_kills = _safe_nonneg_int(
                kills_map.get(
                    f"T{prev_t}",
                    kills_map.get(
                        f"t{prev_t}",
                        kills_map.get(f"tier_{prev_t}", kills_map.get(str(prev_t))),
                    ),
                ),
                0,
            )
            if prev_kills <= 0:
                code = "sven_t4_clear" if boss_key == "wolf" and tier == 5 else "prev_tier_clear"
                _add_hard(code, f"Requires at least 1 {binfo['display']} T{prev_t} clear")

        mp_req = binfo["mp_rec"].get(tier, 250)
        hpb_req = 10 if tier >= 4 and boss_key != "vampire" else 0
        stars_req = 0
        pet_lvl_req = 80 if tier >= 4 else 50
        if ironman:
            if boss_key == "wolf":
                ironman_notes.append(
                    "Ironman Sven T5: Pooch Sword + Mastiff (or Crimson/Necron) with True Defense pet/potions helps survive 400 True Damage in Restless Cave."
                )
            else:
                ironman_notes.append(
                    f"Ironman {binfo['display']}: craft slayer armor/weapon upgrades directly from boss drops rather than relying on AH."
                )

    elif kind == "kuudra":
        ktier = _normalize_kuudra_tier(target_id)
        target_label = f"Kuudra {ktier['name']}"
        mage_rep = _safe_nonneg_int(crm.get("mage_rep"), 0)
        barb_rep = _safe_nonneg_int(crm.get("barbarian_rep"), 0)
        best_rep = max(mage_rep, barb_rep)
        checks["best_reputation"] = best_rep
        checks["rep_req"] = ktier["rep_req"]
        checks["combat_armor_req"] = ktier["combat_armor_req"]
        raw_kuudra = crm.get("kuudra_tiers") if isinstance(crm.get("kuudra_tiers"), dict) else crm.get("kuudra")
        kuudra_map = raw_kuudra if isinstance(raw_kuudra, dict) else {}
        has_kuudra_clears = any(
            _safe_nonneg_int(v, 0) > 0
            for k, v in kuudra_map.items()
            if not str(k).startswith("highest_wave")
        )
        if (
            ktier.get("elle_quest_req")
            and str(crm.get("faction") or "None").strip().lower() in ("", "none")
            and not has_kuudra_clears
        ):
            _add_hard("elle_quest", "Requires completing Elle's Crimson Isle intro quest and joining a faction")
        if best_rep < ktier["rep_req"]:
            _add_hard("reputation", f"Faction Rep {best_rep:,} < required {ktier['rep_req']:,} for {ktier['name']} Kuudra")
        if combat_lvl < ktier["combat_armor_req"]:
            _add_hard("combat_level", f"Combat Lv {combat_lvl} < Combat {ktier['combat_armor_req']} Kuudra armor gate")
        mp_req = ktier["mp_rec"]
        stars_req = 5 if ktier["rep_req"] >= 3_000 else 0
        hpb_req = 10
        pet_lvl_req = 90
        if ironman:
            ironman_notes.append(
                "Ironman Kuudra: farm Nether Stars from Crimson Isle bosses and craft Emissary keys with Enchanted Mycelium/Red Sand."
            )
    else:
        raise ValueError(f"Unsupported readiness target_kind {target_kind!r}; expected dungeon|slayer|kuudra")

    # Soft checks (MP, Pet, Stars, HPB, Enchants, Reforges)
    checks["mp_req"] = mp_req
    if mp_req > 0 and mp < mp_req:
        msg = f"Magical Power {mp} < recommended {mp_req} MP"
        if mp < mp_req * 0.65:
            _add_hard("mp", msg)
        else:
            _add_soft("mp", msg)

    if kind != "slayer" or not target_id.lower().startswith("vampire"):
        pet = scan["best_combat_pet"]
        if pet is None:
            _add_soft("pet", "No Epic/Legendary combat or EHP pet detected")
        elif pet["tier"] in ("COMMON", "UNCOMMON") or pet["level"] < pet_lvl_req:
            _add_soft("pet", f"Best combat pet {pet['tier'].title()} {pet['type']} Lv {pet['level']} < Lv {pet_lvl_req} Epic+")

        if stars_req > 0 and (scan["min_equipped_stars"] < stars_req or scan["max_weapon_stars"] < stars_req):
            _add_soft(
                "stars",
                f"Gear stars (armor {scan['min_equipped_stars']}*, weapon {scan['max_weapon_stars']}*) < {stars_req}*",
            )
        if hpb_req > 0 and (scan["min_equipped_hpb"] < hpb_req or scan["max_weapon_hpb"] < hpb_req):
            _add_soft(
                "hpb",
                f"Hot Potato Books (armor {scan['min_equipped_hpb']}, weapon {scan['max_weapon_hpb']}) < {hpb_req}",
            )
        if not scan["has_armor_enchants"] or not scan["has_weapon_enchants"]:
            _add_soft("enchants", "Missing core armor (Growth/Protection) or weapon combat enchants")
        if not scan["has_armor_reforge"] or not scan["has_weapon_reforge"]:
            _add_soft("reforge", "Missing combat reforges on armor or weapon")

    all_gaps = hard_gaps + soft_gaps
    requirements_met = len(hard_gaps) == 0
    if not requirements_met or len(soft_gaps) >= 3:
        status = "UNDERGEARED"
    elif len(soft_gaps) >= 1:
        status = "BORDERLINE"
    else:
        status = "READY"

    return {
        "status": status,
        "advisory_only": True,
        "target_kind": kind,
        "target_id": target_id,
        "target_label": target_label,
        "ironman": bool(ironman),
        "requirements_met": requirements_met,
        "gaps": all_gaps,
        "gap_codes": list(dict.fromkeys(gap_codes)),
        "checks": checks,
        "ironman_notes": ironman_notes,
    }


# ---------------------------------------------------------------------------
# Crimson Isle Inspect
# ---------------------------------------------------------------------------


def build_crimson_inspect(
    detail: dict | None,
    prices: Any = None,
    *,
    ironman: bool = False,
    instance_dir: Path | None = None,
) -> dict[str, Any]:
    """Build structured Crimson Isle inspect state (Rep, Kuudra, Matriarch, Dojo, Abiphone, Daily Quests)."""
    catalog = load_combat_catalog(instance_dir)
    d = detail if isinstance(detail, dict) else {}
    crm = d.get("crimson") if isinstance(d.get("crimson"), dict) else {}
    misc = d.get("misc") if isinstance(d.get("misc"), dict) else {}
    combat_lvl = _extract_combat_level(d)

    faction = str(crm.get("faction") or "None").strip() or "None"
    mage_rep = _safe_nonneg_int(crm.get("mage_rep"), 0)
    barbarian_rep = _safe_nonneg_int(crm.get("barbarian_rep"), 0)
    if faction.upper().startswith("MAGE"):
        active_rep = mage_rep
        faction_mat_id = "ENCHANTED_MYCELIUM"
    elif faction.upper().startswith("BARB"):
        active_rep = barbarian_rep
        faction_mat_id = "ENCHANTED_RED_SAND"
    else:
        active_rep = max(mage_rep, barbarian_rep)
        faction_mat_id = "ENCHANTED_MYCELIUM"

    # Kuudra completions & Emissary key gates
    raw_kuudra = crm.get("kuudra_tiers") if isinstance(crm.get("kuudra_tiers"), dict) else crm.get("kuudra")
    kuudra_map = raw_kuudra if isinstance(raw_kuudra, dict) else {}
    kuudra_rows: list[dict[str, Any]] = []
    for kt in KUUDRA_TIERS_028:
        comp = _safe_nonneg_int(kuudra_map.get(kt["api_key"], kuudra_map.get(kt["id"])), 0)
        rep_met = active_rep >= kt["rep_req"]
        combat_met = combat_lvl >= kt["combat_armor_req"]
        mat_cost, mat_src = _safe_buy_value(prices, faction_mat_id, ironman=ironman)
        star_cost, star_src = _safe_buy_value(prices, "NETHER_STAR", ironman=ironman)
        if not ironman and mat_cost is not None and star_cost is not None:
            key_total_cost: float | None = kt["key_coins"] + kt["faction_mat_qty"] * mat_cost + kt["nether_stars"] * star_cost
        else:
            key_total_cost = None
        kuudra_rows.append(
            {
                "id": kt["id"],
                "name": kt["name"],
                "key_id": kt["key_id"],
                "completions": comp,
                "rep_req": kt["rep_req"],
                "rep_met": rep_met,
                "elle_quest_req": kt["elle_quest_req"],
                "combat_armor_req": kt["combat_armor_req"],
                "combat_met": combat_met,
                "unlocked": rep_met and combat_met,
                "key_coins": kt["key_coins"],
                "faction_material": faction_mat_id,
                "faction_material_qty": kt["faction_mat_qty"],
                "nether_stars": kt["nether_stars"],
                "key_total_cost": key_total_cost,
                "price_source": mat_src if key_total_cost is not None else ("ironman" if ironman else "missing"),
            }
        )

    # Matriarch (3 Heavy Pearls / 24h)
    raw_mat = crm.get("matriarch") if isinstance(crm.get("matriarch"), dict) else {}
    pearls_collected = _safe_nonneg_int(raw_mat.get("pearls_collected"), 0)
    pearl_sell, pearl_src = _safe_sell_value(prices, "HEAVY_PEARL", ironman=ironman)
    daily_bz_profit = (pearl_sell * HEAVY_PEARL_DAILY_LIMIT) if (not ironman and pearl_sell is not None) else None
    if ironman:
        matriarch_reminder = HEAVY_PEARL_IRONMAN_REMINDER
    elif daily_bz_profit is not None:
        matriarch_reminder = (
            f"{sb_prices.fmt_coins(daily_bz_profit)}/day via Bazaar "
            "(3 Heavy Pearls/24h + Perfume reset)"
        )
    else:
        matriarch_reminder = HEAVY_PEARL_NORMAL_REMINDER

    # Dojo 7-test breakdown & weakest-link gap to 7,000 Black Belt
    raw_dojo_tests = crm.get("dojo_tests") if isinstance(crm.get("dojo_tests"), dict) else {}
    parsed_dojo_scores: dict[str, dict[str, int]] = {}
    for dk, dv in raw_dojo_tests.items():
        canon_k = _DOJO_NAME_TO_KEY.get(str(dk).strip().lower())
        if canon_k and isinstance(dv, dict):
            parsed_dojo_scores[canon_k] = {
                "points": _safe_nonneg_int(dv.get("points"), 0),
                "time": _safe_nonneg_int(dv.get("time"), 0),
            }
    dojo_rows: list[dict[str, Any]] = []
    for t in DOJO_TESTS:
        sc = parsed_dojo_scores.get(t["key"], {"points": 0, "time": 0})
        pts = sc["points"]
        dojo_rows.append(
            {
                "key": t["key"],
                "name": t["name"],
                "points": pts,
                "time": sc["time"],
                "gap_to_1000": max(0, 1_000 - pts),
                "tip": t["tip"],
            }
        )
    sum_tests = sum(r["points"] for r in dojo_rows)
    total_dojo = max(sum_tests, _safe_nonneg_int(crm.get("dojo_score"), 0)) if not parsed_dojo_scores else sum_tests
    points_to_black_belt = max(0, DOJO_BLACK_BELT_SCORE - total_dojo)
    weakest_tests = sorted(dojo_rows, key=lambda r: (r["points"], r["name"]))

    # Abiphone contacts diff (neurepo/constants/abiphone.json = 87 contacts)
    raw_active = misc.get("abiphone_active_contacts")
    active_list = [str(x) for x in raw_active if str(x).strip()] if isinstance(raw_active, (list, tuple, set)) else []
    active_norms = {_norm_contact_token(x) for x in active_list}
    abi_catalog = catalog["abiphone"]
    total_catalog_contacts = len(abi_catalog) if abi_catalog else ABIPHONE_CATALOG_FALLBACK_COUNT
    missing_contacts: list[dict[str, Any]] = []
    matched_count = 0
    for cname, centry in sorted(abi_catalog.items()):
        tokens = {
            _norm_contact_token(cname),
            _norm_contact_token(centry.get("id")),
            *(_norm_contact_token(cn) for cn in (centry.get("call_names") or [])),
        }
        tokens.discard("")
        if tokens & active_norms:
            matched_count += 1
        else:
            missing_contacts.append(
                {
                    "name": cname,
                    "id": centry.get("id", ""),
                    "island": centry.get("island", "unknown"),
                    "requirement": centry.get("requirement") or [],
                }
            )
    active_count = len(active_list) if active_list else _safe_nonneg_int(misc.get("abiphone_contacts"), 0)
    if not active_list:
        missing_count = max(0, total_catalog_contacts - active_count)
    elif abi_catalog:
        missing_count = len(missing_contacts)
    else:
        missing_count = max(0, total_catalog_contacts - active_count)
    missing_contacts.sort(key=lambda c: (0 if c["island"] == "crimson_isle" else 1, c["island"], c["name"]))

    # SkyHanni crimsonIsle daily quests & minibosses
    uuid, profile_name, _ = _extract_identity(d)
    sh_ci = (
        mc_local.read_skyhanni_profile_section(instance_dir, uuid, profile_name, "crimsonIsle")
        if instance_dir is not None and uuid and profile_name
        else {}
    )
    if not isinstance(sh_ci, dict):
        sh_ci = {}
    sh_quests = [str(q) for q in (sh_ci.get("quests") or []) if str(q).strip()] if isinstance(sh_ci.get("quests"), list) else []
    sh_minibosses = [
        str(m) for m in (sh_ci.get("miniBossesDoneToday") or []) if str(m).strip()
    ] if isinstance(sh_ci.get("miniBossesDoneToday"), list) else []
    sh_kuudra_done = [
        str(k) for k in (sh_ci.get("kuudraTiersDone") or []) if str(k).strip()
    ] if isinstance(sh_ci.get("kuudraTiersDone"), list) else []

    early_profile = combat_lvl < 22 and active_rep == 0 and total_dojo == 0
    unlock_checklist = list(_LOCKED_CRIMSON_CHECKLIST) if early_profile else []

    return {
        "ironman": bool(ironman),
        "combat_level": combat_lvl,
        "early_profile": early_profile,
        "unlock_checklist": unlock_checklist,
        "faction": faction,
        "mage_rep": mage_rep,
        "barbarian_rep": barbarian_rep,
        "active_rep": active_rep,
        "kuudra": {
            "tiers": kuudra_rows,
            "skyhanni_done_today": sh_kuudra_done,
        },
        "matriarch": {
            "pearls_collected": pearls_collected,
            "daily_limit": HEAVY_PEARL_DAILY_LIMIT,
            "last_attempt": _safe_nonneg_int(raw_mat.get("last_attempt"), 0),
            "heavy_pearl_sell_price": pearl_sell,
            "daily_bz_profit": daily_bz_profit,
            "price_source": pearl_src if daily_bz_profit is not None else ("ironman" if ironman else "missing"),
            "reminder": matriarch_reminder,
        },
        "dojo": {
            "total_score": total_dojo,
            "black_belt_target": DOJO_BLACK_BELT_SCORE,
            "points_to_black_belt": points_to_black_belt,
            "black_belt_unlocked": total_dojo >= DOJO_BLACK_BELT_SCORE,
            "tests": dojo_rows,
            "weakest_tests": weakest_tests,
        },
        "abiphone": {
            "active_count": active_count,
            "matched_catalog_count": matched_count,
            "total_catalog_contacts": total_catalog_contacts,
            "missing_count": missing_count,
            "missing_contacts": missing_contacts,
        },
        "daily_quests": {
            "api_quests": crm.get("quests") if isinstance(crm.get("quests"), dict) else {},
            "skyhanni_quests": sh_quests,
            "minibosses_done_today": sh_minibosses,
        },
        "trophy_fish_summary": {
            "total": _safe_nonneg_int(crm.get("trophy_fish_total"), 0),
            "unique": _safe_nonneg_int(crm.get("trophy_fish_unique"), 0),
        },
        "catalog_sources": list(catalog["sources"]),
    }


def format_crimson_inspect(insp: dict[str, Any], flt: str | None = None) -> str:
    """Format Crimson Isle inspect output for CLI display."""
    mode_tag = "IRONMAN" if insp.get("ironman") else "NORMAL"
    flt_low = flt.lower() if flt else None
    lines: list[str] = [
        f"=== Crimson Isle ({mode_tag} | Combat Lv {insp.get('combat_level', 0)} | "
        f"Faction: {insp.get('faction', 'None')} | Mage Rep: {insp.get('mage_rep', 0):,} | "
        f"Barbarian Rep: {insp.get('barbarian_rep', 0):,}) ==="
    ]
    if insp.get("unlock_checklist"):
        lines.append("Crimson Isle Unlock Checklist:")
        for step in insp["unlock_checklist"]:
            lines.append(f"  - {step}")

    mat = insp.get("matriarch") or {}
    bz_str = (
        f" | Live BZ x3: {sb_prices.fmt_coins(mat.get('daily_bz_profit'))}"
        if mat.get("daily_bz_profit") is not None
        else ""
    )
    lines.append(
        f"Matriarch: {mat.get('pearls_collected', 0)} pearls collected | "
        f"{mat.get('daily_limit', 3)}/24h -> {mat.get('reminder', '')}{bz_str}"
    )

    dojo = insp.get("dojo") or {}
    lines.append(
        f"Dojo: {dojo.get('total_score', 0):,} / {dojo.get('black_belt_target', 7000):,} Black Belt "
        f"(Gap: {dojo.get('points_to_black_belt', 0):,})"
    )
    for dt in dojo.get("weakest_tests") or []:
        if flt_low and flt_low not in f"{dt.get('name', '')} {dt.get('key', '')}".lower():
            continue
        lines.append(f"  - {dt['name']} ({dt['key']}): {dt['points']:,} pts (to 1k: {dt['gap_to_1000']:,}) — {dt['tip']}")

    kuudra = insp.get("kuudra") or {}
    lines.append("Kuudra Tiers & Emissary Key Gates:")
    for kt in kuudra.get("tiers") or []:
        if flt_low and flt_low not in f"{kt['name']} {kt['id']} kuudra".lower():
            continue
        gate = "UNLOCKED" if kt["unlocked"] else "LOCKED"
        cost_part = f" | Key Est: {sb_prices.fmt_coins(kt['key_total_cost'])}" if kt.get("key_total_cost") is not None else ""
        lines.append(
            f"  - {kt['name']} [{gate}]: {kt['completions']:,} clears | Rep>={kt['rep_req']:,} | "
            f"Armor Combat>={kt['combat_armor_req']} | Key: {sb_prices.fmt_coins(kt['key_coins'])} + "
            f"{kt['faction_material_qty']}x {kt['faction_material']} + {kt['nether_stars']}x Nether Star{cost_part}"
        )

    abi = insp.get("abiphone") or {}
    lines.append(
        f"Abiphone Contacts: {abi.get('active_count', 0)} active / {abi.get('total_catalog_contacts', 87)} total "
        f"({abi.get('missing_count', 0)} missing)"
    )
    missing_list = [
        c for c in (abi.get("missing_contacts") or [])
        if not flt_low or flt_low in f"{c['name']} {c['island']}".lower()
    ]
    for mc in missing_list[:10]:
        req_str = "; ".join(mc.get("requirement") or []) or "No Requirement"
        lines.append(f"  - Missing: {mc['name']} [{mc['island']}] ({req_str})")

    dq = insp.get("daily_quests") or {}
    if dq.get("skyhanni_quests") or dq.get("minibosses_done_today"):
        lines.append(
            f"SkyHanni Daily Telemetry: Quests={dq.get('skyhanni_quests') or 'None'} | "
            f"Minibosses Today={dq.get('minibosses_done_today') or 'None'}"
        )
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Dungeon RNG Meter & EV Planner
# ---------------------------------------------------------------------------


def _extract_api_dungeon_meter(detail: dict | None, floor: str) -> tuple[str | None, int | None]:
    if not isinstance(detail, dict):
        return (None, None)
    cbt = detail.get("combat") if isinstance(detail.get("combat"), dict) else {}
    dng = cbt.get("dungeons") if isinstance(cbt.get("dungeons"), dict) else {}
    rm = dng.get("rng_meter") if isinstance(dng.get("rng_meter"), dict) else {}
    bucket_key = "master_catacombs" if floor.startswith("M") else "catacombs"
    floor_num = floor.lstrip("FM")
    bucket = rm.get(bucket_key) if isinstance(rm.get(bucket_key), dict) else {}
    entry = bucket.get(floor) or bucket.get(floor_num) or rm.get(floor)
    if not isinstance(entry, dict):
        return (None, None)
    sel = str(entry.get("selected_drop") or "").strip() or None
    xp_raw = entry.get("stored_xp", entry.get("xp", entry.get("meter_xp")))
    xp = _safe_nonneg_int(xp_raw, 0) if xp_raw is not None and not isinstance(xp_raw, bool) else None
    return (sel, xp)


def _choose_default_dungeon_floor(detail: dict | None) -> str:
    if not isinstance(detail, dict):
        return "F7"
    cbt = detail.get("combat") if isinstance(detail.get("combat"), dict) else {}
    for candidate in reversed(DUNGEON_FLOORS_ORDER):
        sel, xp = _extract_api_dungeon_meter(detail, candidate)
        if sel or (xp is not None and xp > 0):
            return candidate
    m_comps = ((cbt.get("master_catacombs") or {}).get("floor_completions") if isinstance(cbt.get("master_catacombs"), dict) else None) or {}
    for n in range(7, 0, -1):
        if _safe_nonneg_int(m_comps.get(str(n)), 0) > 0:
            return f"M{n}"
    f_comps = cbt.get("floor_completions") if isinstance(cbt.get("floor_completions"), dict) else {}
    for n in range(7, 0, -1):
        if _safe_nonneg_int(f_comps.get(str(n)), 0) > 0:
            return f"F{n}"
    return "F7"


def compute_dungeon_plan(
    detail: dict | None,
    prices: Any,
    *,
    floor: str | None = None,
    stored_xp: int | None = None,
    target: str | None = None,
    ironman: bool = False,
    buy_mode: str = "instant",
    top: int = 12,
    instance_dir: Path | None = None,
) -> dict[str, Any]:
    """Plan Dungeon RNG Meter EV + S+/S runs remaining alongside advisory readiness."""
    if buy_mode not in ("instant", "order"):
        raise ValueError(f"Unsupported buy_mode {buy_mode!r}")
    if top is None or isinstance(top, bool) or not isinstance(top, int) or top < 0:
        raise ValueError(f"top must be >= 0, got {top!r}")
    if stored_xp is not None:
        if isinstance(stored_xp, bool) or not isinstance(stored_xp, int) or stored_xp < 0:
            raise ValueError(f"stored_xp must be >= 0, got {stored_xp!r}")

    catalog = load_combat_catalog(instance_dir)
    norm_floor = _normalize_dungeon_floor(floor) if floor is not None else _choose_default_dungeon_floor(detail)
    readiness = evaluate_readiness(detail, "dungeon", norm_floor, ironman=ironman)

    api_selected, api_stored_xp = _extract_api_dungeon_meter(detail, norm_floor)
    if stored_xp is not None:
        effective_stored_xp = stored_xp
        meter_source = "override"
    elif api_stored_xp is not None or api_selected is not None:
        effective_stored_xp = api_stored_xp or 0
        meter_source = "api"
    else:
        effective_stored_xp = 0
        meter_source = "fallback_best_ev"

    floor_drops = (catalog["rngscore"].get("catacombs") or {}).get(norm_floor) or {}
    rows: list[dict[str, Any]] = []
    for item_id, meter_score in floor_drops.items():
        if meter_score <= 0:
            continue
        sell_val, price_src = _safe_sell_value(prices, item_id, ironman=ironman)
        coins_per_xp = (sell_val / meter_score) if sell_val is not None else None
        ev_s_plus = (coins_per_xp * DUNGEON_S_PLUS_SCORE) if coins_per_xp is not None else None
        ev_s = (coins_per_xp * DUNGEON_S_SCORE) if coins_per_xp is not None else None
        rem_xp = max(0, meter_score - effective_stored_xp)
        rows.append(
            {
                "item_id": item_id,
                "meter_score": meter_score,
                "stored_xp": effective_stored_xp,
                "remaining_xp": rem_xp,
                "progress_pct": round(min(100.0, (effective_stored_xp / meter_score) * 100.0), 1),
                "runs_s_plus": math.ceil(rem_xp / DUNGEON_S_PLUS_SCORE),
                "runs_s": math.ceil(rem_xp / DUNGEON_S_SCORE),
                "sell_value": sell_val,
                "price_source": price_src,
                "coins_per_xp": coins_per_xp,
                "ev_per_s_plus_run": ev_s_plus,
                "ev_per_s_run": ev_s,
            }
        )

    rows.sort(
        key=lambda r: (
            -(r["coins_per_xp"] if r["coins_per_xp"] is not None else -1.0),
            -r["meter_score"],
            r["item_id"],
        )
    )
    best_ev = next(
        (r for r in rows if not r.get("redemption_disabled_028")),
        rows[0] if rows else None,
    )

    target_row: dict[str, Any] | None = None
    target_query = str(target or api_selected or "").strip()
    if target_query:
        q_up = target_query.upper()
        target_row = next((r for r in rows if r["item_id"].upper() == q_up), None)
        if target_row is None:
            target_row = next((r for r in rows if q_up in r["item_id"].upper()), None)

    uuid, _, profile_id = _extract_identity(detail)
    splits = (
        mc_local.read_skyblocker_dungeon_splits(instance_dir, uuid, profile_id)
        if instance_dir is not None and uuid and profile_id
        else {}
    )
    floor_splits = splits.get(norm_floor, {}) if isinstance(splits, dict) else {}

    shown_rows = rows if top == 0 else rows[:top]
    return {
        "command": "dungeon-plan",
        "floor": norm_floor,
        "ironman": bool(ironman),
        "buy_mode": buy_mode,
        "meter_source": meter_source,
        "selected_drop": target_row["item_id"] if target_row else api_selected,
        "stored_xp": effective_stored_xp,
        "s_plus_score_rate": DUNGEON_S_PLUS_SCORE,
        "s_score_rate": DUNGEON_S_SCORE,
        "readiness": readiness,
        "best_ev": best_ev,
        "target_row": target_row,
        "total_rows": len(rows),
        "rows": shown_rows,
        "skyblocker_splits": floor_splits,
        "catalog_sources": list(catalog["sources"]),
    }


def format_dungeon_plan(res: dict[str, Any]) -> str:
    """Format Dungeon RNG Meter & Advisory Readiness output."""
    rdy = res.get("readiness") or {}
    mode_tag = "IRONMAN" if res.get("ironman") else "NORMAL"
    lines: list[str] = [
        f"=== Dungeon RNG Plan ({res.get('floor', 'F7')} | {mode_tag} | Meter: {res.get('stored_xp', 0):,} XP [{res.get('meter_source', 'fallback')}]) ===",
        f"Advisory Readiness [{rdy.get('status', 'UNKNOWN')}]: {rdy.get('target_label', res.get('floor', 'F7'))} "
        f"(Cata {rdy.get('checks', {}).get('catacombs_level', 0)} | MP {rdy.get('checks', {}).get('mp', 0)})",
    ]
    if rdy.get("gaps"):
        lines.append("  Readiness Gaps (advisory only, RNG EV still shown):")
        for g in rdy["gaps"]:
            lines.append(f"    - {g}")
    for note in rdy.get("ironman_notes") or []:
        lines.append(f"  Ironman Note: {note}")

    tgt = res.get("target_row")
    if tgt:
        ev_str = f" | Gross EV/S+: {sb_prices.fmt_coins(tgt['ev_per_s_plus_run'])}" if tgt.get("ev_per_s_plus_run") is not None else ""
        lines.append(
            f"Target Drop: {tgt['item_id']} ({tgt['progress_pct']}% | {tgt['remaining_xp']:,} XP left -> "
            f"{tgt['runs_s_plus']} S+ / {tgt['runs_s']} S runs{ev_str})"
        )

    lines.append(f"RNG Meter Gross Drop EV Table (chest cost not subtracted; {len(res.get('rows') or [])}/{res.get('total_rows', 0)} shown):")
    for idx, r in enumerate(res.get("rows") or [], start=1):
        val_part = (
            f" | Sell {sb_prices.fmt_coins(r['sell_value'])} | Gross EV/S+ {sb_prices.fmt_coins(r['ev_per_s_plus_run'])}"
            if r.get("sell_value") is not None
            else " | Ironman (coins N/A)"
        )
        lines.append(
            f"  {idx}. {r['item_id']}: {r['meter_score']:,} XP ({r['runs_s_plus']} S+ / {r['runs_s']} S left){val_part}"
        )
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Slayer RNG Meter, Aatrox Modifiers, & Sven T5 (0.28) Planner
# ---------------------------------------------------------------------------


def _parse_aatrox_modifiers(mayor_info: dict | None, aatrox_xp_mult: float) -> dict[str, Any]:
    """Detect Aatrox Mayor/Minister perks and return XP/cost multipliers."""
    if not isinstance(mayor_info, dict) or not mayor_info:
        return {"active": False, "xp_multiplier": 1.0, "cost_multiplier": 1.0, "perks": []}

    officials: list[dict[str, Any]] = []
    if isinstance(mayor_info.get("mayor"), dict):
        officials.append(mayor_info["mayor"])
    if isinstance(mayor_info.get("minister"), dict):
        officials.append(mayor_info["minister"])
    if not officials and (mayor_info.get("name") or mayor_info.get("id")):
        officials.append(mayor_info)

    active = False
    perk_names: list[str] = []
    xp_mult = 1.0
    cost_mult = 1.0

    for off in officials:
        name = str(off.get("name") or off.get("id") or "").strip().lower()
        if name != "aatrox":
            continue
        active = True
        raw_perks = off.get("perks") if isinstance(off.get("perks"), list) else []
        if not raw_perks and isinstance(off.get("perk"), dict):
            raw_perks = [off["perk"]]
        for pk in raw_perks:
            if isinstance(pk, dict):
                pname = str(pk.get("name") or pk.get("id") or "").strip()
                pdesc = str(pk.get("description") or "").strip()
            else:
                pname = str(pk or "").strip()
                pdesc = ""
            combo = f"{pname} {pdesc}".replace("_", " ").lower()
            if pname:
                perk_names.append(pname)
            if "slayer xp" in combo or "more slayer" in combo:
                xp_mult = max(xp_mult, aatrox_xp_mult)
            if "slashed pricing" in combo or "half price" in combo or "slayer quest cost" in combo:
                cost_mult = min(cost_mult, 0.5)
        if not raw_perks:
            xp_mult = aatrox_xp_mult
            cost_mult = 0.5

    return {
        "active": active,
        "xp_multiplier": xp_mult,
        "cost_multiplier": cost_mult,
        "perks": perk_names,
    }


def _choose_default_slayer_boss(detail: dict | None, sbapi_slayer: dict[str, Any]) -> str:
    if isinstance(detail, dict):
        cbt = detail.get("combat") if isinstance(detail.get("combat"), dict) else {}
        active_q = cbt.get("active_slayer_quest") if isinstance(cbt.get("active_slayer_quest"), dict) else {}
        qtype = str(active_q.get("type") or "").strip().lower()
        if qtype in _SLAYER_ALIASES:
            return _SLAYER_ALIASES[qtype]
    if sbapi_slayer:
        best_boss = None
        best_xp = -1
        for bkey, binfo in SLAYER_BOSSES.items():
            entry = sbapi_slayer.get(binfo["sbapi_key"])
            if isinstance(entry, dict):
                mxp = _safe_nonneg_int(entry.get("meter_xp"), 0)
                if mxp > best_xp:
                    best_xp = mxp
                    best_boss = bkey
        if best_boss and best_xp > 0:
            return best_boss
    return "wolf"


def compute_slayer_plan(
    detail: dict | None,
    prices: Any,
    *,
    boss: str | None = None,
    stored_xp: int | None = None,
    target: str | None = None,
    mayor_info: dict | None = None,
    ironman: bool = False,
    buy_mode: str = "instant",
    top: int = 12,
    instance_dir: Path | None = None,
) -> dict[str, Any]:
    """Plan Slayer RNG Meter EV + kills remaining, merging SkyBlockAPI/SkyHanni, Aatrox, and Sven T5 (0.28)."""
    if buy_mode not in ("instant", "order"):
        raise ValueError(f"Unsupported buy_mode {buy_mode!r}")
    if top is None or isinstance(top, bool) or not isinstance(top, int) or top < 0:
        raise ValueError(f"top must be >= 0, got {top!r}")
    if stored_xp is not None:
        if isinstance(stored_xp, bool) or not isinstance(stored_xp, int) or stored_xp < 0:
            raise ValueError(f"stored_xp must be >= 0, got {stored_xp!r}")

    catalog = load_combat_catalog(instance_dir)
    uuid, profile_name, _ = _extract_identity(detail)

    sbapi_slayer = (
        mc_local.read_skyblockapi_slayer(instance_dir, uuid, profile_name)
        if instance_dir is not None and uuid and profile_name
        else {}
    )
    if not isinstance(sbapi_slayer, dict):
        sbapi_slayer = {}

    if boss is not None:
        boss_key, selected_tier = _parse_slayer_target(boss)
    else:
        boss_key = _choose_default_slayer_boss(detail, sbapi_slayer)
        selected_tier = catalog["slayers"][boss_key]["max_tier"]

    binfo = catalog["slayers"][boss_key]
    readiness = evaluate_readiness(detail, "slayer", f"{boss_key}_t{selected_tier}", ironman=ironman)

    sh_rng_map = (
        mc_local.read_skyhanni_profile_section(instance_dir, uuid, profile_name, "slayerRngMeter")
        if instance_dir is not None and uuid and profile_name
        else {}
    )
    sh_profit_map = (
        mc_local.read_skyhanni_profile_section(instance_dir, uuid, profile_name, "slayerProfitData")
        if instance_dir is not None and uuid and profile_name
        else {}
    )

    sh_entry = sh_rng_map.get(binfo["display"]) if isinstance(sh_rng_map, dict) else None
    sh_meter_xp = _safe_nonneg_int(sh_entry.get("currentMeter"), -1) if isinstance(sh_entry, dict) and sh_entry.get("currentMeter") is not None else -1
    sh_goal_needed = _safe_nonneg_int(sh_entry.get("goalNeeded"), 0) if isinstance(sh_entry, dict) else 0
    sh_item_goal = str(sh_entry.get("itemGoal") or "").strip() if isinstance(sh_entry, dict) else ""

    sbapi_entry = sbapi_slayer.get(binfo["sbapi_key"])
    sbapi_meter_xp = (
        _safe_nonneg_int(sbapi_entry.get("meter_xp"), -1)
        if isinstance(sbapi_entry, dict) and sbapi_entry.get("meter_xp") is not None
        else -1
    )

    if stored_xp is not None:
        effective_stored_xp = stored_xp
        meter_source = "override"
    elif sbapi_meter_xp >= 0:
        effective_stored_xp = sbapi_meter_xp
        meter_source = "skyblockapi"
    elif sh_meter_xp >= 0:
        effective_stored_xp = sh_meter_xp
        meter_source = "skyhanni"
    else:
        effective_stored_xp = 0
        meter_source = "default"

    eff_mayor = mayor_info
    if eff_mayor is None and instance_dir is not None:
        eff_mayor = mc_local.read_skyblockapi_election(instance_dir)
    aatrox = _parse_aatrox_modifiers(eff_mayor, catalog["aatrox_xp_mult"])

    base_spawn_cost = binfo["spawn_costs"].get(selected_tier, 50_000)
    base_slayer_xp = binfo["xp_gains"].get(selected_tier, 500)
    effective_spawn_cost = int(round(base_spawn_cost * aatrox["cost_multiplier"]))
    effective_slayer_xp = max(1, int(round(base_slayer_xp * aatrox["xp_multiplier"])))

    slayer_drops = (catalog["rngscore"].get("slayer") or {}).get(binfo["display"]) or {}
    rows: list[dict[str, Any]] = []
    for item_id, meter_score in slayer_drops.items():
        if meter_score <= 0:
            continue
        sell_val, price_src = _safe_sell_value(prices, item_id, ironman=ironman)
        rem_xp = max(0, meter_score - effective_stored_xp)
        bosses_left = math.ceil(rem_xp / effective_slayer_xp)
        coins_per_xp = (sell_val / meter_score) if sell_val is not None else None
        ev_per_boss = (coins_per_xp * effective_slayer_xp) if coins_per_xp is not None else None
        net_ev_per_boss = (ev_per_boss - effective_spawn_cost) if ev_per_boss is not None else None
        is_sven_t5_chase = boss_key == "wolf" and item_id in SVEN_T5_CHASE_DROPS_028
        rows.append(
            {
                "item_id": item_id,
                "meter_score": meter_score,
                "stored_xp": effective_stored_xp,
                "remaining_xp": rem_xp,
                "progress_pct": round(min(100.0, (effective_stored_xp / meter_score) * 100.0), 1),
                "bosses_to_fill": bosses_left,
                "spawn_cost_to_fill": bosses_left * effective_spawn_cost,
                "sell_value": sell_val,
                "price_source": price_src,
                "coins_per_xp": coins_per_xp,
                "ev_per_boss": ev_per_boss,
                "net_ev_per_boss": net_ev_per_boss,
                "t5_chase_drop_028": is_sven_t5_chase,
                "redemption_disabled_028": is_sven_t5_chase,
            }
        )

    rows.sort(
        key=lambda r: (
            -(r["coins_per_xp"] if r["coins_per_xp"] is not None else -1.0),
            -r["meter_score"],
            r["item_id"],
        )
    )
    best_ev = next(
        (r for r in rows if not r.get("redemption_disabled_028")),
        rows[0] if rows else None,
    )

    target_row: dict[str, Any] | None = None
    target_query = str(target or (sh_item_goal if sh_item_goal and sh_item_goal != "?" else "")).strip()
    if target_query:
        q_norm = re.sub(r"[^a-z0-9]+", "", target_query.lower())
        if q_norm:
            target_row = next((r for r in rows if re.sub(r"[^a-z0-9]+", "", r["item_id"].lower()) == q_norm), None)
            if target_row is None:
                target_row = next((r for r in rows if q_norm in re.sub(r"[^a-z0-9]+", "", r["item_id"].lower())), None)

    profit_summary: dict[str, dict[str, Any]] = {}
    if isinstance(sh_profit_map, dict):
        for tk, tv in sh_profit_map.items():
            if binfo["display"].lower() in str(tk).lower() and isinstance(tv, dict):
                profit_summary[str(tk)] = {
                    "completed_count": _safe_nonneg_int(tv.get("slayerCompletedCount", tv.get("completedCount")), 0),
                    "spawn_cost": _safe_nonneg_float(tv.get("slayerSpawnCost", tv.get("spawnCost")), 0.0),
                }

    shown_rows = rows if top == 0 else rows[:top]
    return {
        "command": "slayer-plan",
        "boss": boss_key,
        "boss_display": binfo["display"],
        "tier": selected_tier,
        "ironman": bool(ironman),
        "buy_mode": buy_mode,
        "meter_source": meter_source,
        "stored_xp": effective_stored_xp,
        "base_spawn_cost": base_spawn_cost,
        "base_slayer_xp": base_slayer_xp,
        "effective_spawn_cost": effective_spawn_cost,
        "effective_slayer_xp": effective_slayer_xp,
        "aatrox": aatrox,
        "readiness": readiness,
        "skyhanni_meter": {
            "current_meter": sh_meter_xp if sh_meter_xp >= 0 else None,
            "goal_needed": sh_goal_needed if sh_goal_needed > 0 else None,
            "item_goal": sh_item_goal if sh_item_goal and sh_item_goal != "?" else None,
        },
        "skyhanni_profit_summary": profit_summary,
        "sven_t5_028": deepcopy(SVEN_T5_028) if boss_key == "wolf" else None,
        "best_ev": best_ev,
        "target_row": target_row,
        "total_rows": len(rows),
        "rows": shown_rows,
        "catalog_sources": list(catalog["sources"]),
    }


def format_slayer_plan(res: dict[str, Any]) -> str:
    """Format Slayer RNG Meter, Aatrox modifiers, Sven T5 0.28, and Advisory Readiness."""
    rdy = res.get("readiness") or {}
    mode_tag = "IRONMAN" if res.get("ironman") else "NORMAL"
    aatrox = res.get("aatrox") or {}
    aatrox_str = (
        f" | Aatrox ACTIVE (XP x{aatrox.get('xp_multiplier', 1.0):.2f}, Cost x{aatrox.get('cost_multiplier', 1.0):.2f})"
        if aatrox.get("active")
        else ""
    )
    lines: list[str] = [
        f"=== Slayer RNG Plan ({res.get('boss_display', '?')} T{res.get('tier', 4)} | {mode_tag} | "
        f"Meter: {res.get('stored_xp', 0):,} XP [{res.get('meter_source', 'default')}]{aatrox_str}) ===",
        f"Boss Economics: {res.get('effective_slayer_xp', 0):,} Slayer XP / kill | "
        f"Spawn Cost: {sb_prices.fmt_coins(res.get('effective_spawn_cost', 0))}",
        f"Advisory Readiness [{rdy.get('status', 'UNKNOWN')}]: {rdy.get('target_label', '')} "
        f"(Combat {rdy.get('checks', {}).get('combat_level', 0)} | MP {rdy.get('checks', {}).get('mp', 0)})",
    ]
    if rdy.get("gaps"):
        lines.append("  Readiness Gaps (advisory only, RNG EV still shown):")
        for g in rdy["gaps"]:
            lines.append(f"    - {g}")
    for note in rdy.get("ironman_notes") or []:
        lines.append(f"  Ironman Note: {note}")

    t5 = res.get("sven_t5_028")
    if isinstance(t5, dict):
        lines.append(
            f"0.28 Sven T5 Baseline: {t5['location']} | {t5['boss_hp']:,} HP | {t5['true_damage']} True DMG | "
            f"{t5['alpha_chiefs']} Alpha Chiefs | {t5['combat_xp_to_spawn']:,} Combat XP -> {t5['slayer_xp']:,} Slayer XP | "
            f"{sb_prices.fmt_coins(t5['spawn_cost'])} spawn"
        )
        lines.append(f"  Caveat: {t5['redemption_note']}")

    tgt = res.get("target_row")
    if tgt:
        lines.append(
            f"Target Drop: {tgt['item_id']} ({tgt['progress_pct']}% | {tgt['remaining_xp']:,} XP -> {tgt['bosses_to_fill']} bosses)"
        )

    lines.append(f"RNG Meter EV Table ({len(res.get('rows') or [])}/{res.get('total_rows', 0)} shown):")
    for idx, r in enumerate(res.get("rows") or [], start=1):
        flag = " [T5 chase: meter redemption disabled on 0.28]" if r.get("redemption_disabled_028") else ""
        val_part = (
            f" | Sell {sb_prices.fmt_coins(r['sell_value'])} | EV/boss {sb_prices.fmt_coins(r['ev_per_boss'])}"
            if r.get("sell_value") is not None
            else " | Ironman (coins N/A)"
        )
        lines.append(
            f"  {idx}. {r['item_id']}: {r['meter_score']:,} XP ({r['bosses_to_fill']} bosses){val_part}{flag}"
        )
    return "\n".join(lines)
