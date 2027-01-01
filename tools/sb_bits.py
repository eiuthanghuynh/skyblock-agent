#!/usr/bin/env python3
"""Bits-to-Coins shop analyzer and Booster Cookie ROI calculator."""

import math
from pathlib import Path
import sys
import time
import unicodedata
import urllib.error

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from sb_constants import BAZAAR_BASE_TAX, ah_bin_fees  # noqa: E402
import sb_ironman  # noqa: E402
import sb_prices  # noqa: E402
import sb_volume  # noqa: E402

BASE_BITS_PER_COOKIE: int = 4800
BZ_TAX_RATE: float = BAZAAR_BASE_TAX
ELIZABETH_CACHE_TTL_SEC: int = 86400

ELIZABETH_NPC_URL = (
    "https://raw.githubusercontent.com/NotEnoughUpdates/NotEnoughUpdates-REPO/"
    "master/items/ELIZABETH_NPC.json"
)
FAME_RANK_URL = (
    "https://raw.githubusercontent.com/hannibal002/SkyHanni-REPO/"
    "main/constants/FameRank.json"
)

DEFAULT_FAME_RANKS: dict[str, dict] = {
    "NEW_PLAYER": {"name": "New player", "fame_required": 0, "bits_multiplier": 1.0, "votes": 1},
    "SETTLER": {"name": "Settler", "fame_required": 20_000, "bits_multiplier": 1.1, "votes": 1},
    "CITIZEN": {"name": "Citizen", "fame_required": 80_000, "bits_multiplier": 1.2, "votes": 2},
    "CONTRIBUTOR": {"name": "Contributor", "fame_required": 200_000, "bits_multiplier": 1.3, "votes": 3},
    "PHILANTHROPIST": {"name": "Philanthropist", "fame_required": 400_000, "bits_multiplier": 1.4, "votes": 5},
    "PATRON": {"name": "Patron", "fame_required": 800_000, "bits_multiplier": 1.6, "votes": 10},
    "FAMOUS_PLAYER": {"name": "Famous Player", "fame_required": 1_500_000, "bits_multiplier": 1.8, "votes": 20},
    "ATTACHE": {"name": "Attaché", "fame_required": 3_000_000, "bits_multiplier": 1.9, "votes": 25},
    "AMBASSADOR": {"name": "Ambassador", "fame_required": 10_000_000, "bits_multiplier": 2.0, "votes": 50},
    "STATESPERSON": {"name": "Statesperson", "fame_required": 20_000_000, "bits_multiplier": 2.04, "votes": 75},
    "SENATOR": {"name": "Senator", "fame_required": 33_000_000, "bits_multiplier": 2.08, "votes": 100},
    "DIGNITARY": {"name": "Dignitary", "fame_required": 50_000_000, "bits_multiplier": 2.12, "votes": 100},
    "COUNCILOR": {"name": "Councilor", "fame_required": 72_000_000, "bits_multiplier": 2.16, "votes": 100},
    "MINISTER": {"name": "Minister", "fame_required": 100_000_000, "bits_multiplier": 2.2, "votes": 100},
    "PREMIER": {"name": "Premier", "fame_required": 135_000_000, "bits_multiplier": 2.22, "votes": 100},
    "CHANCELLOR": {"name": "Chancellor", "fame_required": 178_000_000, "bits_multiplier": 2.24, "votes": 100},
    "SUPREME": {"name": "Supreme", "fame_required": 230_000_000, "bits_multiplier": 2.26, "votes": 100},
    "OVERSEER": {"name": "Overseer", "fame_required": 250_000_000, "bits_multiplier": 2.28, "votes": 100},
    "REGENT": {"name": "Regent", "fame_required": 290_000_000, "bits_multiplier": 2.3, "votes": 100},
    "VICEROY": {"name": "Viceroy", "fame_required": 330_000_000, "bits_multiplier": 2.32, "votes": 100},
    "SOVEREIGN": {"name": "Sovereign", "fame_required": 370_000_000, "bits_multiplier": 2.34, "votes": 100},
    "ARCHON": {"name": "Archon", "fame_required": 410_000_000, "bits_multiplier": 2.36, "votes": 100},
    "IMPERATOR": {"name": "Imperator", "fame_required": 450_000_000, "bits_multiplier": 2.38, "votes": 100},
    "PARAGON": {"name": "Paragon", "fame_required": 500_000_000, "bits_multiplier": 2.4, "votes": 100},
}

_ROMAN_SMALL = {1: "I", 2: "II", 3: "III", 4: "IV", 5: "V", 6: "VI", 7: "VII", 8: "VIII", 9: "IX", 10: "X"}


def _fold_ascii(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", str(text or ""))
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def _parse_elizabeth_recipes(raw: object) -> list[dict]:
    if not isinstance(raw, dict):
        return []
    recipes = raw.get("recipes")
    if not isinstance(recipes, list):
        return []

    parsed: list[dict] = []
    for rec in recipes:
        if not isinstance(rec, dict) or rec.get("type") != "npc_shop":
            continue
        result_id, result_qty = sb_prices.parse_neu_ingredient(str(rec.get("result") or ""))
        if not result_id or result_qty <= 0:
            continue

        bits_cost = 0
        extra_map: dict[str, int] = {}
        for cost_entry in rec.get("cost") or []:
            cid, cqty = sb_prices.parse_neu_ingredient(str(cost_entry))
            if not cid or cqty <= 0:
                continue
            if cid == "SKYBLOCK_BIT":
                bits_cost += cqty
            else:
                extra_map[cid] = extra_map.get(cid, 0) + cqty

        if bits_cost <= 0:
            continue
        parsed.append(
            {
                "result_id": result_id,
                "result_qty": result_qty,
                "bits_cost": bits_cost,
                "extra_costs": list(extra_map.items()),
            }
        )
    return parsed


def _normalize_cached_catalog(raw: object) -> list[dict]:
    if not isinstance(raw, list):
        return []
    out: list[dict] = []
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        result_id = str(entry.get("result_id") or "").strip()
        try:
            bits_cost = int(entry.get("bits_cost") or 0)
            result_qty = max(1, int(entry.get("result_qty") or 1))
        except (TypeError, ValueError):
            continue
        if not result_id or bits_cost <= 0:
            continue
        extras: list[tuple[str, int]] = []
        for ex in entry.get("extra_costs") or []:
            if isinstance(ex, (list, tuple)) and len(ex) == 2:
                ex_id = str(ex[0] or "").strip()
                try:
                    ex_qty = int(ex[1])
                except (TypeError, ValueError):
                    continue
                if ex_id and ex_qty > 0:
                    extras.append((ex_id, ex_qty))
        out.append(
            {
                "result_id": result_id,
                "result_qty": result_qty,
                "bits_cost": bits_cost,
                "extra_costs": extras,
            }
        )
    return out


def load_bits_shop_catalog(
    instance_dir: Path | None = None,
    *,
    cache_dir: Path | None = None,
    refresh: bool = False,
    fetcher=None,
) -> tuple[list[dict], bool]:
    """Load Elizabeth Bits Shop recipes from local NEUREPO or cached GitHub fallback."""
    if instance_dir is not None:
        local_path = Path(instance_dir) / "skyhanni" / "neurepo" / "items" / "ELIZABETH_NPC.json"
        if local_path.is_file():
            local_raw = sb_prices._read_json_safe(local_path)
            local_parsed = _parse_elizabeth_recipes(local_raw)
            if local_parsed:
                return local_parsed, False

    cache_root = Path(cache_dir) if cache_dir is not None else sb_prices.CACHE_DIR
    cache_path = cache_root / "neu_elizabeth_bits.json"

    if not refresh and cache_path.exists():
        try:
            age = time.time() - cache_path.stat().st_mtime
        except OSError:
            age = ELIZABETH_CACHE_TTL_SEC + 1
        if age < ELIZABETH_CACHE_TTL_SEC:
            cached = _normalize_cached_catalog(sb_prices._read_json_safe(cache_path))
            if cached:
                return cached, False

    fn = fetcher or sb_prices._default_fetch_json
    try:
        remote_raw = fn(ELIZABETH_NPC_URL)
        parsed = _parse_elizabeth_recipes(remote_raw)
        if parsed:
            sb_prices._write_json_atomic(cache_path, parsed)
            return parsed, False
    except (
        urllib.error.URLError,
        TimeoutError,
        OSError,
        ValueError,
        TypeError,
    ):
        pass

    stale = _normalize_cached_catalog(sb_prices._read_json_safe(cache_path))
    if stale:
        return stale, True
    return [], True


def _normalize_fame_ranks(raw: object) -> dict[str, dict]:
    if not isinstance(raw, dict):
        return {}
    rank_map = raw.get("fame_rank") if isinstance(raw.get("fame_rank"), dict) else raw
    if not isinstance(rank_map, dict):
        return {}
    out: dict[str, dict] = {}
    for k, v in rank_map.items():
        if not isinstance(v, dict):
            continue
        key = str(k).strip().upper()
        try:
            mult = float(v.get("bits_multiplier") or 0.0)
        except (TypeError, ValueError):
            continue
        if not key or mult <= 0.0:
            continue
        out[key] = dict(v)
    return out


def load_fame_ranks(
    instance_dir: Path | None = None,
    *,
    cache_dir: Path | None = None,
    refresh: bool = False,
    fetcher=None,
) -> dict[str, dict]:
    """Load SkyHanni FameRank multipliers, falling back cleanly to DEFAULT_FAME_RANKS."""
    if instance_dir is not None:
        local_path = Path(instance_dir) / "skyhanni" / "shrepo" / "constants" / "FameRank.json"
        if local_path.is_file():
            norm = _normalize_fame_ranks(sb_prices._read_json_safe(local_path))
            if norm:
                return norm

    cache_root = Path(cache_dir) if cache_dir is not None else sb_prices.CACHE_DIR
    cache_path = cache_root / "sh_fame_rank.json"
    if not refresh and cache_path.exists():
        try:
            age = time.time() - cache_path.stat().st_mtime
        except OSError:
            age = ELIZABETH_CACHE_TTL_SEC + 1
        if age < ELIZABETH_CACHE_TTL_SEC:
            cached = _normalize_fame_ranks(sb_prices._read_json_safe(cache_path))
            if cached:
                return cached

    if refresh or fetcher is not None:
        fn = fetcher or sb_prices._default_fetch_json
        try:
            remote_raw = fn(FAME_RANK_URL)
            norm = _normalize_fame_ranks(remote_raw)
            if norm:
                sb_prices._write_json_atomic(cache_path, {"fame_rank": norm})
                return norm
        except (
            urllib.error.URLError,
            TimeoutError,
            OSError,
            ValueError,
            TypeError,
        ):
            pass

    return {k: dict(v) for k, v in DEFAULT_FAME_RANKS.items()}


def resolve_fame_rank(
    fame_rank: str,
    fame_ranks: dict[str, dict] | None = None,
) -> tuple[str, dict]:
    """Resolve a Fame Rank key or display name to (canonical_key, rank_dict)."""
    ranks = fame_ranks if fame_ranks else DEFAULT_FAME_RANKS
    norm_ranks = {str(k).strip().upper(): v for k, v in ranks.items()}

    raw = str(fame_rank or "").strip()
    if not raw:
        raise ValueError("Fame rank must not be empty.")
    key_cand = _fold_ascii(raw).upper().replace("-", "_").replace(" ", "_")
    if key_cand in norm_ranks:
        return key_cand, norm_ranks[key_cand]

    folded = _fold_ascii(raw).casefold()
    for k, info in norm_ranks.items():
        if _fold_ascii(str(info.get("name") or "")).casefold() == folded:
            return k, info

    valid = ", ".join(norm_ranks.keys())
    raise ValueError(f"Unknown fame rank {fame_rank!r}. Valid ranks: {valid}")


def _positive_finite_float(raw: object) -> float | None:
    if isinstance(raw, bool) or raw is None:
        return None
    try:
        val = float(raw)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(val) or val <= 0.0:
        return None
    return val


def _price_single_market_id(
    market_id: str,
    prices: sb_prices.MarketPrices,
    *,
    sell_mode: str,
) -> dict:
    bz_entry = prices.bazaar.get(market_id)
    if isinstance(bz_entry, dict):
        qs = bz_entry.get("quick_status")
        if isinstance(qs, dict):
            key = "buyPrice" if sell_mode == "offer" else "sellPrice"
            gross = _positive_finite_float(qs.get(key))
            if gross is not None:
                tax = gross * BZ_TAX_RATE
                net = gross * (1.0 - BZ_TAX_RATE)
                return {
                    "market_id": market_id,
                    "source": "bazaar",
                    "gross_price": gross,
                    "fee": 0.0,
                    "tax": tax,
                    "net_proceeds": net,
                    "low_liq": False,
                    "ah_count": None,
                    "status": "ok",
                }

    ah_entry = prices.ah_live.get(market_id)
    ah_count = 0
    lbin = None
    if isinstance(ah_entry, dict):
        raw_count = ah_entry.get("count")
        if not isinstance(raw_count, bool) and raw_count is not None:
            try:
                c_val = float(raw_count)
                if math.isfinite(c_val):
                    ah_count = int(c_val)
            except (TypeError, ValueError):
                ah_count = 0
        lbin = _positive_finite_float(ah_entry.get("lowest"))

    if ah_count > 0 and lbin is not None:
        fee, claim_tax = ah_bin_fees(lbin)
        net = max(0.0, lbin - fee - claim_tax)
        return {
            "market_id": market_id,
            "source": "ah",
            "gross_price": lbin,
            "fee": fee,
            "tax": claim_tax,
            "net_proceeds": net,
            "low_liq": ah_count <= 2,
            "ah_count": ah_count,
            "status": "ok",
        }

    return {
        "market_id": market_id,
        "source": "missing",
        "gross_price": None,
        "fee": 0.0,
        "tax": 0.0,
        "net_proceeds": None,
        "low_liq": False,
        "ah_count": 0,
        "status": "no_supply",
    }


def _resolve_attribute_shard_bazaar_id(
    item_id: str,
    shards_catalog: dict | None,
) -> str:
    attrs = (shards_catalog or {}).get("attributes") if isinstance(shards_catalog, dict) else None
    if isinstance(attrs, list):
        target_up = item_id.upper()
        for entry in attrs:
            if not isinstance(entry, dict):
                continue
            internal = str(entry.get("internalName") or "").strip().upper()
            if internal == target_up:
                bz_name = str(entry.get("bazaarName") or "").strip()
                if bz_name:
                    return bz_name
                break
    core = item_id[len("ATTRIBUTE_SHARD_") :]
    if ";" in core:
        core = core.split(";", 1)[0]
    return f"SHARD_{core}"


def resolve_bits_item_market(
    item_id: str,
    prices: sb_prices.MarketPrices,
    *,
    shards_catalog: dict | None = None,
    items_by_id: dict[str, dict] | None = None,
    sell_mode: str = "offer",
) -> dict:
    """Resolve a Bits Shop item ID to live Bazaar/AH net proceeds, taxes, and liquidity."""
    if sell_mode not in ("offer", "instant"):
        raise ValueError(f"Unsupported sell mode: {sell_mode}")

    item_meta = items_by_id.get(item_id) if isinstance(items_by_id, dict) else None
    untradeable = bool(isinstance(item_meta, dict) and item_meta.get("soulbound"))

    if item_id == "ACCESSORY_ENRICHMENT":
        candidates = sorted(
            {
                k
                for k in (*prices.bazaar.keys(), *prices.ah_live.keys())
                if k.startswith("TALISMAN_ENRICHMENT_")
            }
        )
        priced_candidates: list[dict] = []
        for cand_id in candidates:
            priced = _price_single_market_id(cand_id, prices, sell_mode=sell_mode)
            if priced["net_proceeds"] is not None:
                priced_candidates.append(priced)

        if priced_candidates:
            priced_candidates.sort(
                key=lambda r: (
                    not r["low_liq"],
                    r["net_proceeds"] if r["net_proceeds"] is not None else -1.0,
                    r["market_id"],
                ),
                reverse=True,
            )
            best = priced_candidates[0]
            if untradeable:
                return {
                    "item_id": item_id,
                    "market_id": best["market_id"],
                    "source": "untradeable",
                    "gross_price": None,
                    "fee": 0.0,
                    "tax": 0.0,
                    "net_proceeds": None,
                    "low_liq": False,
                    "ah_count": 0,
                    "untradeable": True,
                    "status": "untradeable",
                }
            return {"item_id": item_id, "untradeable": False, **best}
        market_id = "ACCESSORY_ENRICHMENT"
    elif item_id.startswith("ATTRIBUTE_SHARD_"):
        market_id = _resolve_attribute_shard_bazaar_id(item_id, shards_catalog)
    elif ";" in item_id:
        ench_name, ench_tier = item_id.split(";", 1)
        market_id = f"ENCHANTMENT_{ench_name}_{ench_tier}"
    else:
        market_id = item_id

    if untradeable:
        return {
            "item_id": item_id,
            "market_id": market_id,
            "source": "untradeable",
            "gross_price": None,
            "fee": 0.0,
            "tax": 0.0,
            "net_proceeds": None,
            "low_liq": False,
            "ah_count": 0,
            "untradeable": True,
            "status": "untradeable",
        }

    priced = _price_single_market_id(market_id, prices, sell_mode=sell_mode)
    return {"item_id": item_id, "untradeable": False, **priced}


def _item_display_name(
    item_id: str,
    *,
    items_by_id: dict[str, dict] | None = None,
    shards_catalog: dict | None = None,
) -> str:
    if isinstance(items_by_id, dict):
        meta = items_by_id.get(item_id)
        if isinstance(meta, dict) and meta.get("name"):
            return sb_prices._strip_mc(str(meta["name"]))

    if item_id.startswith("ATTRIBUTE_SHARD_") and isinstance(shards_catalog, dict):
        target_up = item_id.upper()
        for entry in shards_catalog.get("attributes") or []:
            if (
                isinstance(entry, dict)
                and str(entry.get("internalName") or "").strip().upper() == target_up
            ):
                dname = str(entry.get("displayName") or "").strip()
                if dname:
                    return f"{dname} Shard"

    if ";" in item_id:
        base, tier_raw = item_id.split(";", 1)
        tier_label = _ROMAN_SMALL.get(int(tier_raw), tier_raw) if tier_raw.isdigit() else tier_raw
        return f"{base.replace('_', ' ').title()} {tier_label}"

    return item_id.replace("_", " ").title()


def _extract_bits_available(community_center: dict | None) -> int:
    if not isinstance(community_center, dict):
        return 0
    raw = community_center.get("bits_available")
    if raw is None:
        raw = community_center.get("bitsAvailable")
    if isinstance(raw, (int, float)) and not isinstance(raw, bool) and math.isfinite(raw):
        return max(0, int(raw))
    return 0


def compute_bits_roi(
    prices: sb_prices.MarketPrices,
    catalog: list[dict],
    *,
    fame_ranks: dict[str, dict] | None = None,
    fame_rank: str | None = None,
    community_center: dict | None = None,
    shards_catalog: dict | None = None,
    items_by_id: dict[str, dict] | None = None,
    buy_mode: str = "instant",
    sell_mode: str = "offer",
    include_all: bool = False,
    top: int = 15,
    ironman: bool = False,
    volume_map: dict[str, dict] | None = None,
    allow_volume_network: bool = False,
    refresh_volume: bool = False,
    volume_cache_path: Path | None = None,
) -> dict:
    """Rank Bits Shop items by after-tax coins/Bit (or Ironman utility priority) and Booster Cookie ROI."""
    if buy_mode not in ("instant", "order"):
        raise ValueError(f"Unsupported buy mode: {buy_mode}")
    if sell_mode not in ("offer", "instant"):
        raise ValueError(f"Unsupported sell mode: {sell_mode}")
    if top is not None and top < 0:
        raise ValueError("top must be >= 0")

    ranks = fame_ranks if fame_ranks else DEFAULT_FAME_RANKS
    norm_ranks = {str(k).strip().upper(): v for k, v in ranks.items()}

    if fame_rank is not None:
        if not str(fame_rank).strip():
            raise ValueError("Fame rank must not be empty.")
        rank_key, rank_info = resolve_fame_rank(fame_rank, norm_ranks)
        rank_source = "cli"
    elif isinstance(community_center, dict) and community_center.get("rank"):
        try:
            rank_key, rank_info = resolve_fame_rank(
                str(community_center["rank"]), norm_ranks
            )
            rank_source = "skyblockapi"
        except ValueError:
            rank_key = "NEW_PLAYER"
            rank_info = norm_ranks.get(rank_key, DEFAULT_FAME_RANKS["NEW_PLAYER"])
            rank_source = "default"
    else:
        rank_key = "NEW_PLAYER"
        rank_info = norm_ranks.get(rank_key, DEFAULT_FAME_RANKS["NEW_PLAYER"])
        rank_source = "default"

    multiplier = float(rank_info.get("bits_multiplier") or 1.0)
    rank_name = str(rank_info.get("name") or rank_key)
    bits_per_cookie = int(round(BASE_BITS_PER_COOKIE * multiplier))

    cookie_cost, cookie_source = prices.buy_price("BOOSTER_COOKIE", mode=buy_mode)

    if ironman:
        return _compute_bits_ironman(
            prices=prices,
            catalog=catalog,
            rank_key=rank_key,
            rank_name=rank_name,
            rank_source=rank_source,
            multiplier=multiplier,
            bits_per_cookie=bits_per_cookie,
            cookie_cost=cookie_cost,
            cookie_source=cookie_source,
            community_center=community_center,
            shards_catalog=shards_catalog,
            items_by_id=items_by_id,
            buy_mode=buy_mode,
            sell_mode=sell_mode,
            include_all=include_all,
            top=top,
        )

    catalog_by_id = {
        str(entry["result_id"]): entry
        for entry in catalog
        if isinstance(entry, dict) and entry.get("result_id")
    }

    all_rows: list[dict] = []
    for entry in catalog:
        item_id = str(entry["result_id"])
        result_qty = max(1, int(entry.get("result_qty") or 1))
        base_bits = int(entry["bits_cost"])
        extra_costs = list(entry.get("extra_costs") or [])

        mkt = resolve_bits_item_market(
            item_id,
            prices,
            shards_catalog=shards_catalog,
            items_by_id=items_by_id,
            sell_mode=sell_mode,
        )
        gross_proceeds = (
            mkt["net_proceeds"] * result_qty
            if mkt["net_proceeds"] is not None
            else None
        )

        effective_bits = base_bits
        extra_coin_cost = 0.0
        notes: list[str] = []
        missing_extra = False
        for ex_id, ex_qty in extra_costs:
            ex_price, ex_src = prices.buy_price(ex_id, mode=buy_mode)
            if ex_price is not None and ex_src in ("bazaar", "ah"):
                extra_coin_cost += ex_price * ex_qty
                notes.append(f"net of {ex_id} @ {sb_prices.fmt_coins(ex_price)}")
            elif ex_id in catalog_by_id:
                ex_bits = int(catalog_by_id[ex_id]["bits_cost"]) * ex_qty
                effective_bits += ex_bits
                notes.append(
                    f"no {ex_id} market price; {base_bits:,} + {ex_bits:,} = {effective_bits:,} Bits"
                )
            else:
                missing_extra = True
                notes.append(f"missing extra cost price for {ex_id}")

        if mkt["market_id"] != item_id:
            notes.append(f"via {mkt['market_id']}")

        if gross_proceeds is not None and not missing_extra and effective_bits > 0:
            net_coin_gain = gross_proceeds - extra_coin_cost
            coins_per_bit = net_coin_gain / effective_bits
        else:
            net_coin_gain = None
            coins_per_bit = None

        all_rows.append(
            {
                "item_id": item_id,
                "name": _item_display_name(
                    item_id, items_by_id=items_by_id, shards_catalog=shards_catalog
                ),
                "market_id": mkt["market_id"],
                "source": mkt["source"],
                "bits_cost": base_bits,
                "effective_bits": effective_bits,
                "extra_costs": extra_costs,
                "extra_coin_cost": extra_coin_cost,
                "gross_price": mkt["gross_price"],
                "fee": mkt["fee"],
                "tax": mkt["tax"],
                "net_proceeds": mkt["net_proceeds"],
                "net_coin_gain": net_coin_gain,
                "coins_per_bit": coins_per_bit,
                "low_liq": mkt["low_liq"],
                "ah_count": mkt["ah_count"],
                "untradeable": mkt["untradeable"],
                "status": mkt["status"],
                "note": "; ".join(notes),
            }
        )

    all_rows.sort(
        key=lambda r: (
            r["coins_per_bit"] is not None,
            r["coins_per_bit"] if r["coins_per_bit"] is not None else float("-inf"),
            -r["effective_bits"],
            r["item_id"],
        ),
        reverse=True,
    )

    def _is_hidden(row: dict) -> bool:
        if row["untradeable"] or row["coins_per_bit"] is None:
            return True
        if row["source"] == "ah" and (row["ah_count"] or 0) == 0:
            return True
        return row["status"] == "no_supply"

    actionable_rows = [r for r in all_rows if not _is_hidden(r)]
    hidden_count = len(all_rows) - len(actionable_rows)

    eff_vol_map = volume_map
    if isinstance(volume_map, dict):
        eff_vol_map = dict(volume_map)
        for row in all_rows:
            if row["market_id"] not in eff_vol_map and row["item_id"] in eff_vol_map:
                eff_vol_map[row["market_id"]] = eff_vol_map[row["item_id"]]

    vol_items = [
        (
            row["market_id"],
            row["source"] == "bazaar",
            (prices.bazaar.get(row["market_id"]) or {}).get("quick_status")
            if row["source"] == "bazaar"
            else None,
            row["ah_count"] if row["source"] == "ah" else None,
        )
        for row in actionable_rows
    ]
    resolved_vols = sb_volume.resolve_items_volume_map(
        vol_items,
        volume_map=eff_vol_map,
        allow_network=allow_volume_network,
        refresh=refresh_volume,
        max_network_items=25,
        cache_path=volume_cache_path,
    )

    for row in all_rows:
        vol = resolved_vols.get(row["market_id"])
        if vol is None:
            vol = sb_volume.normalize_volume_entry(
                eff_vol_map.get(row["market_id"]) if isinstance(eff_vol_map, dict) else None,
                item_id=row["market_id"],
                is_bazaar=(row["source"] == "bazaar"),
                bz_quick_status=(prices.bazaar.get(row["market_id"]) or {}).get("quick_status")
                if row["source"] == "bazaar"
                else None,
                active_listings=row["ah_count"] if row["source"] == "ah" else None,
            )
        tier = str(vol.get("demand_tier") or "UNKNOWN")
        hts = bool(vol.get("hard_to_sell"))
        row["volume"] = vol
        row["demand_tier"] = tier
        row["hard_to_sell"] = hts
        row["days_of_supply"] = vol.get("days_of_supply")
        if tier == "UNKNOWN":
            row["low_liq"] = (
                row["source"] == "ah"
                and row["ah_count"] is not None
                and int(row["ah_count"]) <= 2
            )
        else:
            row["low_liq"] = (tier in ("LOW", "ILLIQUID")) or hts

    rows_pool = all_rows if include_all else actionable_rows
    displayed_rows = rows_pool[:top] if top and top > 0 else rows_pool

    liquid_candidates = [
        r for r in actionable_rows if not r["low_liq"] and not r["hard_to_sell"]
    ]
    if liquid_candidates:
        best_liquid = liquid_candidates[0]
        best_liquid_fallback = False
    elif actionable_rows:
        best_liquid = actionable_rows[0]
        best_liquid_fallback = True
    else:
        best_liquid = None
        best_liquid_fallback = False

    best_cpb = best_liquid["coins_per_bit"] if best_liquid is not None else None
    break_even_cpb = (
        cookie_cost / bits_per_cookie
        if cookie_cost is not None and bits_per_cookie > 0
        else None
    )
    if cookie_cost is not None and best_cpb is not None:
        cookie_gross = bits_per_cookie * best_cpb
        cookie_net = cookie_gross - cookie_cost
    else:
        cookie_gross = None
        cookie_net = None

    bits_available = _extract_bits_available(community_center)
    if bits_available > 0 and best_cpb is not None:
        available_bits_value: float | None = bits_available * best_cpb
    elif bits_available == 0:
        available_bits_value = 0.0
    else:
        available_bits_value = None

    return {
        "fame_rank": rank_key,
        "fame_rank_name": rank_name,
        "rank_source": rank_source,
        "multiplier": multiplier,
        "bits_per_cookie": bits_per_cookie,
        "cookie_cost": cookie_cost,
        "cookie_source": cookie_source,
        "buy_mode": buy_mode,
        "sell_mode": sell_mode,
        "best_liquid": best_liquid,
        "best_liquid_fallback": best_liquid_fallback,
        "best_cpb": best_cpb,
        "cookie_gross": cookie_gross,
        "cookie_net": cookie_net,
        "break_even_cpb": break_even_cpb,
        "bits_available": bits_available,
        "available_bits_value": available_bits_value,
        "rows": displayed_rows,
        "all_rows": all_rows,
        "actionable_count": len(actionable_rows),
        "total_count": len(all_rows),
        "hidden_count": hidden_count,
        "include_all": include_all,
        "stale_sources": list(prices.stale_sources or []),
        "ironman": False,
    }


def _compute_bits_ironman(
    *,
    prices: sb_prices.MarketPrices,
    catalog: list[dict],
    rank_key: str,
    rank_name: str,
    rank_source: str,
    multiplier: float,
    bits_per_cookie: int,
    cookie_cost: float | None,
    cookie_source: str,
    community_center: dict | None,
    shards_catalog: dict | None,
    items_by_id: dict[str, dict] | None,
    buy_mode: str,
    sell_mode: str,
    include_all: bool,
    top: int,
) -> dict:
    bits_available = _extract_bits_available(community_center)
    priority_index = {
        item_id: idx for idx, item_id in enumerate(sb_ironman.IRONMAN_UTILITY_BITS_PRIORITY)
    }

    all_rows: list[dict] = []
    for entry in catalog:
        if not isinstance(entry, dict) or not entry.get("result_id"):
            continue
        item_id = str(entry["result_id"])
        bits_cost = int(entry["bits_cost"])
        extra_costs = list(entry.get("extra_costs") or [])
        priority_rank = priority_index.get(item_id)
        can_buy = bits_available >= bits_cost
        bits_needed = max(0, bits_cost - bits_available)
        cookies_needed = (
            math.ceil(bits_cost / bits_per_cookie) if bits_per_cookie > 0 else None
        )
        all_rows.append(
            {
                "item_id": item_id,
                "name": _item_display_name(
                    item_id, items_by_id=items_by_id, shards_catalog=shards_catalog
                ),
                "market_id": item_id,
                "source": "ironman",
                "bits_cost": bits_cost,
                "effective_bits": bits_cost,
                "extra_costs": extra_costs,
                "extra_coin_cost": 0.0,
                "gross_price": None,
                "fee": 0.0,
                "tax": 0.0,
                "net_proceeds": None,
                "net_coin_gain": None,
                "coins_per_bit": None,
                "low_liq": False,
                "ah_count": None,
                "untradeable": False,
                "priority_rank": priority_rank,
                "can_buy": can_buy,
                "bits_needed": bits_needed,
                "cookies_needed": cookies_needed,
                "status": "CAN BUY" if can_buy else f"Need {bits_needed:,} more Bits",
                "note": "",
            }
        )

    all_rows.sort(
        key=lambda r: (
            0 if r["priority_rank"] is not None else 1,
            r["priority_rank"] if r["priority_rank"] is not None else 9999,
            0 if r["can_buy"] else 1,
            r["bits_cost"],
            r["item_id"],
        )
    )
    priority_rows = [r for r in all_rows if r["priority_rank"] is not None]
    rows_pool = all_rows if (include_all or not priority_rows) else priority_rows
    hidden_count = len(all_rows) - len(rows_pool)
    displayed_rows = rows_pool[:top] if top and top > 0 else rows_pool

    cookie_cost_per_bit = (
        cookie_cost / bits_per_cookie
        if cookie_cost is not None and bits_per_cookie > 0
        else None
    )

    return {
        "fame_rank": rank_key,
        "fame_rank_name": rank_name,
        "rank_source": rank_source,
        "multiplier": multiplier,
        "bits_per_cookie": bits_per_cookie,
        "cookie_cost": cookie_cost,
        "cookie_source": cookie_source,
        "cookie_cost_per_bit": cookie_cost_per_bit,
        "buy_mode": buy_mode,
        "sell_mode": sell_mode,
        "best_liquid": None,
        "best_liquid_fallback": False,
        "best_cpb": None,
        "cookie_gross": None,
        "cookie_net": None,
        "break_even_cpb": cookie_cost_per_bit,
        "bits_available": bits_available,
        "available_bits_value": None,
        "rows": displayed_rows,
        "all_rows": all_rows,
        "actionable_count": len(rows_pool),
        "total_count": len(all_rows),
        "hidden_count": hidden_count,
        "include_all": include_all,
        "stale_sources": list(prices.stale_sources or []),
        "ironman": True,
    }


def _format_bits_roi_ironman(res: dict) -> str:
    lines: list[str] = ["=== Ironman Bits Utility & Booster Cookie Guide ==="]
    if res.get("mode_warning"):
        lines.append(f"[!] {res['mode_warning']}")
    lines.append(
        "[IRONMAN] AH/BZ sell arbitrage disabled — showing Special Bazaar Booster Cookie cost & utility priorities."
    )
    stale = res.get("stale_sources") or []
    if stale:
        lines.append(f"[WARN] Stale market cache: {', '.join(stale)}")

    lines.append(
        f"Fame Rank: {res['fame_rank_name']} ({res['fame_rank']}, {res['multiplier']:.2f}x"
        f" via {res['rank_source']}) | Bits/Cookie: {res['bits_per_cookie']:,}"
    )
    cookie_str = sb_prices.fmt_coins(res.get("cookie_cost"))
    cpb_cost_str = sb_prices.fmt_coins(res.get("cookie_cost_per_bit"))
    lines.append(
        f"Special Bazaar Booster Cookie ({res['buy_mode']} buy): {cookie_str} -> "
        f"{res['bits_per_cookie']:,} Bits ({cpb_cost_str}/Bit cost)"
    )
    bits_avail = int(res.get("bits_available") or 0)
    lines.append(f"Available Bits: {bits_avail:,}")

    rows = res.get("rows") or []
    lines.append("")
    if not rows:
        lines.append("  (no Bits Shop items to display)")
    else:
        lines.append(
            f"  {'Item':<32} {'Prio':>4} {'Bits':>8} {'Cookies':>7}  {'Status'}"
        )
        for row in rows:
            name = str(row["name"])
            if len(name) > 32:
                name = name[:29] + "..."
            pr = row.get("priority_rank")
            prio_str = f"#{pr + 1}" if pr is not None else "-"
            bits_str = f"{row['bits_cost']:,}"
            cookies_str = (
                f"{row['cookies_needed']}" if row.get("cookies_needed") is not None else "-"
            )
            extra = row.get("extra_costs") or []
            extra_note = (
                " (+ " + ", ".join(f"{qty}x {eid}" for eid, qty in extra) + ")"
                if extra
                else ""
            )
            lines.append(
                f"  {name:<32} {prio_str:>4} {bits_str:>8} {cookies_str:>7}  {row['status']}{extra_note}"
            )

    if not res.get("include_all") and res.get("hidden_count"):
        lines.append(
            f"({res['hidden_count']} cosmetic/non-priority items hidden; pass --include-all to show all {res['total_count']})"
        )
    return "\n".join(lines)


def format_bits_roi(res: dict) -> str:
    """Format Bits-to-Coins Shop ROI and Booster Cookie summary into readable text."""
    if res.get("ironman"):
        return _format_bits_roi_ironman(res)
    lines: list[str] = ["=== Bits-to-Coins Shop & Booster Cookie ROI ==="]
    stale = res.get("stale_sources") or []
    if stale:
        lines.append(f"[WARN] Stale market cache: {', '.join(stale)}")

    rank_line = (
        f"Fame Rank: {res['fame_rank_name']} ({res['fame_rank']}, {res['multiplier']:.2f}x"
        f" via {res['rank_source']}) | Bits/Cookie: {res['bits_per_cookie']:,}"
    )
    lines.append(rank_line)

    cookie_str = sb_prices.fmt_coins(res.get("cookie_cost"))
    lines.append(
        f"Booster Cookie ({res['buy_mode']} buy): {cookie_str}"
        f" | Break-even: {sb_prices.fmt_coins(res.get('break_even_cpb'))}/Bit"
    )

    best = res.get("best_liquid")
    if best is not None:
        best_tag = " [LOW-LIQ FALLBACK]" if res.get("best_liquid_fallback") else ""
        net_val = res.get("cookie_net")
        if net_val is not None:
            status_lbl = "PROFIT" if net_val >= 0 else "LOSS"
            net_str = f"{'+' if net_val >= 0 else ''}{sb_prices.fmt_coins(net_val)} ({status_lbl})"
        else:
            net_str = "N/A"
        lines.append(
            f"Best Liquid Item{best_tag}: {best['name']} ({best['item_id']}) @ "
            f"{sb_prices.fmt_coins(res.get('best_cpb'))}/Bit | "
            f"Cookie Gross: {sb_prices.fmt_coins(res.get('cookie_gross'))} | Net: {net_str}"
        )
    else:
        lines.append("Best Liquid Item: N/A (no priced Bits Shop items)")

    bits_avail = int(res.get("bits_available") or 0)
    if bits_avail > 0:
        lines.append(
            f"Available Bits: {bits_avail:,} -> ~{sb_prices.fmt_coins(res.get('available_bits_value'))}"
        )

    lines.append(
        f"Pricing: sell={res['sell_mode']} (BZ {BZ_TAX_RATE * 100:.2f}% tax / AH BIN fee+claim tax)"
    )

    rows = res.get("rows") or []
    lines.append("")
    if not rows:
        lines.append("  (no Bits Shop items to display)")
    else:
        lines.append(
            f"  {'Item':<28} {'Src':<4} {'Bits':>7} {'Net':>10} {'Coins/Bit':>9}  {'Sold(1d/7d/30d)':<32} {'Notes / Flags'}"
        )
        for row in rows:
            name = str(row["name"])
            if len(name) > 28:
                name = name[:25] + "..."
            src = {"bazaar": "BZ", "ah": "AH", "untradeable": "SB", "missing": "-"}.get(
                row["source"], row["source"][:3].upper()
            )
            bits_str = f"{row['effective_bits']:,}"
            net_str = sb_prices.fmt_coins(row["net_coin_gain"])
            cpb_str = sb_prices.fmt_coins(row["coins_per_bit"])

            vol = row.get("volume") or {}
            tier = str(row.get("demand_tier") or vol.get("demand_tier") or "UNKNOWN")
            vol_str = "-" if row["untradeable"] else sb_volume.format_volume_compact(vol)

            flags: list[str] = []
            if tier == "UNKNOWN" and row["low_liq"]:
                flags.append(f"[LOW-LIQ] (ah={row['ah_count']})")
            if row["untradeable"]:
                flags.append("[UNTRADEABLE]")
            elif row["status"] == "no_supply":
                flags.append("[NO SUPPLY]")
            if row["note"]:
                flags.append(row["note"])
            flag_str = " ".join(flags)

            lines.append(
                f"  {name:<28} {src:<4} {bits_str:>7} {net_str:>10} {cpb_str:>9}  {vol_str:<32}"
                + (f" {flag_str}" if flag_str else "")
            )

    if not res.get("include_all") and res.get("hidden_count"):
        lines.append(
            f"({res['hidden_count']} untradeable/0-supply items hidden; pass --include-all to show all {res['total_count']})"
        )
    return "\n".join(lines)
