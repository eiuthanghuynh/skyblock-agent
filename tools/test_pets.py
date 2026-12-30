#!/usr/bin/env python3
"""Unit tests for tools/sb_pets.py."""

import json
import os
import sys
import tempfile
import time
import unittest
import urllib.error
from pathlib import Path

TOOLS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS_DIR))

import sb_pets  # noqa: E402


class TestPetLeveling(unittest.TestCase):
    def test_standard_pet_levels_across_rarities(self):
        const, _ = sb_pets.load_pet_leveling_constants(allow_network=False)
        levels = const["pet_levels"]

        # Clamps negative and zero XP to level 1
        self.assertEqual(sb_pets.compute_pet_level("SILVERFISH", "COMMON", -500, const), (1, 100))
        self.assertEqual(sb_pets.compute_pet_level("SILVERFISH", "LEGENDARY", 0, const), (1, 100))

        # Exact Lv 50 threshold for COMMON (offset 0) and LEGENDARY (offset 20)
        common_lv50_xp = sum(levels[0:49])
        self.assertEqual(sb_pets.compute_pet_level("BEE", "COMMON", common_lv50_xp - 1, const), (49, 100))
        self.assertEqual(sb_pets.compute_pet_level("BEE", "COMMON", common_lv50_xp, const), (50, 100))

        leg_lv50_xp = sum(levels[20:69])
        self.assertEqual(sb_pets.compute_pet_level("WOLF", "LEGENDARY", leg_lv50_xp - 1, const), (49, 100))
        self.assertEqual(sb_pets.compute_pet_level("WOLF", "LEGENDARY", leg_lv50_xp, const), (50, 100))

        # Exact Lv 100 totals per rarity
        expected_max_xp = {
            "COMMON": 5_624_785,
            "UNCOMMON": 8_644_220,
            "RARE": 12_626_665,
            "EPIC": 18_608_500,
            "LEGENDARY": 25_353_230,
            "MYTHIC": 25_353_230,
            "DIVINE": 25_353_230,
            "SPECIAL": 25_353_230,
            "VERY_SPECIAL": 25_353_230,
        }
        for rarity, xp in expected_max_xp.items():
            self.assertEqual(sb_pets.compute_pet_level("WOLF", rarity, xp - 1, const), (99, 100), rarity)
            self.assertEqual(sb_pets.compute_pet_level("WOLF", rarity, xp, const), (100, 100), rarity)
            self.assertEqual(sb_pets.compute_pet_level("WOLF", rarity, xp + 10_000_000, const), (100, 100), rarity)

    def test_custom_dragons_level_1_to_200(self):
        for dragon in ("GOLDEN_DRAGON", "JADE_DRAGON", "ROSE_DRAGON"):
            self.assertEqual(sb_pets.compute_pet_level(dragon, "LEGENDARY", 0), (1, 200))
            self.assertEqual(sb_pets.compute_pet_level(dragon, "LEGENDARY", 25_353_230), (100, 200))
            self.assertEqual(sb_pets.compute_pet_level(dragon, "LEGENDARY", 25_353_230 + 1_886_700), (101, 200))
            self.assertEqual(sb_pets.compute_pet_level(dragon, "LEGENDARY", 25_353_230 + 50 * 1_886_700), (150, 200))
            self.assertEqual(sb_pets.compute_pet_level(dragon, "LEGENDARY", 214_023_230 - 1), (199, 200))
            self.assertEqual(sb_pets.compute_pet_level(dragon, "LEGENDARY", 214_023_230), (200, 200))
            self.assertEqual(sb_pets.compute_pet_level(dragon, "LEGENDARY", 500_000_000), (200, 200))

    def test_custom_bingo_and_reindeer(self):
        # BINGO uses offset 0 for all rarities
        for rarity in ("COMMON", "UNCOMMON", "RARE", "EPIC", "LEGENDARY"):
            self.assertEqual(sb_pets.compute_pet_level("BINGO", rarity, 5_624_785), (100, 100))
            self.assertEqual(sb_pets.compute_pet_level("BINGO", rarity, 100), (2, 100))

        # REINDEER has 2x XP multiplier on Legendary curve
        self.assertEqual(sb_pets.compute_pet_level("REINDEER", "LEGENDARY", 1319), (1, 100))
        self.assertEqual(sb_pets.compute_pet_level("REINDEER", "LEGENDARY", 1320), (2, 100))
        self.assertEqual(sb_pets.compute_pet_level("REINDEER", "LEGENDARY", 25_245_860 - 1), (90, 100))
        self.assertEqual(sb_pets.compute_pet_level("REINDEER", "LEGENDARY", 25_245_860), (91, 100))
        self.assertEqual(sb_pets.compute_pet_level("REINDEER", "LEGENDARY", 25_353_230), (91, 100))
        self.assertEqual(sb_pets.compute_pet_level("REINDEER", "LEGENDARY", 50_706_460 - 1), (99, 100))
        self.assertEqual(sb_pets.compute_pet_level("REINDEER", "LEGENDARY", 50_706_460), (100, 100))


class TestPetScore(unittest.TestCase):
    def test_dedup_tie_break_special_and_max_level_rules(self):
        pets = [
            {"type": "", "tier": "LEGENDARY", "exp": 30_000_000},
            {"type": None, "tier": "MYTHIC", "exp": 30_000_000},
            # Duplicate BEE: Common Lv 100 + Legendary Lv 1 -> 5 (Leg) + 1 (max lvl owned) = 6
            {"type": "BEE", "tier": "COMMON", "exp": 5_624_785},
            {"type": "BEE", "tier": "LEGENDARY", "exp": 0},
            # Duplicate WOLF same rarity: tie-break picks highest level (Lv 100) -> 5 + 1 = 6
            {"type": "WOLF", "tier": "LEGENDARY", "exp": 0},
            {"type": "WOLF", "tier": "LEGENDARY", "exp": 25_353_230},
            # SPECIAL / VERY_SPECIAL at Lv 100 give 0 rarity score AND 0 max-level bonus
            {"type": "JERRY", "tier": "SPECIAL", "exp": 25_353_230},
            {"type": "MONKEY", "tier": "VERY_SPECIAL", "exp": 25_353_230},
            # GOLDEN_DRAGON at Lv 100 (not max 200) -> 5 + 0 = 5
            {"type": "GOLDEN_DRAGON", "tier": "LEGENDARY", "exp": 25_353_230},
            # DIVINE Lv 100 -> 7 + 1 = 8
            {"type": "ENDERMAN", "tier": "DIVINE", "exp": 25_353_230},
        ]
        res = sb_pets.compute_pet_score(pets)
        # Expected: BEE(6) + WOLF(6) + JERRY(0) + MONKEY(0) + GDRAG(5) + ENDERMAN(8) = 25
        self.assertEqual(res["pet_score"], 25)
        self.assertEqual(res["magic_find"], 2)
        self.assertEqual(res["sb_xp"], 75)
        self.assertEqual(res["unique_pets"], 6)
        self.assertEqual(res["max_level_pets"], 3)
        self.assertEqual(res["next_mf_at"], 50)
        self.assertEqual(res["next_mf_value"], 3)

        # Now level GOLDEN_DRAGON to 200 -> +1 max level bonus (score 26)
        pets[-2]["exp"] = 214_023_230
        res2 = sb_pets.compute_pet_score(pets)
        self.assertEqual(res2["pet_score"], 26)
        self.assertEqual(res2["max_level_pets"], 4)

    def test_magic_find_thresholds_up_to_500(self):
        # Empty pets -> 0 score, 0 MF, next 10 -> +1
        empty = sb_pets.compute_pet_score([])
        self.assertEqual(empty["pet_score"], 0)
        self.assertEqual(empty["magic_find"], 0)
        self.assertEqual(empty["next_mf_at"], 10)
        self.assertEqual(empty["next_mf_value"], 1)

        # Build exactly 500 Pet Score using 100 unique Lv 1 LEGENDARY pets (5 pts each)
        pets_500 = [{"type": f"PET_{i}", "tier": "LEGENDARY", "exp": 0} for i in range(100)]
        res_500 = sb_pets.compute_pet_score(pets_500)
        self.assertEqual(res_500["pet_score"], 500)
        self.assertEqual(res_500["magic_find"], 13)
        self.assertEqual(res_500["sb_xp"], 1500)
        self.assertIsNone(res_500["next_mf_at"])
        self.assertIsNone(res_500["next_mf_value"])

        # Verify threshold boundary: 499 vs 500 (99 Leg + 1 Epic = 499)
        pets_499 = [{"type": f"PET_{i}", "tier": "LEGENDARY", "exp": 0} for i in range(99)]
        pets_499.append({"type": "PET_99", "tier": "EPIC", "exp": 0})
        res_499 = sb_pets.compute_pet_score(pets_499)
        self.assertEqual(res_499["pet_score"], 499)
        self.assertEqual(res_499["magic_find"], 12)
        self.assertEqual(res_499["next_mf_at"], 500)
        self.assertEqual(res_499["next_mf_value"], 13)


class TestLoadPetConstants(unittest.TestCase):
    def test_reads_local_neurepo_first(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            inst = root / "mc"
            pets_json = inst / "skyhanni" / "neurepo" / "constants" / "pets.json"
            pets_json.parent.mkdir(parents=True, exist_ok=True)
            payload = {
                "pet_rarity_offset": dict(sb_pets.DEFAULT_RARITY_OFFSET),
                "pet_levels": [100] * 119,
                "custom_pet_leveling": {"MARKER": {"max_level": 123}},
            }
            pets_json.write_text(json.dumps(payload), encoding="utf-8")

            called = []
            data, loaded = sb_pets.load_pet_leveling_constants(
                inst,
                cache_dir=root / "cache",
                fetcher=lambda url: called.append(url) or {},
            )
            self.assertTrue(loaded)
            self.assertEqual(called, [])
            self.assertIn("MARKER", data["custom_pet_leveling"])

    def test_caches_remote_and_never_poisons_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache_dir = Path(tmp) / "cache"
            valid_payload = {
                "pet_rarity_offset": dict(sb_pets.DEFAULT_RARITY_OFFSET),
                "pet_levels": [100 + i for i in range(119)],
                "custom_pet_leveling": {"REMOTE_OK": {"max_level": 150}},
            }

            # 1. Invalid remote payload must NOT write cache file and falls back with loaded=False
            data_bad, loaded_bad = sb_pets.load_pet_leveling_constants(
                None,
                cache_dir=cache_dir,
                fetcher=lambda _url: {},
            )
            self.assertFalse(loaded_bad)
            self.assertIn("pet_levels", data_bad)
            cache_file = cache_dir / "neu_pets_constants.json"
            self.assertFalse(cache_file.exists())

            # 2. Network error must NOT write cache file and falls back with loaded=False
            def fail_fetch(_url):
                raise urllib.error.URLError("offline")

            _data_err, loaded_err = sb_pets.load_pet_leveling_constants(
                None,
                cache_dir=cache_dir,
                fetcher=fail_fetch,
            )
            self.assertFalse(loaded_err)
            self.assertFalse(cache_file.exists())

            # 3. Valid remote payload caches cleanly and serves subsequent call from cache
            calls = []

            def ok_fetch(url):
                calls.append(url)
                return valid_payload

            data_ok, loaded_ok = sb_pets.load_pet_leveling_constants(
                None,
                cache_dir=cache_dir,
                fetcher=ok_fetch,
            )
            self.assertTrue(loaded_ok)
            self.assertEqual(len(calls), 1)
            self.assertTrue(cache_file.is_file())
            self.assertIn("REMOTE_OK", data_ok["custom_pet_leveling"])

            data_cached, loaded_cached = sb_pets.load_pet_leveling_constants(
                None,
                cache_dir=cache_dir,
                fetcher=lambda _url: (_ for _ in ()).throw(AssertionError("should use fresh cache")),
            )
            self.assertTrue(loaded_cached)
            self.assertIn("REMOTE_OK", data_cached["custom_pet_leveling"])

            # 4. Expired cache + empty/invalid remote payload must NOT overwrite valid cache
            old_ts = time.time() - 90_000
            os.utime(cache_file, (old_ts, old_ts))
            data_stale, loaded_stale = sb_pets.load_pet_leveling_constants(
                None,
                cache_dir=cache_dir,
                fetcher=lambda _url: {"pet_levels": []},
            )
            self.assertTrue(loaded_stale)
            self.assertIn("REMOTE_OK", data_stale["custom_pet_leveling"])
            disk_data = json.loads(cache_file.read_text(encoding="utf-8"))
            self.assertIn("REMOTE_OK", disk_data["custom_pet_leveling"])

    def test_rejects_short_levels_and_nonfinite_entries_without_poisoning_cache(self):
        short_payload = {
            "pet_rarity_offset": dict(sb_pets.DEFAULT_RARITY_OFFSET),
            "pet_levels": [100] * 100,
        }
        inf_payload = {
            "pet_rarity_offset": dict(sb_pets.DEFAULT_RARITY_OFFSET),
            "pet_levels": [float("inf")] * 119,
        }
        self.assertFalse(sb_pets._is_valid_pets_constants(short_payload))
        self.assertFalse(sb_pets._is_valid_pets_constants(inf_payload))

        with tempfile.TemporaryDirectory() as tmp:
            cache_dir = Path(tmp) / "cache"
            cache_file = cache_dir / "neu_pets_constants.json"

            for bad_payload in (short_payload, inf_payload):
                data, loaded = sb_pets.load_pet_leveling_constants(
                    None,
                    cache_dir=cache_dir,
                    fetcher=lambda _url, p=bad_payload: p,
                )
                self.assertFalse(loaded)
                self.assertEqual(len(data["pet_levels"]), 119)
                self.assertFalse(cache_file.exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
