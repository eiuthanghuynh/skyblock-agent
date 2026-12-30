#!/usr/bin/env python3
"""Unit tests for tools/sb_shards.py (Content-Aware Attribute Shard Advisor)."""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import sb_prices  # noqa: E402
import sb_shards  # noqa: E402


def _make_catalog() -> dict:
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
                "shardId": "E26",
                "displayName": "Shellwise",
                "bazaarName": "SHARD_SHELLWISE",
                "internalName": "ATTRIBUTE_SHARD_SHELL;1",
                "abilityName": "Shell",
                "rarity": "EPIC",
                "alignment": "Water",
            },
            {
                "shardId": "E51",
                "displayName": "Bonzo",
                "bazaarName": "SHARD_BONZO",
                "internalName": "ATTRIBUTE_SHARD_CATACOMBS_EXPLORER;1",
                "abilityName": "Catacombs Explorer",
                "rarity": "EPIC",
                "alignment": "Combat",
            },
            {
                "shardId": "C1",
                "displayName": "Grove",
                "bazaarName": "SHARD_GROVE",
                "internalName": "ATTRIBUTE_SHARD_NATURE_ELEMENTAL;1",
                "abilityName": "Nature Elemental",
                "rarity": "COMMON",
                "alignment": "Forest",
            },
            {
                "shardId": "C41",
                "displayName": "Cavernfish",
                "bazaarName": "SHARD_CAVERNFISH",
                "internalName": "ATTRIBUTE_SHARD_CAVE_FISHING;1",
                "abilityName": "Cave Fishing",
                "rarity": "COMMON",
                "alignment": "Water",
            },
            {
                "shardId": "C8",
                "displayName": "Dumpster Diver",
                "bazaarName": "SHARD_DUMPSTER_DIVER",
                "internalName": "ATTRIBUTE_SHARD_AQUATIC_RESISTANCE;1",
                "abilityName": "Aquatic Resistance",
                "rarity": "COMMON",
                "alignment": "Water",
            },
            {
                "shardId": "C37",
                "displayName": "Flitter",
                "bazaarName": "SHARD_FLITTER",
                "internalName": "ATTRIBUTE_SHARD_FORTUNATE_MINER;1",
                "abilityName": "Fortunate Miner",
                "rarity": "COMMON",
                "alignment": "Forest",
            },
            {
                "shardId": "L15",
                "displayName": "Kraken",
                "bazaarName": "SHARD_KRAKEN",
                "internalName": "ATTRIBUTE_SHARD_VITALITY;1",
                "abilityName": "Vitality",
                "rarity": "LEGENDARY",
                "alignment": "Combat",
            },
            {
                "shardId": "L4",
                "displayName": "Chameleon",
                "bazaarName": "SHARD_CHAMELEON",
                "internalName": "ATTRIBUTE_SHARD_REPTILOID;1",
                "abilityName": "Reptiloid",
                "rarity": "LEGENDARY",
                "alignment": "Forest",
            },
            {
                "shardId": "L49",
                "displayName": "Rainbug",
                "bazaarName": "",
                "internalName": "ATTRIBUTE_SHARD_MIRACLE_CHANCE;1",
                "abilityName": "Miracle Chance",
                "rarity": "LEGENDARY",
                "alignment": "Forest",
            },
        ],
    }


def _make_lore_map() -> dict[str, dict]:
    return {
        "e26": {"ability": "Shell I", "effect": "Gain a +10% chance to negate knockback."},
        "e51": {"ability": "Catacombs Explorer I", "effect": "Grants +1% more Catacombs XP."},
        "c1": {"ability": "Nature Elemental I", "effect": "Grants +2 Health."},
        "c41": {"ability": "Cave Fishing I", "effect": "Grants +3 Fishing Speed while on Mining Islands."},
        "c8": {"ability": "Aquatic Resistance I", "effect": "Grants +4 Defense against Aquatic mobs."},
        "c37": {"ability": "Fortunate Miner I", "effect": "Grants +2.5 Mining Fortune."},
        "l15": {"ability": "Vitality I", "effect": "Grants +1 Vitality."},
        "l4": {"ability": "Reptiloid I", "effect": "Fusing a Chameleon with a Shard grants the next 3 Shards."},
        "l49": {"ability": "Miracle Chance I", "effect": "Increases your chance of finding Dyes by +0.1%."},
    }


class TestExtractAndCache(unittest.TestCase):
    def test_extract_shard_effect_strips_colors_pua_and_footer(self):
        lore = [
            "§6Shell I",
            "§7Gain a §a+10% §7chance to negate \ue001 knockback.",
            "",
            "§7You can Syphon this shard from",
            "§7your Hunting Box.",
            "",
            "§eRight-click to send to Hunting Box!",
        ]
        ability, effect = sb_shards.extract_shard_effect(lore)
        self.assertEqual(ability, "Shell I")
        self.assertEqual(effect, "Gain a +10% chance to negate knockback.")

    def test_extract_shard_effect_handles_multiline_and_missing(self):
        lore = [
            "§5Reborn I",
            "§7Killing a Prince has a +10% chance to",
            "§7add 1 Bonus Score to your Dungeon",
            "§7Run.",
            "§8You can Syphon this shard from",
        ]
        ability, effect = sb_shards.extract_shard_effect(lore)
        self.assertEqual(ability, "Reborn I")
        self.assertEqual(
            effect,
            "Killing a Prince has a +10% chance to add 1 Bonus Score to your Dungeon Run.",
        )
        self.assertEqual(sb_shards.extract_shard_effect(None), ("", ""))
        self.assertEqual(sb_shards.extract_shard_effect([]), ("", ""))

    def test_load_shard_lore_map_caches_and_invalidates_on_mtime(self):
        catalog = {
            "attributes": [
                {
                    "shardId": "E26",
                    "internalName": "ATTRIBUTE_SHARD_SHELL;1",
                    "abilityName": "Shell",
                }
            ]
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            inst = root / "inst"
            items_dir = inst / "skyhanni" / "neurepo" / "items"
            items_dir.mkdir(parents=True)
            item_file = items_dir / "ATTRIBUTE_SHARD_SHELL;1.json"
            item_file.write_text(
                json.dumps(
                    {
                        "internalname": "ATTRIBUTE_SHARD_SHELL;1",
                        "lore": [
                            "§6Shell I",
                            "§7Gain a +10% chance to negate knockback.",
                            "",
                            "§7You can Syphon this shard from",
                        ],
                    }
                ),
                encoding="utf-8",
            )
            cache_path = root / "cache" / "shard_lore.json"

            lore1, loaded1 = sb_shards.load_shard_lore_map(
                catalog, instance_dir=inst, cache_path=cache_path
            )
            self.assertTrue(loaded1)
            self.assertEqual(lore1["e26"]["effect"], "Gain a +10% chance to negate knockback.")
            self.assertTrue(cache_path.exists())

            # Mutate item file AND bump mtime cleanly to test fingerprint invalidation
            old_ns = item_file.stat().st_mtime_ns
            item_file.write_text(
                json.dumps(
                    {
                        "internalname": "ATTRIBUTE_SHARD_SHELL;1",
                        "lore": [
                            "§6Shell I",
                            "§7Gain a +15% chance to negate knockback.",
                            "",
                            "§7Hunting Box",
                        ],
                    }
                ),
                encoding="utf-8",
            )
            os.utime(item_file, ns=(old_ns + 2_000_000_000, old_ns + 2_000_000_000))

            lore2, loaded2 = sb_shards.load_shard_lore_map(
                catalog, instance_dir=inst, cache_path=cache_path
            )
            self.assertTrue(loaded2)
            self.assertEqual(lore2["e26"]["effect"], "Gain a +15% chance to negate knockback.")

            # Cache hit path (reuses cache without refresh)
            lore3, loaded3 = sb_shards.load_shard_lore_map(
                catalog, instance_dir=inst, cache_path=cache_path
            )
            self.assertTrue(loaded3)
            self.assertEqual(lore3["e26"]["effect"], "Gain a +15% chance to negate knockback.")

    def test_load_shard_lore_map_degrades_gracefully_without_instance_dir(self):
        lore, loaded = sb_shards.load_shard_lore_map(_make_catalog(), instance_dir=None)
        self.assertEqual(lore, {})
        self.assertFalse(loaded)

    def test_load_shard_lore_map_empty_catalog_does_not_poison_cache(self):
        catalog = {
            "attributes": [
                {
                    "shardId": "E26",
                    "internalName": "ATTRIBUTE_SHARD_SHELL;1",
                    "abilityName": "Shell",
                }
            ]
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            inst = root / "inst"
            items_dir = inst / "skyhanni" / "neurepo" / "items"
            items_dir.mkdir(parents=True)
            (items_dir / "ATTRIBUTE_SHARD_SHELL;1.json").write_text(
                json.dumps(
                    {
                        "internalname": "ATTRIBUTE_SHARD_SHELL;1",
                        "lore": [
                            "§6Shell I",
                            "§7Gain a +10% chance to negate knockback.",
                            "",
                            "§7You can Syphon this shard from",
                        ],
                    }
                ),
                encoding="utf-8",
            )
            cache_path = root / "cache" / "shard_lore.json"

            lore_empty, loaded_empty = sb_shards.load_shard_lore_map(
                {}, instance_dir=inst, cache_path=cache_path
            )
            self.assertEqual(lore_empty, {})
            self.assertFalse(loaded_empty)
            self.assertFalse(cache_path.exists())

            lore_ok, loaded_ok = sb_shards.load_shard_lore_map(
                catalog, instance_dir=inst, cache_path=cache_path
            )
            self.assertTrue(loaded_ok)
            self.assertEqual(lore_ok["e26"]["effect"], "Gain a +10% chance to negate knockback.")
            self.assertTrue(cache_path.exists())

            # Empty cached lore map on disk must not be treated as a valid cache hit
            fp = sb_shards.sb_prices._items_dir_fingerprint(items_dir)
            cache_path.write_text(
                json.dumps(
                    {
                        "schema_version": sb_shards.SHARD_LORE_SCHEMA_VERSION,
                        "fingerprint": fp,
                        "lore": {},
                    }
                ),
                encoding="utf-8",
            )
            lore_rebuilt, loaded_rebuilt = sb_shards.load_shard_lore_map(
                catalog, instance_dir=inst, cache_path=cache_path
            )
            self.assertTrue(loaded_rebuilt)
            self.assertEqual(lore_rebuilt["e26"]["effect"], "Gain a +10% chance to negate knockback.")


class TestDomainResolutionAndFiltering(unittest.TestCase):
    def test_resolve_content_domain_canonical_and_aliases(self):
        for dom in (
            "dungeons",
            "slayer",
            "mining",
            "farming",
            "foraging",
            "fishing",
            "kuudra",
            "combat",
            "hunting",
            "magic-find",
        ):
            self.assertEqual(sb_shards.resolve_content_domain(dom), dom)

        self.assertEqual(sb_shards.resolve_content_domain("f7"), "dungeons")
        self.assertEqual(sb_shards.resolve_content_domain("Catacombs"), "dungeons")
        self.assertEqual(sb_shards.resolve_content_domain("dungeon"), "dungeons")
        self.assertEqual(sb_shards.resolve_content_domain("sven"), "slayer")
        self.assertEqual(sb_shards.resolve_content_domain("rev"), "slayer")
        self.assertEqual(sb_shards.resolve_content_domain("eman"), "slayer")
        self.assertEqual(sb_shards.resolve_content_domain("blaze"), "slayer")
        self.assertEqual(sb_shards.resolve_content_domain("mf"), "magic-find")
        self.assertEqual(sb_shards.resolve_content_domain("garden"), "farming")
        self.assertEqual(sb_shards.resolve_content_domain("galatea"), "foraging")
        self.assertEqual(sb_shards.resolve_content_domain("crimson"), "kuudra")
        self.assertIsNone(sb_shards.resolve_content_domain("unknown-activity"))
        self.assertIsNone(sb_shards.resolve_content_domain(None))

    def test_domain_filtering_excludes_false_positives_and_ranks_direct_above_stat(self):
        catalog = _make_catalog()
        lore_map = _make_lore_map()
        detail = {
            "economy": {"total_cash": 100_000_000},
            "leveling": {"skills": {"hunting": {"level": 25}}},
        }
        prices = sb_prices.MarketPrices(
            bazaar={
                "SHARD_SHELLWISE": {"quick_status": {"buyPrice": 500_000.0, "sellPrice": 400_000.0}},
                "SHARD_BONZO": {"quick_status": {"buyPrice": 1_000_000.0, "sellPrice": 900_000.0}},
                "SHARD_GROVE": {"quick_status": {"buyPrice": 10_000.0, "sellPrice": 8_000.0}},
                "SHARD_KRAKEN": {"quick_status": {"buyPrice": 2_000_000.0, "sellPrice": 1_800_000.0}},
                "SHARD_FLITTER": {"quick_status": {"buyPrice": 50_000.0, "sellPrice": 40_000.0}},
                "SHARD_CAVERNFISH": {"quick_status": {"buyPrice": 20_000.0, "sellPrice": 15_000.0}},
                "SHARD_DUMPSTER_DIVER": {"quick_status": {"buyPrice": 5_000.0, "sellPrice": 4_000.0}},
            }
        )

        dun = sb_shards.compute_shard_plan(
            detail, catalog, {}, prices, content="f7", lore_map=lore_map
        )
        dun_ids = [item["shard_id"] for item in dun["items"]]
        self.assertIn("E26", dun_ids)
        self.assertIn("E51", dun_ids)
        self.assertIn("C1", dun_ids)
        # Aquatic Resistance excluded from dungeons; Chameleon unconsumable skipped
        self.assertNotIn("C8", dun_ids)
        self.assertNotIn("L4", dun_ids)
        self.assertNotIn("C37", dun_ids)
        # Direct (E26, E51) ranked above Stat (C1, L15)
        self.assertLess(dun_ids.index("E26"), dun_ids.index("C1"))
        self.assertLess(dun_ids.index("E51"), dun_ids.index("C1"))

        mining = sb_shards.compute_shard_plan(
            detail, catalog, {}, prices, content="mining", lore_map=lore_map
        )
        mining_ids = [item["shard_id"] for item in mining["items"]]
        self.assertIn("C37", mining_ids)
        self.assertNotIn("C41", mining_ids)


class TestComputeShardPlanAndAffordability(unittest.TestCase):
    def test_classify_affordability_bands(self):
        self.assertEqual(
            sb_shards.classify_affordability(0.0, 10_000_000, current_level=10, buy_count=0, target_level=10),
            (None, "MAXED"),
        )
        self.assertEqual(
            sb_shards.classify_affordability(None, None, current_level=2, buy_count=0, target_level=5),
            (0.0, "FREE IN BOX"),
        )
        self.assertEqual(
            sb_shards.classify_affordability(None, 10_000_000, current_level=2, buy_count=3, target_level=5),
            (None, "NO BZ PRICE"),
        )
        self.assertEqual(
            sb_shards.classify_affordability(500_000, None, current_level=2, buy_count=3, target_level=5),
            (None, "N/A"),
        )
        pct_c, tag_c = sb_shards.classify_affordability(
            500_000, 10_000_000, current_level=0, buy_count=1, target_level=5
        )
        self.assertAlmostEqual(pct_c, 5.0)
        self.assertEqual(tag_c, "CHEAP")

        pct_m, tag_m = sb_shards.classify_affordability(
            2_000_000, 10_000_000, current_level=0, buy_count=4, target_level=5
        )
        self.assertAlmostEqual(pct_m, 20.0)
        self.assertEqual(tag_m, "MODERATE")

        pct_h, tag_h = sb_shards.classify_affordability(
            2_500_000, 10_000_000, current_level=0, buy_count=5, target_level=5
        )
        self.assertAlmostEqual(pct_h, 25.0)
        self.assertEqual(tag_h, "HEAVY")

    def test_dual_milestone_owned_subtraction_and_free_in_box_without_bz_price(self):
        catalog = _make_catalog()
        lore_map = _make_lore_map()
        detail = {
            "economy": {"total_cash": 10_000_000},
            "leveling": {"skills": {"hunting": {"level": 20}}},
        }
        # Shellwise (EPIC: [1,1,2,2,3,3,4,4,5,7], cum Lv5 = 9, cum Lv10 = 32)
        # syphoned=2 (Lv 2), owned=7 -> to Lv5 needs 7 -> buy 0 -> FREE IN BOX (even with no BZ price!)
        # to Lv10 needs 30 -> owned_used=7, buy_count=23
        # Rainbug (LEGENDARY: [1,1,1,2,2,2,3,3,4,5], cum Lv5=7, cum Lv10=24), no bazaarName
        # syphoned=0, owned=7 -> Lv5 FREE IN BOX (0 cost even with no BZ price!), Lv10 NO BZ PRICE
        user_attrs = {
            "attribute:e26": {"syphoned": 2, "owned": 7},
            "l49": {"syphoned": 0, "owned": 7},
            "e51": {"syphoned": 9, "owned": 0},  # already Lv 5 (>= target_level 5)
        }
        prices = sb_prices.MarketPrices(
            bazaar={
                "SHARD_BONZO": {"quick_status": {"buyPrice": 1_000_000.0, "sellPrice": 800_000.0}},
            }
        )
        res = sb_shards.compute_shard_plan(
            detail,
            catalog,
            user_attrs,
            prices,
            shard_queries=["E26", "Rainbug", "Bonzo", "MissingShardXYZ"],
            lore_map=lore_map,
            target_level=5,
        )
        self.assertEqual(res["unmatched_queries"], ["MissingShardXYZ"])
        by_id = {x["shard_id"]: x for x in res["items"]}

        e26 = by_id["E26"]
        self.assertEqual(e26["current_level"], 2)
        self.assertEqual(e26["target"]["shards_needed"], 7)
        self.assertEqual(e26["target"]["owned_used"], 7)
        self.assertEqual(e26["target"]["buy_count"], 0)
        self.assertEqual(e26["target"]["cost"], 0.0)
        self.assertEqual(e26["target"]["affordability"], "FREE IN BOX")
        self.assertEqual(e26["max"]["shards_needed"], 30)
        self.assertEqual(e26["max"]["owned_used"], 7)
        self.assertEqual(e26["max"]["buy_count"], 23)
        self.assertIsNone(e26["max"]["cost"])
        self.assertEqual(e26["max"]["affordability"], "NO BZ PRICE")

        l49 = by_id["L49"]
        self.assertEqual(l49["target"]["buy_count"], 0)
        self.assertEqual(l49["target"]["cost"], 0.0)
        self.assertEqual(l49["target"]["affordability"], "FREE IN BOX")
        self.assertEqual(l49["max"]["buy_count"], 17)
        self.assertEqual(l49["max"]["affordability"], "NO BZ PRICE")

        e51 = by_id["E51"]
        self.assertEqual(e51["current_level"], 5)
        self.assertEqual(e51["target"]["buy_count"], 0)
        self.assertEqual(e51["target"]["cost"], 0.0)
        self.assertEqual(e51["target"]["affordability"], "REACHED")
        self.assertEqual(e51["max"]["shards_needed"], 23)
        self.assertEqual(e51["max"]["cost"], 23_000_000.0)
        self.assertEqual(e51["max"]["affordability"], "HEAVY")

    def test_locked_hiding_under_content_vs_showing_under_explicit_query(self):
        catalog = _make_catalog()
        lore_map = _make_lore_map()
        detail = {
            "economy": {"total_cash": 50_000_000},
            "leveling": {"skills": {"hunting": {"level": 5}}},
        }
        prices = sb_prices.MarketPrices(
            bazaar={
                "SHARD_SHELLWISE": {"quick_status": {"buyPrice": 500_000.0, "sellPrice": 400_000.0}},
                "SHARD_BONZO": {"quick_status": {"buyPrice": 500_000.0, "sellPrice": 400_000.0}},
                "SHARD_GROVE": {"quick_status": {"buyPrice": 10_000.0, "sellPrice": 8_000.0}},
            }
        )
        # Hunting 5 -> EPIC (req 15) and LEGENDARY (req 20) are locked
        res_content = sb_shards.compute_shard_plan(
            detail, catalog, {}, prices, content="dungeons", lore_map=lore_map
        )
        ids_content = [x["shard_id"] for x in res_content["items"]]
        self.assertIn("C1", ids_content)
        self.assertNotIn("E26", ids_content)
        self.assertNotIn("E51", ids_content)
        self.assertGreater(res_content["skipped_locked_count"], 0)

        # Explicit query ALWAYS includes locked shards and marks locked=True
        res_explicit = sb_shards.compute_shard_plan(
            detail, catalog, {}, prices, shard_queries=["Shellwise"], lore_map=lore_map
        )
        self.assertEqual(len(res_explicit["items"]), 1)
        self.assertTrue(res_explicit["items"][0]["locked"])
        self.assertEqual(res_explicit["items"][0]["hunting_req"], 15)

        rendered = sb_shards.format_shard_plan(res_explicit)
        self.assertIn("Shellwise", rendered)
        self.assertIn("LOCKED", rendered)

    def test_combined_content_and_explicit_queries_deduplicates_with_explicit_first(self):
        catalog = _make_catalog()
        lore_map = _make_lore_map()
        detail = {
            "economy": {"total_cash": 50_000_000},
            "leveling": {"skills": {"hunting": {"level": 20}}},
        }
        prices = sb_prices.MarketPrices(
            bazaar={
                "SHARD_SHELLWISE": {"quick_status": {"buyPrice": 500_000.0, "sellPrice": 400_000.0}},
                "SHARD_BONZO": {"quick_status": {"buyPrice": 500_000.0, "sellPrice": 400_000.0}},
                "SHARD_GROVE": {"quick_status": {"buyPrice": 10_000.0, "sellPrice": 8_000.0}},
            }
        )
        res = sb_shards.compute_shard_plan(
            detail,
            catalog,
            {},
            prices,
            content="dungeons",
            shard_queries=["Shellwise"],
            lore_map=lore_map,
        )
        ids = [x["shard_id"] for x in res["items"]]
        self.assertEqual(ids.count("E26"), 1)
        self.assertEqual(res["items"][0]["shard_id"], "E26")
        self.assertEqual(res["items"][0]["match_tier"], "Explicit")

    def test_format_shard_plan_marks_unpriced_rows_in_summary(self):
        catalog = _make_catalog()
        lore_map = _make_lore_map()
        detail = {
            "economy": {"total_cash": 50_000_000},
            "leveling": {"skills": {"hunting": {"level": 20}}},
        }
        prices = sb_prices.MarketPrices(
            bazaar={
                "SHARD_GROVE": {"quick_status": {"buyPrice": 1_000.0, "sellPrice": 800.0}},
            }
        )
        res = sb_shards.compute_shard_plan(
            detail,
            catalog,
            {},
            prices,
            shard_queries=["Grove", "Shellwise"],
            lore_map=lore_map,
        )
        rendered = sb_shards.format_shard_plan(res)
        self.assertIn("NO BZ PRICE", rendered)
        self.assertIn("To Lv 5 = 22.0k (+1 unpriced)", rendered)
        self.assertIn("To Max 10 = 96.0k (+1 unpriced)", rendered)

        res_priced = sb_shards.compute_shard_plan(
            detail,
            catalog,
            {},
            prices,
            shard_queries=["Grove"],
            lore_map=lore_map,
        )
        rendered_priced = sb_shards.format_shard_plan(res_priced)
        self.assertNotIn("unpriced", rendered_priced)


class TestAttributesOverview(unittest.TestCase):
    def test_overview_filter_owned_only_and_missing_skyblockapi(self):
        catalog = _make_catalog()
        lore_map = _make_lore_map()
        user_attrs = {
            "@skyblockapi:version": 0,
            "attribute:e26": {"syphoned": 4, "owned": 3},
            "c1": {"syphoned": 0, "owned": 0},
        }
        res = sb_shards.compute_attributes_overview(
            catalog,
            user_attrs,
            lore_map=lore_map,
            flt="knockback",
            owned_only=True,
            skyblockapi_loaded=True,
            lore_loaded=True,
        )
        self.assertEqual(len(res["items"]), 1)
        self.assertEqual(res["items"][0]["shard_id"], "E26")
        self.assertEqual(res["items"][0]["current_level"], 3)
        self.assertEqual(res["items"][0]["owned"], 3)

        missing_res = sb_shards.compute_attributes_overview(
            catalog,
            {},
            lore_map={},
            skyblockapi_loaded=False,
            lore_loaded=False,
        )
        rendered = sb_shards.format_attributes_overview(missing_res)
        self.assertIn("SkyBlockAPI", rendered)
        self.assertIn("neurepo", rendered.lower())

    def test_domain_match_ignores_display_name_false_positives_when_effect_present(self):
        # Wither Spectre has "wither" in display_name but its effect is generic Breeze mana-cost reduction
        tier_wither, _ = sb_shards._score_domain_match(
            sb_shards.CONTENT_DOMAINS["dungeons"],
            display_name="Wither Spectre",
            ability_text="Breeze I",
            effect_text="When you haven't been damaged in the last 5s or more, your mana costs are decreased by +1%.",
        )
        self.assertIsNone(tier_wither)

        # Tempest has "pest" substring in display_name but grants +1 Strength (not farming)
        tier_tempest, _ = sb_shards._score_domain_match(
            sb_shards.CONTENT_DOMAINS["farming"],
            display_name="Tempest",
            ability_text="Storm Elemental I",
            effect_text="Grants +1 Strength.",
        )
        self.assertIsNone(tier_tempest)

        # Bayou Sludge has "bayou" in display_name but boosts Composter Speed (farming, not fishing)
        tier_bayou, _ = sb_shards._score_domain_match(
            sb_shards.CONTENT_DOMAINS["fishing"],
            display_name="Bayou Sludge",
            ability_text="Compost Speed I",
            effect_text="Your Composter works +1% faster.",
        )
        self.assertIsNone(tier_bayou)

        # Fallback to display_name still works when effect_text is unavailable (no neurepo)
        tier_fallback, _ = sb_shards._score_domain_match(
            sb_shards.CONTENT_DOMAINS["dungeons"],
            display_name="Wither",
            ability_text="Wither",
            effect_text="",
        )
        self.assertEqual(tier_fallback, "Direct")

    def test_shard_plan_cli_rejects_negative_top(self):
        import contextlib
        import io
        import sb_opt

        err_buf = io.StringIO()
        with contextlib.redirect_stderr(err_buf):
            rc = sb_opt.main(["shard-plan", "--content", "f7", "--top", "-1"])
        self.assertEqual(rc, 2)
        self.assertIn("--top", err_buf.getvalue())


if __name__ == "__main__":
    unittest.main()
