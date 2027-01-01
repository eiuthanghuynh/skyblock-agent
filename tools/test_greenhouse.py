#!/usr/bin/env python3
"""Offline unit tests for tools/sb_greenhouse.py (Task 2: catalog, codec, validator, preset audit)."""

import base64
import sys
import unittest
import zlib
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import sb_garden  # noqa: E402
import sb_greenhouse  # noqa: E402


def _raw_deflate_b64url(text: str) -> str:
    comp = zlib.compressobj(level=9, wbits=-15)
    raw = comp.compress(text.encode("utf-8")) + comp.flush()
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


class TestGreenhouseCatalog(unittest.TestCase):
    def test_catalog_counts_ids_and_default_tiles(self):
        self.assertEqual(sb_greenhouse.GRID_SIZE, 10)
        self.assertEqual(sb_greenhouse.TOTAL_CELLS, 100)
        self.assertEqual(sb_greenhouse.MAX_DECOMPRESSED_BYTES, 4096)
        self.assertEqual(len(sb_greenhouse.CROP_IDS), 17)
        self.assertEqual(len(sb_greenhouse.MUTATION_IDS), 40)
        self.assertEqual(len(sb_greenhouse.GROUND_TYPES), 6)
        self.assertEqual(len(sb_greenhouse.CROP_CATALOG), 17)
        self.assertEqual(len(sb_greenhouse.MUTATION_CATALOG), 40)
        self.assertEqual(len(sb_greenhouse.DEFAULT_UNLOCKED_CELLS), 12)
        self.assertEqual(sb_greenhouse.DEFAULT_UNLOCKED_CELLS, sb_garden.GREENHOUSE_DEFAULT_UNLOCKED_TILES)

    def test_all_40_mutations_have_valid_requirements_and_ground(self):
        valid_plants = set(sb_greenhouse.CROP_CATALOG) | set(sb_greenhouse.MUTATION_CATALOG)
        valid_grounds = set(sb_greenhouse.GROUND_TYPES)

        for cid, crop in sb_greenhouse.CROP_CATALOG.items():
            self.assertIn(crop["ground"], valid_grounds, f"crop {cid} ground")
            self.assertEqual(crop["size"], 1)

        self.assertEqual(sb_greenhouse.CROP_CATALOG["sunflower"]["garden_level_req"], 11)
        self.assertEqual(sb_greenhouse.CROP_CATALOG["moonflower"]["garden_level_req"], 11)
        self.assertEqual(sb_greenhouse.CROP_CATALOG["wild_rose"]["garden_level_req"], 12)
        self.assertEqual(sb_greenhouse.CROP_CATALOG["wheat"]["garden_level_req"], 1)
        self.assertEqual(sb_greenhouse.CROP_CATALOG["sunflower"]["bz_id"], "DOUBLE_PLANT")
        self.assertEqual(sb_greenhouse.CROP_CATALOG["cocoa_beans"]["bz_id"], "INK_SACK:3")
        self.assertEqual(sb_greenhouse.CROP_CATALOG["nether_wart"]["bz_id"], "NETHER_STALK")
        self.assertIsNone(sb_greenhouse.CROP_CATALOG["fire"]["bz_id"])

        for mid, mut in sb_greenhouse.MUTATION_CATALOG.items():
            self.assertIn(mut["ground"], valid_grounds, f"mutation {mid} ground")
            self.assertIn(mut["size"], (1, 2, 3), f"mutation {mid} size")
            self.assertIsInstance(mut["requirements"], tuple)
            for req_crop, req_count in mut["requirements"]:
                self.assertIn(req_crop, valid_plants, f"{mid} req {req_crop}")
                self.assertGreater(req_count, 0)
            self.assertIsInstance(mut["drops"], dict)
            if mid == "jerryflower":
                self.assertIsNone(mut["bz_id"])
            else:
                self.assertEqual(mut["bz_id"], mid.upper())


class TestUnlockedMask(unittest.TestCase):
    def test_build_unlocked_mask_axis_mapping(self):
        mask = sb_greenhouse.build_unlocked_mask([{"x": 6, "z": 3}])
        self.assertIn((3, 6), mask)
        self.assertNotIn((6, 3), mask)
        self.assertEqual(len(mask), 13)

        only_custom = sb_greenhouse.build_unlocked_mask(
            [{"x": 6, "z": 3}, {"x": True, "z": 2}, {"x": 10, "z": 0}, {"x": -1, "z": 1}],
            include_default=False,
        )
        self.assertEqual(only_custom, {(3, 6)})


class TestSkyShardsCodec(unittest.TestCase):
    def test_extract_layout_code_variants(self):
        self.assertEqual(
            sb_greenhouse.extract_layout_code("https://greenhouse.skyshards.com/designer?layout=abc_123-XYZ"),
            ("skyshards", "abc_123-XYZ"),
        )
        self.assertEqual(
            sb_greenhouse.extract_layout_code("https://api.skyshards.com/share/shareCode99"),
            ("skyshards", "shareCode99"),
        )
        self.assertEqual(
            sb_greenhouse.extract_layout_code("https://skymutations.eu/?layout=mutCode1"),
            ("skymutations", "mutCode1"),
        )
        self.assertEqual(
            sb_greenhouse.extract_layout_code("  rawCode_42  "),
            ("unknown", "rawCode_42"),
        )
        self.assertEqual(
            sb_greenhouse.extract_layout_code("?foo=1&layout=paramCode"),
            ("unknown", "paramCode"),
        )
        self.assertEqual(
            sb_greenhouse.extract_layout_code("evil.com/?ref=skyshards.com&layout=ABC"),
            ("unknown", "ABC"),
        )
        self.assertEqual(
            sb_greenhouse.extract_layout_code("greenhouse.skyshards.com/designer?layout=ok123"),
            ("skyshards", "ok123"),
        )

    def test_round_trip_1x1_and_url(self):
        inputs = [
            {"crop_id": "wheat", "row": 4, "col": 3},
            {"crop_id": "wheat", "row": 4, "col": 5},
        ]
        targets = [{"crop_id": "dustgrain", "row": 4, "col": 4}]
        ground_tiles = [{"ground": "soul_sand", "row": 3, "col": 4}]

        code = sb_greenhouse.encode_skyshards_layout(inputs, targets, ground_tiles)
        url = sb_greenhouse.skyshards_designer_url(code)
        self.assertTrue(url.startswith("https://greenhouse.skyshards.com/designer?layout="))

        decoded = sb_greenhouse.decode_skyshards_layout(url)
        self.assertEqual(decoded["grid_size"], 10)
        self.assertEqual(decoded["inputs"], inputs)
        self.assertEqual(decoded["targets"], targets)
        self.assertEqual(decoded["ground_tiles"], ground_tiles)

    def test_round_trip_multitile_2x2_and_3x3(self):
        inputs = [
            {"crop_id": "duskbloom", "row": 2, "col": 3},
            {"crop_id": "creambloom", "row": 6, "col": 6},
        ]
        targets = [
            {"crop_id": "noctilume", "row": 3, "col": 4},
            {"crop_id": "snoozling", "row": 6, "col": 2},
        ]
        code = sb_greenhouse.encode_skyshards_layout(inputs, targets)
        decoded = sb_greenhouse.decode_skyshards_layout(code)
        self.assertEqual(decoded["inputs"], inputs)
        self.assertEqual(decoded["targets"], targets)
        self.assertEqual(decoded["ground_tiles"], [])

    def test_round_trip_two_letter_mode_over_26_crops(self):
        many_crops = list(sb_greenhouse.CROP_IDS) + list(sb_greenhouse.MUTATION_IDS[:12])
        inputs = []
        for idx, cid in enumerate(many_crops):
            inputs.append({"crop_id": cid, "row": idx // 10, "col": idx % 10})
        targets = [{"crop_id": "timestalk", "row": 9, "col": 9}]
        ground_tiles = [{"ground": "end_stone", "row": 9, "col": 8}]

        code = sb_greenhouse.encode_skyshards_layout(inputs, targets, ground_tiles)
        decoded = sb_greenhouse.decode_skyshards_layout(code)
        self.assertEqual(decoded["inputs"], inputs)
        self.assertEqual(decoded["targets"], targets)
        self.assertEqual(decoded["ground_tiles"], ground_tiles)

    def test_codec_rejects_invalid_encode_inputs(self):
        with self.assertRaises(ValueError):
            sb_greenhouse.encode_skyshards_layout([{"crop_id": "unknown_crop", "row": 4, "col": 4}], [])
        with self.assertRaises(ValueError):
            sb_greenhouse.encode_skyshards_layout([{"crop_id": "wheat", "row": 10, "col": 4}], [])
        with self.assertRaises(ValueError):
            sb_greenhouse.encode_skyshards_layout(
                [{"crop_id": "wheat", "row": 4, "col": 4}],
                [{"crop_id": "dustgrain", "row": 4, "col": 4}],
            )
        with self.assertRaises(ValueError):
            sb_greenhouse.encode_skyshards_layout([], [{"crop_id": "wheat", "row": 4, "col": 4}])
        with self.assertRaises(ValueError):
            sb_greenhouse.encode_skyshards_layout([], [], [{"ground": "lava", "row": 4, "col": 4}])

    def test_decode_rejects_zip_bomb_and_corrupt_payloads(self):
        bomb_code = _raw_deflate_b64url("0|17|" + ("." * 5000))
        with self.assertRaises(ValueError):
            sb_greenhouse.decode_skyshards_layout(bomb_code)

        bad_index_code = _raw_deflate_b64url("2r|17|" + ("." * 100))  # 2r = 99 in base36
        with self.assertRaises(ValueError):
            sb_greenhouse.decode_skyshards_layout(bad_index_code)

        bad_len_code = _raw_deflate_b64url("0|17|" + ("." * 99))
        with self.assertRaises(ValueError):
            sb_greenhouse.decode_skyshards_layout(bad_len_code)

        with self.assertRaises(ValueError):
            sb_greenhouse.decode_skyshards_layout("!!!not-valid-base64!!!")


class TestLayoutValidator(unittest.TestCase):
    def setUp(self):
        self.default_mask = sb_greenhouse.build_unlocked_mask(None)

    def test_valid_dustgrain_and_gloomgourd_layouts(self):
        res_dust = sb_greenhouse.validate_layout(
            self.default_mask,
            [
                {"crop_id": "wheat", "row": 4, "col": 3},
                {"crop_id": "wheat", "row": 4, "col": 5},
            ],
            [{"crop_id": "dustgrain", "row": 4, "col": 4}],
        )
        self.assertTrue(res_dust["valid"])
        self.assertEqual(res_dust["errors"], [])
        self.assertEqual(res_dust["crop_counts"], {"wheat": 2})
        self.assertEqual(res_dust["soil_counts"], {"farmland": 3})
        self.assertEqual(len(res_dust["satisfied_targets"]), 1)

        res_gloom_fail = sb_greenhouse.validate_layout(
            self.default_mask,
            [{"crop_id": "pumpkin", "row": 4, "col": 3}],
            [{"crop_id": "gloomgourd", "row": 4, "col": 4}],
        )
        self.assertFalse(res_gloom_fail["valid"])
        self.assertTrue(any("melon" in e.lower() for e in res_gloom_fail["errors"]))

    def test_rejects_locked_tile_and_overlap_and_garden_level(self):
        locked_res = sb_greenhouse.validate_layout(
            self.default_mask,
            [{"crop_id": "wheat", "row": 0, "col": 0}],
            [{"crop_id": "lonelily", "row": 0, "col": 1}],
        )
        self.assertFalse(locked_res["valid"])
        self.assertEqual(locked_res["satisfied_targets"], [])
        self.assertTrue(any("locked" in e.lower() for e in locked_res["errors"]))

        full_mask = {(r, c) for r in range(10) for c in range(10)}
        overlap_res = sb_greenhouse.validate_layout(
            full_mask,
            [{"crop_id": "wheat", "row": 4, "col": 4}],
            [{"crop_id": "noctilume", "row": 3, "col": 3}],
        )
        self.assertFalse(overlap_res["valid"])
        self.assertTrue(any("overlap" in e.lower() for e in overlap_res["errors"]))

        sunflower_lv10 = sb_greenhouse.validate_layout(
            self.default_mask,
            [{"crop_id": "sunflower", "row": 4, "col": 4}],
            [],
            garden_level=10,
        )
        self.assertFalse(sunflower_lv10["valid"])
        self.assertTrue(any("11" in e for e in sunflower_lv10["errors"]))

        rose_lv11 = sb_greenhouse.validate_layout(
            self.default_mask,
            [{"crop_id": "wild_rose", "row": 4, "col": 4}],
            [],
            garden_level=11,
        )
        self.assertFalse(rose_lv11["valid"])
        self.assertTrue(any("12" in e for e in rose_lv11["errors"]))

        rose_lv12 = sb_greenhouse.validate_layout(
            self.default_mask,
            [{"crop_id": "wild_rose", "row": 4, "col": 4}],
            [],
            garden_level=12,
        )
        self.assertTrue(rose_lv12["valid"])

    def test_multitile_neighbor_counts_once_per_distinct_input_plant(self):
        full_mask = {(r, c) for r in range(10) for c in range(10)}
        # Noctilume is 2x2 at (4,4)..(5,5). One 2x2 plant placed as input touches multiple perimeter cells,
        # but must still count as 1 plant toward requirements.
        inputs = [
            {"crop_id": "duskbloom", "row": 3, "col": 4},
            {"crop_id": "duskbloom", "row": 3, "col": 5},
            {"crop_id": "duskbloom", "row": 4, "col": 3},
            {"crop_id": "duskbloom", "row": 5, "col": 3},
            {"crop_id": "duskbloom", "row": 6, "col": 4},
            {"crop_id": "duskbloom", "row": 6, "col": 5},
            {"crop_id": "lonelily", "row": 4, "col": 6},
            {"crop_id": "lonelily", "row": 5, "col": 6},
            {"crop_id": "lonelily", "row": 3, "col": 3},
            {"crop_id": "lonelily", "row": 3, "col": 6},
            {"crop_id": "lonelily", "row": 6, "col": 3},
        ]
        # Only 5 lonelily instead of 6!
        res = sb_greenhouse.validate_layout(
            full_mask,
            inputs,
            [{"crop_id": "noctilume", "row": 4, "col": 4}],
        )
        self.assertFalse(res["valid"])
        inputs.append({"crop_id": "lonelily", "row": 6, "col": 6})
        res_ok = sb_greenhouse.validate_layout(
            full_mask,
            inputs,
            [{"crop_id": "noctilume", "row": 4, "col": 4}],
        )
        self.assertTrue(res_ok["valid"])

    def test_special_mutations_lonelily_godseed_shellfruit_jerryflower(self):
        full_mask = {(r, c) for r in range(10) for c in range(10)}

        lone_ok = sb_greenhouse.validate_layout(
            self.default_mask,
            [],
            [{"crop_id": "lonelily", "row": 4, "col": 4}],
        )
        self.assertTrue(lone_ok["valid"])

        lone_bad = sb_greenhouse.validate_layout(
            self.default_mask,
            [{"crop_id": "wheat", "row": 3, "col": 3 + 1}],
            [{"crop_id": "lonelily", "row": 4, "col": 4}],
        )
        self.assertFalse(lone_bad["valid"])

        # Godseed (3x3 at 3..5, 3..5) missing effect_spread
        god_missing = sb_greenhouse.validate_layout(
            full_mask,
            [
                {"crop_id": "wheat", "row": 2, "col": 3},      # harvest_boost
                {"crop_id": "melon", "row": 2, "col": 4},      # water_retain
                {"crop_id": "carrot", "row": 2, "col": 5},     # xp_boost
                {"crop_id": "potato", "row": 3, "col": 2},     # immunity
                {"crop_id": "pumpkin", "row": 4, "col": 2},    # bonus_drops
            ],
            [{"crop_id": "godseed", "row": 3, "col": 3}],
        )
        self.assertFalse(god_missing["valid"])
        self.assertTrue(any("effect_spread" in e for e in god_missing["errors"]))

        god_ok = sb_greenhouse.validate_layout(
            full_mask,
            [
                {"crop_id": "wheat", "row": 2, "col": 3},      # harvest_boost
                {"crop_id": "melon", "row": 2, "col": 4},      # water_retain
                {"crop_id": "carrot", "row": 2, "col": 5},     # xp_boost
                {"crop_id": "potato", "row": 3, "col": 2},     # immunity
                {"crop_id": "pumpkin", "row": 4, "col": 2},    # bonus_drops
                {"crop_id": "wild_rose", "row": 5, "col": 2},  # effect_spread
            ],
            [{"crop_id": "godseed", "row": 3, "col": 3}],
            garden_level=12,
        )
        self.assertTrue(god_ok["valid"])

        shell_res = sb_greenhouse.validate_layout(
            self.default_mask,
            [],
            [{"crop_id": "shellfruit", "row": 4, "col": 4}],
        )
        self.assertTrue(any("non-passive" in w.lower() for w in shell_res["warnings"]))

        jerry_res = sb_greenhouse.validate_layout(
            self.default_mask,
            [],
            [{"crop_id": "jerryflower", "row": 4, "col": 4}],
        )
        self.assertTrue(any("non-passive" in w.lower() for w in jerry_res["warnings"]))


class TestAuditPresets(unittest.TestCase):
    def test_audit_greenhouse_presets(self):
        mask = sb_greenhouse.build_unlocked_mask(None)
        ok_code = sb_greenhouse.encode_skyshards_layout(
            [
                {"crop_id": "wheat", "row": 4, "col": 3},
                {"crop_id": "wheat", "row": 4, "col": 5},
            ],
            [{"crop_id": "dustgrain", "row": 4, "col": 4}],
        )
        locked_code = sb_greenhouse.encode_skyshards_layout(
            [{"crop_id": "wheat", "row": 0, "col": 0}],
            [],
        )
        presets = {
            "Dustgrain": sb_greenhouse.skyshards_designer_url(ok_code),
            "LockedCorner": locked_code,
            "SkyMut": "https://skymutations.eu/share/abc123",
            "Broken": "not_a_valid_deflate_payload",
        }
        report = sb_greenhouse.audit_greenhouse_presets(
            presets,
            mask,
            discovered={"DUSTGRAIN"},
            analyzed={"DUSTGRAIN"},
        )
        by_name = {item["name"]: item for item in report}

        self.assertTrue(by_name["Dustgrain"]["valid"])
        self.assertEqual(by_name["Dustgrain"]["already_discovered_targets"], ["dustgrain"])
        self.assertEqual(by_name["Dustgrain"]["already_analyzed_targets"], ["dustgrain"])

        self.assertFalse(by_name["LockedCorner"]["valid"])
        self.assertIn((0, 0), by_name["LockedCorner"]["locked_tile_violations"])

        self.assertEqual(by_name["SkyMut"]["status"], "unsupported_format")
        self.assertEqual(by_name["SkyMut"]["site"], "skymutations")

        self.assertEqual(by_name["Broken"]["status"], "decode_error")
        self.assertFalse(by_name["Broken"]["valid"])


class TestGreenhouseLayoutPlanner(unittest.TestCase):
    def test_discover_12_tile_starter_cross(self):
        profile = {
            "mode": "normal",
            "garden": {
                "level": 9,
                "discovered_greenhouse_crops": ["LONELILY", "DUSTGRAIN"],
            },
        }
        res = sb_greenhouse.compute_greenhouse_layout(profile, goal="discover")
        self.assertEqual(res["goal"], "discover")
        self.assertEqual(res["effective_goal"], "discover")
        self.assertEqual(res["unlocked_count"], 12)
        self.assertEqual(res["expand_count"], 0)
        self.assertTrue(res["validation"]["valid"], res["validation"]["errors"])
        self.assertGreaterEqual(len(res["targets"]), 2)
        self.assertGreaterEqual(len(res["validation"]["satisfied_targets"]), 2)

        placed_target_ids = {t["crop_id"] for t in res["targets"]}
        self.assertNotIn("lonelily", placed_target_ids)
        self.assertNotIn("dustgrain", placed_target_ids)
        self.assertNotIn("shellfruit", placed_target_ids)
        self.assertNotIn("jerryflower", placed_target_ids)

        placed_input_ids = {i["crop_id"] for i in res["inputs"]}
        self.assertNotIn("sunflower", placed_input_ids)
        self.assertNotIn("moonflower", placed_input_ids)
        self.assertNotIn("wild_rose", placed_input_ids)

        for item in res["inputs"] + res["targets"]:
            self.assertIn((item["row"], item["col"]), sb_greenhouse.DEFAULT_UNLOCKED_CELLS)

        self.assertTrue(res["skyshards_code"])
        decoded = sb_greenhouse.decode_skyshards_layout(res["skyshards_url"])
        self.assertEqual(decoded["inputs"], res["inputs"])
        self.assertEqual(decoded["targets"], res["targets"])

    def test_garden_locked_under_level_7_warns_cleanly(self):
        profile = {"mode": "normal", "garden": {"level": 5}}
        res = sb_greenhouse.compute_greenhouse_layout(profile, goal="discover")
        self.assertTrue(res["validation"]["valid"])
        self.assertTrue(any("level 7" in w.lower() for w in res["warnings"]))

    def test_sb_xp_prioritizes_unanalyzed_mutations(self):
        profile = {
            "mode": "normal",
            "garden": {
                "level": 12,
                "discovered_greenhouse_crops": ["GLOOMGOURD", "SCOURROOT", "DUSTGRAIN"],
                "analyzed_greenhouse_crops": ["DUSTGRAIN", "SCOURROOT"],
            },
        }
        res = sb_greenhouse.compute_greenhouse_layout(profile, goal="sb-xp")
        self.assertEqual(res["effective_goal"], "sb-xp")
        self.assertTrue(res["validation"]["valid"], res["validation"]["errors"])
        target_ids = [t["crop_id"] for t in res["targets"]]
        self.assertIn("gloomgourd", target_ids)
        self.assertNotIn("dustgrain", target_ids)
        self.assertNotIn("scourroot", target_ids)

    def test_profit_normal_ranks_liquid_above_illiquid_and_ironman_isolation(self):
        import sb_prices
        import sb_volume
        from unittest import mock

        bz = {
            "CHOCONUT": {"quick_status": {"buyPrice": 500000.0, "sellPrice": 490000.0}},
            "GLOOMGOURD": {"quick_status": {"buyPrice": 80000.0, "sellPrice": 78000.0}},
        }
        for mid in sb_greenhouse.MUTATION_IDS:
            bz.setdefault(mid.upper(), {"quick_status": {"buyPrice": 100.0, "sellPrice": 90.0}})
        prices = sb_prices.MarketPrices(bazaar=bz)

        volume_map = {
            "CHOCONUT": {
                "market": "bazaar",
                "sales_1d": 0,
                "sales_7d": 1,
                "sales_30d": 2,
                "buy_7d": 0,
                "sell_7d": 500,
                "demand_tier": "ILLIQUID",
                "hard_to_sell": True,
            },
            "GLOOMGOURD": {
                "market": "bazaar",
                "sales_1d": 1800,
                "sales_7d": 12000,
                "sales_30d": 48000,
                "buy_7d": 12000,
                "sell_7d": 14000,
                "demand_tier": "HIGH",
                "hard_to_sell": False,
            },
        }
        for mid in sb_greenhouse.MUTATION_IDS:
            volume_map.setdefault(
                mid.upper(),
                {
                    "market": "bazaar",
                    "sales_1d": 600,
                    "sales_7d": 4200,
                    "sales_30d": 18000,
                    "buy_7d": 4200,
                    "sell_7d": 4200,
                    "demand_tier": "HIGH",
                    "hard_to_sell": False,
                },
            )

        res = sb_greenhouse.compute_greenhouse_layout(
            {"mode": "normal", "garden": {"level": 12}},
            goal="profit",
            prices=prices,
            volume_map=volume_map,
        )
        self.assertEqual(res["effective_goal"], "profit")
        self.assertTrue(res["validation"]["valid"], res["validation"]["errors"])
        placed_ids = [t["crop_id"] for t in res["targets"]]
        self.assertIn("gloomgourd", placed_ids)
        self.assertNotIn("choconut", placed_ids)
        summary_by_id = {s["crop_id"]: s for s in res["target_summary"]}
        self.assertEqual(summary_by_id["gloomgourd"]["demand_tier"], "HIGH")

        # Ironman and Stranded ("island") must NEVER touch Bazaar/CoflNet volume or price network loaders.
        for im_mode in ("ironman", "island"):
            ironman_profile = {"mode": im_mode, "garden": {"level": 12}}
            with (
                mock.patch.object(sb_prices, "load_market_prices", side_effect=AssertionError("no network")),
                mock.patch.object(sb_volume, "resolve_items_volume_map", side_effect=AssertionError("no volume")),
            ):
                res_im = sb_greenhouse.compute_greenhouse_layout(
                    ironman_profile,
                    goal="profit",
                    allow_volume_network=True,
                )
            self.assertEqual(res_im["goal"], "profit")
            self.assertEqual(res_im["effective_goal"], "discover")
            self.assertTrue(res_im["validation"]["valid"])
            self.assertTrue(any("ironman" in w.lower() for w in res_im["warnings"]))

        # Offline profit with prices=None falls back cleanly and emits a clear note.
        res_offline_profit = sb_greenhouse.compute_greenhouse_layout(
            {"mode": "normal", "garden": {"level": 12}},
            goal="profit",
            prices=None,
            allow_volume_network=False,
        )
        self.assertEqual(res_offline_profit["effective_goal"], "profit")
        self.assertTrue(res_offline_profit["validation"]["valid"])
        self.assertTrue(
            any("price snapshot unavailable" in n.lower() for n in res_offline_profit["notes"]),
            f"Expected offline profit price note, got: {res_offline_profit['notes']}",
        )

    def test_target_gloomgourd_lonelily_non_passive_and_godseed(self):
        profile_lv9 = {"mode": "normal", "garden": {"level": 9}}
        res_gloom = sb_greenhouse.compute_greenhouse_layout(
            profile_lv9, goal="target", targets=["Gloomgourd"]
        )
        self.assertTrue(res_gloom["validation"]["valid"], res_gloom["validation"]["errors"])
        self.assertGreaterEqual(len(res_gloom["targets"]), 4)
        self.assertTrue(all(t["crop_id"] == "gloomgourd" for t in res_gloom["targets"]))

        res_lone = sb_greenhouse.compute_greenhouse_layout(
            profile_lv9, goal="target", targets=["lonelily"]
        )
        self.assertTrue(res_lone["validation"]["valid"])
        self.assertEqual(res_lone["inputs"], [])
        self.assertGreaterEqual(len(res_lone["targets"]), 1)

        for special_id in ("shellfruit", "jerryflower"):
            res_sp = sb_greenhouse.compute_greenhouse_layout(
                profile_lv9, goal="target", targets=[special_id]
            )
            self.assertTrue(res_sp["validation"]["valid"])
            self.assertEqual(res_sp["targets"], [])
            self.assertEqual(res_sp["skyshards_code"], "")
            self.assertTrue(
                any("non-passive" in msg.lower() for msg in res_sp["notes"] + res_sp["warnings"])
            )

        profile_lv12 = {"mode": "normal", "garden": {"level": 12}}
        res_god_0 = sb_greenhouse.compute_greenhouse_layout(
            profile_lv12, goal="target", targets=["godseed"], expand=0
        )
        self.assertTrue(res_god_0["validation"]["valid"])
        self.assertEqual(res_god_0["targets"], [])
        self.assertTrue(any("--expand" in w.lower() for w in res_god_0["warnings"]))

        res_god_4 = sb_greenhouse.compute_greenhouse_layout(
            profile_lv12, goal="target", targets=["godseed"], expand=4
        )
        self.assertTrue(res_god_4["validation"]["valid"], res_god_4["validation"]["errors"])
        self.assertEqual(len(res_god_4["targets"]), 1)
        self.assertEqual(res_god_4["targets"][0]["crop_id"], "godseed")
        self.assertEqual(len(res_god_4["validation"]["satisfied_targets"]), 1)

        with self.assertRaises(ValueError):
            sb_greenhouse.compute_greenhouse_layout(profile_lv9, goal="unknown")
        with self.assertRaises(ValueError):
            sb_greenhouse.compute_greenhouse_layout(profile_lv9, goal="target", targets=[])
        with self.assertRaises(ValueError):
            sb_greenhouse.compute_greenhouse_layout(profile_lv9, goal="target", targets=["not_a_mutation"])
        with self.assertRaises(ValueError):
            sb_greenhouse.compute_greenhouse_layout(profile_lv9, expand=-1)

    def test_expand_4_and_ethereal_vine_cost(self):
        import sb_prices

        prices = sb_prices.MarketPrices(
            bazaar={"ETHEREAL_VINE": {"quick_status": {"buyPrice": 250000.0, "sellPrice": 240000.0}}}
        )
        res = sb_greenhouse.compute_greenhouse_layout(
            {"mode": "normal", "garden": {"level": 12}},
            goal="discover",
            expand=4,
            prices=prices,
        )
        self.assertEqual(res["unlocked_count"], 12)
        self.assertEqual(len(res["unlocked_cells"]), 12)
        self.assertEqual(res["expand_count"], 4)
        self.assertEqual(set(res["expand_cells"]), {(3, 3), (3, 6), (6, 3), (6, 6)})
        self.assertEqual(res["ethereal_vine_unit_price"], 250000.0)
        self.assertEqual(res["expand_cost_coins"], 1000000.0)
        self.assertTrue(res["validation"]["valid"], res["validation"]["errors"])

    def test_preset_audit_and_format_greenhouse_layout(self):
        import json
        import tempfile

        preset_code = sb_greenhouse.encode_skyshards_layout(
            [{"crop_id": "wheat", "row": 4, "col": 3}, {"crop_id": "wheat", "row": 4, "col": 5}],
            [{"crop_id": "dustgrain", "row": 4, "col": 4}],
        )
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "config" / "skyblocker"
            cfg.mkdir(parents=True)
            (cfg / "greenhouse_presets.json").write_text(
                json.dumps({"Dust": sb_greenhouse.skyshards_designer_url(preset_code)}),
                encoding="utf-8",
            )
            res = sb_greenhouse.compute_greenhouse_layout(
                {"mode": "normal", "garden": {"level": 12}},
                goal="discover",
                mc_dir=tmp,
                audit_presets=True,
            )
        self.assertEqual(len(res["preset_audits"]), 1)
        self.assertTrue(res["preset_audits"][0]["valid"])

        txt = sb_greenhouse.format_greenhouse_layout(res)
        self.assertIn("0 1 2 3 4 5 6 7 8 9", txt)
        self.assertIn("Shopping Checklist", txt)
        self.assertIn("Soil Checklist", txt)
        self.assertIn("https://greenhouse.skyshards.com/designer?layout=", txt)
        self.assertIn("/skyblocker garden greenhouse paste", txt)
        self.assertIn("/skyblocker garden greenhouse rotate", txt)

    def test_multitile_noctilume_snoozling_and_thunderling_on_expanded_grids(self):
        profile_lv12 = {"mode": "normal", "garden": {"level": 12}}

        # Noctilume (2x2) doesn't fit on 12-tile cross, fits on expand=4 (4x4 block).
        res_noc_0 = sb_greenhouse.compute_greenhouse_layout(
            profile_lv12, goal="target", targets=["noctilume"], expand=0
        )
        self.assertTrue(res_noc_0["validation"]["valid"])
        self.assertEqual(res_noc_0["targets"], [])
        self.assertTrue(any("--expand" in w.lower() for w in res_noc_0["warnings"]))

        res_noc_4 = sb_greenhouse.compute_greenhouse_layout(
            profile_lv12, goal="target", targets=["noctilume"], expand=4
        )
        self.assertTrue(res_noc_4["validation"]["valid"], res_noc_4["validation"]["errors"])
        self.assertEqual([t["crop_id"] for t in res_noc_4["targets"]], ["noctilume"])

        # Full 10x10 grid: Snoozling (3x3) and Thunderling (requires 2x2 Noctilume inputs) both validate.
        all_slots = [{"x": c, "z": r} for r in range(10) for c in range(10)]
        full_profile = {"mode": "normal", "garden": {"level": 12, "greenhouse_slots": all_slots}}

        res_snooz = sb_greenhouse.compute_greenhouse_layout(
            full_profile, goal="target", targets=["snoozling"]
        )
        self.assertTrue(res_snooz["validation"]["valid"], res_snooz["validation"]["errors"])
        self.assertGreaterEqual(len(res_snooz["targets"]), 1)

        res_thund = sb_greenhouse.compute_greenhouse_layout(
            full_profile, goal="target", targets=["thunderling"]
        )
        self.assertTrue(res_thund["validation"]["valid"], res_thund["validation"]["errors"])
        self.assertGreaterEqual(len(res_thund["targets"]), 1)

        # Disconnected isolated tile (0, 0) alongside a cluster must not crash _plan_missing_inputs
        # with empty perim when placing targets requiring multi-tile inputs (thunderling / puffercloud).
        isolated_slots = [{"x": 0, "z": 0}] + [
            {"x": c, "z": r} for r in range(3, 8) for c in range(3, 8)
        ]
        isolated_profile = {"mode": "normal", "garden": {"level": 12, "greenhouse_slots": isolated_slots}}
        res_iso = sb_greenhouse.compute_greenhouse_layout(
            isolated_profile, goal="target", targets=["thunderling"]
        )
        self.assertTrue(res_iso["validation"]["valid"], res_iso["validation"]["errors"])
        self.assertGreaterEqual(len(res_iso["targets"]), 1)

    def test_ironman_parent_filtering_and_goal_normalization(self):
        # All common passive mutations discovered, none of uncommon parents discovered except nothing ->
        # Ironman discover must not place chocoberry (needs undiscovered choconut) if choconut missing.
        commons_except_choconut = [
            m
            for m, info in sb_greenhouse.MUTATION_CATALOG.items()
            if info["rarity"] == "common" and m != "choconut"
        ]
        im_profile = {
            "mode": "ironman",
            "garden": {
                "level": 12,
                "discovered_greenhouse_crops": commons_except_choconut,
            },
        }
        res = sb_greenhouse.compute_greenhouse_layout(im_profile, goal="SB_XP")
        self.assertEqual(res["effective_goal"], "sb-xp")
        self.assertTrue(res["validation"]["valid"], res["validation"]["errors"])
        # Chocoberry/Creambloom require choconut (undiscovered in Ironman) -> excluded
        placed_ids = {t["crop_id"] for t in res["targets"]}
        self.assertNotIn("chocoberry", placed_ids)
        self.assertNotIn("creambloom", placed_ids)

        # Target chocoberry on Ironman warns about missing parent choconut
        res_t = sb_greenhouse.compute_greenhouse_layout(
            im_profile, goal="target", targets=["Chocoberry"]
        )
        self.assertTrue(res_t["validation"]["valid"])
        self.assertTrue(any("needs parent" in w.lower() for w in res_t["warnings"]))


if __name__ == "__main__":
    unittest.main()
