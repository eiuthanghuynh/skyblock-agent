#!/usr/bin/env python3
"""Offline unit tests for sb_volume.py (AH/Bazaar volume math, partial-day guard, oversupply, cache)."""

import datetime
import json
import math
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

if sys.stdout is not None and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import sb_volume  # noqa: E402


def _make_ah_month_buckets(
    now_utc: datetime.datetime,
    daily_vols: list[float],
    *,
    include_partial_today: float | None = None,
    reverse: bool = False,
) -> list[dict]:
    """Build synthetic /history/month buckets ending yesterday (plus optional today partial)."""
    today = now_utc.date()
    n = len(daily_vols)
    buckets = []
    for idx, vol in enumerate(daily_vols):
        day_offset = n - idx  # oldest is n days ago, newest complete is 1 day ago
        d = today - datetime.timedelta(days=day_offset)
        buckets.append(
            {
                "min": 100.0,
                "max": 200.0,
                "avg": 150.0,
                "volume": vol,
                "time": f"{d.isoformat()}T00:00:00Z",
            }
        )
    if include_partial_today is not None:
        buckets.append(
            {
                "min": 100.0,
                "max": 200.0,
                "avg": 150.0,
                "volume": include_partial_today,
                "time": f"{today.isoformat()}T00:00:00Z",
            }
        )
    if reverse:
        buckets.reverse()
    return buckets


class TestVolumeEngine(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.cache_path = self.root / "market_volume.json"
        self.now_utc = datetime.datetime(2026, 12, 31, 4, 0, 0, tzinfo=datetime.timezone.utc)

    def tearDown(self):
        self._tmp.cleanup()

    def test_ah_sorting_partial_day_guard_and_tiers(self):
        # 10 complete days: older 3 days = 100 each, recent 7 complete days = [20, 20, 20, 20, 20, 20, 30] -> 7d=150, 1d=30, 30d=450
        daily = [100, 100, 100, 20, 20, 20, 20, 20, 20, 30]
        # Partial current UTC day has 455 (or 2) — must NOT be reported as sales_1d or included in sales_7d
        payload_desc = _make_ah_month_buckets(
            self.now_utc, daily, include_partial_today=5.0, reverse=True
        )

        def fake_fetch(url: str):
            self.assertIn("/api/item/price/HYPERION/history/month", url)
            return payload_desc

        vol = sb_volume.get_item_volume(
            "HYPERION",
            is_bazaar=False,
            active_listings=12,
            cache_path=self.cache_path,
            fetcher=fake_fetch,
            now_utc=self.now_utc,
        )
        self.assertEqual(vol["sales_1d"], 30.0)
        self.assertEqual(vol["sales_7d"], 150.0)
        self.assertEqual(vol["sales_30d"], 450.0)
        self.assertAlmostEqual(vol["avg_per_day_7d"], 150.0 / 7.0, places=4)
        self.assertAlmostEqual(vol["avg_per_day_30d"], 450.0 / 10.0, places=4)
        self.assertEqual(vol["demand_tier"], "HIGH")
        self.assertFalse(vol["hard_to_sell"])

        # exact_1d=True uses /history/day rolling 24h sum
        def fake_fetch_exact(url: str):
            if url.endswith("/history/month"):
                return payload_desc
            if url.endswith("/history/day"):
                return [
                    {"volume": 12, "time": "2026-12-30T10:00:00Z"},
                    {"volume": 15, "time": "2026-12-31T02:00:00Z"},
                    {"volume": 999, "time": "2026-12-29T00:00:00Z"},  # outside 24h window
                ]
            raise AssertionError(f"Unexpected URL: {url}")

        vol_exact = sb_volume.get_item_volume(
            "HYPERION",
            is_bazaar=False,
            refresh=True,
            exact_1d=True,
            cache_path=self.cache_path,
            fetcher=fake_fetch_exact,
            now_utc=self.now_utc,
        )
        self.assertEqual(vol_exact["sales_1d"], 27.0)
        self.assertEqual(vol_exact["sales_7d"], 150.0)

    def test_ah_tier_classification_boundaries(self):
        # MEDIUM: avg_per_day_7d >= 3.0 and sales_7d >= 20
        med_buckets = _make_ah_month_buckets(self.now_utc, [4] * 10)
        vol_med = sb_volume.get_item_volume(
            "MED_ITEM",
            cache_path=None,
            fetcher=lambda _u: med_buckets,
            now_utc=self.now_utc,
        )
        self.assertEqual(vol_med["demand_tier"], "MEDIUM")
        self.assertEqual(vol_med["flags"], [])

        # LOW: avg_per_day_7d >= 0.5 and sales_30d >= 10
        low_buckets = _make_ah_month_buckets(self.now_utc, [1] * 12)
        vol_low = sb_volume.get_item_volume(
            "LOW_ITEM",
            cache_path=None,
            fetcher=lambda _u: low_buckets,
            now_utc=self.now_utc,
        )
        self.assertEqual(vol_low["demand_tier"], "LOW")
        self.assertIn("[LOW-DEMAND]", vol_low["flags"])

        # ILLIQUID: below LOW
        ill_buckets = _make_ah_month_buckets(self.now_utc, [0, 0, 1, 0, 0, 0, 0])
        vol_ill = sb_volume.get_item_volume(
            "ILL_ITEM",
            cache_path=None,
            fetcher=lambda _u: ill_buckets,
            now_utc=self.now_utc,
        )
        self.assertEqual(vol_ill["demand_tier"], "ILLIQUID")
        self.assertIn("[ILLIQUID]", vol_ill["flags"])

    def test_ah_hard_to_sell_oversupply_trap_detector(self):
        # 7 complete days summing to 7 -> avg_per_day_7d = 1.0, active_listings = 25 -> days_of_supply = 25.0 >= 7.0
        # 30 days total = 32 -> LOW demand + HARD-TO-SELL
        vols = [1] * 10 + [1, 1, 1, 1, 1, 1, 1]  # 17 days, 7d=7, avg=1.0
        buckets = _make_ah_month_buckets(self.now_utc, vols)
        vol = sb_volume.get_item_volume(
            "OVERSTOCKED_RELIC",
            active_listings=25,
            cache_path=None,
            fetcher=lambda _u: buckets,
            now_utc=self.now_utc,
        )
        self.assertTrue(vol["hard_to_sell"])
        self.assertAlmostEqual(vol["days_of_supply"], 25.0, places=1)
        self.assertIn("[HARD-TO-SELL]", vol["flags"])
        compact = sb_volume.format_volume_compact(vol)
        self.assertIn("[HARD-TO-SELL]", compact)

        # Direct classify_demand check for exact brief example: 1.1/8/32 with 25 listings
        cls = sb_volume.classify_demand(
            {
                "market": "ah",
                "sales_1d": 1.1,
                "sales_7d": 8.0,
                "sales_30d": 32.0,
                "avg_per_day_7d": 1.0,
                "avg_per_day_30d": 32.0 / 30.0,
            },
            active_listings=25,
        )
        self.assertTrue(cls["hard_to_sell"])
        self.assertEqual(cls["demand_tier"], "LOW")
        self.assertIn("[LOW-DEMAND]", cls["flags"])
        self.assertIn("[HARD-TO-SELL]", cls["flags"])

        # Below 8 active listings does NOT trigger hard_to_sell even if days_of_supply >= 7
        cls_few = sb_volume.classify_demand(
            {
                "market": "ah",
                "sales_1d": 1.0,
                "sales_7d": 7.0,
                "sales_30d": 30.0,
                "avg_per_day_7d": 1.0,
                "avg_per_day_30d": 1.0,
            },
            active_listings=7,
        )
        self.assertFalse(cls_few["hard_to_sell"])
        self.assertNotIn("[HARD-TO-SELL]", cls_few["flags"])

    def test_bazaar_anti_7x_overcounting_and_imbalance_flags(self):
        # 30 daily snapshots each with buyMovingWeek=700, sellMovingWeek=700
        # MUST yield sales_7d=1400, sales_30d=6000 (NOT 42000!)
        bz_history = [
            {
                "buyMovingWeek": 700,
                "sellMovingWeek": 700,
                "time": (self.now_utc - datetime.timedelta(days=30 - i)).strftime("%Y-%m-%dT00:00:00Z"),
            }
            for i in range(30)
        ]
        qs = {"buyMovingWeek": 700.0, "sellMovingWeek": 700.0}

        def fake_bz_fetch(url: str):
            self.assertIn("/api/bazaar/ENCHANTED_GOLD/history?", url)
            return bz_history

        vol = sb_volume.get_item_volume(
            "ENCHANTED_GOLD",
            is_bazaar=True,
            bz_quick_status=qs,
            cache_path=self.cache_path,
            fetcher=fake_bz_fetch,
            now_utc=self.now_utc,
        )
        self.assertEqual(vol["buy_7d"], 700.0)
        self.assertEqual(vol["sell_7d"], 700.0)
        self.assertEqual(vol["sales_7d"], 1400.0)
        self.assertEqual(vol["sales_1d"], 200.0)
        self.assertAlmostEqual(vol["buy_30d"], 3000.0, places=2)
        self.assertAlmostEqual(vol["sell_30d"], 3000.0, places=2)
        self.assertAlmostEqual(vol["sales_30d"], 6000.0, places=2)
        self.assertAlmostEqual(vol["avg_per_day_30d"], 200.0, places=2)
        self.assertEqual(vol["demand_tier"], "MEDIUM")  # bottleneck 700/7 = 100/d >= 50/d

        # Bazaar oversupply / imbalance: sell_7d / buy_7d >= 10 and buy_7d / 7 < 50
        vol_imb = sb_volume.get_item_volume(
            "DEAD_BZ_ITEM",
            is_bazaar=True,
            bz_quick_status={"buyMovingWeek": 70.0, "sellMovingWeek": 1400.0},
            allow_network=False,
            cache_path=None,
            now_utc=self.now_utc,
        )
        self.assertIn("[LOW-BUY-DEMAND]", vol_imb["flags"])
        self.assertEqual(vol_imb["demand_tier"], "LOW")  # bottleneck = 70/7 = 10/d >= 5/d

        # Bazaar 30d history failure gracefully keeps 7d & 1d stats with sales_30d=None
        vol_fail = sb_volume.get_item_volume(
            "ENCHANTED_COAL",
            is_bazaar=True,
            bz_quick_status={"buyMovingWeek": 7000.0, "sellMovingWeek": 7000.0},
            cache_path=self.cache_path,
            fetcher=lambda _u: (_ for _ in ()).throw(urllib.error.URLError("offline")),
            now_utc=self.now_utc,
        )
        self.assertEqual(vol_fail["sales_7d"], 14000.0)
        self.assertEqual(vol_fail["sales_1d"], 2000.0)
        self.assertIsNone(vol_fail["sales_30d"])
        self.assertEqual(vol_fail["demand_tier"], "HIGH")

    def test_cache_hit_ttl_expiry_non_poisoning_and_offline_fallback(self):
        buckets = _make_ah_month_buckets(self.now_utc, [20] * 10)
        calls = []

        def counting_fetch(url: str):
            calls.append(url)
            return buckets

        # 1. Cold fetch populates cache
        v1 = sb_volume.get_item_volume(
            "WARDEN_HEART",
            cache_path=self.cache_path,
            fetcher=counting_fetch,
            now_utc=self.now_utc,
        )
        self.assertEqual(len(calls), 1)
        self.assertEqual(v1["sales_7d"], 140.0)
        self.assertTrue(self.cache_path.is_file())

        # 2. Within 6h TTL -> 0 network calls
        v2 = sb_volume.get_item_volume(
            "WARDEN_HEART",
            cache_path=self.cache_path,
            fetcher=counting_fetch,
            now_utc=self.now_utc + datetime.timedelta(hours=5),
        )
        self.assertEqual(len(calls), 1)
        self.assertEqual(v2["sales_7d"], 140.0)

        # 3. Past 6h TTL -> re-fetches
        v3 = sb_volume.get_item_volume(
            "WARDEN_HEART",
            cache_path=self.cache_path,
            fetcher=counting_fetch,
            now_utc=self.now_utc + datetime.timedelta(hours=6, seconds=1),
        )
        self.assertEqual(len(calls), 2)
        self.assertEqual(v3["sales_7d"], 140.0)

        # 4. Failed / empty payload does NOT poison cache and returns unavailable cleanly
        v_err = sb_volume.get_item_volume(
            "BROKEN_ITEM",
            cache_path=self.cache_path,
            fetcher=lambda _u: (_ for _ in ()).throw(urllib.error.URLError("down")),
            now_utc=self.now_utc,
        )
        self.assertEqual(v_err["source"], "unavailable")
        self.assertIsNone(v_err["sales_1d"])
        self.assertIsNone(v_err["sales_7d"])
        self.assertIsNone(v_err["sales_30d"])
        self.assertEqual(v_err["demand_tier"], "UNKNOWN")
        self.assertEqual(sb_volume.format_volume_compact(v_err), "N/A [NO-VOL-DATA]")

        v_empty = sb_volume.get_item_volume(
            "EMPTY_ITEM",
            cache_path=self.cache_path,
            fetcher=lambda _u: [],
            now_utc=self.now_utc,
        )
        self.assertEqual(v_empty["source"], "unavailable")
        cache_json = json.loads(self.cache_path.read_text(encoding="utf-8"))
        self.assertNotIn("BROKEN_ITEM", cache_json.get("items", {}))
        self.assertNotIn("EMPTY_ITEM", cache_json.get("items", {}))

    def test_malformed_bool_nan_negative_payloads_rejected(self):
        bad_payload = [
            {"volume": True, "time": "2026-12-28T00:00:00Z"},
            {"volume": float("nan"), "time": "2026-12-29T00:00:00Z"},
            {"volume": -10, "time": "2026-12-30T00:00:00Z"},
            {"volume": "bad", "time": "2026-12-27T00:00:00Z"},
            "not-a-dict",
        ]
        # Replace real json with bad_payload
        vol = sb_volume.get_item_volume(
            "BAD_DATA_ITEM",
            cache_path=self.cache_path,
            fetcher=lambda _u: bad_payload,
            now_utc=self.now_utc,
        )
        self.assertEqual(vol["source"], "unavailable")
        self.assertIsNone(vol["sales_7d"])

        # Mixed good + bad buckets keeps only good buckets
        mixed_payload = bad_payload + [
            {"volume": 20, "time": "2026-12-30T00:00:00Z"},
        ]
        vol_mix = sb_volume.get_item_volume(
            "MIXED_DATA_ITEM",
            cache_path=self.cache_path,
            fetcher=lambda _u: mixed_payload,
            now_utc=self.now_utc,
        )
        self.assertEqual(vol_mix["sales_1d"], 20.0)
        self.assertEqual(vol_mix["sales_7d"], 20.0)

    def test_batch_zero_network_for_cached_and_bz_only_7d_and_global_urlopen_blocked(self):
        # Pre-seed cache with CACHED_AH
        ah_buckets = _make_ah_month_buckets(self.now_utc, [25] * 10)
        sb_volume.get_item_volume(
            "CACHED_AH",
            cache_path=self.cache_path,
            fetcher=lambda _u: ah_buckets,
            now_utc=self.now_utc,
        )

        fetched_urls = []

        def batch_fetch(url: str):
            fetched_urls.append(url)
            return _make_ah_month_buckets(self.now_utc, [10] * 10)

        items = [
            ("CACHED_AH", False, None, 5),
            ("BZ_FAST", True, {"buyMovingWeek": 7000.0, "sellMovingWeek": 7000.0}, None),
            ("UNCACHED_AH", False, None, 3),
        ]
        with mock.patch("urllib.request.urlopen", side_effect=AssertionError("Real network forbidden!")):
            res = sb_volume.fetch_volumes_batch(
                items,
                cache_path=self.cache_path,
                fetcher=batch_fetch,
                now_utc=self.now_utc,
            )

        # Only UNCACHED_AH should hit fetcher (CACHED_AH hit cache, BZ_FAST used bz_only_7d=True default)
        self.assertEqual(len(fetched_urls), 1)
        self.assertIn("UNCACHED_AH", fetched_urls[0])
        self.assertEqual(res["CACHED_AH"]["sales_7d"], 175.0)
        self.assertEqual(res["BZ_FAST"]["sales_7d"], 14000.0)
        self.assertEqual(res["UNCACHED_AH"]["sales_7d"], 70.0)

    def test_format_volume_compact_examples(self):
        self.assertEqual(
            sb_volume.format_volume_compact(
                {
                    "market": "ah",
                    "sales_1d": 4400,
                    "sales_7d": 31000,
                    "sales_30d": 135000,
                    "avg_per_day_7d": 31000 / 7.0,
                    "avg_per_day_30d": 135000 / 30.0,
                    "demand_tier": "HIGH",
                    "flags": [],
                }
            ),
            "4.4k/31k/135k [HIGH]",
        )
        self.assertEqual(
            sb_volume.format_volume_compact(
                {
                    "market": "ah",
                    "sales_1d": 1.1,
                    "sales_7d": 8,
                    "sales_30d": 32,
                    "avg_per_day_7d": 8 / 7.0,
                    "avg_per_day_30d": 32 / 30.0,
                    "demand_tier": "LOW",
                    "flags": ["[LOW-DEMAND]", "[HARD-TO-SELL]"],
                }
            ),
            "1.1/8/32 [LOW-DEMAND] [HARD-TO-SELL]",
        )
        self.assertEqual(
            sb_volume.format_volume_compact(
                {"source": "unavailable", "sales_1d": None, "sales_7d": None, "sales_30d": None}
            ),
            "N/A [NO-VOL-DATA]",
        )

    def test_ah_partial_only_and_bazaar_month_fallback_and_batch_cap(self):
        # 1. AH partial-day-only: only today's UTC bucket exists -> sales_1d=None, sales_30d=partial
        today_only = [
            {"volume": 455, "time": f"{self.now_utc.date().isoformat()}T02:00:00Z"}
        ]
        v_part = sb_volume.get_item_volume(
            "NEW_ITEM",
            cache_path=None,
            fetcher=lambda _u: today_only,
            now_utc=self.now_utc,
        )
        self.assertIsNone(v_part["sales_1d"])
        self.assertIsNone(v_part["sales_7d"])
        self.assertEqual(v_part["sales_30d"], 455.0)

        # 2. Bazaar fallback to /item/price/{tag}/history/month when bazaar/{tag}/history returns []
        def bz_fallback_fetch(url: str):
            if "/api/bazaar/" in url:
                return []
            if "/api/item/price/ENCHANTED_SUGAR/history/month" in url:
                # volume is (buyMovingWeek + sellMovingWeek)/2 = 700 -> total week = 1400 -> 30d = 6000
                return _make_ah_month_buckets(self.now_utc, [700] * 30)
            raise AssertionError(f"Unexpected URL: {url}")

        v_bz_fb = sb_volume.get_item_volume(
            "ENCHANTED_SUGAR",
            is_bazaar=True,
            bz_quick_status={"buyMovingWeek": 700.0, "sellMovingWeek": 700.0},
            cache_path=None,
            fetcher=bz_fallback_fetch,
            now_utc=self.now_utc,
        )
        self.assertAlmostEqual(v_bz_fb["sales_30d"], 6000.0, places=2)
        self.assertAlmostEqual(v_bz_fb["avg_per_day_30d"], 200.0, places=2)

        # 3. Batch max_network_items cap
        fetched = []

        def capped_fetch(url: str):
            fetched.append(url)
            return _make_ah_month_buckets(self.now_utc, [10] * 10)

        batch = [(f"ITEM_{i}", False, None, 2) for i in range(5)]
        res = sb_volume.fetch_volumes_batch(
            batch,
            max_network_items=2,
            cache_path=None,
            fetcher=capped_fetch,
            now_utc=self.now_utc,
        )
        self.assertEqual(len(fetched), 2)
        unavail_count = sum(1 for v in res.values() if v["source"] == "unavailable")
        self.assertEqual(unavail_count, 3)

    def test_colon_url_encoding_nonnumeric_listings_and_cached_bz_merge(self):
        # 1. Colon-delimited IDs like INK_SACK:3 must URL-encode ':' as %3A
        seen_urls = []

        def colon_fetch(url: str):
            seen_urls.append(url)
            return _make_ah_month_buckets(self.now_utc, [12] * 10)

        sb_volume.get_item_volume(
            "INK_SACK:3",
            cache_path=None,
            fetcher=colon_fetch,
            now_utc=self.now_utc,
        )
        self.assertTrue(any("INK_SACK%3A3" in u for u in seen_urls))

        # 2. Non-numeric / NaN active_listings must not raise ValueError/TypeError
        cls_bad = sb_volume.classify_demand(
            {"market": "ah", "sales_7d": 70.0, "sales_30d": 300.0, "avg_per_day_7d": 10.0},
            active_listings="not-a-number",
        )
        self.assertEqual(cls_bad["demand_tier"], "MEDIUM")
        self.assertIsNone(cls_bad["days_of_supply"])

        cls_nan = sb_volume.classify_demand(
            {"market": "ah", "sales_7d": 70.0, "sales_30d": 300.0, "avg_per_day_7d": 10.0, "active_listings": float("nan")},
        )
        self.assertEqual(cls_nan["demand_tier"], "MEDIUM")
        self.assertIsNone(cls_nan["days_of_supply"])

        # 3. _merge_bz_with_30d falls back to cached buy_7d/sell_7d when latest_buy_week is absent
        merged = sb_volume._merge_bz_with_30d(
            "ENCHANTED_GOLD",
            None,
            {"buy_7d": 700.0, "sell_7d": 700.0, "buy_30d": 3000.0, "sell_30d": 3000.0, "sales_30d": 6000.0, "avg_per_day_30d": 200.0},
            self.now_utc.timestamp(),
        )
        self.assertEqual(merged["buy_7d"], 700.0)
        self.assertEqual(merged["sell_7d"], 700.0)
        self.assertEqual(merged["sales_7d"], 1400.0)
        self.assertEqual(merged["sales_1d"], 200.0)

    def test_ah_sparse_utc_calendar_windows_and_hard_to_sell(self):
        # Item with 1 sale 12 days ago and 1 sale 25 days ago, 0 sales in last 7 days
        today = self.now_utc.date()
        sparse_payload = [
            {"volume": 1, "time": f"{(today - datetime.timedelta(days=25)).isoformat()}T12:00:00Z"},
            {"volume": 1, "time": f"{(today - datetime.timedelta(days=12)).isoformat()}T12:00:00Z"},
        ]
        vol = sb_volume.get_item_volume(
            "RARE_SPARSE_ITEM",
            active_listings=8,
            cache_path=None,
            fetcher=lambda _u: sparse_payload,
            now_utc=self.now_utc,
        )
        self.assertEqual(vol["sales_1d"], 0.0)
        self.assertEqual(vol["sales_7d"], 0.0)
        self.assertEqual(vol["sales_30d"], 2.0)
        self.assertEqual(vol["days_counted"], 25)
        self.assertEqual(vol["avg_per_day_7d"], 0.0)
        self.assertAlmostEqual(vol["avg_per_day_30d"], 2.0 / 25.0, places=4)
        self.assertEqual(vol["demand_tier"], "ILLIQUID")
        self.assertTrue(vol["hard_to_sell"])
        self.assertIn("[HARD-TO-SELL]", vol["flags"])

        # History older than 30 days only -> sales_30d=0.0, days_counted=30
        old_payload = [
            {"volume": 5, "time": f"{(today - datetime.timedelta(days=35)).isoformat()}T00:00:00Z"},
        ]
        vol_old = sb_volume.get_item_volume(
            "STALE_OLD_ITEM",
            cache_path=None,
            fetcher=lambda _u: old_payload,
            now_utc=self.now_utc,
        )
        self.assertEqual(vol_old["sales_1d"], 0.0)
        self.assertEqual(vol_old["sales_7d"], 0.0)
        self.assertEqual(vol_old["sales_30d"], 0.0)
        self.assertEqual(vol_old["days_counted"], 30)
        self.assertEqual(vol_old["avg_per_day_30d"], 0.0)

    def test_bz_30d_fallback_without_quick_status_and_zero_buyer_edge(self):
        # 1. BZ fallback to /item/price/{tag}/history/month without Hypixel quick_status
        def bz_month_only(url: str):
            if "/api/bazaar/" in url:
                raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
            if "/api/item/price/BZ_MONTH_ONLY/history/month" in url:
                return _make_ah_month_buckets(self.now_utc, [700] * 30)
            raise AssertionError(f"Unexpected URL: {url}")

        vol = sb_volume.get_item_volume(
            "BZ_MONTH_ONLY",
            is_bazaar=True,
            bz_quick_status=None,
            cache_path=None,
            fetcher=bz_month_only,
            now_utc=self.now_utc,
        )
        self.assertEqual(vol["demand_tier"], "MEDIUM")
        self.assertNotIn("[NO-VOL-DATA]", vol["flags"])

        # 2. BZ zero-buyer edge: buy_7d == 0.0 and sell_7d > 0.0 -> ILLIQUID + [LOW-BUY-DEMAND]
        vol_zero_buy = sb_volume.get_item_volume(
            "DUMP_ONLY_BZ",
            is_bazaar=True,
            bz_quick_status={"buyMovingWeek": 0.0, "sellMovingWeek": 500.0},
            allow_network=False,
            cache_path=None,
            now_utc=self.now_utc,
        )
        self.assertEqual(vol_zero_buy["demand_tier"], "ILLIQUID")
        self.assertIn("[ILLIQUID]", vol_zero_buy["flags"])
        self.assertIn("[LOW-BUY-DEMAND]", vol_zero_buy["flags"])

        # 3. Public format_tier_tags export
        self.assertEqual(sb_volume.format_tier_tags("HIGH", []), "[HIGH]")
        self.assertEqual(
            sb_volume.format_tier_tags("LOW", ["[LOW-DEMAND]", "[HARD-TO-SELL]"]),
            "[LOW-DEMAND] [HARD-TO-SELL]",
        )

    def test_fetch_volumes_batch_duplicate_item_ids(self):
        fetched_urls = []

        def dup_fetch(url: str):
            fetched_urls.append(url)
            if "/api/bazaar/" in url:
                return [
                    {
                        "buyMovingWeek": 700,
                        "sellMovingWeek": 700,
                        "time": (self.now_utc - datetime.timedelta(days=1)).strftime("%Y-%m-%dT00:00:00Z"),
                    }
                ]
            return _make_ah_month_buckets(self.now_utc, [10] * 10)

        items = [
            ("DUP_AH", False, None, 4),
            ("DUP_AH", False, None, 4),
            ("DUP_BZ", True, {"buyMovingWeek": 700.0, "sellMovingWeek": 700.0}, None),
            ("DUP_BZ", True, {"buyMovingWeek": 700.0, "sellMovingWeek": 700.0}, None),
        ]
        res = sb_volume.fetch_volumes_batch(
            items,
            bz_30d=True,
            cache_path=None,
            fetcher=dup_fetch,
            now_utc=self.now_utc,
        )
        self.assertEqual(len(fetched_urls), 2)
        self.assertEqual(res["DUP_AH"]["source"], "coflnet_ah")
        self.assertEqual(res["DUP_BZ"]["source"], "hypixel_bz+coflnet_bz")


if __name__ == "__main__":
    unittest.main()
