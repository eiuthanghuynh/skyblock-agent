#!/usr/bin/env python3
"""Unit tests for live Hypixel AH scanner, NBT decoding, MarketPrices, and crafting catalog."""

import base64
import gzip
import json
import os
import struct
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


def make_nbt_pet_bytes(
    pet_type: str | None,
    tier: str | None,
    *,
    raw_pet_info: str | None = None,
    held_item: str | None = None,
) -> str:
    """Build a valid gzipped Minecraft NBT item_bytes payload for a SkyBlock PET."""
    inner = bytearray()
    inner.extend(_nbt_byte_tag("Count", 1))
    inner.extend(_nbt_string_tag("id", "minecraft:skull"))
    ea_body = bytearray()
    ea_body.extend(_nbt_string_tag("id", "PET"))
    if raw_pet_info is not None:
        ea_body.extend(_nbt_string_tag("petInfo", raw_pet_info))
    elif pet_type is not None or tier is not None:
        info: dict = {"active": False, "exp": 0.0}
        if pet_type is not None:
            info["type"] = pet_type
        if tier is not None:
            info["tier"] = tier
        if held_item is not None:
            info["heldItem"] = held_item
        ea_body.extend(_nbt_string_tag("petInfo", json.dumps(info)))
    ea = _nbt_compound("ExtraAttributes", bytes(ea_body))
    inner.extend(_nbt_compound("tag", ea))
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

    def test_extract_nbt_pet_info_valid_non_pet_and_malformed(self):
        yeti = make_nbt_pet_bytes("BABY_YETI", "LEGENDARY")
        self.assertEqual(sb_prices.extract_nbt_pet_info(yeti), ("BABY_YETI", "LEGENDARY"))

        non_pet = make_nbt_item_bytes("LUSH_RING", count=1)
        self.assertIsNone(sb_prices.extract_nbt_pet_info(non_pet))

        bad_json = make_nbt_pet_bytes(None, None, raw_pet_info="{not-valid-json")
        self.assertIsNone(sb_prices.extract_nbt_pet_info(bad_json))

        missing_tier = make_nbt_pet_bytes("BABY_YETI", None)
        self.assertIsNone(sb_prices.extract_nbt_pet_info(missing_tier))

        self.assertIsNone(sb_prices.extract_nbt_pet_info("invalid-b64!!!"))

    def test_fetch_live_ah_snapshot_indexes_pets_by_level_bucket_and_keeps_pet_out_of_items(self):
        page0 = {
            "success": True,
            "page": 0,
            "totalPages": 1,
            "lastUpdated": 1766500000000,
            "auctions": [
                {
                    "bin": True,
                    "claimed": False,
                    "item_name": "[Lvl 1] Baby Yeti",
                    "starting_bid": 15_000_000,
                    "item_bytes": make_nbt_pet_bytes("BABY_YETI", "LEGENDARY"),
                },
                {
                    "bin": True,
                    "claimed": False,
                    "item_name": "[Lvl 1] Baby Yeti",
                    "starting_bid": 16_500_000,
                    "item_bytes": make_nbt_pet_bytes("BABY_YETI", "LEGENDARY"),
                },
                {
                    "bin": True,
                    "claimed": False,
                    "item_name": "[Lvl 55] Baby Yeti",
                    "starting_bid": 18_000_000,
                    "item_bytes": make_nbt_pet_bytes("BABY_YETI", "LEGENDARY"),
                },
                {
                    "bin": True,
                    "claimed": False,
                    "item_name": "[Lvl 100] Baby Yeti",
                    "starting_bid": 24_000_000,
                    "item_bytes": make_nbt_pet_bytes("BABY_YETI", "LEGENDARY"),
                },
                {
                    "bin": True,
                    "claimed": False,
                    "item_name": "[Lvl 100] Golden Dragon",
                    "starting_bid": 500_000_000,
                    "item_bytes": make_nbt_pet_bytes("GOLDEN_DRAGON", "LEGENDARY"),
                },
                {
                    "bin": True,
                    "claimed": False,
                    "item_name": "[Lvl 200] Golden Dragon",
                    "starting_bid": 850_000_000,
                    "item_bytes": make_nbt_pet_bytes("GOLDEN_DRAGON", "LEGENDARY"),
                },
                {
                    "bin": True,
                    "claimed": False,
                    "item_name": "[Lvl 1] Broken Pet",
                    "starting_bid": 1_000,
                    "item_bytes": make_nbt_pet_bytes(None, None, raw_pet_info="{broken"),
                },
                {
                    "bin": True,
                    "claimed": False,
                    "item_name": "[Lvl 1] Unknown Rarity Pet",
                    "starting_bid": 1_000,
                    "item_bytes": make_nbt_pet_bytes("WOLF", "SPECIAL_UNKNOWN"),
                },
                {
                    "bin": True,
                    "claimed": False,
                    "item_name": "Lush Ring",
                    "starting_bid": 400_000,
                    "item_bytes": make_nbt_item_bytes("LUSH_RING", 1),
                },
            ],
        }
        snap = sb_prices.fetch_live_ah_snapshot(fetcher=lambda _u: page0, max_workers=1)
        self.assertEqual(snap["schema_version"], sb_prices.AH_LIVE_SCHEMA_VERSION)
        self.assertEqual(snap["schema_version"], 2)
        self.assertNotIn("PET", snap["items"])
        self.assertIn("LUSH_RING", snap["items"])

        yeti = snap["pets"]["BABY_YETI;4"]
        self.assertEqual(
            yeti["any"],
            {"lowest": 15_000_000.0, "second_lowest": 16_500_000.0, "count": 4},
        )
        self.assertEqual(
            yeti["lvl1"],
            {"lowest": 15_000_000.0, "second_lowest": 16_500_000.0, "count": 2},
        )
        self.assertEqual(
            yeti["max"],
            {"lowest": 24_000_000.0, "second_lowest": None, "count": 1},
        )

        # Golden Dragon max level is 200 (not 100)
        gdrag = snap["pets"]["GOLDEN_DRAGON;4"]
        self.assertEqual(gdrag["any"]["count"], 2)
        self.assertIsNone(gdrag["lvl1"])
        self.assertEqual(
            gdrag["max"],
            {"lowest": 850_000_000.0, "second_lowest": None, "count": 1},
        )

    def test_load_market_prices_refreshes_v1_ah_live_and_exposes_pet_ah_stats(self):
        # Seed a fresh v1 ah_live.json (missing schema_version / pets)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        (self.cache_dir / "ah_live.json").write_text(
            json.dumps(
                {
                    "last_updated": 1766400000000,
                    "total_pages": 1,
                    "fetched_pages": 1,
                    "items": {"LUSH_RING": {"lowest": 300_000.0, "second_lowest": None, "count": 1}},
                }
            ),
            encoding="utf-8",
        )
        (self.cache_dir / "bazaar.json").write_text(
            json.dumps({"success": True, "products": {}}), encoding="utf-8"
        )
        (self.cache_dir / "prices_lbin.json").write_text(json.dumps({}), encoding="utf-8")

        fetch_calls = []

        def fake_fetcher(url: str):
            fetch_calls.append(url)
            if "auctions" in url:
                return {
                    "success": True,
                    "page": 0,
                    "totalPages": 1,
                    "lastUpdated": 1766500000000,
                    "auctions": [
                        {
                            "bin": True,
                            "claimed": False,
                            "item_name": "[Lvl 1] Baby Yeti",
                            "starting_bid": 14_000_000,
                            "item_bytes": make_nbt_pet_bytes("BABY_YETI", "LEGENDARY"),
                        }
                    ],
                }
            return {}

        prices = sb_prices.load_market_prices(cache_dir=self.cache_dir, fetcher=fake_fetcher)
        self.assertTrue(any("auctions" in u for u in fetch_calls))
        stats = prices.pet_ah_stats("BABY_YETI", "LEGENDARY")
        self.assertIsNotNone(stats)
        self.assertEqual(stats["lvl1"]["lowest"], 14_000_000.0)
        self.assertIsNone(prices.pet_ah_stats("NONEXISTENT", "LEGENDARY"))
        self.assertIsNone(prices.pet_ah_stats("BABY_YETI", "UNKNOWN"))

    def test_live_ah_jade_and_rose_dragon_max_lvl_200_and_invalid_bid_guards(self):
        auctions = [
            {
                "bin": True,
                "claimed": False,
                "item_name": "[Lvl 100] Jade Dragon",
                "starting_bid": 500_000_000,
                "item_bytes": make_nbt_pet_bytes("JADE_DRAGON", "LEGENDARY"),
            },
            {
                "bin": True,
                "claimed": False,
                "item_name": "[Lvl 200] Jade Dragon",
                "starting_bid": 900_000_000,
                "item_bytes": make_nbt_pet_bytes("JADE_DRAGON", "LEGENDARY"),
            },
            {
                "bin": True,
                "claimed": False,
                "item_name": "[Lvl 100] Rose Dragon",
                "starting_bid": 400_000_000,
                "item_bytes": make_nbt_pet_bytes("ROSE_DRAGON", "LEGENDARY"),
            },
            {
                "bin": True,
                "claimed": False,
                "item_name": "[Lvl 200] Rose Dragon",
                "starting_bid": 800_000_000,
                "item_bytes": make_nbt_pet_bytes("ROSE_DRAGON", "LEGENDARY"),
            },
            # Invalid bids that must be skipped safely
            {
                "bin": True,
                "claimed": False,
                "item_name": "[Lvl 1] Jade Dragon",
                "starting_bid": True,
                "item_bytes": make_nbt_pet_bytes("JADE_DRAGON", "LEGENDARY"),
            },
            {
                "bin": True,
                "claimed": False,
                "item_name": "[Lvl 1] Rose Dragon",
                "starting_bid": float("nan"),
                "item_bytes": make_nbt_pet_bytes("ROSE_DRAGON", "LEGENDARY"),
            },
        ]
        snap = sb_prices.fetch_live_ah_snapshot(
            fetcher=lambda _u: {"success": True, "page": 0, "totalPages": 1, "lastUpdated": 1, "auctions": auctions}
        )
        jade = snap["pets"]["JADE_DRAGON;4"]
        self.assertEqual(jade["any"]["lowest"], 500_000_000.0)
        self.assertEqual(jade["any"]["count"], 2)
        self.assertEqual(jade["max"]["lowest"], 900_000_000.0)
        self.assertEqual(jade["max"]["count"], 1)

        rose = snap["pets"]["ROSE_DRAGON;4"]
        self.assertEqual(rose["any"]["lowest"], 400_000_000.0)
        self.assertEqual(rose["any"]["count"], 2)
        self.assertEqual(rose["max"]["lowest"], 800_000_000.0)
        self.assertEqual(rose["max"]["count"], 1)

    def test_load_attribute_shards_local_and_remote_fallback(self):
        self.assertEqual(
            sb_prices.ATTRIBUTE_SHARDS_URL,
            "https://raw.githubusercontent.com/NotEnoughUpdates/NotEnoughUpdates-REPO/master/constants/attribute_shards.json",
        )
        local_payload = {
            "attribute_levelling": {"COMMON": [1, 3, 5, 6, 7, 8, 10, 14, 18, 24]},
            "unconsumable_attributes": ["SHARD_CHAMELEON"],
            "attributes": [
                {
                    "shardId": "C1",
                    "bazaarName": "SHARD_GROVE",
                    "displayName": "Grove",
                    "rarity": "COMMON",
                }
            ],
        }
        remote_payload = {
            "attribute_levelling": {"COMMON": [1, 3, 5, 6, 7, 8, 10, 14, 18, 24]},
            "unconsumable_attributes": ["SHARD_CHAMELEON"],
            "attributes": [
                {
                    "shardId": "E26",
                    "bazaarName": "SHARD_SHELLWISE",
                    "displayName": "Shellwise",
                    "rarity": "EPIC",
                }
            ],
        }

        # 1. Local neurepo preferred without invoking remote fetcher
        local_file = (
            self.instance_dir / "skyhanni" / "neurepo" / "constants" / "attribute_shards.json"
        )
        local_file.parent.mkdir(parents=True, exist_ok=True)
        local_file.write_text(json.dumps(local_payload), encoding="utf-8")

        fetch_calls = []

        def fake_fetcher(url: str):
            fetch_calls.append(url)
            return remote_payload

        loaded_local = sb_prices.load_attribute_shards(
            instance_dir=self.instance_dir,
            cache_dir=self.cache_dir,
            fetcher=fake_fetcher,
        )
        self.assertEqual(loaded_local["attributes"][0]["shardId"], "C1")
        self.assertEqual(fetch_calls, [])

        # 2. Remote fallback caches to neu_attribute_shards.json when instance_dir is None
        loaded_remote = sb_prices.load_attribute_shards(
            instance_dir=None,
            cache_dir=self.cache_dir,
            fetcher=fake_fetcher,
        )
        self.assertEqual(loaded_remote["attributes"][0]["shardId"], "E26")
        self.assertEqual(fetch_calls, [sb_prices.ATTRIBUTE_SHARDS_URL])
        self.assertTrue((self.cache_dir / "neu_attribute_shards.json").exists())

        # 3. Cached copy reused on subsequent call without refresh=True
        loaded_cached = sb_prices.load_attribute_shards(
            instance_dir=None,
            cache_dir=self.cache_dir,
            fetcher=fake_fetcher,
        )
        self.assertEqual(loaded_cached["attributes"][0]["shardId"], "E26")
        self.assertEqual(len(fetch_calls), 1)

    def test_attribute_level_from_syphoned(self):
        common_inc = [1, 3, 5, 6, 7, 8, 10, 14, 18, 24]
        self.assertEqual(sb_prices.attribute_level_from_syphoned(-5, common_inc), (0, 0))
        self.assertEqual(sb_prices.attribute_level_from_syphoned(0, common_inc), (0, 0))
        self.assertEqual(sb_prices.attribute_level_from_syphoned(1, common_inc), (1, 0))
        self.assertEqual(sb_prices.attribute_level_from_syphoned(2, common_inc), (1, 1))
        self.assertEqual(sb_prices.attribute_level_from_syphoned(4, common_inc), (2, 0))
        self.assertEqual(sb_prices.attribute_level_from_syphoned(95, common_inc), (9, 23))
        self.assertEqual(sb_prices.attribute_level_from_syphoned(96, common_inc), (10, 0))
        self.assertEqual(sb_prices.attribute_level_from_syphoned(120, common_inc), (10, 0))
        self.assertEqual(sb_prices.attribute_level_from_syphoned(5, []), (0, 0))

    def test_load_rift_guide_local_and_remote_fallback(self):
        self.assertEqual(
            sb_prices.RIFT_GUIDE_URL,
            "https://raw.githubusercontent.com/NotEnoughUpdates/NotEnoughUpdates-REPO/master/constants/rift_guide.json",
        )
        local_payload = {
            "black_lagoon": [
                {
                    "id": "SYNTH_LOCAL_1",
                    "name": "Local Objective",
                    "description": "Synthetic local description",
                    "wiki": "https://hypixelskyblock.minecraft.wiki/w/Black_Lagoon",
                }
            ]
        }
        remote_payload = {
            "wyld_woods": [
                {
                    "id": "SYNTH_REMOTE_1",
                    "name": "Remote Objective",
                    "description": "Synthetic remote description",
                    "wiki": "https://hypixelskyblock.minecraft.wiki/w/Wyld_Woods",
                }
            ]
        }

        local_file = (
            self.instance_dir / "skyhanni" / "neurepo" / "constants" / "rift_guide.json"
        )
        local_file.parent.mkdir(parents=True, exist_ok=True)
        local_file.write_text(json.dumps(local_payload), encoding="utf-8")

        fetch_calls = []

        def fake_fetcher(url: str):
            fetch_calls.append(url)
            return remote_payload

        loaded_local = sb_prices.load_rift_guide(
            instance_dir=self.instance_dir,
            cache_dir=self.cache_dir,
            fetcher=fake_fetcher,
        )
        self.assertIn("black_lagoon", loaded_local)
        self.assertEqual(loaded_local["black_lagoon"][0]["id"], "SYNTH_LOCAL_1")
        self.assertEqual(fetch_calls, [])

        loaded_remote = sb_prices.load_rift_guide(
            instance_dir=None,
            cache_dir=self.cache_dir,
            fetcher=fake_fetcher,
        )
        self.assertIn("wyld_woods", loaded_remote)
        self.assertEqual(loaded_remote["wyld_woods"][0]["id"], "SYNTH_REMOTE_1")
        self.assertEqual(fetch_calls, [sb_prices.RIFT_GUIDE_URL])
        self.assertTrue((self.cache_dir / "neu_rift_guide.json").exists())

        loaded_cached = sb_prices.load_rift_guide(
            instance_dir=None,
            cache_dir=self.cache_dir,
            fetcher=fake_fetcher,
        )
        self.assertEqual(loaded_cached["wyld_woods"][0]["id"], "SYNTH_REMOTE_1")
        self.assertEqual(len(fetch_calls), 1)

    def test_sell_price_bazaar_and_ah_bin_tiered_taxes(self):
        prices = sb_prices.MarketPrices(
            bazaar={
                "ENCHANTED_COAL": {
                    "quick_status": {"buyPrice": 1000.0, "sellPrice": 800.0}
                }
            },
            ah_live={
                "ITEM_500K": {"lowest": 500_000.0, "second_lowest": 510_000.0, "count": 2},
                "ITEM_1005K": {"lowest": 1_005_000.0, "second_lowest": 1_010_000.0, "count": 2},
                "ITEM_5M": {"lowest": 5_000_000.0, "second_lowest": 5_100_000.0, "count": 2},
                "ITEM_50M": {"lowest": 50_000_000.0, "second_lowest": 51_000_000.0, "count": 2},
                "ITEM_200M": {"lowest": 200_000_000.0, "second_lowest": 205_000_000.0, "count": 2},
            },
        )
        self.assertAlmostEqual(prices.sell_price("ENCHANTED_COAL", mode="offer")[0], 1000.0 * 0.9875)
        self.assertAlmostEqual(prices.sell_price("ENCHANTED_COAL", mode="instant")[0], 800.0 * 0.9875)
        self.assertAlmostEqual(prices.sell_price("ITEM_500K")[0], 495_000.0)
        self.assertAlmostEqual(prices.sell_price("ITEM_1005K")[0], 989_950.0)
        self.assertAlmostEqual(prices.sell_price("ITEM_5M")[0], 4_900_000.0)
        self.assertAlmostEqual(prices.sell_price("ITEM_50M")[0], 48_500_000.0)
        self.assertAlmostEqual(prices.sell_price("ITEM_200M")[0], 193_000_000.0)

    def test_catalog_schema_v3_and_fingerprint_detects_inplace_file_mtime(self):
        self.assertEqual(sb_prices.CATALOG_SCHEMA_VERSION, 3)
        items_dir = self.instance_dir / "skyhanni" / "neurepo" / "items"
        items_dir.mkdir(parents=True, exist_ok=True)
        target_file = items_dir / "TEST_ITEM.json"
        target_file.write_text(
            json.dumps({"internalname": "TEST_ITEM", "displayname": "§fTest"}),
            encoding="utf-8",
        )
        fp1 = sb_prices._items_dir_fingerprint(items_dir)
        self.assertIn("max_file_mtime_ns", fp1)

        # Seed a stale v2 cache with identical fingerprint -> must invalidate
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        (self.cache_dir / "opt_catalog.json").write_text(
            json.dumps(
                {
                    "schema_version": 2,
                    "fingerprint": fp1,
                    "source": "neurepo",
                    "forge": [],
                    "minions": {"FISHING_GENERATOR": {1: {"id": "FISHING_GENERATOR_1", "name": "Fishing I", "tier": 1, "inputs": [("RAW_FISH", 64)], "requires_prev": None}}},
                    "crafting": {},
                }
            ),
            encoding="utf-8",
        )
        cat1 = sb_prices.load_recipe_catalog(self.instance_dir, cache_dir=self.cache_dir)
        self.assertNotIn("FISHING_GENERATOR", cat1["minions"])

        # Simulate NTFS in-place edit: advance file mtime while preserving dir mtime
        dir_stat = items_dir.stat()
        old_file_ns = target_file.stat().st_mtime_ns
        new_file_ns = old_file_ns + 5_000_000_000
        os.utime(target_file, ns=(new_file_ns, new_file_ns))
        os.utime(items_dir, ns=(dir_stat.st_atime_ns, dir_stat.st_mtime_ns))

        fp2 = sb_prices._items_dir_fingerprint(items_dir)
        self.assertEqual(fp2["file_count"], fp1["file_count"])
        self.assertGreater(fp2["max_file_mtime_ns"], fp1["max_file_mtime_ns"])
        self.assertNotEqual(fp2, fp1)

        with mock.patch.object(
            sb_prices, "_compile_recipe_catalog", wraps=sb_prices._compile_recipe_catalog
        ) as m_compile:
            sb_prices.load_recipe_catalog(self.instance_dir, cache_dir=self.cache_dir)
            m_compile.assert_called_once()

    def test_compile_catalog_excludes_legacy_parses_npc_shop_t12_copper_fallback_and_forge_hotm(self):
        items_dir = self.instance_dir / "skyhanni" / "neurepo" / "items"
        items_dir.mkdir(parents=True, exist_ok=True)

        # H2: Legacy Fishing Minion must be excluded
        (items_dir / "FISHING_GENERATOR_1.json").write_text(
            json.dumps(
                {
                    "internalname": "FISHING_GENERATOR_1",
                    "displayname": "§9Fishing Minion I",
                    "recipe": {"A1": "RAW_FISH:10", "B2": "FISHING_ROD:1"},
                }
            ),
            encoding="utf-8",
        )

        # H3: Metadata-only T12 file + NPC shop file (Bulvar + Tony with Pelt)
        (items_dir / "COAL_GENERATOR_12.json").write_text(
            json.dumps({"internalname": "COAL_GENERATOR_12", "displayname": "§9Coal Minion XII"}),
            encoding="utf-8",
        )
        (items_dir / "BULVAR_NPC.json").write_text(
            json.dumps(
                {
                    "internalname": "BULVAR_NPC",
                    "displayname": "§9Bulvar (NPC)",
                    "recipes": [
                        {
                            "type": "npc_shop",
                            "cost": [
                                "SKYBLOCK_COIN:2000000",
                                "ENCHANTED_COAL_BLOCK:16",
                                "COAL_GENERATOR_11",
                            ],
                            "result": "COAL_GENERATOR_12",
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )
        (items_dir / "TONY_SHOP_NPC.json").write_text(
            json.dumps(
                {
                    "internalname": "TONY_SHOP_NPC",
                    "displayname": "§9Tony (NPC)",
                    "recipes": [
                        {
                            "type": "npc_shop",
                            "cost": [
                                "SKYBLOCK_PELT:75",
                                "ENCHANTED_COOKIE:16",
                                "COCOA_GENERATOR_11",
                            ],
                            "result": "COCOA_GENERATOR_12",
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )
        # H3: Also support npc_shop directly inside *_GENERATOR_12.json
        (items_dir / "DIAMOND_GENERATOR_12.json").write_text(
            json.dumps(
                {
                    "internalname": "DIAMOND_GENERATOR_12",
                    "displayname": "§9Diamond Minion XII",
                    "recipes": [
                        {
                            "type": "npc_shop",
                            "cost": [
                                "SKYBLOCK_COIN:2000000",
                                "ENCHANTED_DIAMOND_BLOCK:16",
                                "DIAMOND_GENERATOR_11:1",
                            ],
                            "result": "DIAMOND_GENERATOR_12",
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )

        # M6: Forge HOTM overrides (missing or stale lore HOTM)
        (items_dir / "GOLDEN_PLATE.json").write_text(
            json.dumps(
                {
                    "internalname": "GOLDEN_PLATE",
                    "displayname": "§9Golden Plate",
                    "recipes": [{"type": "forge", "inputs": ["ENCHANTED_GOLD_BLOCK:2"], "count": 1, "duration": 21600}],
                }
            ),
            encoding="utf-8",
        )
        (items_dir / "BASE_CAMP_TRAVEL_SCROLL.json").write_text(
            json.dumps(
                {
                    "internalname": "BASE_CAMP_TRAVEL_SCROLL",
                    "displayname": "§5Travel Scroll to Dwarven Base Camp",
                    "lore": ["§7Requires HotM 1"],
                    "recipes": [{"type": "forge", "inputs": ["UMBER_KEY:1"], "count": 1, "duration": 3600}],
                }
            ),
            encoding="utf-8",
        )

        cat = sb_prices.load_recipe_catalog(self.instance_dir, cache_dir=self.cache_dir)

        self.assertNotIn("FISHING_GENERATOR", cat["minions"])

        coal_12 = cat["minions"]["COAL_GENERATOR"][12]
        self.assertEqual(coal_12["name"], "Coal Minion XII")
        self.assertEqual(coal_12["requires_prev"], "COAL_GENERATOR_11")
        self.assertEqual(
            dict(coal_12["inputs"]),
            {"SKYBLOCK_COIN": 2_000_000, "ENCHANTED_COAL_BLOCK": 16},
        )

        dia_12 = cat["minions"]["DIAMOND_GENERATOR"][12]
        self.assertEqual(dia_12["requires_prev"], "DIAMOND_GENERATOR_11")
        self.assertEqual(
            dict(dia_12["inputs"]),
            {"SKYBLOCK_COIN": 2_000_000, "ENCHANTED_DIAMOND_BLOCK": 16},
        )

        cocoa_12 = cat["minions"]["COCOA_GENERATOR"][12]
        self.assertEqual(cocoa_12["requires_prev"], "COCOA_GENERATOR_11")
        self.assertIn(("SKYBLOCK_PELT", 75), cocoa_12["inputs"])

        # Verified Patch 0.28 fallback for COPPER_GENERATOR_12 when absent
        copper_12 = cat["minions"]["COPPER_GENERATOR"][12]
        self.assertEqual(copper_12["id"], "COPPER_GENERATOR_12")
        self.assertEqual(copper_12["requires_prev"], "COPPER_GENERATOR_11")
        self.assertEqual(
            dict(copper_12["inputs"]),
            {"ENCHANTED_COPPER_BLOCK": 16, "SKYBLOCK_COIN": 2_000_000},
        )

        forge_by_id = {r["output_id"]: r for r in cat["forge"]}
        self.assertEqual(forge_by_id["GOLDEN_PLATE"]["hotm_req"], 3)
        self.assertEqual(forge_by_id["BASE_CAMP_TRAVEL_SCROLL"]["hotm_req"], 7)

    def test_load_neu_misc_multi_repo_order_and_offline_guard(self):
        def boom_fetcher(_url: str):
            raise AssertionError("network fetcher must not be called when local repo exists")

        # 3rd priority: skyblocker item-repo
        sb_path = self.instance_dir / "config" / "skyblocker" / "item-repo" / "constants" / "misc.json"
        sb_path.parent.mkdir(parents=True, exist_ok=True)
        sb_path.write_text(json.dumps({"talisman_upgrades": {"SRC": ["skyblocker"]}}), encoding="utf-8")
        self.assertEqual(
            sb_prices.load_neu_misc(self.instance_dir, cache_dir=self.cache_dir, fetcher=boom_fetcher)["talisman_upgrades"],
            {"SRC": ["skyblocker"]},
        )

        # 2nd priority: meowdding-repo-cache overrides skyblocker
        meow_path = self.instance_dir / "meowdding-repo-cache" / "neu" / "misc.json"
        meow_path.parent.mkdir(parents=True, exist_ok=True)
        meow_path.write_text(json.dumps({"talisman_upgrades": {"SRC": ["meowdding"]}}), encoding="utf-8")
        self.assertEqual(
            sb_prices.load_neu_misc(self.instance_dir, cache_dir=self.cache_dir, fetcher=boom_fetcher)["talisman_upgrades"],
            {"SRC": ["meowdding"]},
        )

        # 1st priority: skyhanni neurepo overrides both
        sh_path = self.instance_dir / "skyhanni" / "neurepo" / "constants" / "misc.json"
        sh_path.parent.mkdir(parents=True, exist_ok=True)
        sh_path.write_text(json.dumps({"talisman_upgrades": {"SRC": ["skyhanni"]}}), encoding="utf-8")
        self.assertEqual(
            sb_prices.load_neu_misc(self.instance_dir, cache_dir=self.cache_dir, fetcher=boom_fetcher)["talisman_upgrades"],
            {"SRC": ["skyhanni"]},
        )

        # Strict offline mode with no local or cache file never calls urlopen or custom fetcher
        empty_cache = self.root / "no_cache"
        with mock.patch("urllib.request.urlopen", side_effect=AssertionError("offline!")):
            self.assertEqual(
                sb_prices.load_neu_misc(None, cache_dir=empty_cache, allow_network=False),
                {},
            )
            self.assertEqual(
                sb_prices.load_neu_misc(
                    None,
                    cache_dir=empty_cache,
                    fetcher=boom_fetcher,
                    allow_network=False,
                ),
                {},
            )

        cached_dir = self.root / "cached_misc"
        cached_dir.mkdir(parents=True, exist_ok=True)
        (cached_dir / "neu_misc.json").write_text(
            json.dumps({"talisman_upgrades": {"SRC": ["cache"]}}),
            encoding="utf-8",
        )
        self.assertEqual(
            sb_prices.load_neu_misc(
                None,
                cache_dir=cached_dir,
                fetcher=boom_fetcher,
                allow_network=False,
            )["talisman_upgrades"],
            {"SRC": ["cache"]},
        )


if __name__ == "__main__":
    unittest.main()
