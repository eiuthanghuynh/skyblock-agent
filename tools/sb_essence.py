#!/usr/bin/env python3
"""Essence Shop SkyBlock XP optimizer and Gear Star-Upgrade cost breakdown."""

import heapq
import math
from pathlib import Path
import sys
import time
import urllib.error

if sys.stdout is not None and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from sb_constants import ESSENCE_PERK_SB_XP  # noqa: E402
import sb_prices  # noqa: E402

ESSENCE_CACHE_TTL_SEC: int = 86400

EXCLUDED_ESSENCE_SHOPS: frozenset[str] = frozenset({"ESSENCE_SUN_GECKO"})

NEU_ESSENCE_SHOPS_URL: str = (
    "https://raw.githubusercontent.com/NotEnoughUpdates/NotEnoughUpdates-REPO/"
    "master/constants/essenceshops.json"
)
NEU_ESSENCE_COSTS_URL: str = (
    "https://raw.githubusercontent.com/NotEnoughUpdates/NotEnoughUpdates-REPO/"
    "master/constants/essencecosts.json"
)

_GEAR_LIST_CONTAINERS: tuple[str, ...] = (
    "armor",
    "equipment",
    "inventory",
    "wardrobe",
    "equipment_wardrobe",
    "ender_chest",
    "personal_vault",
)


def _safe_nonneg_int(val: object) -> int:
    if val is None or isinstance(val, bool):
        return 0
    if isinstance(val, int):
        return max(0, val)
    if isinstance(val, float):
        if not math.isfinite(val):
            return 0
        return max(0, int(val))
    try:
        return max(0, int(str(val).strip()))
    except (TypeError, ValueError):
        return 0


def _canonical_shop_id(raw_key: object) -> str:
    cleaned = str(raw_key or "").strip().upper()
    if not cleaned:
        return ""
    return cleaned if cleaned.startswith("ESSENCE_") else f"ESSENCE_{cleaned}"


def _shop_display_name(shop_id: str) -> str:
    body = shop_id[8:] if shop_id.startswith("ESSENCE_") else shop_id
    return body.replace("_", " ").title()


def _perk_sb_xp(tier_index: int) -> int:
    if 0 <= tier_index < len(ESSENCE_PERK_SB_XP):
        return ESSENCE_PERK_SB_XP[tier_index]
    return ESSENCE_PERK_SB_XP[-1]


def _is_valid_essence_shops(data: object) -> bool:
    if not isinstance(data, dict) or not data:
        return False
    for shop_key, perks in data.items():
        if not str(shop_key).strip() or not isinstance(perks, dict):
            continue
        for perk_val in perks.values():
            if not isinstance(perk_val, dict):
                continue
            costs = perk_val.get("costs")
            if isinstance(costs, list) and len(costs) > 0:
                if any(
                    isinstance(c, (int, float))
                    and not isinstance(c, bool)
                    and math.isfinite(float(c))
                    and float(c) > 0
                    for c in costs
                ):
                    return True
    return False


def _is_valid_essence_costs(data: object) -> bool:
    if not isinstance(data, dict) or not data:
        return False
    for entry in data.values():
        if not isinstance(entry, dict):
            continue
        etype = str(entry.get("type") or "").strip()
        if not etype:
            continue
        for k, v in entry.items():
            if (
                str(k).isdigit()
                and int(str(k)) > 0
                and isinstance(v, (int, float))
                and not isinstance(v, bool)
                and math.isfinite(float(v))
                and float(v) >= 0
            ):
                return True
    return False


def _load_neu_essence_catalog(
    filename: str,
    cache_filename: str,
    remote_url: str,
    validator,
    instance_dir: Path | None = None,
    *,
    cache_dir: Path | None = None,
    refresh: bool = False,
    allow_network: bool = True,
    fetcher=None,
) -> tuple[dict, bool]:
    if instance_dir is not None:
        local_path = Path(instance_dir) / "skyhanni" / "neurepo" / "constants" / filename
        if local_path.is_file():
            local_raw = sb_prices._read_json_safe(local_path)
            if validator(local_raw):
                return local_raw, False

    cache_root = Path(cache_dir) if cache_dir is not None else sb_prices.CACHE_DIR
    cache_path = cache_root / cache_filename

    if not refresh and cache_path.exists():
        try:
            age = time.time() - cache_path.stat().st_mtime
        except OSError:
            age = ESSENCE_CACHE_TTL_SEC + 1
        if age < ESSENCE_CACHE_TTL_SEC:
            cached = sb_prices._read_json_safe(cache_path)
            if validator(cached):
                return cached, False

    if allow_network:
        fn = fetcher or sb_prices._default_fetch_json
        try:
            remote_raw = fn(remote_url)
            if validator(remote_raw):
                sb_prices._write_json_atomic(cache_path, remote_raw)
                return remote_raw, False
        except (
            urllib.error.URLError,
            TimeoutError,
            OSError,
            ValueError,
            TypeError,
        ):
            pass

    stale = sb_prices._read_json_safe(cache_path)
    if validator(stale):
        return stale, True
    return {}, True


def load_essence_shops_catalog(
    instance_dir: Path | None = None,
    *,
    cache_dir: Path | None = None,
    refresh: bool = False,
    allow_network: bool = True,
    fetcher=None,
) -> tuple[dict, bool]:
    """Load NEU essenceshops.json from local NEUREPO, 24h cache, GitHub raw, or stale cache."""
    return _load_neu_essence_catalog(
        "essenceshops.json",
        "neu_essenceshops.json",
        NEU_ESSENCE_SHOPS_URL,
        _is_valid_essence_shops,
        instance_dir=instance_dir,
        cache_dir=cache_dir,
        refresh=refresh,
        allow_network=allow_network,
        fetcher=fetcher,
    )


def load_essence_costs_catalog(
    instance_dir: Path | None = None,
    *,
    cache_dir: Path | None = None,
    refresh: bool = False,
    allow_network: bool = True,
    fetcher=None,
) -> tuple[dict, bool]:
    """Load NEU essencecosts.json from local NEUREPO, 24h cache, GitHub raw, or stale cache."""
    return _load_neu_essence_catalog(
        "essencecosts.json",
        "neu_essencecosts.json",
        NEU_ESSENCE_COSTS_URL,
        _is_valid_essence_costs,
        instance_dir=instance_dir,
        cache_dir=cache_dir,
        refresh=refresh,
        allow_network=allow_network,
        fetcher=fetcher,
    )


def _extract_owned_balances(detail: dict | None) -> dict[str, int]:
    essence_block = detail.get("essence") if isinstance(detail, dict) else None
    raw_balances = essence_block.get("balances") if isinstance(essence_block, dict) else None
    if not isinstance(raw_balances, dict):
        return {}
    balances: dict[str, int] = {}
    for raw_key, raw_amt in raw_balances.items():
        shop_id = _canonical_shop_id(raw_key)
        if not shop_id or shop_id in EXCLUDED_ESSENCE_SHOPS:
            continue
        amt = _safe_nonneg_int(raw_amt)
        if amt > 0:
            balances[shop_id] = balances.get(shop_id, 0) + amt
    return balances


def _lookup_buy_price(
    prices: sb_prices.MarketPrices | None, item_id: str, buy_mode: str
) -> float | None:
    if prices is None:
        return None
    raw_price, _src = prices.buy_price(item_id, buy_mode)
    if (
        raw_price is None
        or isinstance(raw_price, bool)
        or not math.isfinite(float(raw_price))
        or float(raw_price) <= 0.0
    ):
        return None
    return float(raw_price)


def compute_essence_shop_plan(
    detail: dict | None,
    shops_catalog: dict,
    prices: sb_prices.MarketPrices | None,
    *,
    shop: str | None = None,
    buy_mode: str = "instant",
    top: int = 15,
    include_maxed: bool = False,
    ironman: bool = False,
) -> dict:
    """Rank Essence Shop perk upgrades globally by opportunity cost (bz_cost / sb_xp)."""
    if isinstance(top, bool) or (top is not None and top < 0):
        raise ValueError("--top must be >= 0 (use 0 to show all rows).")
    if buy_mode not in ("instant", "order"):
        raise ValueError(f"Unsupported buy mode: {buy_mode}")

    shop_filter: str | None = None
    if shop is not None and str(shop).strip():
        shop_filter = _canonical_shop_id(shop)

    essence_block = detail.get("essence") if isinstance(detail, dict) else None
    raw_perks = essence_block.get("perks") if isinstance(essence_block, dict) else None
    perks_map = raw_perks if isinstance(raw_perks, dict) else {}

    owned_balances = _extract_owned_balances(detail)
    working_balances = dict(owned_balances)

    shop_summaries: dict[str, dict] = {}
    unpriced_shops: list[str] = []
    maxed_perks: list[dict] = []
    heap: list[tuple] = []
    perk_defs: dict[tuple[str, str], dict] = {}

    global_earned_xp = 0
    global_remaining_xp = 0
    global_total_xp = 0
    scoped_earned_xp = 0
    scoped_remaining_xp = 0
    scoped_total_xp = 0

    if isinstance(shops_catalog, dict):
        for raw_shop_id, raw_shop_perks in shops_catalog.items():
            shop_id = _canonical_shop_id(raw_shop_id)
            if (
                not shop_id
                or shop_id in EXCLUDED_ESSENCE_SHOPS
                or not isinstance(raw_shop_perks, dict)
            ):
                continue

            shop_name = _shop_display_name(shop_id)
            in_scope = shop_filter is None or shop_id == shop_filter
            unit_price = None if ironman else _lookup_buy_price(prices, shop_id, buy_mode)
            if in_scope and not ironman and unit_price is None:
                unpriced_shops.append(shop_id)

            shop_earned = 0
            shop_remaining = 0
            shop_total = 0

            for raw_perk_id, perk_entry in raw_shop_perks.items():
                if not isinstance(perk_entry, dict):
                    continue
                costs_raw = perk_entry.get("costs")
                if not isinstance(costs_raw, list) or not costs_raw:
                    continue
                costs = [_safe_nonneg_int(c) for c in costs_raw]
                max_level = len(costs)
                perk_id = str(raw_perk_id).strip()
                if not perk_id:
                    continue
                perk_name = str(perk_entry.get("name") or perk_id).strip()
                cur_level = min(max_level, _safe_nonneg_int(perks_map.get(perk_id, 0)))

                earned_xp = sum(_perk_sb_xp(i) for i in range(cur_level))
                total_xp = sum(_perk_sb_xp(i) for i in range(max_level))
                rem_xp = total_xp - earned_xp

                shop_earned += earned_xp
                shop_remaining += rem_xp
                shop_total += total_xp

                if not in_scope:
                    continue

                if cur_level >= max_level:
                    maxed_perks.append(
                        {
                            "shop_id": shop_id,
                            "shop_name": shop_name,
                            "perk_id": perk_id,
                            "perk_name": perk_name,
                            "level": cur_level,
                            "max_level": max_level,
                            "earned_sb_xp": earned_xp,
                        }
                    )
                else:
                    perk_defs[(shop_id, perk_id)] = {
                        "shop_id": shop_id,
                        "shop_name": shop_name,
                        "perk_id": perk_id,
                        "perk_name": perk_name,
                        "costs": costs,
                        "max_level": max_level,
                        "unit_price": unit_price,
                    }
                    first_cost = costs[cur_level]
                    first_xp = _perk_sb_xp(cur_level)
                    first_bz = (
                        first_cost * unit_price if unit_price is not None else None
                    )
                    first_cpx = (
                        first_bz / first_xp
                        if (first_bz is not None and first_xp > 0)
                        else None
                    )
                    if ironman:
                        sort_cpx = first_cost / first_xp if first_xp > 0 else float("inf")
                    else:
                        sort_cpx = first_cpx if first_cpx is not None else float("inf")
                    heapq.heappush(
                        heap,
                        (sort_cpx, shop_id, perk_id, cur_level),
                    )

            global_earned_xp += shop_earned
            global_remaining_xp += shop_remaining
            global_total_xp += shop_total
            if in_scope:
                scoped_earned_xp += shop_earned
                scoped_remaining_xp += shop_remaining
                scoped_total_xp += shop_total

            shop_summaries[shop_id] = {
                "shop_id": shop_id,
                "shop_name": shop_name,
                "earned_sb_xp": shop_earned,
                "remaining_sb_xp": shop_remaining,
                "total_sb_xp": shop_total,
                "owned_essence": owned_balances.get(shop_id, 0),
                "unit_price": unit_price,
            }

    all_steps: list[dict] = []
    total_bz_cost = 0.0
    total_net_buy_cost = 0.0

    while heap:
        _sort_cpx, shop_id, perk_id, tier_idx = heapq.heappop(heap)
        pdef = perk_defs[(shop_id, perk_id)]
        unit_price = pdef["unit_price"]
        essence_cost = pdef["costs"][tier_idx]
        sb_xp = _perk_sb_xp(tier_idx)

        avail = working_balances.get(shop_id, 0)
        owned_used = min(avail, essence_cost)
        working_balances[shop_id] = avail - owned_used
        missing_essence = essence_cost - owned_used

        bz_cost = essence_cost * unit_price if unit_price is not None else None
        net_buy_cost = missing_essence * unit_price if unit_price is not None else None
        coins_per_sb_xp = (
            bz_cost / sb_xp if (bz_cost is not None and sb_xp > 0) else None
        )

        if bz_cost is not None:
            total_bz_cost += bz_cost
        if net_buy_cost is not None:
            total_net_buy_cost += net_buy_cost

        all_steps.append(
            {
                "rank": len(all_steps) + 1,
                "shop_id": shop_id,
                "shop_name": pdef["shop_name"],
                "perk_id": perk_id,
                "perk_name": pdef["perk_name"],
                "from_level": tier_idx,
                "to_level": tier_idx + 1,
                "max_level": pdef["max_level"],
                "essence_cost": essence_cost,
                "owned_essence_used": owned_used,
                "missing_essence": missing_essence,
                "unit_price": unit_price,
                "bz_cost": bz_cost,
                "net_buy_cost": net_buy_cost,
                "sb_xp": sb_xp,
                "coins_per_sb_xp": coins_per_sb_xp,
            }
        )

        next_idx = tier_idx + 1
        if next_idx < pdef["max_level"]:
            next_cost = pdef["costs"][next_idx]
            next_xp = _perk_sb_xp(next_idx)
            next_bz = next_cost * unit_price if unit_price is not None else None
            next_cpx = (
                next_bz / next_xp if (next_bz is not None and next_xp > 0) else None
            )
            if ironman:
                next_sort = next_cost / next_xp if next_xp > 0 else float("inf")
            else:
                next_sort = next_cpx if next_cpx is not None else float("inf")
            heapq.heappush(heap, (next_sort, shop_id, perk_id, next_idx))

    displayed = all_steps[:top] if (top is not None and top > 0) else all_steps

    diag_parts: list[str] = []
    if detail is None or not isinstance(essence_block, dict):
        diag_parts.append(
            "No essence data in profile detail (assuming 0 perks and 0 balances)."
        )
    if shop_filter is not None:
        if shop_filter in EXCLUDED_ESSENCE_SHOPS:
            diag_parts.append(
                f"Shop '{shop_filter}' is excluded (non-Bazaar Sun Gecko essence)."
            )
        elif shop_filter not in shop_summaries:
            diag_parts.append(f"No Essence shop matched '{shop}'.")
    if unpriced_shops:
        names = ", ".join(_shop_display_name(s) for s in sorted(unpriced_shops))
        diag_parts.append(f"Missing Bazaar prices for: {names}")

    return {
        "steps": displayed,
        "total_steps": len(all_steps),
        "shop_filter": shop_filter,
        "buy_mode": "ironman" if ironman else buy_mode,
        "ironman": ironman,
        "top": top,
        "include_maxed": include_maxed,
        "total_remaining_sb_xp": scoped_remaining_xp,
        "earned_sb_xp": scoped_earned_xp,
        "total_possible_sb_xp": scoped_total_xp,
        "global_remaining_sb_xp": global_remaining_xp,
        "global_earned_sb_xp": global_earned_xp,
        "global_total_sb_xp": global_total_xp,
        "total_bz_cost": None if ironman else total_bz_cost,
        "total_net_buy_cost": None if ironman else total_net_buy_cost,
        "owned_balances": owned_balances,
        "shop_summaries": shop_summaries,
        "maxed_perks": maxed_perks,
        "unpriced_shops": sorted(unpriced_shops),
        "partial": bool(unpriced_shops),
        "diagnostic": " | ".join(diag_parts),
    }


def _iter_player_gear(detail: dict | None):
    gear = detail.get("gear") if isinstance(detail, dict) else None
    if not isinstance(gear, dict):
        return
    for loc in _GEAR_LIST_CONTAINERS:
        entries = gear.get(loc)
        if not isinstance(entries, list):
            continue
        for item in entries:
            if isinstance(item, dict):
                yield loc, item
    backpacks = gear.get("backpacks")
    if isinstance(backpacks, dict):
        for bp_slot, bp_items in sorted(
            backpacks.items(),
            key=lambda kv: (0, int(kv[0])) if str(kv[0]).isdigit() else (1, str(kv[0])),
        ):
            if not isinstance(bp_items, list):
                continue
            for item in bp_items:
                if isinstance(item, dict):
                    yield f"backpack:{bp_slot}", item


def compute_gear_star_costs(
    detail: dict | None,
    essence_costs_catalog: dict,
    prices: sb_prices.MarketPrices | None,
    *,
    buy_mode: str = "instant",
    gear_filter: str | None = None,
    ironman: bool = False,
) -> dict:
    """Compute remaining Essence & extra item upgrade costs for all starable player gear."""
    if buy_mode not in ("instant", "order"):
        raise ValueError(f"Unsupported buy mode: {buy_mode}")

    filter_norm = str(gear_filter).strip().lower() if gear_filter else ""
    owned_balances = _extract_owned_balances(detail)
    costs_map = essence_costs_catalog if isinstance(essence_costs_catalog, dict) else {}

    matched_items: list[dict] = []
    unpriced_essence_types: set[str] = set()

    for loc, item in _iter_player_gear(detail):
        item_id = str(item.get("id") or "").strip()
        if not item_id:
            continue
        cost_entry = costs_map.get(item_id)
        if not isinstance(cost_entry, dict):
            continue

        item_name = sb_prices._strip_mc(str(item.get("name") or item_id)).strip()
        if filter_norm:
            if (
                filter_norm not in item_id.lower()
                and filter_norm not in item_name.lower()
            ):
                continue

        star_keys = sorted(
            int(str(k))
            for k in cost_entry.keys()
            if str(k).isdigit() and int(str(k)) > 0
        )
        if not star_keys:
            continue
        max_essence_star = max(star_keys)
        cur_star = _safe_nonneg_int(item.get("stars", 0))

        raw_type = str(cost_entry.get("type") or "").strip()
        essence_shop_id = _canonical_shop_id(raw_type)
        essence_type = raw_type or _shop_display_name(essence_shop_id)
        owned_available = owned_balances.get(essence_shop_id, 0)
        unit_price = (
            None
            if ironman
            else (_lookup_buy_price(prices, essence_shop_id, buy_mode) if essence_shop_id else None)
        )

        if cur_star >= max_essence_star:
            note = (
                "5★ Essence complete (stars 6–10 require Master Stars)"
                if max_essence_star == 5
                else f"{max_essence_star}★ Essence complete"
            )
            matched_items.append(
                {
                    "location": loc,
                    "id": item_id,
                    "name": item_name,
                    "cur_star": cur_star,
                    "max_essence_star": max_essence_star,
                    "complete": True,
                    "note": note,
                    "essence_type": essence_type,
                    "essence_shop_id": essence_shop_id,
                    "essence_needed": 0,
                    "owned_available": owned_available,
                    "missing_essence": 0,
                    "unit_price": unit_price,
                    "essence_bz_cost": None if ironman else 0.0,
                    "net_essence_buy_cost": None if ironman else 0.0,
                    "extra_coins": 0,
                    "tradeable_extra_items": [],
                    "extra_items_cost": 0.0,
                    "soulbound_or_unpriced_reqs": [],
                    "total_buy_cost": None if ironman else 0.0,
                    "net_buy_cost": None if ironman else 0.0,
                    "partial": False,
                }
            )
            continue

        if not ironman and unit_price is None and essence_shop_id:
            unpriced_essence_types.add(essence_shop_id)

        essence_needed = 0
        extra_coins = 0
        extra_item_totals: dict[str, int] = {}
        items_by_star = (
            cost_entry.get("items")
            if isinstance(cost_entry.get("items"), dict)
            else {}
        )

        for star in range(cur_star + 1, max_essence_star + 1):
            s_key = str(star)
            if s_key in cost_entry:
                essence_needed += _safe_nonneg_int(cost_entry[s_key])
            raw_reqs = items_by_star.get(s_key)
            if isinstance(raw_reqs, list):
                for req_str in raw_reqs:
                    req_id, qty = sb_prices.parse_neu_ingredient(str(req_str))
                    if not req_id or qty <= 0:
                        continue
                    if req_id == "SKYBLOCK_COIN":
                        extra_coins += qty
                    else:
                        extra_item_totals[req_id] = extra_item_totals.get(req_id, 0) + qty

        tradeable_extra_items: list[dict] = []
        soulbound_or_unpriced_reqs: list[dict] = []
        extra_items_cost = 0.0

        for req_id, qty in sorted(extra_item_totals.items()):
            req_price = None if ironman else _lookup_buy_price(prices, req_id, buy_mode)
            if req_price is not None:
                cost = req_price * qty
                extra_items_cost += cost
                tradeable_extra_items.append(
                    {
                        "item_id": req_id,
                        "qty": qty,
                        "unit_price": req_price,
                        "cost": cost,
                    }
                )
            else:
                soulbound_or_unpriced_reqs.append({"item_id": req_id, "qty": qty})

        missing_essence = max(0, essence_needed - owned_available)
        essence_bz_cost = (
            essence_needed * unit_price if unit_price is not None else None
        )
        net_essence_buy_cost = (
            missing_essence * unit_price if unit_price is not None else None
        )
        total_buy_cost = (
            essence_bz_cost + extra_coins + extra_items_cost
            if essence_bz_cost is not None
            else None
        )
        net_buy_cost = (
            net_essence_buy_cost + extra_coins + extra_items_cost
            if net_essence_buy_cost is not None
            else None
        )
        item_partial = (not ironman) and (bool(soulbound_or_unpriced_reqs) or total_buy_cost is None)

        matched_items.append(
            {
                "location": loc,
                "id": item_id,
                "name": item_name,
                "cur_star": cur_star,
                "max_essence_star": max_essence_star,
                "complete": False,
                "note": "",
                "essence_type": essence_type,
                "essence_shop_id": essence_shop_id,
                "essence_needed": essence_needed,
                "owned_available": owned_available,
                "missing_essence": missing_essence,
                "unit_price": unit_price,
                "essence_bz_cost": essence_bz_cost,
                "net_essence_buy_cost": net_essence_buy_cost,
                "extra_coins": extra_coins,
                "tradeable_extra_items": tradeable_extra_items,
                "extra_items_cost": extra_items_cost,
                "soulbound_or_unpriced_reqs": soulbound_or_unpriced_reqs,
                "total_buy_cost": total_buy_cost,
                "net_buy_cost": net_buy_cost,
                "partial": item_partial,
            }
        )

    matched_items.sort(
        key=lambda it: (
            1 if it["complete"] else 0,
            it["total_buy_cost"] is None,
            it["total_buy_cost"] or 0.0,
            it["location"],
            it["name"].lower(),
        )
    )

    incomplete_count = sum(1 for it in matched_items if not it["complete"])
    complete_count = len(matched_items) - incomplete_count

    diag_parts: list[str] = []
    if detail is None or not isinstance(detail.get("gear"), dict):
        diag_parts.append("No gear data in profile detail (run tools/sb_sync.py).")
    if filter_norm and not matched_items:
        diag_parts.append(f"No starable gear matched filter '{gear_filter}'.")
    if unpriced_essence_types:
        names = ", ".join(
            _shop_display_name(s) for s in sorted(unpriced_essence_types)
        )
        diag_parts.append(f"Missing Bazaar prices for: {names}")

    has_partial = (not ironman) and (
        bool(unpriced_essence_types) or any(it.get("partial") for it in matched_items)
    )
    return {
        "items": matched_items,
        "total_matched": len(matched_items),
        "incomplete_count": incomplete_count,
        "complete_count": complete_count,
        "owned_balances": owned_balances,
        "buy_mode": "ironman" if ironman else buy_mode,
        "ironman": ironman,
        "gear_filter": gear_filter,
        "unpriced_essence_types": sorted(unpriced_essence_types),
        "partial": has_partial,
        "diagnostic": " | ".join(diag_parts),
    }


def format_essence_shop_plan(res: dict) -> str:
    """Format Essence Shop SB XP optimization plan for CLI output."""
    is_ironman = bool(res.get("ironman"))
    mode_tag = " [IRONMAN]" if is_ironman else ""
    lines: list[str] = [f"=== Essence Shop SB XP Optimizer{mode_tag} ==="]
    earned = int(res.get("earned_sb_xp") or 0)
    total = int(res.get("total_possible_sb_xp") or 0)
    remaining = int(res.get("total_remaining_sb_xp") or 0)
    buy_mode = str(res.get("buy_mode") or "instant")

    scope_label = (
        _shop_display_name(res["shop_filter"])
        if res.get("shop_filter")
        else "11 Shops"
    )
    mode_part = "Mode: IRONMAN" if is_ironman else f"Buy mode: {buy_mode}"
    lines.append(
        f"Scope: {scope_label} | {mode_part} | "
        f"Earned: {earned}/{total} SB XP | Remaining: +{remaining} SB XP"
    )
    if res.get("mode_warning"):
        lines.append(f"[!] {res['mode_warning']}")
    if res.get("shop_filter") and res.get("global_remaining_sb_xp") is not None:
        lines.append(
            f"All 11 Shops Total: {res.get('global_earned_sb_xp', 0)}/"
            f"{res.get('global_total_sb_xp', 0)} SB XP "
            f"(+{res['global_remaining_sb_xp']} remaining)"
        )

    owned = res.get("owned_balances") or {}
    if owned:
        bal_parts = [
            f"{_shop_display_name(sid)} {amt:,}"
            for sid, amt in sorted(owned.items(), key=lambda kv: _shop_display_name(kv[0]))
            if amt > 0
        ]
        if bal_parts:
            lines.append(f"Owned Essence: {' | '.join(bal_parts)}")

    if is_ironman:
        lines.append(
            "[IRONMAN] Bazaar prices suppressed — showing owned essence, remaining perks & raw essence counts."
        )
    else:
        partial_tag = " (partial)" if res.get("partial") or res.get("unpriced_shops") else ""
        lines.append(
            f"Total Remaining Cost: BZ {sb_prices.fmt_coins(res.get('total_bz_cost', 0.0))}{partial_tag} "
            f"| Net after Owned: {sb_prices.fmt_coins(res.get('total_net_buy_cost', 0.0))}{partial_tag}"
        )

    if res.get("diagnostic"):
        lines.append(f"[INFO] {res['diagnostic']}")

    steps = res.get("steps") or []
    lines.append("")
    if not steps:
        lines.append("  (no remaining Essence perk upgrades)")
    else:
        lines.append(
            f"  {'#':>3} {'Shop':<9} {'Perk':<22} {'Tier':<6} {'Essence':>8} "
            f"{'Own':>7} {'Buy':>7} {'BZ Cost':>9} {'Net Cost':>9} {'+XP':>4} {'Coins/XP':>9}"
        )
        for step in steps:
            perk = str(step["perk_name"])
            if len(perk) > 22:
                perk = perk[:19] + "..."
            tier_str = f"{step['from_level']}->{step['to_level']}"
            if is_ironman:
                bz_str = "N/A"
                net_str = "FREE" if step["missing_essence"] == 0 else "-"
                cpx_str = "N/A"
            else:
                bz_str = sb_prices.fmt_coins(step["bz_cost"])
                net_val = step["net_buy_cost"]
                net_str = (
                    "FREE"
                    if net_val is not None and net_val == 0
                    else sb_prices.fmt_coins(net_val)
                )
                cpx_str = sb_prices.fmt_coins(step["coins_per_sb_xp"])
            lines.append(
                f"  {step['rank']:>3} {step['shop_name']:<9} {perk:<22} {tier_str:<6} "
                f"{step['essence_cost']:>8,} {step['owned_essence_used']:>7,} "
                f"{step['missing_essence']:>7,} {bz_str:>9} {net_str:>9} "
                f"{'+' + str(step['sb_xp']):>4} {cpx_str:>9}"
            )

    total_steps = int(res.get("total_steps") or 0)
    if len(steps) < total_steps:
        lines.append(
            f"(showing {len(steps)} of {total_steps} steps; pass --top 0 for all)"
        )

    maxed = res.get("maxed_perks") or []
    if res.get("include_maxed") and maxed:
        lines.append("")
        lines.append(f"Maxed Perks ({len(maxed)}):")
        for mp in maxed:
            lines.append(
                f"  {mp['shop_name']:<9} {mp['perk_name']} Lv {mp['level']}/{mp['max_level']} "
                f"({mp['earned_sb_xp']} SB XP)"
            )
    elif maxed:
        lines.append(f"({len(maxed)} maxed perk(s) hidden; pass --include-maxed to show)")

    return "\n".join(lines)


def format_gear_star_costs(res: dict) -> str:
    """Format starable gear upgrade cost breakdown for CLI output."""
    is_ironman = bool(res.get("ironman"))
    mode_tag = " [IRONMAN]" if is_ironman else ""
    lines: list[str] = [f"=== Gear Star-Upgrade Cost Breakdown{mode_tag} ==="]
    partial_hdr = " (partial)" if res.get("partial") else ""
    mode_part = "Mode: IRONMAN" if is_ironman else f"Buy mode: {res.get('buy_mode', 'instant')}"
    lines.append(
        f"Matched: {res.get('total_matched', 0)} item(s) "
        f"({res.get('incomplete_count', 0)} upgradeable, "
        f"{res.get('complete_count', 0)} Essence-complete){partial_hdr} | "
        f"{mode_part}"
    )
    if res.get("mode_warning"):
        lines.append(f"[!] {res['mode_warning']}")
    if is_ironman:
        lines.append(
            "[IRONMAN] Bazaar prices suppressed — showing owned essence & raw upgrade requirements."
        )
    if res.get("gear_filter"):
        lines.append(f"Gear filter: {res['gear_filter']}")

    owned = res.get("owned_balances") or {}
    if owned:
        bal_parts = [
            f"{_shop_display_name(sid)} {amt:,}"
            for sid, amt in sorted(owned.items(), key=lambda kv: _shop_display_name(kv[0]))
            if amt > 0
        ]
        if bal_parts:
            lines.append(
                f"Owned Essence (shared pool, applied independently per item): {' | '.join(bal_parts)}"
            )

    if res.get("diagnostic"):
        lines.append(f"[INFO] {res['diagnostic']}")

    items = res.get("items") or []
    lines.append("")
    if not items:
        lines.append("  (no starable gear found)")
        return "\n".join(lines)

    for it in items:
        star_span = (
            f"{it['cur_star']}★"
            if it["complete"]
            else f"{it['cur_star']}★ -> {it['max_essence_star']}★"
        )
        lines.append(f"  {it['name']} [{it['location']}] ({star_span})")
        if it["complete"]:
            lines.append(f"    {it['note']}")
            continue

        if is_ironman:
            lines.append(
                f"    Essence: {it['essence_needed']:,} {it['essence_type']} "
                f"(Own {it['owned_available']:,}, Need {it['missing_essence']:,}) "
                f"| Extra Coins: {sb_prices.fmt_coins(it['extra_coins'])}"
            )
        else:
            bz_str = sb_prices.fmt_coins(it["essence_bz_cost"])
            tot_str = sb_prices.fmt_coins(it["total_buy_cost"])
            net_str = sb_prices.fmt_coins(it["net_buy_cost"])
            p_tag = " (partial)" if it.get("partial") else ""
            lines.append(
                f"    Essence: {it['essence_needed']:,} {it['essence_type']} "
                f"(Own {it['owned_available']:,}, Need {it['missing_essence']:,}, BZ {bz_str}) "
                f"| Extra Coins: {sb_prices.fmt_coins(it['extra_coins'])} "
                f"| Total: {tot_str}{p_tag} | Net: {net_str}{p_tag}"
            )
        if it["tradeable_extra_items"]:
            parts = [
                f"{ex['qty']}x {ex['item_id']} ({sb_prices.fmt_coins(ex['cost'])})"
                for ex in it["tradeable_extra_items"]
            ]
            lines.append(f"    Extra Items: {', '.join(parts)}")
        if it["soulbound_or_unpriced_reqs"]:
            parts = [
                f"{req['qty']}x {req['item_id']}"
                for req in it["soulbound_or_unpriced_reqs"]
            ]
            label = "Extra Items (Raw)" if is_ironman else "Soulbound / Unpriced"
            lines.append(f"    {label}: {', '.join(parts)}")

    return "\n".join(lines)
