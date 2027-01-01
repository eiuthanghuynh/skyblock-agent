#!/usr/bin/env python3
"""Real 1d / 7d / 30d Hypixel SkyBlock market sales-volume & demand-tier engine."""

from concurrent.futures import ThreadPoolExecutor, as_completed
import datetime
import json
import math
from pathlib import Path
import sys
import urllib.error
import urllib.parse
import urllib.request

if sys.stdout is not None and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import sb_prices  # noqa: E402

CACHE_DIR = TOOLS_DIR / ".cache"
VOLUME_CACHE_PATH = CACHE_DIR / "market_volume.json"
VOLUME_CACHE_TTL_SEC = 21600  # 6 hours

COFLNET_BASE = "https://sky.coflnet.com/api"
UA = "SkyblockAgent/2.0 (official public API CLI)"


def _default_fetch_json(url: str, timeout: int = 12):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _safe_nonneg_float(val) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        num = float(val)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(num) or num < 0.0:
        return None
    return num


def _parse_iso_utc(raw) -> datetime.datetime | None:
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        dt = datetime.datetime.fromisoformat(raw.strip())
    except ValueError:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=datetime.timezone.utc)
    return dt.astimezone(datetime.timezone.utc)


def _normalize_now_utc(now_utc: datetime.datetime | None) -> datetime.datetime:
    if now_utc is None:
        return datetime.datetime.now(datetime.timezone.utc)
    if now_utc.tzinfo is None:
        return now_utc.replace(tzinfo=datetime.timezone.utc)
    return now_utc.astimezone(datetime.timezone.utc)


def fmt_vol_num(val: float | int | None) -> str:
    """Format a sales-volume count compactly (e.g. 4.4k, 31k, 135k, 1.1, 8)."""
    num = _safe_nonneg_float(val)
    if num is None:
        return "N/A"
    if num >= 1_000_000_000:
        scaled = num / 1_000_000_000.0
        return f"{scaled:.0f}B" if scaled >= 10 else f"{scaled:.1f}".rstrip("0").rstrip(".") + "B"
    if num >= 1_000_000:
        scaled = num / 1_000_000.0
        return f"{scaled:.0f}M" if scaled >= 10 else f"{scaled:.1f}".rstrip("0").rstrip(".") + "M"
    if num >= 1_000:
        scaled = num / 1_000.0
        return f"{scaled:.0f}k" if scaled >= 10 else f"{scaled:.1f}".rstrip("0").rstrip(".") + "k"
    if abs(num - round(num)) < 1e-6:
        return str(int(round(num)))
    return f"{num:.1f}".rstrip("0").rstrip(".")


def format_tier_tags(demand_tier: str, flags: list[str]) -> str:
    tags: list[str] = []
    if demand_tier in ("HIGH", "MEDIUM"):
        tags.append(f"[{demand_tier}]")
    for flag in flags:
        if flag not in tags:
            tags.append(flag)
    if not tags:
        tags.append(f"[{demand_tier}]")
    return " ".join(tags)


_format_tier_tags = format_tier_tags


def classify_demand(
    vol: dict,
    *,
    active_listings: int | None = None,
) -> dict:
    """Classify item demand tier, trend_pct, and oversupply/illiquidity warning flags."""
    if not isinstance(vol, dict) or vol.get("source") == "unavailable":
        return {
            "demand_tier": "UNKNOWN",
            "hard_to_sell": False,
            "days_of_supply": None,
            "trend_pct": None,
            "flags": ["[NO-VOL-DATA]"],
            "summary": "N/A [NO-VOL-DATA]",
        }

    is_bazaar = (
        vol.get("market") == "bazaar"
        or bool(vol.get("is_bazaar"))
        or vol.get("buy_7d") is not None
        or vol.get("sell_7d") is not None
    )

    avg_7d = _safe_nonneg_float(vol.get("avg_per_day_7d"))
    avg_30d = _safe_nonneg_float(vol.get("avg_per_day_30d"))
    sales_7d = _safe_nonneg_float(vol.get("sales_7d"))
    sales_30d = _safe_nonneg_float(vol.get("sales_30d"))

    trend_pct: float | None = None
    if avg_7d is not None and avg_30d is not None and avg_30d > 0.0:
        trend_pct = round(((avg_7d - avg_30d) / avg_30d) * 100.0, 1)

    flags: list[str] = []
    hard_to_sell = False
    days_of_supply: float | None = None

    if is_bazaar:
        buy_7d = _safe_nonneg_float(vol.get("buy_7d"))
        sell_7d = _safe_nonneg_float(vol.get("sell_7d"))
        bottleneck_7d = _safe_nonneg_float(vol.get("bottleneck_7d"))
        if bottleneck_7d is None and buy_7d is not None and sell_7d is not None:
            bottleneck_7d = min(buy_7d, sell_7d)
        rate = (
            (bottleneck_7d / 7.0)
            if bottleneck_7d is not None
            else (avg_7d if avg_7d is not None else avg_30d)
        )

        if rate is None:
            demand_tier = "UNKNOWN"
            flags.append("[NO-VOL-DATA]")
        elif rate >= 500.0:
            demand_tier = "HIGH"
        elif rate >= 50.0:
            demand_tier = "MEDIUM"
        elif rate >= 5.0:
            demand_tier = "LOW"
            flags.append("[LOW-DEMAND]")
        else:
            demand_tier = "ILLIQUID"
            flags.append("[ILLIQUID]")

        if buy_7d is not None and sell_7d is not None and (
            (buy_7d == 0.0 and sell_7d > 0.0)
            or (
                buy_7d > 0.0
                and sell_7d > 0.0
                and (sell_7d / buy_7d) >= 10.0
                and (buy_7d / 7.0) < 50.0
            )
        ):
            flags.append("[LOW-BUY-DEMAND]")
    else:
        eff_rate = avg_7d if avg_7d is not None else avg_30d
        if eff_rate is None and sales_7d is None and sales_30d is None:
            demand_tier = "UNKNOWN"
            flags.append("[NO-VOL-DATA]")
        else:
            rate_val = eff_rate or 0.0
            s7_val = sales_7d or 0.0
            s30_val = sales_30d or 0.0
            if rate_val >= 15.0 and s7_val >= 100.0:
                demand_tier = "HIGH"
            elif rate_val >= 3.0 and s7_val >= 20.0:
                demand_tier = "MEDIUM"
            elif rate_val >= 0.5 and s30_val >= 10.0:
                demand_tier = "LOW"
                flags.append("[LOW-DEMAND]")
            else:
                demand_tier = "ILLIQUID"
                flags.append("[ILLIQUID]")

            raw_listings = (
                active_listings
                if active_listings is not None
                else vol.get("active_listings")
            )
            listings_num = _safe_nonneg_float(raw_listings)
            eff_listings = int(listings_num) if listings_num is not None else None
            if eff_listings is not None and eff_listings >= 0 and eff_rate is not None:
                raw_dos = eff_listings / max(eff_rate, 0.05)
                days_of_supply = round(raw_dos, 1)
                if eff_listings >= 8 and raw_dos >= 7.0:
                    hard_to_sell = True
                    flags.append("[HARD-TO-SELL]")

    summary_vol = dict(vol)
    summary_vol["demand_tier"] = demand_tier
    summary_vol["flags"] = flags
    summary = format_volume_compact(summary_vol)

    return {
        "demand_tier": demand_tier,
        "hard_to_sell": hard_to_sell,
        "days_of_supply": days_of_supply,
        "trend_pct": trend_pct,
        "flags": flags,
        "summary": summary,
    }


def format_volume_compact(vol: dict) -> str:
    """Format compact '1d/7d/30d [TIER] [FLAGS]' volume string."""
    if not isinstance(vol, dict) or vol.get("source") == "unavailable":
        return "N/A [NO-VOL-DATA]"

    s1 = vol.get("sales_1d")
    s7 = vol.get("sales_7d")
    s30 = vol.get("sales_30d")
    if s1 is None and s7 is None and s30 is None:
        return "N/A [NO-VOL-DATA]"

    demand_tier = vol.get("demand_tier")
    flags = vol.get("flags")
    if not demand_tier or flags is None:
        cls = classify_demand(vol)
        demand_tier = cls["demand_tier"]
        flags = cls["flags"]

    if demand_tier == "UNKNOWN":
        return "N/A [NO-VOL-DATA]"

    counts = f"{fmt_vol_num(s1)}/{fmt_vol_num(s7)}/{fmt_vol_num(s30)}"
    return f"{counts} {format_tier_tags(str(demand_tier), list(flags))}"


def _parse_ah_month_payload(
    raw,
    now_utc: datetime.datetime,
    exact_day_raw=None,
) -> dict | None:
    if not isinstance(raw, list) or not raw:
        return None

    parsed: list[tuple[datetime.datetime, float]] = []
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        dt = _parse_iso_utc(entry.get("time"))
        vol = _safe_nonneg_float(entry.get("volume"))
        if dt is None or vol is None:
            continue
        parsed.append((dt, vol))

    if not parsed:
        return None

    parsed.sort(key=lambda x: x[0])

    by_day: dict[datetime.date, float] = {}
    for dt, vol in parsed:
        d = dt.date()
        by_day[d] = by_day.get(d, 0.0) + vol

    today_utc = now_utc.date()
    sorted_days = sorted(by_day.items(), key=lambda x: x[0])
    complete_pairs = [(d, vol) for d, vol in sorted_days if d < today_utc]
    partial_pairs = [(d, vol) for d, vol in sorted_days if d == today_utc]

    if complete_pairs:
        yesterday_utc = today_utc - datetime.timedelta(days=1)
        cutoff_7d = today_utc - datetime.timedelta(days=7)
        cutoff_30d = today_utc - datetime.timedelta(days=30)

        sales_1d: float | None = by_day.get(yesterday_utc, 0.0)
        sales_7d: float | None = sum(
            vol for d, vol in complete_pairs if cutoff_7d <= d < today_utc
        )
        avg_per_day_7d: float | None = sales_7d / 7.0

        in_30d = [(d, vol) for d, vol in complete_pairs if cutoff_30d <= d < today_utc]
        sales_30d: float | None = sum(vol for _, vol in in_30d)
        min_date = complete_pairs[0][0]
        if min_date <= cutoff_30d:
            days_counted = 30
        elif in_30d:
            days_counted = max(1, min(30, (today_utc - in_30d[0][0]).days))
        else:
            days_counted = 30
        avg_per_day_30d: float | None = sales_30d / days_counted
    elif partial_pairs:
        # Partial current UTC day only: never report it alone as sales_1d
        sales_1d = None
        sales_7d = None
        avg_per_day_7d = None
        days_counted = len(partial_pairs)
        sales_30d = sum(vol for _, vol in partial_pairs)
        avg_per_day_30d = sales_30d / days_counted
    else:
        return None

    used_exact_1d = False
    if isinstance(exact_day_raw, list) and exact_day_raw:
        cutoff = now_utc - datetime.timedelta(hours=24)
        upper = now_utc + datetime.timedelta(minutes=5)
        day_vals: list[float] = []
        for entry in exact_day_raw:
            if not isinstance(entry, dict):
                continue
            dt = _parse_iso_utc(entry.get("time"))
            vol = _safe_nonneg_float(entry.get("volume"))
            if dt is None or vol is None:
                continue
            if cutoff <= dt <= upper:
                day_vals.append(vol)
        if day_vals:
            sales_1d = sum(day_vals)
            used_exact_1d = True

    return {
        "market": "ah",
        "source": "coflnet_ah",
        "sales_1d": sales_1d,
        "sales_7d": sales_7d,
        "sales_30d": sales_30d,
        "avg_per_day_7d": avg_per_day_7d,
        "avg_per_day_30d": avg_per_day_30d,
        "buy_7d": None,
        "sell_7d": None,
        "bottleneck_7d": None,
        "buy_30d": None,
        "sell_30d": None,
        "days_counted": days_counted,
        "exact_1d": used_exact_1d,
    }


def _parse_bz_history_payload(raw) -> dict | None:
    if not isinstance(raw, list) or not raw:
        return None

    dated: dict[datetime.date, list[tuple[float, float]]] = {}
    undated: list[tuple[float, float]] = []
    latest_dated: tuple[datetime.datetime, float, float] | None = None

    for entry in raw:
        if not isinstance(entry, dict):
            continue
        buy_w = _safe_nonneg_float(entry.get("buyMovingWeek"))
        sell_w = _safe_nonneg_float(entry.get("sellMovingWeek"))
        if buy_w is None or sell_w is None:
            continue
        dt = _parse_iso_utc(entry.get("time") or entry.get("timestamp"))
        if dt is not None:
            dated.setdefault(dt.date(), []).append((buy_w, sell_w))
            if latest_dated is None or dt > latest_dated[0]:
                latest_dated = (dt, buy_w, sell_w)
        else:
            undated.append((buy_w, sell_w))

    daily_means: list[tuple[float, float]] = []
    if dated:
        for d in sorted(dated):
            pairs = dated[d]
            daily_means.append(
                (
                    sum(p[0] for p in pairs) / len(pairs),
                    sum(p[1] for p in pairs) / len(pairs),
                )
            )
    elif undated:
        daily_means = undated
    else:
        return None

    avg_buy_week = sum(p[0] for p in daily_means) / len(daily_means)
    avg_sell_week = sum(p[1] for p in daily_means) / len(daily_means)
    buy_30d = avg_buy_week * (30.0 / 7.0)
    sell_30d = avg_sell_week * (30.0 / 7.0)
    sales_30d = buy_30d + sell_30d
    return {
        "buy_30d": buy_30d,
        "sell_30d": sell_30d,
        "sales_30d": sales_30d,
        "avg_per_day_30d": sales_30d / 30.0,
        "latest_buy_week": latest_dated[1] if latest_dated else daily_means[-1][0],
        "latest_sell_week": latest_dated[2] if latest_dated else daily_means[-1][1],
    }


def _parse_bz_month_fallback(raw) -> dict | None:
    if not isinstance(raw, list) or not raw:
        return None

    dated: dict[datetime.date, list[float]] = {}
    undated: list[float] = []
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        vol = _safe_nonneg_float(entry.get("volume"))
        if vol is None:
            continue
        dt = _parse_iso_utc(entry.get("time") or entry.get("timestamp"))
        if dt is not None:
            dated.setdefault(dt.date(), []).append(vol)
        else:
            undated.append(vol)

    daily_vols = (
        [sum(dated[d]) / len(dated[d]) for d in sorted(dated)]
        if dated
        else undated
    )
    if not daily_vols:
        return None

    avg_half_week = sum(daily_vols) / len(daily_vols)
    sales_30d = avg_half_week * 2.0 * (30.0 / 7.0)
    return {
        "buy_30d": None,
        "sell_30d": None,
        "sales_30d": sales_30d,
        "avg_per_day_30d": sales_30d / 30.0,
    }


def _build_bazaar_baseline(item_id: str, qs: dict | None) -> dict | None:
    if not isinstance(qs, dict):
        return None
    buy_7d = _safe_nonneg_float(qs.get("buyMovingWeek"))
    sell_7d = _safe_nonneg_float(qs.get("sellMovingWeek"))
    if buy_7d is None or sell_7d is None:
        return None
    sales_7d = buy_7d + sell_7d
    bottleneck_7d = min(buy_7d, sell_7d)
    avg_7d = sales_7d / 7.0
    return {
        "item_id": item_id,
        "market": "bazaar",
        "source": "hypixel_bz",
        "sales_1d": round(sales_7d / 7.0, 1),
        "sales_7d": sales_7d,
        "sales_30d": None,
        "avg_per_day_7d": avg_7d,
        "avg_per_day_30d": None,
        "buy_7d": buy_7d,
        "sell_7d": sell_7d,
        "bottleneck_7d": bottleneck_7d,
        "buy_30d": None,
        "sell_30d": None,
        "days_counted": 7,
        "exact_1d": False,
    }


def _unavailable_result(
    item_id: str,
    *,
    is_bazaar: bool = False,
    active_listings: int | None = None,
) -> dict:
    base = {
        "item_id": item_id,
        "market": "bazaar" if is_bazaar else "ah",
        "source": "unavailable",
        "sales_1d": None,
        "sales_7d": None,
        "sales_30d": None,
        "avg_per_day_7d": None,
        "avg_per_day_30d": None,
        "buy_7d": None,
        "sell_7d": None,
        "bottleneck_7d": None,
        "buy_30d": None,
        "sell_30d": None,
        "active_listings": active_listings,
        "days_counted": None,
        "exact_1d": False,
        "cached": False,
        "fetched_at": None,
    }
    base.update(classify_demand(base, active_listings=active_listings))
    return base


def _finalize_volume(
    payload: dict,
    *,
    active_listings: int | None = None,
    cached: bool = False,
) -> dict:
    out = dict(payload)
    out["cached"] = cached
    if active_listings is not None:
        out["active_listings"] = active_listings
    out.update(classify_demand(out, active_listings=active_listings))
    return out


def _load_volume_cache(cache_path: Path | None) -> dict:
    if cache_path is None:
        return {"version": 1, "items": {}}
    raw = sb_prices._read_json_safe(Path(cache_path))
    if isinstance(raw, dict) and isinstance(raw.get("items"), dict):
        return raw
    return {"version": 1, "items": {}}


def _save_volume_cache(cache_path: Path | None, cache_data: dict) -> None:
    if cache_path is None:
        return
    sb_prices._write_json_atomic(Path(cache_path), cache_data)


def _get_cached_entry(
    cache_data: dict,
    item_id: str,
    now_ts: float,
    *,
    is_bazaar: bool,
    exact_1d: bool,
) -> dict | None:
    items = cache_data.get("items") or {}
    entry = items.get(item_id)
    if not isinstance(entry, dict):
        return None
    if entry.get("source") == "unavailable":
        return None
    expected_market = "bazaar" if is_bazaar else "ah"
    if entry.get("market") != expected_market:
        return None
    if not is_bazaar and exact_1d and not entry.get("exact_1d"):
        return None
    fetched_at = entry.get("fetched_at")
    if not isinstance(fetched_at, (int, float)) or isinstance(fetched_at, bool):
        return None
    if not math.isfinite(float(fetched_at)):
        return None
    if (now_ts - float(fetched_at)) >= VOLUME_CACHE_TTL_SEC:
        return None
    return dict(entry)


def _fetch_ah_volume_network(
    item_id: str,
    now_utc: datetime.datetime,
    *,
    exact_1d: bool,
    fetcher,
) -> dict | None:
    fn = fetcher or _default_fetch_json
    tag = urllib.parse.quote(str(item_id), safe="")
    month_url = f"{COFLNET_BASE}/item/price/{tag}/history/month"
    try:
        month_raw = fn(month_url)
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError, ValueError):
        return None

    day_raw = None
    if exact_1d:
        day_url = f"{COFLNET_BASE}/item/price/{tag}/history/day"
        try:
            day_raw = fn(day_url)
        except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError, ValueError):
            day_raw = None

    parsed = _parse_ah_month_payload(month_raw, now_utc, exact_day_raw=day_raw)
    if parsed is None:
        return None
    parsed["item_id"] = item_id
    parsed["fetched_at"] = now_utc.timestamp()
    return parsed


def _fetch_bz_30d_network(
    item_id: str,
    now_utc: datetime.datetime,
    *,
    fetcher,
) -> dict | None:
    fn = fetcher or _default_fetch_json
    tag = urllib.parse.quote(str(item_id), safe="")
    start_iso = (now_utc - datetime.timedelta(days=30)).strftime("%Y-%m-%dT%H:%M:%SZ")
    end_iso = now_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
    hist_url = (
        f"{COFLNET_BASE}/bazaar/{tag}/history"
        f"?start={urllib.parse.quote(start_iso, safe='')}"
        f"&end={urllib.parse.quote(end_iso, safe='')}"
    )

    try:
        hist_raw = fn(hist_url)
        parsed = _parse_bz_history_payload(hist_raw)
        if parsed is not None:
            return parsed
    except urllib.error.HTTPError as exc:
        if exc.code != 404:
            return None
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError, ValueError):
        return None

    # Fallback to /item/price/{tag}/history/month when bazaar/history returned 404 or empty
    month_url = f"{COFLNET_BASE}/item/price/{tag}/history/month"
    try:
        month_raw = fn(month_url)
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError, ValueError):
        return None
    return _parse_bz_month_fallback(month_raw)


def _merge_bz_with_30d(
    item_id: str,
    baseline: dict | None,
    hist_30d: dict | None,
    now_ts: float,
) -> dict | None:
    if baseline is None and hist_30d is None:
        return None

    out = dict(baseline) if baseline is not None else {
        "item_id": item_id,
        "market": "bazaar",
        "source": "coflnet_bz",
        "sales_1d": None,
        "sales_7d": None,
        "sales_30d": None,
        "avg_per_day_7d": None,
        "avg_per_day_30d": None,
        "buy_7d": None,
        "sell_7d": None,
        "bottleneck_7d": None,
        "buy_30d": None,
        "sell_30d": None,
        "days_counted": 30,
        "exact_1d": False,
    }

    if hist_30d is not None:
        out["buy_30d"] = hist_30d.get("buy_30d")
        out["sell_30d"] = hist_30d.get("sell_30d")
        out["sales_30d"] = hist_30d.get("sales_30d")
        out["avg_per_day_30d"] = hist_30d.get("avg_per_day_30d")
        b7 = hist_30d.get("latest_buy_week")
        if b7 is None:
            b7 = hist_30d.get("buy_7d")
        s7 = hist_30d.get("latest_sell_week")
        if s7 is None:
            s7 = hist_30d.get("sell_7d")
        if out.get("buy_7d") is None and b7 is not None and s7 is not None:
            out["buy_7d"] = b7
            out["sell_7d"] = s7
            out["sales_7d"] = b7 + s7
            out["bottleneck_7d"] = min(b7, s7)
            out["avg_per_day_7d"] = (b7 + s7) / 7.0
            out["sales_1d"] = round((b7 + s7) / 7.0, 1)
        out["source"] = "hypixel_bz+coflnet_bz" if baseline is not None else "coflnet_bz"
        out["fetched_at"] = now_ts
    return out


def get_item_volume(
    item_id: str,
    *,
    is_bazaar: bool = False,
    bz_quick_status: dict | None = None,
    active_listings: int | None = None,
    refresh: bool = False,
    allow_network: bool = True,
    exact_1d: bool = False,
    bz_30d: bool = True,
    cache_path: Path | None = VOLUME_CACHE_PATH,
    fetcher=None,
    now_utc: datetime.datetime | None = None,
) -> dict:
    """Load 1d/7d/30d sales volume and demand classification for a single AH or Bazaar item."""
    now = _normalize_now_utc(now_utc)
    now_ts = now.timestamp()
    cache_data = _load_volume_cache(cache_path)

    cached_entry = (
        None
        if refresh
        else _get_cached_entry(
            cache_data, item_id, now_ts, is_bazaar=is_bazaar, exact_1d=exact_1d
        )
    )

    if is_bazaar:
        baseline = _build_bazaar_baseline(item_id, bz_quick_status)
        if cached_entry is not None and cached_entry.get("sales_30d") is not None:
            merged = _merge_bz_with_30d(item_id, baseline, cached_entry, float(cached_entry["fetched_at"]))
            if merged is not None:
                return _finalize_volume(merged, active_listings=active_listings, cached=True)

        if bz_30d and allow_network:
            hist_30d = _fetch_bz_30d_network(item_id, now, fetcher=fetcher)
            if hist_30d is not None:
                merged = _merge_bz_with_30d(item_id, baseline, hist_30d, now_ts)
                if merged is not None:
                    cache_data.setdefault("items", {})[item_id] = dict(merged)
                    _save_volume_cache(cache_path, cache_data)
                    return _finalize_volume(merged, active_listings=active_listings, cached=False)

        if baseline is not None:
            return _finalize_volume(baseline, active_listings=active_listings, cached=False)
        return _unavailable_result(item_id, is_bazaar=True, active_listings=active_listings)

    # AH item path
    if cached_entry is not None:
        return _finalize_volume(cached_entry, active_listings=active_listings, cached=True)

    if allow_network:
        fetched = _fetch_ah_volume_network(item_id, now, exact_1d=exact_1d, fetcher=fetcher)
        if fetched is not None:
            cache_data.setdefault("items", {})[item_id] = dict(fetched)
            _save_volume_cache(cache_path, cache_data)
            return _finalize_volume(fetched, active_listings=active_listings, cached=False)

    return _unavailable_result(item_id, is_bazaar=False, active_listings=active_listings)


def fetch_volumes_batch(
    items: list[tuple[str, bool, dict | None, int | None]],
    *,
    refresh: bool = False,
    allow_network: bool = True,
    max_network_items: int = 30,
    max_workers: int = 4,
    bz_30d: bool = False,
    bz_only_7d: bool | None = None,
    cache_path: Path | None = VOLUME_CACHE_PATH,
    fetcher=None,
    now_utc: datetime.datetime | None = None,
) -> dict[str, dict]:
    """Fetch 1d/7d/30d volumes for a batch of items with cache-first + bounded concurrency."""
    do_bz_30d = (not bz_only_7d) if bz_only_7d is not None else bool(bz_30d)
    now = _normalize_now_utc(now_utc)
    now_ts = now.timestamp()
    cache_data = _load_volume_cache(cache_path)

    results: dict[str, dict] = {}
    to_fetch: dict[str, tuple[bool, dict | None, int | None]] = {}

    for item_id, is_bz, bz_qs, active_listings in items:
        if item_id in results or item_id in to_fetch:
            continue
        cached = (
            None
            if refresh
            else _get_cached_entry(
                cache_data, item_id, now_ts, is_bazaar=is_bz, exact_1d=False
            )
        )
        if is_bz:
            baseline = _build_bazaar_baseline(item_id, bz_qs)
            if cached is not None and cached.get("sales_30d") is not None:
                merged = _merge_bz_with_30d(item_id, baseline, cached, float(cached["fetched_at"]))
                if merged is not None:
                    results[item_id] = _finalize_volume(
                        merged, active_listings=active_listings, cached=True
                    )
                    continue
            if not do_bz_30d or not allow_network:
                if baseline is not None:
                    results[item_id] = _finalize_volume(
                        baseline, active_listings=active_listings, cached=False
                    )
                else:
                    results[item_id] = _unavailable_result(
                        item_id, is_bazaar=True, active_listings=active_listings
                    )
                continue
            if len(to_fetch) < max_network_items and item_id not in to_fetch:
                to_fetch[item_id] = (True, bz_qs, active_listings)
            elif baseline is not None:
                results[item_id] = _finalize_volume(
                    baseline, active_listings=active_listings, cached=False
                )
            else:
                results[item_id] = _unavailable_result(
                    item_id, is_bazaar=True, active_listings=active_listings
                )
        else:
            if cached is not None:
                results[item_id] = _finalize_volume(
                    cached, active_listings=active_listings, cached=True
                )
                continue
            if allow_network and len(to_fetch) < max_network_items and item_id not in to_fetch:
                to_fetch[item_id] = (False, None, active_listings)
            else:
                results[item_id] = _unavailable_result(
                    item_id, is_bazaar=False, active_listings=active_listings
                )

    if to_fetch:
        def _worker(iid: str, is_bz: bool, bz_qs: dict | None):
            if is_bz:
                baseline = _build_bazaar_baseline(iid, bz_qs)
                hist_30d = _fetch_bz_30d_network(iid, now, fetcher=fetcher)
                return _merge_bz_with_30d(iid, baseline, hist_30d, now_ts), (hist_30d is not None)
            fetched = _fetch_ah_volume_network(iid, now, exact_1d=False, fetcher=fetcher)
            return fetched, (fetched is not None)

        cache_dirty = False
        workers = max(1, min(int(max_workers), len(to_fetch)))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futs = {
                pool.submit(_worker, iid, meta[0], meta[1]): (iid, meta)
                for iid, meta in to_fetch.items()
            }
            for fut in as_completed(futs):
                iid, (is_bz, _bz_qs, active_listings) = futs[fut]
                try:
                    payload, should_cache = fut.result()
                except Exception:
                    payload, should_cache = None, False
                if payload is not None:
                    if should_cache:
                        cache_data.setdefault("items", {})[iid] = dict(payload)
                        cache_dirty = True
                    results[iid] = _finalize_volume(
                        payload, active_listings=active_listings, cached=False
                    )
                else:
                    results[iid] = _unavailable_result(
                        iid, is_bazaar=is_bz, active_listings=active_listings
                    )

        if cache_dirty:
            _save_volume_cache(cache_path, cache_data)

    return results


def normalize_volume_entry(
    raw_vol: dict | None,
    *,
    item_id: str,
    is_bazaar: bool = False,
    bz_quick_status: dict | None = None,
    active_listings: int | None = None,
) -> dict:
    """Normalize a caller-supplied or fallback volume dict with demand_tier/flags/summary."""
    if raw_vol is None:
        if is_bazaar:
            baseline = _build_bazaar_baseline(item_id, bz_quick_status)
            if baseline is not None:
                return _finalize_volume(baseline, active_listings=active_listings, cached=False)
        return _unavailable_result(item_id, is_bazaar=is_bazaar, active_listings=active_listings)

    if not isinstance(raw_vol, dict) or raw_vol.get("source") == "unavailable":
        return _unavailable_result(item_id, is_bazaar=is_bazaar, active_listings=active_listings)

    out = dict(raw_vol)
    out.setdefault("item_id", item_id)
    out.setdefault("market", "bazaar" if is_bazaar else "ah")
    out.setdefault("source", "custom")
    if active_listings is not None and out.get("active_listings") is None:
        out["active_listings"] = active_listings

    if out.get("avg_per_day_7d") is None:
        s7 = _safe_nonneg_float(out.get("sales_7d"))
        if s7 is not None:
            out["avg_per_day_7d"] = s7 / 7.0
    if out.get("avg_per_day_30d") is None:
        s30 = _safe_nonneg_float(out.get("sales_30d"))
        if s30 is not None:
            d_val = _safe_nonneg_float(out.get("days_counted"))
            denom = d_val if d_val and d_val > 0 else 30.0
            out["avg_per_day_30d"] = s30 / denom

    cls = classify_demand(out, active_listings=active_listings)
    if not out.get("demand_tier"):
        out.update(cls)
    else:
        out.setdefault("hard_to_sell", cls["hard_to_sell"])
        out.setdefault("days_of_supply", cls["days_of_supply"])
        out.setdefault("trend_pct", cls["trend_pct"])
        if "flags" not in out:
            flags = list(cls["flags"])
            tier = str(out["demand_tier"])
            if tier == "LOW" and "[LOW-DEMAND]" not in flags:
                flags.insert(0, "[LOW-DEMAND]")
            elif tier == "ILLIQUID" and "[ILLIQUID]" not in flags:
                flags.insert(0, "[ILLIQUID]")
            if out["hard_to_sell"] and "[HARD-TO-SELL]" not in flags:
                flags.append("[HARD-TO-SELL]")
            out["flags"] = flags
        out.setdefault("summary", format_volume_compact(out))
    return out


def resolve_items_volume_map(
    items: list[tuple[str, bool, dict | None, int | None]],
    *,
    volume_map: dict[str, dict] | None = None,
    allow_network: bool = False,
    refresh: bool = False,
    max_network_items: int = 30,
    cache_path: Path | None = None,
) -> dict[str, dict]:
    """Resolve volumes from caller-supplied volume_map or cache/network batch fetch."""
    if volume_map is not None:
        out: dict[str, dict] = {}
        for item_id, is_bz, bz_qs, active_listings in items:
            out[item_id] = normalize_volume_entry(
                volume_map.get(item_id),
                item_id=item_id,
                is_bazaar=is_bz,
                bz_quick_status=bz_qs,
                active_listings=active_listings,
            )
        return out

    return fetch_volumes_batch(
        items,
        refresh=refresh,
        allow_network=allow_network,
        max_network_items=max_network_items,
        bz_only_7d=True,
        cache_path=cache_path,
    )
