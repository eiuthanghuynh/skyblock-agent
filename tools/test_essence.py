#!/usr/bin/env python3
"""Unit and integration tests for tools/sb_essence.py and essence-shop CLI."""

import io
import json
import os
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import sb_constants  # noqa: E402
import sb_essence  # noqa: E402
import sb_opt  # noqa: E402
import sb_prices  # noqa: E402

REAL_SHOPS_PATH = Path(
    r"E:\Modrinth\profiles\SkyBlock Enhanced (Hypixel)\skyhanni\neurepo\constants\essenceshops.json"
)
REAL_COSTS_PATH = Path(
    r"E:\Modrinth\profiles\SkyBlock Enhanced (Hypixel)\skyhanni\neurepo\constants\essencecosts.json"
)


def _bz_product(buy_price: float, sell_price: float) -> dict:
    return {"quick_status": {"buyPrice": buy_price, "sellPrice": sell_price}}


def _sample_shops_catalog() -> dict:
    return {
        "ESSENCE_WITHER": {
            "forbidden_blessing": {
                "name": "Forbidden Blessing",
                "costs": [200, 400, 600, 800, 1000],
            },
            "permanent_speed": {
                "name": "Forbidden Speed",
                "costs": [100, 250],
            },
        },
        "ESSENCE_DRAGON": {
            "mana_after_ender_kill": {
                "name": "Recharge",
                "costs": [100, 100, 100, 100, 100],
            },
        },
        "ESSENCE_SUN_GECKO": {
            "gecko_perk": {
                "name": "Gecko Perk",
                "costs": [50, 100],
            },
        },
    }


def _sample_costs_catalog() -> dict:
    return {
        "BOUQUET_OF_LIES": {
            "type": "Wither",
            "1": 100,
            "2": 200,
            "3": 300,
            "4": 400,
            "5": 500,
            "items": {
                "4": ["SKYBLOCK_COIN:10000"],
                "5": ["SKYBLOCK_COIN:25000"],
            },
        },
        "SHADOW_ASSASSIN_CHESTPLATE": {
            "type": "Wither",
            "1": 50,
            "2": 100,
            "3": 150,
            "4": 250,
            "5": 400,
            "items": {
                "4": ["SKYBLOCK_COIN:10000"],
                "5": ["SKYBLOCK_COIN:25000"],
            },
        },
        "AURORA_BOOTS": {
            "type": "Crimson",
            "1": 30,
            "2": 35,
            "3": 40,
            "4": 45,
            "5": 50,
            "6": 55,
            "7": 60,
            "8": 70,
            "9": 80,
            "10": 90,
            "items": {
                "4": ["SKYBLOCK_COIN:10000"],
                "5": ["SKYBLOCK_COIN:25000"],
                "6": ["KUUDRA_TEETH:10", "SKYBLOCK_COIN:50000"],
                "7": ["KUUDRA_TEETH:20", "SKYBLOCK_COIN:100000"],
                "8": ["HEAVY_PEARL:2", "SKYBLOCK_COIN:250000"],
                "9": ["HEAVY_PEARL:3", "SKYBLOCK_COIN:500000"],
                "10": ["HEAVY_PEARL:4", "SKYBLOCK_COIN:1000000"],
            },
        },
    }


def _sample_prices() -> sb_prices.MarketPrices:
    return sb_prices.MarketPrices(
        bazaar={
            "ESSENCE_WITHER": _bz_product(1000.0, 900.0),
            "ESSENCE_DRAGON": _bz_product(2000.0, 1800.0),
            "ESSENCE_CRIMSON": _bz_product(500.0, 450.0),
            "KUUDRA_TEETH": _bz_product(7000.0, 6500.0),
        },
        ah_live={},
        ah_pets={},
        ah_est={},
    )


class TestLoadEssenceCatalogs(unittest.TestCase):
    def test_shops_and_costs_local_and_non_poisoning_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            inst = Path(tmp) / "mc"
            cache_dir = Path(tmp) / "cache"
            const_dir = inst / "skyhanni" / "neurepo" / "constants"
            const_dir.mkdir(parents=True, exist_ok=True)
            shops_payload = _sample_shops_catalog()
            costs_payload = _sample_costs_catalog()
            (const_dir / "essenceshops.json").write_text(
                json.dumps(shops_payload), encoding="utf-8"
            )
            (const_dir / "essencecosts.json").write_text(
                json.dumps(costs_payload), encoding="utf-8"
            )

            shops, s_stale = sb_essence.load_essence_shops_catalog(
                inst, cache_dir=cache_dir, allow_network=False
            )
            costs, c_stale = sb_essence.load_essence_costs_catalog(
                inst, cache_dir=cache_dir, allow_network=False
            )
            self.assertFalse(s_stale)
            self.assertFalse(c_stale)
            self.assertIn("ESSENCE_WITHER", shops)
            self.assertIn("AURORA_BOOTS", costs)

            # Populate cache via fetcher
            shops2, s2_stale = sb_essence.load_essence_shops_catalog(
                None,
                cache_dir=cache_dir,
                refresh=True,
                allow_network=True,
                fetcher=lambda _u: shops_payload,
            )
            costs2, c2_stale = sb_essence.load_essence_costs_catalog(
                None,
                cache_dir=cache_dir,
                refresh=True,
                allow_network=True,
                fetcher=lambda _u: costs_payload,
            )
            self.assertFalse(s2_stale)
            self.assertFalse(c2_stale)
            self.assertTrue((cache_dir / "neu_essenceshops.json").is_file())
            self.assertTrue((cache_dir / "neu_essencecosts.json").is_file())
            self.assertIn("ESSENCE_DRAGON", shops2)
            self.assertIn("BOUQUET_OF_LIES", costs2)

            # Fresh cache does not hit network
            def _boom(_u: str):
                raise AssertionError("network must not be called on fresh cache")

            shops3, s3_stale = sb_essence.load_essence_shops_catalog(
                None, cache_dir=cache_dir, refresh=False, allow_network=True, fetcher=_boom
            )
            costs3, c3_stale = sb_essence.load_essence_costs_catalog(
                None, cache_dir=cache_dir, refresh=False, allow_network=True, fetcher=_boom
            )
            self.assertFalse(s3_stale)
            self.assertFalse(c3_stale)
            self.assertIn("ESSENCE_WITHER", shops3)
            self.assertIn("AURORA_BOOTS", costs3)

            # Invalid/empty remote payloads must NOT overwrite valid cache
            for bad in ({}, {"ESSENCE_WITHER": {}}, ["bad"], None):
                s_bad, s_bad_stale = sb_essence.load_essence_shops_catalog(
                    None,
                    cache_dir=cache_dir,
                    refresh=True,
                    allow_network=True,
                    fetcher=lambda _u, b=bad: b,
                )
                self.assertTrue(s_bad_stale)
                self.assertIn("ESSENCE_WITHER", s_bad)

                c_bad, c_bad_stale = sb_essence.load_essence_costs_catalog(
                    None,
                    cache_dir=cache_dir,
                    refresh=True,
                    allow_network=True,
                    fetcher=lambda _u, b=bad: b,
                )
                self.assertTrue(c_bad_stale)
                self.assertIn("AURORA_BOOTS", c_bad)

            # Stale cache + allow_network=False returns stale valid cache
            old_ts = time.time() - (sb_essence.ESSENCE_CACHE_TTL_SEC + 60)
            os.utime(cache_dir / "neu_essenceshops.json", (old_ts, old_ts))
            os.utime(cache_dir / "neu_essencecosts.json", (old_ts, old_ts))

            s_off, s_off_stale = sb_essence.load_essence_shops_catalog(
                None, cache_dir=cache_dir, refresh=False, allow_network=False
            )
            c_off, c_off_stale = sb_essence.load_essence_costs_catalog(
                None, cache_dir=cache_dir, refresh=False, allow_network=False
            )
            self.assertTrue(s_off_stale)
            self.assertTrue(c_off_stale)
            self.assertIn("ESSENCE_WITHER", s_off)
            self.assertIn("BOUQUET_OF_LIES", c_off)


class TestComputeEssenceShopPlan(unittest.TestCase):
    def test_ignores_non_essence_perks_excludes_sun_gecko_and_deducts_sequentially(self):
        detail = {
            "essence": {
                "balances": {
                    "WITHER": 250,
                    "DRAGON": 150,
                    "SUN_GECKO": 999,
                },
                "perks": {
                    "agatha_fig_fortune": 4,
                    "agatha_power": 2,
                    "permanent_speed": 1,  # Lv 1 -> next is Lv 2 (250 Wither, +2 SB XP)
                    "forbidden_blessing": 0,  # Lv 0 -> Lv 1 (200, +2), Lv 2 (400, +2), ...
                    "gecko_perk": 0,
                },
            }
        }
        res = sb_essence.compute_essence_shop_plan(
            detail,
            _sample_shops_catalog(),
            _sample_prices(),
            buy_mode="instant",
            top=0,
        )

        # Excluded shop never appears
        perk_ids = {s["perk_id"] for s in res["steps"]}
        shop_ids = {s["shop_id"] for s in res["steps"]}
        self.assertNotIn("gecko_perk", perk_ids)
        self.assertNotIn("ESSENCE_SUN_GECKO", shop_ids)
        self.assertNotIn("agatha_fig_fortune", perk_ids)
        self.assertNotIn("agatha_power", perk_ids)

        # Verify prerequisite ordering + min-heap marginal opportunity cost ranking:
        # permanent_speed Lv 1->2: 250 * 1000 = 250k / 2 = 125k/XP
        # forbidden_blessing Lv 0->1: 200 * 1000 = 200k / 2 = 100k/XP
        #   then Lv 1->2: 400 * 1000 = 400k / 2 = 200k/XP
        #   then Lv 2->3: 600 * 1000 = 600k / 3 = 200k/XP
        #   then Lv 3->4: 800 * 1000 = 800k / 5 = 160k/XP (unlocked only after Lv 3!)
        #   then Lv 4->5: 1000 * 1000 = 1M / 7 = 142,857/XP
        # mana_after_ender_kill Lv 0->1: 100 * 2000 = 200k / 2 = 100k/XP
        #   Lv 1->2: 100 * 2000 = 200k / 2 = 100k/XP
        #   Lv 2->3: 100 * 2000 = 200k / 3 = 66,666.7/XP
        #   Lv 3->4: 100 * 2000 = 200k / 5 = 40k/XP
        #   Lv 4->5: 100 * 2000 = 200k / 7 = 28,571.4/XP
        #
        # First two popped must be the 100k/XP ties:
        # ('ESSENCE_DRAGON', 'mana_after_ender_kill', 1) and ('ESSENCE_WITHER', 'forbidden_blessing', 1)
        # Once mana_after_ender_kill Lv 1 pops, Lv 2 (100k/XP) is pushed and pops before permanent_speed (125k/XP),
        # then Lv 3 (66.7k/XP), Lv 4 (40k/XP), Lv 5 (28.6k/XP) all cascade immediately!
        steps = res["steps"]
        dragon_steps = [s for s in steps if s["perk_id"] == "mana_after_ender_kill"]
        self.assertEqual([s["to_level"] for s in dragon_steps], [1, 2, 3, 4, 5])
        self.assertEqual([s["sb_xp"] for s in dragon_steps], [2, 2, 3, 5, 7])
        # Sequential Dragon essence deduction from 150 balance:
        # step1 uses 100 (missing 0), step2 uses 50 (missing 50), step3..5 use 0 (missing 100)
        self.assertEqual([s["owned_essence_used"] for s in dragon_steps], [100, 50, 0, 0, 0])
        self.assertEqual([s["missing_essence"] for s in dragon_steps], [0, 50, 100, 100, 100])
        self.assertEqual(sum(s["owned_essence_used"] for s in dragon_steps), 150)

        wither_steps = [s for s in steps if s["perk_id"] == "forbidden_blessing"]
        self.assertEqual([s["to_level"] for s in wither_steps], [1, 2, 3, 4, 5])
        self.assertEqual([s["sb_xp"] for s in wither_steps], [2, 2, 3, 5, 7])
        # Sequential Wither deduction from 250 balance:
        # forbidden_blessing 0->1 (100k/XP) pops first -> uses 200 (50 left)
        # permanent_speed 1->2 (125k/XP) pops next -> uses 50 (0 left, missing 200)
        wither_ordered = [s for s in steps if s["shop_id"] == "ESSENCE_WITHER"]
        self.assertEqual(
            [(s["perk_id"], s["to_level"]) for s in wither_ordered],
            [
                ("forbidden_blessing", 1),
                ("permanent_speed", 2),
                ("forbidden_blessing", 2),
                ("forbidden_blessing", 3),
                ("forbidden_blessing", 4),
                ("forbidden_blessing", 5),
            ],
        )
        self.assertEqual(
            [s["owned_essence_used"] for s in wither_ordered],
            [200, 50, 0, 0, 0, 0],
        )
        self.assertEqual(sum(s["owned_essence_used"] for s in wither_ordered), 250)

        # Remaining XP: permanent_speed Lv2 (+2) + forbidden_blessing Lv1-5 (+19) + Recharge Lv1-5 (+19) = 40
        self.assertEqual(res["total_remaining_sb_xp"], 40)
        # Earned XP: permanent_speed Lv1 (+2)
        self.assertEqual(res["earned_sb_xp"], 2)

    def test_shop_filter_and_top_negative_guard(self):
        res = sb_essence.compute_essence_shop_plan(
            {"essence": {"balances": {"WITHER": 100}, "perks": {}}},
            _sample_shops_catalog(),
            _sample_prices(),
            shop="wither",
            top=3,
        )
        self.assertEqual(res["shop_filter"], "ESSENCE_WITHER")
        self.assertEqual(len(res["steps"]), 3)
        self.assertTrue(all(s["shop_id"] == "ESSENCE_WITHER" for s in res["steps"]))

        with self.assertRaises(ValueError):
            sb_essence.compute_essence_shop_plan(
                {}, _sample_shops_catalog(), _sample_prices(), top=-1
            )

        stderr_buf = io.StringIO()
        with mock.patch.object(
            sb_opt, "_load_runtime_context", side_effect=AssertionError("should not load prices")
        ):
            with redirect_stderr(stderr_buf):
                code = sb_opt.main(["essence-shop", "--top", "-1"])
        self.assertEqual(code, 2)
        self.assertIn("--top", stderr_buf.getvalue())


class TestComputeGearStarCosts(unittest.TestCase):
    def test_dungeon_complete_partial_and_kuudra_mixed_reqs(self):
        detail = {
            "essence": {"balances": {"WITHER": 300, "CRIMSON": 100}},
            "gear": {
                "armor": [
                    {"id": "AURORA_BOOTS", "name": "Aurora Boots", "stars": 0},
                ],
                "inventory": [
                    {"id": "BOUQUET_OF_LIES", "name": "Fabled Bouquet of Lies ✪✪✪✪✪", "stars": 5},
                ],
                "wardrobe": [
                    {"id": "SHADOW_ASSASSIN_CHESTPLATE", "name": "SA Chestplate ✪✪✪", "stars": 3},
                ],
                "equipment": [],
                "equipment_wardrobe": [],
                "ender_chest": [],
                "backpacks": {},
            },
        }

        res = sb_essence.compute_gear_star_costs(
            detail, _sample_costs_catalog(), _sample_prices(), buy_mode="instant"
        )
        self.assertEqual(len(res["items"]), 3)
        by_id = {it["id"]: it for it in res["items"]}

        # 5* Dungeon complete
        bol = by_id["BOUQUET_OF_LIES"]
        self.assertTrue(bol["complete"])
        self.assertEqual(bol["cur_star"], 5)
        self.assertEqual(bol["max_essence_star"], 5)
        self.assertIn("Master Stars", bol["note"])

        # Partial 3* -> 5* Dungeon
        sa = by_id["SHADOW_ASSASSIN_CHESTPLATE"]
        self.assertFalse(sa["complete"])
        self.assertEqual(sa["essence_needed"], 650)  # 250 + 400
        self.assertEqual(sa["owned_available"], 300)
        self.assertEqual(sa["missing_essence"], 350)
        self.assertEqual(sa["extra_coins"], 35_000)  # 10k + 25k
        self.assertAlmostEqual(sa["total_buy_cost"], 650 * 1000.0 + 35_000)
        self.assertAlmostEqual(sa["net_buy_cost"], 350 * 1000.0 + 35_000)

        # Kuudra 0* -> 10* with SKYBLOCK_COIN + KUUDRA_TEETH (priced) + HEAVY_PEARL (unpriced in mock)
        aurora = by_id["AURORA_BOOTS"]
        self.assertFalse(aurora["complete"])
        self.assertEqual(aurora["max_essence_star"], 10)
        self.assertEqual(aurora["essence_needed"], 555)
        self.assertEqual(aurora["extra_coins"], 1_935_000)
        self.assertEqual(
            [(x["item_id"], x["qty"]) for x in aurora["tradeable_extra_items"]],
            [("KUUDRA_TEETH", 30)],
        )
        self.assertAlmostEqual(aurora["extra_items_cost"], 30 * 7000.0)
        self.assertEqual(
            [(x["item_id"], x["qty"]) for x in aurora["soulbound_or_unpriced_reqs"]],
            [("HEAVY_PEARL", 9)],
        )

        # Formatting works cleanly
        txt = sb_essence.format_gear_star_costs(res)
        self.assertIn("Master Stars", txt)
        self.assertIn("HEAVY_PEARL", txt)

        # gear_filter case-insensitive match + backpacks/equipment_wardrobe
        detail["gear"]["backpacks"] = {
            "2": [{"id": "BOUQUET_OF_LIES", "name": "Spare Bouquet", "stars": 2}]
        }
        res_filt = sb_essence.compute_gear_star_costs(
            detail,
            _sample_costs_catalog(),
            _sample_prices(),
            buy_mode="order",
            gear_filter="bouquet",
        )
        self.assertEqual(len(res_filt["items"]), 2)
        spare = next(it for it in res_filt["items"] if it["location"] == "backpack:2")
        self.assertFalse(spare["complete"])
        self.assertEqual(spare["essence_needed"], 1200)  # 300 + 400 + 500
        self.assertAlmostEqual(spare["unit_price"], 900.0)  # order mode -> sellPrice

    def test_unpriced_shop_tracking_and_bool_top_guard(self):
        partial_prices = sb_prices.MarketPrices(
            bazaar={"ESSENCE_WITHER": _bz_product(1000.0, 900.0)},
            ah_live={},
            ah_pets={},
            ah_est={},
        )
        res = sb_essence.compute_essence_shop_plan(
            {},
            _sample_shops_catalog(),
            partial_prices,
            top=0,
        )
        self.assertEqual(res["unpriced_shops"], ["ESSENCE_DRAGON"])
        self.assertEqual(res["total_remaining_sb_xp"], 42)
        # Priced Wither steps appear before unpriced Dragon steps
        self.assertEqual(res["steps"][0]["shop_id"], "ESSENCE_WITHER")
        self.assertEqual(res["steps"][-1]["shop_id"], "ESSENCE_DRAGON")
        self.assertIsNone(res["steps"][-1]["bz_cost"])

        with self.assertRaises(ValueError):
            sb_essence.compute_essence_shop_plan(
                {}, _sample_shops_catalog(), partial_prices, top=True
            )
        self.assertTrue(res["partial"])
        self.assertIn("partial", sb_essence.format_essence_shop_plan(res).lower())

    def test_personal_vault_partial_gear_ironman_and_shop_ignored_note(self):
        detail = {
            "essence": {"balances": {"CRIMSON": 10}},
            "gear": {
                "personal_vault": [
                    {"id": "AURORA_BOOTS", "name": "Aurora Boots", "stars": 0},
                ],
            },
        }
        res_gear = sb_essence.compute_gear_star_costs(
            detail, _sample_costs_catalog(), _sample_prices(), buy_mode="instant"
        )
        self.assertEqual(len(res_gear["items"]), 1)
        self.assertEqual(res_gear["items"][0]["location"], "personal_vault")
        self.assertTrue(res_gear["partial"])
        self.assertTrue(res_gear["items"][0]["partial"])
        self.assertIn("(partial)", sb_essence.format_gear_star_costs(res_gear))

        # Ironman essence-shop suppresses BZ prices
        res_im = sb_essence.compute_essence_shop_plan(
            {"essence": {"balances": {"WITHER": 100}, "perks": {}}},
            _sample_shops_catalog(),
            _sample_prices(),
            ironman=True,
        )
        self.assertTrue(res_im["ironman"])
        self.assertIsNone(res_im["steps"][0]["bz_cost"])
        out_im = sb_essence.format_essence_shop_plan(res_im)
        self.assertIn("IRONMAN", out_im)

        # CLI --gear + --shop emits ignored note
        with (
            mock.patch.object(sb_opt, "_load_runtime_context", return_value=(detail, {}, _sample_prices(), [], None)),
            mock.patch.object(sb_essence, "load_essence_costs_catalog", return_value=(_sample_costs_catalog(), False)),
        ):
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = sb_opt.main(["essence-shop", "--gear", "--shop", "wither"])
            self.assertEqual(rc, 0)
            self.assertIn("ignored in --gear mode", buf.getvalue())


class TestRealEssenceIntegration(unittest.TestCase):
    def test_real_essenceshops_11_shops_and_exact_xp_totals(self):
        if not REAL_SHOPS_PATH.is_file():
            self.skipTest(f"Real essenceshops.json not found at {REAL_SHOPS_PATH}")
        data = json.loads(REAL_SHOPS_PATH.read_text(encoding="utf-8"))
        res = sb_essence.compute_essence_shop_plan(
            {},
            data,
            sb_prices.MarketPrices({}, {}, {}, {}),
            top=0,
        )
        summaries = res["shop_summaries"]
        self.assertEqual(len(summaries), 11)
        expected_xp = {
            "ESSENCE_UNDEAD": 128,
            "ESSENCE_WITHER": 161,
            "ESSENCE_DRAGON": 185,
            "ESSENCE_SPIDER": 126,
            "ESSENCE_ICE": 121,
            "ESSENCE_CRIMSON": 194,
            "ESSENCE_GOLD": 188,
            "ESSENCE_DIAMOND": 226,
            "ESSENCE_FOREST": 171,
            "ESSENCE_FOSSIL": 226,
            "ESSENCE_SAFARI": 416,
        }
        for sid, exp_val in expected_xp.items():
            self.assertEqual(summaries[sid]["total_sb_xp"], exp_val, f"mismatch for {sid}")
        self.assertEqual(res["total_remaining_sb_xp"], sum(expected_xp.values()))


if __name__ == "__main__":
    unittest.main()
