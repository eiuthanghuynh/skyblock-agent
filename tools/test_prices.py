#!/usr/bin/env python3
"""Unit tests for live Hypixel AH scanner, NBT decoding, MarketPrices, and crafting catalog."""

import base64
import gzip
import json
import struct
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path

if sys.stdout is not None and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import sb_prices  # noqa: E402


def _nbt_string_tag(name: str, value: str) -> bytes:
    nb = name.encode("utf-8")
    vb = value.encode("utf-8")
    return b"\x08" + struct.pack(">H", len(nb)) + nb + struct.pack(">H", len(vb)) + vb


def _nbt_byte_tag(name: str, value: int) -> bytes:
    nb = name.encode("utf-8")
    return b"\x01" + struct.pack(">H", len(nb)) + nb + struct.pack(">b", value)


def _nbt_compound(name: str, body: bytes) -> bytes:
    nb = name.encode("utf-8")
    return b"\x0a" + struct.pack(">H", len(nb)) + nb + body + b"\x00"


def make_nbt_item_bytes(item_id: str | None, count: int = 1, include_count: bool = True) -> str:
    """Build a valid gzipped Minecraft NBT item_bytes payload encoded as base64."""
    inner = bytearray()
    if include_count:
        inner.extend(_nbt_byte_tag("Count", count))
    inner.extend(_nbt_string_tag("id", "minecraft:skull"))
    if item_id is not None:
        ea = _nbt_compound("ExtraAttributes", _nbt_string_tag("id", item_id))
        inner.extend(_nbt_compound("tag", ea))
    # Root compound containing a list 'i' of 1 compound element
    list_header = b"\x09" + struct.pack(">H", 1) + b"i" + b"\x0a" + struct.pack(">I", 1)
    root = b"\x0a\x00\x00" + list_header + bytes(inner) + b"\x00" + b"\x00"
    return base64.b64encode(gzip.compress(root)).decode("ascii")


class TestLiveAhAndCatalog(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.cache_dir = self.root / "cache"
        self.instance_dir = self.root / "mc_instance"

    def tearDown(self):
        self._tmp.cleanup()

    def test_extract_nbt_item_id_and_count_single_stack_and_malformed(self):
        single = make_nbt_item_bytes("LUSH_RING", count=1)
        self.assertEqual(sb_prices.extract_nbt_item_id_and_count(single), ("LUSH_RING", 1))

        stacked = make_nbt_item_bytes("ENCHANTED_COAL", count=16)
        self.assertEqual(sb_prices.extract_nbt_item_id_and_count(stacked), ("ENCHANTED_COAL", 16))

        no_count = make_nbt_item_bytes("SEA_CREATURE_TALISMAN", include_count=False)
        self.assertEqual(
            sb_prices.extract_nbt_item_id_and_count(no_count), ("SEA_CREATURE_TALISMAN", 1)
        )

        no_ea = make_nbt_item_bytes(None, count=1)
        self.assertEqual(sb_prices.extract_nbt_item_id_and_count(no_ea), (None, 1))

        self.assertEqual(sb_prices.extract_nbt_item_id_and_count("not-base64!!!"), (None, 1))
        self.assertEqual(sb_prices.extract_nbt_item_id_and_count(""), (None, 1))

    def test_fetch_live_ah_snapshot_aggregates_unclaimed_bins_and_normalizes_stacks(self):
        pages = {
            0: {
                "success": True,
                "page": 0,
                "totalPages": 3,
                "lastUpdated": 1766330000000,
                "auctions": [
                    {
                        "bin": True,
                        "claimed": False,
                        "starting_bid": 400_000,
                        "item_bytes": make_nbt_item_bytes("LUSH_RING", 1),
                    },
                    {
                        "bin": False,
                        "claimed": False,
                        "starting_bid": 1_000,
                        "item_bytes": make_nbt_item_bytes("LUSH_RING", 1),
                    },
                    {
                        "bin": True,
                        "claimed": True,
                        "starting_bid": 500,
                        "item_bytes": make_nbt_item_bytes("LUSH_RING", 1),
                    },
                    {
                        "bin": True,
                        "claimed": False,
                        "starting_bid": 5_000_000,
                        "item_bytes": make_nbt_item_bytes("PET", 1),
                    },
                ],
            },
            1: {
                "success": True,
                "page": 1,
                "totalPages": 3,
                "auctions": [
                    {
                        "bin": True,
                        "claimed": False,
                        "starting_bid": 333_000,
                        "item_bytes": make_nbt_item_bytes("LUSH_RING", 1),
                    },
                    {
                        "bin": True,
                        "claimed": False,
                        "starting_bid": 160_000,
                        "item_bytes": make_nbt_item_bytes("GLACITE_JEWEL", 16),
                    },
                    {
                        "bin": True,
                        "claimed": False,
                        "starting_bid": 100_000,
                        "item_bytes": make_nbt_item_bytes("ENCHANTED_BOOK", 1),
                    },
                ],
            },
            2: {
                "success": True,
                "page": 2,
                "totalPages": 3,
                "auctions": [
                    {
                        "bin": True,
                        "claimed": False,
                        "starting_bid": 500_000,
                        "item_bytes": make_nbt_item_bytes("LUSH_RING", 1),
                    },
                    {
                        "bin": True,
                        "claimed": False,
                        "starting_bid": 250_000,
                        "item_bytes": make_nbt_item_bytes("SINGLE_ITEM", 1),
                    },
                ],
            },
        }

        def fake_fetcher(url: str):
            page = int(url.split("page=")[1])
            return pages[page]

        snap = sb_prices.fetch_live_ah_snapshot(fetcher=fake_fetcher, max_workers=2)
        self.assertEqual(snap["total_pages"], 3)
        self.assertEqual(snap["fetched_pages"], 3)
        items = snap["items"]
        self.assertEqual(
            items["LUSH_RING"],
            {"lowest": 333_000.0, "second_lowest": 400_000.0, "count": 3},
        )
        # 160k for stack of 16 -> 10k unit price
        self.assertEqual(
            items["GLACITE_JEWEL"],
            {"lowest": 10_000.0, "second_lowest": None, "count": 1},
        )
        self.assertEqual(
            items["SINGLE_ITEM"],
            {"lowest": 250_000.0, "second_lowest": None, "count": 1},
        )
        self.assertNotIn("PET", items)
        self.assertNotIn("ENCHANTED_BOOK", items)

    def test_fetch_live_ah_snapshot_partial_page_failure_threshold_and_stale_fallback(self):
        # 5 pages with 1 failure (20% <= 20%) succeeds
        def one_fail_fetcher(url: str):
            page = int(url.split("page=")[1])
            if page == 3:
                raise urllib.error.URLError("transient")
            return {
                "success": True,
                "page": page,
                "totalPages": 5,
                "lastUpdated": 1766330000000,
                "auctions": [
                    {
                        "bin": True,
                        "claimed": False,
                        "starting_bid": 100_000 + page * 10_000,
                        "item_bytes": make_nbt_item_bytes("LUSH_RING", 1),
                    }
                ],
            }

        snap = sb_prices.fetch_live_ah_snapshot(fetcher=one_fail_fetcher, max_workers=2)
        self.assertEqual(snap["fetched_pages"], 4)
        self.assertEqual(snap["items"]["LUSH_RING"]["count"], 4)

        # Seed cache via load_market_prices, then simulate >20% page failure (2/5 = 40%)
        def good_all(url: str):
            if "bazaar" in url:
                return {"success": True, "products": {}}
            if "auctions" in url:
                return one_fail_fetcher(url)
            return {"LUSH_RING": 350_000.0}

        prices1 = sb_prices.load_market_prices(
            cache_dir=self.cache_dir, refresh=True, fetcher=good_all
        )
        self.assertEqual(prices1.ah_stats("LUSH_RING")["count"], 4)

        def too_many_fails(url: str):
            if "bazaar" in url:
                return {"success": True, "products": {}}
            if "auctions" in url:
                page = int(url.split("page=")[1])
                if page in (2, 3):
                    raise urllib.error.URLError("down")
                return {
                    "success": True,
                    "page": page,
                    "totalPages": 5,
                    "auctions": [],
                }
            return {"LUSH_RING": 350_000.0}

        prices2 = sb_prices.load_market_prices(
            cache_dir=self.cache_dir, refresh=True, fetcher=too_many_fails
        )
        self.assertIn("ah", prices2.stale_sources)
        # Stale cache preserved intact
        self.assertEqual(prices2.ah_stats("LUSH_RING")["count"], 4)

    def test_market_prices_live_vs_est_and_low_liquidity(self):
        prices = sb_prices.MarketPrices(
            ah_live={
                "LIQUID_ITEM": {"lowest": 100_000.0, "second_lowest": 110_000.0, "count": 5},
                "SINGLE_ITEM": {"lowest": 200_000.0, "second_lowest": None, "count": 1},
                "WIDE_SPREAD": {"lowest": 100_000.0, "second_lowest": 250_000.0, "count": 2},
                "TIGHT_PAIR": {"lowest": 100_000.0, "second_lowest": 150_000.0, "count": 2},
                "ZERO_COUNT": {"lowest": 50_000.0, "second_lowest": None, "count": 0},
            },
            ah_est={
                "PHANTOM_ITEM": 124.0,
                "ZERO_COUNT": 50_000.0,
            },
        )
        self.assertEqual(prices.buy_price("PHANTOM_ITEM"), (None, "missing"))
        self.assertEqual(prices.sell_price("PHANTOM_ITEM"), (None, "missing"))
        self.assertEqual(prices.buy_price("PHANTOM_ITEM", allow_est=True), (124.0, "ah_est"))
        self.assertIsNone(prices.ah_stats("PHANTOM_ITEM"))
        self.assertIsNone(prices.ah_stats("ZERO_COUNT"))
        self.assertEqual(prices.buy_price("ZERO_COUNT"), (None, "missing"))

        self.assertEqual(prices.is_low_liquidity_ah("LIQUID_ITEM"), (False, None))
        self.assertEqual(prices.is_low_liquidity_ah("TIGHT_PAIR"), (False, None))
        self.assertEqual(prices.is_low_liquidity_ah("SINGLE_ITEM")[0], True)
        self.assertEqual(prices.is_low_liquidity_ah("WIDE_SPREAD")[0], True)

    def test_parse_crafttext_requirement_and_crafting_catalog_schema_v2(self):
        self.assertEqual(
            sb_prices.parse_crafttext_requirement("Requires: Sponge IV"),
            {"type": "collection", "name": "Sponge", "tier": 4},
        )
        self.assertEqual(
            sb_prices.parse_crafttext_requirement("Requires: Copper Ingot VIII"),
            {"type": "collection", "name": "Copper Ingot", "tier": 8},
        )
        self.assertEqual(
            sb_prices.parse_crafttext_requirement("Requires: Spider Slayer 7"),
            {"type": "slayer", "slayer": "spider", "level": 7},
        )
        self.assertEqual(
            sb_prices.parse_crafttext_requirement("Requires: Bingo Rank IV"),
            {"type": "unknown", "raw": "Requires: Bingo Rank IV"},
        )
        self.assertIsNone(sb_prices.parse_crafttext_requirement(""))

        items_dir = self.instance_dir / "skyhanni" / "neurepo" / "items"
        items_dir.mkdir(parents=True, exist_ok=True)
        (items_dir / "SEA_CREATURE_TALISMAN.json").write_text(
            json.dumps(
                {
                    "internalname": "SEA_CREATURE_TALISMAN",
                    "displayname": "§fSea Creature Talisman",
                    "crafttext": "Requires: Sponge IV",
                    "recipe": {
                        "A1": "SPONGE:2",
                        "A2": "SPONGE:2",
                        "A3": "SPONGE:2",
                        "B1": "SPONGE:2",
                        "B2": "SPONGE:2",
                        "B3": "SPONGE:2",
                        "C1": "SPONGE:2",
                        "C2": "SPONGE:2",
                        "C3": "SPONGE:2",
                    },
                }
            ),
            encoding="utf-8",
        )
        # Seed a stale v1 cache (missing schema_version) with matching fingerprint
        fp = sb_prices._items_dir_fingerprint(items_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        (self.cache_dir / "opt_catalog.json").write_text(
            json.dumps({"fingerprint": fp, "source": "neurepo", "forge": [], "minions": {}}),
            encoding="utf-8",
        )

        cat = sb_prices.load_recipe_catalog(self.instance_dir, cache_dir=self.cache_dir)
        self.assertIn("SEA_CREATURE_TALISMAN", cat["crafting"])
        rec = cat["crafting"]["SEA_CREATURE_TALISMAN"]
        self.assertEqual(rec["inputs"], [("SPONGE", 18)])
        self.assertEqual(rec["craft_req"], {"type": "collection", "name": "Sponge", "tier": 4})


if __name__ == "__main__":
    unittest.main()
