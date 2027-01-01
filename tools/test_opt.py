#!/usr/bin/env python3
"""Unit tests for SkyBlock Phase 2 live pricing, recipe catalog, and optimizers."""

import contextlib
import io
import json
import os
import sys
import tempfile
import time
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

if sys.stdout is not None and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import sb_ledger  # noqa: E402
import sb_lookup  # noqa: E402
import sb_opt  # noqa: E402
import sb_prices  # noqa: E402
import sb_rift_state  # noqa: E402
import sb_volume  # noqa: E402


class TestPricesAndCatalog(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.cache_dir = self.root / "cache"
        self.instance_dir = self.root / "mc_instance"

    def tearDown(self):
        self._tmp.cleanup()

    def test_parse_neu_ingredient(self):
        self.assertEqual(
            sb_prices.parse_neu_ingredient("ENCHANTED_LAPIS_LAZULI:16.0"),
            ("ENCHANTED_LAPIS_LAZULI", 16),
        )
        self.assertEqual(sb_prices.parse_neu_ingredient("COAL:10"), ("COAL", 10))
        self.assertEqual(sb_prices.parse_neu_ingredient("WOOD_PICKAXE"), ("WOOD_PICKAXE", 1))
        self.assertEqual(sb_prices.parse_neu_ingredient(""), ("", 0))
        self.assertEqual(sb_prices.parse_neu_ingredient("   "), ("", 0))
        self.assertEqual(sb_prices.parse_neu_ingredient(":5"), ("", 0))
        self.assertEqual(sb_prices.parse_neu_ingredient("COAL:invalid"), ("", 0))
        self.assertEqual(sb_prices.parse_neu_ingredient("COAL:0"), ("", 0))

    def test_fmt_coins(self):
        self.assertEqual(sb_prices.fmt_coins(None), "N/A")
        self.assertEqual(sb_prices.fmt_coins(1_500_000_000), "1.50B")
        self.assertEqual(sb_prices.fmt_coins(2_500_000), "2.50M")
        self.assertEqual(sb_prices.fmt_coins(12_500), "12.5k")
        self.assertEqual(sb_prices.fmt_coins(42.5), "42.5")
        self.assertEqual(sb_prices.fmt_coins(-2_500_000), "-2.50M")

    def test_load_market_prices_ttl_and_stale_fallback(self):
        import test_prices

        calls: list[str] = []

        def fake_fetcher(url: str):
            calls.append(url)
            if "bazaar" in url:
                return {
                    "success": True,
                    "products": {
                        "ENCHANTED_COAL": {
                            "quick_status": {"buyPrice": 1200.0, "sellPrice": 1100.0}
                        }
                    },
                }
            if "auctions" in url:
                return {
                    "success": True,
                    "page": 0,
                    "totalPages": 1,
                    "lastUpdated": 1766330000000,
                    "auctions": [
                        {
                            "bin": True,
                            "claimed": False,
                            "starting_bid": 15_000_000,
                            "item_bytes": test_prices.make_nbt_item_bytes(
                                "SHADOW_ASSASSIN_CHESTPLATE", 1
                            ),
                        }
                    ],
                }
            return {"SHADOW_ASSASSIN_CHESTPLATE": 15_000_000.0}

        prices1 = sb_prices.load_market_prices(
            cache_dir=self.cache_dir, refresh=False, ttl_seconds=900, fetcher=fake_fetcher
        )
        self.assertEqual(len(calls), 3)
        self.assertEqual(prices1.stale_sources, [])
        self.assertTrue((self.cache_dir / "bazaar.json").exists())
        self.assertTrue((self.cache_dir / "ah_live.json").exists())
        self.assertTrue((self.cache_dir / "prices_lbin.json").exists())

        # Second call within TTL reuses cache without fetching.
        prices2 = sb_prices.load_market_prices(
            cache_dir=self.cache_dir, refresh=False, ttl_seconds=900, fetcher=fake_fetcher
        )
        self.assertEqual(len(calls), 3)
        self.assertEqual(prices2.stale_sources, [])
        self.assertEqual(prices2.buy_price("ENCHANTED_COAL"), (1200.0, "bazaar"))

        # Network failure on refresh falls back to stale cache and records stale_sources.
        def failing_fetcher(url: str):
            if "bazaar" in url:
                raise urllib.error.URLError("bazaar offline")
            if "auctions" in url:
                return {
                    "success": True,
                    "page": 0,
                    "totalPages": 1,
                    "lastUpdated": 1766330000000,
                    "auctions": [
                        {
                            "bin": True,
                            "claimed": False,
                            "starting_bid": 16_000_000,
                            "item_bytes": test_prices.make_nbt_item_bytes(
                                "SHADOW_ASSASSIN_CHESTPLATE", 1
                            ),
                        }
                    ],
                }
            return {"SHADOW_ASSASSIN_CHESTPLATE": 16_000_000.0}

        prices3 = sb_prices.load_market_prices(
            cache_dir=self.cache_dir, refresh=True, ttl_seconds=900, fetcher=failing_fetcher
        )
        self.assertEqual(prices3.stale_sources, ["bazaar"])
        self.assertEqual(prices3.buy_price("ENCHANTED_COAL"), (1200.0, "bazaar"))
        self.assertEqual(prices3.buy_price("SHADOW_ASSASSIN_CHESTPLATE"), (16_000_000.0, "ah"))

        # Both feeds failing with empty cache returns empty prices and records both stale sources.
        empty_cache = self.root / "empty_cache"

        def all_failing(_url: str):
            raise urllib.error.URLError("offline")

        prices4 = sb_prices.load_market_prices(
            cache_dir=empty_cache, refresh=False, ttl_seconds=900, fetcher=all_failing
        )
        self.assertEqual(sorted(prices4.stale_sources), ["ah", "bazaar"])
        self.assertEqual(prices4.buy_price("ENCHANTED_COAL"), (None, "missing"))

    def test_buy_and_sell_price_modes_and_taxes(self):
        prices = sb_prices.MarketPrices(
            bazaar={
                "ENCHANTED_COAL": {
                    "quick_status": {"buyPrice": 1000.0, "sellPrice": 900.0}
                }
            },
            ah_lbin={
                "LOW_AH_ITEM": 500_000.0,
                "HIGH_AH_ITEM": 2_000_000.0,
            },
        )

        # Bazaar buy modes
        self.assertEqual(prices.buy_price("ENCHANTED_COAL", mode="instant"), (1000.0, "bazaar"))
        self.assertEqual(prices.buy_price("ENCHANTED_COAL", mode="order"), (900.0, "bazaar"))

        # Bazaar sell modes & 1.25% tax
        p_offer, src_offer = prices.sell_price("ENCHANTED_COAL", mode="offer", apply_tax=True)
        self.assertEqual(src_offer, "bazaar")
        self.assertAlmostEqual(p_offer, 1000.0 * 0.9875)

        p_inst, src_inst = prices.sell_price("ENCHANTED_COAL", mode="instant", apply_tax=True)
        self.assertEqual(src_inst, "bazaar")
        self.assertAlmostEqual(p_inst, 900.0 * 0.9875)

        p_notax, _ = prices.sell_price("ENCHANTED_COAL", mode="offer", apply_tax=False)
        self.assertAlmostEqual(p_notax, 1000.0)

        # AH LBIN fallback & tiered BIN creation fee (1% < 10M) + 1% claim tax (> 1M)
        self.assertEqual(prices.buy_price("LOW_AH_ITEM"), (500_000.0, "ah"))
        p_low, src_low = prices.sell_price("LOW_AH_ITEM", apply_tax=True)
        self.assertEqual(src_low, "ah")
        self.assertAlmostEqual(p_low, 500_000.0 * 0.99)

        p_high, src_high = prices.sell_price("HIGH_AH_ITEM", apply_tax=True)
        self.assertEqual(src_high, "ah")
        self.assertAlmostEqual(p_high, 2_000_000.0 * 0.98)

        # Nominal tool cost & missing item
        self.assertEqual(prices.buy_price("WOOD_PICKAXE"), (20.0, "nominal"))
        self.assertEqual(prices.buy_price("SKYBLOCK_COIN"), (1.0, "nominal"))
        self.assertEqual(prices.buy_price("WOOD_SPADE"), (20.0, "nominal"))
        self.assertEqual(prices.buy_price("UNKNOWN_ITEM_XYZ"), (None, "missing"))
        self.assertEqual(prices.sell_price("UNKNOWN_ITEM_XYZ"), (None, "missing"))

    def test_fetch_or_cached_preserves_cache_on_hypixel_error_payload(self):
        def ok_fetcher(url: str):
            if "bazaar" in url:
                return {
                    "success": True,
                    "products": {
                        "ENCHANTED_COAL": {
                            "quick_status": {"buyPrice": 1200.0, "sellPrice": 1100.0}
                        }
                    },
                }
            return {"SHADOW_ASSASSIN_CHESTPLATE": 15_000_000.0}

        sb_prices.load_market_prices(
            cache_dir=self.cache_dir, refresh=False, ttl_seconds=900, fetcher=ok_fetcher
        )
        bz_cache = self.cache_dir / "bazaar.json"
        original_bz_raw = bz_cache.read_text(encoding="utf-8")
        expired = time.time() - 1800
        os.utime(bz_cache, (expired, expired))

        def error_fetcher(url: str):
            if "bazaar" in url:
                return {"success": False, "cause": "throttled"}
            return {"SHADOW_ASSASSIN_CHESTPLATE": 15_000_000.0}

        prices = sb_prices.load_market_prices(
            cache_dir=self.cache_dir, refresh=False, ttl_seconds=900, fetcher=error_fetcher
        )
        self.assertEqual(bz_cache.read_text(encoding="utf-8"), original_bz_raw)
        self.assertEqual(prices.buy_price("ENCHANTED_COAL"), (1200.0, "bazaar"))
        self.assertIn("bazaar", prices.stale_sources)

    def test_load_hypixel_items_cache_and_fallback(self):
        calls = 0

        def fake_fetcher(_url: str):
            nonlocal calls
            calls += 1
            return {
                "success": True,
                "items": [
                    {"id": "DIAMOND", "name": "Diamond", "tier": "COMMON"},
                    {"id": "NECRON_BLADE", "name": "Necron's Blade", "tier": "LEGENDARY"},
                ],
            }

        items1 = sb_prices.load_hypixel_items(cache_dir=self.cache_dir, fetcher=fake_fetcher)
        self.assertEqual(calls, 1)
        self.assertIn("DIAMOND", items1)
        self.assertEqual(items1["NECRON_BLADE"]["tier"], "LEGENDARY")

        items2 = sb_prices.load_hypixel_items(cache_dir=self.cache_dir, fetcher=fake_fetcher)
        self.assertEqual(calls, 1)
        self.assertEqual(items2["DIAMOND"]["name"], "Diamond")

        def failing(_url: str):
            raise urllib.error.URLError("offline")

        items3 = sb_prices.load_hypixel_items(
            cache_dir=self.cache_dir, refresh=True, fetcher=failing
        )
        self.assertIn("DIAMOND", items3)

    def test_load_neu_misc_and_enigma_souls_local_and_remote_fallback(self):
        misc_path = self.instance_dir / "skyhanni" / "neurepo" / "constants" / "misc.json"
        enigma_path = self.instance_dir / "skyhanni" / "shrepo" / "constants" / "EnigmaSouls.json"
        misc_path.parent.mkdir(parents=True, exist_ok=True)
        enigma_path.parent.mkdir(parents=True, exist_ok=True)

        local_misc = {"talisman_upgrades": {"A": ["B"]}, "ignored_talisman": ["C"]}
        local_enigma = {"areas": {"Wyld Woods": [{"name": "Soul 1", "position": "-6:60:226"}]}}
        misc_path.write_text(json.dumps(local_misc), encoding="utf-8")
        enigma_path.write_text(json.dumps(local_enigma), encoding="utf-8")

        def should_not_fetch(_url: str):
            raise AssertionError("fetcher should not be called when local repo file exists")

        self.assertEqual(
            sb_prices.load_neu_misc(
                self.instance_dir, cache_dir=self.cache_dir, fetcher=should_not_fetch
            ),
            local_misc,
        )
        self.assertEqual(
            sb_prices.load_enigma_souls(
                self.instance_dir, cache_dir=self.cache_dir, fetcher=should_not_fetch
            ),
            local_enigma,
        )

        # Fallback to GitHub fetch + cache when instance_dir is None
        fetched_urls: list[str] = []

        def remote_fetcher(url: str):
            fetched_urls.append(url)
            if "misc.json" in url:
                return {"talisman_upgrades": {"X": ["Y"]}}
            return {"areas": {"Black Lagoon": [{"name": "Remote Soul", "position": "1:2:3"}]}}

        remote_misc = sb_prices.load_neu_misc(
            None, cache_dir=self.cache_dir, fetcher=remote_fetcher
        )
        remote_enigma = sb_prices.load_enigma_souls(
            None, cache_dir=self.cache_dir, fetcher=remote_fetcher
        )
        self.assertEqual(len(fetched_urls), 2)
        self.assertEqual(remote_misc["talisman_upgrades"], {"X": ["Y"]})
        self.assertIn("Black Lagoon", remote_enigma["areas"])

        # Second call reuses cache
        sb_prices.load_neu_misc(None, cache_dir=self.cache_dir, fetcher=should_not_fetch)
        sb_prices.load_enigma_souls(None, cache_dir=self.cache_dir, fetcher=should_not_fetch)

    def test_load_recipe_catalog_forge_minions_and_cache_reuse(self):
        items_dir = self.instance_dir / "skyhanni" / "neurepo" / "items"
        items_dir.mkdir(parents=True, exist_ok=True)

        (items_dir / "LAPIS_FORGE_ITEM.json").write_text(
            json.dumps(
                {
                    "internalname": "LAPIS_FORGE_ITEM",
                    "displayname": "§9Lapis Forge Item",
                    "lore": [
                        "§7Some description",
                        "§4❣ §cRequires §5Heart of the Mountain Tier 4§c.",
                    ],
                    "recipes": [
                        {
                            "type": "forge",
                            "inputs": ["ENCHANTED_LAPIS_LAZULI:16.0", "COAL:10"],
                            "count": 1.0,
                            "duration": 3600,
                            "overrideOutputId": "LAPIS_FORGE_ITEM",
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )
        (items_dir / "CRAFT_HOTM_ITEM.json").write_text(
            json.dumps(
                {
                    "internalname": "CRAFT_HOTM_ITEM",
                    "displayname": "§5Refined Mithril",
                    "crafttext": "Requires: HotM 2",
                    "lore": ["§8Collection Item"],
                    "recipes": [
                        {
                            "type": "forge",
                            "inputs": ["ENCHANTED_MITHRIL:160"],
                            "count": 1,
                            "duration": 21600,
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )
        (items_dir / "RANDOM_SWORD.json").write_text(
            json.dumps({"internalname": "RANDOM_SWORD", "displayname": "§fSword"}),
            encoding="utf-8",
        )
        (items_dir / "COAL_GENERATOR_1.json").write_text(
            json.dumps(
                {
                    "internalname": "COAL_GENERATOR_1",
                    "displayname": "§9Coal Minion I",
                    "recipe": {
                        "A1": "COAL:10",
                        "A2": "COAL:10",
                        "A3": "COAL:10",
                        "B1": "COAL:10",
                        "B2": "WOOD_PICKAXE:1",
                        "B3": "COAL:10",
                        "C1": "COAL:10",
                        "C2": "COAL:10",
                        "C3": "COAL:10",
                    },
                }
            ),
            encoding="utf-8",
        )
        (items_dir / "COAL_GENERATOR_2.json").write_text(
            json.dumps(
                {
                    "internalname": "COAL_GENERATOR_2",
                    "displayname": "§9Coal Minion II",
                    "recipe": {
                        "A1": "COAL:20",
                        "A2": "COAL:20",
                        "A3": "COAL:20",
                        "B1": "COAL:20",
                        "B2": "COAL_GENERATOR_1:1",
                        "B3": "COAL:20",
                        "C1": "COAL:20",
                        "C2": "COAL:20",
                        "C3": "COAL:20",
                    },
                }
            ),
            encoding="utf-8",
        )
        (items_dir / "ACACIA_GENERATOR_12.json").write_text(
            json.dumps(
                {
                    "internalname": "ACACIA_GENERATOR_12",
                    "displayname": "§9Acacia Minion XII",
                    "recipes": [
                        {
                            "type": "crafting",
                            "A1": "",
                            "A2": "",
                            "A3": "",
                            "B1": "",
                            "B2": "GENERATOR_UPGRADE_STONE_ACACIA_12:1",
                            "B3": "",
                            "C1": "",
                            "C2": "ACACIA_GENERATOR_11:1",
                            "C3": "",
                            "count": 1,
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )
        (items_dir / "COAL_GENERATOR_12.json").write_text(
            json.dumps(
                {
                    "internalname": "COAL_GENERATOR_12",
                    "displayname": "§9Coal Minion XII",
                }
            ),
            encoding="utf-8",
        )

        cat1 = sb_prices.load_recipe_catalog(self.instance_dir, cache_dir=self.cache_dir)
        self.assertTrue((self.cache_dir / "opt_catalog.json").exists())
        self.assertEqual(len(cat1["forge"]), 2)

        forge_by_id = {entry["output_id"]: entry for entry in cat1["forge"]}
        lapis = forge_by_id["LAPIS_FORGE_ITEM"]
        self.assertEqual(lapis["name"], "Lapis Forge Item")
        self.assertEqual(lapis["count"], 1)
        self.assertIsInstance(lapis["count"], int)
        self.assertEqual(lapis["duration"], 3600)
        self.assertEqual(lapis["inputs"], [("ENCHANTED_LAPIS_LAZULI", 16), ("COAL", 10)])
        self.assertEqual(lapis["hotm_req"], 4)
        self.assertEqual(forge_by_id["CRAFT_HOTM_ITEM"]["hotm_req"], 2)

        coal_tiers = cat1["minions"]["COAL_GENERATOR"]
        self.assertIn(1, coal_tiers)
        self.assertIn(2, coal_tiers)
        self.assertNotIn(12, coal_tiers)
        self.assertIsNone(coal_tiers[1]["requires_prev"])
        self.assertEqual(coal_tiers[1]["inputs"], [("COAL", 80), ("WOOD_PICKAXE", 1)])
        self.assertEqual(coal_tiers[2]["requires_prev"], "COAL_GENERATOR_1")
        self.assertEqual(coal_tiers[2]["inputs"], [("COAL", 160)])

        acacia_t12 = cat1["minions"]["ACACIA_GENERATOR"][12]
        self.assertEqual(acacia_t12["requires_prev"], "ACACIA_GENERATOR_11")
        self.assertEqual(acacia_t12["inputs"], [("GENERATOR_UPGRADE_STONE_ACACIA_12", 1)])

        # Second call must reuse opt_catalog.json without re-scanning items_dir
        with mock.patch.object(
            sb_prices, "_compile_recipe_catalog", side_effect=AssertionError("re-scanned")
        ):
            cat2 = sb_prices.load_recipe_catalog(self.instance_dir, cache_dir=self.cache_dir)

        self.assertEqual(cat2["forge"], cat1["forge"])
        self.assertEqual(cat2["minions"], cat1["minions"])
        self.assertIn(1, cat2["minions"]["COAL_GENERATOR"])
        self.assertIsInstance(cat2["forge"][0]["inputs"][0], tuple)
        self.assertIsInstance(cat2["minions"]["COAL_GENERATOR"][1]["inputs"][0], tuple)

    def test_load_recipe_catalog_skyblocker_fallback_and_none(self):
        # Empty instance_dir and no cache returns empty catalog with source "none"
        empty = sb_prices.load_recipe_catalog(None, cache_dir=self.cache_dir)
        self.assertEqual(
            empty, {"forge": [], "minions": {}, "crafting": {}, "source": "none"}
        )

        # Falls back to config/skyblocker/item-repo/items when neurepo is absent
        sb_dir = self.instance_dir / "config" / "skyblocker" / "item-repo" / "items"
        sb_dir.mkdir(parents=True, exist_ok=True)
        (sb_dir / "WHEAT_GENERATOR_1.json").write_text(
            json.dumps(
                {
                    "internalname": "WHEAT_GENERATOR_1",
                    "displayname": "§9Wheat Minion I",
                    "recipe": {"A1": "WHEAT:10", "B2": "WOOD_HOE:1"},
                }
            ),
            encoding="utf-8",
        )
        cat = sb_prices.load_recipe_catalog(self.instance_dir, cache_dir=self.cache_dir)
        self.assertEqual(cat["source"], "skyblocker")
        self.assertIn(1, cat["minions"]["WHEAT_GENERATOR"])
        self.assertEqual(
            cat["minions"]["WHEAT_GENERATOR"][1]["inputs"],
            [("WHEAT", 10), ("WOOD_HOE", 1)],
        )


def _sample_items_for_mp() -> dict[str, dict]:
    return {
        "POTION_AFFINITY_TALISMAN": {
            "id": "POTION_AFFINITY_TALISMAN",
            "name": "Potion Affinity Talisman",
            "category": "ACCESSORY",
        },
        "RING_POTION_AFFINITY": {
            "id": "RING_POTION_AFFINITY",
            "name": "Potion Affinity Ring",
            "category": "ACCESSORY",
            "tier": "UNCOMMON",
        },
        "ARTIFACT_POTION_AFFINITY": {
            "id": "ARTIFACT_POTION_AFFINITY",
            "name": "Potion Affinity Artifact",
            "category": "ACCESSORY",
            "tier": "RARE",
        },
        "BAT_TALISMAN": {
            "id": "BAT_TALISMAN",
            "name": "Bat Talisman",
            "category": "ACCESSORY",
            "tier": "RARE",
        },
        "BAT_RING": {
            "id": "BAT_RING",
            "name": "Bat Ring",
            "category": "ACCESSORY",
            "tier": "EPIC",
        },
        "BAT_ARTIFACT": {
            "id": "BAT_ARTIFACT",
            "name": "Bat Artifact",
            "category": "ACCESSORY",
            "tier": "LEGENDARY",
        },
        "ZOMBIE_TALISMAN": {
            "id": "ZOMBIE_TALISMAN",
            "name": "Zombie Talisman",
            "category": "ACCESSORY",
            "tier": "COMMON",
        },
        "SPEED_TALISMAN": {
            "id": "SPEED_TALISMAN",
            "name": "Speed Talisman",
            "category": "ACCESSORY",
            "tier": "COMMON",
        },
        "CHEAP_RING": {
            "id": "CHEAP_RING",
            "name": "Cheap Ring",
            "category": "ACCESSORY",
            "tier": "UNCOMMON",
        },
        "HEGEMONY_ARTIFACT": {
            "id": "HEGEMONY_ARTIFACT",
            "name": "Hegemony Artifact",
            "category": "ACCESSORY",
            "tier": "LEGENDARY",
        },
        "RIFT_PRISM": {
            "id": "RIFT_PRISM",
            "name": "Rift Prism",
            "category": "ACCESSORY",
            "tier": "RARE",
            "soulbound": "COOP",
        },
        "UNPRICED_TALISMAN": {
            "id": "UNPRICED_TALISMAN",
            "name": "Unpriced Talisman",
            "category": "ACCESSORY",
            "tier": "EPIC",
        },
        "IGNORED_ADMIN_TALISMAN": {
            "id": "IGNORED_ADMIN_TALISMAN",
            "name": "Ignored Admin Talisman",
            "category": "ACCESSORY",
            "tier": "MYTHIC",
        },
    }


def _sample_neu_misc() -> dict:
    return {
        "talisman_upgrades": {
            "POTION_AFFINITY_TALISMAN": ["RING_POTION_AFFINITY"],
            "RING_POTION_AFFINITY": ["ARTIFACT_POTION_AFFINITY"],
            "BAT_TALISMAN": ["BAT_RING"],
            "BAT_RING": ["BAT_ARTIFACT"],
        },
        "ignored_talisman": ["IGNORED_ADMIN_TALISMAN"],
    }


class TestMissingMp(unittest.TestCase):
    def test_accessory_mp_rarities_recomb_and_hegemony(self):
        expected = {
            "COMMON": 3,
            "UNCOMMON": 5,
            "RARE": 8,
            "EPIC": 12,
            "LEGENDARY": 16,
            "MYTHIC": 22,
            "DIVINE": 28,
            "SPECIAL": 0,
            "VERY_SPECIAL": 0,
        }
        self.assertEqual(sb_opt.MP_BY_RARITY, expected)
        for rarity, mp in expected.items():
            self.assertEqual(sb_opt.accessory_mp("ZOMBIE_TALISMAN", rarity, recomb=0), mp)

        self.assertEqual(sb_opt.accessory_mp("ZOMBIE_TALISMAN", "", recomb=0), 3)
        self.assertEqual(sb_opt.accessory_mp("ZOMBIE_TALISMAN", "COMMON", recomb=1), 5)
        self.assertEqual(sb_opt.accessory_mp("ZOMBIE_TALISMAN", "LEGENDARY", recomb=1), 22)
        self.assertEqual(sb_opt.accessory_mp("ZOMBIE_TALISMAN", "MYTHIC", recomb=1), 22)
        self.assertEqual(sb_opt.accessory_mp("DANTE_RING", "SPECIAL", recomb=1), 0)
        self.assertEqual(sb_opt.accessory_mp("HEGEMONY_ARTIFACT", "LEGENDARY", recomb=0), 32)
        self.assertEqual(sb_opt.accessory_mp("HEGEMONY_ARTIFACT", "LEGENDARY", recomb=1), 44)

    def test_upgrade_family_delta_mp_ignored_and_storage_locations(self):
        items = _sample_items_for_mp()
        neu_misc = _sample_neu_misc()
        prices = sb_prices.MarketPrices(
            ah_lbin={
                "POTION_AFFINITY_TALISMAN": 5_000.0,
                "RING_POTION_AFFINITY": 50_000.0,
                "ARTIFACT_POTION_AFFINITY": 300_000.0,  # delta_mp = 8 - 5 = 3 => 100k/MP
                "BAT_TALISMAN": 10_000.0,
                "BAT_RING": 100_000.0,
                "BAT_ARTIFACT": 1_000_000.0,
                "ZOMBIE_TALISMAN": 40_000.0,  # +3 MP => 13.33k/MP
                "SPEED_TALISMAN": 15_000.0,  # +3 MP => 5k/MP
                "CHEAP_RING": 25_000.0,  # +5 MP => 5k/MP
                "HEGEMONY_ARTIFACT": 320_000_000.0,  # +32 MP => 10M/MP
                "IGNORED_ADMIN_TALISMAN": 1_000.0,
                "RIFT_PRISM": 999_999.0,  # soulbound must never enter buyable
            }
        )
        detail = {
            "gear": {
                "talisman_bag": [{"id": "RING_POTION_AFFINITY", "recomb": 0}],
                "inventory": [],
                "ender_chest": [],
                "personal_vault": [],
                "backpacks": {"0": [{"id": "BAT_ARTIFACT", "recomb": 0}]},
            }
        }

        res = sb_opt.compute_missing_mp(
            detail, items, neu_misc, prices, include_soulbound=False
        )
        buyable_ids = [c["id"] for c in res["buyable"]]

        # Lower tiers of owned families must be excluded
        self.assertNotIn("POTION_AFFINITY_TALISMAN", buyable_ids)
        self.assertNotIn("BAT_TALISMAN", buyable_ids)
        self.assertNotIn("BAT_RING", buyable_ids)
        self.assertNotIn("BAT_ARTIFACT", buyable_ids)
        # Ignored talismans must be excluded
        self.assertNotIn("IGNORED_ADMIN_TALISMAN", buyable_ids)
        # Soulbound and unpriced excluded from buyable and hidden when include_soulbound=False
        self.assertNotIn("RIFT_PRISM", buyable_ids)
        self.assertNotIn("UNPRICED_TALISMAN", buyable_ids)
        self.assertEqual(res["soulbound"], [])

        # ARTIFACT_POTION_AFFINITY delta_mp = 8 (RARE) - 5 (UNCOMMON) = 3
        art = next(c for c in res["buyable"] if c["id"] == "ARTIFACT_POTION_AFFINITY")
        self.assertEqual(art["target_mp"], 8)
        self.assertEqual(art["owned_mp"], 5)
        self.assertEqual(art["delta_mp"], 3)
        self.assertAlmostEqual(art["coins_per_mp"], 100_000.0)

        # HEGEMONY_ARTIFACT gets 2x MP (32)
        heg = next(c for c in res["buyable"] if c["id"] == "HEGEMONY_ARTIFACT")
        self.assertEqual(heg["delta_mp"], 32)
        self.assertAlmostEqual(heg["coins_per_mp"], 10_000_000.0)

        # Sorted ascending by coins_per_mp
        c_per_mp = [c["coins_per_mp"] for c in res["buyable"]]
        self.assertEqual(c_per_mp, sorted(c_per_mp))

    def test_budget_include_soulbound_and_format(self):
        items = _sample_items_for_mp()
        neu_misc = _sample_neu_misc()
        prices = sb_prices.MarketPrices(
            ah_lbin={
                "SPEED_TALISMAN": 15_000.0,  # 5k/MP
                "CHEAP_RING": 25_000.0,  # 5k/MP
                "ZOMBIE_TALISMAN": 40_000.0,  # 13.3k/MP
                "ARTIFACT_POTION_AFFINITY": 300_000.0,  # 100k/MP
                "BAT_TALISMAN": 500_000.0,
                "BAT_RING": 1_500_000.0,
                "BAT_ARTIFACT": 5_000_000.0,
                "HEGEMONY_ARTIFACT": 500_000_000.0,
            },
            stale_sources=["ah"],
        )
        detail = {
            "gear": {
                "talisman_bag": [],
                "inventory": [],
                "ender_chest": [],
                "personal_vault": [],
                "backpacks": {},
            }
        }
        island_chests = [{"id": "RING_POTION_AFFINITY", "name": "Potion Affinity Ring", "count": 1, "pos": [1, 2, 3]}]

        res = sb_opt.compute_missing_mp(
            detail,
            items,
            neu_misc,
            prices,
            budget=50_000.0,
            include_soulbound=True,
            include_unavailable=True,
            island_chests=island_chests,
        )
        # Budget 50k fits SPEED_TALISMAN (15k) + CHEAP_RING (25k) = 40k, excludes ZOMBIE_TALISMAN (40k -> 80k)
        self.assertLessEqual(sum(c["cost"] for c in res["buyable"]), 50_000.0)
        self.assertEqual({c["id"] for c in res["buyable"]}, {"CHEAP_RING", "SPEED_TALISMAN"})

        # Soulbound & unavailable are cleanly separated
        self.assertEqual({c["id"] for c in res["soulbound"]}, {"RIFT_PRISM"})
        self.assertEqual({c["id"] for c in res["unavailable"]}, {"UNPRICED_TALISMAN"})

        rendered = sb_opt.format_missing_mp(res, top=10)
        self.assertIn("SPEED_TALISMAN", rendered)
        self.assertIn("RIFT_PRISM", rendered)
        self.assertIn("UNPRICED_TALISMAN", rendered)
        self.assertIn("stale", rendered.lower())

    def test_unowned_family_dedup_and_budget_no_double_counting(self):
        items = _sample_items_for_mp()
        neu_misc = _sample_neu_misc()
        prices = sb_prices.MarketPrices(
            ah_lbin={
                "BAT_TALISMAN": 16_000.0,  # +8 MP => 2k/MP
                "BAT_RING": 60_000.0,      # +12 MP => 5k/MP
                "BAT_ARTIFACT": 160_000.0, # +16 MP => 10k/MP
                "SPEED_TALISMAN": 30_000.0,  # +3 MP => 10k/MP
            }
        )
        detail = {
            "gear": {
                "talisman_bag": [],
                "inventory": [],
                "ender_chest": [],
                "personal_vault": [],
                "backpacks": {},
            }
        }

        # 1. Without budget: at most one tier from BAT family and no double-counted MP
        res_all = sb_opt.compute_missing_mp(detail, items, neu_misc, prices)
        bat_cands_all = [c for c in res_all["buyable"] if c["id"].startswith("BAT_")]
        self.assertEqual(len(bat_cands_all), 1)
        self.assertEqual(bat_cands_all[0]["id"], "BAT_TALISMAN")
        self.assertEqual(bat_cands_all[0]["family_id"], res_all["buyable"][0]["family_id"])
        self.assertEqual(
            res_all["total_buyable_mp"],
            sum(c["delta_mp"] for c in res_all["buyable"]),
        )
        self.assertEqual(res_all["total_buyable_mp"], 8 + 3)

        # 2. With budget: never buys two tiers of BAT family even when both fit in 100k
        res_budget = sb_opt.compute_missing_mp(
            detail, items, neu_misc, prices, budget=100_000.0
        )
        bat_cands_budget = [c for c in res_budget["buyable"] if c["id"].startswith("BAT_")]
        self.assertEqual(len(bat_cands_budget), 1)
        self.assertEqual(bat_cands_budget[0]["id"], "BAT_TALISMAN")
        self.assertLessEqual(res_budget["total_buyable_cost"], 100_000.0)
        self.assertEqual(
            res_budget["total_buyable_mp"],
            sum(c["delta_mp"] for c in res_budget["buyable"]),
        )
        self.assertEqual(res_budget["total_buyable_mp"], 8 + 3)

    def test_live_ah_vs_bazaar_craft_and_unavailable_split(self):
        items = {
            "CRAFT_CHEAPER": {"id": "CRAFT_CHEAPER", "name": "Craft Cheaper", "category": "ACCESSORY", "tier": "COMMON"},
            "AH_CHEAPER": {"id": "AH_CHEAPER", "name": "AH Cheaper", "category": "ACCESSORY", "tier": "COMMON"},
            "NO_AH_LOCKED_COLL": {"id": "NO_AH_LOCKED_COLL", "name": "No AH Locked Coll", "category": "ACCESSORY", "tier": "UNCOMMON"},
            "PHANTOM_ZERO_AH": {"id": "PHANTOM_ZERO_AH", "name": "Phantom Zero AH", "category": "ACCESSORY", "tier": "COMMON"},
            "SB_ITEM": {"id": "SB_ITEM", "name": "SB Item", "category": "ACCESSORY", "tier": "RARE", "soulbound": "COOP"},
        }
        prices = sb_prices.MarketPrices(
            bazaar={
                "ENCHANTED_COPPER_INGOT": {"quick_status": {"buyPrice": 1_000.0, "sellPrice": 900.0}},
                "ENCHANTED_SPONGE": {"quick_status": {"buyPrice": 5_000.0, "sellPrice": 4_500.0}},
            },
            ah_live={
                "CRAFT_CHEAPER": {"lowest": 200_000.0, "second_lowest": 210_000.0, "count": 4},
                "AH_CHEAPER": {"lowest": 15_000.0, "second_lowest": None, "count": 1},
            },
            ah_est={"PHANTOM_ZERO_AH": 124.0, "NO_AH_LOCKED_COLL": 900.0},
        )
        catalog = {
            "forge": [],
            "minions": {},
            "crafting": {
                "CRAFT_CHEAPER": {
                    "id": "CRAFT_CHEAPER",
                    "name": "Craft Cheaper",
                    "inputs": [("ENCHANTED_COPPER_INGOT", 48)],  # 48k < 200k AH
                    "craft_req": {"type": "collection", "name": "Copper Ingot", "tier": 6},
                },
                "AH_CHEAPER": {
                    "id": "AH_CHEAPER",
                    "name": "AH Cheaper",
                    "inputs": [("ENCHANTED_COPPER_INGOT", 48)],  # 48k > 15k AH
                    "craft_req": {"type": "collection", "name": "Copper Ingot", "tier": 6},
                },
                "NO_AH_LOCKED_COLL": {
                    "id": "NO_AH_LOCKED_COLL",
                    "name": "No AH Locked Coll",
                    "inputs": [("ENCHANTED_SPONGE", 4)],
                    "craft_req": {"type": "collection", "name": "Sponge", "tier": 4},
                },
            },
            "source": "neurepo",
        }
        detail = {
            "meta": {"api_visibility": {"collections": True}},
            "gear": {"talisman_bag": [], "inventory": [], "ender_chest": [], "personal_vault": [], "backpacks": {}},
            "collections": {
                "COPPER_INGOT": {"name": "Copper Ingot", "tier": 9, "max_tier": 9},
                "SPONGE": {"name": "Sponge", "tier": 1, "max_tier": 9},
            },
        }
        res = sb_opt.compute_missing_mp(
            detail, items, {}, prices, catalog=catalog, include_unavailable=True, include_soulbound=True
        )
        by_id = {c["id"]: c for c in res["buyable"]}
        self.assertEqual(set(by_id.keys()), {"CRAFT_CHEAPER", "AH_CHEAPER"})
        self.assertEqual(by_id["CRAFT_CHEAPER"]["price_source"], "craft")
        self.assertAlmostEqual(by_id["CRAFT_CHEAPER"]["cost"], 48_000.0)
        self.assertEqual(by_id["AH_CHEAPER"]["price_source"], "ah")
        self.assertEqual(by_id["AH_CHEAPER"]["ah_count"], 1)
        self.assertTrue(by_id["AH_CHEAPER"]["low_liquidity"])

        unavail_by_id = {c["id"]: c for c in res["unavailable"]}
        self.assertEqual(set(unavail_by_id.keys()), {"NO_AH_LOCKED_COLL", "PHANTOM_ZERO_AH"})
        self.assertIn("Sponge IV", unavail_by_id["NO_AH_LOCKED_COLL"]["reason"])
        self.assertEqual({c["id"] for c in res["soulbound"]}, {"SB_ITEM"})

        rendered = sb_opt.format_missing_mp(res, top=10)
        self.assertIn("craft", rendered)
        self.assertIn("ah(1)!", rendered)
        self.assertIn("PHANTOM_ZERO_AH", rendered)

    def test_requirement_gating_slayer_hotm_skill_cata_and_include_locked(self):
        items = {
            "TARANTULA_TALISMAN": {
                "id": "TARANTULA_TALISMAN",
                "name": "Tarantula Talisman",
                "category": "ACCESSORY",
                "tier": "EPIC",
                "requirements": [{"type": "SLAYER", "slayer_boss_type": "spider", "level": 6}],
            },
            "SPIDER_RING": {
                "id": "SPIDER_RING",
                "name": "Spider Ring",
                "category": "ACCESSORY",
                "tier": "RARE",
                "requirements": [{"type": "SLAYER", "slayer_boss_type": "spider", "level": 1}],
            },
            "HOTM5_ACC": {
                "id": "HOTM5_ACC",
                "name": "HOTM5 Acc",
                "category": "ACCESSORY",
                "tier": "RARE",
                "requirements": [{"type": "HEART_OF_THE_MOUNTAIN", "tier": 5}],
            },
            "CATA15_ACC": {
                "id": "CATA15_ACC",
                "name": "Cata15 Acc",
                "category": "ACCESSORY",
                "tier": "RARE",
                "requirements": [{"type": "DUNGEON_SKILL", "dungeon_type": "CATACOMBS", "level": 15}],
            },
            "MELODY_ACC": {
                "id": "MELODY_ACC",
                "name": "Melody Hair",
                "category": "ACCESSORY",
                "tier": "EPIC",
                "requirements": [{"type": "MELODY_HAIR"}],
            },
        }
        prices = sb_prices.MarketPrices(
            ah_live={
                k: {"lowest": 100_000.0, "second_lowest": 110_000.0, "count": 5}
                for k in items
            }
        )
        detail = {
            "gear": {"talisman_bag": [], "inventory": [], "ender_chest": [], "personal_vault": [], "backpacks": {}},
            "combat": {
                "catacombs_level": 11,
                "slayers": {"spider": {"level": 3}, "enderman": {"level": 0}},
            },
            "hotm": {"tier": 4},
            "leveling": {"skills": {"combat": {"level": 20}}},
        }
        res_hidden = sb_opt.compute_missing_mp(detail, items, {}, prices, include_locked=False)
        self.assertEqual([c["id"] for c in res_hidden["buyable"]], ["SPIDER_RING"])
        self.assertEqual(res_hidden["locked"], [])
        self.assertEqual(res_hidden["locked_omitted_count"], 4)
        self.assertIn("--include-locked", sb_opt.format_missing_mp(res_hidden))

        res_shown = sb_opt.compute_missing_mp(detail, items, {}, prices, include_locked=True)
        locked_ids = {c["id"] for c in res_shown["locked"]}
        self.assertEqual(locked_ids, {"TARANTULA_TALISMAN", "HOTM5_ACC", "CATA15_ACC", "MELODY_ACC"})
        rendered = sb_opt.format_missing_mp(res_shown)
        self.assertIn("Locked Accessories", rendered)
        self.assertIn("Spider Slayer 6", rendered)

    def test_recursive_craft_owned_predecessor_deduction_and_cycle_guard(self):
        items = {
            "CHAIN_T1": {"id": "CHAIN_T1", "name": "Chain T1", "category": "ACCESSORY", "tier": "COMMON"},
            "CHAIN_T2": {"id": "CHAIN_T2", "name": "Chain T2", "category": "ACCESSORY", "tier": "UNCOMMON"},
            "CHAIN_T3": {"id": "CHAIN_T3", "name": "Chain T3", "category": "ACCESSORY", "tier": "RARE"},
            "CYC_A": {"id": "CYC_A", "name": "Cycle A", "category": "ACCESSORY", "tier": "COMMON"},
            "BINGO_ACC": {"id": "BINGO_ACC", "name": "Bingo Acc", "category": "ACCESSORY", "tier": "COMMON"},
        }
        neu_misc = {"talisman_upgrades": {"CHAIN_T1": ["CHAIN_T2"], "CHAIN_T2": ["CHAIN_T3"]}}
        prices = sb_prices.MarketPrices(
            bazaar={"MAT_X": {"quick_status": {"buyPrice": 1_000.0, "sellPrice": 900.0}}},
            ah_live={
                # T2 inflated on live AH (500k), T3 inflated on live AH (900k)
                "CHAIN_T2": {"lowest": 500_000.0, "second_lowest": 550_000.0, "count": 3},
                "CHAIN_T3": {"lowest": 900_000.0, "second_lowest": 950_000.0, "count": 3},
            },
        )
        catalog = {
            "forge": [],
            "minions": {},
            "crafting": {
                "CHAIN_T2": {"id": "CHAIN_T2", "name": "Chain T2", "inputs": [("CHAIN_T1", 1), ("MAT_X", 10)], "craft_req": None},
                "CHAIN_T3": {"id": "CHAIN_T3", "name": "Chain T3", "inputs": [("CHAIN_T2", 1), ("MAT_X", 20)], "craft_req": None},
                "CYC_A": {"id": "CYC_A", "name": "Cycle A", "inputs": [("CYC_B", 1)], "craft_req": None},
                "CYC_B": {"id": "CYC_B", "name": "Cycle B", "inputs": [("CYC_A", 1)], "craft_req": None},
                "BINGO_ACC": {
                    "id": "BINGO_ACC",
                    "name": "Bingo Acc",
                    "inputs": [("MAT_X", 1)],
                    "craft_req": {"type": "unknown", "raw": "Requires: Bingo Rank IV"},
                },
            },
            "source": "neurepo",
        }
        detail = {
            "gear": {
                "talisman_bag": [{"id": "CHAIN_T1", "recomb": 0}],
                "inventory": [],
                "ender_chest": [],
                "personal_vault": [],
                "backpacks": {},
            }
        }
        res = sb_opt.compute_missing_mp(
            detail, items, neu_misc, prices, catalog=catalog, include_unavailable=True
        )
        # T2 costs 10k (+2 MP = 5k/MP); T3 costs 30k (+5 MP = 6k/MP) -> T2 wins family dedup with craft cost 10k
        # Let's also verify T3 direct cost when T2 is more expensive than T3 per MP:
        by_id = {c["id"]: c for c in res["buyable"]}
        self.assertIn("CHAIN_T2", by_id)
        self.assertEqual(by_id["CHAIN_T2"]["price_source"], "craft")
        self.assertAlmostEqual(by_id["CHAIN_T2"]["cost"], 10_000.0)
        # Cyclic and unknown craft_req terminate cleanly and go to unavailable
        unavail_ids = {c["id"] for c in res["unavailable"]}
        self.assertEqual(unavail_ids, {"CYC_A", "BINGO_ACC"})

        # Now make T2 cost 25k (+2 MP = 12.5k/MP) and T3 cost T2 + 5k = 30k (+5 MP = 6k/MP) -> T3 wins at 30k!
        catalog["crafting"]["CHAIN_T2"]["inputs"] = [("CHAIN_T1", 1), ("MAT_X", 25)]
        catalog["crafting"]["CHAIN_T3"]["inputs"] = [("CHAIN_T2", 1), ("MAT_X", 5)]
        res2 = sb_opt.compute_missing_mp(detail, items, neu_misc, prices, catalog=catalog)
        by_id2 = {c["id"]: c for c in res2["buyable"]}
        self.assertIn("CHAIN_T3", by_id2)
        self.assertEqual(by_id2["CHAIN_T3"]["price_source"], "craft")
        self.assertAlmostEqual(by_id2["CHAIN_T3"]["cost"], 30_000.0)

    def test_collections_api_off_blocks_collection_crafts_and_warns(self):
        items = {
            "COLL_ACC": {"id": "COLL_ACC", "name": "Coll Acc", "category": "ACCESSORY", "tier": "COMMON"},
        }
        prices = sb_prices.MarketPrices(
            bazaar={"SPONGE": {"quick_status": {"buyPrice": 100.0, "sellPrice": 90.0}}},
            ah_live={},
        )
        catalog = {
            "forge": [],
            "minions": {},
            "crafting": {
                "COLL_ACC": {
                    "id": "COLL_ACC",
                    "name": "Coll Acc",
                    "inputs": [("SPONGE", 10)],
                    "craft_req": {"type": "collection", "name": "Sponge", "tier": 4},
                }
            },
            "source": "neurepo",
        }
        detail = {
            "meta": {"api_visibility": {"collections": False}},
            "gear": {"talisman_bag": [], "inventory": [], "ender_chest": [], "personal_vault": [], "backpacks": {}},
            "collections": {},
        }
        res = sb_opt.compute_missing_mp(
            detail, items, {}, prices, catalog=catalog, include_unavailable=True
        )
        self.assertEqual(res["buyable"], [])
        self.assertEqual(res["collections_enabled"], False)
        self.assertEqual({c["id"] for c in res["unavailable"]}, {"COLL_ACC"})
        rendered = sb_opt.format_missing_mp(res)
        self.assertIn("Collections API is OFF", rendered)

    def test_owned_predecessor_deducted_only_once_for_multi_copy_recipes_and_craft_family_dedup(self):
        # Regression: owning 1x SCARF_STUDIES must NOT make 4x SCARF_STUDIES (Thesis) or 16x (Grimoire) cost 0!
        # Regression: crafting chains missing from neu_misc["talisman_upgrades"] (e.g. Fish Affinity) must still dedup.
        items = {
            "SCARF_STUDIES": {"id": "SCARF_STUDIES", "name": "Scarf's Studies", "category": "ACCESSORY", "tier": "RARE"},
            "SCARF_THESIS": {"id": "SCARF_THESIS", "name": "Scarf's Thesis", "category": "ACCESSORY", "tier": "EPIC"},
            "SCARF_GRIMOIRE": {"id": "SCARF_GRIMOIRE", "name": "Scarf's Grimoire", "category": "ACCESSORY", "tier": "LEGENDARY"},
            "FISH_AFFINITY_TALISMAN": {"id": "FISH_AFFINITY_TALISMAN", "name": "Fish Talisman", "category": "ACCESSORY", "tier": "COMMON"},
            "FISH_AFFINITY_RING": {"id": "FISH_AFFINITY_RING", "name": "Fish Ring", "category": "ACCESSORY", "tier": "UNCOMMON"},
            "FISH_AFFINITY_ARTIFACT": {"id": "FISH_AFFINITY_ARTIFACT", "name": "Fish Artifact", "category": "ACCESSORY", "tier": "RARE"},
        }
        prices = sb_prices.MarketPrices(
            bazaar={"ENCHANTED_RAW_FISH": {"quick_status": {"buyPrice": 1_000.0, "sellPrice": 900.0}}},
            ah_live={
                "SCARF_STUDIES": {"lowest": 100_000.0, "second_lowest": 110_000.0, "count": 10},
                "SCARF_THESIS": {"lowest": 500_000.0, "second_lowest": 550_000.0, "count": 5},
                "SCARF_GRIMOIRE": {"lowest": 2_500_000.0, "second_lowest": 2_600_000.0, "count": 5},
                "FISH_AFFINITY_TALISMAN": {"lowest": 10_000.0, "second_lowest": 12_000.0, "count": 5},
            },
        )
        catalog = {
            "forge": [],
            "minions": {},
            "crafting": {
                "SCARF_THESIS": {"id": "SCARF_THESIS", "name": "Scarf's Thesis", "inputs": [("SCARF_STUDIES", 4)], "craft_req": None},
                "SCARF_GRIMOIRE": {"id": "SCARF_GRIMOIRE", "name": "Scarf's Grimoire", "inputs": [("SCARF_THESIS", 4)], "craft_req": None},
                "FISH_AFFINITY_RING": {
                    "id": "FISH_AFFINITY_RING",
                    "name": "Fish Ring",
                    "inputs": [("FISH_AFFINITY_TALISMAN", 1), ("ENCHANTED_RAW_FISH", 8)],
                    "craft_req": None,
                },
                "FISH_AFFINITY_ARTIFACT": {
                    "id": "FISH_AFFINITY_ARTIFACT",
                    "name": "Fish Artifact",
                    "inputs": [("FISH_AFFINITY_RING", 1), ("ENCHANTED_RAW_FISH", 16)],
                    "craft_req": None,
                },
            },
            "source": "neurepo",
        }
        detail = {
            "gear": {
                "talisman_bag": [{"id": "SCARF_STUDIES", "recomb": 0}],
                "inventory": [],
                "ender_chest": [],
                "personal_vault": [],
                "backpacks": {},
            }
        }
        # Note: neu_misc is empty — family edges must be inferred from catalog["crafting"] too!
        res = sb_opt.compute_missing_mp(detail, items, {}, prices, catalog=catalog)
        by_id = {c["id"]: c for c in res["buyable"]}

        # Owning 1x SCARF_STUDIES: Thesis needs 3 more Studies = 300k (+4 MP -> 75k/MP);
        # Grimoire needs 15 more Studies = 1.5M (+8 MP -> 187.5k/MP) -> Thesis wins at 300k (NOT 0!)
        scarf_picks = [c for c in res["buyable"] if c["id"].startswith("SCARF_")]
        self.assertEqual(len(scarf_picks), 1)
        self.assertEqual(scarf_picks[0]["id"], "SCARF_THESIS")
        self.assertAlmostEqual(scarf_picks[0]["cost"], 300_000.0)

        # Only ONE tier from Fish Affinity family may appear in buyable
        fish_picks = [c for c in res["buyable"] if c["id"].startswith("FISH_AFFINITY_")]
        self.assertEqual(len(fish_picks), 1)

    def test_special_accessory_zero_ap_excluded_and_header_updated(self):
        items = {
            "DANTE_RING": {
                "id": "DANTE_RING",
                "name": "Dante Ring",
                "category": "ACCESSORY",
                "tier": "SPECIAL",
            },
            "ADMIN_RELIC": {
                "id": "ADMIN_RELIC",
                "name": "Admin Relic",
                "category": "ACCESSORY",
                "tier": "VERY_SPECIAL",
            },
            "ZOMBIE_TALISMAN": {
                "id": "ZOMBIE_TALISMAN",
                "name": "Zombie Talisman",
                "category": "ACCESSORY",
                "tier": "COMMON",
            },
        }
        prices = sb_prices.MarketPrices(
            ah_lbin={
                "DANTE_RING": 100_000.0,
                "ADMIN_RELIC": 200_000.0,
                "ZOMBIE_TALISMAN": 15_000.0,
            }
        )
        res = sb_opt.compute_missing_mp(
            {"gear": {}},
            items,
            {},
            prices,
            include_soulbound=True,
            include_locked=True,
            include_unavailable=True,
        )
        all_ids = {
            c["id"]
            for key in ("buyable", "locked", "unavailable", "soulbound")
            for c in res[key]
        }
        self.assertEqual(all_ids, {"ZOMBIE_TALISMAN"})
        self.assertNotIn("DANTE_RING", all_ids)
        self.assertNotIn("ADMIN_RELIC", all_ids)
        rendered = sb_opt.format_missing_mp(res)
        self.assertIn("Accessory Power (MP)", rendered)


def _sample_items_for_museum() -> dict[str, dict]:
    return {
        "ASPECT_OF_THE_END": {
            "id": "ASPECT_OF_THE_END",
            "name": "Aspect of the End",
            "category": "SWORD",
            "museum_data": {
                "donation_xp": 4,
                "category": "COMBAT",
                "parent": {"ASPECT_OF_THE_END": "ASPECT_OF_THE_VOID"},
                "mapped_item_ids": [],
            },
        },
        "ASPECT_OF_THE_VOID": {
            "id": "ASPECT_OF_THE_VOID",
            "name": "Aspect of the Void",
            "category": "SWORD",
            "museum_data": {
                "donation_xp": 6,
                "category": "COMBAT",
                "parent": {},
                "mapped_item_ids": [],
            },
        },
        "ROGUE_SWORD": {
            "id": "ROGUE_SWORD",
            "name": "Rogue Sword",
            "category": "SWORD",
            "museum_data": {
                "donation_xp": 2,
                "category": "COMBAT",
                "parent": {},
                "mapped_item_ids": [],
            },
        },
        "DAEDALUS_AXE": {
            "id": "DAEDALUS_AXE",
            "name": "Daedalus Axe",
            "category": "SWORD",
            "museum_data": {
                "donation_xp": 10,
                "category": "COMBAT",
                "parent": {},
                "mapped_item_ids": ["STARRED_DAEDALUS_AXE"],
            },
        },
        "HYPERION": {
            "id": "HYPERION",
            "name": "Hyperion",
            "category": "SWORD",
            "museum_data": {
                "donation_xp": 15,
                "category": "COMBAT",
                "parent": {},
                "mapped_item_ids": [],
            },
        },
        "LIVID_DAGGER": {
            "id": "LIVID_DAGGER",
            "name": "Livid Dagger",
            "category": "SWORD",
            "museum_data": {
                "donation_xp": 8,
                "category": "COMBAT",
                "parent": {},
                "mapped_item_ids": [],
            },
        },
        "FANCY_SWORD": {
            "id": "FANCY_SWORD",
            "name": "Fancy Sword",
            "category": "SWORD",
            "museum_data": {
                "donation_xp": 1,
                "category": "COMBAT",
                "parent": {},
                "mapped_item_ids": [],
            },
        },
        "GLACITE_HELMET": {
            "id": "GLACITE_HELMET",
            "name": "Glacite Helmet",
            "category": "HELMET",
            "museum_data": {"category": "MINING", "parent": {}, "armor_set_donation_xp": {"GLACITE": 4}},
        },
        "GLACITE_CHESTPLATE": {
            "id": "GLACITE_CHESTPLATE",
            "name": "Glacite Chestplate",
            "category": "CHESTPLATE",
            "museum_data": {"category": "MINING", "parent": {}, "armor_set_donation_xp": {"GLACITE": 4}},
        },
        "GLACITE_LEGGINGS": {
            "id": "GLACITE_LEGGINGS",
            "name": "Glacite Leggings",
            "category": "LEGGINGS",
            "museum_data": {"category": "MINING", "parent": {}, "armor_set_donation_xp": {"GLACITE": 4}},
        },
        "GLACITE_BOOTS": {
            "id": "GLACITE_BOOTS",
            "name": "Glacite Boots",
            "category": "BOOTS",
            "museum_data": {"category": "MINING", "parent": {}, "armor_set_donation_xp": {"GLACITE": 4}},
        },
        "STRONG_DRAGON_HELMET": {
            "id": "STRONG_DRAGON_HELMET",
            "name": "Strong Dragon Helmet",
            "category": "HELMET",
            "museum_data": {"category": "COMBAT", "parent": {}, "armor_set_donation_xp": {"STRONG_DRAGON": 6}},
        },
        "STRONG_DRAGON_CHESTPLATE": {
            "id": "STRONG_DRAGON_CHESTPLATE",
            "name": "Strong Dragon Chestplate",
            "category": "CHESTPLATE",
            "museum_data": {"category": "COMBAT", "parent": {}, "armor_set_donation_xp": {"STRONG_DRAGON": 6}},
        },
        "STRONG_DRAGON_LEGGINGS": {
            "id": "STRONG_DRAGON_LEGGINGS",
            "name": "Strong Dragon Leggings",
            "category": "LEGGINGS",
            "museum_data": {"category": "COMBAT", "parent": {}, "armor_set_donation_xp": {"STRONG_DRAGON": 6}},
        },
        "STRONG_DRAGON_BOOTS": {
            "id": "STRONG_DRAGON_BOOTS",
            "name": "Strong Dragon Boots",
            "category": "BOOTS",
            "museum_data": {"category": "COMBAT", "parent": {}, "armor_set_donation_xp": {"STRONG_DRAGON": 6}},
        },
        "NECRON_HELMET": {
            "id": "NECRON_HELMET",
            "name": "Necron's Helmet",
            "category": "HELMET",
            "museum_data": {"category": "COMBAT", "parent": {}, "armor_set_donation_xp": {"NECRON": 12}},
        },
        "NECRON_CHESTPLATE": {
            "id": "NECRON_CHESTPLATE",
            "name": "Necron's Chestplate",
            "category": "CHESTPLATE",
            "museum_data": {"category": "COMBAT", "parent": {}, "armor_set_donation_xp": {"NECRON": 12}},
        },
        "NECRON_LEGGINGS": {
            "id": "NECRON_LEGGINGS",
            "name": "Necron's Leggings",
            "category": "LEGGINGS",
            "museum_data": {"category": "COMBAT", "parent": {}, "armor_set_donation_xp": {"NECRON": 12}},
        },
        "NECRON_BOOTS": {
            "id": "NECRON_BOOTS",
            "name": "Necron's Boots",
            "category": "BOOTS",
            "museum_data": {"category": "COMBAT", "parent": {}, "armor_set_donation_xp": {"NECRON": 12}},
        },
    }


class TestDonatableMuseum(unittest.TestCase):
    def test_storage_locations_parent_exclusion_and_armor_sets(self):
        items = _sample_items_for_museum()
        prices = sb_prices.MarketPrices(
            ah_lbin={
                "ROGUE_SWORD": 10_000.0,
                "DAEDALUS_AXE": 500_000.0,
                "HYPERION": 1_500_000_000.0,
                "LIVID_DAGGER": 5_000_000.0,
                "FANCY_SWORD": 5_000.0,
                "GLACITE_HELMET": 50_000.0,
                "GLACITE_CHESTPLATE": 50_000.0,
                "GLACITE_LEGGINGS": 50_000.0,
                "GLACITE_BOOTS": 50_000.0,
            }
        )
        detail = {
            "museum": {
                "enabled": True,
                "items": {
                    "ASPECT_OF_THE_VOID": {"borrowing": False},
                    "ROGUE_SWORD": {"borrowing": False},
                },
            },
            "gear": {
                "armor": [
                    {"id": "NECRON_HELMET"},
                    {"id": "NECRON_CHESTPLATE"},
                    {"id": "NECRON_LEGGINGS"},
                    {"id": "NECRON_BOOTS"},
                ],
                "equipment": [],
                "inventory": [{"id": "ASPECT_OF_THE_END"}, {"id": "LIVID_DAGGER"}],
                "ender_chest": [{"id": "ROGUE_SWORD"}, {"id": "GLACITE_HELMET"}, {"id": "GLACITE_CHESTPLATE"}],
                "wardrobe": [
                    {"id": "GLACITE_LEGGINGS"},
                    {"id": "STRONG_DRAGON_HELMET"},
                    {"id": "STRONG_DRAGON_CHESTPLATE"},
                ],
                "personal_vault": [],
                "backpacks": {"1": [{"id": "STARRED_DAEDALUS_AXE"}]},
            },
        }
        island_chests = [
            {"id": "GLACITE_BOOTS", "name": "Glacite Boots", "count": 1, "pos": [12, 65, -34]},
            {"id": "FANCY_SWORD", "name": "Fancy Sword", "count": 1, "pos": [12, 65, -34]},
            {"id": "HYPERION", "name": "Hyperion", "count": 1, "pos": [-5, 70, 8]},
        ]

        res = sb_opt.compute_donatable_museum(
            detail,
            items,
            prices,
            island_chests=island_chests,
            max_value=2_000_000.0,
            show_partial=False,
            include_equipped=False,
        )

        item_by_id = {entry["id"]: entry for entry in res["items"]}
        # Already donated & parent-donated excluded
        self.assertNotIn("ROGUE_SWORD", item_by_id)
        self.assertNotIn("ASPECT_OF_THE_END", item_by_id)

        # Detected across inventory, backpacks (mapped_item_ids), and island_chests
        self.assertIn("DAEDALUS_AXE", item_by_id)
        self.assertIn("backpack:1", item_by_id["DAEDALUS_AXE"]["locations"])
        self.assertIn("FANCY_SWORD", item_by_id)
        self.assertTrue(any("[12, 65, -34]" in loc for loc in item_by_id["FANCY_SWORD"]["locations"]))
        self.assertIn("LIVID_DAGGER", item_by_id)
        self.assertTrue(item_by_id["LIVID_DAGGER"]["high_value"])
        self.assertIn("HYPERION", item_by_id)
        self.assertTrue(item_by_id["HYPERION"]["high_value"])
        self.assertFalse(item_by_id["DAEDALUS_AXE"]["high_value"])

        # Complete 4/4 GLACITE set ready; 2/4 STRONG_DRAGON hidden; equipped NECRON excluded
        ready_sets = {s["set_id"]: s for s in res["armor_sets"]}
        self.assertIn("GLACITE", ready_sets)
        self.assertEqual(ready_sets["GLACITE"]["total_pieces"], 4)
        self.assertNotIn("NECRON", ready_sets)
        self.assertEqual(res["partial_sets"], [])

        rendered = sb_opt.format_donatable_museum(res)
        self.assertIn("GLACITE", rendered)
        self.assertIn("[12, 65, -34]", rendered)
        self.assertIn("[HIGH VALUE]", rendered)

        # show_partial=True surfaces 2/4 STRONG_DRAGON; include_equipped=True surfaces NECRON
        res_full = sb_opt.compute_donatable_museum(
            detail,
            items,
            prices,
            island_chests=island_chests,
            max_value=2_000_000.0,
            show_partial=True,
            include_equipped=True,
        )
        self.assertEqual([s["set_id"] for s in res_full["partial_sets"]], ["STRONG_DRAGON"])
        self.assertEqual(len(res_full["partial_sets"][0]["owned_pieces"]), 2)
        self.assertIn("NECRON", {s["set_id"] for s in res_full["armor_sets"]})

    def test_parent_armor_set_exclusion_and_cli_scaffold(self):
        items = _sample_items_for_museum()
        items["PERFECT_HELMET_12"] = {
            "id": "PERFECT_HELMET_12",
            "name": "Perfect Helmet - Tier XII",
            "category": "HELMET",
            "museum_data": {
                "category": "COMBAT",
                "parent": {"PERFECT_TIER_12": "PERFECT_TIER_13"},
                "armor_set_donation_xp": {"PERFECT_TIER_12": 8},
            },
        }
        detail = {
            "meta": {
                "uuid": "00000000000040008000000000000001",
                "profile_name": "Banana",
            },
            "museum": {"enabled": True, "items": {"PERFECT_TIER_13": {"borrowing": False}}},
            "gear": {
                "inventory": [{"id": "PERFECT_HELMET_12"}, {"id": "FANCY_SWORD"}],
                "ender_chest": [],
                "wardrobe": [],
                "personal_vault": [],
                "backpacks": {},
            },
        }
        prices = sb_prices.MarketPrices(ah_lbin={"FANCY_SWORD": 5_000.0})
        res = sb_opt.compute_donatable_museum(detail, items, prices)
        self.assertEqual(res["armor_sets"], [])

        # CLI scaffold: missing profile_detail.json returns exit code 1 cleanly
        with tempfile.TemporaryDirectory() as tmp:
            missing_detail = Path(tmp) / "missing_detail.json"
            missing_cfg = Path(tmp) / "missing_cfg.json"
            with mock.patch.object(sb_opt.sb_sync, "DETAIL_PATH", missing_detail), \
                 mock.patch.object(sb_opt.sb_sync, "CONFIG_PATH", missing_cfg), \
                 mock.patch("sys.stderr"):
                self.assertEqual(sb_opt.main(["missing-mp"]), 1)

            # CLI scaffold: valid context runs missing-mp and donatable-museum
            missing_detail.write_text(json.dumps(detail), encoding="utf-8")
            with mock.patch.object(sb_opt.sb_sync, "DETAIL_PATH", missing_detail), \
                 mock.patch.object(sb_opt.sb_sync, "CONFIG_PATH", missing_cfg), \
                 mock.patch.object(sb_opt.sb_prices, "load_market_prices", return_value=prices), \
                 mock.patch.object(sb_opt.sb_prices, "load_hypixel_items", return_value=items), \
                 mock.patch.object(sb_opt.sb_prices, "load_neu_misc", return_value=_sample_neu_misc()), \
                 mock.patch("sys.stdout"):
                self.assertEqual(sb_opt.main(["donatable-museum", "--max-value", "1M"]), 0)
                self.assertEqual(sb_opt.main(["missing-mp", "--budget", "50k"]), 0)

    def test_museum_disabled_warning(self):
        items = _sample_items_for_museum()
        prices = sb_prices.MarketPrices(ah_lbin={"FANCY_SWORD": 5_000.0})
        base_gear = {
            "inventory": [{"id": "FANCY_SWORD"}],
            "ender_chest": [],
            "wardrobe": [],
            "personal_vault": [],
            "backpacks": {},
        }

        res_off = sb_opt.compute_donatable_museum(
            {"museum": {"enabled": False, "items": {}}, "gear": base_gear},
            items,
            prices,
        )
        out_off = sb_opt.format_donatable_museum(res_off)
        self.assertIn("[!] Museum API is OFF", out_off)

        res_on = sb_opt.compute_donatable_museum(
            {"museum": {"enabled": True, "items": {}}, "gear": base_gear},
            items,
            prices,
        )
        out_on = sb_opt.format_donatable_museum(res_on)
        self.assertNotIn("[!] Museum API is OFF", out_on)

    def test_live_ah_vs_historical_est_marker(self):
        items = _sample_items_for_museum()
        prices = sb_prices.MarketPrices(
            ah_live={
                "DAEDALUS_AXE": {"lowest": 500_000.0, "second_lowest": 520_000.0, "count": 4},
                "GLACITE_HELMET": {"lowest": 50_000.0, "second_lowest": 55_000.0, "count": 5},
                "GLACITE_CHESTPLATE": {"lowest": 50_000.0, "second_lowest": 55_000.0, "count": 5},
                "GLACITE_LEGGINGS": {"lowest": 50_000.0, "second_lowest": 55_000.0, "count": 5},
            },
            ah_est={
                "FANCY_SWORD": 5_000.0,
                "GLACITE_BOOTS": 45_000.0,
            },
        )
        detail = {
            "museum": {"enabled": True, "items": {}},
            "gear": {
                "inventory": [
                    {"id": "DAEDALUS_AXE"},
                    {"id": "FANCY_SWORD"},
                    {"id": "GLACITE_HELMET"},
                    {"id": "GLACITE_CHESTPLATE"},
                    {"id": "GLACITE_LEGGINGS"},
                    {"id": "GLACITE_BOOTS"},
                ],
                "ender_chest": [],
                "wardrobe": [],
                "personal_vault": [],
                "backpacks": {},
            },
        }
        res = sb_opt.compute_donatable_museum(detail, items, prices)
        by_id = {e["id"]: e for e in res["items"]}
        self.assertFalse(by_id["DAEDALUS_AXE"]["value_is_estimated"])
        self.assertTrue(by_id["FANCY_SWORD"]["value_is_estimated"])
        self.assertAlmostEqual(by_id["FANCY_SWORD"]["value"], 5_000.0)
        self.assertTrue(res["armor_sets"][0]["value_is_estimated"])
        rendered = sb_opt.format_donatable_museum(res)
        self.assertIn("5.0k [est]", rendered)
        self.assertIn("195.0k [est]", rendered)
        self.assertNotIn("500.0k [est]", rendered)

    def test_live_ah_on_held_variant_beats_historical_est_on_canonical_id(self):
        items = _sample_items_for_museum()
        # DAEDALUS_AXE (canonical) only has historical ah_est=500k,
        # while STARRED_DAEDALUS_AXE (held variant) has LIVE AH=1.2M.
        # Live AH on held variant MUST win over historical est on canonical ID!
        prices = sb_prices.MarketPrices(
            ah_live={
                "STARRED_DAEDALUS_AXE": {
                    "lowest": 1_200_000.0,
                    "second_lowest": 1_250_000.0,
                    "count": 3,
                }
            },
            ah_est={"DAEDALUS_AXE": 500_000.0},
        )
        detail = {
            "museum": {"enabled": True, "items": {}},
            "gear": {
                "inventory": [{"id": "STARRED_DAEDALUS_AXE"}],
                "ender_chest": [],
                "wardrobe": [],
                "personal_vault": [],
                "backpacks": {},
            },
        }
        res = sb_opt.compute_donatable_museum(detail, items, prices)
        daed = next(e for e in res["items"] if e["id"] == "DAEDALUS_AXE")
        self.assertAlmostEqual(daed["value"], 1_200_000.0)
        self.assertFalse(daed["value_is_estimated"])
        self.assertNotIn("[est]", sb_opt.format_donatable_museum(res))

    def test_compute_donatable_museum_scans_equipment_wardrobe(self):
        items = _sample_items_for_museum()
        items["RIFT_NECKLACE"] = {
            "id": "RIFT_NECKLACE",
            "name": "Rift Necklace",
            "category": "NECKLACE",
            "museum_data": {"type": "ITEMS", "donation_xp": 5},
        }
        prices = sb_prices.MarketPrices()
        detail = {
            "museum": {"enabled": True, "items": {}},
            "gear": {
                "inventory": [],
                "ender_chest": [],
                "wardrobe": [],
                "equipment_wardrobe": [{"id": "RIFT_NECKLACE", "wardrobe_slot": 1}],
                "personal_vault": [],
                "backpacks": {},
            },
        }
        res = sb_opt.compute_donatable_museum(detail, items, prices)
        by_id = {e["id"]: e for e in res["items"]}
        self.assertIn("RIFT_NECKLACE", by_id)
        self.assertIn("equipment_wardrobe", by_id["RIFT_NECKLACE"]["locations"])


class TestCheapestMinions(unittest.TestCase):
    def _sample_minion_catalog(self) -> dict:
        return {
            "source": "neurepo",
            "forge": [],
            "minions": {
                "COAL_GENERATOR": {
                    1: {
                        "id": "COAL_GENERATOR_1",
                        "name": "Coal Minion I",
                        "tier": 1,
                        "inputs": [("COAL", 80), ("WOOD_PICKAXE", 1)],
                        "requires_prev": None,
                    },
                    4: {
                        "id": "COAL_GENERATOR_4",
                        "name": "Coal Minion IV",
                        "tier": 4,
                        "inputs": [("COAL", 512)],
                        "requires_prev": "COAL_GENERATOR_3",
                    },
                    5: {
                        "id": "COAL_GENERATOR_5",
                        "name": "Coal Minion V",
                        "tier": 5,
                        "inputs": [("ENCHANTED_COAL", 8)],
                        "requires_prev": "COAL_GENERATOR_4",
                    },
                    6: {
                        "id": "COAL_GENERATOR_6",
                        "name": "Coal Minion VI",
                        "tier": 6,
                        "inputs": [("ENCHANTED_COAL", 24)],
                        "requires_prev": "COAL_GENERATOR_5",
                    },
                    7: {
                        "id": "COAL_GENERATOR_7",
                        "name": "Coal Minion VII",
                        "tier": 7,
                        "inputs": [("ENCHANTED_COAL", 64)],
                        "requires_prev": "COAL_GENERATOR_6",
                    },
                    # Recipe-less T12 absent from catalog, as parsed by sb_prices
                },
                "IRON_GENERATOR": {
                    1: {
                        "id": "IRON_GENERATOR_1",
                        "name": "Iron Minion I",
                        "tier": 1,
                        "inputs": [("IRON_INGOT", 80), ("WOOD_PICKAXE", 1)],
                        "requires_prev": None,
                    },
                    2: {
                        "id": "IRON_GENERATOR_2",
                        "name": "Iron Minion II",
                        "tier": 2,
                        "inputs": [("IRON_INGOT", 160)],
                        "requires_prev": "IRON_GENERATOR_1",
                    },
                    3: {
                        "id": "IRON_GENERATOR_3",
                        "name": "Iron Minion III",
                        "tier": 3,
                        "inputs": [("IRON_INGOT", 320)],
                        "requires_prev": "IRON_GENERATOR_2",
                    },
                },
                "REDSTONE_GENERATOR": {
                    1: {
                        "id": "REDSTONE_GENERATOR_1",
                        "name": "Redstone Minion I",
                        "tier": 1,
                        "inputs": [("REDSTONE", 80), ("WOOD_PICKAXE", 1)],
                        "requires_prev": None,
                    },
                    2: {
                        "id": "REDSTONE_GENERATOR_2",
                        "name": "Redstone Minion II",
                        "tier": 2,
                        "inputs": [("REDSTONE", 160)],
                        "requires_prev": "REDSTONE_GENERATOR_1",
                    },
                },
            },
        }

    def test_cumulative_cost_marginal_slot_sum_and_prerequisite_order(self):
        catalog = self._sample_minion_catalog()
        prices = sb_prices.MarketPrices(
            bazaar={
                "COAL": {"quick_status": {"buyPrice": 5.0, "sellPrice": 4.0}},
                "ENCHANTED_COAL": {"quick_status": {"buyPrice": 1_000.0, "sellPrice": 900.0}},
                "IRON_INGOT": {"quick_status": {"buyPrice": 50.0, "sellPrice": 40.0}},
                "REDSTONE": {"quick_status": {"buyPrice": 500.0, "sellPrice": 450.0}},
            }
        )
        # Player already crafted COAL up to T4, IRON T0, REDSTONE T0.
        # Need 3 unique crafts to unlock next slot.
        # Frontier costs:
        #   IRON T1 = 80*50 + 20 = 4,020
        #   IRON T2 = 160*50 = 8,000
        #   COAL T5 = 8*1000 = 8,000 (NOT including T1..T4!)
        #   IRON T3 = 320*50 = 16,000
        #   COAL T6 = 24*1000 = 24,000 (cumulative = 8,000 + 24,000 = 32,000)
        #   REDSTONE T1 = 80*500 + 20 = 40,020
        detail = {
            "minions": {
                "unique_crafted": 12,
                "next_slot_at": 15,
                "to_next_slot": 3,
                "by_type": {"COAL": 4},
            }
        }

        res = sb_opt.compute_cheapest_minions(detail, catalog, prices, buy_mode="instant")
        cands = res["candidates"]

        # Prerequisite ordering: T1 before T2 before T3; COAL T5 before T6 before T7
        coal_cands = [c for c in cands if c["minion_type"] == "COAL"]
        self.assertEqual([c["tier"] for c in coal_cands], [5, 6, 7])
        self.assertAlmostEqual(coal_cands[0]["step_cost"], 8_000.0)
        self.assertAlmostEqual(coal_cands[0]["cumulative_cost"], 8_000.0)
        self.assertAlmostEqual(coal_cands[1]["step_cost"], 24_000.0)
        self.assertAlmostEqual(coal_cands[1]["cumulative_cost"], 32_000.0)
        self.assertAlmostEqual(coal_cands[2]["step_cost"], 64_000.0)
        self.assertAlmostEqual(coal_cands[2]["cumulative_cost"], 96_000.0)

        # Next 3 crafts for slot: IRON T1 (4,020) + COAL T5 (8,000) + IRON T2 (8,000) = 20,020
        self.assertEqual(res["to_next_slot"], 3)
        self.assertAlmostEqual(res["slot_total_cost"], 20_020.0)
        self.assertEqual(len(res["slot_picks"]), 3)

        # When COAL T5 and COAL T6 are both picked, T5 is NOT double-counted in slot_total_cost
        detail_coal_only = {
            "minions": {
                "unique_crafted": 13,
                "next_slot_at": 15,
                "to_next_slot": 2,
                "by_type": {"COAL": 4, "IRON": 3, "REDSTONE": 2},
            }
        }
        res_coal = sb_opt.compute_cheapest_minions(detail_coal_only, catalog, prices)
        self.assertEqual([(c["minion_type"], c["tier"]) for c in res_coal["slot_picks"]], [("COAL", 5), ("COAL", 6)])
        self.assertAlmostEqual(res_coal["slot_total_cost"], 8_000.0 + 24_000.0)

        # Buy mode "order" uses sellPrice from quick_status
        res_order = sb_opt.compute_cheapest_minions(detail_coal_only, catalog, prices, buy_mode="order")
        self.assertAlmostEqual(res_order["slot_total_cost"], 8 * 900.0 + 24 * 900.0)

    def test_prerequisite_frontier_blocks_cheaper_later_tier_until_prev_bought(self):
        # Even if T6 step cost is artificially cheaper than T5, T5 must be picked before T6
        catalog = {
            "source": "neurepo",
            "forge": [],
            "minions": {
                "COAL_GENERATOR": {
                    5: {
                        "id": "COAL_GENERATOR_5",
                        "name": "Coal Minion V",
                        "tier": 5,
                        "inputs": [("ENCHANTED_COAL", 10)],
                        "requires_prev": "COAL_GENERATOR_4",
                    },
                    6: {
                        "id": "COAL_GENERATOR_6",
                        "name": "Coal Minion VI",
                        "tier": 6,
                        "inputs": [("ENCHANTED_COAL", 1)],
                        "requires_prev": "COAL_GENERATOR_5",
                    },
                },
                "IRON_GENERATOR": {
                    1: {
                        "id": "IRON_GENERATOR_1",
                        "name": "Iron Minion I",
                        "tier": 1,
                        "inputs": [("IRON_INGOT", 5)],
                        "requires_prev": None,
                    }
                },
            },
        }
        prices = sb_prices.MarketPrices(
            bazaar={
                "ENCHANTED_COAL": {"quick_status": {"buyPrice": 100.0, "sellPrice": 90.0}},
                "IRON_INGOT": {"quick_status": {"buyPrice": 100.0, "sellPrice": 90.0}},
            }
        )
        detail = {
            "minions": {
                "unique_crafted": 14,
                "next_slot_at": 15,
                "to_next_slot": 2,
                "by_type": {"COAL": 4},
            }
        }
        res = sb_opt.compute_cheapest_minions(detail, catalog, prices)
        picks = [(c["minion_type"], c["tier"]) for c in res["slot_picks"]]
        # IRON T1 (500) first, then COAL T5 (1000) — NOT COAL T6 (100) before COAL T5!
        self.assertEqual(picks, [("IRON", 1), ("COAL", 5)])
        self.assertAlmostEqual(res["slot_total_cost"], 1_500.0)

    def test_recipeless_t12_skipped_and_empty_catalog_diagnostic(self):
        # T11 present, T12 has no recipe (absent or empty inputs) -> never priced at 0 coins
        catalog = {
            "source": "neurepo",
            "forge": [],
            "minions": {
                "COAL_GENERATOR": {
                    11: {
                        "id": "COAL_GENERATOR_11",
                        "name": "Coal Minion XI",
                        "tier": 11,
                        "inputs": [("ENCHANTED_COAL_BLOCK", 8)],
                        "requires_prev": "COAL_GENERATOR_10",
                    },
                    12: {
                        "id": "COAL_GENERATOR_12",
                        "name": "Coal Minion XII",
                        "tier": 12,
                        "inputs": [],
                        "requires_prev": "COAL_GENERATOR_11",
                    },
                }
            },
        }
        prices = sb_prices.MarketPrices(
            bazaar={"ENCHANTED_COAL_BLOCK": {"quick_status": {"buyPrice": 100_000.0, "sellPrice": 95_000.0}}}
        )
        detail = {
            "minions": {
                "unique_crafted": 20,
                "next_slot_at": 30,
                "to_next_slot": 10,
                "by_type": {"COAL": 10},
            }
        }
        res = sb_opt.compute_cheapest_minions(detail, catalog, prices)
        self.assertEqual([(c["minion_type"], c["tier"]) for c in res["candidates"]], [("COAL", 11)])
        self.assertTrue(all(c["step_cost"] > 0 for c in res["candidates"]))

        # Empty/missing catalog["minions"] returns graceful diagnostic message
        empty_cat = {"source": "none", "forge": [], "minions": {}}
        res_empty = sb_opt.compute_cheapest_minions(detail, empty_cat, prices)
        self.assertEqual(res_empty["candidates"], [])
        self.assertTrue(res_empty["catalog_empty"])
        self.assertTrue(res_empty["diagnostic"])
        rendered_empty = sb_opt.format_cheapest_minions(res_empty)
        self.assertIn("no minion recipes", rendered_empty.lower())

        # CLI invocation with mocked context
        with tempfile.TemporaryDirectory() as tmp:
            detail_path = Path(tmp) / "detail.json"
            cfg_path = Path(tmp) / "cfg.json"
            detail_path.write_text(json.dumps(detail), encoding="utf-8")
            with mock.patch.object(sb_opt.sb_sync, "DETAIL_PATH", detail_path), \
                 mock.patch.object(sb_opt.sb_sync, "CONFIG_PATH", cfg_path), \
                 mock.patch.object(sb_opt.sb_prices, "load_market_prices", return_value=prices), \
                 mock.patch.object(sb_opt.sb_prices, "load_recipe_catalog", return_value=catalog), \
                 mock.patch.object(sb_volume, "fetch_volumes_batch", return_value={}), \
                 mock.patch("sys.stdout"):
                self.assertEqual(sb_opt.main(["cheapest-minions", "--top", "5"]), 0)

    def test_opportunity_cost_ordering_and_shared_owned_mats_deducted_once(self):
        catalog = {
            "source": "neurepo",
            "forge": [],
            "minions": {
                "COAL_GENERATOR": {
                    1: {
                        "id": "COAL_GENERATOR_1",
                        "name": "Coal Minion I",
                        "tier": 1,
                        "inputs": [("COAL", 80)],
                        "requires_prev": None,
                    },
                    2: {
                        "id": "COAL_GENERATOR_2",
                        "name": "Coal Minion II",
                        "tier": 2,
                        "inputs": [("COAL", 160)],
                        "requires_prev": "COAL_GENERATOR_1",
                    },
                },
                "REDSTONE_GENERATOR": {
                    1: {
                        "id": "REDSTONE_GENERATOR_1",
                        "name": "Redstone Minion I",
                        "tier": 1,
                        "inputs": [("REDSTONE", 80)],
                        "requires_prev": None,
                    }
                },
            },
        }
        prices = sb_prices.MarketPrices(
            bazaar={
                # COAL T1 = 800, REDSTONE T1 = 2,400, COAL T2 = 1,600
                "COAL": {"quick_status": {"buyPrice": 10.0, "sellPrice": 9.0}},
                "REDSTONE": {"quick_status": {"buyPrice": 30.0, "sellPrice": 28.0}},
            }
        )
        # Player owns all 80 REDSTONE (so Redstone Need Buy = 0!) and 100 COAL across gear + island chests.
        # Ranking MUST remain strictly by step_cost: COAL T1 (800) -> COAL T2 (1,600) -> REDSTONE T1 (2,400).
        # 100 COAL covers 80 for COAL T1 (Need Buy = 0) leaving 20 COAL for COAL T2 (Need Buy = 140 * 10 = 1,400).
        detail = {
            "minions": {
                "unique_crafted": 10,
                "next_slot_at": 15,
                "to_next_slot": 3,
                "by_type": {},
            },
            "gear": {
                "inventory": [{"id": "COAL", "count": 50}],
                "ender_chest": [{"id": "REDSTONE", "count": 40}],
                "backpacks": {"0": [{"id": "COAL", "count": 20}]},
                "personal_vault": [],
                "sacks": {"REDSTONE": 40},
            },
        }
        island_chests = [
            {"id": "COAL", "name": "Coal", "count": 30, "pos": [1, 2, 3]},
            "not-a-dict",
        ]
        res = sb_opt.compute_cheapest_minions(
            detail, catalog, prices, island_chests=island_chests
        )
        cands = res["candidates"]
        self.assertEqual(
            [(c["minion_type"], c["tier"]) for c in cands],
            [("COAL", 1), ("COAL", 2), ("REDSTONE", 1)],
        )
        self.assertAlmostEqual(cands[0]["net_buy_cost"], 0.0)
        self.assertEqual(cands[0]["owned_used"], {"COAL": 80})
        self.assertEqual(cands[0]["missing_inputs"], [])
        self.assertAlmostEqual(cands[1]["net_buy_cost"], 1_400.0)
        self.assertEqual(cands[1]["owned_used"], {"COAL": 20})
        self.assertEqual(cands[1]["missing_inputs"], [("COAL", 140)])
        self.assertAlmostEqual(cands[2]["net_buy_cost"], 0.0)
        self.assertAlmostEqual(res["slot_total_cost"], 800.0 + 1_600.0 + 2_400.0)
        self.assertAlmostEqual(res["slot_net_buy_cost"], 1_400.0)

    def test_unlock_status_collection_slayer_and_api_off(self):
        catalog = {
            "source": "neurepo",
            "forge": [],
            "minions": {
                "MUSHROOM_GENERATOR": {
                    1: {
                        "id": "MUSHROOM_GENERATOR_1",
                        "name": "Mushroom Minion I",
                        "tier": 1,
                        "inputs": [("RED_MUSHROOM", 80)],
                        "requires_prev": None,
                    }
                },
                "REVENANT_GENERATOR": {
                    1: {
                        "id": "REVENANT_GENERATOR_1",
                        "name": "Revenant Minion I",
                        "tier": 1,
                        "inputs": [("REVENANT_VISCERA", 1)],
                        "requires_prev": None,
                    }
                },
                "WHEAT_GENERATOR": {
                    1: {
                        "id": "WHEAT_GENERATOR_1",
                        "name": "Wheat Minion I",
                        "tier": 1,
                        "inputs": [("WHEAT", 80)],
                        "requires_prev": None,
                    }
                },
            },
        }
        prices = sb_prices.MarketPrices(
            bazaar={
                "RED_MUSHROOM": {"quick_status": {"buyPrice": 5.0, "sellPrice": 4.0}},
                "REVENANT_VISCERA": {"quick_status": {"buyPrice": 500.0, "sellPrice": 450.0}},
                "WHEAT": {"quick_status": {"buyPrice": 10.0, "sellPrice": 8.0}},
            }
        )
        detail = {
            "meta": {"api_visibility": {"collections": True}},
            "minions": {
                "unique_crafted": 10,
                "next_slot_at": 15,
                "to_next_slot": 3,
                "by_type": {},
            },
            "collections": {
                "WHEAT": {"name": "Wheat", "tier": 3, "amount": 500},
                "MUSHROOM_COLLECTION": {"name": "Mushroom", "tier": 0, "amount": 0},
            },
            "combat": {"slayers": {"zombie": {"level": 4, "xp": 2000}}},
        }
        res = sb_opt.compute_cheapest_minions(detail, catalog, prices)
        by_type = {c["minion_type"]: c for c in res["candidates"]}
        # Locked minions MUST still be included in picks toward next slot
        self.assertEqual(len(res["slot_picks"]), 3)
        self.assertFalse(by_type["MUSHROOM"]["unlocked"])
        self.assertEqual(
            by_type["MUSHROOM"]["unlock_status"],
            "Need Mushroom I (Mushroom Desert)",
        )
        self.assertFalse(by_type["REVENANT"]["unlocked"])
        self.assertIn("Need Zombie Slayer 5", by_type["REVENANT"]["unlock_status"])
        self.assertTrue(by_type["WHEAT"]["unlocked"])
        self.assertEqual(by_type["WHEAT"]["unlock_status"], "OK")

        # Collections API off -> Unknown (API off), unlocked=True
        detail_api_off = {
            "meta": {"api_visibility": {"collections": False}},
            "minions": {"unique_crafted": 10, "next_slot_at": 15, "to_next_slot": 3, "by_type": {}},
            "collections": {},
            "combat": {"slayers": {"zombie": {"level": 5, "xp": 5000}}},
        }
        res_off = sb_opt.compute_cheapest_minions(detail_api_off, catalog, prices)
        by_type_off = {c["minion_type"]: c for c in res_off["candidates"]}
        self.assertTrue(by_type_off["MUSHROOM"]["unlocked"])
        self.assertEqual(by_type_off["MUSHROOM"]["unlock_status"], "Unknown (API off)")
        self.assertTrue(by_type_off["REVENANT"]["unlocked"])
        self.assertEqual(by_type_off["REVENANT"]["unlock_status"], "OK")

        # Also accepts nested collections['by_id'] shape
        detail_by_id = {
            "meta": {"api_visibility": {"collections": True}},
            "minions": {"unique_crafted": 10, "next_slot_at": 15, "to_next_slot": 1, "by_type": {}},
            "collections": {"by_id": {"MUSHROOM_COLLECTION": {"tier": 1}}},
        }
        res_by_id = sb_opt.compute_cheapest_minions(detail_by_id, catalog, prices)
        mushroom_by_id = next(c for c in res_by_id["candidates"] if c["minion_type"] == "MUSHROOM")
        self.assertTrue(mushroom_by_id["unlocked"])
        self.assertEqual(mushroom_by_id["unlock_status"], "OK")

        # VOIDLING requires Enderman Slayer 4; MYCELIUM/RED_SAND avoid nested parentheses
        self.assertEqual(
            sb_opt._minion_unlock_status("VOIDLING", 0, {"combat": {"slayers": {"enderman": {"level": 3}}}}),
            (False, "Need Enderman Slayer 4"),
        )
        self.assertEqual(
            sb_opt._minion_unlock_status("VOIDLING", 0, {"combat": {"slayers": {"enderman": {"level": 4}}}}),
            (True, "OK"),
        )
        self.assertEqual(
            sb_opt._minion_unlock_status("MYCELIUM", 0, {"collections": {}}),
            (False, "Need Mycelium I (Crimson Isle - 500 Mage Rep)"),
        )
        self.assertEqual(
            sb_opt._minion_unlock_status("RED_SAND", 0, {"collections": {}}),
            (False, "Need Red Sand I (Crimson Isle - 500 Barbarian Rep)"),
        )

    def test_owned_and_placed_minion_locator_and_compact_vs_flat_formatting(self):
        catalog = {
            "source": "neurepo",
            "forge": [],
            "minions": {
                "MUSHROOM_GENERATOR": {
                    1: {
                        "id": "MUSHROOM_GENERATOR_1",
                        "name": "Mushroom Minion I",
                        "tier": 1,
                        "inputs": [("RED_MUSHROOM", 80)],
                        "requires_prev": None,
                    },
                    2: {
                        "id": "MUSHROOM_GENERATOR_2",
                        "name": "Mushroom Minion II",
                        "tier": 2,
                        "inputs": [("RED_MUSHROOM", 160)],
                        "requires_prev": "MUSHROOM_GENERATOR_1",
                    },
                    3: {
                        "id": "MUSHROOM_GENERATOR_3",
                        "name": "Mushroom Minion III",
                        "tier": 3,
                        "inputs": [("RED_MUSHROOM", 320)],
                        "requires_prev": "MUSHROOM_GENERATOR_2",
                    },
                },
                "COAL_GENERATOR": {
                    3: {
                        "id": "COAL_GENERATOR_3",
                        "name": "Coal Minion III",
                        "tier": 3,
                        "inputs": [("COAL", 320)],
                        "requires_prev": "COAL_GENERATOR_2",
                    }
                },
                "REDSTONE_GENERATOR": {
                    12: {
                        "id": "REDSTONE_GENERATOR_12",
                        "name": "Redstone Minion XII",
                        "tier": 12,
                        "inputs": [("ENCHANTED_REDSTONE_BLOCK", 16)],
                        "requires_prev": "REDSTONE_GENERATOR_11",
                    }
                },
            },
        }
        prices = sb_prices.MarketPrices(
            bazaar={
                "RED_MUSHROOM": {"quick_status": {"buyPrice": 10.0, "sellPrice": 9.0}},
                "COAL": {"quick_status": {"buyPrice": 20.0, "sellPrice": 18.0}},
                "ENCHANTED_REDSTONE_BLOCK": {"quick_status": {"buyPrice": 50_000.0, "sellPrice": 48_000.0}},
            }
        )
        detail = {
            "meta": {"api_visibility": {"collections": True}},
            "minions": {
                "unique_crafted": 20,
                "next_slot_at": 25,
                "to_next_slot": 4,
                "by_type": {"COAL": 2, "REDSTONE": 11},
            },
            "collections": {
                "COAL": {"name": "Coal", "tier": 5, "amount": 5000},
                "REDSTONE": {"name": "Redstone Dust", "tier": 10, "amount": 100000},
                "MUSHROOM_COLLECTION": {"name": "Mushroom", "tier": 0, "amount": 0},
            },
            "gear": {
                "inventory": [],
                "ender_chest": [{"id": "COAL_GENERATOR_1", "name": "Coal Minion I", "count": 1}],
                "backpacks": {},
                "personal_vault": [],
                "sacks": {"COAL": 320},
            },
        }
        island_chests = [
            {"id": "COAL_GENERATOR_2", "name": "Coal Minion II", "count": 1, "pos": [10, 69, -5]},
        ]
        placed_minions = [
            {"name": "Redstone Minion 11", "pos": "3:68:9", "last_clicked": 0},
        ]

        res = sb_opt.compute_cheapest_minions(
            detail,
            catalog,
            prices,
            island_chests=island_chests,
            placed_minions=placed_minions,
        )
        chains = {c["minion_type"]: c for c in res["grouped_chains"]}
        self.assertEqual(chains["MUSHROOM"]["action"], "Craft")
        self.assertEqual(chains["MUSHROOM"]["from_tier"], 1)
        self.assertEqual(chains["MUSHROOM"]["to_tier"], 3)
        self.assertEqual(chains["MUSHROOM"]["steps_count"], 3)
        self.assertIsNone(chains["MUSHROOM"]["owned_location"])

        self.assertEqual(chains["COAL"]["action"], "Upgrade")
        self.assertEqual(chains["COAL"]["from_tier"], 2)
        self.assertEqual(chains["COAL"]["to_tier"], 3)
        self.assertEqual(chains["COAL"]["steps_count"], 1)
        self.assertEqual(chains["COAL"]["owned_location"], "Coal II @ Island Chest [10, 69, -5]")

        self.assertEqual(chains["REDSTONE"]["owned_location"], "Redstone XI @ Placed [3, 68, 9]")

        compact = sb_opt.format_cheapest_minions(res, flat=False)
        self.assertIn("Craft I -> III (+3)", compact)
        self.assertIn("Upgrade II -> III (+1)", compact)
        self.assertIn("Need Mushroom I (Mushroom Desert)", compact)
        self.assertIn("Coal II @ Island Chest [10, 69, -5]", compact)
        self.assertIn("Redstone XI @ Placed [3, 68, 9]", compact)

        flat = sb_opt.format_cheapest_minions(res, flat=True)
        self.assertIn("Need Buy", flat)
        self.assertIn("Unlock", flat)
        self.assertIn("Mushroom Minion I", flat)
        self.assertIn("Coal Minion III", flat)

        with tempfile.TemporaryDirectory() as tmp:
            detail_path = Path(tmp) / "detail.json"
            cfg_path = Path(tmp) / "cfg.json"
            detail_path.write_text(json.dumps(detail), encoding="utf-8")
            stdout_buf = io.StringIO()
            with mock.patch.object(sb_opt.sb_sync, "DETAIL_PATH", detail_path), \
                 mock.patch.object(sb_opt.sb_sync, "CONFIG_PATH", cfg_path), \
                 mock.patch.object(sb_opt.sb_prices, "load_market_prices", return_value=prices), \
                 mock.patch.object(sb_opt.sb_prices, "load_recipe_catalog", return_value=catalog), \
                 contextlib.redirect_stdout(stdout_buf):
                self.assertEqual(sb_opt.main(["cheapest-minions", "--flat"]), 0)
            self.assertIn("Ranked Minion Tiers", stdout_buf.getvalue())


class TestForgeProfit(unittest.TestCase):
    def test_quick_forge_reduction_exact_values(self):
        self.assertEqual(sb_opt.quick_forge_reduction(-2), 0.0)
        self.assertEqual(sb_opt.quick_forge_reduction(0), 0.0)
        self.assertAlmostEqual(sb_opt.quick_forge_reduction(1), 0.105)
        self.assertAlmostEqual(sb_opt.quick_forge_reduction(10), 0.15)
        self.assertAlmostEqual(sb_opt.quick_forge_reduction(19), 0.195)
        self.assertAlmostEqual(sb_opt.quick_forge_reduction(20), 0.30)
        self.assertAlmostEqual(sb_opt.quick_forge_reduction(25), 0.30)

    def test_forge_profit_nodes_taxes_slots_and_filters(self):
        catalog = {
            "source": "neurepo",
            "minions": {},
            "forge": [
                {
                    "output_id": "REFINED_DIAMOND",
                    "name": "Refined Diamond",
                    "count": 1,
                    "duration": 28800,  # 8 hours base -> 5.6 hours at QF 20 (-30%)
                    "inputs": [("ENCHANTED_DIAMOND_BLOCK", 2)],
                    "hotm_req": 2,
                },
                {
                    "output_id": "HIGH_HOTM_DRILL",
                    "name": "High HOTM Drill",
                    "count": 1,
                    "duration": 3600,  # 1 hour base -> 0.7 hours at QF 20
                    "inputs": [("ENCHANTED_DIAMOND_BLOCK", 1)],
                    "hotm_req": 7,
                },
                {
                    "output_id": "CHEAP_FUEL",
                    "name": "Cheap Fuel",
                    "count": 2,
                    "duration": 3600,  # 1 hour base
                    "inputs": [("COAL", 10)],
                    "hotm_req": None,
                },
                {
                    "output_id": "LOSS_ITEM",
                    "name": "Loss Item",
                    "count": 1,
                    "duration": 3600,
                    "inputs": [("ENCHANTED_DIAMOND_BLOCK", 10)],
                    "hotm_req": 2,
                },
                {
                    "output_id": "UNPRICED_FORGE",
                    "name": "Unpriced Forge",
                    "count": 1,
                    "duration": 3600,
                    "inputs": [("UNKNOWN_MAT", 1)],
                    "hotm_req": 2,
                },
            ],
        }
        prices = sb_prices.MarketPrices(
            bazaar={
                "ENCHANTED_DIAMOND_BLOCK": {
                    "quick_status": {"buyPrice": 200_000.0, "sellPrice": 180_000.0}
                },
                "REFINED_DIAMOND": {
                    "quick_status": {"buyPrice": 500_000.0, "sellPrice": 480_000.0}
                },
                "COAL": {"quick_status": {"buyPrice": 10.0, "sellPrice": 8.0}},
                "CHEAP_FUEL": {"quick_status": {"buyPrice": 5_000.0, "sellPrice": 4_500.0}},
                "LOSS_ITEM": {"quick_status": {"buyPrice": 100.0, "sellPrice": 90.0}},
            },
            ah_lbin={
                "HIGH_HOTM_DRILL": 2_000_000.0,  # >= 1M -> 2% AH tax => 1,960,000
            },
        )

        # HOTM 4 => 4 slots; Quick Forge Lv 10 via "forge_time" (-15% duration)
        detail_ft = {"hotm": {"tier": 4, "nodes": {"forge_time": 10}}}
        res = sb_opt.compute_forge_profit(detail_ft, catalog, prices)
        self.assertEqual(res["unlocked_slots"], 4)
        self.assertEqual(res["quick_forge_level"], 10)
        self.assertAlmostEqual(res["quick_forge_reduction"], 0.15)

        ids = [r["output_id"] for r in res["recipes"]]
        # HIGH_HOTM_DRILL (HOTM 7 > 4), LOSS_ITEM (negative profit), UNPRICED_FORGE excluded
        self.assertEqual(ids, ["REFINED_DIAMOND", "CHEAP_FUEL"])

        rd = res["recipes"][0]
        # input: 2 * 200,000 = 400,000; sell (offer + 1.25% BZ tax): 500,000 * 0.9875 = 493,750
        expected_net = 500_000.0 * 0.9875 - 400_000.0
        expected_hours = 8.0 * 0.85
        self.assertAlmostEqual(rd["input_cost"], 400_000.0)
        self.assertAlmostEqual(rd["sell_value"], 493_750.0)
        self.assertAlmostEqual(rd["net_profit"], expected_net)
        self.assertAlmostEqual(rd["adj_hours"], expected_hours)
        self.assertAlmostEqual(rd["profit_per_hour"], expected_net / expected_hours)
        self.assertAlmostEqual(rd["all_slots_profit_per_hour"], 4 * (expected_net / expected_hours))

        # Verify "quick_forge" fallback node name increases profit_per_hour further at lv 20
        detail_qf20 = {"hotm": {"tier": 4, "nodes": {"quick_forge": 20}}}
        res_qf20 = sb_opt.compute_forge_profit(detail_qf20, catalog, prices)
        rd_20 = next(r for r in res_qf20["recipes"] if r["output_id"] == "REFINED_DIAMOND")
        self.assertAlmostEqual(rd_20["adj_hours"], 8.0 * 0.70)
        self.assertGreater(rd_20["profit_per_hour"], rd["profit_per_hour"])

        # all_tiers=True includes HIGH_HOTM_DRILL (2M LBIN: 1% BIN creation fee + 1% claim tax)
        res_all = sb_opt.compute_forge_profit(
            detail_qf20, catalog, prices, all_tiers=True, buy_mode="order", sell_mode="instant"
        )
        drill = next(r for r in res_all["recipes"] if r["output_id"] == "HIGH_HOTM_DRILL")
        self.assertAlmostEqual(drill["input_cost"], 180_000.0)
        self.assertAlmostEqual(drill["sell_value"], 2_000_000.0 * 0.98)
        self.assertAlmostEqual(drill["net_profit"], 1_960_000.0 - 180_000.0)

        # min_profit & max_hours filters
        res_min = sb_opt.compute_forge_profit(detail_ft, catalog, prices, min_profit=20_000.0)
        self.assertEqual([r["output_id"] for r in res_min["recipes"]], ["REFINED_DIAMOND"])

        res_hrs = sb_opt.compute_forge_profit(detail_ft, catalog, prices, max_hours=2.0)
        self.assertEqual([r["output_id"] for r in res_hrs["recipes"]], ["CHEAP_FUEL"])

        rendered = sb_opt.format_forge_profit(res)
        self.assertIn("Refined Diamond", rendered)
        self.assertIn("4", rendered)

        # Empty catalog diagnostic & CLI check
        res_empty = sb_opt.compute_forge_profit(detail_ft, {"forge": [], "minions": {}}, prices)
        self.assertTrue(res_empty["catalog_empty"])
        self.assertIn("no forge recipes", sb_opt.format_forge_profit(res_empty).lower())

        with tempfile.TemporaryDirectory() as tmp:
            detail_path = Path(tmp) / "detail.json"
            cfg_path = Path(tmp) / "cfg.json"
            detail_path.write_text(json.dumps(detail_ft), encoding="utf-8")
            with mock.patch.object(sb_opt.sb_sync, "DETAIL_PATH", detail_path), \
                 mock.patch.object(sb_opt.sb_sync, "CONFIG_PATH", cfg_path), \
                 mock.patch.object(sb_opt.sb_prices, "load_market_prices", return_value=prices), \
                 mock.patch.object(sb_opt.sb_prices, "load_recipe_catalog", return_value=catalog), \
                 mock.patch.object(sb_volume, "fetch_volumes_batch", return_value={}), \
                 mock.patch("sys.stdout"):
                self.assertEqual(
                    sb_opt.main(
                        [
                            "forge-profit",
                            "--top",
                            "10",
                            "--buy-mode",
                            "order",
                            "--sell-mode",
                            "instant",
                            "--min-profit",
                            "1k",
                            "--max-hours",
                            "10",
                            "--all-tiers",
                        ]
                    ),
                    0,
                )

    def test_forge_profit_live_ah_liquidity_and_min_listings(self):
        catalog = {
            "source": "neurepo",
            "minions": {},
            "forge": [
                {
                    "output_id": "BZ_ITEM",
                    "name": "BZ Item",
                    "count": 1,
                    "duration": 3600,
                    "inputs": [("COAL", 10)],
                    "hotm_req": 2,
                },
                {
                    "output_id": "LIQUID_AH_ITEM",
                    "name": "Liquid AH Item",
                    "count": 1,
                    "duration": 3600,
                    "inputs": [("COAL", 10)],
                    "hotm_req": 2,
                },
                {
                    "output_id": "SINGLE_AH_ITEM",
                    "name": "Single AH Item",
                    "count": 1,
                    "duration": 3600,
                    "inputs": [("COAL", 10)],
                    "hotm_req": 2,
                },
                {
                    "output_id": "DEAD_AH_ITEM",
                    "name": "Dead AH Item",
                    "count": 1,
                    "duration": 3600,
                    "inputs": [("COAL", 10)],
                    "hotm_req": 2,
                },
            ],
        }
        prices = sb_prices.MarketPrices(
            bazaar={
                "COAL": {"quick_status": {"buyPrice": 10.0, "sellPrice": 8.0}},
                "BZ_ITEM": {"quick_status": {"buyPrice": 50_000.0, "sellPrice": 45_000.0}},
            },
            ah_live={
                "LIQUID_AH_ITEM": {"lowest": 100_000.0, "second_lowest": 110_000.0, "count": 5},
                "SINGLE_AH_ITEM": {"lowest": 500_000.0, "second_lowest": None, "count": 1},
            },
            ah_est={"DEAD_AH_ITEM": 999_999.0},
        )
        detail = {"hotm": {"tier": 4, "nodes": {}}}

        # Default min_listings=1 excludes 0-listing DEAD_AH_ITEM, keeps SINGLE_AH_ITEM flagged low_liquidity
        res1 = sb_opt.compute_forge_profit(detail, catalog, prices)
        ids1 = {r["output_id"]: r for r in res1["recipes"]}
        self.assertEqual(set(ids1.keys()), {"BZ_ITEM", "LIQUID_AH_ITEM", "SINGLE_AH_ITEM"})
        self.assertEqual(res1["excluded_no_ah_count"], 1)
        self.assertTrue(ids1["SINGLE_AH_ITEM"]["low_liquidity"])
        self.assertEqual(ids1["SINGLE_AH_ITEM"]["ah_count"], 1)
        self.assertFalse(ids1["LIQUID_AH_ITEM"]["low_liquidity"])
        self.assertEqual(ids1["LIQUID_AH_ITEM"]["ah_count"], 5)

        rendered1 = sb_opt.format_forge_profit(res1)
        self.assertIn("ah(1)!", rendered1)
        self.assertIn("ah(5)", rendered1)
        self.assertIn("bz", rendered1)
        self.assertIn("LOW-LIQ", rendered1)

        # min_listings=2 filters out single-listing AH item while keeping BZ and liquid AH
        res2 = sb_opt.compute_forge_profit(detail, catalog, prices, min_listings=2)
        self.assertEqual({r["output_id"] for r in res2["recipes"]}, {"BZ_ITEM", "LIQUID_AH_ITEM"})

        # Low-demand Bazaar Forge output displays 'bz!' and triggers legend
        bz_low_vol_map = {
            "BZ_ITEM": {
                "market": "bazaar",
                "source": "hypixel_bz",
                "sales_1d": 1.0,
                "sales_7d": 7.0,
                "buy_7d": 3.5,
                "sell_7d": 3.5,
                "bottleneck_7d": 3.5,
                "avg_per_day_7d": 1.0,
            }
        }
        res_bz_low = sb_opt.compute_forge_profit(
            detail, catalog, prices, volume_map=bz_low_vol_map, allow_volume_network=False
        )
        rendered_bz_low = sb_opt.format_forge_profit(res_bz_low)
        self.assertIn("bz!", rendered_bz_low)
        self.assertIn("Market ending with '!'", rendered_bz_low)
        self.assertIn("AH only", rendered_bz_low)

    def test_forge_profit_real_volume_oversupply_and_offline_fallback(self):
        catalog = {
            "source": "neurepo",
            "minions": {},
            "forge": [
                {
                    "output_id": "TRAP_DRILL",
                    "name": "Trap Drill",
                    "count": 1,
                    "duration": 3600,
                    "inputs": [("COAL", 10)],
                    "hotm_req": 2,
                },
            ],
        }
        prices = sb_prices.MarketPrices(
            bazaar={"COAL": {"quick_status": {"buyPrice": 10.0, "sellPrice": 8.0}}},
            ah_live={
                # ah_count=15 looked liquid under listing-only, but sells 0.5/day -> 30d supply!
                "TRAP_DRILL": {"lowest": 1_000_000.0, "second_lowest": 1_050_000.0, "count": 15},
            },
        )
        detail = {"hotm": {"tier": 4, "nodes": {}}}
        volume_map = {
            "TRAP_DRILL": {
                "market": "ah",
                "source": "coflnet_ah",
                "sales_1d": 0.5,
                "sales_7d": 3.5,
                "sales_30d": 15.0,
                "avg_per_day_7d": 0.5,
                "avg_per_day_30d": 0.5,
            }
        }
        with mock.patch("urllib.request.urlopen", side_effect=AssertionError("Network forbidden!")):
            res = sb_opt.compute_forge_profit(
                detail, catalog, prices, volume_map=volume_map, allow_volume_network=False
            )
        rec = res["recipes"][0]
        self.assertTrue(rec["low_liquidity"])
        self.assertTrue(rec["hard_to_sell"])
        self.assertEqual(rec["demand_tier"], "LOW")
        self.assertAlmostEqual(rec["days_of_supply"], 30.0, places=1)
        self.assertIn("volume", rec)

        rendered = sb_opt.format_forge_profit(res)
        self.assertIn("Sold(1d/7d/30d)", rendered)
        self.assertIn("[HARD-TO-SELL]", rendered)
        self.assertIn("ah(15)!", rendered)

        # Offline fallback when volume data is unavailable
        with mock.patch("urllib.request.urlopen", side_effect=AssertionError("Network forbidden!")):
            res_off = sb_opt.compute_forge_profit(detail, catalog, prices, allow_volume_network=False)
        rec_off = res_off["recipes"][0]
        self.assertEqual(rec_off["demand_tier"], "UNKNOWN")
        self.assertFalse(rec_off["low_liquidity"])
        self.assertIn("[NO-VOL-DATA]", sb_opt.format_forge_profit(res_off))

        # Ironman skips volume fetches cleanly
        with mock.patch.object(sb_volume, "fetch_volumes_batch", side_effect=AssertionError("Ironman must skip volume!")):
            res_iron = sb_opt.compute_forge_profit(detail, catalog, prices, ironman=True)
        self.assertTrue(res_iron["ironman"])


class TestLookupAh(unittest.TestCase):
    def test_sb_lookup_ah_live_count_low_liq_and_zero_supply(self):
        import argparse
        import sb_lookup

        prices = sb_prices.MarketPrices(
            ah_live={
                "LUSH_RING": {"lowest": 333_000.0, "second_lowest": 400_000.0, "count": 9},
                "SINGLE_ITEM": {"lowest": 250_000.0, "second_lowest": None, "count": 1},
                "INK_SACK:3": {"lowest": 50_000.0, "second_lowest": 55_000.0, "count": 12},
            },
            ah_est={
                "LUSH_RING": 350_000.0,
                "RUNEBLADE_TALISMAN": 124.0,
            },
        )

        fake_vols = {
            "LUSH_RING": {
                "market": "ah",
                "source": "coflnet_ah",
                "sales_1d": 100.0,
                "sales_7d": 700.0,
                "sales_30d": 3000.0,
                "demand_tier": "HIGH",
                "flags": [],
            },
            "SINGLE_ITEM": {
                "market": "ah",
                "source": "coflnet_ah",
                "sales_1d": 0.0,
                "sales_7d": 1.0,
                "sales_30d": 2.0,
                "demand_tier": "ILLIQUID",
                "flags": ["[ILLIQUID]"],
            },
            "INK_SACK:3": {
                "market": "ah",
                "source": "coflnet_ah",
                "sales_1d": 20.0,
                "sales_7d": 140.0,
                "sales_30d": 600.0,
                "demand_tier": "HIGH",
                "flags": [],
            },
            "RUNEBLADE_TALISMAN": {
                "market": "ah",
                "source": "unavailable",
                "sales_1d": None,
                "sales_7d": None,
                "sales_30d": None,
                "demand_tier": "UNKNOWN",
                "flags": ["[NO-VOL-DATA]"],
            },
        }

        def _fake_batch(items, **_kwargs):
            return {iid: fake_vols.get(iid, fake_vols["RUNEBLADE_TALISMAN"]) for iid, *_ in items}

        def _run_ah(query: list[str]) -> str:
            buf = io.StringIO()
            args = argparse.Namespace(query=query, refresh=False)
            with mock.patch.object(sb_prices, "load_market_prices", return_value=prices), \
                 mock.patch.object(sb_volume, "fetch_volumes_batch", side_effect=_fake_batch), \
                 contextlib.redirect_stdout(buf):
                sb_lookup.cmd_ah(args)
            return buf.getvalue()

        out_liq = _run_ah(["LUSH_RING"])
        self.assertIn("Hypixel Live AH API v2", out_liq)
        self.assertIn("LBIN=333.0k", out_liq)
        self.assertIn("2ndLBIN=400.0k", out_liq)
        self.assertIn("ActiveBINs=9", out_liq)
        self.assertIn("Sold(1d/7d/30d)=100/700/3k [HIGH]", out_liq)

        out_single = _run_ah(["SINGLE_ITEM"])
        self.assertIn("ActiveBINs=1", out_single)
        self.assertIn("Sold(1d/7d/30d)=0/1/2 [ILLIQUID]", out_single)

        out_colon = _run_ah(["INK_SACK:3"])
        self.assertIn("INK_SACK:3:", out_colon)
        self.assertIn("Sold(1d/7d/30d)=20/140/600 [HIGH]", out_colon)

        out_zero = _run_ah(["RUNEBLADE_TALISMAN"])
        self.assertIn("ActiveBINs=0 (NONE ON AH)", out_zero)
        self.assertIn("HistRef=124.0", out_zero)
        self.assertIn("Sold(1d/7d/30d)=N/A [NO-VOL-DATA]", out_zero)
        self.assertNotIn("LBIN=124", out_zero)

        # Cold-start live AH failure (no cache, ah_live empty, stale_sources=["ah"])
        # must NOT falsely claim Verified ActiveBINs=0 (NONE ON AH)
        cold_fail_prices = sb_prices.MarketPrices(
            ah_live={},
            ah_est={"LUSH_RING": 350_000.0},
            stale_sources=["ah"],
        )
        buf_fail = io.StringIO()
        args_fail = argparse.Namespace(query=["LUSH_RING"], refresh=False)
        with mock.patch.object(sb_prices, "load_market_prices", return_value=cold_fail_prices), \
             contextlib.redirect_stdout(buf_fail):
            sb_lookup.cmd_ah(args_fail)
        out_fail = buf_fail.getvalue()
        self.assertIn("UNAVAILABLE", out_fail)
        self.assertIn("HistRef=350.0k", out_fail)
        self.assertNotIn("ActiveBINs=0", out_fail)


class TestRiftChecklist(unittest.TestCase):
    def _sample_enigma_catalog(self) -> dict:
        return {
            "areas": {
                "Wyld Woods": [
                    {"name": "Tough Bark", "position": "-15:91:94"},
                    {"name": "Next to Enigma", "position": "-27:71:90"},
                    {"name": "Woods Flower Pot", "position": "-6:60:226"},
                ],
                "Black Lagoon": [
                    {"name": "Tel Kar", "position": "-115:69:61"},
                    {"name": "Lagoon Cave", "position": "43:91:56"},
                ],
            }
        }

    def test_read_skyblocker_enigma_souls_reversed_exact_case_and_corrupt(self):
        with tempfile.TemporaryDirectory() as tmp:
            inst = Path(tmp) / "mc"
            sb_file = inst / "config" / "skyblocker" / "found_enigma_souls.json"
            sb_file.parent.mkdir(parents=True, exist_ok=True)
            sb_file.write_text(
                json.dumps(
                    {
                        "ananaB": ["-6,60,226", " -27 , 71 , 90 "],
                        "Apple": ["1:2:3"],
                        "elgnam": ["4,5,6"],
                    }
                ),
                encoding="utf-8",
            )

            self.assertEqual(
                sb_opt.read_skyblocker_enigma_souls(inst, "Banana"),
                {"-6:60:226", "-27:71:90"},
            )
            self.assertEqual(
                sb_opt.read_skyblocker_enigma_souls(inst, "apple"),
                {"1:2:3"},
            )
            self.assertEqual(
                sb_opt.read_skyblocker_enigma_souls(inst, "MANGLE"),
                {"4:5:6"},
            )
            self.assertEqual(sb_opt.read_skyblocker_enigma_souls(None, "Banana"), set())
            self.assertEqual(
                sb_opt.read_skyblocker_enigma_souls(inst, "UnknownProfile"), set()
            )

            # Corrupt JSON degrades gracefully to empty set
            sb_file.write_text("{not valid json", encoding="utf-8")
            self.assertEqual(sb_opt.read_skyblocker_enigma_souls(inst, "Banana"), set())

    def test_compute_rift_checklist_merges_sources_filters_area_and_formats(self):
        catalog = self._sample_enigma_catalog()
        detail = {
            "rift": {
                "timecharms": 3,
                "enigma_souls": 2,
                "found_souls": ["RIFT_1", "WOODS_FLOWER_POT"],
                "bought_cloak": True,
                "motes": 12500,
                "lifetime_motes": 50000,
                "visits": 7,
                "montezuma_cats": 4,
                "montezuma_unlocked": False,
            }
        }
        # "-6:60:226" overlaps WOODS_FLOWER_POT (must NOT double-count);
        # "-27:71:90" matches Next to Enigma via Skyblocker only.
        skyblocker_coords = {"-6:60:226", "-27:71:90"}

        res = sb_opt.compute_rift_checklist(detail, catalog, skyblocker_coords)
        self.assertTrue(res["api_loaded"])
        self.assertEqual(res["total_souls"], 5)
        self.assertEqual(res["total_found"], 2)
        self.assertEqual(res["total_missing"], 3)
        self.assertEqual(res["unmatched_api_souls"], ["RIFT_1"])

        by_area = {a["area"]: a for a in res["areas"]}
        self.assertEqual(by_area["Wyld Woods"]["found_count"], 2)
        self.assertEqual(by_area["Wyld Woods"]["missing_count"], 1)
        self.assertEqual(
            [s["name"] for s in by_area["Wyld Woods"]["missing_souls"]],
            ["Tough Bark"],
        )
        self.assertEqual(by_area["Black Lagoon"]["found_count"], 0)
        self.assertEqual(by_area["Black Lagoon"]["missing_count"], 2)

        rendered = sb_opt.format_rift_checklist(res, show_found=False)
        self.assertIn("Timecharms: 3", rendered)
        self.assertIn("Montezuma", rendered)
        self.assertIn("4 cats", rendered)
        self.assertIn("Enigma Cloak", rendered)
        self.assertIn("Tough Bark", rendered)
        self.assertIn("-15:91:94", rendered)
        self.assertNotIn("Woods Flower Pot", rendered)
        self.assertIn("--show-found", rendered)

        rendered_all = sb_opt.format_rift_checklist(res, show_found=True)
        self.assertIn("Woods Flower Pot", rendered_all)
        self.assertIn("Next to Enigma", rendered_all)

        # Case-insensitive area substring filter
        res_lagoon = sb_opt.compute_rift_checklist(
            detail, catalog, skyblocker_coords, area="lagoon"
        )
        self.assertEqual([a["area"] for a in res_lagoon["areas"]], ["Black Lagoon"])
        self.assertEqual(res_lagoon["filtered_found"], 0)
        self.assertEqual(res_lagoon["filtered_missing"], 2)

    def test_compute_rift_checklist_without_api_detail_degrades_gracefully(self):
        catalog = self._sample_enigma_catalog()
        res = sb_opt.compute_rift_checklist(None, catalog, {"-27:71:90"})
        self.assertFalse(res["api_loaded"])
        self.assertEqual(res["total_found"], 1)
        self.assertEqual(res["total_missing"], 4)
        rendered = sb_opt.format_rift_checklist(res)
        self.assertIn("not loaded", rendered.lower())
        self.assertIn("Tough Bark", rendered)

    def test_compute_rift_checklist_with_rift_guide_and_secured_trophies(self):
        catalog = self._sample_enigma_catalog()
        detail = {
            "rift": {
                "timecharms": 2,
                "secured_trophies": [
                    {"type": "TIMECHARM_ALPHA", "timestamp": 1700000000, "visits": 2},
                    "TIMECHARM_BETA",
                    {"type": ""},
                ],
                "enigma_souls": 1,
                "found_souls": ["WOODS_FLOWER_POT"],
                "bought_cloak": False,
                "motes": 1000,
                "lifetime_motes": 5000,
                "visits": 3,
                "montezuma_cats": 1,
                "montezuma_unlocked": False,
            }
        }
        rift_guide = {
            "wyld_woods": [
                {
                    "id": "guide_woods_1",
                    "name": "Explore Canopy",
                    "description": "Find the first landmark.",
                    "wiki": "https://wiki.example/Wyld_Woods",
                },
                {
                    "id": "guide_woods_2",
                    "name": "Gather Berries",
                    "description": "Collect local quest items.",
                    "wiki": "",
                },
            ],
            "black_lagoon": [
                {
                    "id": "guide_lagoon_1",
                    "name": "Cross the Dock",
                    "description": "Reach the far shore.",
                    "wiki": "",
                },
                {
                    "id": "guide_lagoon_2",
                    "name": "Inspect the Cave",
                    "description": "Check the cavern entrance.",
                    "wiki": "",
                },
            ],
        }

        res = sb_opt.compute_rift_checklist(
            detail, catalog, set(), rift_guide=rift_guide
        )
        self.assertEqual(res["secured_trophies"], ["TIMECHARM_ALPHA", "TIMECHARM_BETA"])
        self.assertEqual(
            [z["zone"] for z in res["guide_zones"]],
            ["wyld_woods", "black_lagoon"],
        )
        self.assertEqual(
            [z["display_zone"] for z in res["guide_zones"]],
            ["Wyld Woods", "Black Lagoon"],
        )
        self.assertEqual(len(res["guide_zones"][0]["tasks"]), 2)

        unfiltered = sb_opt.format_rift_checklist(res)
        self.assertIn("Secured Timecharms: TIMECHARM_ALPHA, TIMECHARM_BETA", unfiltered)
        self.assertIn("Rift Guide Tasks", unfiltered)
        self.assertIn("Wyld Woods [wyld_woods]: 0/2 done", unfiltered)
        self.assertIn("Black Lagoon [black_lagoon]: 0/2 done", unfiltered)
        self.assertNotIn("[guide_lagoon_1]", unfiltered)
        self.assertNotIn("[guide_woods_1]", unfiltered)

        for area_query in ("Black Lagoon", "black_lagoon", "lagoon"):
            filtered_res = sb_opt.compute_rift_checklist(
                detail, catalog, set(), area=area_query, rift_guide=rift_guide
            )
            self.assertEqual(
                [a["area"] for a in filtered_res["areas"]],
                ["Black Lagoon"],
                msg=f"area={area_query!r} should match Black Lagoon in enigma catalog",
            )
            self.assertEqual(
                [z["zone"] for z in filtered_res["guide_zones"]],
                ["black_lagoon"],
                msg=f"area={area_query!r} should match black_lagoon in rift_guide",
            )
            filtered_text = sb_opt.format_rift_checklist(filtered_res)
            self.assertIn("Rift Guide Tasks", filtered_text)
            self.assertIn("[guide_lagoon_1] Cross the Dock", filtered_text)
            self.assertIn("[guide_lagoon_2] Inspect the Cave", filtered_text)
            self.assertNotIn("[guide_woods_1]", filtered_text)

    def test_compute_rift_checklist_backward_compat_without_guide_or_secured_trophies(self):
        catalog = self._sample_enigma_catalog()
        legacy_detail = {
            "rift": {
                "timecharms": 1,
                "enigma_souls": 1,
                "found_souls": ["WOODS_FLOWER_POT"],
                "bought_cloak": False,
                "motes": 500,
                "lifetime_motes": 1000,
                "visits": 1,
                "montezuma_cats": 0,
                "montezuma_unlocked": False,
            }
        }
        res = sb_opt.compute_rift_checklist(legacy_detail, catalog, set())
        self.assertEqual(res["secured_trophies"], [])
        self.assertEqual(res["guide_zones"], [])
        rendered = sb_opt.format_rift_checklist(res)
        self.assertNotIn("Secured Timecharms", rendered)
        self.assertNotIn("Rift Guide Tasks", rendered)

        res_none = sb_opt.compute_rift_checklist(None, catalog, set(), rift_guide=None)
        self.assertEqual(res_none["secured_trophies"], [])
        self.assertEqual(res_none["guide_zones"], [])

    def test_format_rift_checklist_emits_copy_ready_skyhanni_nav_for_filtered_area(self):
        catalog = {
            "areas": {
                "Black Lagoon": [
                    {"name": "Lagoon Cave", "position": "43:91:56"},
                    {"name": "Mushroom Guy", "position": "-168:81:12"},
                ],
                "Wyld Woods": [
                    {"name": "Tough Bark", "position": "-15:91:94"},
                ],
            }
        }
        # Multi-coord missing souls in filtered area -> /shnavclipboard optimized block with pure x:y:z lines
        res_multi = sb_opt.compute_rift_checklist(None, catalog, set(), area="Black Lagoon")
        txt_multi = sb_opt.format_rift_checklist(res_multi)
        self.assertIn("SkyHanni /shnavclipboard optimized", txt_multi)
        self.assertIn("\n43:91:56\n-168:81:12", txt_multi)

        # Single missing soul in filtered area -> 1-line /shnav coords x y z command
        res_single = sb_opt.compute_rift_checklist(None, catalog, set(), area="Wyld Woods")
        txt_single = sb_opt.format_rift_checklist(res_single)
        self.assertIn("/shnav coords -15 91 94", txt_single)
        self.assertNotIn("SkyHanni /shnavclipboard", txt_single)

    def test_compute_and_format_rift_checklist_with_guides_accessories_and_overrides(self):
        catalog = self._sample_enigma_catalog()
        detail = {
            "rift": {
                "timecharms": 1,
                "enigma_souls": 2,
                "found_souls": ["RIFT_1", "WOODS_FLOWER_POT"],
                "bought_cloak": True,
                "motes": 2000,
                "lifetime_motes": 10000,
                "visits": 4,
                "montezuma_cats": 0,
                "montezuma_unlocked": False,
                "found_cats": [],
                "zone_progress": {
                    "wyld_woods": {"bughunter_step": 3},
                },
            }
        }
        rift_guide = {
            "wyld_woods": [
                {"id": "rift_talk_to_enigma", "name": "Talk to Enigma", "description": "", "wiki": ""},
                {"id": "rift_bughunter", "name": "Bughunter", "description": "", "wiki": ""},
                {"id": "rift_dead_cat_1", "name": "Cat 1", "description": "", "wiki": ""},
                {"id": "rift_reed", "name": "Talk to Reed", "description": "", "wiki": ""},
                {"id": None, "name": "Enigma Souls", "description": "", "wiki": ""},
            ],
            "black_lagoon": [
                {"id": "rift_accessory_1", "name": "Crux I", "description": "", "wiki": ""},
                {"id": "rift_accessory_2", "name": "Crux II", "description": "", "wiki": ""},
                {"id": "rift_accessory_3", "name": "Crux III", "description": "", "wiki": ""},
            ],
        }
        soul_guides = {
            "tough_bark": {
                "name": "Tough Bark",
                "position": "-15:91:94",
                "location": "Wyld Woods",
                "guide": "Break the bark near the big tree.",
            },
            "tel_kar": {
                "name": "Tel Kar",
                "position": "-115:69:61",
                "location": "Black Lagoon",
                "guide": "Speak with Tel Kar near the hut.",
            },
        }
        rift_accessories = [
            {"id": "CRUX_TALISMAN_2", "name": "Crux Talisman", "count": 1, "source": "skyblocker_bag"}
        ]
        overrides = {
            ("guide", "rift_reed"): {"status": "done", "updated_utc": "2026-12-28T00:00:00Z"},
            ("soul", "next_to_enigma"): {"status": "done", "updated_utc": "2026-12-28T00:00:00Z"},
            ("soul", "woods_flower_pot"): {"status": "done", "updated_utc": "2026-12-28T00:00:00Z"},
        }

        res = sb_opt.compute_rift_checklist(
            detail,
            catalog,
            {"-6:60:226"},
            rift_guide=rift_guide,
            soul_guides=soul_guides,
            rift_accessories=rift_accessories,
            overrides=overrides,
        )
        self.assertEqual(res["total_found"], 2)
        self.assertEqual(res["unresolved_api_souls"], 0)
        by_area = {a["area"]: a for a in res["areas"]}
        souls_by_name = {s["name"]: s for s in by_area["Wyld Woods"]["souls"]}
        self.assertEqual(souls_by_name["Next to Enigma"]["sources"], ["manual"])
        # API + Skyblocker stay authoritative over manual override
        self.assertEqual(souls_by_name["Woods Flower Pot"]["sources"], ["api", "skyblocker"])
        self.assertEqual(souls_by_name["Tough Bark"]["guide"], "Break the bark near the big tree.")

        unfiltered_no_guides = sb_opt.format_rift_checklist(res, show_found=False, show_guides=False)
        self.assertNotIn("Unmapped API soul IDs", unfiltered_no_guides)
        self.assertNotIn("Unresolved API souls", unfiltered_no_guides)
        self.assertNotIn("Break the bark near the big tree.", unfiltered_no_guides)
        self.assertIn("Wyld Woods [wyld_woods]: 2/5 done", unfiltered_no_guides)
        self.assertIn("Black Lagoon [black_lagoon]: 2/3 done", unfiltered_no_guides)

        unfiltered_guides = sb_opt.format_rift_checklist(res, show_found=False, show_guides=True)
        self.assertIn("Tough Bark @ -15:91:94 — Break the bark near the big tree.", unfiltered_guides)

        res_wyld = sb_opt.compute_rift_checklist(
            detail,
            catalog,
            {"-6:60:226"},
            area="Wyld Woods",
            rift_guide=rift_guide,
            soul_guides=soul_guides,
            rift_accessories=rift_accessories,
            overrides=overrides,
        )
        txt_wyld = sb_opt.format_rift_checklist(res_wyld)
        self.assertIn("Tough Bark @ -15:91:94 — Break the bark near the big tree.", txt_wyld)
        self.assertIn("[x] [rift_talk_to_enigma] Talk to Enigma", txt_wyld)
        self.assertIn("[~] [rift_bughunter] Bughunter (step 3/6)", txt_wyld)
        self.assertIn("[ ] [rift_dead_cat_1] Cat 1", txt_wyld)
        self.assertIn("[x] [rift_reed] Talk to Reed (manual)", txt_wyld)
        self.assertIn("[~] [rift_enigma_souls_wyld_woods] Enigma Souls (2/3 souls)", txt_wyld)

        res_lagoon = sb_opt.compute_rift_checklist(
            detail,
            catalog,
            {"-6:60:226"},
            area="Black Lagoon",
            rift_guide=rift_guide,
            soul_guides=soul_guides,
            rift_accessories=rift_accessories,
            overrides=overrides,
        )
        txt_lagoon = sb_opt.format_rift_checklist(res_lagoon)
        self.assertIn("[x] [rift_accessory_1] Crux I", txt_lagoon)
        self.assertIn("[x] [rift_accessory_2] Crux II", txt_lagoon)
        self.assertIn("[?] [rift_accessory_3] Crux III", txt_lagoon)

        # When API soul count > total_found, emit clean Unresolved API souls line
        detail_unresolved = {
            "rift": {
                "timecharms": 1,
                "enigma_souls": 3,
                "found_souls": ["RIFT_1", "WOODS_FLOWER_POT"],
            }
        }
        res_unres = sb_opt.compute_rift_checklist(
            detail_unresolved,
            catalog,
            set(),
            overrides=overrides,
        )
        self.assertEqual(res_unres["unresolved_api_souls"], 1)
        txt_unres = sb_opt.format_rift_checklist(res_unres)
        self.assertIn("Unresolved API souls: 1", txt_unres)
        self.assertNotIn("Unmapped API soul IDs", txt_unres)

    def test_compute_rift_checklist_resolves_duplicate_fleespook_guides_by_coord(self):
        catalog = {
            "areas": {
                "Wyld Woods": [{"name": "Fleespook", "position": "-27:89:136"}],
                "Mountaintop": [{"name": "Fleespook", "position": "22:208:-5"}],
            }
        }
        wiki_html = (
            "<h2>Locations</h2><table>"
            "<tr><th>Name</th><th>X</th><th>Y</th><th>Z</th><th>Location</th><th>Description</th></tr>"
            "<tr><td>Fleespook</td><td>-26.5</td><td>89</td><td>136.5</td><td>Wyld Woods</td>"
            "<td>Found inside the Wyld Woods hollow.</td></tr>"
            "<tr><td>Fleespook</td><td>22.5</td><td>208</td><td>-4.5</td><td>Mountaintop</td>"
            "<td>Found at the end of the Time-Torn Isles.</td></tr>"
            "</table>"
        )
        soul_guides = sb_rift_state.parse_enigma_souls_wiki_table(wiki_html)
        res = sb_opt.compute_rift_checklist(None, catalog, set(), soul_guides=soul_guides)
        by_area = {a["area"]: a for a in res["areas"]}
        self.assertEqual(
            by_area["Wyld Woods"]["missing_souls"][0]["guide"],
            "Found inside the Wyld Woods hollow.",
        )
        self.assertEqual(
            by_area["Mountaintop"]["missing_souls"][0]["guide"],
            "Found at the end of the Time-Torn Isles.",
        )


class TestOptCli(unittest.TestCase):
    def test_rift_checklist_cli_end_to_end_with_and_without_detail(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            inst = root / "mc_instance"
            cache_dir = root / "cache"
            cfg_path = root / "config.json"
            detail_path = root / "profile_detail.json"

            sh_enigma = inst / "skyhanni" / "shrepo" / "constants" / "EnigmaSouls.json"
            sh_enigma.parent.mkdir(parents=True, exist_ok=True)
            sh_enigma.write_text(
                json.dumps(
                    {
                        "areas": {
                            "Wyld Woods": [
                                {"name": "Tough Bark", "position": "-15:91:94"},
                                {"name": "Next to Enigma", "position": "-27:71:90"},
                                {"name": "Woods Flower Pot", "position": "-6:60:226"},
                            ],
                            "Black Lagoon": [
                                {"name": "Tel Kar", "position": "-115:69:61"},
                            ],
                        }
                    }
                ),
                encoding="utf-8",
            )

            sb_souls = inst / "config" / "skyblocker" / "found_enigma_souls.json"
            sb_souls.parent.mkdir(parents=True, exist_ok=True)
            sb_souls.write_text(
                json.dumps({"ananaB": ["-27,71,90"]}),
                encoding="utf-8",
            )

            cfg_path.write_text(
                json.dumps(
                    {
                        "ign": "TestPlayer",
                        "uuid": "00000000000040008000000000000001",
                        "profile_name": "Banana",
                        "mc_instance_dir": str(inst),
                    }
                ),
                encoding="utf-8",
            )
            detail_path.write_text(
                json.dumps(
                    {
                        "meta": {
                            "uuid": "00000000000040008000000000000001",
                            "profile_name": "Banana",
                        },
                        "rift": {
                            "timecharms": 3,
                            "enigma_souls": 2,
                            "found_souls": ["RIFT_1", "WOODS_FLOWER_POT"],
                            "bought_cloak": True,
                            "motes": 12000,
                            "lifetime_motes": 45000,
                            "visits": 6,
                            "montezuma_cats": 4,
                            "montezuma_unlocked": False,
                        },
                    }
                ),
                encoding="utf-8",
            )

            with mock.patch.object(sb_opt.sb_sync, "DETAIL_PATH", detail_path), \
                 mock.patch.object(sb_opt.sb_sync, "CONFIG_PATH", cfg_path), \
                 mock.patch.object(sb_opt.sb_prices, "CACHE_DIR", cache_dir), \
                 mock.patch.object(sb_opt, "DB_PATH", root / "ledger.db"), \
                 mock.patch.object(sb_lookup, "WIKI_CACHE_DIR", cache_dir / "wiki"), \
                 mock.patch("urllib.request.urlopen", side_effect=AssertionError("network call not allowed")):
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    rc = sb_opt.main(["rift-checklist"])
                self.assertEqual(rc, 0)
                out = buf.getvalue()
                self.assertIn("2/4", out)
                self.assertIn("Tough Bark", out)
                self.assertIn("Tel Kar", out)
                self.assertIn("Timecharms: 3", out)

                buf_area = io.StringIO()
                with contextlib.redirect_stdout(buf_area):
                    rc_area = sb_opt.main(["rift-checklist", "--area", "wyld", "--show-found"])
                self.assertEqual(rc_area, 0)
                out_area = buf_area.getvalue()
                self.assertIn("Woods Flower Pot", out_area)
                self.assertIn("Next to Enigma", out_area)
                self.assertNotIn("Black Lagoon", out_area)

                # Degrades gracefully when profile_detail.json is missing
                detail_path.unlink()
                buf_noapi = io.StringIO()
                with contextlib.redirect_stdout(buf_noapi):
                    rc_noapi = sb_opt.main(["rift-checklist"])
                self.assertEqual(rc_noapi, 0)
                out_noapi = buf_noapi.getvalue()
                self.assertIn("not loaded", out_noapi.lower())
                self.assertIn("1/4", out_noapi)
                self.assertIn("Tough Bark", out_noapi)

    def test_rift_checklist_cli_loads_rift_guide_and_secured_trophies(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            inst = root / "mc_instance"
            cache_dir = root / "cache"
            cfg_path = root / "config.json"
            detail_path = root / "profile_detail.json"

            sh_enigma = inst / "skyhanni" / "shrepo" / "constants" / "EnigmaSouls.json"
            sh_enigma.parent.mkdir(parents=True, exist_ok=True)
            sh_enigma.write_text(
                json.dumps(
                    {
                        "areas": {
                            "Wyld Woods": [
                                {"name": "Tough Bark", "position": "-15:91:94"},
                            ],
                            "Black Lagoon": [
                                {"name": "Tel Kar", "position": "-115:69:61"},
                            ],
                        }
                    }
                ),
                encoding="utf-8",
            )

            neu_guide = inst / "skyhanni" / "neurepo" / "constants" / "rift_guide.json"
            neu_guide.parent.mkdir(parents=True, exist_ok=True)
            neu_guide.write_text(
                json.dumps(
                    {
                        "wyld_woods": [
                            {"id": "w_task_1", "name": "Woods Task One", "description": "", "wiki": ""},
                        ],
                        "black_lagoon": [
                            {"id": "b_task_1", "name": "Lagoon Task One", "description": "", "wiki": ""},
                            {"id": "b_task_2", "name": "Lagoon Task Two", "description": "", "wiki": ""},
                        ],
                    }
                ),
                encoding="utf-8",
            )

            cfg_path.write_text(
                json.dumps(
                    {
                        "ign": "TestPlayer",
                        "uuid": "00000000000040008000000000000001",
                        "profile_name": "Banana",
                        "mc_instance_dir": str(inst),
                    }
                ),
                encoding="utf-8",
            )
            detail_path.write_text(
                json.dumps(
                    {
                        "meta": {
                            "uuid": "00000000000040008000000000000001",
                            "profile_name": "Banana",
                        },
                        "rift": {
                            "timecharms": 1,
                            "secured_trophies": [
                                {"type": "TIMECHARM_ALPHA", "timestamp": 1700000000, "visits": 2}
                            ],
                            "enigma_souls": 0,
                            "found_souls": [],
                            "bought_cloak": False,
                            "motes": 100,
                            "lifetime_motes": 200,
                            "visits": 2,
                            "montezuma_cats": 0,
                            "montezuma_unlocked": False,
                        },
                    }
                ),
                encoding="utf-8",
            )

            with mock.patch.object(sb_opt.sb_sync, "DETAIL_PATH", detail_path), \
                 mock.patch.object(sb_opt.sb_sync, "CONFIG_PATH", cfg_path), \
                 mock.patch.object(sb_opt.sb_prices, "CACHE_DIR", cache_dir), \
                 mock.patch.object(sb_opt, "DB_PATH", root / "ledger.db"), \
                 mock.patch.object(sb_lookup, "WIKI_CACHE_DIR", cache_dir / "wiki"), \
                 mock.patch("urllib.request.urlopen", side_effect=AssertionError("network call not allowed")):
                buf_area = io.StringIO()
                with contextlib.redirect_stdout(buf_area):
                    rc_area = sb_opt.main(["rift-checklist", "--area", "Black Lagoon"])
                self.assertEqual(rc_area, 0)
                out_area = buf_area.getvalue()
                self.assertIn("Secured Timecharms: TIMECHARM_ALPHA", out_area)
                self.assertIn("Rift Guide Tasks", out_area)
                self.assertIn("[b_task_1] Lagoon Task One", out_area)
                self.assertIn("[b_task_2] Lagoon Task Two", out_area)
                self.assertNotIn("[w_task_1]", out_area)
                self.assertIn("Tel Kar", out_area)
                self.assertNotIn("Tough Bark", out_area)

                buf_all = io.StringIO()
                with contextlib.redirect_stdout(buf_all):
                    rc_all = sb_opt.main(["rift-checklist"])
                self.assertEqual(rc_all, 0)
                out_all = buf_all.getvalue()
                self.assertIn("Rift Guide Tasks", out_all)
                self.assertIn("Wyld Woods [wyld_woods]: 0/1 done", out_all)
                self.assertIn("Black Lagoon [black_lagoon]: 0/2 done", out_all)
                self.assertNotIn("[b_task_1]", out_all)

                # Degrades gracefully to {} when rift_guide.json is absent/unavailable
                neu_guide.unlink()
                buf_noguide = io.StringIO()
                with contextlib.redirect_stdout(buf_noguide):
                    rc_noguide = sb_opt.main(["rift-checklist"])
                self.assertEqual(rc_noguide, 0)
                out_noguide = buf_noguide.getvalue()
                self.assertIn("Secured Timecharms: TIMECHARM_ALPHA", out_noguide)
                self.assertNotIn("Rift Guide Tasks", out_noguide)
                self.assertIn("Tel Kar", out_noguide)

    def test_rift_mark_and_rift_checklist_guides_cli_end_to_end(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            inst = root / "mc_instance"
            cache_dir = root / "cache"
            wiki_dir = cache_dir / "wiki"
            wiki_dir.mkdir(parents=True, exist_ok=True)
            cfg_path = root / "config.json"
            detail_path = root / "profile_detail.json"
            db_path = root / "ledger.db"

            uuid_dashless = "00000000000040008000000000000001"
            profile_id = "11111111-2222-4333-8444-555555555555"

            sh_enigma = inst / "skyhanni" / "shrepo" / "constants" / "EnigmaSouls.json"
            sh_enigma.parent.mkdir(parents=True, exist_ok=True)
            sh_enigma.write_text(
                json.dumps(
                    {
                        "areas": {
                            "Wyld Woods": [
                                {"name": "Tough Bark", "position": "-15:91:94"},
                            ],
                            "Black Lagoon": [
                                {"name": "Tel Kar", "position": "-115:69:61"},
                            ],
                        }
                    }
                ),
                encoding="utf-8",
            )

            neu_guide = inst / "skyhanni" / "neurepo" / "constants" / "rift_guide.json"
            neu_guide.parent.mkdir(parents=True, exist_ok=True)
            neu_guide.write_text(
                json.dumps(
                    {
                        "wyld_woods": [
                            {"id": "rift_reed", "name": "Talk to Reed", "description": "", "wiki": ""},
                        ],
                        "black_lagoon": [
                            {"id": "rift_accessory_1", "name": "Crux Talisman I", "description": "", "wiki": ""},
                        ],
                    }
                ),
                encoding="utf-8",
            )

            acc_path = inst / "config" / "skyblocker" / "collected_accessories.json"
            acc_path.parent.mkdir(parents=True, exist_ok=True)
            acc_path.write_text(
                json.dumps({uuid_dashless: {profile_id: [["CRUX_TALISMAN_1"], None]}}),
                encoding="utf-8",
            )
            (cache_dir / "hypixel_items.json").write_text(
                json.dumps(
                    {
                        "fetched_at": time.time(),
                        "items": [
                            {
                                "id": "CRUX_TALISMAN_1",
                                "name": "Crux Talisman",
                                "origin": "RIFT",
                                "category": "ACCESSORY",
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )

            wiki_html = (
                "<h2><span class='mw-headline' id='Locations'>Locations</span></h2>"
                "<table><tr><th>Name</th><th>X</th><th>Y</th><th>Z</th><th>Location</th><th>Description</th></tr>"
                "<tr><td>Tough Bark</td><td>-15</td><td>91</td><td>94</td><td>Wyld Woods</td><td>Break the bark.</td></tr>"
                "<tr><td>Tel Kar</td><td>-115</td><td>69</td><td>61</td><td>Black Lagoon</td><td>Talk to Tel Kar.</td></tr>"
                "</table>"
            )
            wiki_page_path = sb_lookup._wiki_cache_path(wiki_dir, "Enigma Souls")
            wiki_page_path.write_text(
                json.dumps(
                    {
                        "resolved_title": "Enigma Souls",
                        "page_url": "https://hypixelskyblock.minecraft.wiki/w/Enigma_Souls",
                        "sections_meta": [],
                        "fetched_at": time.time(),
                        "html": wiki_html,
                    }
                ),
                encoding="utf-8",
            )
            (wiki_dir / "index.json").write_text(
                json.dumps({"enigma souls": "Enigma Souls"}), encoding="utf-8"
            )

            cfg_path.write_text(
                json.dumps(
                    {
                        "ign": "TestPlayer",
                        "uuid": uuid_dashless,
                        "profile_id": profile_id,
                        "profile_name": "Banana",
                        "mc_instance_dir": str(inst),
                    }
                ),
                encoding="utf-8",
            )
            detail_path.write_text(
                json.dumps(
                    {
                        "meta": {
                            "uuid": uuid_dashless,
                            "profile_id": profile_id,
                            "profile_name": "Banana",
                        },
                        "rift": {
                            "timecharms": 1,
                            "enigma_souls": 0,
                            "found_souls": [],
                            "bought_cloak": False,
                            "motes": 100,
                            "lifetime_motes": 200,
                            "visits": 1,
                            "montezuma_cats": 0,
                            "montezuma_unlocked": False,
                        },
                    }
                ),
                encoding="utf-8",
            )

            with mock.patch.object(sb_opt.sb_sync, "DETAIL_PATH", detail_path), \
                 mock.patch.object(sb_opt.sb_sync, "CONFIG_PATH", cfg_path), \
                 mock.patch.object(sb_opt.sb_prices, "CACHE_DIR", cache_dir), \
                 mock.patch.object(sb_opt, "DB_PATH", db_path), \
                 mock.patch.object(sb_lookup, "WIKI_CACHE_DIR", wiki_dir), \
                 mock.patch("urllib.request.urlopen", side_effect=AssertionError("network call not allowed")):
                buf1 = io.StringIO()
                with contextlib.redirect_stdout(buf1):
                    rc1 = sb_opt.main(["rift-mark", "done", "rift_reed"])
                self.assertEqual(rc1, 0)

                buf2 = io.StringIO()
                with contextlib.redirect_stdout(buf2):
                    rc2 = sb_opt.main(["rift-mark", "done", "Tough Bark", "--kind", "soul"])
                self.assertEqual(rc2, 0)

                buf_lagoon = io.StringIO()
                with contextlib.redirect_stdout(buf_lagoon):
                    rc_lag = sb_opt.main(["rift-checklist", "--area", "Black Lagoon", "--guides"])
                self.assertEqual(rc_lag, 0)
                out_lag = buf_lagoon.getvalue()
                self.assertIn("Tel Kar @ -115:69:61 — Talk to Tel Kar.", out_lag)
                self.assertIn("[x] [rift_accessory_1] Crux Talisman I", out_lag)

                # Multi-word auto-detection without --kind and numeric coord auto-detection
                buf_auto = io.StringIO()
                with contextlib.redirect_stdout(buf_auto):
                    rc_auto = sb_opt.main(["rift-mark", "done", "Tel", "Kar"])
                self.assertEqual(rc_auto, 0)
                buf_coord = io.StringIO()
                with contextlib.redirect_stdout(buf_coord):
                    rc_coord = sb_opt.main(["rift-mark", "done", "-115:69:61"])
                self.assertEqual(rc_coord, 0)

                buf_wyld = io.StringIO()
                with contextlib.redirect_stdout(buf_wyld):
                    rc_wyld = sb_opt.main(["rift-checklist", "--area", "Wyld Woods", "--show-found"])
                self.assertEqual(rc_wyld, 0)
                out_wyld = buf_wyld.getvalue()
                self.assertIn("[x] Tough Bark @ -15:91:94 (manual)", out_wyld)
                self.assertIn("[x] [rift_reed] Talk to Reed (manual)", out_wyld)

                buf3 = io.StringIO()
                with contextlib.redirect_stdout(buf3):
                    rc3 = sb_opt.main(["rift-mark", "clear", "rift_reed"])
                self.assertEqual(rc3, 0)

                conn = sb_ledger.init_db(db_path)
                try:
                    ov = sb_ledger.get_rift_overrides(conn, "Banana")
                finally:
                    conn.close()
                self.assertNotIn(("guide", "rift_reed"), ov)
                self.assertIn(("soul", "tough_bark"), ov)
                self.assertIn(("soul", "tel_kar"), ov)
                self.assertIn(("soul", "-115:69:61"), ov)

    def test_rift_mark_rejects_ambiguous_fleespook_name_and_accepts_exact_coord(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            inst = root / "mc_instance"
            cache_dir = root / "cache"
            cfg_path = root / "config.json"
            detail_path = root / "profile_detail.json"
            db_path = root / "ledger.db"

            sh_enigma = inst / "skyhanni" / "shrepo" / "constants" / "EnigmaSouls.json"
            sh_enigma.parent.mkdir(parents=True, exist_ok=True)
            sh_enigma.write_text(
                json.dumps(
                    {
                        "areas": {
                            "Wyld Woods": [
                                {"name": "Fleespook", "position": "-27:89:136"},
                            ],
                            "Mountaintop": [
                                {"name": "Fleespook", "position": "22:208:-5"},
                            ],
                        }
                    }
                ),
                encoding="utf-8",
            )
            cfg_path.write_text(
                json.dumps(
                    {
                        "ign": "TestPlayer",
                        "uuid": "00000000000040008000000000000001",
                        "profile_name": "Banana",
                        "mc_instance_dir": str(inst),
                    }
                ),
                encoding="utf-8",
            )
            detail_path.write_text(
                json.dumps({"meta": {"profile_name": "Banana"}, "rift": {}}),
                encoding="utf-8",
            )

            with mock.patch.object(sb_opt.sb_sync, "DETAIL_PATH", detail_path), \
                 mock.patch.object(sb_opt.sb_sync, "CONFIG_PATH", cfg_path), \
                 mock.patch.object(sb_opt.sb_prices, "CACHE_DIR", cache_dir), \
                 mock.patch.object(sb_opt, "DB_PATH", db_path), \
                 mock.patch.object(sb_lookup, "WIKI_CACHE_DIR", cache_dir / "wiki"), \
                 mock.patch("urllib.request.urlopen", side_effect=AssertionError("network call not allowed")):
                err = io.StringIO()
                with contextlib.redirect_stderr(err):
                    rc_ambig = sb_opt.main(["rift-mark", "done", "Fleespook"])
                self.assertEqual(rc_ambig, 1)
                err_txt = err.getvalue()
                self.assertIn("-27:89:136", err_txt)
                self.assertIn("22:208:-5", err_txt)
                self.assertIn("Wyld Woods", err_txt)
                self.assertIn("Mountaintop", err_txt)

                conn = sb_ledger.init_db(db_path)
                try:
                    ov_after_err = sb_ledger.get_rift_overrides(conn, "Banana")
                finally:
                    conn.close()
                self.assertNotIn(("soul", "fleespook"), ov_after_err)

                buf_ok = io.StringIO()
                with contextlib.redirect_stdout(buf_ok):
                    rc_ok = sb_opt.main(["rift-mark", "done", "-27:89:136"])
                self.assertEqual(rc_ok, 0)

                buf_chk = io.StringIO()
                with contextlib.redirect_stdout(buf_chk):
                    rc_chk = sb_opt.main(["rift-checklist", "--show-found"])
                self.assertEqual(rc_chk, 0)
                chk_out = buf_chk.getvalue()
                self.assertIn("[x] Fleespook @ -27:89:136 (manual)", chk_out)
                self.assertIn("[ ] Fleespook @ 22:208:-5", chk_out)

    def test_api_dependent_subcommands_fail_cleanly_when_detail_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            missing_detail = root / "missing_detail.json"
            missing_cfg = root / "missing_cfg.json"
            with mock.patch.object(sb_opt.sb_sync, "DETAIL_PATH", missing_detail), \
                 mock.patch.object(sb_opt.sb_sync, "CONFIG_PATH", missing_cfg):
                for cmd in (
                    ["missing-mp"],
                    ["donatable-museum"],
                    ["cheapest-minions"],
                    ["forge-profit"],
                ):
                    err = io.StringIO()
                    with contextlib.redirect_stderr(err):
                        rc = sb_opt.main(cmd)
                    self.assertEqual(rc, 1, msg=f"{cmd} should return 1 when detail missing")
                    self.assertIn("sb_sync.py", err.getvalue())

    def test_donatable_museum_cli_loads_skyocean_chests_with_canonical_meta(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            inst = root / "mc_instance"
            cfg_path = root / "config.json"
            detail_path = root / "profile_detail.json"

            uuid_dashless = "00000000000040008000000000000001"
            chests_path = (
                inst
                / "config"
                / "skyocean"
                / "data"
                / uuid_dashless
                / "Banana"
                / "chests.json"
            )
            chests_path.parent.mkdir(parents=True, exist_ok=True)
            chests_path.write_text(
                json.dumps(
                    {
                        "@skyocean:data": [
                            {
                                "pos": [12, 65, -34],
                                "item_stack": {
                                    "id": "minecraft:iron_sword",
                                    "count": 1,
                                    "components": {
                                        "minecraft:custom_data": {"id": "FANCY_SWORD"},
                                        "minecraft:custom_name": "Fancy Sword",
                                    },
                                },
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )

            cfg_path.write_text(
                json.dumps(
                    {
                        "ign": "TestPlayer",
                        "uuid": uuid_dashless,
                        "profile_name": "Banana",
                        "mc_instance_dir": str(inst),
                    }
                ),
                encoding="utf-8",
            )
            detail_path.write_text(
                json.dumps(
                    {
                        "meta": {
                            "uuid": uuid_dashless,
                            "profile_name": "Banana",
                        },
                        "museum": {"enabled": True, "items": {}},
                        "gear": {
                            "inventory": [],
                            "ender_chest": [],
                            "wardrobe": [],
                            "personal_vault": [],
                            "backpacks": {},
                        },
                    }
                ),
                encoding="utf-8",
            )

            items = _sample_items_for_museum()
            prices = sb_prices.MarketPrices(ah_lbin={"FANCY_SWORD": 5_000.0})
            with mock.patch.object(sb_opt.sb_sync, "DETAIL_PATH", detail_path), \
                 mock.patch.object(sb_opt.sb_sync, "CONFIG_PATH", cfg_path), \
                 mock.patch.object(sb_opt.sb_prices, "load_market_prices", return_value=prices), \
                 mock.patch.object(sb_opt.sb_prices, "load_hypixel_items", return_value=items):
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    rc = sb_opt.main(["donatable-museum"])
            self.assertEqual(rc, 0)
            out = buf.getvalue()
            self.assertIn("FANCY_SWORD", out)
            self.assertIn("[12, 65, -34]", out)

    def test_corrupt_profile_detail_returns_1_cleanly(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg_path = root / "config.json"
            detail_path = root / "profile_detail.json"
            cfg_path.write_text(json.dumps({"profile_name": "Banana"}), encoding="utf-8")
            detail_path.write_text("{corrupt json", encoding="utf-8")

            with mock.patch.object(sb_opt.sb_sync, "DETAIL_PATH", detail_path), \
                 mock.patch.object(sb_opt.sb_sync, "CONFIG_PATH", cfg_path):
                err = io.StringIO()
                with contextlib.redirect_stderr(err):
                    rc = sb_opt.main(["donatable-museum"])
            self.assertEqual(rc, 1)
            self.assertIn("sb_sync.py", err.getvalue())

    def test_cheapest_attributes_cli_end_to_end_with_and_without_detail(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            inst = root / "mc_instance"
            cfg_path = root / "config.json"
            detail_path = root / "profile_detail.json"
            uuid_dashless = "00000000000040008000000000000001"

            shards_path = inst / "skyhanni" / "neurepo" / "constants" / "attribute_shards.json"
            shards_path.parent.mkdir(parents=True, exist_ok=True)
            shards_path.write_text(
                json.dumps(
                    {
                        "attribute_levelling": {
                            "COMMON": [1, 3, 5, 6, 7, 8, 10, 14, 18, 24],
                            "UNCOMMON": [1, 2, 3, 4, 5, 6, 7, 8, 12, 16],
                            "RARE": [1, 2, 3, 3, 4, 4, 5, 6, 8, 12],
                            "EPIC": [1, 1, 2, 2, 3, 3, 4, 4, 5, 7],
                            "LEGENDARY": [1, 1, 1, 2, 2, 2, 3, 3, 4, 5],
                        },
                        "unconsumable_attributes": ["SHARD_CHAMELEON"],
                        "attributes": [
                            {
                                "shardId": "C1",
                                "bazaarName": "SHARD_GROVE",
                                "displayName": "Grove",
                                "rarity": "COMMON",
                                "alignment": "Forest",
                            },
                            {
                                "shardId": "E26",
                                "bazaarName": "SHARD_SHELLWISE",
                                "displayName": "Shellwise",
                                "rarity": "EPIC",
                                "alignment": "Water",
                            },
                            {
                                "shardId": "L1",
                                "bazaarName": "SHARD_WYRM",
                                "displayName": "Wyrm",
                                "rarity": "LEGENDARY",
                                "alignment": "Combat",
                            },
                        ],
                    }
                ),
                encoding="utf-8",
            )

            attr_data_path = inst / "config" / "skyblockapi" / "attribute_data.json"
            attr_data_path.parent.mkdir(parents=True, exist_ok=True)
            attr_data_path.write_text(
                json.dumps(
                    {
                        "@skyblockapi:data": {
                            uuid_dashless: {
                                "Banana": {
                                    "attribute:c1": {"owned": 1, "syphoned": 0, "rarity": "COMMON"},
                                    "attribute:e26": {"owned": -1, "syphoned": 0, "rarity": "EPIC"},
                                }
                            }
                        }
                    }
                ),
                encoding="utf-8",
            )

            cfg_path.write_text(
                json.dumps(
                    {
                        "ign": "TestPlayer",
                        "uuid": uuid_dashless,
                        "profile_name": "Banana",
                        "mc_instance_dir": str(inst),
                    }
                ),
                encoding="utf-8",
            )
            detail_path.write_text(
                json.dumps(
                    {
                        "meta": {"uuid": uuid_dashless, "profile_name": "Banana"},
                        "leveling": {"skills": {"hunting": {"level": 15}}},
                    }
                ),
                encoding="utf-8",
            )

            prices = sb_prices.MarketPrices(
                bazaar={
                    "SHARD_GROVE": {"quick_status": {"buyPrice": 1000.0, "sellPrice": 800.0}},
                    "SHARD_SHELLWISE": {"quick_status": {"buyPrice": 4000.0, "sellPrice": 3500.0}},
                    "SHARD_WYRM": {"quick_status": {"buyPrice": 100.0, "sellPrice": 90.0}},
                }
            )

            with mock.patch.object(sb_opt.sb_sync, "DETAIL_PATH", detail_path), \
                 mock.patch.object(sb_opt.sb_sync, "CONFIG_PATH", cfg_path), \
                 mock.patch.object(sb_opt.sb_prices, "load_market_prices", return_value=prices):
                # 1. With profile_detail.json + --budget 7k + --include-locked
                # Grove Lv 0->1 (FREE), Grove Lv 1->2 (3k), Shellwise Lv 0->1 (4k) = 7k (+3 SB XP)
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    rc = sb_opt.main(
                        ["cheapest-attributes", "--budget", "7k", "--include-locked"]
                    )
                self.assertEqual(rc, 0)
                out = buf.getvalue()
                self.assertIn("Hunting 15", out)
                self.assertIn("Grove", out)
                self.assertIn("Shellwise", out)
                self.assertIn("[LOCKED: Hunting 20]", out)
                self.assertIn("Wyrm", out)
                self.assertIn("Total +SB XP: +3", out)
                self.assertIn("7.0k", out)

                # 2. Case-insensitive alignment filter + --buy-mode order
                buf_align = io.StringIO()
                with contextlib.redirect_stdout(buf_align):
                    rc_align = sb_opt.main(
                        ["cheapest-attributes", "--alignment", "water", "--buy-mode", "order"]
                    )
                self.assertEqual(rc_align, 0)
                out_align = buf_align.getvalue()
                self.assertIn("buy_mode=order", out_align)
                self.assertIn("Shellwise", out_align)
                self.assertIn("3.5k", out_align)
                self.assertNotIn("Grove", out_align)

                # 3. Missing profile_detail.json degrades gracefully to Hunting 0
                detail_path.unlink()
                buf_noapi = io.StringIO()
                with contextlib.redirect_stdout(buf_noapi):
                    rc_noapi = sb_opt.main(
                        ["cheapest-attributes", "--include-locked"]
                    )
                self.assertEqual(rc_noapi, 0)
                out_noapi = buf_noapi.getvalue()
                self.assertIn("Hunting 0", out_noapi)
                self.assertIn("not loaded", out_noapi.lower())
                self.assertIn("Grove", out_noapi)
                self.assertIn("[LOCKED: Hunting 15]", out_noapi)

    def test_shard_plan_cli_validation_errors_before_network(self):
        with mock.patch.object(
            sb_opt, "_load_runtime_context"
        ) as mock_ctx, mock.patch.object(
            sb_opt.sb_prices, "load_market_prices"
        ) as mock_prices, mock.patch.object(
            sb_opt.sb_prices, "load_attribute_shards"
        ) as mock_shards:
            err_empty = io.StringIO()
            with contextlib.redirect_stderr(err_empty):
                rc_empty = sb_opt.main(["shard-plan"])
            self.assertEqual(rc_empty, 2)
            self.assertIn("--content", err_empty.getvalue())
            self.assertIn("dungeons", err_empty.getvalue())

            err_bad = io.StringIO()
            with contextlib.redirect_stderr(err_bad):
                rc_bad = sb_opt.main(["shard-plan", "--content", "not-a-domain"])
            self.assertEqual(rc_bad, 2)
            self.assertIn("dungeons", err_bad.getvalue())
            self.assertIn("not-a-domain", err_bad.getvalue())

            mock_ctx.assert_not_called()
            mock_prices.assert_not_called()
            mock_shards.assert_not_called()

    def test_shard_plan_cli_end_to_end_with_and_without_detail_and_skyblockapi(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            inst = root / "mc_instance"
            cache_dir = root / "cache"
            cfg_path = root / "config.json"
            detail_path = root / "profile_detail.json"
            uuid_dashless = "00000000000040008000000000000001"

            shards_path = inst / "skyhanni" / "neurepo" / "constants" / "attribute_shards.json"
            shards_path.parent.mkdir(parents=True, exist_ok=True)
            shards_path.write_text(
                json.dumps(
                    {
                        "attribute_levelling": {
                            "COMMON": [1, 3, 5, 6, 7, 8, 10, 14, 18, 24],
                            "UNCOMMON": [1, 2, 3, 4, 5, 6, 7, 8, 12, 16],
                            "RARE": [1, 2, 3, 3, 4, 4, 5, 6, 8, 12],
                            "EPIC": [1, 1, 2, 2, 3, 3, 4, 4, 5, 7],
                            "LEGENDARY": [1, 1, 1, 2, 2, 2, 3, 3, 4, 5],
                        },
                        "unconsumable_attributes": ["SHARD_CHAMELEON"],
                        "attributes": [
                            {
                                "shardId": "E26",
                                "bazaarName": "SHARD_SHELLWISE",
                                "internalName": "ATTRIBUTE_SHELLWISE",
                                "displayName": "Shellwise",
                                "abilityName": "Shell",
                                "rarity": "EPIC",
                                "alignment": "Water",
                            },
                            {
                                "shardId": "L1",
                                "bazaarName": "SHARD_WYRM",
                                "internalName": "ATTRIBUTE_WYRM",
                                "displayName": "Wyrm",
                                "abilityName": "Wyrm",
                                "rarity": "LEGENDARY",
                                "alignment": "Combat",
                            },
                            {
                                "shardId": "C1",
                                "bazaarName": "SHARD_GROVE",
                                "internalName": "ATTRIBUTE_GROVE",
                                "displayName": "Grove",
                                "abilityName": "Grove",
                                "rarity": "COMMON",
                                "alignment": "Forest",
                            },
                        ],
                    }
                ),
                encoding="utf-8",
            )

            items_dir = inst / "skyhanni" / "neurepo" / "items"
            items_dir.mkdir(parents=True, exist_ok=True)
            (items_dir / "ATTRIBUTE_SHELLWISE.json").write_text(
                json.dumps(
                    {
                        "internalname": "ATTRIBUTE_SHELLWISE",
                        "lore": [
                            "§6Shell",
                            "§7Grants immunity to knockback in dungeons.",
                            "§8You can syphon this shard...",
                        ],
                    }
                ),
                encoding="utf-8",
            )
            (items_dir / "ATTRIBUTE_WYRM.json").write_text(
                json.dumps(
                    {
                        "internalname": "ATTRIBUTE_WYRM",
                        "lore": [
                            "§6Wyrm",
                            "§7Deals +1% melee damage in Catacombs.",
                        ],
                    }
                ),
                encoding="utf-8",
            )
            (items_dir / "ATTRIBUTE_GROVE.json").write_text(
                json.dumps(
                    {
                        "internalname": "ATTRIBUTE_GROVE",
                        "lore": [
                            "§6Grove",
                            "§7Grants +1 Foraging Fortune while on Foraging islands.",
                        ],
                    }
                ),
                encoding="utf-8",
            )

            attr_data_path = inst / "config" / "skyblockapi" / "attribute_data.json"
            attr_data_path.parent.mkdir(parents=True, exist_ok=True)
            attr_data_path.write_text(
                json.dumps(
                    {
                        "@skyblockapi:data": {
                            uuid_dashless: {
                                "Banana": {
                                    "attribute:e26": {"owned": 2, "syphoned": 1, "rarity": "EPIC"},
                                }
                            }
                        }
                    }
                ),
                encoding="utf-8",
            )

            cfg_path.write_text(
                json.dumps(
                    {
                        "ign": "TestPlayer",
                        "uuid": uuid_dashless,
                        "profile_name": "Banana",
                        "mc_instance_dir": str(inst),
                    }
                ),
                encoding="utf-8",
            )
            detail_path.write_text(
                json.dumps(
                    {
                        "meta": {"uuid": uuid_dashless, "profile_name": "Banana"},
                        "economy": {
                            "total_cash": 25_000_000.0,
                            "purse": 5_000_000.0,
                            "total_bank": 20_000_000.0,
                        },
                        "leveling": {"skills": {"hunting": {"level": 15}}},
                    }
                ),
                encoding="utf-8",
            )

            prices = sb_prices.MarketPrices(
                bazaar={
                    "SHARD_SHELLWISE": {"quick_status": {"buyPrice": 1000.0, "sellPrice": 800.0}},
                    "SHARD_WYRM": {"quick_status": {"buyPrice": 5000.0, "sellPrice": 4000.0}},
                    "SHARD_GROVE": {"quick_status": {"buyPrice": 200.0, "sellPrice": 150.0}},
                }
            )

            with mock.patch.object(sb_opt.sb_sync, "DETAIL_PATH", detail_path), \
                 mock.patch.object(sb_opt.sb_sync, "CONFIG_PATH", cfg_path), \
                 mock.patch.object(sb_opt.sb_prices, "CACHE_DIR", cache_dir), \
                 mock.patch.object(sb_opt.sb_prices, "load_market_prices", return_value=prices):
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    rc = sb_opt.main(
                        [
                            "shard-plan",
                            "--content",
                            "f7",
                            "--target-level",
                            "5",
                            "--budget",
                            "10M",
                            "--buy-mode",
                            "order",
                            "--include-locked",
                            "--include-maxed",
                            "--top",
                            "5",
                            "--refresh",
                        ]
                    )
                self.assertEqual(rc, 0)
                out = buf.getvalue()
                self.assertIn("Domain: dungeons", out)
                self.assertIn("Target Lv 5", out)
                self.assertIn("buy_mode=order", out)
                self.assertIn("Hunting 15", out)
                self.assertIn("Cash: 10.00M", out)
                self.assertIn("Shellwise (E26)", out)
                self.assertIn("[LOCKED H20]", out)
                self.assertNotIn("Grove (C1)", out)

                # Explicit positional shard + top-level --refresh (omitting --budget picks up economy.total_cash)
                buf_exp = io.StringIO()
                with contextlib.redirect_stdout(buf_exp):
                    rc_exp = sb_opt.main(["--refresh", "shard-plan", "Grove"])
                self.assertEqual(rc_exp, 0)
                out_exp = buf_exp.getvalue()
                self.assertIn("Explicit Shards", out_exp)
                self.assertIn("Grove (C1)", out_exp)
                self.assertIn("Cash: 25.00M", out_exp)

                # Missing profile_detail.json and missing SkyBlockAPI attribute_data.json
                detail_path.unlink()
                attr_data_path.unlink()
                buf_noapi = io.StringIO()
                with contextlib.redirect_stdout(buf_noapi):
                    rc_noapi = sb_opt.main(["shard-plan", "Shellwise"])
                self.assertEqual(rc_noapi, 0)
                out_noapi = buf_noapi.getvalue()
                self.assertIn("Hunting 0", out_noapi)
                self.assertIn("Profile detail not loaded", out_noapi)
                self.assertIn("SkyBlockAPI attribute_data.json not found", out_noapi)


class TestCheapestAttributes(unittest.TestCase):
    def _sample_catalog(self) -> dict:
        return {
            "attribute_levelling": {
                "COMMON": [1, 3, 5, 6, 7, 8, 10, 14, 18, 24],
                "UNCOMMON": [1, 2, 3, 4, 5, 6, 7, 8, 12, 16],
                "RARE": [1, 2, 3, 3, 4, 4, 5, 6, 8, 12],
                "EPIC": [1, 1, 2, 2, 3, 3, 4, 4, 5, 7],
                "LEGENDARY": [1, 1, 1, 2, 2, 2, 3, 3, 4, 5],
            },
            "unconsumable_attributes": ["SHARD_CHAMELEON"],
            "attributes": [
                {
                    "shardId": "C1",
                    "bazaarName": "SHARD_GROVE",
                    "displayName": "Grove",
                    "rarity": "COMMON",
                    "alignment": "Forest",
                },
                {
                    "shardId": "C2",
                    "bazaarName": "",
                    "displayName": "Rainbug",
                    "rarity": "COMMON",
                    "alignment": "Water",
                },
                {
                    "shardId": "C99",
                    "bazaarName": "SHARD_CHAMELEON",
                    "displayName": "Chameleon",
                    "rarity": "COMMON",
                    "alignment": "Combat",
                },
                {
                    "shardId": "E26",
                    "bazaarName": "SHARD_SHELLWISE",
                    "displayName": "Shellwise",
                    "rarity": "EPIC",
                    "alignment": "Water",
                },
                {
                    "shardId": "L1",
                    "bazaarName": "SHARD_WYRM",
                    "displayName": "Wyrm",
                    "rarity": "LEGENDARY",
                    "alignment": "Combat",
                },
            ],
        }

    def test_constants_and_attribute_level_from_syphoned(self):
        self.assertEqual(
            sb_opt.HUNTING_REQ_BY_RARITY,
            {"COMMON": 0, "UNCOMMON": 5, "RARE": 10, "EPIC": 15, "LEGENDARY": 20},
        )
        common = [1, 3, 5, 6, 7, 8, 10, 14, 18, 24]
        self.assertEqual(sb_opt.attribute_level_from_syphoned(0, common), (0, 0))
        self.assertEqual(sb_opt.attribute_level_from_syphoned(1, common), (1, 0))
        self.assertEqual(sb_opt.attribute_level_from_syphoned(2, common), (1, 1))
        self.assertEqual(sb_opt.attribute_level_from_syphoned(4, common), (2, 0))
        self.assertEqual(sb_opt.attribute_level_from_syphoned(96, common), (10, 0))
        self.assertEqual(sb_opt.attribute_level_from_syphoned(120, common), (10, 0))

    def test_sequential_owned_deduction_partial_syphoned_and_negative_clamp(self):
        catalog = self._sample_catalog()
        detail = {"leveling": {"skills": {"hunting": {"level": 15}}}}
        # Grove (COMMON [1,3,5,...]): syphoned=2 -> Lv 1 with 1 partial into Lv 2 (needs 2 more for Lv 2).
        # owned=4 -> 2 used for Lv 1->2 (FREE), remaining 2 used for Lv 2->3 (needs 5 -> buy 3).
        # Lv 3->4 needs 6 (buy 6). Owned shards must NEVER be double-spent.
        # Shellwise (EPIC): owned=-1, syphoned=-5 must clamp to 0.
        user_attrs = {
            "c1": {"owned": 4, "syphoned": 2, "rarity": "COMMON"},
            "e26": {"owned": -1, "syphoned": -5, "rarity": "EPIC"},
        }
        prices = sb_prices.MarketPrices(
            bazaar={
                "SHARD_GROVE": {"quick_status": {"buyPrice": 100.0, "sellPrice": 80.0}},
                "SHARD_SHELLWISE": {"quick_status": {"buyPrice": 1000.0, "sellPrice": 900.0}},
            }
        )
        res = sb_opt.compute_cheapest_attributes(detail, catalog, user_attrs, prices)
        grove_steps = [s for s in res["steps"] if s["shard_id"] == "C1"]
        self.assertEqual(grove_steps[0]["from_level"], 1)
        self.assertEqual(grove_steps[0]["to_level"], 2)
        self.assertEqual(grove_steps[0]["owned_used"], 2)
        self.assertEqual(grove_steps[0]["buy_shards"], 0)
        self.assertEqual(grove_steps[0]["step_cost"], 0.0)

        self.assertEqual(grove_steps[1]["from_level"], 2)
        self.assertEqual(grove_steps[1]["to_level"], 3)
        self.assertEqual(grove_steps[1]["owned_used"], 2)
        self.assertEqual(grove_steps[1]["buy_shards"], 3)
        self.assertEqual(grove_steps[1]["step_cost"], 300.0)

        self.assertEqual(grove_steps[2]["from_level"], 3)
        self.assertEqual(grove_steps[2]["to_level"], 4)
        self.assertEqual(grove_steps[2]["owned_used"], 0)
        self.assertEqual(grove_steps[2]["buy_shards"], 6)
        self.assertEqual(grove_steps[2]["step_cost"], 600.0)

        e26_steps = [s for s in res["steps"] if s["shard_id"] == "E26"]
        self.assertEqual(e26_steps[0]["from_level"], 0)
        self.assertEqual(e26_steps[0]["owned_used"], 0)
        self.assertEqual(e26_steps[0]["buy_shards"], 1)
        self.assertEqual(e26_steps[0]["step_cost"], 1000.0)

    def test_unconsumable_excluded_and_empty_bazaar_name_only_free_if_owned(self):
        catalog = self._sample_catalog()
        detail = {"leveling": {"skills": {"hunting": {"level": 15}}}}
        # Chameleon (SHARD_CHAMELEON) must be excluded even with owned=10.
        # Rainbug (bazaarName="") has owned=2 -> Lv 0->1 (needs 1) is FREE (owned_used=1, 1 left),
        # Lv 1->2 needs 3 (only 1 owned left -> must buy 2 -> skipped because no bazaarName).
        user_attrs = {
            "c99": {"owned": 10, "syphoned": 0, "rarity": "COMMON"},
            "c2": {"owned": 2, "syphoned": 0, "rarity": "COMMON"},
        }
        prices = sb_prices.MarketPrices(
            bazaar={
                "SHARD_CHAMELEON": {"quick_status": {"buyPrice": 1.0, "sellPrice": 1.0}},
            }
        )
        res = sb_opt.compute_cheapest_attributes(detail, catalog, user_attrs, prices)
        ids = [s["shard_id"] for s in res["steps"]]
        self.assertNotIn("C99", ids)
        rainbug_steps = [s for s in res["steps"] if s["shard_id"] == "C2"]
        self.assertEqual(len(rainbug_steps), 1)
        self.assertEqual(rainbug_steps[0]["from_level"], 0)
        self.assertEqual(rainbug_steps[0]["to_level"], 1)
        self.assertEqual(rainbug_steps[0]["step_cost"], 0.0)

    def test_hunting_level_gating_and_locked_never_consume_budget(self):
        catalog = self._sample_catalog()
        detail = {"leveling": {"skills": {"hunting": {"level": 15}}}}
        # Hunting 15 unlocks COMMON..EPIC, locks LEGENDARY (Wyrm, req Hunting 20).
        # Make Wyrm super cheap (1 coin) so it would have been picked if not gated.
        prices = sb_prices.MarketPrices(
            bazaar={
                "SHARD_GROVE": {"quick_status": {"buyPrice": 500.0, "sellPrice": 400.0}},
                "SHARD_SHELLWISE": {"quick_status": {"buyPrice": 500.0, "sellPrice": 400.0}},
                "SHARD_WYRM": {"quick_status": {"buyPrice": 1.0, "sellPrice": 1.0}},
            }
        )
        res = sb_opt.compute_cheapest_attributes(
            detail,
            catalog,
            {},
            prices,
            budget=1000.0,
            include_locked=True,
        )
        step_ids = {s["shard_id"] for s in res["steps"]}
        self.assertNotIn("L1", step_ids)
        self.assertEqual(res["total_xp"], 2)
        self.assertEqual(res["total_cost"], 1000.0)
        self.assertEqual(len(res["locked"]), 1)
        self.assertEqual(res["locked"][0]["shard_id"], "L1")
        self.assertEqual(res["locked"][0]["hunting_req"], 20)
        rendered = sb_opt.format_cheapest_attributes(res)
        self.assertIn("Locked Attributes", rendered)
        self.assertIn("[LOCKED: Hunting 20]", rendered)

    def test_budget_collapses_shopping_list_while_no_budget_ranks_free_first(self):
        catalog = self._sample_catalog()
        detail = {"leveling": {"skills": {"hunting": {"level": 15}}}}
        # Grove (COMMON [1,3,5,...]) at syphoned=0, owned=1:
        #   Lv 0->1: FREE (0 coins)
        #   Lv 1->2: 3 * 100 = 300
        #   Lv 2->3: 5 * 100 = 500
        # Shellwise (EPIC [1,1,2,2,...]) at syphoned=0, owned=0:
        #   Lv 0->1: 1 * 400 = 400
        #   Lv 1->2: 1 * 400 = 400
        # Budget = 1100: picks Grove 0->1 (0), Grove 1->2 (300), Shellwise 0->1 (400), Shellwise 1->2 (400) -> 4 XP, 1100 coins.
        user_attrs = {"c1": {"owned": 1, "syphoned": 0, "rarity": "COMMON"}}
        prices = sb_prices.MarketPrices(
            bazaar={
                "SHARD_GROVE": {"quick_status": {"buyPrice": 100.0, "sellPrice": 80.0}},
                "SHARD_SHELLWISE": {"quick_status": {"buyPrice": 400.0, "sellPrice": 350.0}},
            }
        )

        # Without budget: marginal steps, FREE first
        res_free = sb_opt.compute_cheapest_attributes(detail, catalog, user_attrs, prices)
        self.assertEqual(res_free["steps"][0]["shard_id"], "C1")
        self.assertEqual(res_free["steps"][0]["step_cost"], 0.0)
        self.assertEqual(res_free["steps"][0]["from_level"], 0)
        self.assertEqual(res_free["steps"][0]["to_level"], 1)
        out_free = sb_opt.format_cheapest_attributes(res_free, top=3)
        self.assertIn("FREE", out_free)
        self.assertIn("Lv 0->1", out_free)

        # With budget=1100: collapsed per-attribute shopping list
        res_budget = sb_opt.compute_cheapest_attributes(
            detail, catalog, user_attrs, prices, budget=1100.0, top=1
        )
        # Exact totals across ALL affordable steps (not truncated by top=1)
        self.assertEqual(res_budget["total_xp"], 4)
        self.assertEqual(res_budget["total_cost"], 1100.0)
        self.assertEqual(res_budget["total_attributes"], 2)
        self.assertEqual(len(res_budget["shopping_list"]), 1)
        # Re-run with top=None to inspect both collapsed rows
        res_budget_all = sb_opt.compute_cheapest_attributes(
            detail, catalog, user_attrs, prices, budget=1100.0
        )
        by_id = {row["shard_id"]: row for row in res_budget_all["shopping_list"]}
        self.assertEqual(by_id["C1"]["from_level"], 0)
        self.assertEqual(by_id["C1"]["to_level"], 2)
        self.assertEqual(by_id["C1"]["xp"], 2)
        self.assertEqual(by_id["C1"]["owned_used"], 1)
        self.assertEqual(by_id["C1"]["buy_shards"], 3)
        self.assertEqual(by_id["C1"]["total_cost"], 300.0)

        self.assertEqual(by_id["E26"]["from_level"], 0)
        self.assertEqual(by_id["E26"]["to_level"], 2)
        self.assertEqual(by_id["E26"]["xp"], 2)
        self.assertEqual(by_id["E26"]["owned_used"], 0)
        self.assertEqual(by_id["E26"]["buy_shards"], 2)
        self.assertEqual(by_id["E26"]["total_cost"], 800.0)

        out_budget = sb_opt.format_cheapest_attributes(res_budget_all)
        self.assertIn("Lv 0->2", out_budget)
        self.assertIn("Total +SB XP: +4", out_budget)

    def test_alignment_filter_case_insensitive_and_missing_detail(self):
        catalog = self._sample_catalog()
        prices = sb_prices.MarketPrices(
            bazaar={
                "SHARD_GROVE": {"quick_status": {"buyPrice": 100.0, "sellPrice": 80.0}},
                "SHARD_SHELLWISE": {"quick_status": {"buyPrice": 200.0, "sellPrice": 150.0}},
                "SHARD_WYRM": {"quick_status": {"buyPrice": 50.0, "sellPrice": 40.0}},
            }
        )
        res = sb_opt.compute_cheapest_attributes(
            None,
            catalog,
            {},
            prices,
            alignment="fOrEsT",
            include_locked=True,
        )
        self.assertFalse(res["api_loaded"])
        self.assertEqual(res["hunting_level"], 0)
        self.assertTrue(all(s["alignment"] == "Forest" for s in res["steps"]))
        self.assertEqual({s["shard_id"] for s in res["steps"]}, {"C1"})
        self.assertEqual(res["locked"], [])


class TestDeepAuditOptFixes(unittest.TestCase):
    def test_abicase_mp_scaling_cap_and_ignored_admin_accessories(self):
        # Backward-compatible 3-positional-arg call
        self.assertEqual(sb_opt.accessory_mp("ABICASE", "RARE", 0), 8)
        self.assertEqual(sb_opt.accessory_mp("ABICASE", "RARE", 0, abiphone_contacts=0), 8)
        self.assertEqual(sb_opt.accessory_mp("ABICASE", "RARE", 0, abiphone_contacts=25), 20)
        self.assertEqual(sb_opt.accessory_mp("ABICASE", "RARE", 0, abiphone_contacts=85), 50)
        # Capped at 85 contacts (+42 MP)
        self.assertEqual(sb_opt.accessory_mp("ABICASE", "RARE", 0, abiphone_contacts=150), 50)
        self.assertEqual(sb_opt.accessory_mp("ABICASE", "RARE", 1, abiphone_contacts=20), 22)
        self.assertEqual(sb_opt.accessory_mp("ABICASE", "RARE", 0, abiphone_contacts=-4), 8)

        items = {
            "ABICASE": {
                "id": "ABICASE",
                "name": "Sumo Abicase",
                "category": "ACCESSORY",
                "tier": "RARE",
            },
            "ARGOFAY_TRINKET": {
                "id": "ARGOFAY_TRINKET",
                "name": "Argofay Trinket",
                "category": "ACCESSORY",
                "tier": "MYTHIC",
            },
            "ZOMBIE_TALISMAN": {
                "id": "ZOMBIE_TALISMAN",
                "name": "Zombie Talisman",
                "category": "ACCESSORY",
                "tier": "COMMON",
            },
        }
        prices = sb_prices.MarketPrices(
            ah_lbin={
                "ABICASE": 2_000_000.0,
                "ARGOFAY_TRINKET": 1_000.0,
                "ZOMBIE_TALISMAN": 10_000.0,
            }
        )

        # Unowned ABICASE uses abiphone_contacts for target_mp; ARGOFAY_TRINKET is excluded (L4)
        detail_unowned = {
            "gear": {"talisman_bag": []},
            "misc": {"abiphone_contacts": 40},
        }
        res1 = sb_opt.compute_missing_mp(
            detail_unowned, items, {}, prices, include_soulbound=True, include_locked=True, include_unavailable=True
        )
        all_ids1 = (
            [c["id"] for c in res1["buyable"]]
            + [c["id"] for c in res1["locked"]]
            + [c["id"] for c in res1["unavailable"]]
            + [c["id"] for c in res1["soulbound"]]
        )
        self.assertNotIn("ARGOFAY_TRINKET", all_ids1)
        abi = next(c for c in res1["buyable"] if c["id"] == "ABICASE")
        self.assertEqual(abi["target_mp"], 28)  # 8 + 40 // 2
        self.assertEqual(abi["delta_mp"], 28)

        # Owned ABICASE includes contacts bonus in current_mp
        detail_owned = {
            "gear": {"talisman_bag": [{"id": "ABICASE", "recomb": 0}]},
            "misc": {"abiphone_contacts": 40},
        }
        res2 = sb_opt.compute_missing_mp(detail_owned, items, {}, prices)
        self.assertEqual(res2["current_mp"], 28)
        self.assertEqual(res2["abiphone_contacts"], 40)

    def test_cheapest_minions_excludes_legacy_and_handles_npc_shop_coins_vs_pelts(self):
        catalog = {
            "source": "neurepo",
            "forge": [],
            "minions": {
                "FISHING_GENERATOR": {
                    1: {
                        "id": "FISHING_GENERATOR_1",
                        "name": "Fishing Minion I",
                        "tier": 1,
                        "inputs": [("RAW_FISH", 10)],
                        "requires_prev": None,
                    }
                },
                "COPPER_GENERATOR": {
                    12: {
                        "id": "COPPER_GENERATOR_12",
                        "name": "Copper Minion XII",
                        "tier": 12,
                        "inputs": [("ENCHANTED_COPPER_BLOCK", 16), ("SKYBLOCK_COIN", 2_000_000)],
                        "requires_prev": "COPPER_GENERATOR_11",
                    }
                },
                "COCOA_GENERATOR": {
                    12: {
                        "id": "COCOA_GENERATOR_12",
                        "name": "Cocoa Minion XII",
                        "tier": 12,
                        "inputs": [("SKYBLOCK_PELT", 75), ("ENCHANTED_COOKIE", 16)],
                        "requires_prev": "COCOA_GENERATOR_11",
                    }
                },
            },
        }
        prices = sb_prices.MarketPrices(
            bazaar={
                "RAW_FISH": {"quick_status": {"buyPrice": 1.0, "sellPrice": 1.0}},
                "ENCHANTED_COPPER_BLOCK": {"quick_status": {"buyPrice": 100_000.0, "sellPrice": 90_000.0}},
                "ENCHANTED_COOKIE": {"quick_status": {"buyPrice": 1_000.0, "sellPrice": 900.0}},
            }
        )
        detail = {
            "minions": {
                "unique_crafted": 200,
                "next_slot_at": 225,
                "to_next_slot": 25,
                "by_type": {"COPPER": 11, "COCOA": 11},
            }
        }
        res = sb_opt.compute_cheapest_minions(detail, catalog, prices)
        cands = {c["id"]: c for c in res["candidates"]}
        self.assertNotIn("FISHING_GENERATOR_1", cands)
        self.assertIn("COPPER_GENERATOR_12", cands)
        self.assertAlmostEqual(cands["COPPER_GENERATOR_12"]["step_cost"], 3_600_000.0)
        # Unpriceable Pelt currency skipped cleanly without crashing
        self.assertNotIn("COCOA_GENERATOR_12", cands)

    def test_forge_profit_gates_hotm_overrides_from_catalog(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            inst = root / "mc"
            cache = root / "cache"
            items_dir = inst / "skyhanni" / "neurepo" / "items"
            items_dir.mkdir(parents=True, exist_ok=True)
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
                        "recipes": [{"type": "forge", "inputs": ["UMBER_KEY:1"], "count": 1, "duration": 3600}],
                    }
                ),
                encoding="utf-8",
            )
            catalog = sb_prices.load_recipe_catalog(inst, cache_dir=cache)
            prices = sb_prices.MarketPrices(
                bazaar={
                    "ENCHANTED_GOLD_BLOCK": {"quick_status": {"buyPrice": 100_000.0, "sellPrice": 90_000.0}},
                    "UMBER_KEY": {"quick_status": {"buyPrice": 50_000.0, "sellPrice": 40_000.0}},
                },
                ah_live={
                    "GOLDEN_PLATE": {"lowest": 500_000.0, "second_lowest": 520_000.0, "count": 5},
                    "BASE_CAMP_TRAVEL_SCROLL": {"lowest": 500_000.0, "second_lowest": 520_000.0, "count": 5},
                },
            )

            res_hotm2 = sb_opt.compute_forge_profit({"hotm": {"tier": 2, "nodes": {}}}, catalog, prices)
            self.assertEqual(res_hotm2["recipes"], [])

            res_hotm5 = sb_opt.compute_forge_profit({"hotm": {"tier": 5, "nodes": {}}}, catalog, prices)
            self.assertEqual([r["output_id"] for r in res_hotm5["recipes"]], ["GOLDEN_PLATE"])

            res_hotm7 = sb_opt.compute_forge_profit({"hotm": {"tier": 7, "nodes": {}}}, catalog, prices)
            self.assertEqual(
                {r["output_id"] for r in res_hotm7["recipes"]},
                {"GOLDEN_PLATE", "BASE_CAMP_TRAVEL_SCROLL"},
            )


class TestOptFormatExport(unittest.TestCase):
    def test_format_json_md_and_text_before_and_after_subcommand(self):
        import sb_bestiary
        import sb_bits

        fake_bits_res = {
            "fame_rank": "NEW_PLAYER",
            "fame_rank_name": "New Player",
            "multiplier": 1.0,
            "rank_source": "default",
            "bits_per_cookie": 4800,
            "cookie_cost": 10_000_000.0,
            "break_even_cpb": 2083.33,
            "buy_mode": "instant",
            "sell_mode": "offer",
            "best_liquid": None,
            "rows": [
                {
                    "item_id": "GOD_POTION_2",
                    "name": "God Potion",
                    "source": "ah",
                    "effective_bits": 1500,
                    "net_coin_gain": 1_500_000.0,
                    "coins_per_bit": 1000.0,
                    "ah_count": 5,
                    "low_liq": False,
                    "untradeable": False,
                    "status": "ok",
                    "note": "",
                }
            ],
            "stale_sources": [],
        }

        with (
            mock.patch.object(sb_opt, "_load_runtime_context", return_value=(None, {"profile_name": "Banana"}, sb_prices.MarketPrices(), [], None)),
            mock.patch.object(sb_bits, "load_bits_shop_catalog", return_value=([], False)),
            mock.patch.object(sb_bits, "load_fame_ranks", return_value={}),
            mock.patch.object(sb_prices, "load_attribute_shards", return_value={}),
            mock.patch.object(sb_prices, "load_hypixel_items", return_value={}),
            mock.patch.object(sb_bits, "compute_bits_roi", return_value=fake_bits_res),
        ):
            # 1. --format json after subcommand
            buf_json = io.StringIO()
            with contextlib.redirect_stdout(buf_json):
                rc = sb_opt.main(["bits-roi", "--format", "json"])
            self.assertEqual(rc, 0)
            parsed = json.loads(buf_json.getvalue())
            self.assertEqual(parsed["fame_rank"], "NEW_PLAYER")
            self.assertEqual(parsed["rows"][0]["item_id"], "GOD_POTION_2")

            # 2. --format md before subcommand
            buf_md = io.StringIO()
            with contextlib.redirect_stdout(buf_md):
                rc_md = sb_opt.main(["--format", "md", "bits-roi"])
            self.assertEqual(rc_md, 0)
            md_out = buf_md.getvalue()
            self.assertIn("# Skyblock Optimizer: `bits-roi`", md_out)
            self.assertIn("```text", md_out)

            # 3. --format text default matches format_bits_roi
            buf_txt = io.StringIO()
            with contextlib.redirect_stdout(buf_txt):
                rc_txt = sb_opt.main(["bits-roi", "--format", "text"])
            self.assertEqual(rc_txt, 0)
            self.assertEqual(buf_txt.getvalue().strip(), sb_bits.format_bits_roi(fake_bits_res).strip())

        # 4. rift-mark --format json
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "ledger.db"
            with (
                mock.patch.object(sb_opt, "DB_PATH", db_path),
                mock.patch.object(sb_opt, "_load_runtime_context", return_value=(None, {"profile_name": "Banana"}, None, [], None)),
            ):
                buf_mark = io.StringIO()
                with contextlib.redirect_stdout(buf_mark):
                    rc_mark = sb_opt.main(["rift-mark", "done", "rift_reed", "--format", "json"])
                self.assertEqual(rc_mark, 0)
                mark_json = json.loads(buf_mark.getvalue())
                self.assertEqual(mark_json["command"], "rift-mark")
                self.assertEqual(mark_json["id"], "rift_reed")
                self.assertTrue(mark_json["saved"])

        # 5. bestiary-plan --format json
        fake_best = {
            "total_kills": 500,
            "families_count": 3,
            "milestone": 1,
            "island": None,
            "rows": [],
            "stale_sources": [],
        }
        with (
            mock.patch.object(sb_opt, "_load_runtime_context", return_value=({"meta": {"profile_name": "Banana"}}, {"profile_name": "Banana"}, None, [], None)),
            mock.patch.object(sb_bestiary, "load_bestiary_catalog", return_value=({}, False)),
            mock.patch.object(sb_bestiary, "compute_bestiary_plan", return_value=fake_best),
        ):
            buf_best = io.StringIO()
            with contextlib.redirect_stdout(buf_best):
                rc_best = sb_opt.main(["bestiary-plan", "--format", "json"])
            self.assertEqual(rc_best, 0)
            self.assertEqual(json.loads(buf_best.getvalue())["total_kills"], 500)

    def test_prepare_rift_mark_argv_with_format_mode_and_negative_coord(self):
        self.assertEqual(
            sb_opt._prepare_rift_mark_argv(["rift-mark", "done", "-115:69:61", "--format", "json"]),
            ["rift-mark", "--format", "json", "--", "done", "-115:69:61"],
        )
        self.assertEqual(
            sb_opt._prepare_rift_mark_argv(["rift-mark", "done", "-115:69:61", "--mode", "ironman"]),
            ["rift-mark", "--mode", "ironman", "--", "done", "-115:69:61"],
        )

    def test_v050_all_8_subcommands_cli_smoke_json_md_ironman(self):
        import sb_combat
        import sb_fishing
        import sb_foraging
        import sb_garden
        import sb_mining

        all_8 = (
            "garden-roi",
            "greenhouse-plan",
            "hotm-plan",
            "mining-gear",
            "hotf-plan",
            "trophy-fishing",
            "dungeon-plan",
            "slayer-plan",
        )
        parser_desc = sb_opt._build_parser().description or ""
        for cmd in all_8:
            self.assertIn(cmd, parser_desc)

        fake_detail = {"meta": {"mode": "Normal", "profile_name": "Banana"}}
        fake_cfg = {"profile_name": "Banana"}
        fake_prices = sb_prices.MarketPrices()

        specs = [
            ("garden-roi", sb_garden, "compute_garden_roi", "format_garden_roi", {"command": "garden-roi", "ok": True}),
            ("greenhouse-plan", sb_garden, "compute_greenhouse_plan", "format_greenhouse_plan", {"command": "greenhouse-plan", "ok": True}),
            ("hotm-plan", sb_mining, "compute_hotm_plan", "format_hotm_plan", {"command": "hotm-plan", "ok": True}),
            ("mining-gear", sb_mining, "compute_mining_gear_plan", "format_mining_gear_plan", {"command": "mining-gear", "ok": True}),
            ("hotf-plan", sb_foraging, "compute_hotf_plan", "format_hotf_plan", {"command": "hotf-plan", "ok": True}),
            ("trophy-fishing", sb_fishing, "compute_trophy_fishing_plan", "format_trophy_fishing_plan", {"command": "trophy-fishing", "ok": True}),
            ("dungeon-plan", sb_combat, "compute_dungeon_plan", "format_dungeon_plan", {"command": "dungeon-plan", "ok": True}),
            ("slayer-plan", sb_combat, "compute_slayer_plan", "format_slayer_plan", {"command": "slayer-plan", "ok": True}),
        ]

        for cmd, mod, comp_name, fmt_name, payload in specs:
            with (
                mock.patch.object(sb_opt, "_load_runtime_context", return_value=(fake_detail, fake_cfg, fake_prices, [], None)),
                mock.patch.object(sb_opt.mc_local, "read_skyblockapi_election", return_value=None),
                mock.patch.object(mod, comp_name, return_value=dict(payload)) as m_comp,
                mock.patch.object(mod, fmt_name, return_value=f"OK:{cmd}"),
            ):
                buf_json = io.StringIO()
                with contextlib.redirect_stdout(buf_json):
                    rc_json = sb_opt.main([cmd, "--format", "json"])
                self.assertEqual(rc_json, 0, cmd)
                self.assertEqual(json.loads(buf_json.getvalue())["command"], cmd)

                buf_md = io.StringIO()
                with contextlib.redirect_stdout(buf_md):
                    rc_md = sb_opt.main(["--format", "md", cmd, "--mode", "ironman"])
                self.assertEqual(rc_md, 0, cmd)
                self.assertIn(f"# Skyblock Optimizer: `{cmd}`", buf_md.getvalue())
                self.assertIn(f"OK:{cmd}", buf_md.getvalue())
                self.assertGreaterEqual(m_comp.call_count, 2)

    def test_builtin_accessory_upgrades_and_tier_heuristic_empty_neu_misc(self):
        items = {
            "PESTHUNTER_BADGE": {"id": "PESTHUNTER_BADGE", "name": "Pesthunter Badge", "category": "ACCESSORY", "tier": "COMMON"},
            "PESTHUNTER_RING": {"id": "PESTHUNTER_RING", "name": "Pesthunter Ring", "category": "ACCESSORY", "tier": "UNCOMMON"},
            "TALISMAN_OF_SPACE": {"id": "TALISMAN_OF_SPACE", "name": "Talisman of Space", "category": "ACCESSORY", "tier": "COMMON"},
            "RING_OF_SPACE": {"id": "RING_OF_SPACE", "name": "Ring of Space", "category": "ACCESSORY", "tier": "UNCOMMON"},
            "ARTIFACT_OF_SPACE": {"id": "ARTIFACT_OF_SPACE", "name": "Artifact of Space", "category": "ACCESSORY", "tier": "RARE"},
            "BINGO_TALISMAN": {"id": "BINGO_TALISMAN", "name": "Bingo Talisman", "category": "ACCESSORY", "tier": "COMMON"},
            "BINGO_RING": {"id": "BINGO_RING", "name": "Bingo Ring", "category": "ACCESSORY", "tier": "UNCOMMON"},
            "BINGO_ARTIFACT": {"id": "BINGO_ARTIFACT", "name": "Bingo Artifact", "category": "ACCESSORY", "tier": "RARE"},
            "BINGO_RELIC": {"id": "BINGO_RELIC", "name": "Bingo Relic", "category": "ACCESSORY", "tier": "EPIC"},
            "BINGO_HEIRLOOM": {"id": "BINGO_HEIRLOOM", "name": "Bingo Heirloom", "category": "ACCESSORY", "tier": "LEGENDARY"},
            "MASTER_SKULL_TIER_1": {"id": "MASTER_SKULL_TIER_1", "name": "Master Skull Tier 1", "category": "ACCESSORY", "tier": "COMMON"},
            "MASTER_SKULL_TIER_4": {"id": "MASTER_SKULL_TIER_4", "name": "Master Skull Tier 4", "category": "ACCESSORY", "tier": "EPIC"},
            "MASTER_SKULL_TIER_5": {"id": "MASTER_SKULL_TIER_5", "name": "Master Skull Tier 5", "category": "ACCESSORY", "tier": "LEGENDARY"},
            "CUSTOM_FOO_TALISMAN": {"id": "CUSTOM_FOO_TALISMAN", "name": "Custom Foo Talisman", "category": "ACCESSORY", "tier": "COMMON"},
            "CUSTOM_FOO_RING": {"id": "CUSTOM_FOO_RING", "name": "Custom Foo Ring", "category": "ACCESSORY", "tier": "UNCOMMON"},
            "CUSTOM_FOO_ARTIFACT": {"id": "CUSTOM_FOO_ARTIFACT", "name": "Custom Foo Artifact", "category": "ACCESSORY", "tier": "RARE"},
            "TALISMAN_OF_BAR": {"id": "TALISMAN_OF_BAR", "name": "Talisman of Bar", "category": "ACCESSORY", "tier": "COMMON"},
            "RING_OF_BAR": {"id": "RING_OF_BAR", "name": "Ring of Bar", "category": "ACCESSORY", "tier": "UNCOMMON"},
            "OTHER_RING": {"id": "OTHER_RING", "name": "Other Ring", "category": "ACCESSORY", "tier": "UNCOMMON"},
        }
        prices = sb_prices.MarketPrices(
            ah_lbin={k: 10_000.0 for k in items}
        )
        detail = {
            "gear": {
                "talisman_bag": [
                    {"id": "PESTHUNTER_RING", "recomb": 0},
                    {"id": "ARTIFACT_OF_SPACE", "recomb": 0},
                    {"id": "BINGO_HEIRLOOM", "recomb": 0},
                    {"id": "MASTER_SKULL_TIER_5", "recomb": 0},
                    {"id": "CUSTOM_FOO_ARTIFACT", "recomb": 0},
                    {"id": "RING_OF_BAR", "recomb": 0},
                ],
                "inventory": [],
                "ender_chest": [],
                "personal_vault": [],
                "backpacks": {},
            }
        }
        # Normal mode with empty neu_misc
        res_norm = sb_opt.compute_missing_mp(detail, items, {}, prices)
        self.assertEqual([c["id"] for c in res_norm["buyable"]], ["OTHER_RING"])

        # Ironman mode with empty neu_misc
        res_im = sb_opt.compute_missing_mp(detail, items, {}, prices, ironman=True)
        im_ids = {c["id"] for c in res_im["craftable"]} | {c["id"] for c in res_im["non_craftable"]}
        self.assertEqual(im_ids, {"OTHER_RING"})

    def test_museum_stored_accessories_excluded_and_surfaced_normal_and_ironman(self):
        items = {
            "PESTHUNTER_BADGE": {"id": "PESTHUNTER_BADGE", "name": "Pesthunter Badge", "category": "ACCESSORY", "tier": "COMMON"},
            "PESTHUNTER_RING": {"id": "PESTHUNTER_RING", "name": "Pesthunter Ring", "category": "ACCESSORY", "tier": "UNCOMMON"},
            "ZOMBIE_TALISMAN": {"id": "ZOMBIE_TALISMAN", "name": "Zombie Talisman", "category": "ACCESSORY", "tier": "COMMON"},
            "BORROWED_RING": {"id": "BORROWED_RING", "name": "Borrowed Ring", "category": "ACCESSORY", "tier": "UNCOMMON"},
        }
        prices = sb_prices.MarketPrices(ah_lbin={k: 10_000.0 for k in items})
        detail = {
            "gear": {"talisman_bag": [], "inventory": [], "ender_chest": [], "personal_vault": [], "backpacks": {}},
            "museum": {
                "enabled": True,
                "items": {
                    "PESTHUNTER_RING": {"names": ["Pesthunter Ring"], "borrowing": False},
                    "BORROWED_RING": {"names": ["Borrowed Ring"], "borrowing": True},
                },
            },
        }
        res = sb_opt.compute_missing_mp(detail, items, {}, prices)
        buyable_ids = {c["id"] for c in res["buyable"]}
        self.assertNotIn("PESTHUNTER_RING", buyable_ids)
        self.assertNotIn("PESTHUNTER_BADGE", buyable_ids)
        self.assertIn("ZOMBIE_TALISMAN", buyable_ids)
        self.assertIn("BORROWED_RING", buyable_ids)

        self.assertEqual(
            res["museum_stored"],
            [{
                "id": "PESTHUNTER_RING",
                "name": "Pesthunter Ring",
                "delta_mp": 5,
                "tier": "UNCOMMON",
                "note": "In Museum — withdraw free for MP",
            }],
        )
        rendered = sb_opt.format_missing_mp(res)
        self.assertIn("Accessories Stored in Museum (withdraw free for MP):", rendered)
        self.assertIn("PESTHUNTER_RING", rendered)

        # Ironman mode also excludes museum-stored + lower tiers and populates museum_stored
        res_im = sb_opt.compute_missing_mp(detail, items, {}, prices, ironman=True)
        im_ids = {c["id"] for c in res_im["craftable"]} | {c["id"] for c in res_im["non_craftable"]}
        self.assertNotIn("PESTHUNTER_RING", im_ids)
        self.assertNotIn("PESTHUNTER_BADGE", im_ids)
        self.assertEqual(len(res_im["museum_stored"]), 1)
        self.assertEqual(res_im["museum_stored"][0]["id"], "PESTHUNTER_RING")
        self.assertIn("Accessories Stored in Museum (withdraw free for MP):", sb_opt.format_missing_mp(res_im))

        # Disabled museum does not suppress items
        detail_off = {**detail, "museum": {"enabled": False, "items": detail["museum"]["items"]}}
        res_off = sb_opt.compute_missing_mp(detail_off, items, {}, prices)
        self.assertEqual(res_off["museum_stored"], [])
        self.assertIn("PESTHUNTER_RING", {c["id"] for c in res_off["buyable"]})

    def test_add_upgrade_map_ignores_bare_string_without_char_splitting(self):
        items = {
            "FOO_BADGE": {"id": "FOO_BADGE", "name": "Foo Badge", "category": "ACCESSORY", "tier": "COMMON"},
            "BAR_RING": {"id": "BAR_RING", "name": "Bar Ring", "category": "ACCESSORY", "tier": "UNCOMMON"},
        }
        parent, lower_than = sb_opt._build_accessory_family_graph(items, {"FOO_BADGE": "BAR_RING"})
        self.assertNotIn("B", parent)
        self.assertNotIn("R", parent)
        self.assertNotIn("B", lower_than.get("FOO_BADGE", set()))


class TestGreenhouseLayoutCLI(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_discover_text_and_json_offline(self):
        fake_detail = {
            "meta": {"mode": "Normal", "profile_name": "Banana"},
            "garden": {
                "level": 12,
                "discovered_greenhouse_crops": ["LONELILY"],
            },
        }
        fake_cfg = {"profile_name": "Banana"}
        with (
            mock.patch.object(
                sb_opt,
                "_load_runtime_context",
                return_value=(fake_detail, fake_cfg, sb_prices.MarketPrices(), [], None),
            ),
            mock.patch.object(
                sb_prices,
                "load_market_prices",
                side_effect=AssertionError("discover must not fetch market prices"),
            ),
            mock.patch.object(
                sb_volume,
                "resolve_items_volume_map",
                side_effect=AssertionError("discover must not fetch volume"),
            ),
        ):
            buf_txt = io.StringIO()
            with contextlib.redirect_stdout(buf_txt):
                rc_txt = sb_opt.main(["greenhouse-layout", "--goal", "discover", "--format", "text"])
            self.assertEqual(rc_txt, 0)
            txt = buf_txt.getvalue()
            self.assertIn("Greenhouse 10x10 Layout", txt)
            self.assertIn("https://greenhouse.skyshards.com/designer?layout=", txt)
            self.assertIn("/skyblocker garden greenhouse paste", txt)

            buf_json = io.StringIO()
            with contextlib.redirect_stdout(buf_json):
                rc_json = sb_opt.main(["greenhouse-layout", "--goal", "discover", "--format", "json"])
            self.assertEqual(rc_json, 0)
            parsed = json.loads(buf_json.getvalue())
            self.assertEqual(parsed["goal"], "discover")
            self.assertEqual(parsed["effective_goal"], "discover")
            self.assertTrue(parsed["validation"]["valid"])
            self.assertGreaterEqual(len(parsed["targets"]), 1)

    def test_target_flag_auto_switches_to_target_mode(self):
        fake_detail = {"meta": {"mode": "Normal", "profile_name": "Banana"}, "garden": {"level": 10}}
        with mock.patch.object(
            sb_opt,
            "_load_runtime_context",
            return_value=(fake_detail, {"profile_name": "Banana"}, sb_prices.MarketPrices(), [], None),
        ):
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = sb_opt.main(["greenhouse-layout", "--target", "gloomgourd", "--format", "json"])
            self.assertEqual(rc, 0)
            parsed = json.loads(buf.getvalue())
            self.assertEqual(parsed["goal"], "target")
            self.assertEqual(parsed["effective_goal"], "target")
            self.assertTrue(all(t["crop_id"] == "gloomgourd" for t in parsed["targets"]))
            self.assertTrue(parsed["skyshards_url"].startswith("https://greenhouse.skyshards.com/designer?layout="))
            self.assertEqual(parsed["paste_command"], "/skyblocker garden greenhouse paste")

    def test_expand_and_render_svg_and_default_cache_path(self):
        import xml.etree.ElementTree as ET

        fake_detail = {"meta": {"mode": "Normal", "profile_name": "Banana"}, "garden": {"level": 12}}
        out_svg = self.root / "gh_layout.svg"
        fake_cache = self.root / "cache"
        with (
            mock.patch.object(
                sb_opt,
                "_load_runtime_context",
                return_value=(fake_detail, {"profile_name": "Banana"}, sb_prices.MarketPrices(), [], None),
            ),
            mock.patch.object(sb_prices, "CACHE_DIR", fake_cache),
        ):
            buf_json = io.StringIO()
            with contextlib.redirect_stdout(buf_json):
                rc_json = sb_opt.main(
                    ["greenhouse-layout", "--expand", "4", "--render", str(out_svg), "--format", "json"]
                )
            self.assertEqual(rc_json, 0)
            parsed = json.loads(buf_json.getvalue())
            self.assertEqual(parsed["expand_count"], 4)
            self.assertEqual(parsed["render_path"], str(out_svg))
            self.assertTrue(out_svg.is_file())
            ET.fromstring(out_svg.read_text(encoding="utf-8"))

            buf_txt = io.StringIO()
            with contextlib.redirect_stdout(buf_txt):
                rc_txt = sb_opt.main(
                    ["greenhouse-layout", "--expand", "4", "--render", str(out_svg), "--format", "text"]
                )
            self.assertEqual(rc_txt, 0)
            self.assertIn(f"Rendered 10x10 layout image: {out_svg}", buf_txt.getvalue())

            # --render with no path writes into sb_prices.CACHE_DIR
            buf_def = io.StringIO()
            with contextlib.redirect_stdout(buf_def):
                rc_def = sb_opt.main(["greenhouse-layout", "--render", "--format", "json"])
            self.assertEqual(rc_def, 0)
            def_path = Path(json.loads(buf_def.getvalue())["render_path"])
            self.assertEqual(def_path.parent, fake_cache)
            self.assertTrue(def_path.is_file())

    def test_audit_presets_reads_mocked_mc_dir_readonly(self):
        import sb_greenhouse

        mc_dir = self.root / "mc_inst"
        presets_dir = mc_dir / "config" / "skyblocker"
        presets_dir.mkdir(parents=True, exist_ok=True)
        code = sb_greenhouse.encode_skyshards_layout(
            [
                {"crop_id": "wheat", "row": 4, "col": 3},
                {"crop_id": "wheat", "row": 4, "col": 5},
            ],
            [{"crop_id": "dustgrain", "row": 4, "col": 4}],
        )
        presets_file = presets_dir / "greenhouse_presets.json"
        raw_content = json.dumps({"DustStarter": sb_greenhouse.skyshards_designer_url(code)})
        presets_file.write_text(raw_content, encoding="utf-8")

        fake_detail = {"meta": {"mode": "Normal", "profile_name": "Banana"}, "garden": {"level": 12}}
        with mock.patch.object(
            sb_opt,
            "_load_runtime_context",
            return_value=(fake_detail, {"profile_name": "Banana"}, sb_prices.MarketPrices(), [], mc_dir),
        ):
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = sb_opt.main(["greenhouse-layout", "--audit-presets", "--format", "json"])
        self.assertEqual(rc, 0)
        parsed = json.loads(buf.getvalue())
        self.assertEqual(len(parsed["preset_audits"]), 1)
        self.assertEqual(parsed["preset_audits"][0]["name"], "DustStarter")
        self.assertEqual(parsed["preset_audits"][0]["status"], "ok")

        with mock.patch.object(
            sb_opt,
            "_load_runtime_context",
            return_value=(fake_detail, {"profile_name": "Banana"}, sb_prices.MarketPrices(), [], mc_dir),
        ):
            buf_single = io.StringIO()
            with contextlib.redirect_stdout(buf_single):
                rc_single = sb_opt.main(
                    ["greenhouse-layout", "--preset", "DustStarter", "--format", "json"]
                )
        self.assertEqual(rc_single, 0)
        parsed_single = json.loads(buf_single.getvalue())
        self.assertEqual(parsed_single["preset_audits"][0]["status"], "ok")

        # Strictly read-only: mc_dir contents unchanged
        self.assertEqual(presets_file.read_text(encoding="utf-8"), raw_content)
        self.assertEqual([p.name for p in presets_dir.iterdir()], ["greenhouse_presets.json"])

    def test_ironman_profit_blocks_network_and_falls_back_to_discover(self):
        fake_detail = {"meta": {"mode": "Ironman", "profile_name": "Pear"}, "garden": {"level": 12}}
        with (
            mock.patch.object(
                sb_opt,
                "_load_runtime_context",
                return_value=(fake_detail, {"profile_name": "Pear"}, sb_prices.MarketPrices(), [], None),
            ),
            mock.patch.object(
                sb_prices,
                "load_market_prices",
                side_effect=AssertionError("Ironman must never load market prices"),
            ),
            mock.patch.object(
                sb_volume,
                "resolve_items_volume_map",
                side_effect=AssertionError("Ironman must never call sb_volume"),
            ),
        ):
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = sb_opt.main(["greenhouse-layout", "--goal", "profit", "--format", "json"])
        self.assertEqual(rc, 0)
        parsed = json.loads(buf.getvalue())
        self.assertEqual(parsed["goal"], "profit")
        self.assertEqual(parsed["effective_goal"], "discover")
        self.assertTrue(any("ironman" in w.lower() for w in parsed["warnings"]))

    def test_invalid_arguments_exit_cleanly_without_traceback(self):
        fake_detail = {"meta": {"mode": "Normal", "profile_name": "Banana"}, "garden": {"level": 12}}
        with mock.patch.object(
            sb_opt,
            "_load_runtime_context",
            return_value=(fake_detail, {"profile_name": "Banana"}, sb_prices.MarketPrices(), [], None),
        ):
            err_neg = io.StringIO()
            with contextlib.redirect_stderr(err_neg):
                rc_neg = sb_opt.main(["greenhouse-layout", "--expand", "-1"])
            self.assertEqual(rc_neg, 2)
            self.assertIn("expand", err_neg.getvalue().lower())

            err_bad_t = io.StringIO()
            with contextlib.redirect_stderr(err_bad_t):
                rc_bad_t = sb_opt.main(["greenhouse-layout", "--target", "not_a_real_mutation"])
            self.assertEqual(rc_bad_t, 2)
            self.assertIn("unknown target mutation", err_bad_t.getvalue().lower())

            err_no_t = io.StringIO()
            with contextlib.redirect_stderr(err_no_t):
                rc_no_t = sb_opt.main(["greenhouse-layout", "--goal", "target"])
            self.assertEqual(rc_no_t, 2)
            self.assertIn("target", err_no_t.getvalue().lower())

            for bad_goal in ("sb-xp", "profit"):
                err_combo = io.StringIO()
                with contextlib.redirect_stderr(err_combo):
                    rc_combo = sb_opt.main(
                        ["greenhouse-layout", "--goal", bad_goal, "--target", "gloomgourd"]
                    )
                self.assertEqual(rc_combo, 2)
                self.assertIn("--target", err_combo.getvalue().lower())
                self.assertIn(bad_goal, err_combo.getvalue().lower())


if __name__ == "__main__":
    unittest.main(verbosity=2)
