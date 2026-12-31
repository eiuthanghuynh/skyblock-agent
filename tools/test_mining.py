#!/usr/bin/env python3
"""Offline unit tests for tools/sb_mining.py and mining CLI integrations."""

import contextlib
import io
import json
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

import nbt_parser  # noqa: E402
import sb_inspect  # noqa: E402
import sb_mining  # noqa: E402
import sb_opt  # noqa: E402
import sb_prices  # noqa: E402


def _make_mining_prices() -> sb_prices.MarketPrices:
    bazaar = {
        "UMBER_KEY": {"quick_status": {"buyPrice": 85_000.0, "sellPrice": 80_000.0}},
        "TUNGSTEN_KEY": {"quick_status": {"buyPrice": 90_000.0, "sellPrice": 85_000.0}},
        "SKELETON_KEY": {"quick_status": {"buyPrice": 3_200_000.0, "sellPrice": 3_000_000.0}},
        "GEMSTONE_CHAMBER": {"quick_status": {"buyPrice": 4_500_000.0, "sellPrice": 4_200_000.0}},
        "PERFECT_JADE_GEM": {"quick_status": {"buyPrice": 12_000_000.0, "sellPrice": 11_500_000.0}},
        "PERFECT_AMBER_GEM": {"quick_status": {"buyPrice": 11_000_000.0, "sellPrice": 10_500_000.0}},
        "PERFECT_TOPAZ_GEM": {"quick_status": {"buyPrice": 14_000_000.0, "sellPrice": 13_500_000.0}},
        "PERFECT_PERIDOT_GEM": {"quick_status": {"buyPrice": 13_000_000.0, "sellPrice": 12_500_000.0}},
        "FLAWLESS_JADE_GEM": {"quick_status": {"buyPrice": 1_500_000.0, "sellPrice": 1_400_000.0}},
    }
    ah_live = {
        "TITANIUM_DRILL_4": {"lowest": 280_000_000.0, "second_lowest": 290_000_000.0, "count": 5},
        "DIVAN_DRILL": {"lowest": 1_400_000_000.0, "second_lowest": 1_450_000_000.0, "count": 3},
        "PERFECTLY_CUT_FUEL_TANK": {"lowest": 95_000_000.0, "second_lowest": 99_000_000.0, "count": 4},
        "AMBER_POLISHED_DRILL_ENGINE": {"lowest": 260_000_000.0, "second_lowest": 270_000_000.0, "count": 3},
        "BLUE_GOBLIN_OMELETTE": {"lowest": 45_000_000.0, "second_lowest": 48_000_000.0, "count": 6},
        "PENDANT_OF_DIVAN": {"lowest": 750_000_000.0, "second_lowest": 770_000_000.0, "count": 3},
        "DIVAN_HELMET": {"lowest": 32_000_000.0, "second_lowest": 34_000_000.0, "count": 8},
        "DIVAN_CHESTPLATE": {"lowest": 35_000_000.0, "second_lowest": 37_000_000.0, "count": 8},
        "DIVAN_LEGGINGS": {"lowest": 33_000_000.0, "second_lowest": 35_000_000.0, "count": 8},
        "DIVAN_BOOTS": {"lowest": 31_000_000.0, "second_lowest": 33_000_000.0, "count": 8},
    }
    return sb_prices.MarketPrices(bazaar=bazaar, ah_live=ah_live)


def _make_glacite_detail(*, mode: str = "normal", hotm_tier: int = 10, glacite_avail: int = 250_000) -> dict:
    return {
        "meta": {
            "ign": "MinerTest",
            "uuid": "0" * 32,
            "profile_id": "1" * 32,
            "profile_name": "Banana",
            "mode": mode,
        },
        "hotm": {
            "tier": hotm_tier,
            "xp": 1_247_000.0 if hotm_tier >= 10 else 120_000.0,
            "selected_ability": "pickobulus",
            "tokens_spent": 12,
            "mithril_powder": {"available": 500_000, "spent": 1_200_000, "total": 1_700_000},
            "gemstone_powder": {"available": 800_000, "spent": 2_500_000, "total": 3_300_000},
            "glacite_powder": {"available": glacite_avail, "spent": 100_000 if glacite_avail > 0 else 0, "total": glacite_avail + (100_000 if glacite_avail > 0 else 0)},
            "nodes": {
                "mining_speed": 30,
                "mining_fortune": 25,
                "mole": 50,
                "great_explorer": 10,
                "powder_buff": 20,
                "dead_mans_chest": 10,
                "vanguard_seeker": 5,
                "core_of_the_mountain": 7,
            },
            "toggles": {"mining_speed": True, "mole": True},
            "greater_mines_visited": True,
            "commissions_milestones": ["commission_milestone_reward_1", "commission_milestone_reward_4"],
        },
        "glacite": {
            "fossils_donated": ["CLAW_FOSSIL", "HELIX", "SPINE_FOSSIL"],
            "fossil_dust": 4200,
            "corpses_looted": {"lapis": 30, "umber": 6, "tungsten": 4, "vanguard": 1},
            "mineshafts_entered": 24,
            "crystals": {"ONYX": {"state": "FOUND"}, "AQUAMARINE": {"state": "NOT_FOUND"}},
            "biomes": {"glacite_tunnels": {"visited": True}},
            "greater_mines_last_access": 1700000000000,
            "tutorial_tasks": [],
        },
        "collections": {
            "COPPER_INGOT": {"name": "Copper Ingot", "amount": 45_000, "tier": 8, "max_tier": 9},
        },
        "gear": {
            "armor": [
                {
                    "id": "DIVAN_HELMET",
                    "name": "Helmet of Divan",
                    "gems": {"JADE_0": "PERFECT", "AMBER_0": "FLAWLESS"},
                },
                {
                    "id": "SORROW_CHESTPLATE",
                    "name": "Sorrow Chestplate",
                    "gems": {"AMBER_0": "FINE"},
                },
            ],
            "equipment": [
                {"id": "DWARVEN_HANDWARMERS", "name": "Dwarven Handwarmers"},
            ],
            "inventory": [
                {
                    "id": "TITANIUM_DRILL_4",
                    "name": "Titanium Drill DR-X655",
                    "drill_parts": {
                        "fuel_tank": "GEMSTONE_FUEL_TANK",
                        "engine": "SAPPHIRE_POLISHED_DRILL_ENGINE",
                    },
                    "gems": {"JADE_0": "FLAWLESS", "MINING_0": "PERFECT"},
                }
            ],
            "wardrobe": [],
            "equipment_wardrobe": [],
            "ender_chest": [],
            "personal_vault": [],
            "backpacks": {},
        },
    }


class TestMining(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_eval_sexp_formula_math_and_safety(self):
        # S-exp formulas from hotmlayout.json
        self.assertEqual(sb_mining.eval_sexp_formula("(pow (+ level 2) 3)", 1), 27.0)
        self.assertEqual(sb_mining.eval_sexp_formula("(pow (+ level 2) 3)", 0), 8.0)
        self.assertAlmostEqual(
            sb_mining.eval_sexp_formula("(round-decimals (+ 2 (* level 0.1)) 1)", 5),
            2.5,
        )
        self.assertEqual(
            sb_mining.eval_sexp_formula("(if (lt level 20) (+ 10 (* level 0.5)) 30)", 10),
            15.0,
        )
        self.assertEqual(
            sb_mining.eval_sexp_formula("(if (lt level 20) (+ 10 (* level 0.5)) 30)", 20),
            30.0,
        )
        self.assertEqual(
            sb_mining.eval_sexp_formula(
                "(list.at (list.new 0 50000 100000 200000) level)", 2
            ),
            100000.0,
        )

        # Infix math formulas from meowdding-repo-cache/mining/hotm.json
        self.assertEqual(sb_mining.eval_sexp_formula("floor((level + 1)^4)", 1), 16.0)
        self.assertEqual(
            sb_mining.eval_sexp_formula("min(30, 10 + (level * 0.5) + (floor(level/20)*10))", 10),
            15.0,
        )
        self.assertAlmostEqual(
            sb_mining.eval_sexp_formula("50 + ((level - 1) * (350/199))", 200),
            400.0,
            places=5,
        )
        self.assertEqual(sb_mining.eval_sexp_formula("hotmLevel * 500", 1), 5000.0)

        # Safety: reject code injection, unknown names, bool level, div-by-zero, overflow
        unsafe_exprs = [
            "__import__('os').system('echo pwned')",
            "open('/etc/passwd').read()",
            "eval('1 + 1')",
            "(eval (+ 1 1))",
            "(__import__ 'os')",
            "os.system('dir')",
            "unknown_var + 1",
            "1 / 0",
            "9^9^9",
            "",
            "[x for x in (1, 2)]",
        ]
        for bad in unsafe_exprs:
            with self.subTest(expr=bad):
                with self.assertRaises(ValueError):
                    sb_mining.eval_sexp_formula(bad, 1)

        with self.assertRaises(ValueError):
            sb_mining.eval_sexp_formula("level + 1", True)  # type: ignore[arg-type]

        # Fix Round 1 regressions: length/depth bounds, round precision, effective_level guard
        with self.assertRaises(ValueError):
            sb_mining.eval_sexp_formula("(" * 1000 + "1" + ")" * 1000, 1)
        with self.assertRaises(ValueError):
            sb_mining.eval_sexp_formula("(+ " * 1000 + "1" + ")" * 1000, 1)
        with self.assertRaises(ValueError):
            sb_mining.eval_sexp_formula("-" * 1000 + "1", 1)
        with self.assertRaises(ValueError):
            sb_mining.eval_sexp_formula("1 + " * 1500 + "1", 1)
        with self.assertRaises(ValueError):
            sb_mining.eval_sexp_formula("(round 1.5 1e20)", 1)
        with self.assertRaises(ValueError):
            sb_mining.eval_sexp_formula("(round-decimals 1.5 1e20)", 1)
        with self.assertRaises(ValueError):
            sb_mining.eval_sexp_formula("round(1.5, 1e20)", 1)
        with self.assertRaises(ValueError):
            sb_mining.eval_sexp_formula("effectiveLevel + 1", 1, effective_level=[])  # type: ignore[arg-type]

    def test_hotmlayout_y_inversion_daily_grind_and_frozen_corpses_guard(self):
        inst = self.root / "mc_repo"
        (inst / "skyhanni" / "neurepo" / "constants").mkdir(parents=True)
        (inst / "skyhanni" / "shrepo" / "constants").mkdir(parents=True)
        (inst / "meowdding-repo-cache" / "mining").mkdir(parents=True)
        (inst / "meowdding-repo-cache" / "pv").mkdir(parents=True)

        (inst / "skyhanni" / "neurepo" / "constants" / "hotmlayout.json").write_text(
            json.dumps(
                {
                    "prelude": [],
                    "hotm": {
                        "perks": {
                            "mining_speed": {
                                "name": "Mining Speed",
                                "x": 3,
                                "y": 9,
                                "maxLevel": 50,
                                "powder": "MITHRIL",
                                "cost": "(pow (+ level 2) 3)",
                            },
                            "daily_grind": {
                                "name": "Daily Grind",
                                "x": 1,
                                "y": 5,
                                "maxLevel": 1,
                                "powder": "GLACITE",
                                "cost": "0",
                            },
                            "sheer_force": {
                                "name": "Sheer Force",
                                "x": 6,
                                "y": 0,
                                "maxLevel": 1,
                                "powder": "GLACITE",
                                "cost": "0",
                            },
                        }
                    },
                }
            ),
            encoding="utf-8",
        )
        (inst / "meowdding-repo-cache" / "mining" / "hotm.json").write_text(
            json.dumps(
                [
                    {
                        "type": "PERK",
                        "id": "mining_speed",
                        "location": [3, 0],
                        "max_level": 50,
                        "cost": {"type": "POWDER", "kind": "MITHRIL"},
                        "cost_formula": "floor((level + 1)^3)",
                        "name": "Mining Speed",
                    },
                    {
                        "type": "UNLEVELABLE",
                        "id": "daily_grind",
                        "location": [1, 4],
                        "name": "Daily Grind",
                    },
                ]
            ),
            encoding="utf-8",
        )
        # Coords-only FrozenCorpses.json MUST NOT be treated as loot data
        (inst / "skyhanni" / "shrepo" / "constants" / "FrozenCorpses.json").write_text(
            json.dumps({"locations": {"FAIR_1": ["-139:4:-171"]}}),
            encoding="utf-8",
        )
        (inst / "meowdding-repo-cache" / "pv" / "fossils.json").write_text(
            json.dumps({"HELIX": {"name": "Helix Fossil", "pet": "AMMONITE"}}),
            encoding="utf-8",
        )
        (inst / "meowdding-repo-cache" / "pv" / "corpse_milestones.json").write_text(
            json.dumps({"max_milestone": 7, "milestones": [{"lapis": 10}, {"lapis": 25, "tungsten": 1, "umber": 1}]}),
            encoding="utf-8",
        )

        cat = sb_mining.load_mining_catalog(inst)
        self.assertEqual(cat["hotm_max_tier"], 10)
        self.assertEqual(cat["hotm_max_xp"], 1_247_000)
        self.assertEqual(cat["hotm_perk_count"], 46)
        # Inverted y=9..0 -> tier 1..10
        self.assertEqual(cat["hotm_perks"]["mining_speed"]["tier"], 1)
        self.assertEqual(cat["hotm_perks"]["daily_grind"]["tier"], 5)
        self.assertEqual(cat["hotm_perks"]["sheer_force"]["tier"], 10)
        # daily_grind 0-powder fix (erroneous GLACITE tag ignored)
        self.assertEqual(cat["hotm_perks"]["daily_grind"]["powder"], "NONE")
        self.assertEqual(cat["hotm_perks"]["daily_grind"]["cost_formula"], "0")
        # FrozenCorpses.json coords-only must not leak into sources or corpse loot
        self.assertNotIn("FrozenCorpses.json", " ".join(cat["sources"]))
        self.assertEqual(len(cat["frozen_corpses"]), 4)
        self.assertEqual(cat["golemforge"]["chapters"], 3)
        self.assertEqual(cat["golemforge"]["tasks"], 19)
        self.assertEqual(cat["golemforge"]["sb_xp_total"], 30)

    def test_glacite_inspect_fossils_corpses_roi_and_golemforge_disclaimer(self):
        detail = _make_glacite_detail(mode="normal")
        prices = _make_mining_prices()

        insp_norm = sb_mining.build_glacite_inspect(detail, prices=prices, ironman=False)
        self.assertEqual(insp_norm["fossils"]["donated_count"], 3)
        self.assertEqual(insp_norm["fossils"]["total_count"], 8)
        self.assertEqual(insp_norm["fossils"]["sb_xp_earned"], 30)
        self.assertEqual(insp_norm["fossils"]["sb_xp_remaining"], 50)
        self.assertEqual(insp_norm["fossils"]["sb_xp_total"], 80)

        corpses_by_id = {c["id"]: c for c in insp_norm["corpses"]["rows"]}
        self.assertEqual(set(corpses_by_id.keys()), {"lapis", "umber", "tungsten", "vanguard"})
        self.assertEqual(corpses_by_id["lapis"]["key_buy_price"], 0.0)
        self.assertEqual(corpses_by_id["umber"]["key_buy_price"], 85_000.0)
        self.assertEqual(corpses_by_id["tungsten"]["key_buy_price"], 90_000.0)
        self.assertEqual(corpses_by_id["vanguard"]["key_buy_price"], 3_200_000.0)
        self.assertEqual(insp_norm["corpses"]["spawn_rules"]["base_min"], 1)
        self.assertEqual(insp_norm["corpses"]["spawn_rules"]["base_max"], 3)
        self.assertEqual(insp_norm["corpses"]["spawn_rules"]["max_with_upgrades"], 4)

        # Golemforge + API-blind disclaimer
        self.assertEqual(insp_norm["golemforge"]["chapters"], 3)
        self.assertEqual(insp_norm["golemforge"]["tasks"], 19)
        self.assertEqual(insp_norm["golemforge"]["sb_xp_total"], 30)
        self.assertEqual(insp_norm["golemforge"]["copper_ingot"]["tier"], 8)
        self.assertIn("not exposed", insp_norm["api_blind_disclaimer"].lower())
        self.assertIn("commissions", insp_norm["api_blind_disclaimer"].lower())

        # Ironman: raw key note, zero fabricated coin prices
        insp_im = sb_mining.build_glacite_inspect(detail, prices=prices, ironman=True)
        corpses_im = {c["id"]: c for c in insp_im["corpses"]["rows"]}
        self.assertIsNone(corpses_im["umber"]["key_buy_price"])
        self.assertIsNone(corpses_im["vanguard"]["key_buy_price"])
        self.assertIn("Forge", corpses_im["umber"]["ironman_key_note"])
        txt_im = sb_mining.format_glacite_inspect(insp_im)
        self.assertIn("IRONMAN", txt_im)
        self.assertIn("Golemforge", txt_im)
        self.assertIn("API", txt_im)

        # Normal mode with prices=None must NOT mislabel corpses as (Ironman: ...)
        insp_norm_noprice = sb_mining.build_glacite_inspect(detail, prices=None, ironman=False)
        txt_norm_noprice = sb_mining.format_glacite_inspect(insp_norm_noprice)
        self.assertNotIn("(Ironman:", txt_norm_noprice)
        self.assertIn("BZ price unavailable", txt_norm_noprice)

        # Early profile (hotm=5, glacite_powder=0)
        early = _make_glacite_detail(mode="normal", hotm_tier=5, glacite_avail=0)
        early["glacite"]["fossils_donated"] = []
        early["glacite"]["corpses_looted"] = {}
        early["glacite"]["mineshafts_entered"] = 0
        insp_early = sb_mining.build_glacite_inspect(early)
        self.assertTrue(insp_early["early_profile"])
        self.assertEqual(insp_early["fossils"]["sb_xp_remaining"], 80)
        self.assertTrue(any("HOTM 7" in step for step in insp_early["unlock_checklist"]))
        self.assertTrue(any("Golemforge" in step for step in insp_early["unlock_checklist"]))

        # JSON safety with malformed/bool/NaN values
        bad = {
            "meta": {"mode": "normal"},
            "hotm": {"tier": True, "xp": float("nan"), "glacite_powder": {"available": -10, "spent": True, "total": -5}},
            "glacite": {"fossils_donated": "bad", "fossil_dust": -9, "corpses_looted": {"lapis": True, "umber": -4}},
            "collections": {"COPPER_INGOT": {"tier": True, "amount": float("inf")}},
        }
        insp_bad = sb_mining.build_glacite_inspect(bad)
        self.assertEqual(insp_bad["fossils"]["donated_count"], 0)
        self.assertTrue(len(json.dumps(insp_bad, allow_nan=False)) > 0)

    def test_hotm_plan_goals_and_early_profile(self):
        detail = _make_glacite_detail()
        for goal in ("powder", "gemstone", "glacite"):
            res = sb_mining.compute_hotm_plan(detail, goal=goal)
            self.assertEqual(res["goal"], goal)
            self.assertEqual(res["hotm_max_tier"], 10)
            self.assertEqual(res["hotm_max_xp"], 1_247_000)
            self.assertTrue(len(res["recommendations"]) > 0)
            # daily_grind must never require Glacite Powder
            for rec in res["recommendations"]:
                if rec["id"] == "daily_grind":
                    self.assertEqual(rec["powder"], "NONE")
                    self.assertEqual(rec["next_cost"], 0)
            txt = sb_mining.format_hotm_plan(res)
            self.assertIn(goal.upper(), txt)

        res_powder = sb_mining.compute_hotm_plan(detail, goal="powder")
        res_glacite = sb_mining.compute_hotm_plan(detail, goal="glacite")
        self.assertNotEqual(
            [r["id"] for r in res_powder["recommendations"][:4]],
            [r["id"] for r in res_glacite["recommendations"][:4]],
        )

        with self.assertRaises(ValueError):
            sb_mining.compute_hotm_plan(detail, goal="invalid_goal")
        with self.assertRaises(ValueError):
            sb_mining.compute_hotm_plan(detail, top=1.5)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            sb_mining.compute_hotm_plan(detail, top=True)  # type: ignore[arg-type]

        early = _make_glacite_detail(hotm_tier=5, glacite_avail=0)
        res_early = sb_mining.compute_hotm_plan(early, goal="glacite")
        self.assertTrue(res_early["early_profile"])
        self.assertTrue(len(res_early["unlock_checklist"]) > 0)
        self.assertIn("commissions", res_early["api_blind_disclaimer"].lower())

    def test_mining_gear_plan_owned_detection_and_ironman_isolation(self):
        detail = _make_glacite_detail(mode="normal")
        prices = _make_mining_prices()

        res_norm = sb_mining.compute_mining_gear_plan(detail, prices, ironman=False)
        self.assertFalse(res_norm["ironman"])
        self.assertEqual(res_norm["owned_drill"]["id"], "TITANIUM_DRILL_4")
        self.assertEqual(res_norm["owned_drill"]["drill_parts"]["fuel_tank"], "GEMSTONE_FUEL_TANK")
        self.assertEqual(res_norm["owned_drill"]["drill_parts"]["engine"], "SAPPHIRE_POLISHED_DRILL_ENGINE")
        self.assertIn("DIVAN_HELMET", [a["id"] for a in res_norm["owned_armor"]])
        # Missing drill parts detected (upgrade_module empty -> Blue Cheese Goblin Omelette, plus fuel tank & engine upgrades)
        part_ids = {p["id"] for p in res_norm["drill_part_upgrades"]}
        self.assertIn("BLUE_GOBLIN_OMELETTE", part_ids)
        self.assertIn("PERFECTLY_CUT_FUEL_TANK", part_ids)
        self.assertIn("AMBER_POLISHED_DRILL_ENGINE", part_ids)
        # Normal mode includes BZ/AH coin costs
        self.assertTrue(any(p["coin_cost"] is not None for p in res_norm["drill_part_upgrades"]))
        self.assertTrue(any(c["key_buy_price"] is not None and c["key_buy_price"] > 0 for c in res_norm["corpse_keys"]))
        # Fix Round 1: owned_drill gems inspected & non-Divan armor does not get Divan-only JADE/AMBER/TOPAZ spam
        gem_targets = {(g["target"], g["id"]) for g in res_norm["gem_recommendations"]}
        self.assertIn(("TITANIUM_DRILL_4", "PERFECT_JADE_GEM"), gem_targets)
        self.assertNotIn(("SORROW_CHESTPLATE", "PERFECT_JADE_GEM"), gem_targets)
        with self.assertRaises(ValueError):
            sb_mining.compute_mining_gear_plan(detail, prices, top=1.5)  # type: ignore[arg-type]

        # Ironman mode: zero coin costs, raw notes present
        res_im = sb_mining.compute_mining_gear_plan(detail, prices, ironman=True)
        self.assertTrue(res_im["ironman"])
        for p in res_im["drill_part_upgrades"]:
            self.assertIsNone(p["coin_cost"])
        for u in res_im["gear_upgrades"]:
            self.assertIsNone(u["coin_cost"])
        for c in res_im["corpse_keys"]:
            if c["id"] != "lapis":
                self.assertIsNone(c["key_buy_price"])
        txt_im = sb_mining.format_mining_gear_plan(res_im)
        self.assertIn("IRONMAN", txt_im)
        self.assertIn("Golemforge", txt_im)

    def test_cli_inspect_glacite_and_opt_mining_commands(self):
        detail = _make_glacite_detail(mode="normal")
        detail_im = _make_glacite_detail(mode="ironman")
        prices = _make_mining_prices()

        # sb_inspect glacite JSON + text
        payload = sb_inspect.inspect_section_json("glacite", detail)
        self.assertEqual(payload["section"], "glacite")
        self.assertEqual(payload["fossils"]["sb_xp_remaining"], 50)

        with (
            mock.patch.object(sb_inspect, "load_detail", return_value=detail),
            mock.patch.object(sb_inspect, "_load_config", return_value=({}, "Banana", "0" * 32, None)),
        ):
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                sb_inspect.main(["glacite", "--format", "json"])
            parsed = json.loads(buf.getvalue())
            self.assertEqual(parsed["section"], "glacite")
            self.assertEqual(parsed["golemforge"]["sb_xp_total"], 30)

        # sb_opt hotm-plan --format md before subcommand
        with (
            mock.patch.object(sb_opt, "_load_runtime_context", return_value=(detail, {"profile_name": "Banana"}, sb_prices.MarketPrices(), [], None)),
        ):
            buf_hp = io.StringIO()
            with contextlib.redirect_stdout(buf_hp):
                rc = sb_opt.main(["--format", "md", "hotm-plan", "--goal", "glacite"])
            self.assertEqual(rc, 0)
            self.assertIn("# Skyblock Optimizer: `hotm-plan`", buf_hp.getvalue())

        # sb_opt mining-gear Ironman auto-detection must NOT fetch live market prices
        im_detail_path = self.root / "profile_detail_im.json"
        im_detail_path.write_text(json.dumps(detail_im), encoding="utf-8")
        with (
            mock.patch.object(sb_opt, "_load_config_dict", return_value={"profile_name": "Banana"}),
            mock.patch.object(sb_opt.mc_local, "get_mc_instance_dir", return_value=None),
            mock.patch.object(sb_opt.sb_sync, "DETAIL_PATH", im_detail_path),
            mock.patch.object(sb_prices, "load_market_prices", side_effect=AssertionError("Should skip market prices on Ironman")),
        ):
            buf_mg = io.StringIO()
            with contextlib.redirect_stdout(buf_mg):
                rc_mg = sb_opt.main(["mining-gear", "--mode", "auto", "--format", "json"])
            self.assertEqual(rc_mg, 0)
            mg_json = json.loads(buf_mg.getvalue())
            self.assertTrue(mg_json["ironman"])

        # sb_inspect glacite --format text
        with (
            mock.patch.object(sb_inspect, "load_detail", return_value=detail),
            mock.patch.object(sb_inspect, "_load_config", return_value=({}, "Banana", "0" * 32, None)),
        ):
            buf_txt = io.StringIO()
            with contextlib.redirect_stdout(buf_txt):
                sb_inspect.main(["glacite"])
            self.assertIn("=== Glacite Tunnels", buf_txt.getvalue())

        # None detail fallback for hotm-plan and mining-gear
        with (
            mock.patch.object(sb_opt, "_load_runtime_context", return_value=(None, {"profile_name": "Banana"}, sb_prices.MarketPrices(), [], None)),
        ):
            buf_none = io.StringIO()
            with contextlib.redirect_stdout(buf_none):
                rc_none = sb_opt.main(["hotm-plan", "--format", "json"])
            self.assertEqual(rc_none, 0)
            self.assertTrue(json.loads(buf_none.getvalue())["early_profile"])

        # Normal mode with mocked prices
        with (
            mock.patch.object(sb_opt, "_load_runtime_context", return_value=(detail, {"profile_name": "Banana"}, prices, [], None)),
        ):
            buf_mg_norm = io.StringIO()
            with contextlib.redirect_stdout(buf_mg_norm):
                rc_norm = sb_opt.main(["mining-gear", "--format", "json"])
            self.assertEqual(rc_norm, 0)
            self.assertFalse(json.loads(buf_mg_norm.getvalue())["ironman"])

    def test_cotm_powder_types_and_lv7_cost_schedule(self):
        cat = sb_mining.load_mining_catalog(None)
        cotm = cat["hotm_perks"]["core_of_the_mountain"]
        self.assertEqual(sb_mining._next_perk_powder_cost(cotm, 3, hotm_tier=10), ("GEMSTONE", 200_000))
        self.assertEqual(sb_mining._next_perk_powder_cost(cotm, 6, hotm_tier=10), ("GEMSTONE", 500_000))
        self.assertEqual(sb_mining._next_perk_powder_cost(cotm, 7, hotm_tier=10), ("GLACITE", 750_000))

    def test_divan_unlocked_slots_and_gem_metadata_dedup(self):
        # 1. nbt_parser preserves gems.unlocked_slots as uppercase list without altering item["gems"]
        parsed = nbt_parser.extract_item_info(
            {
                "Count": 1,
                "tag": {
                    "display": {"Name": "Helmet of Divan"},
                    "ExtraAttributes": {
                        "id": "DIVAN_HELMET",
                        "gems": {
                            "unlocked_slots": ["jade_0", "jade_1", "amber_0", "amber_1", "topaz_0"],
                            "JADE_0": "PERFECT",
                            "JADE_0_gem": "JADE",
                        },
                    },
                },
            }
        )
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed["gems"], {"JADE_0": "PERFECT", "JADE_0_gem": "JADE"})
        self.assertEqual(parsed["gem_unlocked_slots"], ["JADE_0", "JADE_1", "AMBER_0", "AMBER_1", "TOPAZ_0"])

        # 2. Unlocked-but-empty Divan chambers MUST NOT be flagged as missing GEMSTONE_CHAMBER
        detail = _make_glacite_detail(mode="normal")
        detail["gear"]["armor"] = [
            parsed,
            {
                "id": "DIVAN_CHESTPLATE",
                "name": "Chestplate of Divan",
                # Absent gem_unlocked_slots fallback must exclude *_gem metadata from double-counting
                "gems": {"JADE_0": "PERFECT", "JADE_0_gem": "JADE", "AMBER_0": "FLAWLESS", "AMBER_0_gem": "AMBER"},
            },
        ]
        res = sb_mining.compute_mining_gear_plan(detail, _make_mining_prices(), ironman=False)
        chambers = [g for g in res["gem_recommendations"] if g["id"] == "GEMSTONE_CHAMBER"]
        targets = {g["target"]: g["qty"] for g in chambers}
        self.assertNotIn("DIVAN_HELMET", targets)
        self.assertEqual(targets.get("DIVAN_CHESTPLATE"), 3)


if __name__ == "__main__":
    unittest.main(verbosity=2)
