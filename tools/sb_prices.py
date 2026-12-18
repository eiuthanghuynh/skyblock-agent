#!/usr/bin/env python3
"""Live market pricing, SkyBlock constants loader, and fast NEU recipe catalog."""

from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import time
import urllib.error
import urllib.request

if sys.stdout is not None and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parent.parent
CACHE_DIR = Path(__file__).resolve().parent / ".cache"
UA = "SkyblockAgent/2.0 (official public API CLI)"

BAZAAR_URL = "https://api.hypixel.net/v2/skyblock/bazaar"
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

DEFAULT_PRICE_TTL = 900
DEFAULT_STATIC_TTL = 86400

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


@dataclass
class MarketPrices:
    """Normalized Bazaar + CoflNet AH LBIN snapshot with tax-aware lookup helpers."""

    bazaar: dict[str, dict] = field(default_factory=dict)
    ah_lbin: dict[str, float] = field(default_factory=dict)
    stale_sources: list[str] = field(default_factory=list)

    def buy_price(self, item_id: str, mode: str = "instant") -> tuple[float | None, str]:
        """Return (unit_buy_price, source) using Bazaar, AH LBIN, or nominal tool cost."""
        if mode not in ("instant", "order"):
            raise ValueError(f"Unsupported buy mode: {mode}")

        bz_entry = self.bazaar.get(item_id)
        if isinstance(bz_entry, dict):
            qs = bz_entry.get("quick_status") or {}
            key = "buyPrice" if mode == "instant" else "sellPrice"
            raw = qs.get(key)
            if raw is not None and float(raw) > 0:
                return (float(raw), "bazaar")

        ah_val = self.ah_lbin.get(item_id)
        if ah_val is not None and float(ah_val) > 0:
            return (float(ah_val), "ah")

        if item_id in NOMINAL_TOOL_COSTS:
            return (NOMINAL_TOOL_COSTS[item_id], "nominal")

        return (None, "missing")

    def sell_price(
        self, item_id: str, mode: str = "offer", apply_tax: bool = True
    ) -> tuple[float | None, str]:
        """Return (unit_sell_price, source) after Bazaar (1.25%) or AH (1%/2%) tax."""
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
                    val *= 0.9875
                return (val, "bazaar")

        ah_val = self.ah_lbin.get(item_id)
        if ah_val is not None and float(ah_val) > 0:
            val = float(ah_val)
            if apply_tax:
                val *= 0.99 if val < 1_000_000 else 0.98
            return (val, "ah")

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


def load_market_prices(
    cache_dir: Path = CACHE_DIR,
    refresh: bool = False,
    ttl_seconds: int = DEFAULT_PRICE_TTL,
    fetcher=None,
) -> MarketPrices:
    """Load Bazaar and CoflNet LBIN prices with TTL caching and stale-cache fallback."""
    cache_root = Path(cache_dir)
    stale_sources: list[str] = []

    raw_bz, bz_stale = _fetch_or_cached(
        cache_root / "bazaar.json", BAZAAR_URL, ttl_seconds, refresh, fetcher, {}
    )
    if bz_stale:
        stale_sources.append("bazaar")

    raw_ah, ah_stale = _fetch_or_cached(
        cache_root / "prices_lbin.json", COFLNET_LBIN_URL, ttl_seconds, refresh, fetcher, {}
    )
    if ah_stale:
        stale_sources.append("ah")

    return MarketPrices(
        bazaar=_extract_bazaar_products(raw_bz),
        ah_lbin=_extract_ah_lbin(raw_ah),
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
) -> dict:
    """Load NEU constants/misc.json read-only from instance_dir or GitHub fallback."""
    local_path = (
        Path(instance_dir) / "skyhanni" / "neurepo" / "constants" / "misc.json"
        if instance_dir is not None
        else None
    )
    return _load_local_or_remote_json(
        local_path, Path(cache_dir) / "neu_misc.json", NEU_MISC_URL, refresh, fetcher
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
    hotm_req = _extract_hotm_req(data)
    for rec in data.get("recipes") or []:
        if not isinstance(rec, dict) or rec.get("type") != "forge":
            continue
        output_id = str(rec.get("overrideOutputId") or data.get("internalname") or fallback_id)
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


def _parse_minion_recipe(data: dict, minion_type: str, tier: int) -> dict | None:
    rec = data.get("recipe")
    if not isinstance(rec, dict):
        recipes = data.get("recipes")
        if isinstance(recipes, list):
            for cand in recipes:
                if isinstance(cand, dict) and any(k in cand for k in _GRID_KEYS):
                    rec = cand
                    break
    if not isinstance(rec, dict):
        return None

    slot_entries = [str(rec.get(k) or "") for k in _GRID_KEYS]
    if not any(s.strip() for s in slot_entries):
        return None

    aggregated = _aggregate_inputs(slot_entries)
    prev_id = f"{minion_type}_{tier - 1}" if tier > 1 else None
    requires_prev: str | None = None
    inputs: list[tuple[str, int]] = []
    for item_id, qty in aggregated:
        if prev_id and item_id == prev_id:
            requires_prev = prev_id
        else:
            inputs.append((item_id, qty))

    item_id_full = str(data.get("internalname") or f"{minion_type}_{tier}")
    return {
        "id": item_id_full,
        "name": _strip_mc(str(data.get("displayname") or item_id_full)),
        "tier": tier,
        "inputs": inputs,
        "requires_prev": requires_prev,
    }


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
    file_count = sum(1 for entry in os.scandir(items_dir) if entry.name.endswith(".json"))
    stat = items_dir.stat()
    return {
        "items_dir": str(items_dir),
        "file_count": file_count,
        "dir_mtime_ns": stat.st_mtime_ns,
    }


def _compile_recipe_catalog(items_dir: Path, source: str) -> dict:
    forge: list[dict] = []
    minions: dict[str, dict[int, dict]] = {}

    for entry in os.scandir(items_dir):
        if not entry.name.endswith(".json"):
            continue
        gen_match = _GEN_FILE_RE.match(entry.name)
        path = Path(entry.path)
        if gen_match:
            data = _read_json_safe(path)
            if not isinstance(data, dict):
                continue
            minion_type = gen_match.group(1)
            tier = int(gen_match.group(2))
            parsed = _parse_minion_recipe(data, minion_type, tier)
            if parsed is not None:
                minions.setdefault(minion_type, {})[tier] = parsed
            continue

        try:
            raw = path.read_bytes()
        except OSError:
            continue
        if b'"forge"' not in raw:
            continue
        try:
            data = json.loads(raw.decode("utf-8", errors="replace"))
        except (json.JSONDecodeError, ValueError):
            continue
        if isinstance(data, dict):
            forge.extend(_parse_forge_recipes(data, path.stem))

    forge.sort(key=lambda item: item["output_id"])
    return {"forge": forge, "minions": minions, "source": source}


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

    return {
        "forge": forge,
        "minions": minions,
        "source": str(raw.get("source") or "none"),
    }


def load_recipe_catalog(
    instance_dir: Path | None,
    cache_dir: Path = CACHE_DIR,
    refresh: bool = False,
) -> dict:
    """Compile or reuse cached NEU Forge and Minion recipes from local mod item repos."""
    cache_path = Path(cache_dir) / "opt_catalog.json"
    items_dir, source = _resolve_items_dir(instance_dir)

    if items_dir is None:
        cached = _read_json_safe(cache_path)
        if isinstance(cached, dict):
            return _normalize_catalog(cached)
        return {"forge": [], "minions": {}, "source": "none"}

    fingerprint = _items_dir_fingerprint(items_dir)
    if not refresh:
        cached = _read_json_safe(cache_path)
        if isinstance(cached, dict) and cached.get("fingerprint") == fingerprint:
            return _normalize_catalog(cached)

    compiled = _compile_recipe_catalog(items_dir, source)
    payload = {
        "fingerprint": fingerprint,
        "source": compiled["source"],
        "forge": compiled["forge"],
        "minions": compiled["minions"],
    }
    _write_json_atomic(cache_path, payload)
    return _normalize_catalog(compiled)
