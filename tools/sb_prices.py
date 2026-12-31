#!/usr/bin/env python3
"""Live market pricing, SkyBlock constants loader, and fast NEU recipe catalog."""

import base64
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
import gzip
import json
import math
import os
from pathlib import Path
import re
import struct
import sys
import tempfile
import time
import urllib.error
import urllib.request

if sys.stdout is not None and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parent.parent
TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from sb_constants import (  # noqa: E402
    BAZAAR_BASE_TAX,
    FORGE_HOTM_OVERRIDES,
    LEGACY_GENERATOR_TYPES,
    ah_bin_net_proceeds,
)

CACHE_DIR = TOOLS_DIR / ".cache"
UA = "SkyblockAgent/2.0 (official public API CLI)"

BAZAAR_URL = "https://api.hypixel.net/v2/skyblock/bazaar"
HYPIXEL_AUCTIONS_URL = "https://api.hypixel.net/v2/skyblock/auctions"
COFLNET_LBIN_URL = "https://sky.coflnet.com/api/prices/neu"
HYPIXEL_ITEMS_URL = "https://api.hypixel.net/v2/resources/skyblock/items"
NEU_MISC_URL = (
    "https://raw.githubusercontent.com/NotEnoughUpdates/NotEnoughUpdates-REPO/"
    "master/constants/misc.json"
)
ENIGMA_SOULS_URL = (
    "https://raw.githubusercontent.com/hannibal002/SkyHanni-REPO/"
    "main/constants/EnigmaSouls.json"
)
ATTRIBUTE_SHARDS_URL = (
    "https://raw.githubusercontent.com/NotEnoughUpdates/NotEnoughUpdates-REPO/"
    "master/constants/attribute_shards.json"
)
RIFT_GUIDE_URL = (
    "https://raw.githubusercontent.com/NotEnoughUpdates/NotEnoughUpdates-REPO/"
    "master/constants/rift_guide.json"
)

DEFAULT_PRICE_TTL = 900
DEFAULT_AH_TTL = 300
DEFAULT_STATIC_TTL = 86400
CATALOG_SCHEMA_VERSION = 3
AH_LIVE_SCHEMA_VERSION = 2

PET_RARITY_INDEX: dict[str, int] = {
    "COMMON": 0,
    "UNCOMMON": 1,
    "RARE": 2,
    "EPIC": 3,
    "LEGENDARY": 4,
    "MYTHIC": 5,
}
_PET_LVL_RE = re.compile(r"\[Lvl\s+(\d+)\]", re.IGNORECASE)
_LVL_200_PETS: frozenset[str] = frozenset({"GOLDEN_DRAGON", "JADE_DRAGON", "ROSE_DRAGON"})

_SKIP_LIVE_AH_IDS = frozenset(
    {"PET", "ENCHANTED_BOOK", "RUNE", "POTION", "ATTRIBUTE_SHARD"}
)
_ROMAN_VALS = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100}
_SLAYER_CRAFT_RE = re.compile(
    r"^([A-Za-z]+)\s+Slayer\s+(\d+|[IVXLCDM]+)$", re.IGNORECASE
)
_COLL_CRAFT_RE = re.compile(r"^(.+?)\s+([IVXLCDM]+|\d+)$")
_NON_COLLECTION_KEYWORDS = (
    "bingo",
    "hotm",
    "heart of the mountain",
    "catacombs",
    "dungeon",
    "garden",
    "reputation",
    "rank",
    "skill",
    "trophy",
    "rift",
    "chocolate",
    "jacob",
    "medal",
    "contest",
    "kuudra",
    "dojo",
    "slayer",
    "level",
)

NOMINAL_TOOL_COSTS: dict[str, float] = {
    "SKYBLOCK_COIN": 1.0,
    "WOOD_PICKAXE": 20.0,
    "WOOD_AXE": 20.0,
    "WOOD_SHOVEL": 20.0,
    "WOOD_SPADE": 20.0,
    "WOOD_SWORD": 20.0,
    "WOOD_HOE": 20.0,
    "FISHING_ROD": 20.0,
    "BOW": 20.0,
}

_MC_COLOR_RE = re.compile(r"§[0-9a-fk-orA-FK-OR]")
_GEN_FILE_RE = re.compile(r"^(.+_GENERATOR)_(\d+)\.json$")
_GEN_ID_RE = re.compile(r"^(.+_GENERATOR)_(\d+)$")
_HOTM_LORE_RE = re.compile(
    r"(?:Heart of the Mountain\s+Tier|HOTM(?:\s+Tier)?)\s*(\d+)", re.IGNORECASE
)
_GRID_KEYS = ("A1", "A2", "A3", "B1", "B2", "B3", "C1", "C2", "C3")


def _strip_mc(text: str) -> str:
    return _MC_COLOR_RE.sub("", text or "")


def _default_fetch_json(url: str, timeout: int = 20):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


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


def _read_json_safe(path: Path):
    if not path.exists():
        return None
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            return json.load(handle)
    except (OSError, json.JSONDecodeError, ValueError):
        return None


def _fetch_or_cached(
    cache_path: Path,
    url: str,
    ttl_seconds: int,
    refresh: bool,
    fetcher,
    default,
) -> tuple[object, bool]:
    if not refresh and cache_path.exists():
        try:
            age = time.time() - cache_path.stat().st_mtime
        except OSError:
            age = ttl_seconds + 1
        if age < ttl_seconds:
            cached = _read_json_safe(cache_path)
            if cached is not None:
                return cached, False

    fn = fetcher or _default_fetch_json
    try:
        data = fn(url)
        if isinstance(data, dict) and data.get("success") is False:
            raise ValueError(data.get("cause") or "API returned success=false")
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError, ValueError):
        stale = _read_json_safe(cache_path)
        if stale is not None:
            return stale, True
        return default, True

    if data is not None:
        _write_json_atomic(cache_path, data)
    return (data if data is not None else default), False


def fmt_coins(val: float | None) -> str:
    """Format a coin amount compactly (B / M / k / raw) or 'N/A' when None."""
    if val is None:
        return "N/A"
    num = float(val)
    sign = "-" if num < 0 else ""
    mag = abs(num)
    if mag >= 1_000_000_000:
        return f"{sign}{mag / 1_000_000_000:.2f}B"
    if mag >= 1_000_000:
        return f"{sign}{mag / 1_000_000:.2f}M"
    if mag >= 1_000:
        return f"{sign}{mag / 1_000:.1f}k"
    return f"{sign}{mag:,.1f}"


def parse_neu_ingredient(entry: str) -> tuple[str, int]:
    """Parse NEU ingredient strings like 'ITEM:16.0', 'ITEM:10', or 'ITEM'."""
    raw = str(entry or "").strip()
    if not raw:
        return ("", 0)
    if ":" not in raw:
        return (raw, 1)
    item_id, qty_raw = raw.split(":", 1)
    item_id = item_id.strip()
    if not item_id:
        return ("", 0)
    try:
        qty = int(round(float(qty_raw.strip())))
    except (TypeError, ValueError):
        return ("", 0)
    if qty <= 0:
        return ("", 0)
    return (item_id, qty)


def _parse_tier_num(token: str) -> int | None:
    raw = str(token or "").strip().upper()
    if not raw:
        return None
    if raw.isdigit():
        val = int(raw)
        return val if val > 0 else None
    total = 0
    prev = 0
    for ch in reversed(raw):
        v = _ROMAN_VALS.get(ch)
        if v is None:
            return None
        if v < prev:
            total -= v
        else:
            total += v
            prev = v
    return total if total > 0 else None


def parse_crafttext_requirement(crafttext: str) -> dict | None:
    """Parse NEU crafttext like 'Requires: Sponge IV' or 'Requires: Spider Slayer 7'."""
    cleaned = _strip_mc(str(crafttext or "")).strip()
    if not cleaned:
        return None
    body = re.sub(r"^Requires:\s*", "", cleaned, flags=re.IGNORECASE).strip()
    if not body:
        return None

    m_slayer = _SLAYER_CRAFT_RE.match(body)
    if m_slayer:
        lvl = _parse_tier_num(m_slayer.group(2))
        if lvl is not None:
            return {"type": "slayer", "slayer": m_slayer.group(1).lower(), "level": lvl}

    lower_body = body.lower()
    if any(kw in lower_body for kw in _NON_COLLECTION_KEYWORDS):
        return {"type": "unknown", "raw": cleaned}

    m_coll = _COLL_CRAFT_RE.match(body)
    if m_coll:
        tier = _parse_tier_num(m_coll.group(2))
        name = m_coll.group(1).strip()
        if tier is not None and name:
            return {"type": "collection", "name": name, "tier": tier}

    return {"type": "unknown", "raw": cleaned}


def _extract_nbt_item_meta(
    item_bytes_b64: str,
) -> tuple[str | None, int, tuple[str, str] | None]:
    """Single-decompression binary NBT scan for ExtraAttributes.id, stack Count, and petInfo."""
    if not item_bytes_b64:
        return (None, 1, None)
    try:
        raw = gzip.decompress(base64.b64decode(item_bytes_b64))
    except Exception:
        return (None, 1, None)

    ea_idx = raw.find(b"ExtraAttributes")
    if ea_idx == -1:
        return (None, 1, None)

    id_marker = b"\x08\x00\x02id"
    id_idx = raw.find(id_marker, ea_idx)
    if id_idx == -1 or id_idx + 7 > len(raw):
        return (None, 1, None)

    str_len = struct.unpack(">H", raw[id_idx + 5 : id_idx + 7])[0]
    if str_len <= 0 or id_idx + 7 + str_len > len(raw):
        return (None, 1, None)
    item_id = raw[id_idx + 7 : id_idx + 7 + str_len].decode("ascii", errors="ignore").strip()
    if not item_id:
        return (None, 1, None)

    count = 1
    cnt_marker = b"\x01\x00\x05Count"
    cnt_idx = raw.find(cnt_marker, 0, ea_idx)
    if cnt_idx != -1 and cnt_idx + len(cnt_marker) < ea_idx:
        val = raw[cnt_idx + len(cnt_marker)]
        if 1 <= val <= 127:
            count = val

    pet_info: tuple[str, str] | None = None
    if item_id == "PET":
        pet_marker = b"\x08\x00\x07petInfo"
        pet_idx = raw.find(pet_marker, ea_idx)
        if pet_idx != -1 and pet_idx + len(pet_marker) + 2 <= len(raw):
            p_len = struct.unpack(">H", raw[pet_idx + len(pet_marker) : pet_idx + len(pet_marker) + 2])[0]
            p_start = pet_idx + len(pet_marker) + 2
            if p_len > 0 and p_start + p_len <= len(raw):
                raw_json = raw[p_start : p_start + p_len].decode("utf-8", errors="ignore")
                try:
                    parsed = json.loads(raw_json)
                except (json.JSONDecodeError, ValueError):
                    parsed = None
                if isinstance(parsed, dict):
                    ptype = str(parsed.get("type") or "").strip().upper()
                    ptier = str(parsed.get("tier") or "").strip().upper()
                    if ptype and ptier:
                        pet_info = (ptype, ptier)

    return (item_id, count, pet_info)


def extract_nbt_item_id_and_count(item_bytes_b64: str) -> tuple[str | None, int]:
    """Fast binary NBT scan for ExtraAttributes.id and root item stack Count."""
    item_id, count, _ = _extract_nbt_item_meta(item_bytes_b64)
    return (item_id, count)


def extract_nbt_pet_info(item_bytes_b64: str) -> tuple[str, str] | None:
    """Fast binary NBT scan for (pet_type, pet_tier) on SkyBlock PET items."""
    item_id, _, pet_info = _extract_nbt_item_meta(item_bytes_b64)
    return pet_info if item_id == "PET" else None


def _update_price_bucket(bucket: list | None, price: float) -> list:
    if bucket is None:
        return [price, None, 1]
    bucket[2] += 1
    if price < bucket[0]:
        bucket[1] = bucket[0]
        bucket[0] = price
    elif bucket[1] is None or price < bucket[1]:
        bucket[1] = price
    return bucket


def _bucket_to_dict(bucket: list | None) -> dict | None:
    if bucket is None:
        return None
    return {"lowest": bucket[0], "second_lowest": bucket[1], "count": bucket[2]}


def fetch_live_ah_snapshot(fetcher=None, max_workers: int = 10) -> dict:
    """Fetch all active unclaimed BIN auctions from Official Hypixel API v2."""
    fn = fetcher or _default_fetch_json

    def _fetch_page(page_num: int) -> dict:
        url = f"{HYPIXEL_AUCTIONS_URL}?page={page_num}"
        last_err: Exception | None = None
        for _attempt in range(2):
            try:
                data = fn(url)
                if not isinstance(data, dict) or data.get("success") is False:
                    raise ValueError(
                        (data.get("cause") if isinstance(data, dict) else None)
                        or f"Invalid auction page {page_num}"
                    )
                return data
            except (
                urllib.error.URLError,
                TimeoutError,
                OSError,
                json.JSONDecodeError,
                ValueError,
            ) as exc:
                last_err = exc
        raise last_err if last_err is not None else ValueError(f"Page {page_num} failed")

    page0 = _fetch_page(0)
    total_pages = max(1, int(page0.get("totalPages") or 1))
    last_updated = int(page0.get("lastUpdated") or 0)
    pages_data: list[dict] = [page0]
    failed_pages = 0

    if total_pages > 1:
        workers = max(1, min(max_workers, total_pages - 1))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = {
                pool.submit(_fetch_page, p): p for p in range(1, total_pages)
            }
            for fut in as_completed(futures):
                try:
                    pages_data.append(fut.result())
                except Exception:
                    failed_pages += 1

    if failed_pages / total_pages > 0.20:
        raise ValueError(
            f"Live AH fetch failed on {failed_pages}/{total_pages} pages"
        )

    agg: dict[str, list] = {}
    pet_agg: dict[str, dict[str, list | None]] = {}
    for pdata in pages_data:
        for auc in pdata.get("auctions") or []:
            if not isinstance(auc, dict):
                continue
            if auc.get("bin") is not True or auc.get("claimed"):
                continue
            raw_bid = auc.get("starting_bid")
            if raw_bid is None or isinstance(raw_bid, bool):
                continue
            try:
                bid = float(raw_bid)
            except (TypeError, ValueError):
                continue
            if not math.isfinite(bid) or bid <= 0:
                continue
            item_id, stack_count, pet_info = _extract_nbt_item_meta(
                str(auc.get("item_bytes") or "")
            )
            if not item_id:
                continue
            if item_id == "PET":
                if pet_info is None:
                    continue
                pet_type, pet_tier = pet_info
                r_idx = PET_RARITY_INDEX.get(pet_tier)
                if r_idx is None:
                    continue
                pet_key = f"{pet_type};{r_idx}"
                m_lvl = _PET_LVL_RE.search(str(auc.get("item_name") or ""))
                lvl = int(m_lvl.group(1)) if m_lvl else 0
                max_lvl = 200 if pet_type in _LVL_200_PETS else 100
                pentry = pet_agg.get(pet_key)
                if pentry is None:
                    pentry = {"any": None, "lvl1": None, "max": None}
                    pet_agg[pet_key] = pentry
                pentry["any"] = _update_price_bucket(pentry["any"], bid)
                if lvl == 1:
                    pentry["lvl1"] = _update_price_bucket(pentry["lvl1"], bid)
                if lvl >= max_lvl:
                    pentry["max"] = _update_price_bucket(pentry["max"], bid)
                continue
            if item_id in _SKIP_LIVE_AH_IDS:
                continue
            unit_price = bid / stack_count
            agg[item_id] = _update_price_bucket(agg.get(item_id), unit_price)

    items_out = {k: _bucket_to_dict(v) for k, v in agg.items()}
    pets_out = {
        k: {
            "any": _bucket_to_dict(v["any"]),
            "lvl1": _bucket_to_dict(v["lvl1"]),
            "max": _bucket_to_dict(v["max"]),
        }
        for k, v in pet_agg.items()
    }
    return {
        "schema_version": AH_LIVE_SCHEMA_VERSION,
        "last_updated": last_updated,
        "total_pages": total_pages,
        "fetched_pages": len(pages_data),
        "items": items_out,
        "pets": pets_out,
    }


@dataclass
class MarketPrices:
    """Normalized Bazaar + Official Live AH + historical estimate snapshot."""

    bazaar: dict[str, dict] = field(default_factory=dict)
    ah_live: dict[str, dict] = field(default_factory=dict)
    ah_pets: dict[str, dict] = field(default_factory=dict)
    ah_est: dict[str, float] = field(default_factory=dict)
    ah_lbin: dict[str, float] = field(default_factory=dict)
    stale_sources: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not self.ah_live and self.ah_lbin:
            self.ah_live = {
                str(k): {"lowest": float(v), "second_lowest": None, "count": 1}
                for k, v in self.ah_lbin.items()
                if isinstance(v, (int, float)) and float(v) > 0
            }
        elif self.ah_live and not self.ah_lbin:
            self.ah_lbin = {
                str(k): float(v["lowest"])
                for k, v in self.ah_live.items()
                if isinstance(v, dict)
                and int(v.get("count") or 0) > 0
                and float(v.get("lowest") or 0) > 0
            }

    def ah_stats(self, item_id: str) -> dict | None:
        """Return live active BIN stats {lowest, second_lowest, count} or None if 0 listings."""
        entry = self.ah_live.get(item_id)
        if not isinstance(entry, dict):
            return None
        count = int(entry.get("count") or 0)
        lowest = entry.get("lowest")
        if count <= 0 or lowest is None or float(lowest) <= 0:
            return None
        sec = entry.get("second_lowest")
        return {
            "lowest": float(lowest),
            "second_lowest": float(sec) if sec is not None and float(sec) > 0 else None,
            "count": count,
        }

    def pet_ah_stats(self, pet_id: str, rarity: str) -> dict | None:
        """Return live AH pet buckets {'any', 'lvl1', 'max'} for (pet_id, rarity)."""
        r_idx = PET_RARITY_INDEX.get(str(rarity or "").strip().upper())
        if r_idx is None:
            return None
        key = f"{str(pet_id or '').strip().upper()};{r_idx}"
        entry = self.ah_pets.get(key)
        if not isinstance(entry, dict):
            return None
        any_bucket = entry.get("any")
        if not isinstance(any_bucket, dict) or int(any_bucket.get("count") or 0) <= 0:
            return None
        return entry

    def is_low_liquidity_ah(self, item_id: str) -> tuple[bool, str | None]:
        """Flag single-listing or wide-spread (2nd >= 2x lowest with count <= 2) AH items."""
        stats = self.ah_stats(item_id)
        if stats is None:
            return (False, None)
        if stats["count"] == 1:
            return (True, "single_listing")
        if (
            stats["count"] <= 2
            and stats["second_lowest"] is not None
            and stats["second_lowest"] >= stats["lowest"] * 2.0
        ):
            return (True, "wide_spread")
        return (False, None)

    def buy_price(
        self, item_id: str, mode: str = "instant", *, allow_est: bool = False
    ) -> tuple[float | None, str]:
        """Return (unit_buy_price, source) using Bazaar, live AH BIN, nominal, or optional ah_est."""
        if mode not in ("instant", "order"):
            raise ValueError(f"Unsupported buy mode: {mode}")

        bz_entry = self.bazaar.get(item_id)
        if isinstance(bz_entry, dict):
            qs = bz_entry.get("quick_status") or {}
            key = "buyPrice" if mode == "instant" else "sellPrice"
            raw = qs.get(key)
            if raw is not None and float(raw) > 0:
                return (float(raw), "bazaar")

        live = self.ah_stats(item_id)
        if live is not None:
            return (live["lowest"], "ah")

        if item_id in NOMINAL_TOOL_COSTS:
            return (NOMINAL_TOOL_COSTS[item_id], "nominal")

        if allow_est:
            est_val = self.ah_est.get(item_id)
            if est_val is not None and float(est_val) > 0:
                return (float(est_val), "ah_est")

        return (None, "missing")

    def sell_price(
        self,
        item_id: str,
        mode: str = "offer",
        apply_tax: bool = True,
        *,
        allow_est: bool = False,
    ) -> tuple[float | None, str]:
        """Return (unit_sell_price, source) after Bazaar (1.25%) or AH BIN tiered fees & claim tax."""
        if mode not in ("offer", "instant"):
            raise ValueError(f"Unsupported sell mode: {mode}")

        bz_entry = self.bazaar.get(item_id)
        if isinstance(bz_entry, dict):
            qs = bz_entry.get("quick_status") or {}
            key = "buyPrice" if mode == "offer" else "sellPrice"
            raw = qs.get(key)
            if raw is not None and float(raw) > 0:
                val = float(raw)
                if apply_tax:
                    val *= 1.0 - BAZAAR_BASE_TAX
                return (val, "bazaar")

        live = self.ah_stats(item_id)
        if live is not None:
            val = live["lowest"]
            if apply_tax:
                val = ah_bin_net_proceeds(val)
            return (val, "ah")

        if allow_est:
            est_val = self.ah_est.get(item_id)
            if est_val is not None and float(est_val) > 0:
                val = float(est_val)
                if apply_tax:
                    val = ah_bin_net_proceeds(val)
                return (val, "ah_est")

        return (None, "missing")


def _extract_bazaar_products(raw: object) -> dict[str, dict]:
    if not isinstance(raw, dict):
        return {}
    products = raw.get("products") if "products" in raw else raw
    if not isinstance(products, dict):
        return {}
    return {str(k): v for k, v in products.items() if isinstance(v, dict)}


def _extract_ah_lbin(raw: object) -> dict[str, float]:
    if not isinstance(raw, dict):
        return {}
    out: dict[str, float] = {}
    for k, v in raw.items():
        val = None
        if isinstance(v, (int, float)):
            val = float(v)
        elif isinstance(v, dict):
            cand = v.get("lowest") if v.get("lowest") is not None else v.get("buy")
            if isinstance(cand, (int, float)):
                val = float(cand)
        if val is not None and val > 0:
            out[str(k)] = val
    return out


def _extract_ah_live(raw: object) -> dict[str, dict]:
    if not isinstance(raw, dict):
        return {}
    items = raw.get("items") if isinstance(raw.get("items"), dict) else raw
    if not isinstance(items, dict):
        return {}
    out: dict[str, dict] = {}
    for k, v in items.items():
        if not isinstance(v, dict):
            continue
        lowest = v.get("lowest")
        count = int(v.get("count") or 0)
        if isinstance(lowest, (int, float)) and float(lowest) > 0 and count > 0:
            sec = v.get("second_lowest")
            out[str(k)] = {
                "lowest": float(lowest),
                "second_lowest": (
                    float(sec) if isinstance(sec, (int, float)) and float(sec) > 0 else None
                ),
                "count": count,
            }
    return out


def _normalize_ah_bucket(raw: object) -> dict | None:
    if not isinstance(raw, dict):
        return None
    lowest = raw.get("lowest")
    count = int(raw.get("count") or 0)
    if isinstance(lowest, (int, float)) and float(lowest) > 0 and count > 0:
        sec = raw.get("second_lowest")
        return {
            "lowest": float(lowest),
            "second_lowest": (
                float(sec) if isinstance(sec, (int, float)) and float(sec) > 0 else None
            ),
            "count": count,
        }
    return None


def _extract_ah_pets(raw: object) -> dict[str, dict]:
    if not isinstance(raw, dict):
        return {}
    pets = raw.get("pets")
    if not isinstance(pets, dict):
        return {}
    out: dict[str, dict] = {}
    for k, v in pets.items():
        if not isinstance(v, dict):
            continue
        any_b = _normalize_ah_bucket(v.get("any"))
        if any_b is None:
            continue
        out[str(k)] = {
            "any": any_b,
            "lvl1": _normalize_ah_bucket(v.get("lvl1")),
            "max": _normalize_ah_bucket(v.get("max")),
        }
    return out


def _load_or_fetch_live_ah(
    cache_path: Path,
    ttl_seconds: int,
    refresh: bool,
    fetcher,
) -> tuple[dict, bool]:
    if not refresh and cache_path.exists():
        try:
            age = time.time() - cache_path.stat().st_mtime
        except OSError:
            age = ttl_seconds + 1
        if age < ttl_seconds:
            cached = _read_json_safe(cache_path)
            if (
                isinstance(cached, dict)
                and isinstance(cached.get("items"), dict)
                and int(cached.get("schema_version") or 0) >= AH_LIVE_SCHEMA_VERSION
                and isinstance(cached.get("pets"), dict)
            ):
                return cached, False

    try:
        snap = fetch_live_ah_snapshot(fetcher=fetcher)
    except (
        urllib.error.URLError,
        TimeoutError,
        OSError,
        json.JSONDecodeError,
        ValueError,
    ):
        stale = _read_json_safe(cache_path)
        if isinstance(stale, dict) and isinstance(stale.get("items"), dict):
            return stale, True
        return {"items": {}, "pets": {}}, True

    _write_json_atomic(cache_path, snap)
    return snap, False


def load_market_prices(
    cache_dir: Path = CACHE_DIR,
    refresh: bool = False,
    ttl_seconds: int = DEFAULT_PRICE_TTL,
    ah_ttl_seconds: int | None = None,
    fetcher=None,
) -> MarketPrices:
    """Load Bazaar, Official Live AH snapshot, and optional CoflNet historical reference."""
    cache_root = Path(cache_dir)
    stale_sources: list[str] = []

    raw_bz, bz_stale = _fetch_or_cached(
        cache_root / "bazaar.json", BAZAAR_URL, ttl_seconds, refresh, fetcher, {}
    )
    if bz_stale:
        stale_sources.append("bazaar")

    eff_ah_ttl = (
        int(ah_ttl_seconds)
        if ah_ttl_seconds is not None
        else min(int(ttl_seconds), DEFAULT_AH_TTL)
    )
    raw_ah_live, ah_stale = _load_or_fetch_live_ah(
        cache_root / "ah_live.json", eff_ah_ttl, refresh, fetcher
    )
    if ah_stale:
        stale_sources.append("ah")

    # Optional historical reference (never gates live supply or marks live AH stale)
    raw_ah_est, _est_stale = _fetch_or_cached(
        cache_root / "prices_lbin.json",
        COFLNET_LBIN_URL,
        ttl_seconds,
        refresh,
        fetcher,
        {},
    )

    return MarketPrices(
        bazaar=_extract_bazaar_products(raw_bz),
        ah_live=_extract_ah_live(raw_ah_live),
        ah_pets=_extract_ah_pets(raw_ah_live),
        ah_est=_extract_ah_lbin(raw_ah_est),
        stale_sources=stale_sources,
    )


def load_hypixel_items(
    cache_dir: Path = CACHE_DIR,
    refresh: bool = False,
    fetcher=None,
) -> dict[str, dict]:
    """Load Hypixel SkyBlock items resource keyed by item id."""
    raw, _ = _fetch_or_cached(
        Path(cache_dir) / "hypixel_items.json",
        HYPIXEL_ITEMS_URL,
        DEFAULT_STATIC_TTL,
        refresh,
        fetcher,
        {},
    )
    if not isinstance(raw, dict):
        return {}
    items = raw.get("items") or []
    return {
        str(item["id"]): item
        for item in items
        if isinstance(item, dict) and item.get("id")
    }


def _load_local_or_remote_json(
    local_path: Path | None,
    cache_path: Path,
    remote_url: str,
    refresh: bool,
    fetcher,
) -> dict:
    if local_path is not None and local_path.exists():
        local_data = _read_json_safe(local_path)
        if isinstance(local_data, dict):
            return local_data

    raw, _ = _fetch_or_cached(
        cache_path, remote_url, DEFAULT_STATIC_TTL, refresh, fetcher, {}
    )
    return raw if isinstance(raw, dict) else {}


def load_neu_misc(
    instance_dir: Path | None,
    cache_dir: Path = CACHE_DIR,
    refresh: bool = False,
    fetcher=None,
    allow_network: bool = True,
) -> dict:
    """Load NEU constants/misc.json read-only from instance_dir or GitHub fallback."""
    if instance_dir is not None:
        inst = Path(instance_dir)
        for rel in (
            Path("skyhanni") / "neurepo" / "constants" / "misc.json",
            Path("meowdding-repo-cache") / "neu" / "misc.json",
            Path("config") / "skyblocker" / "item-repo" / "constants" / "misc.json",
        ):
            local_path = inst / rel
            if local_path.exists():
                local_data = _read_json_safe(local_path)
                if isinstance(local_data, dict):
                    return local_data

    cache_path = Path(cache_dir) / "neu_misc.json"
    if not allow_network and fetcher is None:
        cached = _read_json_safe(cache_path)
        return cached if isinstance(cached, dict) else {}

    return _load_local_or_remote_json(
        None, cache_path, NEU_MISC_URL, refresh, fetcher
    )


def load_enigma_souls(
    instance_dir: Path | None,
    cache_dir: Path = CACHE_DIR,
    refresh: bool = False,
    fetcher=None,
) -> dict:
    """Load SkyHanni EnigmaSouls.json read-only from instance_dir or GitHub fallback."""
    local_path = (
        Path(instance_dir) / "skyhanni" / "shrepo" / "constants" / "EnigmaSouls.json"
        if instance_dir is not None
        else None
    )
    return _load_local_or_remote_json(
        local_path,
        Path(cache_dir) / "enigma_souls.json",
        ENIGMA_SOULS_URL,
        refresh,
        fetcher,
    )


def load_attribute_shards(
    instance_dir: Path | None = None,
    cache_dir: Path = CACHE_DIR,
    refresh: bool = False,
    fetcher=None,
) -> dict:
    """Load NEU constants/attribute_shards.json read-only from instance_dir or cached GitHub fallback."""
    local_path = (
        Path(instance_dir) / "skyhanni" / "neurepo" / "constants" / "attribute_shards.json"
        if instance_dir is not None
        else None
    )
    return _load_local_or_remote_json(
        local_path,
        Path(cache_dir) / "neu_attribute_shards.json",
        ATTRIBUTE_SHARDS_URL,
        refresh,
        fetcher,
    )


def load_rift_guide(
    instance_dir: Path | None = None,
    cache_dir: Path = CACHE_DIR,
    refresh: bool = False,
    fetcher=None,
) -> dict:
    """Load NEU constants/rift_guide.json read-only from instance_dir or cached GitHub fallback."""
    local_path = (
        Path(instance_dir) / "skyhanni" / "neurepo" / "constants" / "rift_guide.json"
        if instance_dir is not None
        else None
    )
    return _load_local_or_remote_json(
        local_path,
        Path(cache_dir) / "neu_rift_guide.json",
        RIFT_GUIDE_URL,
        refresh,
        fetcher,
    )


def attribute_level_from_syphoned(
    syphoned: int, increments: list[int]
) -> tuple[int, int]:
    """Compute (current_level, partial_into_next) from syphoned shards and per-level increments."""
    rem = max(0, int(syphoned))
    level = 0
    for req in increments:
        step = int(req)
        if step <= 0 or rem < step:
            break
        rem -= step
        level += 1
    if level >= len(increments):
        return (len(increments), 0)
    return (level, rem)


def _aggregate_inputs(entries: list[str]) -> list[tuple[str, int]]:
    counts: dict[str, int] = {}
    for entry in entries:
        item_id, qty = parse_neu_ingredient(entry)
        if item_id and qty > 0:
            counts[item_id] = counts.get(item_id, 0) + qty
    return list(counts.items())


def _extract_hotm_req(data: dict) -> int | None:
    lines = list(data.get("lore") or [])
    crafttext = data.get("crafttext")
    if crafttext:
        lines.append(str(crafttext))
    for line in lines:
        cleaned = _strip_mc(str(line))
        match = _HOTM_LORE_RE.search(cleaned)
        if match:
            return int(match.group(1))
    return None


def _parse_forge_recipes(data: dict, fallback_id: str) -> list[dict]:
    entries: list[dict] = []
    display_name = _strip_mc(str(data.get("displayname") or fallback_id))
    base_hotm_req = _extract_hotm_req(data)
    for rec in data.get("recipes") or []:
        if not isinstance(rec, dict) or rec.get("type") != "forge":
            continue
        output_id = str(rec.get("overrideOutputId") or data.get("internalname") or fallback_id)
        hotm_req = FORGE_HOTM_OVERRIDES.get(output_id, base_hotm_req)
        count = int(round(float(rec.get("count", 1) or 1)))
        duration = int(round(float(rec.get("duration", 0) or 0)))
        inputs = _aggregate_inputs([str(x) for x in (rec.get("inputs") or [])])
        entries.append(
            {
                "output_id": output_id,
                "name": display_name,
                "count": count,
                "duration": duration,
                "inputs": inputs,
                "hotm_req": hotm_req,
            }
        )
    return entries


def _int_to_roman(num: int) -> str:
    val = int(num)
    if val <= 0:
        return str(num)
    parts: list[str] = []
    for arabic, roman in (
        (100, "C"),
        (90, "XC"),
        (50, "L"),
        (40, "XL"),
        (10, "X"),
        (9, "IX"),
        (5, "V"),
        (4, "IV"),
        (1, "I"),
    ):
        while val >= arabic:
            parts.append(roman)
            val -= arabic
    return "".join(parts)


def _minion_fallback_name(minion_type: str, tier: int) -> str:
    base = minion_type[:-10] if minion_type.endswith("_GENERATOR") else minion_type
    return f"{base.replace('_', ' ').title()} Minion {_int_to_roman(tier)}"


def _parse_npc_shop_minion_cost(
    cost_entries: list[object],
    minion_type: str,
    tier: int,
) -> tuple[list[tuple[str, int]], str | None] | None:
    aggregated = _aggregate_inputs([str(x) for x in cost_entries])
    prev_id = f"{minion_type}_{tier - 1}" if tier > 1 else None
    requires_prev: str | None = None
    inputs: list[tuple[str, int]] = []
    for item_id, qty in aggregated:
        if prev_id and item_id == prev_id:
            requires_prev = prev_id
        else:
            inputs.append((item_id, qty))
    if not inputs:
        return None
    return inputs, requires_prev


def _parse_minion_recipe(data: dict, minion_type: str, tier: int) -> dict | None:
    item_id_full = str(data.get("internalname") or f"{minion_type}_{tier}")
    display_name = _strip_mc(str(data.get("displayname") or item_id_full))

    rec = data.get("recipe")
    if not isinstance(rec, dict):
        recipes = data.get("recipes")
        if isinstance(recipes, list):
            for cand in recipes:
                if isinstance(cand, dict) and any(k in cand for k in _GRID_KEYS):
                    rec = cand
                    break

    if isinstance(rec, dict):
        slot_entries = [str(rec.get(k) or "") for k in _GRID_KEYS]
        if any(s.strip() for s in slot_entries):
            aggregated = _aggregate_inputs(slot_entries)
            prev_id = f"{minion_type}_{tier - 1}" if tier > 1 else None
            requires_prev: str | None = None
            inputs: list[tuple[str, int]] = []
            for item_id, qty in aggregated:
                if prev_id and item_id == prev_id:
                    requires_prev = prev_id
                else:
                    inputs.append((item_id, qty))
            return {
                "id": item_id_full,
                "name": display_name,
                "tier": tier,
                "inputs": inputs,
                "requires_prev": requires_prev,
            }

    recipes = data.get("recipes")
    if isinstance(recipes, list):
        expected_id = f"{minion_type}_{tier}"
        for cand in recipes:
            if not isinstance(cand, dict) or cand.get("type") != "npc_shop":
                continue
            res_raw = cand.get("result")
            if res_raw is not None:
                res_id, _ = parse_neu_ingredient(str(res_raw))
                if res_id and res_id not in (expected_id, item_id_full):
                    continue
            parsed_cost = _parse_npc_shop_minion_cost(
                cand.get("cost") or [], minion_type, tier
            )
            if parsed_cost is None:
                continue
            inputs, requires_prev = parsed_cost
            return {
                "id": item_id_full,
                "name": display_name,
                "tier": tier,
                "inputs": inputs,
                "requires_prev": requires_prev,
            }

    return None


def _parse_npc_shop_minion_recipes(data: dict) -> list[tuple[str, int, dict]]:
    results: list[tuple[str, int, dict]] = []
    for rec in data.get("recipes") or []:
        if not isinstance(rec, dict) or rec.get("type") != "npc_shop":
            continue
        result_id, _ = parse_neu_ingredient(str(rec.get("result") or ""))
        if not result_id:
            continue
        match = _GEN_ID_RE.match(result_id)
        if not match:
            continue
        minion_type = match.group(1)
        if minion_type in LEGACY_GENERATOR_TYPES:
            continue
        tier = int(match.group(2))
        parsed_cost = _parse_npc_shop_minion_cost(
            rec.get("cost") or [], minion_type, tier
        )
        if parsed_cost is None:
            continue
        inputs, requires_prev = parsed_cost
        results.append(
            (
                minion_type,
                tier,
                {
                    "id": result_id,
                    "name": _minion_fallback_name(minion_type, tier),
                    "tier": tier,
                    "inputs": inputs,
                    "requires_prev": requires_prev,
                },
            )
        )
    return results


def _resolve_items_dir(instance_dir: Path | None) -> tuple[Path | None, str]:
    if instance_dir is None:
        return None, "none"
    root = Path(instance_dir)
    candidates = [
        (root / "skyhanni" / "neurepo" / "items", "neurepo"),
        (root / "config" / "skyblocker" / "item-repo" / "items", "skyblocker"),
    ]
    for path, label in candidates:
        if path.is_dir():
            return path, label
    return None, "none"


def _items_dir_fingerprint(items_dir: Path) -> dict:
    file_count = 0
    max_file_mtime_ns = 0
    for entry in os.scandir(items_dir):
        if entry.name.endswith(".json"):
            file_count += 1
            try:
                mtime_ns = entry.stat().st_mtime_ns
                if mtime_ns > max_file_mtime_ns:
                    max_file_mtime_ns = mtime_ns
            except OSError:
                pass
    stat = items_dir.stat()
    return {
        "items_dir": str(items_dir),
        "file_count": file_count,
        "dir_mtime_ns": stat.st_mtime_ns,
        "max_file_mtime_ns": max_file_mtime_ns,
    }


def _parse_crafting_recipe(data: dict, fallback_id: str) -> dict | None:
    rec = data.get("recipe")
    if not isinstance(rec, dict):
        recipes = data.get("recipes")
        if isinstance(recipes, list):
            for cand in recipes:
                if (
                    isinstance(cand, dict)
                    and cand.get("type", "crafting") == "crafting"
                    and any(k in cand for k in _GRID_KEYS)
                ):
                    rec = cand
                    break
    if not isinstance(rec, dict):
        return None

    slot_entries = [str(rec.get(k) or "") for k in _GRID_KEYS]
    if not any(s.strip() for s in slot_entries):
        return None

    inputs = _aggregate_inputs(slot_entries)
    if not inputs:
        return None

    item_id = str(data.get("internalname") or fallback_id)
    return {
        "id": item_id,
        "name": _strip_mc(str(data.get("displayname") or item_id)),
        "inputs": inputs,
        "craft_req": parse_crafttext_requirement(str(data.get("crafttext") or "")),
    }


def _compile_recipe_catalog(items_dir: Path, source: str) -> dict:
    forge: list[dict] = []
    minions: dict[str, dict[int, dict]] = {}
    crafting: dict[str, dict] = {}
    gen_names: dict[str, str] = {}

    for entry in os.scandir(items_dir):
        if not entry.name.endswith(".json"):
            continue
        gen_match = _GEN_FILE_RE.match(entry.name)
        path = Path(entry.path)
        if gen_match:
            minion_type = gen_match.group(1)
            if minion_type in LEGACY_GENERATOR_TYPES:
                continue
            data = _read_json_safe(path)
            if not isinstance(data, dict):
                continue
            tier = int(gen_match.group(2))
            if data.get("displayname"):
                gen_names[f"{minion_type}_{tier}"] = _strip_mc(str(data["displayname"]))
            parsed = _parse_minion_recipe(data, minion_type, tier)
            if parsed is not None:
                minions.setdefault(minion_type, {})[tier] = parsed
            continue

        try:
            raw = path.read_bytes()
        except OSError:
            continue
        has_forge = b'"forge"' in raw
        has_craft = b'"recipe"' in raw or b'"A1"' in raw or b'"B2"' in raw
        has_npc_minion = b'"npc_shop"' in raw and b"_GENERATOR_" in raw
        if not has_forge and not has_craft and not has_npc_minion:
            continue
        try:
            data = json.loads(raw.decode("utf-8", errors="replace"))
        except (json.JSONDecodeError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        if has_forge:
            forge.extend(_parse_forge_recipes(data, path.stem))
        if has_craft:
            parsed_craft = _parse_crafting_recipe(data, path.stem)
            if parsed_craft is not None:
                crafting[parsed_craft["id"]] = parsed_craft
        if has_npc_minion:
            for minion_type, tier, parsed_npc in _parse_npc_shop_minion_recipes(data):
                minions.setdefault(minion_type, {}).setdefault(tier, parsed_npc)

    for tiers_map in minions.values():
        for entry in tiers_map.values():
            if entry["id"] in gen_names:
                entry["name"] = gen_names[entry["id"]]

    if 12 not in minions.get("COPPER_GENERATOR", {}):
        minions.setdefault("COPPER_GENERATOR", {})[12] = {
            "id": "COPPER_GENERATOR_12",
            "name": gen_names.get("COPPER_GENERATOR_12") or "Copper Minion XII",
            "tier": 12,
            "inputs": [
                ("ENCHANTED_COPPER_BLOCK", 16),
                ("SKYBLOCK_COIN", 2_000_000),
            ],
            "requires_prev": "COPPER_GENERATOR_11",
        }

    forge.sort(key=lambda item: item["output_id"])
    return {
        "forge": forge,
        "minions": minions,
        "crafting": crafting,
        "source": source,
    }


def _normalize_catalog(raw: dict) -> dict:
    forge: list[dict] = []
    for entry in raw.get("forge") or []:
        if not isinstance(entry, dict):
            continue
        forge.append(
            {
                "output_id": str(entry["output_id"]),
                "name": str(entry["name"]),
                "count": int(entry["count"]),
                "duration": int(entry["duration"]),
                "inputs": [(str(k), int(v)) for k, v in (entry.get("inputs") or [])],
                "hotm_req": int(entry["hotm_req"]) if entry.get("hotm_req") is not None else None,
            }
        )

    minions: dict[str, dict[int, dict]] = {}
    for mtype, tiers in (raw.get("minions") or {}).items():
        if not isinstance(tiers, dict):
            continue
        norm_tiers: dict[int, dict] = {}
        for tier_key, entry in tiers.items():
            if not isinstance(entry, dict):
                continue
            tier_int = int(tier_key)
            norm_tiers[tier_int] = {
                "id": str(entry["id"]),
                "name": str(entry["name"]),
                "tier": int(entry.get("tier", tier_int)),
                "inputs": [(str(k), int(v)) for k, v in (entry.get("inputs") or [])],
                "requires_prev": (
                    str(entry["requires_prev"]) if entry.get("requires_prev") else None
                ),
            }
        minions[str(mtype)] = norm_tiers

    crafting: dict[str, dict] = {}
    for cid, entry in (raw.get("crafting") or {}).items():
        if not isinstance(entry, dict):
            continue
        crafting[str(cid)] = {
            "id": str(entry.get("id") or cid),
            "name": str(entry.get("name") or cid),
            "inputs": [(str(k), int(v)) for k, v in (entry.get("inputs") or [])],
            "craft_req": entry.get("craft_req") if isinstance(entry.get("craft_req"), dict) else None,
        }

    return {
        "forge": forge,
        "minions": minions,
        "crafting": crafting,
        "source": str(raw.get("source") or "none"),
    }


def load_recipe_catalog(
    instance_dir: Path | None,
    cache_dir: Path = CACHE_DIR,
    refresh: bool = False,
) -> dict:
    """Compile or reuse cached NEU Forge, Minion, and Crafting recipes from local mod repos."""
    cache_path = Path(cache_dir) / "opt_catalog.json"
    items_dir, source = _resolve_items_dir(instance_dir)

    if items_dir is None:
        cached = _read_json_safe(cache_path)
        if isinstance(cached, dict):
            return _normalize_catalog(cached)
        return {"forge": [], "minions": {}, "crafting": {}, "source": "none"}

    fingerprint = _items_dir_fingerprint(items_dir)
    if not refresh:
        cached = _read_json_safe(cache_path)
        if (
            isinstance(cached, dict)
            and cached.get("schema_version") == CATALOG_SCHEMA_VERSION
            and cached.get("fingerprint") == fingerprint
        ):
            return _normalize_catalog(cached)

    compiled = _compile_recipe_catalog(items_dir, source)
    payload = {
        "schema_version": CATALOG_SCHEMA_VERSION,
        "fingerprint": fingerprint,
        "source": compiled["source"],
        "forge": compiled["forge"],
        "minions": compiled["minions"],
        "crafting": compiled["crafting"],
    }
    _write_json_atomic(cache_path, payload)
    return _normalize_catalog(compiled)
