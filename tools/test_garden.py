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

    def test_garden_plot_grid_coords_and_api_mapping(self):
        self.assertEqual(len(sb_garden.GARDEN_PLOT_GRID_COORDS), 25)
        self.assertEqual(sb_garden.GARDEN_PLOT_GRID_COORDS[0], (2, 2))
        # Skyblocker index 17 = y*5 + x = 3*5 + 2 = (2, 3) -> Plot 4
        self.assertEqual(sb_garden.GARDEN_PLOT_GRID_COORDS[4], (2, 3))
        self.assertEqual(sb_garden.GARDEN_PLOT_GRID_COORDS[21], (0, 0))
        self.assertEqual(sb_garden.GARDEN_PLOT_GRID_COORDS[24], (4, 4))
        self.assertEqual(len(set(sb_garden.GARDEN_PLOT_GRID_COORDS.values())), 25)

        self.assertEqual(len(sb_garden.API_PLOT_KEY_TO_ID), 24)
        self.assertEqual(sb_garden.API_PLOT_KEY_TO_ID["beginner_1"], 2)
        self.assertEqual(sb_garden.API_PLOT_KEY_TO_ID["beginner_2"], 1)
        self.assertEqual(sb_garden.API_PLOT_KEY_TO_ID["beginner_3"], 4)
        self.assertEqual(sb_garden.API_PLOT_KEY_TO_ID["beginner_4"], 3)
        self.assertEqual(sb_garden.API_PLOT_KEY_TO_ID["advanced_3"], 17)
        self.assertEqual(sb_garden.API_PLOT_KEY_TO_ID["expert_4"], 24)

    def test_build_garden_plots_grid_merges_all_3_mods_and_96x96_coords(self):
        inst = self.root / "mc_plots_merge"
        uuid = "0" * 32
        prof_id = "1" * 32
        (inst / "config" / "skyblockapi").mkdir(parents=True)
        (inst / "config" / "skyhanni").mkdir(parents=True)
        (inst / "config" / "skyblocker" / "garden_plots").mkdir(parents=True)

        # SkyBlockAPI plots.json (out of order): Plot 2 has deskIcon=wheat + 2 pests; Plot 5 is greenhouse
        (inst / "config" / "skyblockapi" / "plots.json").write_text(
            json.dumps(
                {
                    "@skyblockapi:data": {
                        uuid: {
                            "Banana": [
                                {
                                    "id": 2,
                                    "name": "2",
                                    "pest": {"pest": 2, "inaccurate": False},
                                    "deskIcon": "minecraft:wheat",
                                    "isGreenhouse": False,
                                    "locked": False,
                                },
                                {
                                    "id": 5,
                                    "name": "GH1",
                                    "pest": {"pest": 0, "inaccurate": False},
                                    "isGreenhouse": True,
                                    "locked": False,
                                },
                                {
                                    "id": 0,
                                    "name": "",
                                    "pest": {"pest": 0, "inaccurate": False},
                                    "deskIcon": "minecraft:dark_oak_planks",
                                    "isGreenhouse": False,
                                    "locked": False,
                                },
                            ]
                        }
                    }
                }
            ),
            encoding="utf-8",
        )

        # SkyHanni: Plot 1 has custom name "Potato Lane" + sprayExpiryTime active;
        # Plot 3 has plotIcon=MELON + uncleared=True;
        # Plot 4 (x=2, y=3 -> wx in [-48, 48), wz in [48, 144)) via cropLastFarmedLocations
        now_ms = 1_800_000_000_000
        (inst / "config" / "skyhanni" / "config.json").write_text(
            json.dumps(
                {
                    "storage": {
                        "players": {
                            uuid: {
                                "profiles": {
                                    "Banana": {
                                        "garden": {
                                            "plotData": {
                                                "1": {
                                                    "id": 1,
                                                    "name": "Potato Lane",
                                                    "pests": 0,
                                                    "sprayExpiryTime": now_ms + 600_000,
                                                    "locked": False,
                                                    "uncleared": False,
                                                },
                                                "3": {
                                                    "id": 3,
                                                    "name": "3",
                                                    "pests": 1,
                                                    "locked": False,
                                                    "uncleared": True,
                                                },
                                            },
                                            "plotIcon": {"plotList": {"3": "MELON"}},
                                            "cropLastFarmedLocations": {
                                                "CARROT_ITEM": "10.0:70.0:80.0"
                                            },
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            ),
            encoding="utf-8",
        )

        # Skyblocker: index 18 (y=3, x=3 -> Plot 8) = sugar_cane
        sbk = [None] * 25
        sbk[18] = {"icon": "minecraft:sugar_cane", "name": "8"}
        (inst / "config" / "skyblocker" / "garden_plots" / f"{prof_id}.json").write_text(
            json.dumps(sbk), encoding="utf-8"
        )

        detail = _make_unlocked_detail()
        grid_res = sb_garden.build_garden_plots_grid(detail, instance_dir=inst, now_ms=now_ms)
        self.assertEqual(len(grid_res["grid"]), 5)
        self.assertEqual(len(grid_res["grid"][0]), 5)

        cells = {c["plot_id"]: c for row in grid_res["grid"] for c in row}
        self.assertEqual(cells[0]["status"], "barn")
        self.assertEqual(cells[2]["detected_crop"], "Wheat")
        self.assertEqual(cells[2]["crop_source"], "desk_icon")
        self.assertEqual(cells[2]["pests"], 2)

        self.assertEqual(cells[1]["detected_crop"], "Potato")
        self.assertEqual(cells[1]["crop_source"], "plot_name")
        self.assertTrue(cells[1]["spray_active"])

        self.assertEqual(cells[3]["status"], "uncleared")
        self.assertEqual(cells[3]["detected_crop"], "Melon")
        self.assertEqual(cells[3]["crop_source"], "skyhanni_icon")
        self.assertEqual(cells[3]["pests"], 1)

        self.assertEqual(cells[4]["x"], 2)
        self.assertEqual(cells[4]["y"], 3)
        self.assertEqual(cells[4]["detected_crop"], "Carrot")
        self.assertEqual(cells[4]["crop_source"], "farm_coords")

        self.assertEqual(cells[8]["x"], 3)
        self.assertEqual(cells[8]["y"], 3)
        self.assertEqual(cells[8]["detected_crop"], "Sugar Cane")
        self.assertEqual(cells[8]["crop_source"], "skyblocker")

        self.assertEqual(cells[5]["status"], "greenhouse")
        self.assertTrue(cells[5]["is_greenhouse"])
        self.assertEqual(cells[21]["status"], "locked")

        self.assertEqual(grid_res["unlocked_count"], 8)
        self.assertEqual(grid_res["locked_count"], 16)
        self.assertEqual(sorted(grid_res["pest_plots"]), [2, 3])
        self.assertEqual(grid_res["greenhouse_plots"], [5])
        self.assertEqual(grid_res["uncleared_plots"], [3])
        self.assertIn("Hypixel", grid_res["preset_limitation_note"])
        self.assertIn("/desk", grid_res["preset_limitation_note"])

    def test_compute_garden_plot_plan_stage_aware_early_mid_and_locked(self):
        # 1. Early (unlocked_count <= 8): 6 unlocked plots favoring y=1 [15,5,1,6,16] (already has 5,1,6 = 3 unlocked)
        early_detail = _make_unlocked_detail()
        early_detail["garden"]["level"] = 5
        early_detail["garden"]["unlocked_plots"] = 6
        early_detail["garden"]["unlocked_plots_ids"] = [
            "beginner_1", "beginner_2", "beginner_3", "beginner_4",
            "intermediate_1", "intermediate_3",
        ]  # plots 2, 1, 4, 3, 5, 6
        plan_early = sb_garden.compute_garden_plot_plan(early_detail)
        self.assertEqual(plan_early["stage"], "early")
        self.assertEqual(plan_early["superfarm_lane"]["plot_ids"], [15, 5, 1, 6, 16])
        rec_early = {c["plot_id"]: c for row in plan_early["recommended_grid"] for c in row}
        self.assertEqual(rec_early[15]["recommended_action"], "unlock_next")
        self.assertEqual(rec_early[16]["recommended_action"], "unlock_next")
        # Lowest milestone & missing gold should be prioritized (e.g., Potato/Pumpkin/Sugar Cane before Wheat which already has Gold)
        self.assertNotEqual(rec_early[1]["recommended_crop"], "Wheat")

        # 2. Garden 7+ with 0 Greenhouse plots marked -> reserves 1-3 adjacent Greenhouse plots while preserving 5-plot lane
        mid_detail = _make_unlocked_detail()
        mid_detail["garden"]["level"] = 8
        plan_mid = sb_garden.compute_garden_plot_plan(mid_detail)
        rec_mid = {c["plot_id"]: c for row in plan_mid["recommended_grid"] for c in row}
        gh_reserved = [pid for pid, cell in rec_mid.items() if cell["recommended_action"] == "greenhouse"]
        self.assertTrue(1 <= len(gh_reserved) <= 3)
        self.assertTrue(set(gh_reserved).issubset({1, 2, 3, 4, 5, 6, 7, 8}))
        # Chosen 5-plot Superfarm lane must not lose its unlocked plots to Greenhouse
        lane_ids = set(plan_mid["superfarm_lane"]["plot_ids"])
        self.assertEqual(lane_ids & set(gh_reserved), set())

        # 3. Locked Garden -> starter unlock guide for plots 1, 2, 3, 4 around Barn
        locked_detail = {
            "meta": {"profile_name": "Banana", "mode": "normal"},
            "garden": {"enabled": False, "level": 0, "xp": 0, "brass": 0},
        }
        plan_locked = sb_garden.compute_garden_plot_plan(locked_detail)
        self.assertFalse(plan_locked["enabled"])
        self.assertEqual(plan_locked["stage"], "locked")
        rec_locked = {c["plot_id"]: c for row in plan_locked["recommended_grid"] for c in row}
        for pid in (1, 2, 3, 4):
            self.assertEqual(rec_locked[pid]["recommended_action"], "unlock_next")
        txt_locked = sb_garden.format_garden_plot_plan(plan_locked)
        self.assertIn("Current 5x5", txt_locked)
        self.assertIn("Recommended 5x5", txt_locked)
        self.assertIn("/desk", txt_locked)

    def test_garden_plots_cli_and_inspect_json_integration(self):
        detail_im = _make_unlocked_detail(mode="ironman")
        with (
            mock.patch.object(sb_opt, "_load_runtime_context", return_value=(detail_im, {"profile_name": "Banana"}, sb_prices.MarketPrices(), [], None)),
            mock.patch.object(sb_prices, "load_market_prices", side_effect=AssertionError("garden-plots must not fetch prices")),
        ):
            for argv in (
                ["garden-plots", "--format", "json"],
                ["--format", "md", "garden-plots", "--mode", "ironman"],
                ["garden-plots", "--format", "text"],
            ):
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    rc = sb_opt.main(argv)
                self.assertEqual(rc, 0)
                out = buf.getvalue()
                if "json" in argv:
                    parsed = json.loads(out)
                    self.assertIn("current_grid", parsed)
                    self.assertIn("recommended_grid", parsed)
                elif "md" in argv:
                    self.assertIn("# Skyblock Optimizer: `garden-plots`", out)
                    self.assertIn("```text", out)
                else:
                    self.assertIn("5x5", out)

        # detail is None fallback returns exit 0
        with (
            mock.patch.object(sb_opt, "_load_runtime_context", return_value=(None, {"profile_name": "Banana"}, sb_prices.MarketPrices(), [], None)),
            mock.patch.object(sb_prices, "load_market_prices", side_effect=AssertionError("garden-plots must not fetch prices")),
        ):
            buf_none = io.StringIO()
            with contextlib.redirect_stdout(buf_none):
                rc_none = sb_opt.main(["garden-plots", "--format", "json"])
            self.assertEqual(rc_none, 0)
            self.assertFalse(json.loads(buf_none.getvalue())["enabled"])

        # sb_inspect garden --format json exposes plots_grid & text includes plot summary line
        detail_path = self.root / "profile_detail.json"
        cfg_path = self.root / "config.json"
        detail_path.write_text(json.dumps(detail_im), encoding="utf-8")
        cfg_path.write_text(json.dumps({"profile_name": "Banana", "uuid": "0" * 32}), encoding="utf-8")
        with (
            mock.patch.object(sb_inspect, "DETAIL_PATH", detail_path),
            mock.patch.object(sb_inspect, "CONFIG_PATH", cfg_path),
        ):
            buf_j = io.StringIO()
            with contextlib.redirect_stdout(buf_j):
                sb_inspect.main(["garden", "--format", "json"])
            j_out = json.loads(buf_j.getvalue())
            self.assertIn("plots_grid", j_out)
            self.assertEqual(len(j_out["plots_grid"]["grid"]), 5)

            buf_t = io.StringIO()
            with contextlib.redirect_stdout(buf_t):
                sb_inspect.main(["garden"])
            txt_out = buf_t.getvalue()
            self.assertIn("Plot Grid:", txt_out)
            self.assertIn("Pests:", txt_out)

    def test_garden_lv6_gates_greenhouse_crops_and_preserves_lane_crop(self):
        detail = _make_unlocked_detail()
        detail["garden"]["level"] = 6
        detail["garden"]["unlocked_plots"] = 5
        detail["garden"]["unlocked_plots_ids"] = [
            "beginner_1", "beginner_2", "beginner_3", "beginner_4", "intermediate_1",
        ]  # 2, 1, 4, 3, 5 -> favors Row y=1 [15,5,1,6,16] (5, 1 unlocked)
        detail["garden"]["crop_milestones"] = {
            "WHEAT": 500_000,
            "CARROT_ITEM": 400_000,
            "POTATO_ITEM": 300_000,
            "PUMPKIN": 200_000,
            "SUGAR_CANE": 100_000,
            "MELON": 50_000,
            "DOUBLE_PLANT": 0,
            "MOONFLOWER": 0,
            "WILD_ROSE": 0,
        }
        detail["garden"]["jacobs_contest"] = {
            "unique_brackets": {"gold": ["WHEAT", "CARROT_ITEM", "POTATO_ITEM"]},
        }

        # Case 1: No planted crops on lane -> Garden Lv 6 must NEVER recommend Sunflower/Moonflower/Wild Rose/Cactus+
        plan_empty = sb_garden.compute_garden_plot_plan(detail)
        forbidden_lv6 = {"Sunflower", "Moonflower", "Wild Rose", "Cactus", "Cocoa Beans", "Mushroom", "Nether Wart"}
        for row in plan_empty["recommended_grid"]:
            for cell in row:
                self.assertNotIn(cell["recommended_crop"], forbidden_lv6)
        self.assertNotIn(plan_empty["superfarm_lane"]["target_crop"], forbidden_lv6)

        # Case 2: #5 already has eligible Pumpkin planted -> keep Pumpkin as the lane's target_crop
        inst = self.root / "mc_lv6"
        uuid = "0" * 32
        (inst / "config" / "skyblockapi").mkdir(parents=True, exist_ok=True)
        (inst / "config" / "skyblockapi" / "plots.json").write_text(
            json.dumps({
                "@skyblockapi:data": {
                    uuid: {
                        "Banana": [
                            {"id": 5, "name": "5", "deskIcon": "minecraft:pumpkin", "locked": False},
                        ]
                    }
                }
            }),
            encoding="utf-8",
        )
        plan_keep = sb_garden.compute_garden_plot_plan(detail, instance_dir=inst)
        self.assertEqual(plan_keep["superfarm_lane"]["target_crop"], "Pumpkin")
        rec_keep = {c["plot_id"]: c for row in plan_keep["recommended_grid"] for c in row}
        self.assertEqual(rec_keep[5]["recommended_crop"], "Pumpkin")
        self.assertEqual(rec_keep[5]["recommended_action"], "keep")

    def test_skyhanni_inf_nan_plot_id_and_single_grid_build(self):
        sh_garden = {
            "plotData": {
                "bad_inf": {"id": float("inf"), "name": "Inf"},
                "bad_str_inf": {"id": "inf", "name": "StrInf"},
                "bad_nan": {"id": float("nan"), "name": "NaN"},
                "bad_frac": {"id": 2.9, "name": "Frac"},
                "1": {"id": 1, "name": "Wheat Plot"},
            }
        }
        plot_data, _, _ = sb_garden._extract_skyhanni_plot_maps(sh_garden)
        self.assertEqual(list(plot_data.keys()), [1])

        detail = _make_unlocked_detail()
        with mock.patch.object(
            sb_garden, "build_garden_plots_grid", wraps=sb_garden.build_garden_plots_grid
        ) as m_grid:
            sb_garden.compute_garden_plot_plan(detail)
        self.assertEqual(m_grid.call_count, 1)

    def test_greenhouse_crop_level_gates_lv7_10_11_12(self):
        detail = _make_unlocked_detail()
        detail["garden"]["unlocked_plots"] = 6
        detail["garden"]["unlocked_plots_ids"] = [
            "beginner_1", "beginner_2", "beginner_3", "beginner_4",
            "intermediate_1", "intermediate_3",
        ]
        # Give gold+ milestones to all Lv 1-10 crops so Lv 11/12 crops would win if unlocked
        lv1_10 = [
            "WHEAT", "CARROT_ITEM", "POTATO_ITEM", "PUMPKIN", "SUGAR_CANE",
            "MELON", "CACTUS", "INK_SACK:3", "MUSHROOM_COLLECTION", "NETHER_STALK",
        ]
        detail["garden"]["crop_milestones"] = {cid: 5_000_000 for cid in lv1_10}
        detail["garden"]["crop_milestones"].update({"DOUBLE_PLANT": 0, "MOONFLOWER": 0, "WILD_ROSE": 0})
        detail["garden"]["jacobs_contest"] = {"unique_brackets": {"gold": list(lv1_10)}}

        # Lv 7 & Lv 10 must NOT recommend Sunflower, Moonflower, or Wild Rose
        for lvl in (7, 10):
            detail["garden"]["level"] = lvl
            plan = sb_garden.compute_garden_plot_plan(detail)
            rec_crops = {
                c["recommended_crop"]
                for row in plan["recommended_grid"]
                for c in row
                if c["recommended_crop"]
            }
            for crop_name in ("Sunflower", "Moonflower", "Wild Rose"):
                self.assertNotIn(crop_name, rec_crops, f"Lv {lvl} must not recommend {crop_name}")
            self.assertNotIn(
                plan["superfarm_lane"]["target_crop"],
                {"Sunflower", "Moonflower", "Wild Rose"},
            )

        # Lv 11 unlocks Sunflower and Moonflower, but STILL excludes Wild Rose
        detail["garden"]["level"] = 11
        plan_11 = sb_garden.compute_garden_plot_plan(detail)
        self.assertIn(plan_11["superfarm_lane"]["target_crop"], {"Sunflower", "Moonflower"})
        rec_11 = {c["recommended_crop"] for row in plan_11["recommended_grid"] for c in row}
        self.assertNotIn("Wild Rose", rec_11)

        # Lv 12 unlocks Wild Rose (when Sunflower & Moonflower already have gold)
        detail["garden"]["level"] = 12
        detail["garden"]["crop_milestones"].update({"DOUBLE_PLANT": 1_000_000, "MOONFLOWER": 1_000_000})
        detail["garden"]["jacobs_contest"]["unique_brackets"]["gold"].extend(["DOUBLE_PLANT", "MOONFLOWER"])
        plan_12 = sb_garden.compute_garden_plot_plan(detail)
        self.assertEqual(plan_12["superfarm_lane"]["target_crop"], "Wild Rose")

        # Upstream neurepo crop_requirements cannot lower Sunflower/Moonflower below 11 or Wild Rose below 12
        inst = self.root / "mc_neu_crop_req"
        (inst / "skyhanni" / "neurepo" / "constants").mkdir(parents=True, exist_ok=True)
        (inst / "skyhanni" / "neurepo" / "constants" / "garden.json").write_text(
            json.dumps({"crop_requirements": {"DOUBLE_PLANT": 7, "MOONFLOWER": 8, "WILD_ROSE": 10}}),
            encoding="utf-8",
        )
        cat = sb_garden.load_garden_catalog(inst)
        req_by_id = {c["id"]: c["garden_req"] for c in cat["crops"]}
        self.assertEqual(req_by_id["DOUBLE_PLANT"], 11)
        self.assertEqual(req_by_id["MOONFLOWER"], 11)
        self.assertEqual(req_by_id["WILD_ROSE"], 12)

    def test_greenhouse_plot_skips_crop_detection_and_never_cannibalizes_lane(self):
        detail = _make_unlocked_detail()
        detail["garden"]["level"] = 8
        # Unlock ONLY the 5 plots on Row y=1 [15, 5, 1, 6, 16]
        detail["garden"]["unlocked_plots"] = 5
        detail["garden"]["unlocked_plots_ids"] = [
            "advanced_1", "intermediate_1", "beginner_2", "intermediate_3", "advanced_10",
        ]

        # Case A: Greenhouse plot with crop icon/name must NOT inflate identified_crops_count
        inst = self.root / "mc_gh_crop_guard"
        uuid = "0" * 32
        (inst / "config" / "skyblockapi").mkdir(parents=True, exist_ok=True)
        (inst / "config" / "skyblockapi" / "plots.json").write_text(
            json.dumps({
                "@skyblockapi:data": {
                    uuid: {
                        "Banana": [
                            {"id": 1, "name": "Wheat GH", "deskIcon": "minecraft:wheat", "isGreenhouse": True, "locked": False},
                        ]
                    }
                }
            }),
            encoding="utf-8",
        )
        grid = sb_garden.build_garden_plots_grid(detail, instance_dir=inst)
        cells = {c["plot_id"]: c for row in grid["grid"] for c in row}
        self.assertEqual(cells[1]["status"], "greenhouse")
        self.assertIsNone(cells[1]["detected_crop"])
        self.assertEqual(cells[1]["crop_source"], "none")
        self.assertEqual(grid["identified_crops_count"], 0)

        # Case B: No existing GH plot and all unlocked plots lie on best_lane -> do NOT cannibalize lane
        plan = sb_garden.compute_garden_plot_plan(detail)
        self.assertEqual(plan["superfarm_lane"]["plot_ids"], [15, 5, 1, 6, 16])
        self.assertEqual(plan["greenhouse_reservation"]["recommended_greenhouse_plots"], [])
        rec_cells = {c["plot_id"]: c for row in plan["recommended_grid"] for c in row}
        for pid in (15, 5, 1, 6, 16):
            self.assertEqual(rec_cells[pid]["recommended_role"], "superfarm_lane")
        self.assertTrue(
            any("off-lane" in act.lower() and "greenhouse" in act.lower() for act in plan["next_actions"]),
            f"Expected off-lane Greenhouse note in next_actions, got: {plan['next_actions']}",
        )

    def test_v052_greenhouse_slots_discovered_upgrades_and_inspect_format(self):
        import sb_sync  # noqa: E402

        # 1. Live-shaped Hypixel Garden payload parsed via sb_sync.parse_garden -> build_garden_inspect
        garden_resp = {
            "success": True,
            "garden": {
                "garden_experience": 50_000,
                "unlocked_plots_ids": ["beginner_1", "beginner_2"],
                "greenhouse_slots": [
                    {"x": 6, "z": 3},
                    {"x": 6, "z": 3},
                    {"x": 99, "z": -1},
                    {"x": True, "z": 2},
                ],
                "garden_upgrades": {"GROWTH_SPEED": 9, "YIELD": 9, "PLOT_LIMIT": 2},
                "last_growth_stage_time": 1798796560397,
            },
        }
        member = {
            "garden_player_data": {
                "brass": 500,
                "discovered_greenhouse_crops": ["lonelily", "dustgrain", "DEAD_PLANT", "EXTRA_FUTURE"],
                "analyzed_greenhouse_crops": ["lonelily"],
            }
        }
        parsed_garden = sb_sync.parse_garden(garden_resp, member)
        live_detail = {"meta": {"profile_name": "Banana", "mode": "normal"}, "garden": parsed_garden}
        insp_live = sb_garden.build_garden_inspect(live_detail)
        gh_live = insp_live["greenhouse"]
        self.assertTrue(gh_live["unlocked"])
        self.assertEqual(gh_live["unlocked_slots_count"], 13)
        self.assertEqual(gh_live["max_slots"], 100)
        self.assertEqual(gh_live["greenhouse_slots"], [{"x": 6, "z": 3}])
        self.assertEqual(gh_live["discovered_count"], 2)
        self.assertEqual(gh_live["discovered_mutations"], ["DUSTGRAIN", "LONELILY"])
        self.assertEqual(gh_live["discovered_raw"], ["DUSTGRAIN", "EXTRA_FUTURE", "LONELILY"])
        self.assertEqual(gh_live["analyzed_count"], 1)
        self.assertEqual(gh_live["last_growth_stage_time"], 1798796560397)
        self.assertEqual(gh_live["upgrades"], {"growth_speed": 9, "yield": 9, "plot_limit": 2})

        txt_live = sb_garden.format_garden_inspect(insp_live)
        self.assertIn("Unlocked=True", txt_live)
        self.assertIn("Slots: 13/100", txt_live)
        self.assertIn("Discovered: 2/40 | Analyzed: 1/40", txt_live)
        self.assertIn("Upgrades: Speed=9/9, Yield=9/9, Plots=2/2", txt_live)

        # 2. Full 88-slot payload -> 100/100 slots
        default_12 = {
            (r, c)
            for r in range(3, 7)
            for c in range(3, 7)
            if (r, c) not in {(3, 3), (3, 6), (6, 3), (6, 6)}
        }
        all_88 = [{"x": c, "z": r} for r in range(10) for c in range(10) if (r, c) not in default_12]
        self.assertEqual(len(all_88), 88)
        full_detail = _make_unlocked_detail()
        full_detail["garden"]["greenhouse_slots"] = all_88
        insp_full = sb_garden.build_garden_inspect(full_detail)
        self.assertEqual(insp_full["greenhouse"]["unlocked_slots_count"], 100)
        self.assertIn("Slots: 100/100", sb_garden.format_garden_inspect(insp_full))

        # 3. Empty greenhouse_slots at Lv 9 -> 12/100; Lv 6 (locked) -> 0/100
        empty_lv9 = _make_unlocked_detail()
        empty_lv9["garden"]["greenhouse_slots"] = []
        insp_empty = sb_garden.build_garden_inspect(empty_lv9)
        self.assertEqual(insp_empty["greenhouse"]["unlocked_slots_count"], 12)
        self.assertIn("Slots: 12/100", sb_garden.format_garden_inspect(insp_empty))

        locked_lv6 = _make_unlocked_detail()
        locked_lv6["garden"]["level"] = 6
        locked_lv6["garden"]["greenhouse_slots"] = [{"x": 0, "z": 0}]
        insp_lv6 = sb_garden.build_garden_inspect(locked_lv6)
        self.assertFalse(insp_lv6["greenhouse"]["unlocked"])
        self.assertEqual(insp_lv6["greenhouse"]["unlocked_slots_count"], 0)
        txt_lv6 = sb_garden.format_garden_inspect(insp_lv6)
        self.assertIn("Unlocked=False", txt_lv6)
        self.assertIn("Slots: 0/100", txt_lv6)

        # 4. Legacy fixture without new keys works cleanly
        legacy_detail = _make_unlocked_detail()
        insp_legacy = sb_garden.build_garden_inspect(legacy_detail)
        self.assertEqual(insp_legacy["greenhouse"]["unlocked_slots_count"], 12)
        self.assertEqual(insp_legacy["greenhouse"]["discovered_count"], 0)
        self.assertEqual(insp_legacy["greenhouse"]["analyzed_count"], 2)
        self.assertIsNone(insp_legacy["greenhouse"]["last_growth_stage_time"])
        self.assertEqual(insp_legacy["greenhouse"]["upgrades"], {"growth_speed": 2, "yield": 1, "plot_limit": 0})
        txt_legacy = sb_garden.format_garden_inspect(insp_legacy)
        self.assertIn("Slots: 12/100", txt_legacy)
        self.assertIn("Discovered: 0/40 | Analyzed: 2/40", txt_legacy)

        # 5. Upgrades merge prefers non-zero/explicit values from both garden_upgrades & greenhouse.upgrades
        merge_detail = _make_unlocked_detail()
        merge_detail["garden"]["greenhouse"] = {"upgrades": {"GROWTH_SPEED": 0, "YIELD": 4, "PLOT_LIMIT": 0}}
        merge_detail["garden"]["garden_upgrades"] = {"GROWTH_SPEED": 7, "YIELD": 0, "PLOT_LIMIT": 2}
        insp_merge = sb_garden.build_garden_inspect(merge_detail)
        self.assertEqual(insp_merge["greenhouse"]["upgrades"], {"growth_speed": 7, "yield": 4, "plot_limit": 2})
        self.assertIsNone(sb_garden._normalize_positive_ms(0.5))


if __name__ == "__main__":
    unittest.main(verbosity=2)
