#!/usr/bin/env python3
"""Unit and integration tests for tools/sb_bestiary.py and bestiary-plan CLI."""

import io
import json
import os
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest import mock

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import sb_bestiary  # noqa: E402
import sb_opt  # noqa: E402

REAL_BESTIARY_PATH = Path(
    r"E:\Modrinth\profiles\SkyBlock Enhanced (Hypixel)\skyhanni\neurepo\constants\bestiary.json"
)


def _sample_bestiary_catalog() -> dict:
    return {
        "brackets": {
            "1": [20, 40, 60, 100, 200, 400, 800, 1400, 2000, 3000],
            "2": [5, 10, 15, 25, 50, 100, 200, 350, 500, 750],
            "4": [2, 4, 6, 10, 15, 20, 25, 35, 50, 75],
        },
        "bracketSets": {
            "CRITTERS": {
                "1": [1, 5, 10, 20, 35, 50, 65, 85, 105, 125],
                "2": [1, 5, 10, 15, 25, 40, 55, 70, 85, 100],
            }
        },
        "dynamic": {
            "name": "§aPrivate Island",
            "mobs": [
                {
                    "name": "§aEnderman",
                    "cap": 50,
                    "bracket": 2,
                    "mobs": ["enderman_1", "enderman_2", "enderman_3"],
                }
            ],
        },
        "hub": {
            "name": "§aHub",
            "mobs": [
                {
                    "name": "§aCrypt Ghoul",
                    "cap": 100,
                    "bracket": 1,
                    "mobs": ["unburried_zombie_30"],
                },
                {
                    "name": "§aHub Zombie",
                    "cap": 30,
                    "bracket": 2,
                    "mobs": ["zombie_1"],
                },
            ],
        },
        "combat_3": {
            "name": "§aThe End",
            "mobs": [
                {
                    "name": "§aZealot",
                    "cap": 100,
                    "bracket": 2,
                    "mobs": ["zealot_enderman_55"],
                }
            ],
        },
        "foraging_2": {
            "name": "§aMoonglade Marsh",
            "mobs": [
                {
                    "name": "§aBambuleaf",
                    "cap": 100,
                    "bracket": 2,
                    # Intentionally omit bracketType / bracketSet to test heuristic
                    "mobs": ["bambuleaf_5"],
                }
            ],
        },
        "lotus_atoll": {
            "name": "§aLotus Atoll",
            "mobs": [
                {
                    "name": "§aSeashine",
                    "cap": 50,
                    "bracket": 2,
                    "mobs": ["sea_shine_12"],
                }
            ],
        },
        "fishing": {
            "name": "§aFishing",
            "hasSubcategories": True,
            "lava": {
                "name": "§cLava",
                "mobs": [
                    {
                        "name": "§aMagma Slug",
                        "cap": 20,
                        "bracket": 4,
                        "mobs": ["magma_slug_200"],
                    }
                ],
            },
        },
        "safari": {
            "name": "§aCritter Safari",
            "hasSubcategories": True,
            "cavern_biome": {
                "name": "§7Cavern Biome",
                "mobs": [
                    {
                        "name": "§aCavernfish",
                        "cap": 125,
                        "bracket": 1,
                        "mobs": ["cavernfish_1"],
                    }
                ],
            },
        },
    }


class TestLoadBestiaryCatalog(unittest.TestCase):
    def test_reads_local_neurepo_first(self):
        with tempfile.TemporaryDirectory() as tmp:
            inst = Path(tmp) / "mc"
            cache_dir = Path(tmp) / "cache"
            local_file = inst / "skyhanni" / "neurepo" / "constants" / "bestiary.json"
            local_file.parent.mkdir(parents=True, exist_ok=True)
            payload = _sample_bestiary_catalog()
            local_file.write_text(json.dumps(payload), encoding="utf-8")

            loaded, stale = sb_bestiary.load_bestiary_catalog(
                inst, cache_dir=cache_dir, allow_network=False
            )
            self.assertFalse(stale)
            self.assertIn("hub", loaded)
            self.assertIn("brackets", loaded)

    def test_cache_hit_and_non_poisoning_on_empty_or_corrupt_payload(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache_dir = Path(tmp) / "cache"
            cache_dir.mkdir(parents=True, exist_ok=True)
            cache_file = cache_dir / "neu_bestiary.json"
            payload = _sample_bestiary_catalog()

            # Network populate succeeds and writes cache
            loaded, stale = sb_bestiary.load_bestiary_catalog(
                None,
                cache_dir=cache_dir,
                refresh=True,
                allow_network=True,
                fetcher=lambda _url: payload,
            )
            self.assertFalse(stale)
            self.assertTrue(cache_file.is_file())
            self.assertIn("foraging_2", loaded)

            # Fresh cache hit does not touch network
            def _boom(_url: str):
                raise AssertionError("network should not be called on fresh cache")

            loaded_cached, stale_cached = sb_bestiary.load_bestiary_catalog(
                None,
                cache_dir=cache_dir,
                refresh=False,
                allow_network=True,
                fetcher=_boom,
            )
            self.assertFalse(stale_cached)
            self.assertIn("hub", loaded_cached)

            # Refresh with empty/invalid payloads must NOT overwrite valid cache
            for bad_payload in (
                {},
                {"brackets": {}},
                {"brackets": {"1": [10]}, "hub": {"mobs": []}},
                ["not", "a", "dict"],
            ):
                loaded_bad, stale_bad = sb_bestiary.load_bestiary_catalog(
                    None,
                    cache_dir=cache_dir,
                    refresh=True,
                    allow_network=True,
                    fetcher=lambda _url, bp=bad_payload: bp,
                )
                self.assertTrue(stale_bad)
                self.assertIn("hub", loaded_bad)
                on_disk = json.loads(cache_file.read_text(encoding="utf-8"))
                self.assertIn("hub", on_disk)

            # Make cache stale, test allow_network=False returns stale cache
            old_ts = time.time() - (sb_bestiary.BESTIARY_CACHE_TTL_SEC + 120)
            os.utime(cache_file, (old_ts, old_ts))
            loaded_offline, stale_offline = sb_bestiary.load_bestiary_catalog(
                None,
                cache_dir=cache_dir,
                refresh=False,
                allow_network=False,
            )
            self.assertTrue(stale_offline)
            self.assertIn("hub", loaded_offline)


class TestParseBestiaryFamilies(unittest.TestCase):
    def test_parses_standard_dynamic_subcategories_and_critters_vs_combat(self):
        families = sb_bestiary.parse_bestiary_families(_sample_bestiary_catalog())
        self.assertEqual(len(families), 8)
        by_name = {f["name"]: f for f in families}

        # Standard island + stripped MC codes
        ghoul = by_name["Crypt Ghoul"]
        self.assertEqual(ghoul["island_key"], "hub")
        self.assertEqual(ghoul["island_name"], "Hub")
        self.assertFalse(ghoul["is_critters"])
        self.assertEqual(ghoul["thresholds"], [20, 40, 60, 100])
        self.assertEqual(ghoul["max_tier"], 4)

        # Custom cap not matching standard bracket step is appended
        hz = by_name["Hub Zombie"]
        self.assertEqual(hz["thresholds"], [5, 10, 15, 25, 30])
        self.assertEqual(hz["max_tier"], 5)

        # Dynamic (Private Island)
        eman = by_name["Enderman"]
        self.assertEqual(eman["island_key"], "dynamic")
        self.assertEqual(eman["island_name"], "Private Island")
        self.assertEqual(eman["mobs"], ["enderman_1", "enderman_2", "enderman_3"])
        self.assertEqual(eman["thresholds"], [5, 10, 15, 25, 50])

        # hasSubcategories (fishing & safari)
        slug = by_name["Magma Slug"]
        self.assertEqual(slug["island_key"], "fishing")
        self.assertEqual(slug["subcategory_key"], "lava")
        self.assertEqual(slug["subcategory_name"], "Lava")
        self.assertFalse(slug["is_critters"])
        self.assertEqual(slug["thresholds"], [2, 4, 6, 10, 15, 20])

        cfish = by_name["Cavernfish"]
        self.assertEqual(cfish["island_key"], "safari")
        self.assertEqual(cfish["subcategory_key"], "cavern_biome")
        self.assertTrue(cfish["is_critters"])
        self.assertEqual(cfish["thresholds"], [1, 5, 10, 20, 35, 50, 65, 85, 105, 125])
        self.assertEqual(cfish["max_tier"], 10)

        # Colliding bracket=2: foraging_2 cap=100 -> CRITTERS 10 tiers; lotus_atoll cap=50 -> Combat 5 tiers
        bambu = by_name["Bambuleaf"]
        self.assertTrue(bambu["is_critters"])
        self.assertEqual(bambu["thresholds"], [1, 5, 10, 15, 25, 40, 55, 70, 85, 100])
        self.assertEqual(bambu["max_tier"], 10)

        seashine = by_name["Seashine"]
        self.assertFalse(seashine["is_critters"])
        self.assertEqual(seashine["thresholds"], [5, 10, 15, 25, 50])
        self.assertEqual(seashine["max_tier"], 5)


class TestComputeBestiaryPlan(unittest.TestCase):
    def test_multi_mob_summing_milestones_ranking_and_unmatched(self):
        catalog = _sample_bestiary_catalog()
        detail = {
            "bestiary": {
                "kills": {
                    # Enderman multi-mob: 10 + 12 + 3 = 25 kills -> tier 4 (thresholds [5,10,15,25,50]) -> next 50, need 25
                    "enderman_1": 10,
                    "enderman_2": 12,
                    "enderman_3": 3,
                    # Crypt Ghoul maxed: 100 kills -> tier 4/4
                    "unburried_zombie_30": 100,
                    # Hub Zombie: 4 kills -> tier 0 -> next 5, need 1
                    "zombie_1": 4,
                    # Zealot: 14 kills -> tier 2 (5, 10) -> next 15, need 1 (tie with Hub Zombie, higher tier wins!)
                    "zealot_enderman_55": 14,
                    # Bambuleaf: 0 kills -> tier 0 -> next 1, need 1
                    # Legacy unmatched keys (>0 kills reported; 0 kills ignored; bool ignored)
                    "cow_1": 3,
                    "emerald_slime_15": 2,
                    "zero_legacy_mob": 0,
                    "bool_guard_mob": True,
                }
            }
        }

        res = sb_bestiary.compute_bestiary_plan(detail, catalog, top=15)
        # Tiers unlocked: Enderman(4) + Crypt Ghoul(4) + Hub Zombie(0) + Zealot(2) + Bambuleaf(0) + Seashine(0) + Magma Slug(0) + Cavernfish(0) = 10
        self.assertEqual(res["total_tiers_unlocked"], 10)
        self.assertEqual(res["total_max_tiers"], 4 + 5 + 5 + 6 + 6 + 10 + 5 + 10)
        self.assertEqual(res["current_milestone"], 1)
        self.assertEqual(res["tiers_to_next_milestone"], 10)
        self.assertEqual(res["milestones_to_next_sb_xp"], 9)
        self.assertEqual(res["hidden_maxed_count"], 1)
        self.assertEqual(res["total_matching"], 7)
        self.assertEqual(res["unmatched_keys"], ["cow_1", "emerald_slime_15"])

        # Ranking check: need=1 items sorted by (-current_tier, name.lower()):
        # Zealot (need=1, tier=2), then Bambuleaf (need=1, tier=0, 'b'), Cavernfish (need=1, tier=0, 'c'), Hub Zombie (need=1, tier=0, 'h')
        names = [f["name"] for f in res["families"]]
        self.assertEqual(
            names[:4], ["Zealot", "Bambuleaf", "Cavernfish", "Hub Zombie"]
        )
        zealot = res["families"][0]
        self.assertEqual(zealot["kills"], 14)
        self.assertEqual(zealot["current_tier"], 2)
        self.assertEqual(zealot["next_tier_threshold"], 15)
        self.assertEqual(zealot["kills_to_next_tier"], 1)
        self.assertAlmostEqual(zealot["effective_sb_xp"], 1.1)

        eman = next(f for f in res["families"] if f["name"] == "Enderman")
        self.assertEqual(eman["kills"], 25)
        self.assertEqual(eman["current_tier"], 4)
        self.assertEqual(eman["kills_to_next_tier"], 25)

        # include_maxed=True reveals Crypt Ghoul
        res_max = sb_bestiary.compute_bestiary_plan(
            detail, catalog, top=0, include_maxed=True
        )
        self.assertEqual(res_max["hidden_maxed_count"], 0)
        self.assertEqual(len(res_max["families"]), 8)
        ghoul = next(f for f in res_max["families"] if f["name"] == "Crypt Ghoul")
        self.assertTrue(ghoul["is_maxed"])
        self.assertIsNone(ghoul["next_tier_threshold"])
        self.assertEqual(ghoul["effective_sb_xp"], 0.0)

        # Island aliases: galatea, private, end
        res_gal = sb_bestiary.compute_bestiary_plan(detail, catalog, island="galatea")
        self.assertEqual(res_gal["island_filter"], "foraging_2")
        self.assertEqual([f["name"] for f in res_gal["families"]], ["Bambuleaf"])

        res_priv = sb_bestiary.compute_bestiary_plan(detail, catalog, island="private")
        self.assertEqual(res_priv["island_filter"], "dynamic")
        self.assertEqual([f["name"] for f in res_priv["families"]], ["Enderman"])

        res_end = sb_bestiary.compute_bestiary_plan(detail, catalog, island="end")
        self.assertEqual(res_end["island_filter"], "combat_3")
        self.assertEqual([f["name"] for f in res_end["families"]], ["Zealot"])

        # Table formatting sanity
        text = sb_bestiary.format_bestiary_plan(res)
        for col in ("Family", "Island", "Scale", "Tier", "Kills", "Next", "Need"):
            self.assertIn(col, text)
        self.assertIn("Zealot", text)

    def test_top_negative_raises_value_error_and_cli_exits_2(self):
        with self.assertRaises(ValueError):
            sb_bestiary.compute_bestiary_plan({}, _sample_bestiary_catalog(), top=-1)

        stderr_buf = io.StringIO()
        with mock.patch.object(
            sb_opt, "_load_runtime_context", side_effect=AssertionError("should not load context")
        ):
            with redirect_stderr(stderr_buf):
                code = sb_opt.main(["bestiary-plan", "--top", "-1"])
        self.assertEqual(code, 2)
        self.assertIn("--top", stderr_buf.getvalue())

    def test_explicit_critters_bypasses_cap_heuristic_and_jerry_alias_and_empty_warning(self):
        catalog = _sample_bestiary_catalog()
        catalog["hub"]["mobs"].append(
            {
                "name": "Hub Critter",
                "cap": 85,
                "bracket": 1,
                "bracketType": "CRITTERS",
                "mobs": ["hub_critter_1"],
            }
        )
        catalog["jerry"] = {
            "name": "Jerry's Workshop",
            "mobs": [{"name": "Frozen Steve", "cap": 100, "bracket": 2, "mobs": ["frozen_steve"]}],
        }
        families = sb_bestiary.parse_bestiary_families(catalog)
        hub_critter = next(f for f in families if f["name"] == "Hub Critter")
        self.assertTrue(hub_critter["is_critters"])
        self.assertEqual(hub_critter["scale"], "Critter")
        self.assertEqual(hub_critter["thresholds"], [1, 5, 10, 20, 35, 50, 65, 85])

        res_jerry = sb_bestiary.compute_bestiary_plan({}, catalog, island="jerrys_workshop")
        self.assertEqual([r["name"] for r in res_jerry["families"]], ["Frozen Steve"])

        # Empty catalog warning in sb_opt.py
        err = io.StringIO()
        out = io.StringIO()
        with (
            mock.patch.object(sb_opt, "_load_runtime_context", return_value=({}, {}, None, [], None)),
            mock.patch.object(sb_bestiary, "load_bestiary_catalog", return_value=({}, True)),
            redirect_stderr(err),
            mock.patch("sys.stdout", out),
        ):
            rc = sb_opt.main(["bestiary-plan"])
        self.assertEqual(rc, 0)
        combined = err.getvalue() + out.getvalue()
        self.assertIn("empty", combined.lower())


class TestRealBestiaryIntegration(unittest.TestCase):
    def test_real_neurepo_bestiary_parses_360_families(self):
        if not REAL_BESTIARY_PATH.is_file():
            self.skipTest(f"Real bestiary.json not found at {REAL_BESTIARY_PATH}")
        data = json.loads(REAL_BESTIARY_PATH.read_text(encoding="utf-8"))
        families = sb_bestiary.parse_bestiary_families(data)
        self.assertEqual(len(families), 360)


if __name__ == "__main__":
    unittest.main()
