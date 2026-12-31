#!/usr/bin/env python3
"""Unit tests for tools/sb_pets.py."""

import contextlib
import io
import json
import os
import sys
import tempfile
import time
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

TOOLS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS_DIR))

import sb_opt  # noqa: E402
import sb_pets  # noqa: E402
import sb_prices  # noqa: E402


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


def _make_pet_item(displayname: str, itemid: str = "minecraft:skull", lore: list[str] | None = None) -> dict:
    return {
        "itemid": itemid,
        "displayname": displayname,
        "lore": lore if lore is not None else ["§7Combat Pet", "§eRight-click to add!"],
    }


def _make_market_prices(ah_pets: dict[str, dict]) -> sb_prices.MarketPrices:
    return sb_prices.MarketPrices(ah_pets=ah_pets)


class TestPetCatalogAndOptimizer(unittest.TestCase):
    def test_canonical_pet_family(self):
        self.assertEqual(sb_pets.canonical_pet_family("iron_golem"), "GOLEM")
        self.assertEqual(sb_pets.canonical_pet_family("GOLEM"), "GOLEM")
        self.assertEqual(sb_pets.canonical_pet_family("fractured_montezuma_soul"), "MONTEZUMA")
        self.assertEqual(sb_pets.canonical_pet_family("MONTEZUMA"), "MONTEZUMA")
        for wisp in ("DROPLET_WISP", "FROST_WISP", "GLACIAL_WISP", "SUBZERO_WISP", "wisp"):
            self.assertEqual(sb_pets.canonical_pet_family(wisp), "WISP")
        self.assertEqual(sb_pets.canonical_pet_family("  bee "), "BEE")
        self.assertEqual(sb_pets.canonical_pet_family(""), "")

    def test_load_pet_catalog_filtering_caching_and_no_poison(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            inst = root / "mc"
            items_dir = inst / "skyhanni" / "neurepo" / "items"
            items_dir.mkdir(parents=True, exist_ok=True)
            cache_dir = root / "cache"

            # Degrades cleanly when instance_dir is None or empty
            self.assertEqual(sb_pets.load_pet_catalog(None, cache_dir=cache_dir), ([], False))
            self.assertEqual(sb_pets.load_pet_catalog(inst, cache_dir=cache_dir), ([], False))
            self.assertFalse((cache_dir / "pet_catalog.json").exists())

            # Write non-pet ';' files + valid pet skulls
            (items_dir / "SHARPNESS;5.json").write_text(
                json.dumps(_make_pet_item("§fEnchanted Book", itemid="minecraft:enchanted_book")),
                encoding="utf-8",
            )
            (items_dir / "ATTRIBUTE_SHARD_SHELL;1.json").write_text(
                json.dumps(_make_pet_item("§aAttribute Shard", itemid="minecraft:prismarine_shard")),
                encoding="utf-8",
            )
            (items_dir / "NON_PET_SKULL;0.json").write_text(
                json.dumps(_make_pet_item("§aRandom Skull", itemid="minecraft:skull")),
                encoding="utf-8",
            )
            (items_dir / "GOLEM;0.json").write_text(
                json.dumps(_make_pet_item("§7[Lvl {LVL}] §fIron Golem")),
                encoding="utf-8",
            )
            (items_dir / "DROPLET_WISP;1.json").write_text(
                json.dumps(_make_pet_item("§7[Lvl {LVL}] §aDroplet Wisp")),
                encoding="utf-8",
            )
            (items_dir / "RIFT_FERRET;3.json").write_text(
                json.dumps(_make_pet_item("§7[Lvl {LVL}] §5Rift Ferret", lore=["§8* Soulbound *"])),
                encoding="utf-8",
            )
            (items_dir / "PHOENIX;7.json").write_text(
                json.dumps(_make_pet_item("§7[Lvl {LVL}] §cPhoenix")),
                encoding="utf-8",
            )

            # Empty cached catalog on disk must not poison load
            fp = sb_prices._items_dir_fingerprint(items_dir)
            cache_dir.mkdir(parents=True, exist_ok=True)
            (cache_dir / "pet_catalog.json").write_text(
                json.dumps({"schema_version": 1, "fingerprint": fp, "catalog": []}),
                encoding="utf-8",
            )

            cat, loaded = sb_pets.load_pet_catalog(inst, cache_dir=cache_dir)
            self.assertTrue(loaded)
            ids = {(e["pet_id"], e["rarity"]) for e in cat}
            self.assertEqual(
                ids,
                {
                    ("GOLEM", "COMMON"),
                    ("DROPLET_WISP", "UNCOMMON"),
                    ("RIFT_FERRET", "EPIC"),
                    ("PHOENIX", "SPECIAL"),
                },
            )
            ferret = next(e for e in cat if e["pet_id"] == "RIFT_FERRET")
            self.assertTrue(ferret["soulbound"])
            self.assertEqual(ferret["display_name"], "Rift Ferret")
            droplet = next(e for e in cat if e["pet_id"] == "DROPLET_WISP")
            self.assertEqual(droplet["family"], "WISP")

            # Cache hit
            cat2, loaded2 = sb_pets.load_pet_catalog(inst, cache_dir=cache_dir)
            self.assertTrue(loaded2)
            self.assertEqual(len(cat2), 4)

            # Add new pet file + bump mtime -> invalidates cache
            new_pet = items_dir / "BEE;0.json"
            new_pet.write_text(
                json.dumps(_make_pet_item("§7[Lvl {LVL}] §fBee")),
                encoding="utf-8",
            )
            ns = new_pet.stat().st_mtime_ns + 2_000_000_000
            os.utime(new_pet, ns=(ns, ns))
            cat3, loaded3 = sb_pets.load_pet_catalog(inst, cache_dir=cache_dir)
            self.assertTrue(loaded3)
            self.assertTrue(any(e["pet_id"] == "BEE" for e in cat3))

    def test_compute_cheapest_pets_npc_low_liq_dedup_budget_and_untradeable(self):
        catalog = [
            {"pet_id": "BEE", "family": "BEE", "rarity_idx": 0, "rarity": "COMMON", "display_name": "Bee", "soulbound": False},
            {"pet_id": "OWL", "family": "OWL", "rarity_idx": 4, "rarity": "LEGENDARY", "display_name": "Owl", "soulbound": False},
            {"pet_id": "WOLF", "family": "WOLF", "rarity_idx": 0, "rarity": "COMMON", "display_name": "Wolf", "soulbound": False},
            {"pet_id": "WOLF", "family": "WOLF", "rarity_idx": 4, "rarity": "LEGENDARY", "display_name": "Wolf", "soulbound": False},
            {"pet_id": "GOLEM", "family": "GOLEM", "rarity_idx": 0, "rarity": "COMMON", "display_name": "Iron Golem", "soulbound": False},
            {"pet_id": "DROPLET_WISP", "family": "WISP", "rarity_idx": 1, "rarity": "UNCOMMON", "display_name": "Droplet Wisp", "soulbound": False},
            {"pet_id": "FROST_WISP", "family": "WISP", "rarity_idx": 2, "rarity": "RARE", "display_name": "Frost Wisp", "soulbound": False},
            {"pet_id": "RIFT_FERRET", "family": "RIFT_FERRET", "rarity_idx": 3, "rarity": "EPIC", "display_name": "Rift Ferret", "soulbound": True},
            {"pet_id": "COPPER_GOLEM", "family": "COPPER_GOLEM", "rarity_idx": 0, "rarity": "COMMON", "display_name": "Copper Golem", "soulbound": False},
        ]
        prices = _make_market_prices({
            "BEE;0": {"any": {"lowest": 500_000.0, "second_lowest": 600_000.0, "count": 5}, "lvl1": None, "max": None},
            "OWL;4": {"any": {"lowest": 5_000_000.0, "second_lowest": 5_500_000.0, "count": 3}, "lvl1": None, "max": None},
            "WOLF;0": {"any": {"lowest": 100_000.0, "second_lowest": None, "count": 1}, "lvl1": None, "max": None},
            "WOLF;4": {"any": {"lowest": 2_000_000.0, "second_lowest": 2_100_000.0, "count": 10}, "lvl1": None, "max": None},
            "FROST_WISP;2": {"any": {"lowest": 12_000_000.0, "second_lowest": 13_000_000.0, "count": 4}, "lvl1": None, "max": None},
        })
        detail = {
            "economy": {"total_cash": 100.0},
            "leveling": {"highest_pet_score": 3},
            "pets": {
                "pet_score": 3,
                "list": [
                    {"type": "IRON_GOLEM", "tier": "COMMON", "exp": 0},
                    {"type": "DROPLET_WISP", "tier": "UNCOMMON", "exp": 0},
                ],
            },
        }
        res = sb_pets.compute_cheapest_pets(detail, catalog, prices)
        # Budget=None must not mutate or clip against total_cash=100
        self.assertIsNone(res["budget"])
        pet_ids = [r["pet_id"] for r in res["rows"]]
        # GOLEM skipped (owned IRON_GOLEM), DROPLET_WISP skipped (owned), RIFT_FERRET & COPPER_GOLEM hidden
        self.assertNotIn("GOLEM", pet_ids)
        self.assertNotIn("DROPLET_WISP", pet_ids)
        self.assertNotIn("RIFT_FERRET", pet_ids)
        self.assertNotIn("COPPER_GOLEM", pet_ids)
        # WOLF deduped to COMMON (100k/score vs 400k/score)
        self.assertEqual(pet_ids.count("WOLF"), 1)
        wolf_row = next(r for r in res["rows"] if r["pet_id"] == "WOLF")
        self.assertEqual(wolf_row["rarity"], "COMMON")
        self.assertTrue(wolf_row["low_liq"])

        # BEE picks NPC 50c, OWL picks NPC 2.2M, FROST_WISP gives +1 delta over DROPLET_WISP
        bee_row = next(r for r in res["rows"] if r["pet_id"] == "BEE")
        self.assertEqual(bee_row["price"], 50.0)
        self.assertEqual(bee_row["source"], "npc")
        self.assertFalse(bee_row["low_liq"])
        owl_row = next(r for r in res["rows"] if r["pet_id"] == "OWL")
        self.assertEqual(owl_row["price"], 2_200_000.0)
        self.assertEqual(owl_row["source"], "npc")
        self.assertEqual(owl_row["coins_per_score"], 440_000.0)
        wisp_row = next(r for r in res["rows"] if r["pet_id"] == "FROST_WISP")
        self.assertEqual(wisp_row["delta_score"], 1)

        out = sb_pets.format_cheapest_pets(res)
        self.assertIn("[NPC]", out)
        self.assertIn("[LOW-LIQ]", out)

        # include_untradeable=True exposes soulbound & 0-supply
        res_all = sb_pets.compute_cheapest_pets(detail, catalog, prices, include_untradeable=True)
        all_ids = {r["pet_id"] for r in res_all["rows"]}
        self.assertIn("RIFT_FERRET", all_ids)
        self.assertIn("COPPER_GOLEM", all_ids)

        # budget filters & reports affordable_count
        res_budget = sb_pets.compute_cheapest_pets(detail, catalog, prices, budget=200_000)
        self.assertEqual(res_budget["affordable_count"], 2)
        self.assertEqual([r["pet_id"] for r in res_budget["rows"]], ["BEE", "WOLF"])

    def test_score_deficit_and_include_max_level(self):
        catalog = [
            {"pet_id": "BEE", "family": "BEE", "rarity_idx": 0, "rarity": "COMMON", "display_name": "Bee", "soulbound": False},
            {"pet_id": "PHOENIX", "family": "PHOENIX", "rarity_idx": 7, "rarity": "SPECIAL", "display_name": "Phoenix", "soulbound": False},
        ]
        prices = _make_market_prices({
            "BEE;0": {
                "any": {"lowest": 100.0, "second_lowest": 200.0, "count": 5},
                "lvl1": None,
                "max": {"lowest": 250_000.0, "second_lowest": 300_000.0, "count": 2},
            },
        })
        detail = {
            "leveling": {"highest_pet_score": 25},
            "pets": {
                "pet_score": 5,
                "list": [
                    {"type": "BEE", "tier": "LEGENDARY", "exp": 0},
                ],
            },
        }
        res_no_max = sb_pets.compute_cheapest_pets(detail, catalog, prices, include_max_level=False)
        self.assertEqual(res_no_max["score_deficit"], 20)
        self.assertEqual(res_no_max["rows"], [])
        out_warn = sb_pets.format_cheapest_pets(res_no_max)
        self.assertIn("20", out_warn)
        self.assertIn("25", out_warn)

        res_max = sb_pets.compute_cheapest_pets(detail, catalog, prices, include_max_level=True)
        self.assertEqual(len(res_max["rows"]), 1)
        row = res_max["rows"][0]
        self.assertEqual(row["pet_id"], "BEE")
        self.assertEqual(row["price"], 250_000.0)
        self.assertEqual(row["delta_score"], 1)
        self.assertTrue(row["is_max_upgrade"])

    def test_george_taming_cap_10_pets_and_wisp_distinction(self):
        self.assertEqual(len(sb_pets.GEORGE_TAMING_SACRIFICES), 10)
        prices = _make_market_prices({
            "BABY_YETI;2": {"any": {"lowest": 100_000.0, "second_lowest": None, "count": 1}, "lvl1": None, "max": None},
            "BABY_YETI;3": {"any": {"lowest": 9_000_000.0, "second_lowest": 9_500_000.0, "count": 5}, "lvl1": None, "max": None},
            "BABY_YETI;4": {"any": {"lowest": 8_000_000.0, "second_lowest": 8_500_000.0, "count": 4}, "lvl1": None, "max": None},
            "FROST_WISP;2": {"any": {"lowest": 12_000_000.0, "second_lowest": 12_500_000.0, "count": 3}, "lvl1": None, "max": None},
            "ENDERMAN;5": {"any": {"lowest": 16_000_000.0, "second_lowest": 16_500_000.0, "count": 10}, "lvl1": None, "max": None},
        })
        detail = {
            "pets": {
                "sacrificed_pets": ["slug", "DROPLET_WISP", "WISP"],
                "list": [],
            }
        }
        res = sb_pets.compute_cheapest_pets(detail, [], prices, taming_cap=True)
        self.assertEqual(res["sacrificed_count"], 1)
        self.assertEqual(res["taming_cap"], 51)
        self.assertEqual(len(res["done"]), 1)
        self.assertEqual(res["done"][0]["pet_id"], "SLUG")
        missing_ids = [r["pet_id"] for r in res["missing"]]
        # DROPLET_WISP / WISP must NOT mark FROST_WISP as done
        self.assertIn("FROST_WISP", missing_ids)
        # RIFT_FERRET is ALWAYS present in missing with its Rift note
        ferret = next(r for r in res["missing"] if r["pet_id"] == "RIFT_FERRET")
        self.assertIn("3,000 Motes", ferret["note"])
        # BABY_YETI picks LEGENDARY 8M (cheaper >= EPIC, ignoring RARE 100k)
        yeti = next(r for r in res["missing"] if r["pet_id"] == "BABY_YETI")
        self.assertEqual(yeti["rarity"], "LEGENDARY")
        self.assertEqual(yeti["price"], 8_000_000.0)
        # Sorted by (price is None, price or 0, pet_id)
        self.assertEqual(missing_ids[:3], ["BABY_YETI", "FROST_WISP", "ENDERMAN"])

        out = sb_pets.format_cheapest_pets(res)
        self.assertIn("Taming 51/60", out)
        self.assertIn("RIFT / SOULBOUND: 3,000 Motes + 12 Riftwart Roots", out)

    def test_top_negative_raises_and_cli_integration(self):
        with self.assertRaises(ValueError):
            sb_pets.compute_cheapest_pets({}, [], sb_prices.MarketPrices(), top=-1)

        # CLI --top -1 must exit 2 before loading prices
        with mock.patch.object(sb_prices, "load_market_prices", side_effect=AssertionError("should not load prices")):
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                rc = sb_opt.main(["cheapest-pets", "--top", "-1"])
            self.assertEqual(rc, 2)

        # CLI end-to-end smoke
        catalog = [
            {"pet_id": "BEE", "family": "BEE", "rarity_idx": 0, "rarity": "COMMON", "display_name": "Bee", "soulbound": False},
        ]
        prices = _make_market_prices({})
        detail = {"leveling": {"highest_pet_score": 0}, "pets": {"pet_score": 0, "list": [], "sacrificed_pets": []}}
        with (
            mock.patch.object(sb_opt, "_load_runtime_context", return_value=(detail, {}, prices, [], None)),
            mock.patch.object(sb_pets, "load_pet_catalog", return_value=(catalog, True)),
            mock.patch.object(sb_pets, "load_pet_leveling_constants", return_value=(None, False)),
        ):
            out_std = io.StringIO()
            with contextlib.redirect_stdout(out_std):
                rc1 = sb_opt.main(["cheapest-pets", "--top", "5"])
            self.assertEqual(rc1, 0)
            self.assertIn("Bee", out_std.getvalue())
            self.assertIn("[NPC]", out_std.getvalue())

            out_tam = io.StringIO()
            with contextlib.redirect_stdout(out_tam):
                rc2 = sb_opt.main(["cheapest-pets", "--taming-cap"])
            self.assertEqual(rc2, 0)
            self.assertIn("RIFT_FERRET", out_tam.getvalue())

    def test_compute_pet_score_deduplicates_canonical_families(self):
        pets = [
            {"type": "FROST_WISP", "tier": "RARE", "exp": 0},
            {"type": "SUBZERO_WISP", "tier": "LEGENDARY", "exp": 25_353_230},
            {"type": "IRON_GOLEM", "tier": "COMMON", "exp": 0},
            {"type": "GOLEM", "tier": "EPIC", "exp": 0},
            {"type": "FRACTURED_MONTEZUMA_SOUL", "tier": "RARE", "exp": 0},
            {"type": "MONTEZUMA", "tier": "EPIC", "exp": 0},
        ]
        res = sb_pets.compute_pet_score(pets)
        # WISP: 5 (Leg) + 1 (max lvl) = 6; GOLEM: 4; MONTEZUMA: 4 -> total 14, 3 unique
        self.assertEqual(res["unique_pets"], 3)
        self.assertEqual(res["pet_score"], 14)
        self.assertEqual(res["max_level_pets"], 1)

    def test_ironman_cheapest_pets_suppresses_ah_and_format_markers(self):
        catalog = [
            {"pet_id": "BEE", "family": "BEE", "rarity_idx": 0, "rarity": "COMMON", "display_name": "Bee", "soulbound": False},
            {"pet_id": "WOLF", "family": "WOLF", "rarity_idx": 4, "rarity": "LEGENDARY", "display_name": "Wolf", "soulbound": False},
            {"pet_id": "RIFT_FERRET", "family": "RIFT_FERRET", "rarity_idx": 3, "rarity": "EPIC", "display_name": "Rift Ferret", "soulbound": True},
        ]
        prices = _make_market_prices({
            "WOLF;4": {"any": {"lowest": 100_000.0, "second_lowest": 120_000.0, "count": 3}, "lvl1": None, "max": None},
        })
        detail = {"leveling": {"highest_pet_score": 10}, "pets": {"pet_score": 5, "list": []}}
        res = sb_pets.compute_cheapest_pets(detail, catalog, prices, ironman=True)
        self.assertTrue(res["ironman"])
        by_id = {r["pet_id"]: r for r in res["rows"]}
        self.assertEqual(by_id["BEE"]["source"], "npc")
        self.assertEqual(by_id["BEE"]["price"], 50.0)
        self.assertIsNone(by_id["WOLF"]["price"])
        self.assertEqual(by_id["WOLF"]["source"], "ironman")
        self.assertIn("RIFT_FERRET", by_id)

        out = sb_pets.format_cheapest_pets(res)
        self.assertIn("IRONMAN", out)
        self.assertIn("nominal", out.lower())

        # Taming cap ironman + filtered marker
        res_tam = sb_pets.compute_cheapest_pets(detail, catalog, prices, taming_cap=True, top=2, ironman=True)
        self.assertTrue(res_tam["ironman"])
        for r in res_tam["rows"]:
            self.assertIsNone(r["price"])
        out_tam = sb_pets.format_cheapest_pets(res_tam)
        self.assertIn("IRONMAN", out_tam)
        self.assertIn("showing 2 of", out_tam)


if __name__ == "__main__":
    unittest.main(verbosity=2)
