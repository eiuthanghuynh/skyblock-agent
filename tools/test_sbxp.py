#!/usr/bin/env python3
"""Unit and CLI integration tests for tools/sb_sbxp.py and sb_opt.py cheapest-sbxp."""

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import sb_constants  # noqa: E402
import sb_opt  # noqa: E402
import sb_prices  # noqa: E402
import sb_sbxp  # noqa: E402


class TestCheapestSbxp(unittest.TestCase):
    def test_free_vs_coin_separation_and_budget_isolation(self):
        detail = {
            "misc": {"fairy_souls": 292},  # needs 3 more for next 5-soul exchange (+10 XP)
            "leveling": {"highest_pet_score": 20},
            "pets": {"pet_score": 20},
        }
        museum_res = {
            "museum_enabled": True,
            "items": [
                {
                    "id": "ASPECT_OF_THE_END",
                    "name": "Aspect of the End",
                    "category": "WEAPONS",
                    "xp": 5,
                    "value": 300_000.0,
                    "value_is_estimated": False,
                    "high_value": False,
                    "locations": ["ender_chest"],
                },
                {
                    "id": "HYPERION",
                    "name": "Hyperion",
                    "category": "WEAPONS",
                    "xp": 15,
                    "value": 1_500_000_000.0,
                    "value_is_estimated": False,
                    "high_value": True,
                    "locations": ["inventory"],
                },
            ],
            "armor_sets": [
                {
                    "set_id": "LAPIS_ARMOR",
                    "category": "ARMOR",
                    "xp": 8,
                    "owned_pieces": ["LAPIS_ARMOR_HELMET", "LAPIS_ARMOR_CHESTPLATE", "LAPIS_ARMOR_LEGGINGS", "LAPIS_ARMOR_BOOTS"],
                    "missing_pieces": [],
                    "total_pieces": 4,
                    "complete": True,
                    "value": 50_000.0,
                    "value_is_estimated": False,
                    "high_value": False,
                    "locations": ["wardrobe"],
                }
            ],
            "total_ready_xp": 28,
        }
        bestiary_res = {
            "current_milestone": 12,
            "tiers_to_next_milestone": 4,
            "milestones_to_next_sb_xp": 8,
            "families": [
                {"name": "Zombie", "island_name": "Hub", "current_tier": 4, "max_tier": 25, "kills": 95, "next_tier_threshold": 100, "kills_to_next_tier": 5, "is_maxed": False},
                {"name": "Skeleton", "island_name": "Spider's Den", "current_tier": 3, "max_tier": 25, "kills": 90, "next_tier_threshold": 100, "kills_to_next_tier": 10, "is_maxed": False},
                {"name": "Spider", "island_name": "Spider's Den", "current_tier": 2, "max_tier": 25, "kills": 85, "next_tier_threshold": 100, "kills_to_next_tier": 15, "is_maxed": False},
                {"name": "Enderman", "island_name": "The End", "current_tier": 5, "max_tier": 25, "kills": 80, "next_tier_threshold": 100, "kills_to_next_tier": 20, "is_maxed": False},
                {"name": "Slime", "island_name": "Deep Caverns", "current_tier": 1, "max_tier": 25, "kills": 75, "next_tier_threshold": 100, "kills_to_next_tier": 25, "is_maxed": False},
                {"name": "Blaze", "island_name": "Crimson Isle", "current_tier": 1, "max_tier": 25, "kills": 70, "next_tier_threshold": 100, "kills_to_next_tier": 30, "is_maxed": False},
                {"name": "Cow", "island_name": "Barn", "current_tier": 10, "max_tier": 10, "kills": 1000, "next_tier_threshold": None, "kills_to_next_tier": 0, "is_maxed": True},
            ],
        }
        attributes_res = {
            "steps": [
                {"shard_id": "C1", "name": "Free Shard", "rarity": "COMMON", "from_level": 0, "to_level": 1, "xp": 1, "buy_shards": 0, "owned_used": 1, "step_cost": 0.0, "free": True},
                {"shard_id": "C2", "name": "Paid Shard", "rarity": "COMMON", "from_level": 0, "to_level": 1, "xp": 1, "buy_shards": 1, "owned_used": 0, "step_cost": 50_000.0, "free": False},
            ]
        }
        essence_res = {
            "steps": [
                {"shop_id": "ESSENCE_WITHER", "shop_name": "Wither", "perk_id": "p_free", "perk_name": "Free Perk", "from_level": 0, "to_level": 1, "essence_cost": 50, "owned_essence_used": 50, "missing_essence": 0, "bz_cost": 50_000.0, "net_buy_cost": 0.0, "sb_xp": 2, "coins_per_sb_xp": 25_000.0},
                {"shop_id": "ESSENCE_DRAGON", "shop_name": "Dragon", "perk_id": "p_paid", "perk_name": "Paid Perk", "from_level": 0, "to_level": 1, "essence_cost": 100, "owned_essence_used": 0, "missing_essence": 100, "bz_cost": 200_000.0, "net_buy_cost": 200_000.0, "sb_xp": 2, "coins_per_sb_xp": 100_000.0},
            ]
        }
        missing_mp_res = {
            "buyable": [
                {"id": "ZOMBIE_RING", "name": "Zombie Ring", "tier": "UNCOMMON", "delta_mp": 5, "cost": 100_000.0, "coins_per_mp": 20_000.0, "price_source": "ah", "low_liquidity": False},
            ]
        }

        res = sb_sbxp.compute_cheapest_sbxp(
            detail=detail,
            missing_mp_res=missing_mp_res,
            museum_res=museum_res,
            attributes_res=attributes_res,
            essence_res=essence_res,
            bestiary_res=bestiary_res,
            budget=100_000.0,
            top=20,
        )

        free = res["free_opportunities"]
        # Museum: 2 items + 1 complete set, high value flagged
        self.assertEqual(len(free["museum"]), 3)
        hyp = next(m for m in free["museum"] if m["id"] == "HYPERION")
        self.assertTrue(hyp["high_value"])
        self.assertEqual(hyp["sb_xp"], 15)
        # Fairy souls: 292 -> needs 3 for +10 SB XP
        self.assertIsNotNone(free["fairy_souls"])
        self.assertEqual(free["fairy_souls"]["souls_needed"], 3)
        self.assertEqual(free["fairy_souls"]["sb_xp"], 10)
        # Bestiary: top 5 quickest non-maxed (Blaze & maxed Cow excluded)
        self.assertEqual([b["name"] for b in free["bestiary"]], ["Zombie", "Skeleton", "Spider", "Enderman", "Slime"])
        # Free attributes & free essence
        self.assertEqual(len(free["attributes"]), 1)
        self.assertEqual(free["attributes"][0]["shard_id"], "C1")
        self.assertEqual(len(free["essence"]), 1)
        self.assertEqual(free["essence"][0]["perk_id"], "p_free")

        # Coin opportunities must NEVER contain cost == 0 or net_buy_cost == 0 items
        for item in res["coin_opportunities"]:
            self.assertGreater(item["cost"], 0.0)
            self.assertGreater(item["effective_sb_xp"], 0)
        coin_ids = {item["id"] for item in res["coin_opportunities"]}
        self.assertNotIn("C1", coin_ids)
        self.assertNotIn("p_free", coin_ids)

        # Budget 100k picks ZOMBIE_RING (100k, +5 XP, 20k/XP) and NOT C2 (50k) or p_paid (200k)
        self.assertEqual(res["budget_used"], 100_000.0)
        self.assertEqual(res["budget_remaining"], 0.0)
        self.assertEqual(res["budget_sb_xp_gained"], 5)

        out = sb_sbxp.format_cheapest_sbxp(res)
        self.assertIn("Immediate Free / Already-Owned SB XP", out)
        self.assertIn("Coin-Buyable SB XP", out)
        self.assertIn("HIGH VALUE", out)

    def test_fairy_souls_maxed_at_295(self):
        res = sb_sbxp.compute_cheapest_sbxp(detail={"misc": {"fairy_souls": 295}})
        self.assertIsNone(res["free_opportunities"]["fairy_souls"])

    def test_cross_system_ranking_all_five_systems_and_minion_tier_xp(self):
        detail = {
            "leveling": {"highest_pet_score": 50},
            "pets": {"pet_score": 50},
        }
        missing_mp_res = {
            "buyable": [
                {"id": "ACC_A", "name": "Acc A", "tier": "RARE", "delta_mp": 8, "cost": 80_000.0, "coins_per_mp": 10_000.0},
            ]
        }
        minions_res = {
            "candidates": [
                {"id": "WHEAT_GENERATOR_7", "name": "Wheat Minion VII", "minion_type": "WHEAT", "tier": 7, "step_cost": 30_000.0, "sb_xp": sb_constants.MINION_TIER_SB_XP[7]},
                {"id": "WHEAT_GENERATOR_11", "name": "Wheat Minion XI", "minion_type": "WHEAT", "tier": 11, "step_cost": 60_000.0, "sb_xp": sb_constants.MINION_TIER_SB_XP[11]},
                {"id": "WHEAT_GENERATOR_12", "name": "Wheat Minion XII", "minion_type": "WHEAT", "tier": 12, "step_cost": 96_000.0, "sb_xp": sb_constants.MINION_TIER_SB_XP[12]},
            ]
        }
        attributes_res = {
            "steps": [
                {"shard_id": "S1", "name": "Attr One", "rarity": "COMMON", "from_level": 0, "to_level": 1, "xp": 1, "buy_shards": 1, "step_cost": 2_000.0, "free": False},
            ]
        }
        pets_res = {
            "current_pet_score": 50,
            "rows": [
                {"pet_id": "BEE", "family": "BEE", "display_name": "Bee", "rarity": "UNCOMMON", "delta_score": 2, "delta_sb_xp": 6, "price": 18_000.0, "coins_per_score": 9_000.0, "source": "ah"},
            ],
        }
        essence_res = {
            "steps": [
                {"shop_id": "ESSENCE_WITHER", "shop_name": "Wither", "perk_id": "boss_luck", "perk_name": "Boss Luck", "from_level": 4, "to_level": 5, "essence_cost": 100, "owned_essence_used": 20, "missing_essence": 80, "bz_cost": 56_000.0, "net_buy_cost": 44_800.0, "sb_xp": 7, "coins_per_sb_xp": 8_000.0},
            ]
        }

        res = sb_sbxp.compute_cheapest_sbxp(
            detail=detail,
            missing_mp_res=missing_mp_res,
            minions_res=minions_res,
            attributes_res=attributes_res,
            pets_res=pets_res,
            essence_res=essence_res,
            top=0,
        )
        items = res["coin_opportunities"]
        # Expected coins/SB XP:
        # 1. Attr One: 2,000 / 1 = 2,000
        # 2. Bee UNCOMMON: 18,000 / (2*3=6) = 3,000
        # 3. Wheat Minion XII: 96,000 / 24 = 4,000
        # 4. Wheat Minion XI: 60,000 / 12 = 5,000
        # 5. Essence Boss Luck: 56,000 / 7 = 8,000 (uses gross bz_cost)
        # 6. Acc A: 80,000 / 8 = 10,000
        # 7. Wheat Minion VII: 30,000 / 2 = 15,000
        ordered_ids = [i["id"] for i in items]
        self.assertEqual(
            ordered_ids,
            [
                "S1",
                "BEE:UNCOMMON",
                "WHEAT_GENERATOR_12",
                "WHEAT_GENERATOR_11",
                "ESSENCE_WITHER:boss_luck:5",
                "ACC_A",
                "WHEAT_GENERATOR_7",
            ],
        )
        self.assertEqual([i["effective_sb_xp"] for i in items], [1, 6, 24, 12, 7, 8, 2])
        self.assertEqual([i["coins_per_sb_xp"] for i in items], [2000.0, 3000.0, 4000.0, 5000.0, 8000.0, 10000.0, 15000.0])

    def test_highest_pet_score_deficit_guard(self):
        detail = {
            "leveling": {"highest_pet_score": 35},
            "pets": {"pet_score": 30},
        }
        pets_res = {
            "current_pet_score": 30,
            "highest_pet_score": 35,
            "rows": [
                # Cheapest per score: +3 score -> entirely absorbed by 5-pt deficit (0 effective SB XP!)
                {"pet_id": "PET_A", "family": "PET_A", "display_name": "Pet A", "rarity": "RARE", "delta_score": 3, "delta_sb_xp": 9, "price": 30_000.0, "coins_per_score": 10_000.0, "source": "ah"},
                # Next cheapest: +4 score -> 2 absorbed, 2 effective -> 6 effective SB XP at 80k/6 = 13,333.33
                {"pet_id": "PET_B", "family": "PET_B", "display_name": "Pet B", "rarity": "EPIC", "delta_score": 4, "delta_sb_xp": 12, "price": 80_000.0, "coins_per_score": 20_000.0, "source": "ah"},
                # Next: +5 score -> 0 absorbed, 5 effective -> 15 effective SB XP at 150k/15 = 10,000
                {"pet_id": "PET_C", "family": "PET_C", "display_name": "Pet C", "rarity": "LEGENDARY", "delta_score": 5, "delta_sb_xp": 15, "price": 150_000.0, "coins_per_score": 30_000.0, "source": "ah"},
            ],
        }
        res = sb_sbxp.compute_cheapest_sbxp(detail=detail, pets_res=pets_res, top=20)
        self.assertIsNotNone(res["pet_score_warning"])
        self.assertIn("30", res["pet_score_warning"])
        self.assertIn("35", res["pet_score_warning"])
        self.assertEqual(res["pet_score_deficit"], 5)
        self.assertEqual(len(res["deficit_excluded_pets"]), 1)
        self.assertEqual(res["deficit_excluded_pets"][0]["pet_id"], "PET_A")

        coin_ids = [c["id"] for c in res["coin_opportunities"]]
        self.assertNotIn("PET_A:RARE", coin_ids)
        # PET_C (10k/XP) ranks before PET_B (18.33k/XP after 30k prereq bundling)
        self.assertEqual(coin_ids, ["PET_C:LEGENDARY", "PET_B:EPIC"])
        pet_b = next(c for c in res["coin_opportunities"] if c["id"] == "PET_B:EPIC")
        self.assertEqual(pet_b["effective_sb_xp"], 6)
        self.assertEqual(pet_b["raw_sb_xp"], 12)
        self.assertEqual(pet_b["cost"], 110_000.0)
        self.assertAlmostEqual(pet_b["coins_per_sb_xp"], 110_000.0 / 6.0)

        out = sb_sbxp.format_cheapest_sbxp(res)
        self.assertIn("30", out)
        self.assertIn("35", out)

    def test_pet_score_deficit_prereq_cost_blocks_false_budget_xp(self):
        detail = {
            "leveling": {"highest_pet_score": 35},
            "pets": {"pet_score": 30},
        }
        pets_res = {
            "current_pet_score": 30,
            "highest_pet_score": 35,
            "rows": [
                {"pet_id": "PET_A", "family": "PET_A", "display_name": "Pet A", "rarity": "LEGENDARY", "delta_score": 5, "delta_sb_xp": 15, "price": 500_000.0, "coins_per_score": 100_000.0, "source": "ah"},
                {"pet_id": "PET_B", "family": "PET_B", "display_name": "Pet B", "rarity": "LEGENDARY", "delta_score": 5, "delta_sb_xp": 15, "price": 600_000.0, "coins_per_score": 120_000.0, "source": "ah"},
                {"pet_id": "PET_C", "family": "PET_C", "display_name": "Pet C", "rarity": "LEGENDARY", "delta_score": 5, "delta_sb_xp": 15, "price": 600_000.0, "coins_per_score": 120_000.0, "source": "ah"},
            ],
        }
        # Budget 600k cannot pay 500k deficit + 600k PET_B -> must grant 0 SB XP!
        res_600 = sb_sbxp.compute_cheapest_sbxp(detail=detail, pets_res=pets_res, budget=600_000.0, top=20)
        self.assertEqual(res_600["budget_sb_xp_gained"], 0)
        self.assertEqual(res_600["coin_opportunities"], [])

        # Budget 1.1M affords PET_A (500k deficit prereq) + PET_B (600k) -> +15 SB XP
        res_1100 = sb_sbxp.compute_cheapest_sbxp(detail=detail, pets_res=pets_res, budget=1_100_000.0, top=20)
        self.assertEqual(res_1100["budget_sb_xp_gained"], 15)
        self.assertEqual(res_1100["budget_used"], 1_100_000.0)
        self.assertEqual([c["id"] for c in res_1100["coin_opportunities"]], ["PET_B:LEGENDARY"])

    def test_budget_enforces_prerequisite_order_for_minions_and_essence(self):
        detail = {"pets": {"pet_score": 10}, "leveling": {"highest_pet_score": 10}}
        minions_res = {
            "candidates": [
                {"id": "OAK_1", "name": "Oak Minion I", "minion_type": "OAK", "tier": 1, "step_cost": 100_000.0, "sb_xp": 1},
                {"id": "OAK_11", "name": "Oak Minion XI", "minion_type": "OAK", "tier": 11, "step_cost": 120_000.0, "sb_xp": 12},
                {"id": "OAK_12", "name": "Oak Minion XII", "minion_type": "OAK", "tier": 12, "step_cost": 120_000.0, "sb_xp": 24},
            ]
        }
        essence_res = {
            "steps": [
                {"shop_id": "ESSENCE_WITHER", "shop_name": "Wither", "perk_id": "boss_luck", "perk_name": "Boss Luck", "from_level": 0, "to_level": 1, "essence_cost": 50, "owned_essence_used": 0, "missing_essence": 50, "bz_cost": 50_000.0, "net_buy_cost": 50_000.0, "sb_xp": 2},
                {"shop_id": "ESSENCE_WITHER", "shop_name": "Wither", "perk_id": "boss_luck", "perk_name": "Boss Luck", "from_level": 1, "to_level": 2, "essence_cost": 20, "owned_essence_used": 0, "missing_essence": 20, "bz_cost": 20_000.0, "net_buy_cost": 20_000.0, "sb_xp": 3},
                {"shop_id": "ESSENCE_WITHER", "shop_name": "Wither", "perk_id": "boss_luck", "perk_name": "Boss Luck", "from_level": 2, "to_level": 3, "essence_cost": 30, "owned_essence_used": 0, "missing_essence": 30, "bz_cost": 30_000.0, "net_buy_cost": 30_000.0, "sb_xp": 4},
            ]
        }
        # Budget 150k: OAK chain costs 340k (>150k), Wither chain Lv 1-3 costs 100k (<=150k) -> must pick Wither 1,2,3 in order, never OAK_12 without OAK_1!
        res = sb_sbxp.compute_cheapest_sbxp(
            detail=detail, minions_res=minions_res, essence_res=essence_res, budget=150_000.0, top=0
        )
        picked_ids = [c["id"] for c in res["coin_opportunities"]]
        self.assertEqual(
            picked_ids,
            [
                "ESSENCE_WITHER:boss_luck:1",
                "ESSENCE_WITHER:boss_luck:2",
                "ESSENCE_WITHER:boss_luck:3",
            ],
        )

        # Budget 350k: OAK_1+OAK_11+OAK_12 (340k total, 37 XP) -> if budget=440k both full chains picked in tier order
        res_full = sb_sbxp.compute_cheapest_sbxp(
            detail=detail, minions_res=minions_res, essence_res=essence_res, budget=440_000.0, top=0
        )
        full_ids = [c["id"] for c in res_full["coin_opportunities"]]
        self.assertLess(full_ids.index("OAK_1"), full_ids.index("OAK_11"))
        self.assertLess(full_ids.index("OAK_11"), full_ids.index("OAK_12"))

    def test_net_buy_cost_deducted_from_budget_and_unverified_museum_excluded(self):
        detail = {"pets": {"pet_score": 10}, "leveling": {"highest_pet_score": 10}, "misc": {"fairy_souls": 295}}
        museum_res = {
            "museum_enabled": False,
            "items": [{"id": "AOTE", "name": "AOTE", "category": "WEAPONS", "xp": 15, "value": 100_000.0, "locations": ["inventory"]}],
            "armor_sets": [],
        }
        minions_res = {
            "candidates": [
                {"id": "OAK_1", "name": "Oak Minion I", "minion_type": "OAK", "tier": 1, "step_cost": 100_000.0, "net_buy_cost": 30_000.0, "sb_xp": 10},
            ]
        }
        essence_res = {
            "steps": [
                {"shop_id": "ESSENCE_WITHER", "shop_name": "Wither", "perk_id": "p1", "perk_name": "P1", "from_level": 0, "to_level": 1, "essence_cost": 100, "owned_essence_used": 60, "missing_essence": 40, "bz_cost": 100_000.0, "net_buy_cost": 40_000.0, "sb_xp": 10},
            ]
        }
        res = sb_sbxp.compute_cheapest_sbxp(
            detail=detail, museum_res=museum_res, minions_res=minions_res, essence_res=essence_res, budget=75_000.0, top=0
        )
        # Museum API OFF -> 15 XP excluded from total_guaranteed_free_sb_xp
        self.assertEqual(res["free_summary"]["museum_xp"], 15)
        self.assertEqual(res["free_summary"]["total_guaranteed_free_sb_xp"], 0)
        # Budget deducts net_buy_cost (30k + 40k = 70k <= 75k), while coins_per_sb_xp stays opportunity cost (10k/XP)
        self.assertEqual(res["budget_used"], 70_000.0)
        self.assertEqual(res["budget_remaining"], 5_000.0)
        self.assertEqual(res["budget_sb_xp_gained"], 20)
        for opp in res["coin_opportunities"]:
            self.assertEqual(opp["coins_per_sb_xp"], 10_000.0)
        out = sb_sbxp.format_cheapest_sbxp(res)
        self.assertIn("unverified", out.lower())

    def test_cheapest_sbxp_ironman_suppresses_coin_rankings_and_include_locked(self):
        detail = {"meta": {"mode": "ironman"}, "misc": {"fairy_souls": 290}, "pets": {"pet_score": 0}}
        attributes_res = {
            "include_locked": True,
            "steps": [
                {"shard_id": "C1", "name": "Free Shard", "rarity": "COMMON", "from_level": 0, "to_level": 1, "xp": 1, "free_in_box": True, "step_cost": None},
            ],
            "locked": [
                {"shard_id": "L1", "name": "Locked Shard", "rarity": "LEGENDARY", "from_level": 0, "to_level": 1, "xp": 1, "hunting_req": 20, "free_in_box": False},
            ],
            "locked_omitted_count": 0,
        }
        missing_mp_res = {
            "include_locked": True,
            "buyable": [{"id": "ACC", "name": "Acc", "tier": "RARE", "delta_mp": 5, "cost": 1000.0}],
            "locked": [{"id": "LOCKED_TAL", "name": "Locked Tal", "tier": "EPIC", "delta_mp": 10, "reason": "Slayer 6"}],
            "locked_omitted_count": 0,
        }
        res_im = sb_sbxp.compute_cheapest_sbxp(
            detail=detail,
            missing_mp_res=missing_mp_res,
            attributes_res=attributes_res,
            ironman=True,
        )
        self.assertTrue(res_im["ironman"])
        self.assertEqual(res_im["coin_opportunities"], [])
        self.assertEqual(len(res_im["free_opportunities"]["attributes"]), 1)
        self.assertEqual(res_im["locked_count"], 2)
        out = sb_sbxp.format_cheapest_sbxp(res_im)
        self.assertIn("IRONMAN", out)
        self.assertIn("Locked Shard", out)
        self.assertIn("Locked Tal", out)

    def test_global_greedy_budget_by_system_and_top_slicing(self):
        detail = {"pets": {"pet_score": 10}, "leveling": {"highest_pet_score": 10}}
        attributes_res = {
            "steps": [
                {"shard_id": "A1", "name": "Attr 1", "rarity": "COMMON", "from_level": 0, "to_level": 1, "xp": 1, "buy_shards": 1, "step_cost": 1_000.0, "free": False},
            ]
        }
        minions_res = {
            "candidates": [
                {"id": "OAK_11", "name": "Oak Minion XI", "minion_type": "OAK", "tier": 11, "step_cost": 24_000.0, "sb_xp": 12},
            ]
        }
        missing_mp_res = {
            "buyable": [
                {"id": "BIG_ACC", "name": "Big Acc", "tier": "LEGENDARY", "delta_mp": 16, "cost": 200_000.0, "coins_per_mp": 12_500.0},
                {"id": "TINY_ACC", "name": "Tiny Acc", "tier": "COMMON", "delta_mp": 3, "cost": 15_000.0, "coins_per_mp": 5_000.0},
            ]
        }
        # Sorted cpx: A1 (1k/xp, cost 1k), OAK_11 (2k/xp, cost 24k), TINY_ACC (5k/xp, cost 15k), BIG_ACC (12.5k/xp, cost 200k)
        # Budget 45k picks A1 (1k) + OAK_11 (24k) + TINY_ACC (15k) = 40k, +16 SB XP; skips BIG_ACC
        # top=1 slices displayed coin_opportunities to 1 item while preserving total_coin_opportunities=3 & by_system totals!
        res = sb_sbxp.compute_cheapest_sbxp(
            detail=detail,
            missing_mp_res=missing_mp_res,
            minions_res=minions_res,
            attributes_res=attributes_res,
            budget=45_000.0,
            top=1,
        )
        self.assertEqual(len(res["coin_opportunities"]), 1)
        self.assertEqual(res["coin_opportunities"][0]["id"], "A1")
        self.assertEqual(res["total_coin_opportunities"], 3)
        self.assertEqual(res["budget_used"], 40_000.0)
        self.assertEqual(res["budget_remaining"], 5_000.0)
        self.assertEqual(res["budget_sb_xp_gained"], 16)
        self.assertEqual(res["by_system"]["attributes"]["sb_xp"], 1)
        self.assertEqual(res["by_system"]["minions"]["sb_xp"], 12)
        self.assertEqual(res["by_system"]["accessories"]["sb_xp"], 3)

    def test_top_validation_value_error_and_cli_exit_2_without_loading_prices(self):
        with self.assertRaises(ValueError):
            sb_sbxp.compute_cheapest_sbxp(detail={}, top=-1)
        with self.assertRaises(ValueError):
            sb_sbxp.compute_cheapest_sbxp(detail={}, top=True)

        stderr_buf = io.StringIO()
        with (
            mock.patch.object(sb_opt, "_load_runtime_context") as m_ctx,
            mock.patch.object(sb_prices, "load_market_prices") as m_prices,
            redirect_stderr(stderr_buf),
        ):
            rc = sb_opt.main(["cheapest-sbxp", "--top", "-1"])
        self.assertEqual(rc, 2)
        m_ctx.assert_not_called()
        m_prices.assert_not_called()

    def test_compute_cheapest_minions_attaches_sb_xp_without_breaking_keys(self):
        detail = {
            "minions": {"unique_crafted": 1, "next_slot_at": 5, "to_next_slot": 4, "by_type": {"WHEAT": 6}},
            "collections_enabled": True,
            "collections": {"WHEAT": 1000},
            "collection_tiers": {"WHEAT": 5},
        }
        catalog = {
            "minions": {
                "WHEAT": {
                    7: {"id": "WHEAT_GENERATOR_7", "name": "Wheat Minion VII", "inputs": [("ENCHANTED_HAY_BLOCK", 1)]},
                    8: {"id": "WHEAT_GENERATOR_8", "name": "Wheat Minion VIII", "inputs": [("ENCHANTED_HAY_BLOCK", 2)]},
                    11: {"id": "WHEAT_GENERATOR_11", "name": "Wheat Minion XI", "inputs": [("ENCHANTED_HAY_BLOCK", 8)]},
                    12: {"id": "WHEAT_GENERATOR_12", "name": "Wheat Minion XII", "inputs": [("ENCHANTED_HAY_BLOCK", 16)]},
                }
            }
        }
        prices = sb_prices.MarketPrices(
            bazaar={"ENCHANTED_HAY_BLOCK": {"quick_status": {"buyPrice": 10_000.0, "sellPrice": 9_000.0}}}
        )
        res = sb_opt.compute_cheapest_minions(detail, catalog, prices)
        cands = res["candidates"]
        self.assertEqual([c["tier"] for c in cands], [7, 8, 11, 12])
        self.assertEqual([c["sb_xp"] for c in cands], [2, 3, 12, 24])
        for cand in cands:
            for key in ("id", "name", "minion_type", "tier", "step_cost", "net_buy_cost", "unlocked"):
                self.assertIn(key, cand)

    def test_cli_cheapest_sbxp_loads_catalogs_once_and_runs_end_to_end(self):
        detail = {
            "meta": {"uuid": "u1", "profile_name": "Kiwi"},
            "misc": {"fairy_souls": 290},
            "leveling": {"highest_pet_score": 10, "skills": {"hunting": {"level": 10}}},
            "pets": {"pet_score": 10, "list": []},
            "minions": {"unique_crafted": 0, "to_next_slot": 5, "by_type": {}},
            "museum": {"enabled": True, "items": {}},
            "essence": {"balances": {"WITHER": 50}, "perks": {}},
            "bestiary": {"kills": {"zombie": 1}},
        }
        prices = sb_prices.MarketPrices(
            bazaar={
                "ESSENCE_WITHER": {"quick_status": {"buyPrice": 1_000.0, "sellPrice": 900.0}},
                "ENCHANTED_WHEAT": {"quick_status": {"buyPrice": 500.0, "sellPrice": 400.0}},
            }
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            detail_path = Path(tmpdir) / "profile_detail.json"
            detail_path.write_text(json.dumps(detail), encoding="utf-8")
            stdout_buf = io.StringIO()
            with (
                mock.patch.object(sb_opt, "_load_runtime_context", return_value=(detail, {}, prices, [], None)),
                mock.patch.object(sb_prices, "load_hypixel_items", return_value={}) as m_items,
                mock.patch.object(sb_prices, "load_neu_misc", return_value={}) as m_misc,
                mock.patch.object(sb_prices, "load_recipe_catalog", return_value={"minions": {}, "crafting": {}}) as m_recipes,
                mock.patch.object(sb_prices, "load_attribute_shards", return_value={"attributes": []}) as m_shards,
                mock.patch.object(sb_opt.sb_pets, "load_pet_catalog", return_value=([], False)) as m_pets,
                mock.patch.object(sb_opt.sb_pets, "load_pet_leveling_constants", return_value=({}, False)) as m_pconst,
                mock.patch.object(sb_opt.sb_essence, "load_essence_shops_catalog", return_value=({
                    "ESSENCE_WITHER": {"p1": {"name": "Perk 1", "costs": [50, 100]}}
                }, False)) as m_ess,
                mock.patch.object(sb_opt.sb_bestiary, "load_bestiary_catalog", return_value=({
                    "brackets": {"1": [10, 50]},
                    "hub": {"name": "Hub", "mobs": [{"name": "Zombie", "mobs": ["zombie"], "bracket": 1, "cap": 50}]},
                }, False)) as m_best,
                redirect_stdout(stdout_buf),
            ):
                rc = sb_opt.main(["cheapest-sbxp", "--budget", "5M", "--top", "10"])

        self.assertEqual(rc, 0)
        m_items.assert_called_once()
        m_misc.assert_called_once()
        m_recipes.assert_called_once()
        m_shards.assert_called_once()
        m_pets.assert_called_once()
        m_pconst.assert_called_once()
        m_ess.assert_called_once()
        m_best.assert_called_once()
        output = stdout_buf.getvalue()
        self.assertIn("Immediate Free / Already-Owned SB XP", output)
        self.assertIn("Coin-Buyable SB XP", output)
        self.assertIn("Perk 1", output)
        self.assertIn("Zombie", output)

    def test_fossils_80_sbxp_free_vs_bz_and_ironman_no_double_count(self):
        detail = {
            "misc": {"fairy_souls": 295},
            "glacite": {
                "fossils_donated": ["HELIX", "CLAW_FOSSIL"],
                "corpses_looted": {},
                "mineshafts_entered": 5,
            },
            "gear": {
                "inventory": [
                    {"id": "SPINE_FOSSIL", "name": "Spine Fossil", "count": 1},
                ],
                "ender_chest": [],
                "personal_vault": [],
                "backpacks": {},
                "sacks": {},
            },
        }
        prices = sb_prices.MarketPrices(
            bazaar={
                "CLUBBED_FOSSIL": {"quick_status": {"buyPrice": 50_000.0, "sellPrice": 40_000.0}},
                "FOOTPRINT_FOSSIL": {"quick_status": {"buyPrice": 80_000.0, "sellPrice": 70_000.0}},
                "SPINE_FOSSIL": {"quick_status": {"buyPrice": 60_000.0, "sellPrice": 50_000.0}},
                "TUSK_FOSSIL": {"quick_status": {"buyPrice": 120_000.0, "sellPrice": 100_000.0}},
                "UGLY_FOSSIL": {"quick_status": {"buyPrice": 200_000.0, "sellPrice": 180_000.0}},
                "WEBBED_FOSSIL": {"quick_status": {"buyPrice": 300_000.0, "sellPrice": 250_000.0}},
            }
        )
        # Normal mode with budget 150k: SPINE_FOSSIL is already owned -> free (+10 SB XP),
        # never double-counted in coin_opportunities; budget picks CLUBBED (50k) + FOOTPRINT (80k) = 130k (+20 SB XP).
        res = sb_sbxp.compute_cheapest_sbxp(
            detail=detail,
            prices=prices,
            budget=150_000.0,
            top=0,
        )
        fsum = res["free_summary"]["fossils_summary"]
        self.assertEqual(fsum["donated_count"], 2)
        self.assertEqual(fsum["total_count"], 8)
        self.assertEqual(fsum["sb_xp_earned"], 20)
        self.assertEqual(fsum["sb_xp_remaining"], 60)
        self.assertEqual(fsum["sb_xp_total"], 80)
        self.assertEqual([f["id"] for f in res["free_opportunities"]["fossils"]], ["SPINE_FOSSIL"])
        self.assertEqual(res["free_summary"]["fossils_xp"], 10)
        self.assertEqual(res["free_summary"]["total_guaranteed_free_sb_xp"], 10)

        # Unbudgeted Normal check: all 5 unowned BZ fossils appear, SPINE_FOSSIL does not
        res_all = sb_sbxp.compute_cheapest_sbxp(detail=detail, prices=prices, top=0)
        coin_fossil_ids = [c["id"] for c in res_all["coin_opportunities"] if c["system"] == "fossils"]
        self.assertNotIn("SPINE_FOSSIL", coin_fossil_ids)
        self.assertEqual(len(coin_fossil_ids), 5)

        # Budgeted Normal check
        self.assertEqual(
            [c["id"] for c in res["coin_opportunities"]],
            ["CLUBBED_FOSSIL", "FOOTPRINT_FOSSIL"],
        )
        self.assertEqual(res["budget_used"], 130_000.0)
        self.assertEqual(res["budget_sb_xp_gained"], 20)

        # Ironman mode: suppresses BZ fossil purchases, keeps owned SPINE in free, lists 5 to excavate
        res_im = sb_sbxp.compute_cheapest_sbxp(detail=detail, prices=prices, ironman=True, top=0)
        self.assertEqual(res_im["coin_opportunities"], [])
        self.assertEqual([f["id"] for f in res_im["free_opportunities"]["fossils"]], ["SPINE_FOSSIL"])
        self.assertEqual(len(res_im["free_opportunities"]["fossils_progression"]), 5)
        self.assertEqual(res_im["free_summary"]["total_guaranteed_free_sb_xp"], 10)

    def test_composter_305_sbxp_prerequisite_order_budget_and_ironman(self):
        detail_fresh = {
            "misc": {"fairy_souls": 295},
            "garden": {
                "enabled": True,
                "level": 5,
                "brass": 10_000,
                "composter": {"upgrades": {}},
            },
        }
        prices = sb_prices.MarketPrices(
            bazaar={
                "ENCHANTED_WHEAT": {"quick_status": {"buyPrice": 500.0, "sellPrice": 450.0}},
                "ENCHANTED_HAY_BALE": {"quick_status": {"buyPrice": 5_000.0, "sellPrice": 4_500.0}},
                "ENCHANTED_GOLDEN_CARROT": {"quick_status": {"buyPrice": 1_000.0, "sellPrice": 900.0}},
                "ENCHANTED_BAKED_POTATO": {"quick_status": {"buyPrice": 10_000.0, "sellPrice": 9_000.0}},
                "ENCHANTED_PUMPKIN": {"quick_status": {"buyPrice": 2_000.0, "sellPrice": 1_800.0}},
                "POLISHED_PUMPKIN": {"quick_status": {"buyPrice": 150_000.0, "sellPrice": 140_000.0}},
                "ENCHANTED_SUGAR_CANE": {"quick_status": {"buyPrice": 12_000.0, "sellPrice": 10_000.0}},
                "ENCHANTED_MELON_BLOCK": {"quick_status": {"buyPrice": 3_000.0, "sellPrice": 2_500.0}},
                "ENCHANTED_CACTUS": {"quick_status": {"buyPrice": 8_000.0, "sellPrice": 7_000.0}},
                "ENCHANTED_COOKIE": {"quick_status": {"buyPrice": 4_000.0, "sellPrice": 3_500.0}},
                "ENCHANTED_BROWN_MUSHROOM": {"quick_status": {"buyPrice": 1_000.0, "sellPrice": 900.0}},
                "MUTANT_NETHER_STALK": {"quick_status": {"buyPrice": 25_000.0, "sellPrice": 20_000.0}},
                "ENCHANTED_HUGE_MUSHROOM_2": {"quick_status": {"buyPrice": 30_000.0, "sellPrice": 25_000.0}},
                "ENCHANTED_HUGE_MUSHROOM_1": {"quick_status": {"buyPrice": 30_000.0, "sellPrice": 25_000.0}},
                "CROPIE": {"quick_status": {"buyPrice": 20_000.0, "sellPrice": 18_000.0}},
                "SQUASH": {"quick_status": {"buyPrice": 50_000.0, "sellPrice": 45_000.0}},
                "FERMENTO": {"quick_status": {"buyPrice": 200_000.0, "sellPrice": 180_000.0}},
                "CONDENSED_FERMENTO": {"quick_status": {"buyPrice": 1_500_000.0, "sellPrice": 1_400_000.0}},
            }
        )
        res_all = sb_sbxp.compute_cheapest_sbxp(detail=detail_fresh, prices=prices, top=0)
        csum = res_all["free_summary"]["composter_summary"]
        self.assertTrue(csum["enabled"])
        self.assertEqual(csum["sb_xp_max"], 305)
        self.assertEqual(csum["sb_xp_earned"], 0)
        self.assertEqual(csum["sb_xp_remaining"], 305)
        comp_opps = [c for c in res_all["coin_opportunities"] if c["system"] == "composter"]
        self.assertEqual(sum(c["effective_sb_xp"] for c in comp_opps), 305)
        self.assertEqual(len(comp_opps), 125)

        # Budgeted check: prerequisite order honored per track (to_level 1 before 2 before 3)
        res_bud = sb_sbxp.compute_cheapest_sbxp(detail=detail_fresh, prices=prices, budget=100_000.0, top=0)
        self.assertLessEqual(res_bud["budget_used"], 100_000.0)
        seen_by_track: dict[str, list[int]] = {}
        for c in res_bud["coin_opportunities"]:
            if c["system"] == "composter":
                meta = c["meta"]
                seen_by_track.setdefault(meta["track"], []).append(meta["to_level"])
        for track, levels in seen_by_track.items():
            self.assertEqual(levels, list(range(1, len(levels) + 1)), f"Out-of-order {track}: {levels}")

        # Partial progress: speed at Lv 7 (7 SB XP earned -> 298 remaining)
        detail_partial = {
            "misc": {"fairy_souls": 295},
            "garden": {
                "enabled": True,
                "level": 5,
                "brass": 500,
                "composter": {"upgrades": {"speed": 7}},
            },
        }
        res_part = sb_sbxp.compute_cheapest_sbxp(detail=detail_partial, prices=prices, top=0)
        self.assertEqual(res_part["free_summary"]["composter_summary"]["sb_xp_earned"], 7)
        self.assertEqual(res_part["free_summary"]["composter_summary"]["sb_xp_remaining"], 298)
        speed_lvls = [
            c["meta"]["to_level"]
            for c in res_part["coin_opportunities"]
            if c["system"] == "composter" and c["meta"]["track"] == "speed"
        ]
        self.assertEqual(speed_lvls[0], 8)
        self.assertEqual(len(speed_lvls), 18)

        # Ironman: coin_opportunities empty, composter_progression lists next tiers
        res_im = sb_sbxp.compute_cheapest_sbxp(detail=detail_partial, prices=prices, ironman=True, top=0)
        self.assertEqual(res_im["coin_opportunities"], [])
        self.assertEqual(len(res_im["free_opportunities"]["composter_progression"]), 5)
        self.assertEqual(res_im["free_summary"]["total_guaranteed_free_sb_xp"], 0)

        # Locked garden: no composter coin opportunities
        detail_locked = {"misc": {"fairy_souls": 295}, "garden": {"enabled": False}}
        res_locked = sb_sbxp.compute_cheapest_sbxp(detail=detail_locked, prices=prices, top=0)
        self.assertFalse(res_locked["free_summary"]["composter_summary"]["enabled"])
        self.assertEqual(res_locked["free_summary"]["composter_summary"]["sb_xp_remaining"], 0)
        self.assertEqual([c for c in res_locked["coin_opportunities"] if c["system"] == "composter"], [])

    def test_trophy_fish_and_frogs_milestone_sbxp_and_ironman(self):
        detail = {
            "misc": {"fairy_souls": 295},
            "leveling": {
                "completed_tasks": [
                    "TROPHY_COMMON_FROG_BRONZE",  # +3 SB XP (42 remaining)
                ]
            },
            "fishing": {
                "trophy_fish": {
                    "total_caught": 50,
                    "tiers": {
                        "blobfish": {"bronze": 10, "silver": 2, "gold": 0, "diamond": 0},  # 4+8=12 earned, 48 rem
                        "sulphur_skitter": {"bronze": 20, "silver": 10, "gold": 5, "diamond": 1},  # 60 earned, 0 rem
                    },
                },
                "items_fished": {"trophy_frog": 5},
            },
        }
        res = sb_sbxp.compute_cheapest_sbxp(detail=detail, top=0)
        tsum = res["free_summary"]["trophy_fishing_summary"]
        self.assertEqual(tsum["ci_earned_xp"], 72)
        self.assertEqual(tsum["ci_max_xp"], 1080)
        self.assertEqual(tsum["ci_remaining_xp"], 1008)
        self.assertEqual(tsum["frogs_earned_xp"], 3)
        self.assertEqual(tsum["frogs_max_xp"], 540)
        self.assertEqual(tsum["frogs_remaining_xp"], 537)
        self.assertEqual(tsum["total_remaining_xp"], 1545)

        # No coin leakage & no guaranteed free inflation
        self.assertEqual(res["coin_opportunities"], [])
        self.assertEqual(res["free_summary"]["total_guaranteed_free_sb_xp"], 0)

        tf_entries = res["free_opportunities"]["trophy_fishing"]
        tf_ids = [(e["domain"], e["id"]) for e in tf_entries]
        # Completed diamond fish must not appear; each species appears at most once
        self.assertNotIn(("crimson_isle", "sulphur_skitter"), tf_ids)
        self.assertEqual(len(tf_ids), len(set(tf_ids)))

        # Ironman keeps trophy fishing progression visible
        res_im = sb_sbxp.compute_cheapest_sbxp(detail=detail, ironman=True, top=0)
        self.assertEqual(res_im["free_summary"]["trophy_fishing_summary"]["total_remaining_xp"], 1545)
        self.assertTrue(len(res_im["free_opportunities"]["trophy_fishing"]) > 0)
        out = sb_sbxp.format_cheapest_sbxp(res_im)
        self.assertIn("Trophy", out)

        # Trophy Frog-only caller (leveling without fishing dict) + buy_mode fallback preserved
        frog_only_detail = {
            "misc": {"fairy_souls": 295},
            "leveling": {"completed_tasks": ["TROPHY_COMMON_FROG_BRONZE"]},
            "garden": {"enabled": True, "level": 5, "brass": 10_000, "composter": {"upgrades": {}}},
        }
        frog_prices = sb_prices.MarketPrices(
            bazaar={"ENCHANTED_WHEAT": {"quick_status": {"buyPrice": 500.0, "sellPrice": 450.0}}}
        )
        res_frog_only = sb_sbxp.compute_cheapest_sbxp(detail=frog_only_detail, prices=frog_prices, buy_mode="order", top=0)
        self.assertEqual(res_frog_only["buy_mode"], "order")
        self.assertEqual(res_frog_only["free_summary"]["trophy_fishing_summary"]["frogs_earned_xp"], 3)
        comp_rows = [c for c in res_frog_only["coin_opportunities"] if c["system"] == "composter"]
        self.assertTrue(comp_rows)
        self.assertIn("non-buyable", comp_rows[0]["notes"][0].lower())


if __name__ == "__main__":
    unittest.main()
