#!/usr/bin/env python3
"""Offline unit tests for tools/sb_garden.py and garden CLI integrations."""

import contextlib
import io
import json
import math
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

if sys.stdout is not None and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import sb_garden  # noqa: E402
import sb_inspect  # noqa: E402
import sb_opt  # noqa: E402
import sb_prices  # noqa: E402


def _make_sample_prices() -> sb_prices.MarketPrices:
    bazaar = {
        "COMPOST": {"quick_status": {"buyPrice": 35_000.0, "sellPrice": 32_000.0}},
        "ENCHANTED_COMPOST": {"quick_status": {"buyPrice": 5_600_000.0, "sellPrice": 5_200_000.0}},
        "ETHEREAL_VINE": {"quick_status": {"buyPrice": 120_000.0, "sellPrice": 110_000.0}},
        "BIOFUEL": {"quick_status": {"buyPrice": 25_000.0, "sellPrice": 22_000.0}},
        "VOLTA": {"quick_status": {"buyPrice": 50_000.0, "sellPrice": 45_000.0}},
        "OIL_BARREL": {"quick_status": {"buyPrice": 60_000.0, "sellPrice": 55_000.0}},
        "CROPIE": {"quick_status": {"buyPrice": 25_000.0, "sellPrice": 23_000.0}},
        "SQUASH": {"quick_status": {"buyPrice": 70_000.0, "sellPrice": 65_000.0}},
        "FERMENTO": {"quick_status": {"buyPrice": 250_000.0, "sellPrice": 240_000.0}},
        "WHEAT": {"quick_status": {"buyPrice": 6.0, "sellPrice": 5.0}},
        "ENCHANTED_WHEAT": {"quick_status": {"buyPrice": 1_000.0, "sellPrice": 900.0}},
        "ENCHANTED_HAY_BALE": {"quick_status": {"buyPrice": 160_000.0, "sellPrice": 150_000.0}},
        "ENCHANTED_BAKED_POTATO": {"quick_status": {"buyPrice": 80_000.0, "sellPrice": 75_000.0}},
        "ENCHANTED_SUGAR_CANE": {"quick_status": {"buyPrice": 90_000.0, "sellPrice": 85_000.0}},
        "ENCHANTED_CACTUS": {"quick_status": {"buyPrice": 110_000.0, "sellPrice": 100_000.0}},
        "ENCHANTED_BROWN_MUSHROOM": {"quick_status": {"buyPrice": 1_500.0, "sellPrice": 1_400.0}},
        "DEDICATION;1": {"quick_status": {"buyPrice": 1_200_000.0, "sellPrice": 1_100_000.0}},
        "GREEN_THUMB;1": {"quick_status": {"buyPrice": 1_500_000.0, "sellPrice": 1_400_000.0}},
        "SOWLEDGE_GARDEN_CHIP": {"quick_status": {"buyPrice": 400_000.0, "sellPrice": 350_000.0}},
        "CROPSHOT_GARDEN_CHIP": {"quick_status": {"buyPrice": 500_000.0, "sellPrice": 450_000.0}},
    }
    return sb_prices.MarketPrices(bazaar=bazaar)


def _make_unlocked_detail(*, mode: str = "normal", use_legacy_copper: bool = False) -> dict:
    garden = {
        "enabled": True,
        "level": 9,
        "xp": 9500.0,
        "visitors_served": 120,
        "unique_visitors": 45,
        "unlocked_plots": 8,
        "unlocked_plots_ids": [
            "beginner_1", "beginner_2", "beginner_3", "beginner_4",
            "intermediate_1", "intermediate_2", "intermediate_3", "intermediate_4",
        ],
        "crop_milestones": {
            "WHEAT": 250_000,
            "CARROT_ITEM": 100_000,
            "DOUBLE_PLANT": 50_000,
            "MOONFLOWER": 25_000,
            "WILD_ROSE": 10_000,
        },
        "crop_upgrade_levels": {"WHEAT": 3, "DOUBLE_PLANT": 1},
        "composter": {
            "organic_matter": 12000.0,
            "fuel_units": 4000.0,
            "upgrades": {
                "speed": 7,
                "multi_drop": 0,
                "fuel_cap": 0,
                "organic_matter_cap": 0,
                "cost_reduction": 2,
            },
        },
        "greenhouse": {
            "upgrades": {"GROWTH_SPEED": 2, "YIELD": 1, "PLOT_LIMIT": 0},
        },
        "active_commissions": {"jacob": {"WHEAT": 1000}},
        "selected_barn_skin": "cabin",
        "garden_chips": {"sowledge": 1, "cropshot": 6},
        "jacobs_contest": {
            "medals_inv": {"bronze": 3, "silver": 2, "gold": 4},
            "perks": {"farming_level_cap": 2, "double_drops": 3},
            "unique_brackets": {
                "gold": ["WHEAT", "CARROT_ITEM", "POTATO_ITEM", "MELON"],
                "silver": ["PUMPKIN"],
            },
        },
        "larva_consumed": 2,
        "analyzed_greenhouse_crops": ["PHANTOMLEAF", "TIMESTALK", "DEAD_PLANT"],
    }
    if use_legacy_copper:
        garden["copper"] = 750
    else:
        garden["brass"] = 750
        garden["copper"] = 750
    return {
        "meta": {
            "ign": "FarmerTest",
            "uuid": "0" * 32,
            "profile_id": "1" * 32,
            "profile_name": "Banana",
            "mode": mode,
        },
        "garden": garden,
        "collections": {},
    }


class TestGarden(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_legacy_copper_fallback_normalized_to_brass(self):
        inst = self.root / "mc"
        (inst / "skyhanni" / "neurepo" / "constants").mkdir(parents=True)
        (inst / "meowdding-repo-cache" / "pv").mkdir(parents=True)
        (inst / "skyhanni" / "neurepo" / "constants" / "skymart.json").write_text(
            json.dumps({"SOWLEDGE_GARDEN_CHIP": {"display": "§9Sowledge Chip", "price": 200, "currency": "copper"}}),
            encoding="utf-8",
        )
        (inst / "meowdding-repo-cache" / "pv" / "garden_data.json").write_text(
            json.dumps({
                "mutations": [
                    {"id": "PHANTOMLEAF", "name": "Phantomleaf", "rarity": "LEGENDARY"},
                    {"id": "DEAD_PLANT", "name": "Deadplant", "rarity": "UNCOMMON"},
                ],
                "composter_data": {
                    "SPEED": {"upgrades": [{"copper": 100, "ENCHANTED_WHEAT": 128}]},
                },
            }),
            encoding="utf-8",
        )

        detail = _make_unlocked_detail(use_legacy_copper=True)
        insp = sb_garden.build_garden_inspect(detail, instance_dir=inst)
        self.assertEqual(insp["currency"], "Brass")
        self.assertEqual(insp["brass"], 750)

        cat = sb_garden.load_garden_catalog(instance_dir=inst)
        self.assertEqual(cat["currency"], "Brass")
        self.assertEqual(cat["skymart"]["SOWLEDGE_GARDEN_CHIP"]["currency"], "Brass")
        self.assertEqual(cat["composter"]["upgrades"]["speed"][0]["brass"], 100)
        self.assertNotIn("copper", cat["composter"]["upgrades"]["speed"][0])

        roi = sb_garden.compute_garden_roi(detail, _make_sample_prices(), instance_dir=inst)
        self.assertEqual(roi["currency"], "Brass")
        txt = sb_garden.format_garden_roi(roi)
        self.assertIn("Brass", txt)
        self.assertNotIn("Copper", txt)

    def test_locked_profile_returns_unlock_checklist_cleanly(self):
        detail = {
            "meta": {"profile_name": "Banana", "mode": "normal"},
            "garden": {"enabled": False, "level": 0, "xp": 0, "copper": 0},
        }
        insp = sb_garden.build_garden_inspect(detail)
        self.assertFalse(insp["enabled"])
        self.assertEqual(insp["currency"], "Brass")
        self.assertTrue(len(insp["unlock_checklist"]) >= 3)
        self.assertTrue(any("Greenhouse" in step or "Garden 7" in step for step in insp["unlock_checklist"]))

        roi = sb_garden.compute_garden_roi(detail, _make_sample_prices())
        self.assertFalse(roi["enabled"])
        self.assertTrue(len(roi["unlock_checklist"]) >= 3)
        self.assertIn("Unlock Checklist", sb_garden.format_garden_roi(roi))

        gh = sb_garden.compute_greenhouse_plan(detail, _make_sample_prices())
        self.assertFalse(gh["enabled"])
        self.assertFalse(gh["greenhouse_unlocked"])
        self.assertTrue(len(gh["unlock_checklist"]) >= 2)
        self.assertIn("Garden 7", sb_garden.format_greenhouse_plan(gh))

    def test_composter_305_sbxp_and_missing_om_fuel_fallback(self):
        # 1. All 0 -> 305 SB XP remaining
        zero_detail = _make_unlocked_detail()
        zero_detail["garden"]["composter"] = {"upgrades": {}}
        insp_zero = sb_garden.build_garden_inspect(zero_detail)
        self.assertEqual(insp_zero["composter"]["sb_xp_max"], 305)
        self.assertEqual(insp_zero["composter"]["sb_xp_earned"], 0)
        self.assertEqual(insp_zero["composter"]["sb_xp_remaining"], 305)
        self.assertEqual(insp_zero["composter"]["organic_matter"], 0.0)
        self.assertEqual(insp_zero["composter"]["fuel"], 0.0)
        self.assertEqual(insp_zero["composter"]["effective_om_per_compost"], 4000)
        self.assertEqual(insp_zero["composter"]["effective_fuel_per_compost"], 2000)

        # 2. Speed 7 (7 SB XP) + cost_reduction 2 (2 SB XP) -> 9 earned, 296 remaining; 2% reduction (3920 / 1960)
        part_detail = _make_unlocked_detail()
        insp_part = sb_garden.build_garden_inspect(part_detail)
        self.assertEqual(insp_part["composter"]["sb_xp_earned"], 9)
        self.assertEqual(insp_part["composter"]["sb_xp_remaining"], 296)
        self.assertEqual(insp_part["composter"]["effective_om_per_compost"], 3920)
        self.assertEqual(insp_part["composter"]["effective_fuel_per_compost"], 1960)

        # 3. All 25 -> 305 earned, 0 remaining
        max_detail = _make_unlocked_detail()
        max_detail["garden"]["composter"]["upgrades"] = {
            "speed": 25,
            "multi_drop": 25,
            "fuel_cap": 25,
            "organic_matter_cap": 25,
            "cost_reduction": 25,
        }
        insp_max = sb_garden.build_garden_inspect(max_detail)
        self.assertEqual(insp_max["composter"]["sb_xp_earned"], 305)
        self.assertEqual(insp_max["composter"]["sb_xp_remaining"], 0)
        self.assertEqual(insp_max["composter"]["effective_om_per_compost"], 3000)
        self.assertEqual(insp_max["composter"]["effective_fuel_per_compost"], 1500)

    def test_greenhouse_0272_invariants_chips_and_sowdust(self):
        cat = sb_garden.load_garden_catalog()
        # 13 crops incl. Sunflower, Moonflower, Wild Rose
        self.assertEqual(len(cat["crops"]), 13)
        crop_ids = {c["id"] for c in cat["crops"]}
        self.assertTrue({"DOUBLE_PLANT", "MOONFLOWER", "WILD_ROSE"}.issubset(crop_ids))

        # 40 unique mutations excluding DEAD_PLANT
        self.assertEqual(len(cat["mutations"]), 40)
        mut_ids = {m["id"] for m in cat["mutations"]}
        self.assertNotIn("DEAD_PLANT", mut_ids)

        # Greenhouse 0.27.2 rules and desk costs
        rules = cat["greenhouse_rules"]
        self.assertEqual(rules["unlock_garden_level"], 7)
        self.assertEqual(rules["unique_crop_bonus_cap"], 10)
        self.assertEqual(rules["max_growth_speed_bonus_pct"], 25)
        self.assertEqual(rules["max_yield_bonus_pct"], 25)
        self.assertEqual(rules["unwatered_behavior"], "halt_growth")

        desk = cat["greenhouse_desk_costs"]
        self.assertEqual(desk["plot_2"]["ETHEREAL_VINE"], 100)
        self.assertEqual(desk["plot_2"]["ENCHANTED_COMPOST"], 10)
        self.assertEqual(desk["plot_3"]["ETHEREAL_VINE"], 150)
        self.assertEqual(desk["plot_3"]["ENCHANTED_COMPOST"], 20)

        # 10 Garden Chips (excluding TUTORIAL_GARDEN_CHIP), 1+4+16=21 rarity math, 25M Sowdust curve
        self.assertEqual(len(cat["garden_chips"]), 10)
        chip_ids = {c["id"] for c in cat["garden_chips"]}
        self.assertNotIn("TUTORIAL_GARDEN_CHIP", chip_ids)
        self.assertEqual(cat["chip_rarity_costs"]["rare"], 1)
        self.assertEqual(cat["chip_rarity_costs"]["epic"], 4)
        self.assertEqual(cat["chip_rarity_costs"]["legendary"], 16)
        self.assertEqual(cat["chip_rarity_costs"]["total"], 21)
        self.assertEqual(len(cat["chip_sowdust_curve"]), 19)
        self.assertEqual(sum(cat["chip_sowdust_curve"]), 25_000_000)

        detail = _make_unlocked_detail()
        gh = sb_garden.compute_greenhouse_plan(detail, _make_sample_prices())
        self.assertTrue(gh["greenhouse_unlocked"])
        # DEAD_PLANT in analyzed_greenhouse_crops must NOT be counted toward 40 unique mutations
        self.assertEqual(gh["mutations"]["analyzed_count"], 2)
        self.assertEqual(gh["mutations"]["total_count"], 40)
        self.assertEqual(gh["mutations"]["missing_count"], 38)
        self.assertEqual(gh["mutations"]["unique_crop_bonus_cap"], 10)
        # Sowledge Lv 1 (Rare owned = 1) -> needs +4 Epic +16 Legendary = 20 chips remaining, 25,000,000 Sowdust remaining
        chips_by_id = {c["id"]: c for c in gh["chips"]["rows"]}
        self.assertEqual(chips_by_id["SOWLEDGE_GARDEN_CHIP"]["level"], 1)
        self.assertEqual(chips_by_id["SOWLEDGE_GARDEN_CHIP"]["chips_remaining"], 20)
        self.assertEqual(chips_by_id["SOWLEDGE_GARDEN_CHIP"]["sowdust_remaining"], 25_000_000)
        # Cropshot Lv 6 (Epic tier -> 1 Rare + 4 Epic = 5 owned) -> needs 16 Legendary remaining
        self.assertEqual(chips_by_id["CROPSHOT_GARDEN_CHIP"]["level"], 6)
        self.assertEqual(chips_by_id["CROPSHOT_GARDEN_CHIP"]["chips_remaining"], 16)
        self.assertLess(chips_by_id["CROPSHOT_GARDEN_CHIP"]["sowdust_remaining"], 25_000_000)

    def test_ironman_isolation_and_cli_formats(self):
        detail_ironman = _make_unlocked_detail(mode="ironman")
        roi_im = sb_garden.compute_garden_roi(detail_ironman, sb_prices.MarketPrices(), ironman=True)
        self.assertTrue(roi_im["ironman"])
        self.assertIsNone(roi_im["composter"]["compost_sell_price"])
        self.assertIsNone(roi_im["composter"]["profit_per_hour"])
        for row in roi_im["skymart_rows"]:
            self.assertIsNone(row["sell_price"])
            self.assertIsNone(row["coins_per_brass"])
        txt_im = sb_garden.format_garden_roi(roi_im)
        self.assertNotIn("coins/hr", txt_im.lower())
        self.assertNotIn("coins/brass", txt_im.lower())

        gh_im = sb_garden.compute_greenhouse_plan(detail_ironman, sb_prices.MarketPrices(), ironman=True)
        self.assertTrue(gh_im["ironman"])
        for drow in gh_im["desk_upgrades"]:
            self.assertIsNone(drow["coin_cost"])
        for crow in gh_im["chips"]["rows"]:
            self.assertIsNone(crow["unit_price"])
            self.assertIsNone(crow["coin_cost_remaining"])

        # CLI tests via sb_opt.main & sb_inspect.main with zero network
        with (
            mock.patch.object(sb_opt, "_load_runtime_context", return_value=(detail_ironman, {"profile_name": "Banana"}, sb_prices.MarketPrices(), [], None)),
            mock.patch.object(sb_prices, "load_market_prices", side_effect=AssertionError("Must not fetch market prices in Ironman!")),
        ):
            for argv in (
                ["garden-roi", "--format", "json"],
                ["--format", "md", "garden-roi"],
                ["greenhouse-plan", "--format", "json"],
                ["--format", "md", "greenhouse-plan"],
            ):
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    rc = sb_opt.main(argv)
                self.assertEqual(rc, 0)
                out = buf.getvalue()
                if "--format" in argv and "json" in argv:
                    parsed = json.loads(out)
                    self.assertTrue(parsed["ironman"])
                else:
                    self.assertIn("```text", out)

            # Negative --top must return 2
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                self.assertEqual(sb_opt.main(["garden-roi", "--top", "-1"]), 2)
                self.assertEqual(sb_opt.main(["greenhouse-plan", "--top", "-1"]), 2)

        # sb_inspect garden --format json|text
        detail_path = self.root / "profile_detail.json"
        cfg_path = self.root / "config.json"
        detail_path.write_text(json.dumps(detail_ironman), encoding="utf-8")
        cfg_path.write_text(json.dumps({"profile_name": "Banana", "uuid": "0" * 32}), encoding="utf-8")
        with (
            mock.patch.object(sb_inspect, "DETAIL_PATH", detail_path),
            mock.patch.object(sb_inspect, "CONFIG_PATH", cfg_path),
        ):
            buf_j = io.StringIO()
            with contextlib.redirect_stdout(buf_j):
                sb_inspect.main(["garden", "--format", "json"])
            j_out = json.loads(buf_j.getvalue())
            self.assertEqual(j_out["section"], "garden")
            self.assertEqual(j_out["currency"], "Brass")
            self.assertEqual(j_out["composter"]["sb_xp_max"], 305)

            buf_t = io.StringIO()
            with contextlib.redirect_stdout(buf_t):
                sb_inspect.main(["garden"])
            self.assertIn("Brass", buf_t.getvalue())
            self.assertIn("Composter", buf_t.getvalue())

    def test_bool_nan_negative_and_malformed_payload_guards(self):
        malformed = {
            "meta": {"profile_name": "Banana", "mode": "normal"},
            "garden": {
                "enabled": True,
                "level": True,
                "xp": float("nan"),
                "brass": False,
                "copper": -50,
                "visitors_served": True,
                "unique_visitors": -3,
                "unlocked_plots": False,
                "unlocked_plots_ids": "not_a_list",
                "crop_milestones": {"WHEAT": True, "CARROT_ITEM": -10, "POTATO_ITEM": float("inf")},
                "crop_upgrade_levels": {"WHEAT": True, "MELON": -5},
                "composter": {
                    "organic_matter": True,
                    "fuel_units": float("nan"),
                    "upgrades": {"speed": True, "multi_drop": -2, "fuel_cap": "bad"},
                },
                "greenhouse": "corrupt",
                "garden_chips": {"sowledge": True, "cropshot": -4, "hypercharge": 999},
                "jacobs_contest": "bad_type",
                "larva_consumed": True,
                "analyzed_greenhouse_crops": [123, None, "PHANTOMLEAF"],
            },
        }
        insp = sb_garden.build_garden_inspect(malformed)
        self.assertEqual(insp["level"], 1)
        self.assertEqual(insp["xp"], 0.0)
        self.assertEqual(insp["brass"], 0)
        self.assertEqual(insp["composter"]["organic_matter"], 0.0)
        self.assertEqual(insp["composter"]["fuel"], 0.0)
        self.assertEqual(insp["composter"]["sb_xp_earned"], 0)
        self.assertEqual(insp["composter"]["sb_xp_remaining"], 305)
        self.assertEqual(insp["larva_consumed"], 0)
        self.assertEqual(insp["greenhouse"]["analyzed_count"], 1)
        chips_map = {c["id"]: c for c in insp["chips"]["rows"]}
        self.assertEqual(chips_map["SOWLEDGE_GARDEN_CHIP"]["level"], 0)
        self.assertEqual(chips_map["CROPSHOT_GARDEN_CHIP"]["level"], 0)
        self.assertEqual(chips_map["HYPERCHARGE_GARDEN_CHIP"]["level"], 20)

        # Ensure JSON serialization succeeds cleanly (no NaN/inf leaks)
        json_str = json.dumps(insp, allow_nan=False)
        self.assertTrue(len(json_str) > 0)

    def test_normal_mode_roi_early_garden_and_modpack_overlays(self):
        inst = self.root / "mc_full"
        (inst / "skyhanni" / "neurepo" / "constants").mkdir(parents=True)
        (inst / "skyhanni" / "shrepo" / "constants").mkdir(parents=True)
        (inst / "config" / "skyhanni").mkdir(parents=True)

        (inst / "skyhanni" / "neurepo" / "constants" / "garden.json").write_text(
            json.dumps({"crop_upgrades": [5, 10, 20, 50, 100, 500, 1000, 2000, 4000]}),
            encoding="utf-8",
        )
        (inst / "skyhanni" / "shrepo" / "constants" / "Garden.json").write_text(
            json.dumps({"organic_matter": {"CROPIE": 2500.0}, "fuel": {"BIOFUEL": 3000}}),
            encoding="utf-8",
        )
        (inst / "skyhanni" / "shrepo" / "constants" / "AnitaUpgradeCosts.json").write_text(
            json.dumps({"level_price": {"3": {"gold_medals": 1, "jacob_tickets": 50}}}),
            encoding="utf-8",
        )
        uuid = "0" * 32
        (inst / "config" / "skyhanni" / "config.json").write_text(
            json.dumps({
                "storage": {
                    "players": {
                        uuid: {
                            "profiles": {
                                "Banana": {
                                    "garden": {"visitorDrops": {"copper": 320}}
                                }
                            }
                        }
                    }
                }
            }),
            encoding="utf-8",
        )

        detail = _make_unlocked_detail(mode="normal")
        prices = _make_sample_prices()
        roi = sb_garden.compute_garden_roi(detail, prices, ironman=False, instance_dir=inst)
        self.assertFalse(roi["ironman"])
        self.assertIsNotNone(roi["composter"]["profit_per_compost"])
        self.assertIsNotNone(roi["composter"]["profit_per_hour"])
        self.assertEqual(roi["jacobs"]["brackets_pct"], {"diamond": 2, "platinum": 5, "gold": 10, "silver": 30, "bronze": 60})
        self.assertEqual(roi["jacobs"]["anita_next_cap"]["tier"], 3)
        self.assertEqual(roi["jacobs"]["anita_next_cap"]["gold_medals"], 1)
        self.assertEqual(roi["jacobs"]["anita_next_cap"]["jacob_tickets"], 50)
        self.assertEqual(roi["jacobs"]["anita_next_extra_ff"]["tier"], 4)
        self.assertEqual(roi["jacobs"]["anita_next_extra_ff"]["gold_medals"], 2)
        self.assertEqual(roi["jacobs"]["anita_next_extra_ff"]["jacob_tickets"], 100)

        # Tier 10 Anita Cap (3 gold, 500 tickets) != Tier 10 Anita Extra FF (5 gold, 250 tickets)
        t10_detail = _make_unlocked_detail(mode="normal")
        t10_detail["garden"]["jacobs_contest"]["perks"] = {"farming_level_cap": 9, "double_drops": 9}
        roi_t10 = sb_garden.compute_garden_roi(t10_detail, prices, ironman=False, instance_dir=inst)
        self.assertEqual(roi_t10["jacobs"]["anita_next_cap"]["tier"], 10)
        self.assertEqual(roi_t10["jacobs"]["anita_next_cap"]["gold_medals"], 3)
        self.assertEqual(roi_t10["jacobs"]["anita_next_cap"]["jacob_tickets"], 500)
        self.assertEqual(roi_t10["jacobs"]["anita_next_extra_ff"]["tier"], 10)
        self.assertEqual(roi_t10["jacobs"]["anita_next_extra_ff"]["gold_medals"], 5)
        self.assertEqual(roi_t10["jacobs"]["anita_next_extra_ff"]["jacob_tickets"], 250)

        # _normalize_composter_tier_entry: bool brass falls back to copper cleanly
        norm_entry = sb_garden._normalize_composter_tier_entry({"brass": True, "copper": 100, "ENCHANTED_WHEAT": 128})
        self.assertEqual(norm_entry["brass"], 100)
        self.assertEqual(norm_entry["items"], {"ENCHANTED_WHEAT": 128})
        self.assertTrue(len(roi["skymart_rows"]) > 0)
        self.assertIsNotNone(roi["skymart_rows"][0]["coins_per_brass"])
        txt = sb_garden.format_garden_roi(roi)
        self.assertIn("coins/hr", txt)
        self.assertIn("coins/Brass", txt)

        insp = sb_garden.build_garden_inspect(detail, instance_dir=inst)
        self.assertEqual(insp["skyhanni_supplement"]["visitor_drops_brass"], 320)

        # Garden 5 -> enabled=True, greenhouse_unlocked=False
        early_detail = _make_unlocked_detail(mode="normal")
        early_detail["garden"]["level"] = 5
        gh_early = sb_garden.compute_greenhouse_plan(early_detail, prices, instance_dir=inst)
        self.assertTrue(gh_early["enabled"])
        self.assertFalse(gh_early["greenhouse_unlocked"])
        self.assertTrue(any("Garden 7" in s for s in gh_early["unlock_checklist"]))

        # None detail handled cleanly
        self.assertFalse(sb_garden.compute_garden_roi(None, prices)["enabled"])
        self.assertFalse(sb_garden.compute_greenhouse_plan(None, prices)["greenhouse_unlocked"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
