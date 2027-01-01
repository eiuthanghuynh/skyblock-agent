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


if __name__ == "__main__":
    unittest.main()
