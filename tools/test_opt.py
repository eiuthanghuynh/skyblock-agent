#!/usr/bin/env python3
"""Unit tests for SkyBlock Phase 2 live pricing, recipe catalog, and optimizers."""

import json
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
            return {"SHADOW_ASSASSIN_CHESTPLATE": 15_000_000.0}

        prices1 = sb_prices.load_market_prices(
            cache_dir=self.cache_dir, refresh=False, ttl_seconds=900, fetcher=fake_fetcher
        )
        self.assertEqual(len(calls), 2)
        self.assertEqual(prices1.stale_sources, [])
        self.assertTrue((self.cache_dir / "bazaar.json").exists())
        self.assertTrue((self.cache_dir / "prices_lbin.json").exists())

        # Second call within TTL reuses cache without fetching.
        prices2 = sb_prices.load_market_prices(
            cache_dir=self.cache_dir, refresh=False, ttl_seconds=900, fetcher=fake_fetcher
        )
        self.assertEqual(len(calls), 2)
        self.assertEqual(prices2.stale_sources, [])
        self.assertEqual(prices2.buy_price("ENCHANTED_COAL"), (1200.0, "bazaar"))

        # Network failure on refresh falls back to stale cache and records stale_sources.
        def failing_fetcher(url: str):
            if "bazaar" in url:
                raise urllib.error.URLError("bazaar offline")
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

        # AH LBIN fallback & tiered AH taxes (1% < 1M, 2% >= 1M)
        self.assertEqual(prices.buy_price("LOW_AH_ITEM"), (500_000.0, "ah"))
        p_low, src_low = prices.sell_price("LOW_AH_ITEM", apply_tax=True)
        self.assertEqual(src_low, "ah")
        self.assertAlmostEqual(p_low, 500_000.0 * 0.99)

        p_high, src_high = prices.sell_price("HIGH_AH_ITEM", apply_tax=True)
        self.assertEqual(src_high, "ah")
        self.assertAlmostEqual(p_high, 2_000_000.0 * 0.98)

        # Nominal tool cost & missing item
        self.assertEqual(prices.buy_price("WOOD_PICKAXE"), (20.0, "nominal"))
        self.assertEqual(prices.buy_price("UNKNOWN_ITEM_XYZ"), (None, "missing"))
        self.assertEqual(prices.sell_price("UNKNOWN_ITEM_XYZ"), (None, "missing"))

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
        self.assertEqual(empty, {"forge": [], "minions": {}, "source": "none"})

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


if __name__ == "__main__":
    unittest.main(verbosity=2)
