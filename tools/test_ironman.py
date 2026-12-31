#!/usr/bin/env python3
"""Unit tests for Ironman mode awareness (tools/sb_ironman.py and --mode ironman)."""

import contextlib
import io
import sys
import unittest
from pathlib import Path
from unittest import mock

if sys.stdout is not None and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import sb_bits  # noqa: E402
import sb_ironman  # noqa: E402
import sb_opt  # noqa: E402
import sb_prices  # noqa: E402
import sb_shards  # noqa: E402


def _bz_product(buy_price: float, sell_price: float) -> dict:
    return {"quick_status": {"buyPrice": buy_price, "sellPrice": sell_price}}


def _make_prices() -> sb_prices.MarketPrices:
    return sb_prices.MarketPrices(
        bazaar={
            "BOOSTER_COOKIE": _bz_product(10_000_000.0, 9_800_000.0),
            "GOD_POTION_2": _bz_product(1_500_000.0, 1_450_000.0),
            "KISMET_FEATHER": _bz_product(1_350_000.0, 1_300_000.0),
            "REFINED_MITHRIL": _bz_product(2_000_000.0, 1_900_000.0),
            "MITHRIL_ORE": _bz_product(10.0, 9.0),
            "SHARD_SHELLWISE": _bz_product(500_000.0, 480_000.0),
            "SHARD_GROVE": _bz_product(200_000.0, 180_000.0),
            "SHARD_BONZO": _bz_product(800_000.0, 750_000.0),
            "COBBLESTONE": _bz_product(4.0, 3.0),
            "DIAMOND": _bz_product(8.0, 7.0),
        },
        ah_live={
            "GOLD_MINION_T1": {"lowest": 1000.0, "count": 1},
            "REFINED_TITANIUM": {"lowest": 3_000_000.0, "count": 5},
        },
    )


class TestResolveProfileMode(unittest.TestCase):
    def test_auto_normal_and_none(self):
        self.assertEqual(sb_ironman.resolve_profile_mode(None, "auto"), ("normal", None))
        self.assertEqual(
            sb_ironman.resolve_profile_mode({"meta": {"mode": "Normal"}}, "auto"),
            ("normal", None),
        )

    def test_auto_ironman(self):
        self.assertEqual(
            sb_ironman.resolve_profile_mode({"meta": {"mode": "Ironman"}}, "auto"),
            ("ironman", None),
        )
        self.assertEqual(
            sb_ironman.resolve_profile_mode({"meta": {"mode": "ironman"}}, "auto"),
            ("ironman", None),
        )

    def test_auto_stranded_and_island_emit_eol_warning(self):
        mode1, warn1 = sb_ironman.resolve_profile_mode({"meta": {"mode": "Stranded"}}, "auto")
        self.assertEqual(mode1, "ironman")
        self.assertEqual(warn1, sb_ironman.STRANDED_EOL_WARNING)

        mode2, warn2 = sb_ironman.resolve_profile_mode({"meta": {"mode": "island"}}, "auto")
        self.assertEqual(mode2, "ironman")
        self.assertEqual(warn2, sb_ironman.STRANDED_EOL_WARNING)

    def test_explicit_overrides(self):
        self.assertEqual(
            sb_ironman.resolve_profile_mode({"meta": {"mode": "Normal"}}, "ironman"),
            ("ironman", None),
        )
        self.assertEqual(
            sb_ironman.resolve_profile_mode({"meta": {"mode": "Ironman"}}, "normal"),
            ("normal", None),
        )
        self.assertEqual(
            sb_ironman.resolve_profile_mode({"meta": {"mode": "Stranded"}}, "normal"),
            ("normal", None),
        )

    def test_auto_bingo_resolves_to_ironman_with_warning(self):
        mode, warn = sb_ironman.resolve_profile_mode({"meta": {"mode": "bingo"}}, "auto")
        self.assertEqual(mode, "ironman")
        self.assertIsNotNone(warn)
        self.assertIn("bingo", warn.lower())

    def test_invalid_mode_raises(self):
        with self.assertRaises(ValueError):
            sb_ironman.resolve_profile_mode(None, "bingo")
        with self.assertRaises(ValueError):
            sb_ironman.resolve_profile_mode(None, "")


class TestBuildOwnedPool(unittest.TestCase):
    def test_sums_all_containers_and_ignores_invalid_values(self):
        detail = {
            "gear": {
                "inventory": [
                    {"id": "COBBLESTONE", "count": 64},
                    {"id": "INVALID_BOOL", "count": True},
                    "not-a-dict",
                ],
                "ender_chest": [{"id": "cobblestone", "count": 32}],
                "backpacks": {
                    "0": [{"id": "MITHRIL_ORE", "count": 100}],
                    "1": [{"id": "NEG", "count": -5}],
                },
                "personal_vault": [{"id": "MITHRIL_ORE", "count": 50}],
                "sacks": {"COBBLESTONE": 200, "COAL": False, "DIAMOND": 10},
            }
        }
        chests = [
            {"id": "MITHRIL_ORE", "count": 25, "pos": [1, 64, 2]},
            {"id": "DIAMOND", "count": 5, "pos": [1, 64, 2]},
        ]
        pool = sb_ironman.build_owned_pool(detail, island_chests=chests)
        self.assertEqual(pool["COBBLESTONE"], 296)
        self.assertEqual(pool["MITHRIL_ORE"], 175)
        self.assertEqual(pool["DIAMOND"], 15)
        self.assertNotIn("INVALID_BOOL", pool)
        self.assertNotIn("COAL", pool)
        self.assertNotIn("NEG", pool)

    def test_supports_qty_amount_and_optional_talisman_bag(self):
        detail = {
            "gear": {
                "inventory": [{"id": "SCARF_STUDIES", "qty": 2}],
                "ender_chest": [{"id": "REFINED_MITHRIL", "amount": 3}],
                "talisman_bag": [{"id": "SCARF_STUDIES", "count": 1}],
            }
        }
        pool_default = sb_ironman.build_owned_pool(detail)
        self.assertEqual(pool_default["SCARF_STUDIES"], 2)
        self.assertEqual(pool_default["REFINED_MITHRIL"], 3)

        pool_with_bag = sb_ironman.build_owned_pool(detail, include_talisman_bag=True)
        self.assertEqual(pool_with_bag["SCARF_STUDIES"], 3)


class TestFlattenRecipeToRawMaterials(unittest.TestCase):
    def test_multilevel_craft_and_forge_with_npc_coins(self):
        catalog = {
            "crafting": {
                "ENCHANTED_MITHRIL": {"inputs": [("MITHRIL_ORE", 160)]},
                "ENCHANTED_COAL": [("COAL", 160)],  # list form supported too
                "MITHRIL_ACCESSORY": {
                    "inputs": [
                        ("REFINED_MITHRIL", 2),
                        ("ENCHANTED_COAL", 1),
                        ("SKYBLOCK_COIN", 50000),
                    ]
                },
            },
            "forge": [
                {
                    "output_id": "REFINED_MITHRIL",
                    "count": 1,
                    "duration": 21600,
                    "inputs": [("ENCHANTED_MITHRIL", 160), ("SKYBLOCK_COIN", 1000)],
                }
            ],
        }
        res = sb_ironman.flatten_recipe_to_raw_materials("MITHRIL_ACCESSORY", catalog)
        self.assertEqual(res["raw_materials"], {"MITHRIL_ORE": 51200, "COAL": 160})
        self.assertEqual(res["npc_coins"], 52000.0)
        self.assertEqual(res["missing_materials"], {"MITHRIL_ORE": 51200, "COAL": 160})
        self.assertEqual(res["total_missing_count"], 51360)
        self.assertFalse(res["ready_to_craft"])

    def test_owned_pool_not_mutated_and_intermediate_short_circuit(self):
        catalog = {
            "crafting": {
                "ENCHANTED_DIAMOND": {"inputs": [("DIAMOND", 160)]},
                "ENCHANTED_DIAMOND_BLOCK": {"inputs": [("ENCHANTED_DIAMOND", 2)]},
            },
            "forge": [],
        }
        owned = {"ENCHANTED_DIAMOND": 1, "DIAMOND": 100}
        snapshot = dict(owned)
        res = sb_ironman.flatten_recipe_to_raw_materials(
            "ENCHANTED_DIAMOND_BLOCK", catalog, owned_pool=owned
        )
        # Caller's dict untouched
        self.assertEqual(owned, snapshot)
        # Full recipe raw mats = 320 DIAMOND
        self.assertEqual(res["raw_materials"], {"DIAMOND": 320})
        # 1 ENCHANTED_DIAMOND deducted -> only 160 DIAMOND needed -> 100 DIAMOND deducted -> 60 missing
        self.assertEqual(res["missing_materials"], {"DIAMOND": 60})
        self.assertEqual(res["total_missing_count"], 60)
        self.assertFalse(res["ready_to_craft"])

        # All materials owned -> ready_to_craft True
        owned_full = {"ENCHANTED_DIAMOND": 2}
        res_ready = sb_ironman.flatten_recipe_to_raw_materials(
            "ENCHANTED_DIAMOND_BLOCK", catalog, owned_pool=owned_full
        )
        self.assertEqual(res_ready["missing_materials"], {})
        self.assertEqual(res_ready["total_missing_count"], 0)
        self.assertTrue(res_ready["ready_to_craft"])

    def test_cycle_guard_terminates(self):
        catalog = {
            "crafting": {
                "ITEM_A": {"inputs": [("ITEM_B", 1), ("WOOD", 4)]},
                "ITEM_B": {"inputs": [("ITEM_A", 1), ("STONE", 2)]},
            },
            "forge": [],
        }
        res = sb_ironman.flatten_recipe_to_raw_materials("ITEM_A", catalog)
        self.assertTrue(res["cycle_detected"])
        self.assertIn("WOOD", res["raw_materials"])
        self.assertIn("STONE", res["raw_materials"])

    def test_uncraftable_item_not_deducted_at_depth_zero_and_preindex_fast_path(self):
        catalog = {
            "crafting": {
                "ENCHANTED_MITHRIL": {"inputs": [("MITHRIL_ORE", 160)]},
            },
            "forge": [
                {
                    "output_id": "REFINED_MITHRIL",
                    "count": 1,
                    "duration": 3600,
                    "inputs": [("ENCHANTED_MITHRIL", 10), ("SKYBLOCK_COIN", 5000)],
                }
            ],
        }
        # Uncraftable leaf item at depth 0 is NOT self-deducted
        res_uncraft = sb_ironman.flatten_recipe_to_raw_materials(
            "EVENT_DROP_RING", catalog, owned_pool={"EVENT_DROP_RING": 1}
        )
        self.assertFalse(res_uncraft["craftable"])
        self.assertEqual(res_uncraft["missing_materials"], {"EVENT_DROP_RING": 1})
        self.assertFalse(res_uncraft["ready_to_craft"])

        # Pre-indexed normalized fast path matches full pass and does not mutate pool
        idx = sb_ironman.index_catalog_recipes(catalog)
        pool = {"REFINED_MITHRIL": 1}
        res_fast = sb_ironman.flatten_inputs_to_raw_materials(
            [("REFINED_MITHRIL", 2)],
            catalog,
            owned_pool=pool,
            recipes_index=idx,
            compute_raw=False,
            pool_is_normalized=True,
        )
        self.assertEqual(pool, {"REFINED_MITHRIL": 1})
        self.assertEqual(res_fast["missing_materials"], {"MITHRIL_ORE": 1600})
        self.assertEqual(res_fast["missing_npc_coins"], 5000.0)


class TestIronmanOptimizers(unittest.TestCase):
    def test_missing_mp_ironman_splits_craftable_and_non_craftable(self):
        detail = {
            "meta": {"mode": "Ironman"},
            "gear": {
                "talisman_bag": [],
                "sacks": {"COBBLESTONE": 640, "REDSTONE": 10},
            },
            "collections": {"COBBLESTONE": 5},
        }
        items_by_id = {
            "COBBLESTONE_RING": {
                "name": "Cobblestone Ring",
                "category": "ACCESSORY",
                "tier": "UNCOMMON",
            },
            "REDSTONE_TALISMAN": {
                "name": "Redstone Talisman",
                "category": "ACCESSORY",
                "tier": "COMMON",
            },
            "CAMPFIRE_TALISMAN_1": {
                "name": "Campfire Initiate Badge",
                "category": "ACCESSORY",
                "tier": "COMMON",
                "soulbound": "COOP",
            },
            "CRAB_HAT": {
                "name": "Crab Hat of Celebration",
                "category": "ACCESSORY",
                "tier": "COMMON",
            },
        }
        catalog = {
            "crafting": {
                "ENCHANTED_COBBLESTONE": {"inputs": [("COBBLESTONE", 160)]},
                "COBBLESTONE_RING": {"inputs": [("ENCHANTED_COBBLESTONE", 4)]},
                "REDSTONE_TALISMAN": {"inputs": [("REDSTONE", 50)]},
            },
            "forge": [],
        }
        res = sb_opt.compute_missing_mp(
            detail,
            items_by_id,
            {"ignored_talisman": [], "talisman_upgrades": {}},
            sb_prices.MarketPrices(),
            catalog=catalog,
            ironman=True,
        )
        self.assertTrue(res["ironman"])
        craftable_ids = [c["id"] for c in res["craftable"]]
        self.assertEqual(craftable_ids, ["COBBLESTONE_RING", "REDSTONE_TALISMAN"])
        self.assertTrue(res["craftable"][0]["ready_to_craft"])
        self.assertFalse(res["craftable"][1]["ready_to_craft"])
        self.assertEqual(res["craftable"][1]["total_missing_count"], 40)

        non_craft_ids = {c["id"] for c in res["non_craftable"]}
        self.assertEqual(non_craft_ids, {"CAMPFIRE_TALISMAN_1", "CRAB_HAT"})

        text = sb_opt.format_missing_mp(res)
        self.assertIn("[READY]", text)
        self.assertIn("[NON-CRAFTABLE / EVENT / NPC]", text)
        self.assertIn("sb_lookup.py wiki", text)
        self.assertNotIn("Coins/MP", text)
        self.assertNotIn("0-AH-supply", text)

    def test_missing_mp_ironman_credits_talisman_bag_and_deducts_intermediate_npc_coins(self):
        detail = {
            "meta": {"mode": "Ironman"},
            "gear": {
                "talisman_bag": [{"id": "SCARF_STUDIES", "count": 1}],
                "sacks": {"REFINED_MITHRIL": 1},
            },
        }
        items_by_id = {
            "SCARF_STUDIES": {
                "name": "Scarf's Studies",
                "category": "ACCESSORY",
                "tier": "RARE",
            },
            "SCARF_THESIS": {
                "name": "Scarf's Thesis",
                "category": "ACCESSORY",
                "tier": "EPIC",
            },
            "MITHRIL_RING": {
                "name": "Mithril Ring",
                "category": "ACCESSORY",
                "tier": "RARE",
            },
        }
        catalog = {
            "crafting": {
                "SCARF_THESIS": {"inputs": [("SCARF_STUDIES", 4)]},
                "MITHRIL_RING": {"inputs": [("REFINED_MITHRIL", 1)]},
            },
            "forge": [
                {
                    "output_id": "REFINED_MITHRIL",
                    "count": 1,
                    "duration": 3600,
                    "inputs": [("MITHRIL_ORE", 160), ("SKYBLOCK_COIN", 25000)],
                }
            ],
        }
        res = sb_opt.compute_missing_mp(
            detail,
            items_by_id,
            {"ignored_talisman": [], "talisman_upgrades": {"SCARF_STUDIES": ["SCARF_THESIS"]}},
            sb_prices.MarketPrices(),
            catalog=catalog,
            ironman=True,
        )
        by_id = {c["id"]: c for c in res["craftable"]}
        # Owning REFINED_MITHRIL in sacks means MITHRIL_RING needs 0 mats AND 0 missing NPC coins
        self.assertTrue(by_id["MITHRIL_RING"]["ready_to_craft"])
        self.assertEqual(by_id["MITHRIL_RING"]["npc_coins"], 0.0)
        # Owning SCARF_STUDIES in talisman_bag credits 1 toward SCARF_THESIS (needs 3 instead of 4)
        self.assertEqual(by_id["SCARF_THESIS"]["missing_materials"], {"SCARF_STUDIES": 3})
        self.assertEqual(by_id["SCARF_THESIS"]["total_missing_count"], 3)

    def test_cheapest_minions_ironman_vs_normal(self):
        detail = {
            "meta": {"mode": "Ironman"},
            "minions": {"unique_crafted": 0, "next_slot_at": 5, "to_next_slot": 2, "by_type": {}},
            "gear": {
                "sacks": {"COBBLESTONE": 2000},
                "inventory": [],
                "ender_chest": [],
                "personal_vault": [],
                "backpacks": {},
            },
            "collections": {"COBBLESTONE": 5, "DIAMOND": 5},
        }
        catalog = {
            "crafting": {
                "ENCHANTED_COBBLESTONE": {"inputs": [("COBBLESTONE", 160)]},
            },
            "forge": [],
            "minions": {
                "COBBLESTONE_GENERATOR": {
                    1: {
                        "id": "COBBLESTONE_GENERATOR_1",
                        "name": "Cobblestone Minion I",
                        "tier": 1,
                        "inputs": [("ENCHANTED_COBBLESTONE", 8)],
                        "requires_prev": None,
                    }
                },
                "DIAMOND_GENERATOR": {
                    1: {
                        "id": "DIAMOND_GENERATOR_1",
                        "name": "Diamond Minion I",
                        "tier": 1,
                        "inputs": [("DIAMOND", 80), ("SKYBLOCK_COIN", 500)],
                        "requires_prev": None,
                    }
                },
            },
        }
        placed = [{"name": "Diamond Minion I", "pos": [10, 70, -5]}]
        prices = _make_prices()

        # Normal mode unchanged: Diamond (80 * 8 = 640c) < Cobblestone (1280 * 4 = 5120c), preserves "top"
        res_norm = sb_opt.compute_cheapest_minions(
            detail, catalog, prices, top=5, placed_minions=placed, ironman=False
        )
        self.assertEqual(res_norm["top"], 5)
        self.assertEqual(res_norm["candidates"][0]["minion_type"], "DIAMOND")

        # Ironman mode: Cobblestone needs 0 remaining raw mats (2000 in sacks >= 1280) -> ranks first!
        res_iron = sb_opt.compute_cheapest_minions(
            detail, catalog, prices, placed_minions=placed, ironman=True
        )
        self.assertTrue(res_iron["ironman"])
        self.assertEqual(res_iron["candidates"][0]["minion_type"], "COBBLESTONE")
        self.assertTrue(res_iron["candidates"][0]["ready_to_craft"])
        self.assertEqual(res_iron["candidates"][0]["missing_raw_count"], 0)
        self.assertEqual(res_iron["candidates"][1]["npc_coins"], 500.0)
        self.assertIn("10, 70, -5", res_iron["candidates"][1]["owned_location"])

        text = sb_opt.format_cheapest_minions(res_iron)
        self.assertIn("IRONMAN", text)
        self.assertIn("[READY]", text)
        self.assertIn("10, 70, -5", text)
        self.assertIn("Unlock:", text)
        self.assertNotIn("Need Buy:", text)

    def test_forge_profit_ironman_no_coin_flipping_and_raw_mats(self):
        detail = {
            "meta": {"mode": "Ironman"},
            "hotm": {"tier": 5, "nodes": {"forge_time": 10}},  # 15% reduction
            "gear": {"sacks": {"MITHRIL_ORE": 1000}},
        }
        catalog = {
            "crafting": {"ENCHANTED_MITHRIL": {"inputs": [("MITHRIL_ORE", 160)]}},
            "forge": [
                {
                    "output_id": "REFINED_MITHRIL",
                    "name": "Refined Mithril",
                    "count": 1,
                    "duration": 3600,
                    "inputs": [("ENCHANTED_MITHRIL", 10)],
                    "hotm_req": 3,
                },
                {
                    "output_id": "REFINED_TITANIUM",
                    "name": "Refined Titanium",
                    "count": 1,
                    "duration": 7200,
                    "inputs": [("TITANIUM_ORE", 100), ("SKYBLOCK_COIN", 5000)],
                    "hotm_req": 4,
                },
            ],
        }
        res = sb_opt.compute_forge_profit(detail, catalog, _make_prices(), ironman=True)
        self.assertTrue(res["ironman"])
        self.assertEqual(len(res["recipes"]), 2)
        by_id = {r["output_id"]: r for r in res["recipes"]}
        self.assertEqual(by_id["REFINED_MITHRIL"]["raw_materials"], {"MITHRIL_ORE": 1600})
        self.assertEqual(by_id["REFINED_MITHRIL"]["missing_materials"], {"MITHRIL_ORE": 600})
        self.assertAlmostEqual(by_id["REFINED_MITHRIL"]["adj_hours"], 0.85, places=3)

        text = sb_opt.format_forge_profit(res)
        self.assertIn("AH/BZ flipping disabled on Ironman", text)
        self.assertNotIn("Profit/hr", text)
        self.assertNotIn("All-Slots/hr", text)
        self.assertIn("MITHRIL_ORE", text)

    def test_forge_ironman_deducts_intermediate_npc_coins(self):
        detail = {
            "meta": {"mode": "Ironman"},
            "hotm": {"tier": 5, "nodes": {}},
            "gear": {"sacks": {"REFINED_MITHRIL": 1}},
        }
        catalog = {
            "crafting": {},
            "forge": [
                {
                    "output_id": "REFINED_MITHRIL",
                    "name": "Refined Mithril",
                    "count": 1,
                    "duration": 3600,
                    "inputs": [("MITHRIL_ORE", 160), ("SKYBLOCK_COIN", 10000)],
                    "hotm_req": 2,
                },
                {
                    "output_id": "MITHRIL_PLATE",
                    "name": "Mithril Plate",
                    "count": 1,
                    "duration": 7200,
                    "inputs": [("REFINED_MITHRIL", 1), ("GOLDEN_PLATE", 1)],
                    "hotm_req": 3,
                },
            ],
        }
        res = sb_opt.compute_forge_profit(detail, catalog, sb_prices.MarketPrices(), ironman=True)
        by_id = {r["output_id"]: r for r in res["recipes"]}
        self.assertEqual(by_id["MITHRIL_PLATE"]["missing_materials"], {"GOLDEN_PLATE": 1})
        self.assertEqual(by_id["MITHRIL_PLATE"]["npc_coins"], 0.0)

    def test_bits_roi_ironman_special_bz_cookie_and_utility_table(self):
        catalog = [
            {"result_id": "DYE_PURE_BLACK", "result_qty": 1, "bits_cost": 250000, "extra_costs": []},
            {"result_id": "GOD_POTION_2", "result_qty": 1, "bits_cost": 1500, "extra_costs": []},
            {"result_id": "KISMET_FEATHER", "result_qty": 1, "bits_cost": 1350, "extra_costs": []},
            {"result_id": "BITS_TALISMAN", "result_qty": 1, "bits_cost": 15000, "extra_costs": []},
        ]
        res = sb_bits.compute_bits_roi(
            _make_prices(),
            catalog,
            fame_rank="CITIZEN",  # 1.2x -> 5760 Bits
            community_center={"bits_available": 2000},
            ironman=True,
        )
        self.assertTrue(res["ironman"])
        self.assertEqual(res["bits_per_cookie"], 5760)
        self.assertEqual(res["cookie_cost"], 10_000_000.0)
        ids = [r["item_id"] for r in res["rows"]]
        self.assertNotIn("DYE_PURE_BLACK", ids)
        self.assertIn("GOD_POTION_2", ids)
        self.assertIn("BITS_TALISMAN", ids)

        text = sb_bits.format_bits_roi(res)
        self.assertIn("Special Bazaar Booster Cookie", text)
        self.assertIn("CAN BUY", text)
        self.assertIn("Need 13,000 more Bits", text)
        self.assertNotIn("Coins/Bit", text)

    def test_cheapest_attributes_ironman_surfaces_free_in_box_first(self):
        detail = {"leveling": {"skills": {"hunting": {"level": 20}}}}
        shards_catalog = {
            "attribute_levelling": {
                "COMMON": [1, 3, 5],
                "EPIC": [1, 1, 2],
            },
            "attributes": [
                {
                    "shardId": "C1",
                    "displayName": "Grove",
                    "bazaarName": "SHARD_GROVE",
                    "rarity": "COMMON",
                    "alignment": "Forest",
                },
                {
                    "shardId": "E26",
                    "displayName": "Shellwise",
                    "bazaarName": "SHARD_SHELLWISE",
                    "rarity": "EPIC",
                    "alignment": "Water",
                },
            ],
        }
        user_attrs = {
            "C1": {"owned": 0, "syphoned": 0},
            "E26": {"owned": 2, "syphoned": 0},  # Lv1 (1) + Lv2 (1) FREE IN BOX!
        }
        res = sb_opt.compute_cheapest_attributes(
            detail, shards_catalog, user_attrs, _make_prices(), ironman=True
        )
        self.assertTrue(res["ironman"])
        self.assertEqual(res["steps"][0]["shard_id"], "E26")
        self.assertTrue(res["steps"][0]["free_in_box"])
        self.assertEqual(res["steps"][1]["shard_id"], "E26")
        self.assertTrue(res["steps"][1]["free_in_box"])

        text = sb_opt.format_cheapest_attributes(res)
        self.assertIn("FREE IN BOX", text)
        self.assertNotIn("200.0k", text)
        self.assertNotIn("500.0k", text)

    def test_shard_plan_ironman_surfaces_free_in_box_and_omits_coins(self):
        detail = {"leveling": {"skills": {"hunting": {"level": 20}}}}
        shards_catalog = {
            "attribute_levelling": {
                "COMMON": [1, 3, 5, 6, 7],
                "EPIC": [1, 1, 2, 2, 3],
            },
            "attributes": [
                {
                    "shardId": "E51",
                    "displayName": "Bonzo",
                    "bazaarName": "SHARD_BONZO",
                    "abilityName": "Catacombs Explorer",
                    "rarity": "EPIC",
                    "alignment": "Combat",
                },
                {
                    "shardId": "C99",
                    "displayName": "Fleet",
                    "bazaarName": "SHARD_FLEET",
                    "abilityName": "Grants +1 Speed",
                    "rarity": "COMMON",
                    "alignment": "Forest",
                },
            ],
        }
        lore_map = {
            "e51": {"ability": "Catacombs Explorer I", "effect": "Grants +1% Catacombs XP."},
            "c99": {"ability": "Speed I", "effect": "Grants +1 Speed in dungeons."},
        }
        user_attrs = {
            "E51": {"owned": 0, "syphoned": 0},
            "C99": {"owned": 25, "syphoned": 0},  # FREE IN BOX to target 5!
        }
        res = sb_shards.compute_shard_plan(
            detail,
            shards_catalog,
            user_attrs,
            _make_prices(),
            content="f7",
            lore_map=lore_map,
            target_level=5,
            ironman=True,
        )
        self.assertTrue(res["ironman"])
        self.assertEqual(res["items"][0]["shard_id"], "C99")
        self.assertEqual(res["items"][0]["target"]["affordability"], "FREE IN BOX")

        text = sb_shards.format_shard_plan(res)
        self.assertIn("FREE IN BOX", text)
        self.assertIn("IRONMAN", text)
        self.assertNotIn("CHEAP", text)
        self.assertNotIn("HEAVY", text)
        self.assertNotIn("800.0k", text)


class TestCLIModeWiring(unittest.TestCase):
    def test_cli_mode_auto_stranded_and_explicit_ironman_bits(self):
        detail = {"meta": {"mode": "Stranded"}}
        catalog = [
            {"result_id": "GOD_POTION_2", "result_qty": 1, "bits_cost": 1500, "extra_costs": []},
        ]
        out = io.StringIO()
        with (
            mock.patch.object(
                sb_opt,
                "_load_runtime_context",
                return_value=(detail, {}, _make_prices(), None, None),
            ),
            mock.patch.object(sb_bits, "load_bits_shop_catalog", return_value=(catalog, False)),
            mock.patch.object(sb_bits, "load_fame_ranks", return_value=sb_bits.DEFAULT_FAME_RANKS),
            mock.patch.object(sb_prices, "load_attribute_shards", return_value={}),
            mock.patch.object(sb_prices, "load_hypixel_items", return_value={}),
            contextlib.redirect_stdout(out),
        ):
            rc = sb_opt.main(["bits-roi", "--mode", "auto", "--top", "5"])
        self.assertEqual(rc, 0)
        text = out.getvalue()
        self.assertIn("Stranded was declared End-of-Life", text)
        self.assertIn("Special Bazaar Booster Cookie", text)

        # Explicit --mode normal overrides Stranded profile
        out2 = io.StringIO()
        with (
            mock.patch.object(
                sb_opt,
                "_load_runtime_context",
                return_value=(detail, {}, _make_prices(), None, None),
            ),
            mock.patch.object(sb_bits, "load_bits_shop_catalog", return_value=(catalog, False)),
            mock.patch.object(sb_bits, "load_fame_ranks", return_value=sb_bits.DEFAULT_FAME_RANKS),
            mock.patch.object(sb_prices, "load_attribute_shards", return_value={}),
            mock.patch.object(sb_prices, "load_hypixel_items", return_value={}),
            contextlib.redirect_stdout(out2),
        ):
            rc2 = sb_opt.main(["bits-roi", "--mode", "normal", "--top", "5"])
        self.assertEqual(rc2, 0)
        self.assertIn("Coins/Bit", out2.getvalue())

    def test_cli_auto_ironman_skips_load_market_prices_for_sbxp_pets_essence(self):
        import json
        import tempfile

        for prof_mode in ("ironman", "stranded", "bingo"):
            detail = {
                "meta": {"uuid": "u1", "profile_name": "Kiwi", "mode": prof_mode},
                "misc": {"fairy_souls": 290},
                "leveling": {"highest_pet_score": 0},
                "pets": {"pet_score": 0, "list": [], "sacrificed_pets": []},
                "minions": {"unique_crafted": 0, "to_next_slot": 5, "by_type": {}},
                "museum": {"enabled": True, "items": {}},
                "essence": {"balances": {"WITHER": 50}, "perks": {}},
                "bestiary": {"kills": {}},
                "gear": {},
            }
            with tempfile.TemporaryDirectory() as tmp:
                tmp_path = Path(tmp)
                detail_path = tmp_path / "profile_detail.json"
                detail_path.write_text(json.dumps(detail), encoding="utf-8")
                with (
                    mock.patch.object(sb_opt.sb_sync, "DETAIL_PATH", detail_path),
                    mock.patch.object(sb_opt, "_load_config_dict", return_value={}),
                    mock.patch.object(sb_opt.mc_local, "get_mc_instance_dir", return_value=None),
                    mock.patch.object(sb_prices, "load_market_prices", side_effect=AssertionError(f"should not load prices for {prof_mode}")),
                    mock.patch.object(sb_prices, "load_hypixel_items", return_value={}),
                    mock.patch.object(sb_prices, "load_neu_misc", return_value={}),
                    mock.patch.object(sb_prices, "load_recipe_catalog", return_value={"minions": {}, "crafting": {}}),
                    mock.patch.object(sb_prices, "load_attribute_shards", return_value={"attributes": []}),
                    mock.patch.object(sb_opt.sb_pets, "load_pet_catalog", return_value=([], False)),
                    mock.patch.object(sb_opt.sb_pets, "load_pet_leveling_constants", return_value=({}, False)),
                    mock.patch.object(sb_opt.sb_essence, "load_essence_shops_catalog", return_value=({"ESSENCE_WITHER": {"p1": {"name": "P1", "costs": [50]}}}, False)),
                    mock.patch.object(sb_opt.sb_bestiary, "load_bestiary_catalog", return_value=({}, False)),
                ):
                    for cmd in (["cheapest-sbxp"], ["cheapest-pets"], ["essence-shop"]):
                        buf = io.StringIO()
                        with contextlib.redirect_stdout(buf):
                            rc = sb_opt.main(cmd)
                        self.assertEqual(rc, 0, f"{cmd} failed for {prof_mode}")
                        self.assertIn("IRONMAN", buf.getvalue())

        # Explicit --mode normal DOES load market prices even on ironman detail
        detail_im = {"meta": {"uuid": "u1", "profile_name": "Kiwi", "mode": "ironman"}, "pets": {"list": []}}
        with tempfile.TemporaryDirectory() as tmp:
            detail_path = Path(tmp) / "profile_detail.json"
            detail_path.write_text(json.dumps(detail_im), encoding="utf-8")
            with (
                mock.patch.object(sb_opt.sb_sync, "DETAIL_PATH", detail_path),
                mock.patch.object(sb_opt, "_load_config_dict", return_value={}),
                mock.patch.object(sb_opt.mc_local, "get_mc_instance_dir", return_value=None),
                mock.patch.object(sb_prices, "load_market_prices", return_value=sb_prices.MarketPrices()) as m_prices,
                mock.patch.object(sb_opt.sb_pets, "load_pet_catalog", return_value=([], False)),
                mock.patch.object(sb_opt.sb_pets, "load_pet_leveling_constants", return_value=({}, False)),
            ):
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    rc = sb_opt.main(["cheapest-pets", "--mode", "normal"])
                self.assertEqual(rc, 0)
                m_prices.assert_called_once()


if __name__ == "__main__":
    unittest.main()
