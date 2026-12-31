#!/usr/bin/env python3
"""Unit tests for canonical Patch 0.28 constants and fee formulas in sb_constants.py."""

import sys
import unittest
from pathlib import Path

if sys.stdout is not None and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import sb_constants  # noqa: E402


class TestSbConstants(unittest.TestCase):
    def test_garden_xp_table(self):
        self.assertEqual(len(sb_constants.GARDEN_XP), 15)
        self.assertEqual(sb_constants.GARDEN_XP[0], 0)
        self.assertEqual(sb_constants.GARDEN_XP[-1], 60_120)

    def test_minion_thresholds_include_700(self):
        self.assertEqual(sb_constants.MINION_SLOT_THRESHOLDS[-1], 700)
        self.assertEqual(sb_constants.MINION_SLOT_THRESHOLDS[-2], 650)

    def test_mp_by_rarity_special_zero_and_divine(self):
        self.assertEqual(sb_constants.MP_BY_RARITY["COMMON"], 3)
        self.assertEqual(sb_constants.MP_BY_RARITY["MYTHIC"], 22)
        self.assertEqual(sb_constants.MP_BY_RARITY["DIVINE"], 28)
        self.assertEqual(sb_constants.MP_BY_RARITY["SPECIAL"], 0)
        self.assertEqual(sb_constants.MP_BY_RARITY["VERY_SPECIAL"], 0)

    def test_croesus_window_72h(self):
        self.assertEqual(sb_constants.CROESUS_WINDOW_HOURS, 72)
        self.assertEqual(sb_constants.CROESUS_WINDOW_MS, 72 * 3600 * 1000)

    def test_ah_bin_fees_and_net_proceeds(self):
        self.assertEqual(sb_constants.ah_bin_fees(0), (0.0, 0.0))
        self.assertEqual(sb_constants.ah_bin_fees(-500), (0.0, 0.0))
        self.assertEqual(sb_constants.ah_bin_net_proceeds(0), 0.0)
        self.assertEqual(sb_constants.ah_bin_net_proceeds(-100), 0.0)

        # < 10M creation 1%, <= 1M claim 0
        self.assertEqual(sb_constants.ah_bin_fees(500_000), (5_000.0, 0.0))
        self.assertAlmostEqual(sb_constants.ah_bin_net_proceeds(500_000), 495_000.0)

        # Claim tax capped so claimed amount never drops below 1,000,000
        self.assertEqual(sb_constants.ah_bin_fees(1_005_000), (10_050.0, 5_000.0))
        self.assertAlmostEqual(sb_constants.ah_bin_net_proceeds(1_005_000), 989_950.0)

        # 5M -> 1% creation + 1% claim = 2%
        self.assertEqual(sb_constants.ah_bin_fees(5_000_000), (50_000.0, 50_000.0))
        self.assertAlmostEqual(sb_constants.ah_bin_net_proceeds(5_000_000), 4_900_000.0)

        # 10M boundary -> 2% creation + 1% claim = 3%
        self.assertEqual(sb_constants.ah_bin_fees(10_000_000), (200_000.0, 100_000.0))
        self.assertAlmostEqual(sb_constants.ah_bin_net_proceeds(10_000_000), 9_700_000.0)

        # 100M boundary -> 2% creation + 1% claim = 3%
        self.assertEqual(sb_constants.ah_bin_fees(100_000_000), (2_000_000.0, 1_000_000.0))
        self.assertAlmostEqual(sb_constants.ah_bin_net_proceeds(100_000_000), 97_000_000.0)

        # > 100M -> 2.5% creation + 1% claim = 3.5%
        self.assertEqual(sb_constants.ah_bin_fees(200_000_000), (5_000_000.0, 2_000_000.0))
        self.assertAlmostEqual(sb_constants.ah_bin_net_proceeds(200_000_000), 193_000_000.0)

    def test_legacy_generators_admin_accessories_and_forge_overrides(self):
        self.assertEqual(sb_constants.LEGACY_GENERATOR_TYPES, frozenset({"FISHING_GENERATOR"}))
        self.assertEqual(sb_constants.IGNORED_ADMIN_ACCESSORIES, frozenset({"ARGOFAY_TRINKET"}))
        self.assertEqual(
            sb_constants.FORGE_HOTM_OVERRIDES,
            {
                "GOLDEN_PLATE": 3,
                "PERFECT_JASPER_GEM": 5,
                "PERFECT_ONYX_GEM": 7,
                "PERFECT_AQUAMARINE_GEM": 7,
                "PERFECT_CITRINE_GEM": 7,
                "PERFECT_PERIDOT_GEM": 7,
                "BASE_CAMP_TRAVEL_SCROLL": 7,
            },
        )

    def test_constants_metadata_anchors(self):
        expected_ids = {
            "garden_xp",
            "croesus_window",
            "maddox_batphone",
            "minion_slots",
            "accessory_power_special",
            "hotm_xp",
            "hotf_xp",
            "garden_brass",
            "fairy_souls_total",
            "auto_slayer",
            "abicase_scaling",
            "commissions_et_reset",
            "drain_vitality",
        }
        by_id = {entry["id"]: entry for entry in sb_constants.CONSTANTS_METADATA}
        self.assertEqual(set(by_id.keys()), expected_ids)
        for cid, entry in by_id.items():
            self.assertTrue(entry.get("wiki_page"), f"{cid} missing wiki_page")
            self.assertTrue(entry.get("verified"), f"{cid} missing verified")
            self.assertIsInstance(entry.get("anchors"), list)
            self.assertGreater(len(entry["anchors"]), 0, f"{cid} missing anchors")

    def test_essence_perk_sb_xp_and_minion_tier_sb_xp(self):
        self.assertEqual(
            sb_constants.ESSENCE_PERK_SB_XP,
            (2, 2, 3, 5, 7, 8, 8, 8, 9, 10),
        )
        self.assertEqual(len(sb_constants.ESSENCE_PERK_SB_XP), 10)
        self.assertEqual(sum(sb_constants.ESSENCE_PERK_SB_XP), 62)

        self.assertEqual(
            sb_constants.MINION_TIER_SB_XP,
            {
                1: 1,
                2: 1,
                3: 1,
                4: 1,
                5: 1,
                6: 1,
                7: 2,
                8: 3,
                9: 4,
                10: 6,
                11: 12,
                12: 24,
            },
        )
        self.assertEqual(sum(sb_constants.MINION_TIER_SB_XP.values()), 57)

    def test_patch_028_minion_golemforge_fishing_spider_and_lvl200_pets(self):
        self.assertEqual(sb_constants.MINION_UNLOCK_INFO["COPPER"]["where"], "Golemforge")
        self.assertEqual(sb_constants.MINION_UNLOCK_INFO["GOLD"]["where"], "Golemforge")
        self.assertEqual(sb_constants.MINION_UNLOCK_INFO["IRON"]["where"], "Golemforge")

        for minion_key in (
            "RAW_COD",
            "SPONGE",
            "PUFFERFISH",
            "SQUID",
            "RAW_SALMON",
            "TROPICAL_FISH",
            "COD",
            "SALMON",
        ):
            self.assertIn(minion_key, sb_constants.MINION_UNLOCK_INFO)
            entry = sb_constants.MINION_UNLOCK_INFO[minion_key]
            self.assertEqual(set(entry.keys()), {"kind", "key", "tier", "label", "where"})

        self.assertEqual(sb_constants.SLAYER_XP_MAP["spider"][0], 10)
        self.assertEqual(sb_constants.SLAYER_XP_MAP["spider"][1], 25)
        self.assertEqual(
            sb_constants.LVL_200_PETS,
            ("GOLDEN_DRAGON", "JADE_DRAGON", "ROSE_DRAGON"),
        )


if __name__ == "__main__":
    unittest.main()
