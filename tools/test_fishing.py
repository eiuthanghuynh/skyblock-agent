#!/usr/bin/env python3
"""Offline unit tests for tools/sb_fishing.py and fishing/trophy-fishing CLI integrations."""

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

import sb_fishing  # noqa: E402
import sb_inspect  # noqa: E402
import sb_opt  # noqa: E402


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def _make_fishing_detail(
    *,
    mode: str = "normal",
    fishing_lvl: int = 32,
    combat_lvl: int = 30,
) -> dict:
    return {
        "meta": {
            "ign": "AnglerTest",
            "uuid": "0" * 32,
            "profile_id": "1" * 32,
            "profile_name": "Banana",
            "mode": mode,
        },
        "leveling": {
            "skills": {
                "fishing": {"level": fishing_lvl, "xp": 15_000_000.0},
                "combat": {"level": combat_lvl, "xp": 8_000_000.0},
            },
            "completed_tasks": [
                "TROPHY_COMMON_FROG_BRONZE",
                "TROPHY_COMMON_FROG_SILVER",
                "TROPHY_COMMON_FROG_GOLD",
                "TROPHY_COMMON_FROG_DIAMOND",
                "TROPHY_LEAP_FROG_BRONZE",
                "TROPHY_LEAP_FROG_GOLD",
                "TROPHY_BULLFROG_SILVER",
                "TROPHY_BLOBFISH_DIAMOND",  # CI fish task noise: must NOT pollute 12 frogs
            ],
        },
        "fishing": {
            "trophy_fish": {
                "total_caught": 215,
                "counts": {
                    "sulphur_skitter": 50,
                    "blobfish": 120,
                    "obfuscated_fish_1": 30,
                    "volcanic_stonefish": 15,
                },
                "tiers": {
                    "sulphur_skitter": {"bronze": 30, "silver": 15, "gold": 5, "diamond": 0},
                    "blobfish": {"bronze": 80, "silver": 25, "gold": 12, "diamond": 3},
                    "obfuscated_fish_1": {"bronze": 20, "silver": 8, "gold": 2, "diamond": 0},
                    "volcanic_stonefish": {"bronze": 12, "silver": 3, "gold": 0, "diamond": 0},
                },
                "rewards": [1, 2],
                "last_caught": "BLOBFISH_DIAMOND",
            },
            "items_fished": {
                "total": 4500,
                "normal": 3900,
                "treasure": 310,
                "large_treasure": 45,
                "trophy_fish": 215,
                "trophy_frog": 19,
            },
            "fishing_treasure_caught": 355,
            "fishing_festival_sharks_killed": 42,
        },
        "gear": {
            "armor": [
                {"id": "SILVER_HUNTER_HELMET", "name": "Silver Hunter Helmet"},
                {"id": "SILVER_HUNTER_CHESTPLATE", "name": "Silver Hunter Chestplate"},
                {"id": "SHARK_SCALE_LEGGINGS", "name": "Shark Scale Leggings"},
                {"id": "SHARK_SCALE_BOOTS", "name": "Shark Scale Boots"},
            ],
            "equipment": [
                {"id": "GILLSPLASH_BELT", "name": "Gillsplash Belt"},
                {"id": "GILLSPLASH_CLOAK", "name": "Gillsplash Cloak"},
            ],
            "inventory": [
                {"id": "HELLFIRE_ROD", "name": "Hellfire Rod"},
                {"id": "STARTER_LAVA_ROD", "name": "Starter Lava Rod"},
                {"id": "ROD_OF_THE_SEA", "name": "Rod of the Sea"},
            ],
            "wardrobe": [
                {"id": "RED_SWEATER", "name": "Red Sweater"},
            ],
            "equipment_wardrobe": [],
            "ender_chest": [],
            "personal_vault": [],
            "backpacks": {},
        },
    }


class TestFishingCatalogAndParsing(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_catalog_embedded_028_and_ntfs_separate_repo_resolution(self):
        inst = self.root / "mc"
        _write_json(
            inst / "skyhanni" / "neurepo" / "constants" / "trophyfish.json",
            {
                "SULPHUR_SKITTER": [40, 60, 80, 120],
                "BLOBFISH": [5, 10, 15, 20],
            },
        )
        _write_json(
            inst / "skyhanni" / "shrepo" / "constants" / "TrophyFish.json",
            {
                "trophy_fish": {
                    "sulphurskitter": {
                        "displayName": "§fSulphur Skitter",
                        "description": "§7Caught when standing within §a4 blocks§7 of a Sulphur block.",
                        "rate": 30,
                        "fillet": {"bronze": 40, "silver": 60, "gold": 80, "diamond": 120},
                    }
                }
            },
        )
        _write_json(
            inst / "meowdding-repo-cache" / "pv" / "gear" / "fishing.json",
            {
                "rods": ["STARTER_LAVA_ROD", "HELLFIRE_ROD", "ROD_OF_THE_SEA"],
                "trophy_armor": ["BRONZE_HUNTER_HELMET", "SILVER_HUNTER_HELMET"],
            },
        )

        cat = sb_fishing.load_fishing_catalog(inst)
        self.assertEqual(len(cat["trophy_fish"]), 18)
        self.assertEqual(len(cat["trophy_frogs"]), 12)
        self.assertIn("neurepo/constants/trophyfish.json", cat["sources"])
        self.assertIn("shrepo/constants/TrophyFish.json", cat["sources"])
        self.assertIn("meowdding-repo-cache/pv/gear/fishing.json", cat["sources"])
        # NEU fillet overlay applied cleanly
        self.assertEqual(cat["trophy_fish"]["blobfish"]["fillet"], [5, 10, 15, 20])
        self.assertEqual(cat["trophy_fish"]["sulphur_skitter"]["rate"], 30)

        # 0.28 Lotus Atoll Frog Pity & Buffs
        pity = cat["frog_pity_028"]
        self.assertEqual(pity["diamond_default"], 300)
        self.assertEqual(pity["diamond_common_frog"], 600)
        self.assertEqual(pity["gold_default"], 50)
        self.assertEqual(pity["gold_common_frog"], 100)
        self.assertEqual(cat["trophy_frogs"]["COMMON_FROG"]["diamond_pity"], 600)
        self.assertEqual(cat["trophy_frogs"]["COMMON_FROG"]["gold_pity"], 100)
        self.assertEqual(cat["trophy_frogs"]["LEAP_FROG"]["diamond_pity"], 300)
        self.assertEqual(cat["trophy_frogs"]["LEAP_FROG"]["gold_pity"], 50)

        # 0.28 Seven Seas Fishing Speed caps, Angler Marvin, Outpost, Golden Pearls
        self.assertEqual(
            cat["seven_seas_speed_caps"],
            {"The Shallows": 200, "The Foam": 250, "The Great Blue": 300},
        )
        self.assertEqual(cat["outpost"]["chapters"], 3)
        self.assertIn("Fisherman Gerald", cat["outpost"]["npc"])
        self.assertIn("Rusty Ship Engine", cat["outpost"]["quest_item"])
        self.assertIn("Ship Navigator", cat["outpost"]["navigator_item"])
        self.assertEqual(cat["angler_marvin"]["sea_creatures"], 6)
        self.assertIn("Pearl of the Swamp", cat["golden_pearls"])
        self.assertIn("Pearl of the Lotus", cat["golden_pearls"])

    def test_inspect_parses_18_ci_fish_12_frogs_and_isolates_mod_sources(self):
        inst = self.root / "mc"
        uuid = "0" * 32
        # skyblockapi/trophy_fish.json stores ONLY the 12 Lotus Atoll Trophy Frogs!
        _write_json(
            inst / "config" / "skyblockapi" / "trophy_fish.json",
            {
                "@skyblockapi:version": 0,
                "@skyblockapi:data": {
                    uuid: {
                        "Banana": {
                            "data": {
                                "COMMON_FROG": {"BRONZE": 12, "SILVER": 4, "GOLD": 2, "DIAMOND": 1},
                                "WETLANDS_FROG": {"BRONZE": 3, "SILVER": 0, "GOLD": 0, "DIAMOND": 0},
                                "SULPHUR_SKITTER": {"DIAMOND": 99},  # must NEVER pollute CI fish
                            }
                        }
                    }
                },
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
                                    "crimsonIsle": {
                                        "trophyFishes": {
                                            "sulphurskitter": {"BRONZE": 30, "SILVER": 15, "GOLD": 5},
                                            "karatefish": {"BRONZE": 1},
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            },
        )
        _write_json(
            inst / "config" / "feesh" / "data.json",
            {
                "crimsonIsle": {
                    "thunder": {"catchesSinceLast": 12},
                    "lordJawbus": {"catchesSinceLast": 44},
                },
                "treasureFishing": {"total": {"catches": {"good": 10, "great": 4, "outstanding": 1}}},
            },
        )

        detail = _make_fishing_detail()
        # Inject bogus frog key into API member.trophy_fish; must not create a 19th CI fish or a frog unlock
        detail["fishing"]["trophy_fish"]["counts"]["common_frog"] = 99
        detail["fishing"]["trophy_fish"]["tiers"]["common_frog"] = {"bronze": 99, "silver": 0, "gold": 0, "diamond": 0}

        insp = sb_fishing.build_fishing_inspect(detail, instance_dir=inst)
        self.assertEqual(insp["ci_trophy_fish"]["total_species"], 18)
        self.assertEqual(insp["ci_trophy_fish"]["unlocked_species"], 4)
        self.assertEqual(insp["ci_trophy_fish"]["diamond_species"], 1)
        self.assertEqual(insp["ci_trophy_fish"]["gold_or_better_species"], 3)
        self.assertEqual(insp["ci_trophy_fish"]["by_id"]["blobfish"]["highest_tier"], "diamond")
        # skyblockapi SULPHUR_SKITTER=99 did NOT leak into CI sulphur_skitter
        self.assertEqual(insp["ci_trophy_fish"]["by_id"]["sulphur_skitter"]["highest_tier"], "gold")
        self.assertEqual(insp["ci_trophy_fish"]["by_id"]["sulphur_skitter"]["total_caught"], 50)
        self.assertNotIn("common_frog", insp["ci_trophy_fish"]["by_id"])

        frogs = insp["lotus_trophy_frogs"]
        self.assertEqual(frogs["total_species"], 12)
        self.assertEqual(frogs["api_total_frogs_fished"], 19)
        self.assertEqual(frogs["by_id"]["COMMON_FROG"]["highest_tier"], "diamond")
        self.assertEqual(frogs["by_id"]["LEAP_FROG"]["highest_tier"], "gold")
        self.assertEqual(frogs["by_id"]["BULLFROG"]["highest_tier"], "silver")
        # Local skyblockapi enrichment merged strictly into frogs
        self.assertEqual(frogs["by_id"]["COMMON_FROG"]["local_total"], 19)
        self.assertEqual(frogs["by_id"]["WETLANDS_FROG"]["local_total"], 3)
        self.assertEqual(frogs["local_total_frogs"], 22)
        self.assertEqual(frogs["by_id"]["WETLANDS_FROG"]["local_highest_tier"], "bronze")
        self.assertEqual(frogs["unlocked_species"], 3)  # API completed_tasks unlocks
        self.assertEqual(sb_fishing._CI_SQUASHED_TO_ID["obfuscated1"], "obfuscated_fish_1")
        self.assertEqual(sb_fishing._CI_SQUASHED_TO_ID["obfuscated2"], "obfuscated_fish_2")
        self.assertEqual(sb_fishing._CI_SQUASHED_TO_ID["obfuscated3"], "obfuscated_fish_3")

        # Feesh & SkyHanni local mod references preserved
        self.assertEqual(insp["local_mods"]["feesh"]["crimsonIsle"]["lordJawbus"]["catchesSinceLast"], 44)
        self.assertEqual(insp["local_mods"]["skyhanni_trophy_fish"]["karate_fish"]["bronze"], 1)
        self.assertIn("RED_SWEATER", [g["id"] for g in insp["gear"]["items"]])

        # API-blind disclaimers
        self.assertIn("per-frog", insp["api_blind_disclaimer"].lower())
        self.assertIn("outpost", insp["api_blind_disclaimer"].lower())

    def test_planner_scopes_overlapping_clusters_ironman_and_empty_profile(self):
        detail = _make_fishing_detail()
        plan_all = sb_fishing.compute_trophy_fishing_plan(detail, ironman=True, scope="all")
        self.assertEqual(plan_all["scope"], "all")
        self.assertTrue(plan_all["ironman"])
        self.assertGreater(len(plan_all["clusters"]), 0)
        # Blobfish is already Diamond in _make_fishing_detail -> must NOT appear as missing target
        missing_fish_ids = {t["id"] for t in plan_all["missing_fish"]}
        self.assertNotIn("blobfish", missing_fish_ids)
        self.assertIn("volcanic_stonefish", missing_fish_ids)
        # Common Frog is already Diamond -> must NOT appear as missing frog target
        missing_frog_ids = {t["id"] for t in plan_all["missing_frogs"]}
        self.assertNotIn("COMMON_FROG", missing_frog_ids)
        self.assertIn("CAVE_FROG", missing_frog_ids)
        self.assertIn("BLESSED_FROG", missing_frog_ids)

        # Overlapping condition clusters: Cave + Blessed grouped together, Volcano fish grouped together
        cluster_targets = [
            {t["id"] for t in cl["targets"]}
            for cl in plan_all["clusters"]
        ]
        self.assertTrue(any({"CAVE_FROG", "BLESSED_FROG"}.issubset(s) for s in cluster_targets))
        self.assertTrue(any({"steaming_hot_flounder", "flyfish", "gusher", "volcanic_stonefish"}.issubset(s) for s in cluster_targets))

        # Scope filtering
        plan_fish = sb_fishing.compute_trophy_fishing_plan(detail, scope="fish")
        self.assertEqual(plan_fish["scope"], "fish")
        self.assertTrue(all(cl["domain"] == "crimson_isle" for cl in plan_fish["clusters"]))
        plan_frogs = sb_fishing.compute_trophy_fishing_plan(detail, scope="frogs")
        self.assertEqual(plan_frogs["scope"], "frogs")
        self.assertTrue(all(cl["domain"] == "lotus_atoll" for cl in plan_frogs["clusters"]))

        with self.assertRaises(ValueError):
            sb_fishing.compute_trophy_fishing_plan(detail, scope="invalid")

        txt = sb_fishing.format_trophy_fishing_plan(plan_all)
        self.assertIn("300", txt)
        self.assertIn("600", txt)
        self.assertIn("The Great Blue", txt)
        self.assertIn("Ironman", txt)

        # Empty / early profile + malformed numbers
        empty_insp = sb_fishing.build_fishing_inspect(
            {
                "leveling": {"skills": {"fishing": {"level": True, "xp": float("nan")}}, "completed_tasks": "bad"},
                "fishing": {"trophy_fish": {"total_caught": -5, "counts": "bad"}, "items_fished": {"trophy_frog": -2}},
            }
        )
        self.assertTrue(empty_insp["early_profile"])
        self.assertGreater(len(empty_insp["unlock_checklist"]), 0)
        self.assertEqual(empty_insp["ci_trophy_fish"]["total_caught"], 0)
        self.assertEqual(empty_insp["lotus_trophy_frogs"]["api_total_frogs_fished"], 0)

        empty_plan = sb_fishing.compute_trophy_fishing_plan(None)
        self.assertTrue(empty_plan["early_profile"])
        self.assertGreater(len(empty_plan["unlock_checklist"]), 0)
        self.assertEqual(len(empty_plan["missing_fish"]), 18)
        self.assertEqual(len(empty_plan["missing_frogs"]), 12)


class TestFishingCliIntegration(unittest.TestCase):
    def test_sb_inspect_fishing_json_and_text(self):
        detail = _make_fishing_detail()
        with mock.patch.object(sb_inspect, "_load_config", return_value=({}, "Banana", "0" * 32, None)):
            payload = sb_inspect.inspect_section_json("fishing", detail)
            self.assertEqual(payload["section"], "fishing")
            self.assertEqual(payload["ci_trophy_fish"]["total_species"], 18)
            self.assertEqual(payload["lotus_trophy_frogs"]["total_species"], 12)

            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                sb_inspect.HANDLERS["fishing"](detail, None)
            out = buf.getvalue()
            self.assertIn("Trophy Fish", out)
            self.assertIn("Lotus Atoll Trophy Frogs", out)
            self.assertIn("300", out)

    def test_sb_opt_trophy_fishing_cli_formats_and_ironman_no_network(self):
        detail = _make_fishing_detail(mode="ironman")
        self.assertIn("trophy-fishing", sb_opt._IRONMAN_NO_PRICE_COMMANDS)
        with (
            mock.patch.object(
                sb_opt,
                "_load_runtime_context",
                return_value=(detail, {"profile_name": "Banana"}, sb_opt.sb_prices.MarketPrices(), [], None),
            ),
            mock.patch("urllib.request.urlopen", side_effect=AssertionError("Network call forbidden")),
        ):
            buf_json = io.StringIO()
            with contextlib.redirect_stdout(buf_json):
                rc = sb_opt.main(["trophy-fishing", "--scope", "frogs", "--format", "json"])
            self.assertEqual(rc, 0)
            parsed = json.loads(buf_json.getvalue())
            self.assertEqual(parsed["scope"], "frogs")
            self.assertTrue(parsed["ironman"])

            buf_md = io.StringIO()
            with contextlib.redirect_stdout(buf_md):
                rc_md = sb_opt.main(["--mode", "ironman", "--format", "md", "trophy-fishing"])
            self.assertEqual(rc_md, 0)
            self.assertIn("# Skyblock Optimizer: `trophy-fishing`", buf_md.getvalue())

        # detail is None fallback works offline with exit code 0
        with mock.patch.object(
            sb_opt,
            "_load_runtime_context",
            return_value=(None, {"profile_name": "Banana"}, sb_opt.sb_prices.MarketPrices(), [], None),
        ):
            buf_none = io.StringIO()
            with contextlib.redirect_stdout(buf_none):
                rc_none = sb_opt.main(["trophy-fishing", "--format", "json"])
            self.assertEqual(rc_none, 0)
            parsed_none = json.loads(buf_none.getvalue())
            self.assertTrue(parsed_none["early_profile"])
            self.assertEqual(len(parsed_none["missing_fish"]), 18)


if __name__ == "__main__":
    unittest.main(verbosity=2)
