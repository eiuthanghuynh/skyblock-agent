#!/usr/bin/env python3
"""Pet leveling & Pet Score engine (NEU constants + Official SkyBlock Wiki 0.28)."""

from copy import deepcopy
import json
import math
import os
from pathlib import Path
import re
import sys
import tempfile
import time
import urllib.error
import urllib.request

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))
CACHE_DIR = TOOLS_DIR / ".cache"

import sb_prices  # noqa: E402

NEU_PETS_CONSTANTS_URL = (
    "https://raw.githubusercontent.com/NotEnoughUpdates/NotEnoughUpdates-REPO/"
    "master/constants/pets.json"
)
DEFAULT_PETS_CACHE_TTL = 86400
UA = "SkyblockAgent/2.0 (official public API CLI)"

RARITY_PET_SCORE: dict[str, int] = {
    "SPECIAL": 0,
    "VERY_SPECIAL": 0,
    "COMMON": 1,
    "UNCOMMON": 2,
    "RARE": 3,
    "EPIC": 4,
    "LEGENDARY": 5,
    "MYTHIC": 6,
    "DIVINE": 7,
}

PET_SCORE_MF_THRESHOLDS: list[tuple[int, int]] = [
    (10, 1),
    (25, 2),
    (50, 3),
    (75, 4),
    (100, 5),
    (130, 6),
    (175, 7),
    (225, 8),
    (275, 9),
    (325, 10),
    (375, 11),
    (450, 12),
    (500, 13),
]

DEFAULT_RARITY_OFFSET: dict[str, int] = {
    "COMMON": 0,
    "UNCOMMON": 6,
    "RARE": 11,
    "EPIC": 16,
    "LEGENDARY": 20,
    "MYTHIC": 20,
    "DIVINE": 20,
    "SPECIAL": 20,
    "VERY_SPECIAL": 20,
}

# Verified 119-step level curve from neurepo/constants/pets.json
DEFAULT_PET_LEVELS: list[int] = [
    100, 110, 120, 130, 145, 160, 175, 190, 210, 230,
    250, 275, 300, 330, 360, 400, 440, 490, 540, 600,
    660, 730, 800, 880, 960, 1050, 1150, 1260, 1380, 1510,
    1650, 1800, 1960, 2130, 2310, 2500, 2700, 2920, 3160, 3420,
    3700, 4000, 4350, 4750, 5200, 5700, 6300, 7000, 7800, 8700,
    9700, 10800, 12000, 13300, 14700, 16200, 17800, 19500, 21300, 23200,
    25200, 27400, 29800, 32400, 35200, 38200, 41400, 44800, 48400, 52200,
    56200, 60400, 64800, 69400, 74200, 79200, 84700, 90700, 97200, 104200,
    111700, 119700, 128200, 137200, 146700, 156700, 167700, 179700, 192700, 206700,
    221700, 237700, 254700, 272700, 291700, 311700, 333700, 357700, 383700, 411700,
    441700, 476700, 516700, 561700, 611700, 666700, 726700, 791700, 861700, 936700,
    1016700, 1101700, 1191700, 1286700, 1386700, 1496700, 1616700, 1746700, 1886700,
]

DEFAULT_CUSTOM_PET_LEVELING: dict[str, dict] = {
    "GOLDEN_DRAGON": {"type": 1, "pet_levels": [1_886_700] * 100, "max_level": 200},
    "JADE_DRAGON": {"type": 1, "pet_levels": [1_886_700] * 100, "max_level": 200},
    "ROSE_DRAGON": {"type": 1, "pet_levels": [1_886_700] * 100, "max_level": 200},
    "BINGO": {
        "rarity_offset": {
            "COMMON": 0,
            "UNCOMMON": 0,
            "RARE": 0,
            "EPIC": 0,
            "LEGENDARY": 0,
        }
    },
    "REINDEER": {"xp_multiplier": 2},
}

_EXCLUDED_MAX_BONUS_RARITIES = frozenset({"SPECIAL", "VERY_SPECIAL"})

PET_CATALOG_SCHEMA_VERSION: int = 1

PET_ID_ALIASES: dict[str, str] = {
    "IRON_GOLEM": "GOLEM",
    "FRACTURED_MONTEZUMA_SOUL": "MONTEZUMA",
}

WISP_FAMILY_IDS: frozenset[str] = frozenset(
    {"DROPLET_WISP", "FROST_WISP", "GLACIAL_WISP", "SUBZERO_WISP"}
)

SOULBOUND_PET_IDS: frozenset[str] = frozenset(
    {
        "BINGO",
        "EAGLE",
        "EERIE",
        "FRACTURED_MONTEZUMA_SOUL",
        "MONTEZUMA",
        "GOLD_GOLEM",
        "GRANDMA_WOLF",
        "KUUDRA",
        "RIFT_FERRET",
    }
)

NPC_PET_SOURCES: dict[tuple[str, str], dict] = {
    ("BEE", "COMMON"): {"coins": 50.0, "npc": "Bea (Hub)"},
    ("OWL", "LEGENDARY"): {"coins": 2_200_000.0, "npc": "Fann (Hub)"},
    ("GOLEM", "COMMON"): {"coins": None, "npc": "Golemsmith Gertrude"},
    ("COPPER_GOLEM", "COMMON"): {"coins": None, "npc": "Golemsmith Gertrude"},
}

GEORGE_TAMING_SACRIFICES: tuple[dict, ...] = (
    {
        "pet_id": "RIFT_FERRET",
        "min_rarity": "EPIC",
        "note": "RIFT / SOULBOUND: 3,000 Motes + 12 Riftwart Roots",
    },
    {"pet_id": "SLUG", "min_rarity": "EPIC", "note": None},
    {"pet_id": "SPIRIT", "min_rarity": "EPIC", "note": None},
    {"pet_id": "GIRAFFE", "min_rarity": "EPIC", "note": None},
    {"pet_id": "JELLYFISH", "min_rarity": "EPIC", "note": None},
    {"pet_id": "BAL", "min_rarity": "EPIC", "note": None},
    {"pet_id": "BABY_YETI", "min_rarity": "EPIC", "note": None},
    {"pet_id": "BLACK_CAT", "min_rarity": "LEGENDARY", "note": None},
    {"pet_id": "FROST_WISP", "min_rarity": "RARE", "note": None},
    {"pet_id": "ENDERMAN", "min_rarity": "MYTHIC", "note": None},
)

RARITY_INDEX_MAP: dict[int, str] = {
    0: "COMMON",
    1: "UNCOMMON",
    2: "RARE",
    3: "EPIC",
    4: "LEGENDARY",
    5: "MYTHIC",
    6: "DIVINE",
    7: "SPECIAL",
    8: "VERY_SPECIAL",
}

_RARITY_ORDER: dict[str, int] = {
    "COMMON": 0,
    "UNCOMMON": 1,
    "RARE": 2,
    "EPIC": 3,
    "LEGENDARY": 4,
    "MYTHIC": 5,
    "DIVINE": 6,
    "SPECIAL": 7,
    "VERY_SPECIAL": 8,
}
_LVL_TAG_RE = re.compile(r"\[Lvl\s+[^\]]+\]\s*", re.IGNORECASE)


def _builtin_pets_constants() -> dict:
    return {
        "pet_rarity_offset": dict(DEFAULT_RARITY_OFFSET),
        "pet_levels": list(DEFAULT_PET_LEVELS),
        "custom_pet_leveling": deepcopy(DEFAULT_CUSTOM_PET_LEVELING),
    }


def _is_valid_pets_constants(data: object) -> bool:
    if not isinstance(data, dict):
        return False
    levels = data.get("pet_levels")
    offsets = data.get("pet_rarity_offset")
    if not isinstance(levels, list) or not isinstance(offsets, dict) or not offsets:
        return False
    if not all(
        isinstance(v, (int, float))
        and not isinstance(v, bool)
        and math.isfinite(v)
        and v > 0
        for v in levels
    ):
        return False
    numeric_offsets = [
        int(v)
        for v in offsets.values()
        if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
    ]
    max_offset = max(numeric_offsets, default=20)
    if len(levels) < max(119, max_offset + 99):
        return False
    return True


def _read_json_safe(path: Path):
    if not path.is_file():
        return None
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            return json.load(handle)
    except (OSError, json.JSONDecodeError, ValueError):
        return None


def _write_json_atomic(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp"
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle)
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _default_fetch_json(url: str, timeout: int = 20):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def load_pet_leveling_constants(
    instance_dir: Path | str | None = None,
    *,
    cache_dir: Path | str | None = None,
    refresh: bool = False,
    fetcher=None,
    allow_network: bool = True,
) -> tuple[dict, bool]:
    """Load NEU pets.json from local neurepo, 24h cache, GitHub raw, or built-in fallback."""
    if instance_dir is not None:
        local_path = Path(instance_dir) / "skyhanni" / "neurepo" / "constants" / "pets.json"
        local_data = _read_json_safe(local_path)
        if _is_valid_pets_constants(local_data):
            return (local_data, True)

    cache_path = Path(cache_dir or CACHE_DIR) / "neu_pets_constants.json"
    if not refresh and cache_path.is_file():
        try:
            age = time.time() - cache_path.stat().st_mtime
        except OSError:
            age = DEFAULT_PETS_CACHE_TTL + 1
        if age < DEFAULT_PETS_CACHE_TTL:
            cached = _read_json_safe(cache_path)
            if _is_valid_pets_constants(cached):
                return (cached, True)

    if allow_network or fetcher is not None:
        fn = fetcher or _default_fetch_json
        try:
            remote_data = fn(NEU_PETS_CONSTANTS_URL)
        except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError, ValueError):
            remote_data = None
        if _is_valid_pets_constants(remote_data):
            _write_json_atomic(cache_path, remote_data)
            return (remote_data, True)

    stale = _read_json_safe(cache_path)
    if _is_valid_pets_constants(stale):
        return (stale, True)

    return (_builtin_pets_constants(), False)


def compute_pet_level(
    pet_type: str | None,
    tier: str | None,
    exp: float | int | None,
    pets_const: dict | None = None,
) -> tuple[int, int]:
    """Compute (level, max_level) for a pet given its type, rarity tier, and total XP."""
    const = pets_const if isinstance(pets_const, dict) and pets_const.get("pet_levels") else _builtin_pets_constants()
    pet_key = str(pet_type or "").strip().upper()
    tier_key = str(tier or "").strip().upper()

    try:
        exp_val = float(exp or 0.0)
    except (TypeError, ValueError):
        exp_val = 0.0
    if not math.isfinite(exp_val) or exp_val < 0.0:
        exp_val = 0.0

    pet_levels = const.get("pet_levels") or DEFAULT_PET_LEVELS
    rarity_offsets = const.get("pet_rarity_offset") or DEFAULT_RARITY_OFFSET
    custom_map = const.get("custom_pet_leveling") or {}
    custom_cfg = custom_map.get(pet_key) if isinstance(custom_map, dict) else None

    max_level = 100
    xp_multiplier = 1.0
    if isinstance(custom_cfg, dict):
        max_level = max(1, int(custom_cfg.get("max_level", 100) or 100))
        if isinstance(custom_cfg.get("rarity_offset"), dict):
            offset = int(custom_cfg["rarity_offset"].get(tier_key, 0) or 0)
        else:
            offset = int(rarity_offsets.get(tier_key, DEFAULT_RARITY_OFFSET.get(tier_key, 20)))
        xp_multiplier = float(custom_cfg.get("xp_multiplier", 1.0) or 1.0)
        steps = list(pet_levels[offset : offset + 99])
        if custom_cfg.get("type") == 1 and isinstance(custom_cfg.get("pet_levels"), list):
            steps.extend(custom_cfg["pet_levels"])
    else:
        offset = int(rarity_offsets.get(tier_key, DEFAULT_RARITY_OFFSET.get(tier_key, 20)))
        steps = list(pet_levels[offset : offset + 99])

    level = 1
    cum = 0.0
    for step in steps[: max(0, max_level - 1)]:
        cum += float(step) * xp_multiplier
        if exp_val >= cum:
            level += 1
        else:
            break

    return (min(level, max_level), max_level)


def compute_pet_score(
    pets_list: list[dict],
    pets_const: dict | None = None,
) -> dict:
    """Compute Pet Score, Magic Find, SkyBlock XP, and next MF threshold per Wiki 0.28."""
    const = pets_const if isinstance(pets_const, dict) and pets_const.get("pet_levels") else _builtin_pets_constants()
    groups: dict[str, list[tuple[int, int, int, str]]] = {}

    for p in pets_list or []:
        if not isinstance(p, dict):
            continue
        pet_type = str(p.get("type") or "").strip().upper()
        if not pet_type:
            continue
        fam = canonical_pet_family(pet_type)
        if not fam:
            continue
        tier = str(p.get("tier") or "").strip().upper()
        score = RARITY_PET_SCORE.get(tier, 0)
        if "exp" in p and p.get("exp") is not None:
            lvl, max_lvl = compute_pet_level(pet_type, tier, p.get("exp"), const)
        elif p.get("level") is not None:
            lvl = int(p.get("level") or 1)
            _, max_lvl = compute_pet_level(pet_type, tier, 0, const)
            if p.get("max_level") is not None:
                max_lvl = int(p.get("max_level") or max_lvl)
        else:
            lvl, max_lvl = compute_pet_level(pet_type, tier, 0, const)
        groups.setdefault(fam, []).append((score, lvl, max_lvl, tier))

    pet_score = 0
    max_level_pets = 0
    for entries in groups.values():
        best_score, _best_lvl, _best_max, _best_tier = max(entries, key=lambda item: (item[0], item[1]))
        has_max = any(
            tier not in _EXCLUDED_MAX_BONUS_RARITIES and lvl >= max_lvl
            for _sc, lvl, max_lvl, tier in entries
        )
        pet_score += best_score + (1 if has_max else 0)
        if has_max:
            max_level_pets += 1

    magic_find = 0
    next_mf_at: int | None = None
    next_mf_value: int | None = None
    for thresh, mf in PET_SCORE_MF_THRESHOLDS:
        if pet_score >= thresh:
            magic_find = mf
        else:
            next_mf_at = thresh
            next_mf_value = mf
            break

    return {
        "pet_score": pet_score,
        "magic_find": magic_find,
        "sb_xp": pet_score * 3,
        "unique_pets": len(groups),
        "max_level_pets": max_level_pets,
        "next_mf_at": next_mf_at,
        "next_mf_value": next_mf_value,
    }


def canonical_pet_family(pet_id: str | None) -> str:
    """Resolve pet ID aliases and group Wisp tiers into canonical pet family."""
    key = str(pet_id or "").strip().upper()
    if not key:
        return ""
    key = PET_ID_ALIASES.get(key, key)
    if key in WISP_FAMILY_IDS:
        return "WISP"
    return key


def _clean_pet_display_name(raw_name: str, fallback: str) -> str:
    stripped = sb_prices._strip_mc(str(raw_name or ""))
    cleaned = _LVL_TAG_RE.sub("", stripped).strip()
    return cleaned or fallback


def _is_valid_pet_catalog(data: object) -> bool:
    return (
        isinstance(data, list)
        and len(data) > 0
        and all(
            isinstance(item, dict)
            and isinstance(item.get("pet_id"), str)
            and isinstance(item.get("rarity"), str)
            for item in data
        )
    )


def load_pet_catalog(
    instance_dir: Path | str | None = None,
    *,
    cache_dir: Path | str | None = None,
    refresh: bool = False,
) -> tuple[list[dict], bool]:
    """Load pet catalog from <instance_dir>/skyhanni/neurepo/items/*;*.json with fingerprint cache."""
    if instance_dir is None:
        return ([], False)

    items_dir = Path(instance_dir) / "skyhanni" / "neurepo" / "items"
    if not items_dir.is_dir():
        return ([], False)

    fp = sb_prices._items_dir_fingerprint(items_dir)
    cache_path = Path(cache_dir or CACHE_DIR) / "pet_catalog.json"

    if not refresh and cache_path.is_file():
        cached = _read_json_safe(cache_path)
        if (
            isinstance(cached, dict)
            and cached.get("schema_version") == PET_CATALOG_SCHEMA_VERSION
            and cached.get("fingerprint") == fp
            and _is_valid_pet_catalog(cached.get("catalog"))
        ):
            return (cached["catalog"], True)

    catalog: list[dict] = []
    for entry in os.scandir(items_dir):
        if not entry.name.endswith(".json"):
            continue
        stem = entry.name[:-5]
        if ";" not in stem:
            continue
        pet_id_raw, ridx_raw = stem.rsplit(";", 1)
        if not ridx_raw.isdigit():
            continue
        rarity_idx = int(ridx_raw)
        rarity = RARITY_INDEX_MAP.get(rarity_idx)
        if rarity is None:
            continue

        data = _read_json_safe(Path(entry.path))
        if not isinstance(data, dict):
            continue
        if data.get("itemid") != "minecraft:skull":
            continue
        raw_display = str(data.get("displayname") or "")
        if "[Lvl " not in raw_display:
            continue

        pet_id = pet_id_raw.strip().upper()
        if not pet_id:
            continue
        lore_text = "\n".join(sb_prices._strip_mc(str(line)) for line in (data.get("lore") or []))
        soulbound = (pet_id in SOULBOUND_PET_IDS) or ("soulbound" in lore_text.lower())
        catalog.append(
            {
                "pet_id": pet_id,
                "family": canonical_pet_family(pet_id),
                "rarity_idx": rarity_idx,
                "rarity": rarity,
                "display_name": _clean_pet_display_name(raw_display, pet_id),
                "soulbound": soulbound,
            }
        )

    catalog.sort(key=lambda item: (item["pet_id"], item["rarity_idx"]))
    if catalog:
        _write_json_atomic(
            cache_path,
            {
                "schema_version": PET_CATALOG_SCHEMA_VERSION,
                "fingerprint": fp,
                "catalog": catalog,
            },
        )
    return (catalog, bool(catalog))


def _extract_owned_pet_families(
    pets_list: list[dict], const: dict
) -> dict[str, dict]:
    owned: dict[str, dict] = {}
    for p in pets_list or []:
        if not isinstance(p, dict):
            continue
        raw_type = str(p.get("type") or "").strip().upper()
        fam = canonical_pet_family(raw_type)
        if not fam:
            continue
        tier = str(p.get("tier") or "").strip().upper()
        r_score = RARITY_PET_SCORE.get(tier, 0)
        if "exp" in p and p.get("exp") is not None:
            lvl, max_lvl = compute_pet_level(raw_type, tier, p.get("exp"), const)
        elif p.get("level") is not None:
            lvl = int(p.get("level") or 1)
            _, max_lvl = compute_pet_level(raw_type, tier, 0, const)
            if p.get("max_level") is not None:
                max_lvl = int(p.get("max_level") or max_lvl)
        else:
            lvl, max_lvl = compute_pet_level(raw_type, tier, 0, const)

        has_max = tier not in _EXCLUDED_MAX_BONUS_RARITIES and lvl >= max_lvl
        rec = owned.get(fam)
        if rec is None:
            owned[fam] = {
                "best_score": r_score,
                "has_max": has_max,
                "best_tier": tier,
                "best_level": lvl,
            }
        else:
            if r_score > rec["best_score"]:
                rec["best_score"] = r_score
                rec["best_tier"] = tier
                rec["best_level"] = lvl
            elif r_score == rec["best_score"] and lvl > rec["best_level"]:
                rec["best_level"] = lvl
            if has_max:
                rec["has_max"] = True
    return owned


def _price_standard_pet_candidate(
    pet_id: str,
    family: str,
    rarity: str,
    soulbound: bool,
    is_max_upgrade: bool,
    prices: sb_prices.MarketPrices,
    *,
    ironman: bool = False,
) -> dict:
    """Resolve price, AH listing count, source tag, and low-liquidity flag."""
    npc_info = (
        None
        if is_max_upgrade
        else (NPC_PET_SOURCES.get((pet_id, rarity)) or NPC_PET_SOURCES.get((family, rarity)))
    )
    npc_coins = npc_info.get("coins") if isinstance(npc_info, dict) else None
    npc_name = npc_info.get("npc") if isinstance(npc_info, dict) else None

    if soulbound and npc_coins is None:
        return {
            "price": None,
            "ah_count": 0,
            "source": "soulbound",
            "npc": npc_name,
            "low_liq": False,
        }

    if ironman:
        if npc_coins is not None:
            return {
                "price": float(npc_coins),
                "ah_count": 0,
                "source": "npc",
                "npc": npc_name,
                "low_liq": False,
            }
        return {
            "price": None,
            "ah_count": 0,
            "source": "npc_unpriced" if npc_name else "ironman",
            "npc": npc_name,
            "low_liq": False,
        }

    stats = prices.pet_ah_stats(pet_id, rarity) if prices is not None else None
    bucket_key = "max" if is_max_upgrade else "any"
    bucket = stats.get(bucket_key) if isinstance(stats, dict) else None
    ah_price: float | None = None
    ah_count = 0
    if isinstance(bucket, dict):
        raw_low = bucket.get("lowest")
        ah_count = int(bucket.get("count") or 0)
        if isinstance(raw_low, (int, float)) and not isinstance(raw_low, bool) and math.isfinite(raw_low) and raw_low > 0 and ah_count > 0:
            ah_price = float(raw_low)

    if npc_coins is not None and (ah_price is None or float(npc_coins) <= ah_price):
        return {
            "price": float(npc_coins),
            "ah_count": ah_count,
            "source": "npc",
            "npc": npc_name,
            "low_liq": False,
        }
    if ah_price is not None:
        return {
            "price": ah_price,
            "ah_count": ah_count,
            "source": "ah",
            "npc": npc_name,
            "low_liq": ah_count <= 2,
        }
    return {
        "price": None,
        "ah_count": 0,
        "source": "npc_unpriced" if npc_name else "unpriced",
        "npc": npc_name,
        "low_liq": False,
    }


def _compute_taming_cap(
    detail: dict | None,
    prices: sb_prices.MarketPrices,
    *,
    budget: float | None,
    top: int | None,
    ironman: bool = False,
) -> dict:
    pets_block = detail.get("pets") if isinstance(detail, dict) and isinstance(detail.get("pets"), dict) else {}
    raw_sacrificed = pets_block.get("sacrificed_pets") if isinstance(pets_block.get("sacrificed_pets"), list) else []
    # Keep WISP / DROPLET_WISP distinct from FROST_WISP: resolve aliases only.
    sacrificed_set = {
        PET_ID_ALIASES.get(str(s).strip().upper(), str(s).strip().upper())
        for s in raw_sacrificed
        if str(s or "").strip()
    }

    missing_rows: list[dict] = []
    done_rows: list[dict] = []
    rarity_order_names = ("COMMON", "UNCOMMON", "RARE", "EPIC", "LEGENDARY", "MYTHIC")

    for spec in GEORGE_TAMING_SACRIFICES:
        pet_id = spec["pet_id"]
        min_rarity = spec["min_rarity"]
        note = spec.get("note")
        if pet_id in sacrificed_set:
            done_rows.append(
                {
                    "pet_id": pet_id,
                    "min_rarity": min_rarity,
                    "rarity": min_rarity,
                    "price": None,
                    "ah_count": 0,
                    "low_liq": False,
                    "source": "done",
                    "note": note,
                    "done": True,
                }
            )
            continue

        if pet_id in SOULBOUND_PET_IDS:
            missing_rows.append(
                {
                    "pet_id": pet_id,
                    "min_rarity": min_rarity,
                    "rarity": min_rarity,
                    "price": None,
                    "ah_count": 0,
                    "low_liq": False,
                    "source": "soulbound",
                    "note": note,
                    "done": False,
                }
            )
            continue

        if ironman:
            missing_rows.append(
                {
                    "pet_id": pet_id,
                    "min_rarity": min_rarity,
                    "rarity": min_rarity,
                    "price": None,
                    "ah_count": 0,
                    "low_liq": False,
                    "source": "ironman",
                    "note": note,
                    "done": False,
                }
            )
            continue

        min_idx = _RARITY_ORDER.get(min_rarity, 0)
        best_rarity: str | None = None
        best_price: float | None = None
        best_count = 0
        for r in rarity_order_names:
            if _RARITY_ORDER[r] < min_idx:
                continue
            stats = prices.pet_ah_stats(pet_id, r) if prices is not None else None
            any_b = stats.get("any") if isinstance(stats, dict) else None
            if not isinstance(any_b, dict):
                continue
            raw_low = any_b.get("lowest")
            cnt = int(any_b.get("count") or 0)
            if isinstance(raw_low, (int, float)) and not isinstance(raw_low, bool) and math.isfinite(raw_low) and raw_low > 0 and cnt > 0:
                cand_price = float(raw_low)
                if best_price is None or cand_price < best_price:
                    best_price = cand_price
                    best_rarity = r
                    best_count = cnt

        missing_rows.append(
            {
                "pet_id": pet_id,
                "min_rarity": min_rarity,
                "rarity": best_rarity or min_rarity,
                "price": best_price,
                "ah_count": best_count,
                "low_liq": best_price is not None and best_count <= 2,
                "source": "ah" if best_price is not None else "unpriced",
                "note": note,
                "done": False,
            }
        )

    missing_rows.sort(key=lambda r: (r["price"] is None, r["price"] or 0.0, r["pet_id"]))
    sacrificed_count = len(done_rows)
    total_missing_ah_cost = (
        None
        if ironman
        else sum(r["price"] for r in missing_rows if r["price"] is not None)
    )

    if budget is not None:
        spent = 0.0
        affordable_count = 0
        for r in missing_rows:
            if r["price"] is not None and spent + r["price"] <= budget:
                spent += r["price"]
                affordable_count += 1
    else:
        affordable_count = sum(1 for r in missing_rows if r["price"] is not None)

    displayed = missing_rows[:top] if (top is not None and top > 0) else missing_rows
    return {
        "mode": "taming_cap",
        "ironman": ironman,
        "taming_cap": min(60, 50 + sacrificed_count),
        "sacrificed_count": sacrificed_count,
        "total_sacrifices": len(GEORGE_TAMING_SACRIFICES),
        "missing": missing_rows,
        "done": done_rows,
        "rows": displayed,
        "total_candidates": len(missing_rows),
        "total_missing_ah_cost": total_missing_ah_cost,
        "budget": budget,
        "top": top,
        "affordable_count": affordable_count,
        "stale_sources": [] if ironman else list(getattr(prices, "stale_sources", []) or []),
    }


def compute_cheapest_pets(
    detail: dict | None,
    pet_catalog: list[dict],
    prices: sb_prices.MarketPrices,
    *,
    pets_const: dict | None = None,
    budget: float | None = None,
    top: int | None = 15,
    taming_cap: bool = False,
    include_untradeable: bool = False,
    include_max_level: bool = False,
    ironman: bool = False,
) -> dict:
    """Rank cheapest Pet Score upgrades or George Taming 51-60 pet sacrifices."""
    if isinstance(top, bool) or (top is not None and top < 0):
        raise ValueError("top must be >= 0")

    if taming_cap:
        return _compute_taming_cap(detail, prices, budget=budget, top=top, ironman=ironman)

    const = (
        pets_const
        if isinstance(pets_const, dict) and pets_const.get("pet_levels")
        else _builtin_pets_constants()
    )
    api_loaded = isinstance(detail, dict) and isinstance(detail.get("pets"), dict)
    pets_block = detail.get("pets") if api_loaded else {}
    pets_list = pets_block.get("list") if isinstance(pets_block.get("list"), list) else []
    owned = _extract_owned_pet_families(pets_list, const)

    computed_score = compute_pet_score(pets_list, const)
    raw_score = pets_block.get("pet_score")
    if isinstance(raw_score, (int, float)) and not isinstance(raw_score, bool) and math.isfinite(raw_score):
        current_pet_score = int(raw_score)
    else:
        current_pet_score = computed_score["pet_score"]

    leveling_block = detail.get("leveling") if isinstance(detail, dict) and isinstance(detail.get("leveling"), dict) else {}
    raw_highest = leveling_block.get("highest_pet_score")
    highest_pet_score = (
        int(raw_highest)
        if isinstance(raw_highest, (int, float)) and not isinstance(raw_highest, bool) and math.isfinite(raw_highest)
        else None
    )
    score_deficit = max(0, highest_pet_score - current_pet_score) if highest_pet_score is not None else 0

    warnings: list[str] = []
    if score_deficit > 0:
        warnings.append(
            f"Current Pet Score ({current_pet_score}) is {score_deficit} below highest recorded "
            f"({highest_pet_score}); new score grants no SkyBlock XP until exceeding {highest_pet_score}."
        )

    candidates: list[dict] = []
    hidden_untradeable = 0

    for entry in pet_catalog or []:
        if not isinstance(entry, dict):
            continue
        pet_id = str(entry.get("pet_id") or "").strip().upper()
        rarity = str(entry.get("rarity") or "").strip().upper()
        if not pet_id or not rarity:
            continue
        family = str(entry.get("family") or canonical_pet_family(pet_id))
        display_name = str(entry.get("display_name") or pet_id)
        soulbound = bool(entry.get("soulbound")) or (pet_id in SOULBOUND_PET_IDS)
        rarity_score = RARITY_PET_SCORE.get(rarity, 0)

        fam_owned = owned.get(family)
        owned_best_score = fam_owned["best_score"] if fam_owned else 0
        has_max = fam_owned["has_max"] if fam_owned else False

        is_max_upgrade = False
        if rarity_score <= owned_best_score:
            if (
                include_max_level
                and fam_owned is not None
                and not has_max
                and rarity not in _EXCLUDED_MAX_BONUS_RARITIES
            ):
                is_max_upgrade = True
                delta_score = 1
            else:
                continue
        else:
            delta_score = rarity_score - owned_best_score

        if delta_score <= 0:
            continue

        priced = _price_standard_pet_candidate(
            pet_id, family, rarity, soulbound, is_max_upgrade, prices, ironman=ironman
        )
        price = priced["price"]
        is_untradeable = soulbound or price is None or (priced["source"] == "ah" and priced["ah_count"] <= 0)
        if not ironman and is_untradeable and not include_untradeable:
            hidden_untradeable += 1
            continue

        delta_sb_xp = delta_score * 3
        coins_per_score = (price / delta_score) if price is not None else None
        coins_per_sb_xp = (price / delta_sb_xp) if price is not None else None

        candidates.append(
            {
                "pet_id": pet_id,
                "family": family,
                "display_name": display_name,
                "rarity": rarity,
                "rarity_idx": int(entry.get("rarity_idx", _RARITY_ORDER.get(rarity, 0))),
                "owned_score": owned_best_score,
                "rarity_score": rarity_score,
                "delta_score": delta_score,
                "delta_sb_xp": delta_sb_xp,
                "price": price,
                "coins_per_score": coins_per_score,
                "coins_per_sb_xp": coins_per_sb_xp,
                "source": priced["source"],
                "npc": priced["npc"],
                "ah_count": priced["ah_count"],
                "low_liq": priced["low_liq"],
                "soulbound": soulbound,
                "is_max_upgrade": is_max_upgrade,
            }
        )

    candidates.sort(
        key=lambda r: (
            r["price"] is None,
            r["coins_per_score"] if r["coins_per_score"] is not None else -r["delta_score"],
            r["price"] if r["price"] is not None else float("inf"),
            r["pet_id"],
            r["rarity"],
        )
    )

    seen_families: set[str] = set()
    picked: list[dict] = []
    spent = 0.0
    for cand in candidates:
        fam = cand["family"]
        if fam in seen_families:
            continue
        if budget is not None:
            if cand["price"] is None or spent + cand["price"] > budget:
                continue
            spent += cand["price"]
        seen_families.add(fam)
        picked.append(cand)

    affordable_count = (
        len(picked)
        if budget is not None
        else sum(1 for r in picked if r["price"] is not None)
    )
    displayed = picked[:top] if (top is not None and top > 0) else picked
    summary_rows = picked if budget is not None else displayed
    total_cost = sum(r["price"] for r in summary_rows if r["price"] is not None)
    total_delta_score = sum(r["delta_score"] for r in summary_rows)

    return {
        "mode": "standard",
        "ironman": ironman,
        "api_loaded": api_loaded,
        "catalog_empty": not bool(pet_catalog),
        "current_pet_score": current_pet_score,
        "highest_pet_score": highest_pet_score,
        "score_deficit": score_deficit,
        "magic_find": computed_score["magic_find"],
        "sb_xp": current_pet_score * 3,
        "unique_pets": computed_score["unique_pets"],
        "next_mf_at": computed_score["next_mf_at"],
        "next_mf_value": computed_score["next_mf_value"],
        "warnings": warnings,
        "rows": displayed,
        "total_candidates": len(picked),
        "affordable_count": affordable_count,
        "hidden_untradeable": hidden_untradeable,
        "budget": budget,
        "top": top,
        "include_untradeable": include_untradeable,
        "include_max_level": include_max_level,
        "total_cost": total_cost,
        "total_delta_score": total_delta_score,
        "total_delta_sb_xp": total_delta_score * 3,
        "stale_sources": [] if ironman else list(getattr(prices, "stale_sources", []) or []),
    }


def format_cheapest_pets(res: dict) -> str:
    """Format compute_cheapest_pets result as a concise CLI report."""
    stale = res.get("stale_sources") or []
    is_ironman = bool(res.get("ironman"))
    if res.get("mode") == "taming_cap":
        budget_note = (
            f" | Budget: {sb_prices.fmt_coins(res['budget'])}"
            if res.get("budget") is not None
            else ""
        )
        mode_tag = " [IRONMAN]" if is_ironman else ""
        lines = [
            f"George Taming 51-60 Sacrifices{mode_tag} (Cap: Taming {res.get('taming_cap', 50)}/60 | "
            f"Sacrificed: {res.get('sacrificed_count', 0)}/{res.get('total_sacrifices', 10)}{budget_note})"
        ]
        if res.get("mode_warning"):
            lines.append(f"[!] {res['mode_warning']}")
        if is_ironman:
            lines.append(
                "[IRONMAN] AH coin prices suppressed — showing George Taming 51-60 sacrifice checklist."
            )
        if stale:
            lines.append(f"[!] Stale price cache fallback used for: {', '.join(stale)}")

        rows = res.get("rows") or []
        total_cand = int(res.get("total_candidates") or len(res.get("missing") or []))
        if not rows and total_cand == 0:
            lines.append("All 10 George Taming 51-60 pets have been sacrificed!")
        elif not rows:
            lines.append("  (no George Taming 51-60 sacrifices matching filters)")
        else:
            if not is_ironman:
                aff_note = (
                    f" | Affordable: {res.get('affordable_count', 0)}/{total_cand}"
                    if res.get("budget") is not None
                    else ""
                )
                lines.append(
                    f"Total Missing AH Cost: {sb_prices.fmt_coins(res.get('total_missing_ah_cost', 0.0))} "
                    f"({len(res.get('missing') or [])} missing{aff_note})"
                )
            else:
                lines.append(f"Missing Sacrifices: {len(res.get('missing') or [])}")
            lines.append(
                f"  {'Pet ID':<16} {'Min Rarity':<10} {'Buy Rarity':<10} {'Price':>10} {'Cnt':>4}  Notes"
            )
            for row in rows:
                if row.get("source") == "soulbound":
                    price_str = "SOULBOUND"
                elif row.get("source") == "ironman":
                    price_str = "IRONMAN"
                else:
                    price_str = sb_prices.fmt_coins(row.get("price"))
                notes: list[str] = []
                if row.get("low_liq"):
                    notes.append("[LOW-LIQ]")
                if row.get("note"):
                    notes.append(str(row["note"]))
                cnt_str = "-" if row.get("source") in ("soulbound", "ironman") else str(row.get("ah_count", 0))
                lines.append(
                    f"  {row['pet_id']:<16} {row['min_rarity']:<10} {row['rarity']:<10} "
                    f"{price_str:>10} {cnt_str:>4}  {' '.join(notes)}"
                )
            if len(rows) < total_cand:
                lines.append(
                    f"(showing {len(rows)} of {total_cand} missing sacrifices; pass --top 0 for all)"
                )

        done_rows = res.get("done") or []
        if done_rows:
            lines.append(
                "Sacrificed [DONE]: " + ", ".join(r["pet_id"] for r in done_rows)
            )
        return "\n".join(lines)

    budget_note = (
        f" | Budget: {sb_prices.fmt_coins(res['budget'])}"
        if res.get("budget") is not None
        else ""
    )
    next_mf = (
        f" (next +{res['next_mf_value']} MF at {res['next_mf_at']})"
        if res.get("next_mf_at") is not None
        else ""
    )
    highest_str = (
        f" | Highest: {res['highest_pet_score']}"
        if res.get("highest_pet_score") is not None
        else ""
    )
    mode_tag = " [IRONMAN]" if is_ironman else ""
    lines = [
        f"Cheapest Pets for Pet Score{mode_tag} (Current: {res.get('current_pet_score', 0)}"
        f"{highest_str} | +{res.get('magic_find', 0)} MF{next_mf} | "
        f"{res.get('unique_pets', 0)} unique{budget_note})"
    ]
    if res.get("mode_warning"):
        lines.append(f"[!] {res['mode_warning']}")
    if is_ironman:
        lines.append(
            "[IRONMAN] AH coin prices suppressed — showing owned Pet Score, NPC & missing/soulbound pets."
        )
    if not res.get("api_loaded"):
        lines.append("[!] Profile pets not loaded; assuming 0 owned pets.")
    for warn in res.get("warnings") or []:
        lines.append(f"[!] {warn}")
    if stale:
        lines.append(f"[!] Stale price cache fallback used for: {', '.join(stale)}")
    if res.get("catalog_empty"):
        lines.append("[!] Pet catalog is empty (local neurepo/items not found).")
        return "\n".join(lines)

    rows = res.get("rows") or []
    score_deficit = int(res.get("score_deficit") or 0)
    if res.get("budget") is not None:
        xp_label = "nominal SB XP" if score_deficit > 0 else "SB XP"
        lines.append(
            f"Budget Plan: {res.get('affordable_count', 0)} pets | "
            f"Total Cost: {sb_prices.fmt_coins(res.get('total_cost', 0.0))} | "
            f"+{res.get('total_delta_score', 0)} Score (+{res.get('total_delta_sb_xp', 0)} {xp_label})"
        )

    if not rows:
        lines.append("  (no pet upgrades matching filters)")
    else:
        if score_deficit > 0:
            lines.append(
                f"Note: +XP column shows nominal (+X) gains; 0 net SB XP until +{score_deficit} Pet Score deficit is cleared."
            )
        lines.append(
            f"  {'Pet':<20} {'Rarity':<10} {'+Sc':>3} {'+XP':>4} {'Price':>10} {'Coins/Sc':>10} {'Src':<4} Flags"
        )
        for row in rows:
            name = str(row.get("display_name") or row["pet_id"])
            if len(name) > 20:
                name = name[:17] + "..."
            price_str = sb_prices.fmt_coins(row.get("price"))
            cps_str = sb_prices.fmt_coins(row.get("coins_per_score"))
            src_val = row.get("source")
            src_str = (
                "NPC"
                if src_val == "npc"
                else ("AH" if src_val == "ah" else ("IM" if src_val == "ironman" else "N/A"))
            )
            flags: list[str] = []
            if src_val == "npc":
                flags.append("[NPC]")
            if row.get("low_liq"):
                flags.append("[LOW-LIQ]")
            if row.get("is_max_upgrade"):
                flags.append("[MAX-LVL]")
            if row.get("soulbound"):
                flags.append("[SOULBOUND]")
            elif src_val == "ironman":
                flags.append("[IRONMAN]")
            elif src_val in ("unpriced", "npc_unpriced"):
                flags.append(f"[UNPRICED:{row['npc']}]" if row.get("npc") else "[UNPRICED]")
            lines.append(
                f"  {name:<20} {row['rarity']:<10} {('+' + str(row['delta_score'])):>3} "
                f"{('+' + str(row['delta_sb_xp'])):>4} {price_str:>10} {cps_str:>10} {src_str:<4} {' '.join(flags)}"
            )

    footer: list[str] = []
    shown = len(rows)
    total_cand = int(res.get("total_candidates") or 0)
    if shown < total_cand:
        footer.append(f"showing {shown} of {total_cand} (pass --top 0 for all)")
    hidden_u = int(res.get("hidden_untradeable") or 0)
    if hidden_u > 0 and not res.get("include_untradeable"):
        footer.append(f"{hidden_u} soulbound/unpriced omitted (pass --include-untradeable)")
    if footer:
        lines.append("(" + "; ".join(footer) + ")")
    return "\n".join(lines)
