#!/usr/bin/env python3
"""Offline unit tests for tools/sb_foraging.py and foraging/safari/hotf-plan CLI integrations."""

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

import sb_foraging  # noqa: E402
import sb_inspect  # noqa: E402
import sb_opt  # noqa: E402
import sb_prices  # noqa: E402


def _make_foraging_detail(
    *,
    mode: str = "normal",
    hotf_tier: int = 8,
    foraging_lvl: int = 52,
    hunting_lvl: int = 18,
    cotf_lvl: int = 2,
) -> dict:
    return {
        "meta": {
            "ign": "ForagerTest",
            "uuid": "0" * 32,
            "profile_id": "1" * 32,
            "profile_name": "Banana",
            "mode": mode,
        },
        "leveling": {
            "skills": {
                "foraging": {"level": foraging_lvl, "xp": 120_000_000},
                "hunting": {"level": hunting_lvl, "xp": 250_000},
            }
        },
        "hotf": {
            "tier": hotf_tier,
            "xp": 547_000.0 if hotf_tier >= 8 else 12_000.0,
            "selected_ability": "axe_toss",
            "tokens_spent": 11,
            "forest_whispers": {"available": 150_000, "spent": 200_000, "total": 350_000},
            "desert_whispers": {"available": 250_000, "spent": 180_000, "total": 430_000},
            "nodes": {
                "sweep": 20,
                "foraging_fortune": 25,
                "luck_of_the_forest": 15,
                "hunters_luck": 10,
                "daily_wishes": 10,
                "250_gifts": 10,
                "center_of_the_forest": cotf_lvl,
                "axe_toss": 1,
            },
            "toggles": {"sweep": True, "axe_toss": True, "half_empty": False},
            "daily_trees_cut": 120,
            "daily_trees_cut_day": 42,
            "daily_log_cut": 980,
            "daily_log_cut_day": 42,
            "daily_gifts": 88,
        },
        "foraging": {
            "starlyn_pbs": {"fig": 12_500, "mangrove": 9_400, "helix": 8_100},
            "tree_gifts": {"fig": 310, "mangrove": 160, "helix": 45},
            "fish_family": ["MOONGILL", "MANGROVE_TROUT"],
            "extra_level_cap": 4,
        },
        "safari": {
            "discovered_critters": ["CAVERNFISH", "FLITTER", "FOXTROT", "AREITA", "STRONGARM"],
            "discovered_sparkling_critters": ["CAVERNFISH", "FOXTROT"],
            "total_captured_sparkling_critters": 7,
            "milestone_claimed_tiers": [5, 25, 50],
            "tickets": {"basic": 3, "advanced": 1},
            "biome_captures": {"cavern": 20, "forest": 22, "haunted": 12, "icy": 8},
        },
        "gear": {
            "armor": [
                {"id": "CANOPY_HELMET", "name": "Canopy Helmet"},
                {"id": "FIG_CHESTPLATE", "name": "Fig Chestplate"},
            ],
            "equipment": [
                {"id": "DAVIDS_CLOAK", "name": "David's Cloak"},
                {"id": "SAFARI_BELT", "name": "Safari Belt"},
            ],
            "inventory": [
                {"id": "FIGSTONE_AXE", "name": "Figstone Splitter"},
                {"id": "VINERIP_LASSO", "name": "Vinerip Lasso"},
            ],
            "wardrobe": [],
            "equipment_wardrobe": [],
            "ender_chest": [],
            "personal_vault": [],
            "backpacks": {},
        },
    }


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


class TestForaging(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_hotf_formula_overlay_prefers_meowdding_over_incomplete_hotflayout(self):
        # 1. Incomplete hotflayout.json (empty cost strings) must fall back to embedded baseline
        inst_hl = self.root / "inst_hotflayout"
        _write_json(
            inst_hl / "skyhanni" / "neurepo" / "constants" / "hotflayout.json",
            {
                "hotf": {
                    "perks": {
                        "sweep": {
                            "name": "Sweep",
                            "x": 3,
                            "y": 7,
                            "maxLevel": 50,
                            "powder": "FOREST_WHISPERS",
                            "cost": "",
                        },
                        "foraging_fortune": {
                            "name": "Foraging Fortune",
                            "x": 3,
                            "y": 6,
                            "maxLevel": 50,
                            "powder": "FOREST_WHISPERS",
                            "cost": "",
                        },
                    }
                }
            },
        )
        cat_hl = sb_foraging.load_foraging_catalog(inst_hl)
        self.assertEqual(cat_hl["hotf_max_tier"], 8)
        self.assertEqual(cat_hl["hotf_max_xp"], 547_000)
        self.assertEqual(cat_hl["hotf_perk_count"], 36)
        self.assertEqual(cat_hl["hotf_perks"]["sweep"]["cost_formula"], "floor((level + 1)^3)")
        self.assertEqual(cat_hl["hotf_perks"]["sweep"]["whisper"], "FOREST")
        self.assertEqual(cat_hl["hotf_perks"]["foraging_fortune"]["cost_formula"], "floor((level + 1)^3.05)")

        # 2. When meowdding-repo-cache/foraging/hotf.json is present, prefer it over hotflayout.json
        inst_both = self.root / "inst_both"
        _write_json(
            inst_both / "skyhanni" / "neurepo" / "constants" / "hotflayout.json",
            {"hotf": {"perks": {"sweep": {"name": "Sweep", "x": 3, "y": 7, "maxLevel": 50, "cost": ""}}}},
        )
        _write_json(
            inst_both / "meowdding-repo-cache" / "foraging" / "hotf.json",
            [
                {
                    "type": "PERK",
                    "id": "sweep",
                    "location": [3, 0],
                    "max_level": 50,
                    "cost": {"type": "WHISPER", "kind": "FOREST"},
                    "cost_formula": "floor((level + 1)^3.15)",
                    "name": "Sweep",
                },
                {
                    "type": "PERK",
                    "id": "forest_strength",
                    "location": [5, 7],
                    "max_level": 50,
                    "cost": {"type": "WHISPER", "kind": "FOREST"},  # known upstream quirk at T8
                    "cost_formula": "floor((level + 1)^3.4)",
                    "name": "Forest Strength",
                },
            ],
        )
        _write_json(
            inst_both / "meowdding-repo-cache" / "pv" / "foraging.json",
            {
                "misc": {"agatha_power": 5, "miria_power": 5},
                "tree_gifts": {"fig": [10, 15, 75, 150, 250, 500, 1500]},
            },
        )
        _write_json(
            inst_both / "meowdding-repo-cache" / "pv" / "safari.json",
            {
                "milestones": [5, 25, 50, 100, 150, 250, 350, 450, 600, 750],
                "critters": [
                    {"id": "CAVERNFISH", "name": "Cavernfish", "attribute": "attribute:c41", "biome": "CAVERN"}
                ],
            },
        )
        _write_json(
            inst_both / "skyhanni" / "shrepo" / "constants" / "foraging" / "StarlynContestRewards.json",
            {"common": {"min_points": 25, "hotf_exp": 100}},
        )
        _write_json(
            inst_both / "skyhanni" / "shrepo" / "constants" / "foraging" / "TreeGiftBonusDrops.json",
            {"uncommon_drops": ["STRETCHING_STICKS", "DEEP_ROOT"]},
        )

        cat_both = sb_foraging.load_foraging_catalog(inst_both)
        self.assertIn("meowdding-repo-cache/foraging/hotf.json", cat_both["sources"])
        self.assertNotIn("neurepo/constants/hotflayout.json", cat_both["sources"])
        self.assertEqual(cat_both["hotf_perks"]["sweep"]["cost_formula"], "floor((level + 1)^3.15)")
        # T8 forest_strength MUST still use DESERT whispers despite upstream meowdding typo
        self.assertEqual(cat_both["hotf_perks"]["forest_strength"]["tier"], 8)
        self.assertEqual(cat_both["hotf_perks"]["forest_strength"]["whisper"], "DESERT")
        self.assertIn("meowdding-repo-cache/pv/foraging.json", cat_both["sources"])
        self.assertIn("meowdding-repo-cache/pv/safari.json", cat_both["sources"])
        self.assertIn("shrepo/constants/foraging/StarlynContestRewards.json", cat_both["sources"])
        self.assertIn("shrepo/constants/foraging/TreeGiftBonusDrops.json", cat_both["sources"])

    def test_whisper_separation_and_center_of_the_forest_warning(self):
        detail = _make_foraging_detail(cotf_lvl=2)
        res = sb_foraging.compute_hotf_plan(detail, goal="whispers")
        by_id = {r["id"]: r for r in res["recommendations"]}

        # T1-3 use FOREST, T4-8 use DESERT
        self.assertEqual(by_id["luck_of_the_forest"]["whisper"], "FOREST")
        self.assertEqual(by_id["foraging_fortune"]["whisper"], "FOREST")
        self.assertEqual(by_id["daily_wishes"]["whisper"], "DESERT")
        self.assertEqual(by_id["250_gifts"]["whisper"], "DESERT")

        # Center of the Forest Lv 2 -> Lv 3 costs 100,000 FOREST & warns non-refundable
        cotf = by_id["center_of_the_forest"]
        self.assertEqual(cotf["current_level"], 2)
        self.assertEqual(cotf["next_cost"], 100_000)
        self.assertEqual(cotf["whisper"], "FOREST")
        self.assertTrue(cotf["non_refundable"])
        self.assertIn("non-refundable", cotf["warning"].lower())

        # Lv 3 -> Lv 4 costs 200,000 DESERT & warns non-refundable
        detail_lv3 = _make_foraging_detail(cotf_lvl=3)
        res_lv3 = sb_foraging.compute_hotf_plan(detail_lv3, goal="whispers")
        cotf_lv3 = next(r for r in res_lv3["recommendations"] if r["id"] == "center_of_the_forest")
        self.assertEqual(cotf_lv3["next_cost"], 200_000)
        self.assertEqual(cotf_lv3["whisper"], "DESERT")
        self.assertTrue(cotf_lv3["non_refundable"])

        txt = sb_foraging.format_hotf_plan(res)
        self.assertIn("NON-REFUNDABLE", txt.upper())
        self.assertIn("Center of the Forest", txt)

    def test_foraging_inspect_cap57_daily_caps_and_galatea_items_hint(self):
        inst = self.root / "mc"
        uuid = "0" * 32
        _write_json(
            inst / "config" / "skyocean" / "data" / uuid / "Banana" / "galatea_items.json",
            {
                "@skyocean:version": 0,
                "@skyocean:data": {
                    "huntaxeItem": {
                        "id": "minecraft:diamond_sword",
                        "count": 1,
                        "components": {
                            "minecraft:custom_name": {"text": "Sharp Aspect of the Dragons"},
                            "minecraft:custom_data": {"id": "ASPECT_OF_THE_DRAGON"},
                        },
                    },
                    "toolkitItems": [],
                },
            },
        )
        _write_json(
            inst / "config" / "skyblockapi" / "whisper.json",
            {
                "@skyblockapi:data": {
                    uuid: {
                        "Banana": {
                            "currentLoadoutName": "Main",
                            "total": {"FOREST": 400_000, "DESERT": 500_000},
                            "loadouts": [
                                {"name": "Main", "index": 0, "currencySpent": {"FOREST": 200_000, "DESERT": 180_000}}
                            ],
                        }
                    }
                }
            },
        )
        _write_json(
            inst / "config" / "skyhanni" / "config.json",
            {
                "storage": {
                    "players": {
                        uuid: {
                            "profiles": {
                                "Banana": {
                                    "foraging": {"starlynDaily": 2},
                                }
                            }
                        }
                    }
                }
            },
        )

        detail = _make_foraging_detail()
        insp = sb_foraging.build_foraging_inspect(detail, instance_dir=inst)

        # Foraging 57 breakdown
        cap = insp["level_cap"]
        self.assertEqual(cap["base_cap"], 50)
        self.assertEqual(cap["collection_milestones_max"], 3)
        self.assertEqual(cap["agatha_max"], 2)
        self.assertEqual(cap["miria_max"], 2)
        self.assertEqual(cap["total_cap"], 57)
        self.assertEqual(cap["extra_level_cap_unlocked"], 4)
        self.assertEqual(cap["current_cap"], 54)

        # Daily caps
        dc = insp["daily_caps"]
        self.assertEqual(dc["starlyn_contests_cap"], 3)
        self.assertEqual(dc["starlyn_hotf_xp_each"], 1200)
        self.assertEqual(dc["starlyn_whispers_at_hotf8"], 1200)
        self.assertEqual(dc["tree_gifts_cap"], 250)
        self.assertEqual(dc["daily_gifts"], 88)
        self.assertEqual(dc["daily_trees_cut"], 120)
        self.assertEqual(dc["unclaimed_rewards_cap"], 28)

        # Gear from detail["gear"], huntaxeItem treated ONLY as absorbed weapon hint
        gear_ids = {g["id"] for g in insp["foraging_gear"]}
        self.assertIn("FIGSTONE_AXE", gear_ids)
        self.assertIn("CANOPY_HELMET", gear_ids)
        self.assertNotIn("ASPECT_OF_THE_DRAGON", gear_ids)
        self.assertEqual(insp["absorbed_weapon"]["id"], "ASPECT_OF_THE_DRAGON")
        self.assertIn("absorbed weapon", insp["absorbed_weapon"]["note"].lower())

        # Hina & Helia API-blind note
        self.assertEqual(insp["hina"]["chapters"], 7)
        self.assertEqual(insp["helia"]["chapters"], 7)
        self.assertEqual(insp["helia"]["tasks"], 63)
        self.assertIn("not exposed", insp["api_blind_disclaimer"].lower())

        txt = sb_foraging.format_foraging_inspect(insp)
        self.assertIn("50 + 3 collection + 2 Agatha + 2 Miria = 57", txt)
        self.assertIn("Absorbed Weapon", txt)
        self.assertIn("Hina", txt)
        self.assertIn("Helia", txt)

    def test_safari_inspect_37_critters_milestones_and_locked_checklist(self):
        detail = _make_foraging_detail()
        insp = sb_foraging.build_safari_inspect(detail)
        self.assertTrue(insp["requirements_met"])
        self.assertEqual(insp["total_critters"], 37)
        self.assertEqual(insp["discovered_count"], 5)
        self.assertEqual(insp["discovered_sparkling_count"], 2)
        self.assertEqual(insp["total_captured_sparkling_critters"], 7)
        self.assertEqual(len(insp["biomes"]), 4)
        self.assertEqual(insp["biomes"]["CAVERN"]["total"], 9)
        self.assertEqual(insp["biomes"]["FOREST"]["total"], 9)
        self.assertEqual(insp["biomes"]["HAUNTED"]["total"], 10)
        self.assertEqual(insp["biomes"]["ICY"]["total"], 9)
        self.assertEqual(len(insp["milestones"]), 10)
        self.assertEqual([m["threshold"] for m in insp["milestones"]], [5, 25, 50, 100, 150, 250, 350, 450, 600, 750])
        self.assertEqual(insp["milestones_claimed_count"], 3)

        # Locked early-game profile
        locked_detail = _make_foraging_detail(hotf_tier=3, foraging_lvl=10, hunting_lvl=12)
        locked_detail["safari"] = {}
        insp_locked = sb_foraging.build_safari_inspect(locked_detail)
        self.assertFalse(insp_locked["requirements_met"])
        checklist_text = "\n".join(insp_locked["unlock_checklist"])
        self.assertIn("Foraging 12", checklist_text)
        self.assertIn("Hunting 15", checklist_text)
        self.assertIn("HOTF 4", checklist_text)

        # Malformed/bool/NaN safety
        bad = {
            "leveling": {"skills": {"foraging": {"level": True}, "hunting": float("nan")}},
            "hotf": {"tier": True, "xp": float("inf")},
            "safari": {
                "discovered_critters": "not_a_list",
                "total_captured_sparkling_critters": -5,
                "milestone_claimed_tiers": [True, "bad", 25],
                "biome_captures": {"cavern": -10, "forest": True},
            },
        }
        insp_bad = sb_foraging.build_safari_inspect(bad)
        self.assertEqual(insp_bad["total_captured_sparkling_critters"], 0)
        self.assertTrue(len(json.dumps(insp_bad, allow_nan=False)) > 0)

    def test_hotf_plan_goals_and_cli_integration(self):
        detail = _make_foraging_detail()
        for goal in ("whispers", "fortune", "safari"):
            res = sb_foraging.compute_hotf_plan(detail, goal=goal)
            self.assertEqual(res["goal"], goal)
            self.assertEqual(res["hotf_max_tier"], 8)
            self.assertEqual(res["hotf_max_xp"], 547_000)
            self.assertEqual(res["hotf_perk_count"], 36)
            self.assertTrue(len(res["recommendations"]) > 0)

        res_w = sb_foraging.compute_hotf_plan(detail, goal="whispers")
        res_f = sb_foraging.compute_hotf_plan(detail, goal="fortune")
        res_s = sb_foraging.compute_hotf_plan(detail, goal="safari")
        self.assertNotEqual(
            [r["id"] for r in res_w["recommendations"][:3]],
            [r["id"] for r in res_f["recommendations"][:3]],
        )
        self.assertNotEqual(
            [r["id"] for r in res_f["recommendations"][:3]],
            [r["id"] for r in res_s["recommendations"][:3]],
        )

        with self.assertRaises(ValueError):
            sb_foraging.compute_hotf_plan(detail, goal="invalid")
        with self.assertRaises(ValueError):
            sb_foraging.compute_hotf_plan(detail, top=True)  # type: ignore[arg-type]

        # sb_inspect foraging & safari (text + json)
        with (
            mock.patch.object(sb_inspect, "load_detail", return_value=detail),
            mock.patch.object(sb_inspect, "_load_config", return_value=({}, "Banana", "0" * 32, None)),
        ):
            for sec in ("foraging", "safari"):
                buf_json = io.StringIO()
                with contextlib.redirect_stdout(buf_json):
                    sb_inspect.main([sec, "--format", "json"])
                parsed = json.loads(buf_json.getvalue())
                self.assertEqual(parsed["section"], sec)

                buf_txt = io.StringIO()
                with contextlib.redirect_stdout(buf_txt):
                    sb_inspect.main([sec])
                self.assertTrue(len(buf_txt.getvalue().strip()) > 0)

        # sb_opt hotf-plan --goal safari --format md before subcommand
        with mock.patch.object(
            sb_opt,
            "_load_runtime_context",
            return_value=(detail, {"profile_name": "Banana"}, sb_prices.MarketPrices(), [], None),
        ):
            buf_md = io.StringIO()
            with contextlib.redirect_stdout(buf_md):
                rc = sb_opt.main(["--format", "md", "hotf-plan", "--goal", "safari"])
            self.assertEqual(rc, 0)
            md_out = buf_md.getvalue()
            self.assertIn("# Skyblock Optimizer: `hotf-plan`", md_out)
            self.assertIn("Hina", md_out)
            self.assertIn("Helia", md_out)

        # Ironman --mode auto skips market prices & detail=None fallback exits 0
        im_detail_path = self.root / "im_detail.json"
        _write_json(im_detail_path, _make_foraging_detail(mode="ironman"))
        with (
            mock.patch.object(sb_opt, "_load_config_dict", return_value={"profile_name": "Banana"}),
            mock.patch.object(sb_opt.mc_local, "get_mc_instance_dir", return_value=None),
            mock.patch.object(sb_opt.sb_sync, "DETAIL_PATH", im_detail_path),
            mock.patch.object(
                sb_prices,
                "load_market_prices",
                side_effect=AssertionError("Should skip market prices for hotf-plan"),
            ),
        ):
            buf_im = io.StringIO()
            with contextlib.redirect_stdout(buf_im):
                rc_im = sb_opt.main(["hotf-plan", "--mode", "auto", "--format", "json"])
            self.assertEqual(rc_im, 0)
            self.assertEqual(json.loads(buf_im.getvalue())["goal"], "whispers")

        with mock.patch.object(
            sb_opt,
            "_load_runtime_context",
            return_value=(None, {"profile_name": "Banana"}, sb_prices.MarketPrices(), [], None),
        ):
            buf_none = io.StringIO()
            with contextlib.redirect_stdout(buf_none):
                rc_none = sb_opt.main(["hotf-plan", "--format", "json"])
            self.assertEqual(rc_none, 0)
            self.assertTrue(json.loads(buf_none.getvalue())["early_profile"])

    def test_v050_final_fix_wave_perks_dedup_whisper_guard_and_meowdding_cost(self):
        # 1. Live smoke Perks 43/36 regression: sbapi display names + non-perk keys must not double-count
        inst = self.root / "inst_hotf_dedup"
        uuid = "0" * 32
        _write_json(
            inst / "config" / "skyblockapi" / "hotf.json",
            {
                "@skyblockapi:data": {
                    uuid: {
                        "Banana": {
                            "currentLoadoutName": "Main",
                            "loadouts": [
                                {
                                    "name": "Main",
                                    "index": 0,
                                    "perks": {
                                        "Sweep": {"level": 26, "unlocked": True, "disabled": False},
                                        "Foraging Fortune": {"level": 11, "unlocked": True, "disabled": False},
                                        "Hunter's Luck": {"level": 13, "unlocked": True, "disabled": False},
                                        "Galatea's Might": {"level": 1, "unlocked": True, "disabled": False},
                                        "Iron Lungs": {"level": 1, "unlocked": True, "disabled": False},
                                        "Two-for-one": {"level": 1, "unlocked": True, "disabled": False},
                                        "Center of the Forest": {"level": 2, "unlocked": True, "disabled": False},
                                        "Beekeeper": {"level": 1, "unlocked": False, "disabled": False},
                                    },
                                }
                            ],
                        }
                    }
                }
            },
        )
        # Non-dict total/spent/available in whisper.json must not crash
        _write_json(
            inst / "config" / "skyblockapi" / "whisper.json",
            {
                "@skyblockapi:data": {
                    uuid: {
                        "Banana": {
                            "total": "corrupt",
                            "spent": [],
                            "available": None,
                        }
                    }
                }
            },
        )
        detail = _make_foraging_detail()
        detail["hotf"]["forest_whispers"] = {}
        detail["hotf"]["nodes"].update({"enabled": 1, "tier_1": 1, "toggle_sweep": 1, "iron_lungs": 1})
        insp = sb_foraging.build_foraging_inspect(detail, instance_dir=inst)
        self.assertLessEqual(insp["hotf"]["unlocked_perks_count"], 36)
        self.assertEqual(insp["hotf"]["unlocked_perks_count"], 11)
        self.assertNotIn("Sweep", insp["hotf"]["nodes"])
        self.assertNotIn("enabled", insp["hotf"]["nodes"])
        self.assertIn("two_for_one", insp["hotf"]["nodes"])

        # 2. inspect_section_json("foraging") exposes enriched hotf without redundant raw overwrite
        sec = sb_inspect.inspect_section_json("foraging", detail)
        self.assertIn("unlocked_perks_count", sec["hotf"])

        # 3. meowdding hotf.json uses next_level = cur_level + 1 (Wiki Sweep 1->2 = 27, 49->50 = 132,651, Timber 1->2 = 59,049)
        cat = sb_foraging.load_foraging_catalog(None)
        sweep = cat["hotf_perks"]["sweep"]
        timber = cat["hotf_perks"]["timber"]
        self.assertEqual(sb_foraging._next_perk_whisper_cost(sweep, 0, hotf_tier=8), ("NONE", 0))
        self.assertEqual(sb_foraging._next_perk_whisper_cost(sweep, 1, hotf_tier=8), ("FOREST", 27))
        self.assertEqual(sb_foraging._next_perk_whisper_cost(sweep, 49, hotf_tier=8), ("FOREST", 132_651))
        self.assertEqual(sb_foraging._next_perk_whisper_cost(timber, 1, hotf_tier=8), ("DESERT", 59_049))


if __name__ == "__main__":
    unittest.main(verbosity=2)
