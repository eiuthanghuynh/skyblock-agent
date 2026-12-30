#!/usr/bin/env python3
"""Pet leveling & Pet Score engine (NEU constants + Official SkyBlock Wiki 0.28)."""

from copy import deepcopy
import json
import math
import os
from pathlib import Path
import tempfile
import time
import urllib.error
import urllib.request

TOOLS_DIR = Path(__file__).resolve().parent
CACHE_DIR = TOOLS_DIR / ".cache"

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
        groups.setdefault(pet_type, []).append((score, lvl, max_lvl, tier))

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
