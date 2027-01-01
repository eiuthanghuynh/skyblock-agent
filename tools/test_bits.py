#!/usr/bin/env python3
"""Unit tests for tools/sb_bits.py and the bits-roi CLI command."""

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest import mock

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import mc_local  # noqa: E402
import sb_bits  # noqa: E402
import sb_opt  # noqa: E402
import sb_prices  # noqa: E402
import sb_sync  # noqa: E402
import sb_volume  # noqa: E402


def _make_44_elizabeth_json() -> dict:
    """Build a realistic 44-recipe ELIZABETH_NPC.json payload matching NEUREPO."""
    entries = [
        ("GOD_POTION_2", ["SKYBLOCK_BIT:1500"]),
        ("KISMET_FEATHER", ["SKYBLOCK_BIT:1350"]),
        ("KAT_FLOWER", ["SKYBLOCK_BIT:500"]),
        ("KAT_BOUQUET", ["SKYBLOCK_BIT:2500"]),
        ("HEAT_CORE", ["SKYBLOCK_BIT:3000"]),
        ("HYPER_CATALYST_UPGRADE", ["SKYBLOCK_BIT:300"]),
        ("ULTIMATE_CARROT_CANDY_UPGRADE", ["SKYBLOCK_BIT:8000"]),
        ("COLOSSAL_EXP_BOTTLE_UPGRADE", ["SKYBLOCK_BIT:1200"]),
        ("JUMBO_BACKPACK_UPGRADE", ["SKYBLOCK_BIT:4000"]),
        ("MINION_STORAGE_EXPANDER", ["SKYBLOCK_BIT:1500"]),
        ("MATRIARCH_PARFUM", ["SKYBLOCK_BIT:1200"]),
        ("HOLOGRAM", ["SKYBLOCK_BIT:2000"]),
        ("DITTO_BLOB", ["SKYBLOCK_BIT:600"]),
        ("BUILDERS_WAND", ["SKYBLOCK_BIT:12000"]),
        ("BLOCK_ZAPPER", ["SKYBLOCK_BIT:5000"]),
        ("BITS_TALISMAN", ["SKYBLOCK_BIT:15000"]),
        ("POCKET_SACK_IN_A_SACK", ["SKYBLOCK_BIT:8000"]),
        ("LARGE_DUNGEON_SACK", ["SKYBLOCK_BIT:14000"]),
        ("RUNE_SACK", ["SKYBLOCK_BIT:14000"]),
        ("FLOWER_SACK", ["SKYBLOCK_BIT:14000"]),
        ("DWARVEN_MINES_SACK", ["SKYBLOCK_BIT:14000"]),
        ("CRYSTAL_HOLLOWS_SACK", ["SKYBLOCK_BIT:14000"]),
        ("PORTALIZER", ["SKYBLOCK_BIT:4800"]),
        ("TRIO_CONTACTS_ADDON", ["SKYBLOCK_BIT:6450"]),
        ("ABICASE_BLUE_AQUA", ["SKYBLOCK_BIT:17000"]),
        ("ABICASE_BLUE_BLUE", ["SKYBLOCK_BIT:17000"]),
        ("ABICASE_BLUE_GREEN", ["SKYBLOCK_BIT:17000"]),
        ("ABICASE_BLUE_RED", ["SKYBLOCK_BIT:17000"]),
        ("ABICASE_BLUE_YELLOW", ["SKYBLOCK_BIT:17000"]),
        ("ABICASE_REZAR", ["SKYBLOCK_BIT:26000"]),
        ("ABICASE_SUMSUNG_1", ["SKYBLOCK_BIT:15000"]),
        ("ABICASE_SUMSUNG_2", ["SKYBLOCK_BIT:25000", "ABICASE_SUMSUNG_1"]),
        ("AUTOPET_RULES_2", ["SKYBLOCK_BIT:21000"]),
        ("DYE_PURE_BLACK", ["SKYBLOCK_BIT:250000"]),
        ("DYE_PURE_WHITE", ["SKYBLOCK_BIT:250000"]),
        ("INFERNO_FUEL_BLOCK", ["SKYBLOCK_BIT:75"]),
        ("EXPERTISE;1", ["SKYBLOCK_BIT:4000"]),
        ("COMPACT;1", ["SKYBLOCK_BIT:4000"]),
        ("CULTIVATING;1", ["SKYBLOCK_BIT:4000"]),
        ("CHAMPION;1", ["SKYBLOCK_BIT:4000"]),
        ("HECATOMB;1", ["SKYBLOCK_BIT:6000"]),
        ("TOXOPHILITE;1", ["SKYBLOCK_BIT:4000"]),
        ("ACCESSORY_ENRICHMENT", ["SKYBLOCK_BIT:5000"]),
        ("ATTRIBUTE_SHARD_COOKIE_EATER;1", ["SKYBLOCK_BIT:5000"]),
    ]
    return {
        "internalname": "ELIZABETH_NPC",
        "recipes": [
            {"type": "npc_shop", "cost": cost, "result": res}
            for res, cost in entries
        ],
    }


def _bz_product(buy_price: float, sell_price: float) -> dict:
    return {
        "quick_status": {
            "buyPrice": buy_price,
            "sellPrice": sell_price,
        }
    }


class TestBitsCatalogAndCache(unittest.TestCase):
    def test_load_all_44_recipes_from_local_neurepo(self):
        with tempfile.TemporaryDirectory() as tmp:
            inst = Path(tmp) / "mc"
            cache_dir = Path(tmp) / "cache"
            eliz_path = inst / "skyhanni" / "neurepo" / "items" / "ELIZABETH_NPC.json"
            eliz_path.parent.mkdir(parents=True, exist_ok=True)
            eliz_path.write_text(json.dumps(_make_44_elizabeth_json()), encoding="utf-8")

            catalog, stale = sb_bits.load_bits_shop_catalog(
                inst, cache_dir=cache_dir
            )
            self.assertFalse(stale)
            self.assertEqual(len(catalog), 44)
            by_id = {row["result_id"]: row for row in catalog}
            self.assertEqual(by_id["GOD_POTION_2"]["bits_cost"], 1500)
            self.assertEqual(by_id["GOD_POTION_2"]["extra_costs"], [])
            self.assertEqual(by_id["ABICASE_SUMSUNG_2"]["bits_cost"], 25000)
            self.assertEqual(
                by_id["ABICASE_SUMSUNG_2"]["extra_costs"], [("ABICASE_SUMSUNG_1", 1)]
            )

    def test_empty_remote_payload_never_poisons_valid_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache_dir = Path(tmp) / "cache"
            cache_dir.mkdir(parents=True, exist_ok=True)
            cache_file = cache_dir / "neu_elizabeth_bits.json"

            good_payload = _make_44_elizabeth_json()
            catalog, stale = sb_bits.load_bits_shop_catalog(
                None,
                cache_dir=cache_dir,
                refresh=True,
                fetcher=lambda _url: good_payload,
            )
            self.assertFalse(stale)
            self.assertEqual(len(catalog), 44)
            self.assertTrue(cache_file.exists())

            # Refresh with empty recipes must NOT overwrite cache with []
            catalog2, stale2 = sb_bits.load_bits_shop_catalog(
                None,
                cache_dir=cache_dir,
                refresh=True,
                fetcher=lambda _url: {"recipes": []},
            )
            self.assertTrue(stale2)
            self.assertEqual(len(catalog2), 44)
            cached_on_disk = json.loads(cache_file.read_text(encoding="utf-8"))
            self.assertEqual(len(cached_on_disk), 44)

    def test_load_fame_ranks_reads_local_and_falls_back(self):
        self.assertEqual(len(sb_bits.DEFAULT_FAME_RANKS), 24)
        self.assertIn("STATESPERSON", sb_bits.DEFAULT_FAME_RANKS)
        self.assertAlmostEqual(
            sb_bits.DEFAULT_FAME_RANKS["STATESPERSON"]["bits_multiplier"], 2.04
        )

        with tempfile.TemporaryDirectory() as tmp:
            inst = Path(tmp) / "mc"
            fame_path = inst / "skyhanni" / "shrepo" / "constants" / "FameRank.json"
            fame_path.parent.mkdir(parents=True, exist_ok=True)
            custom = {
                "fame_rank": {
                    "NEW_PLAYER": {"name": "New player", "bits_multiplier": 1.0},
                    "STATESPERSON": {"name": "Statesperson", "bits_multiplier": 2.04},
                }
            }
            fame_path.write_text(json.dumps(custom), encoding="utf-8")
            loaded = sb_bits.load_fame_ranks(inst)
            self.assertEqual(set(loaded.keys()), {"NEW_PLAYER", "STATESPERSON"})

            fallback = sb_bits.load_fame_ranks(Path(tmp) / "missing")
            self.assertEqual(len(fallback), 24)
            self.assertAlmostEqual(fallback["PARAGON"]["bits_multiplier"], 2.4)


class TestMarketResolutionAndTaxes(unittest.TestCase):
    def test_enchanted_book_and_attribute_shard_mappings(self):
        prices = sb_prices.MarketPrices(
            bazaar={
                "ENCHANTMENT_EXPERTISE_1": _bz_product(4_000_000.0, 3_600_000.0),
                "SHARD_BITBUG": _bz_product(5_000_000.0, 4_500_000.0),
            }
        )
        shards_catalog = {
            "attributes": [
                {
                    "internalName": "ATTRIBUTE_SHARD_COOKIE_EATER;1",
                    "bazaarName": "SHARD_BITBUG",
                    "displayName": "Bitbug",
                }
            ]
        }

        book = sb_bits.resolve_bits_item_market(
            "EXPERTISE;1", prices, sell_mode="offer"
        )
        self.assertEqual(book["market_id"], "ENCHANTMENT_EXPERTISE_1")
        self.assertEqual(book["source"], "bazaar")
        self.assertAlmostEqual(book["tax"], 4_000_000.0 * 0.0125)
        self.assertAlmostEqual(book["net_proceeds"], 4_000_000.0 * (1.0 - 0.0125))

        book_inst = sb_bits.resolve_bits_item_market(
            "EXPERTISE;1", prices, sell_mode="instant"
        )
        self.assertAlmostEqual(book_inst["net_proceeds"], 3_600_000.0 * (1.0 - 0.0125))

        shard = sb_bits.resolve_bits_item_market(
            "ATTRIBUTE_SHARD_COOKIE_EATER;1",
            prices,
            shards_catalog=shards_catalog,
            sell_mode="offer",
        )
        self.assertEqual(shard["market_id"], "SHARD_BITBUG")
        self.assertAlmostEqual(shard["net_proceeds"], 5_000_000.0 * (1.0 - 0.0125))

        # Fallback SHARD_<X> when catalog entry is absent
        prices2 = sb_prices.MarketPrices(
            bazaar={"SHARD_COOKIE_EATER": _bz_product(2_000_000.0, 1_800_000.0)}
        )
        shard_fb = sb_bits.resolve_bits_item_market(
            "ATTRIBUTE_SHARD_COOKIE_EATER;1", prices2, shards_catalog=None
        )
        self.assertEqual(shard_fb["market_id"], "SHARD_COOKIE_EATER")
        self.assertAlmostEqual(shard_fb["net_proceeds"], 2_000_000.0 * (1.0 - 0.0125))

    def test_accessory_enrichment_picks_best_liquid_variant(self):
        prices = sb_prices.MarketPrices(
            bazaar={
                "TALISMAN_ENRICHMENT_MAGIC_FIND": _bz_product(6_000_000.0, 5_500_000.0),
                "TALISMAN_ENRICHMENT_STRENGTH": _bz_product(4_500_000.0, 4_100_000.0),
            },
            ah_live={
                # Higher price but low liquidity (count=1) -> should prefer liquid Magic Find
                "TALISMAN_ENRICHMENT_FEROCITY": {
                    "lowest": 10_000_000.0,
                    "second_lowest": None,
                    "count": 1,
                }
            },
        )
        res = sb_bits.resolve_bits_item_market("ACCESSORY_ENRICHMENT", prices)
        self.assertEqual(res["market_id"], "TALISMAN_ENRICHMENT_MAGIC_FIND")
        self.assertEqual(res["source"], "bazaar")
        self.assertFalse(res["low_liq"])
        self.assertAlmostEqual(res["net_proceeds"], 6_000_000.0 * (1.0 - 0.0125))

        # Falls back to generic ACCESSORY_ENRICHMENT on AH if no TALISMAN_ENRICHMENT_* priced
        prices_generic = sb_prices.MarketPrices(
            ah_live={
                "ACCESSORY_ENRICHMENT": {"lowest": 6_000_000.0, "second_lowest": 6_100_000.0, "count": 25},
            }
        )
        res_gen = sb_bits.resolve_bits_item_market("ACCESSORY_ENRICHMENT", prices_generic)
        self.assertEqual(res_gen["market_id"], "ACCESSORY_ENRICHMENT")
        self.assertEqual(res_gen["source"], "ah")
        self.assertFalse(res_gen["low_liq"])

    def test_ah_bin_fee_and_claim_tax_and_low_liq(self):
        prices = sb_prices.MarketPrices(
            ah_live={
                # Tier 2 creation fee (2%) + claim tax (1%) for 20M
                "AUTOPET_RULES_2": {"lowest": 20_000_000.0, "second_lowest": 21_000_000.0, "count": 5},
                # Low liquidity (count <= 2)
                "HOLOGRAM": {"lowest": 5_000_000.0, "second_lowest": 6_000_000.0, "count": 2},
                # Unlisted (count == 0)
                "PORTALIZER": {"lowest": 1_000_000.0, "second_lowest": None, "count": 0},
            }
        )
        pet = sb_bits.resolve_bits_item_market("AUTOPET_RULES_2", prices)
        self.assertEqual(pet["source"], "ah")
        self.assertFalse(pet["low_liq"])
        # 20M: creation fee = 400k (2%), claim tax = 200k (1%) -> net = 19.4M
        self.assertAlmostEqual(pet["fee"], 400_000.0)
        self.assertAlmostEqual(pet["tax"], 200_000.0)
        self.assertAlmostEqual(pet["net_proceeds"], 19_400_000.0)

        holo = sb_bits.resolve_bits_item_market("HOLOGRAM", prices)
        self.assertTrue(holo["low_liq"])
        self.assertEqual(holo["ah_count"], 2)
        # 5M: creation fee = 50k (1%), claim tax = 50k (1%) -> net = 4.9M
        self.assertAlmostEqual(holo["net_proceeds"], 4_900_000.0)

        port = sb_bits.resolve_bits_item_market("PORTALIZER", prices)
        self.assertEqual(port["source"], "missing")
        self.assertEqual(port["ah_count"], 0)
        self.assertIsNone(port["net_proceeds"])


class TestComputeBitsROI(unittest.TestCase):
    def test_abicase_sumsung_2_market_deducted_and_40k_bits_fallback(self):
        catalog = [
            {"result_id": "ABICASE_SUMSUNG_1", "result_qty": 1, "bits_cost": 15000, "extra_costs": []},
            {
                "result_id": "ABICASE_SUMSUNG_2",
                "result_qty": 1,
                "bits_cost": 25000,
                "extra_costs": [("ABICASE_SUMSUNG_1", 1)],
            },
        ]

        # Case 1: ABICASE_SUMSUNG_1 has live AH price (15M) -> deducted from SUMSUNG_2 proceeds
        prices_with_s1 = sb_prices.MarketPrices(
            bazaar={"BOOSTER_COOKIE": _bz_product(12_000_000.0, 11_500_000.0)},
            ah_live={
                "ABICASE_SUMSUNG_1": {"lowest": 15_000_000.0, "second_lowest": 15_500_000.0, "count": 5},
                "ABICASE_SUMSUNG_2": {"lowest": 45_000_000.0, "second_lowest": 46_000_000.0, "count": 4},
            },
        )
        res1 = sb_bits.compute_bits_roi(prices_with_s1, catalog)
        row2_m = next(r for r in res1["all_rows"] if r["item_id"] == "ABICASE_SUMSUNG_2")
        # 45M net after 2% fee (900k) + 1% claim (450k) = 43.65M; minus 15M input = 28.65M / 25000 = 1146.0
        self.assertEqual(row2_m["effective_bits"], 25000)
        self.assertAlmostEqual(row2_m["extra_coin_cost"], 15_000_000.0)
        self.assertAlmostEqual(row2_m["net_coin_gain"], 28_650_000.0)
        self.assertAlmostEqual(row2_m["coins_per_bit"], 28_650_000.0 / 25000.0)

        # Case 2: ABICASE_SUMSUNG_1 has NO live market price -> 40,000 Bits fallback + clear note
        prices_no_s1 = sb_prices.MarketPrices(
            bazaar={"BOOSTER_COOKIE": _bz_product(12_000_000.0, 11_500_000.0)},
            ah_live={
                "ABICASE_SUMSUNG_2": {"lowest": 45_000_000.0, "second_lowest": 46_000_000.0, "count": 4},
            },
        )
        res2 = sb_bits.compute_bits_roi(prices_no_s1, catalog)
        row2_fb = next(r for r in res2["all_rows"] if r["item_id"] == "ABICASE_SUMSUNG_2")
        self.assertEqual(row2_fb["effective_bits"], 40000)
        self.assertAlmostEqual(row2_fb["net_coin_gain"], 43_650_000.0)
        self.assertAlmostEqual(row2_fb["coins_per_bit"], 43_650_000.0 / 40000.0)
        self.assertIn("40,000", row2_fb["note"])

    def test_fame_rank_cookie_profit_breakeven_and_filtering(self):
        catalog = [
            {"result_id": "KISMET_FEATHER", "result_qty": 1, "bits_cost": 1350, "extra_costs": []},
            {"result_id": "HOLOGRAM", "result_qty": 1, "bits_cost": 2000, "extra_costs": []},
            {"result_id": "PORTALIZER", "result_qty": 1, "bits_cost": 4800, "extra_costs": []},
            {"result_id": "SOULBOUND_ITEM", "result_qty": 1, "bits_cost": 1000, "extra_costs": []},
        ]
        prices = sb_prices.MarketPrices(
            bazaar={
                "BOOSTER_COOKIE": _bz_product(10_000_000.0, 9_500_000.0),
                "KISMET_FEATHER": _bz_product(1_500_000.0, 1_400_000.0),
            },
            ah_live={
                # Low liquidity (count=1) with higher cpb than Kismet; must NOT be picked as best_liquid
                "HOLOGRAM": {"lowest": 5_000_000.0, "second_lowest": None, "count": 1},
                "SOULBOUND_ITEM": {"lowest": 10_000_000.0, "second_lowest": 11_000_000.0, "count": 5},
            },
        )
        items_by_id = {
            "SOULBOUND_ITEM": {"id": "SOULBOUND_ITEM", "name": "Soulbound Toy", "soulbound": "COOP"},
        }
        cc = {"rank": "ambassador", "bitsAvailable": 10000}

        # SkyBlockAPI rank (AMBASSADOR = 2.0x -> 9600 bits)
        res_cc = sb_bits.compute_bits_roi(
            prices, catalog, community_center=cc, items_by_id=items_by_id
        )
        self.assertEqual(res_cc["fame_rank"], "AMBASSADOR")
        self.assertEqual(res_cc["rank_source"], "skyblockapi")
        self.assertEqual(res_cc["bits_per_cookie"], 9600)
        self.assertEqual(res_cc["bits_available"], 10000)

        # Hidden count includes PORTALIZER (0 supply) + SOULBOUND_ITEM (soulbound)
        self.assertEqual(res_cc["hidden_count"], 2)
        shown_ids = [r["item_id"] for r in res_cc["rows"]]
        self.assertEqual(shown_ids, ["HOLOGRAM", "KISMET_FEATHER"])
        self.assertEqual(res_cc["best_liquid"]["item_id"], "KISMET_FEATHER")

        # --include-all surfaces all 4 items
        res_all = sb_bits.compute_bits_roi(
            prices, catalog, community_center=cc, items_by_id=items_by_id, include_all=True
        )
        self.assertEqual(len(res_all["rows"]), 4)

        # CLI FameRank override: STATESPERSON = 2.04 -> 4800 * 2.04 = 9792 bits
        res_cli = sb_bits.compute_bits_roi(
            prices,
            catalog,
            fame_rank="STATESPERSON",
            community_center=cc,
            items_by_id=items_by_id,
        )
        self.assertEqual(res_cli["fame_rank"], "STATESPERSON")
        self.assertEqual(res_cli["rank_source"], "cli")
        self.assertAlmostEqual(res_cli["multiplier"], 2.04)
        self.assertEqual(res_cli["bits_per_cookie"], 9792)

        expected_cpb = (1_500_000.0 * (1.0 - 0.0125)) / 1350.0
        self.assertAlmostEqual(res_cli["best_cpb"], expected_cpb)
        self.assertAlmostEqual(res_cli["cookie_gross"], 9792 * expected_cpb)
        self.assertAlmostEqual(res_cli["cookie_net"], 9792 * expected_cpb - 10_000_000.0)
        self.assertAlmostEqual(res_cli["break_even_cpb"], 10_000_000.0 / 9792.0)
        self.assertAlmostEqual(res_cli["available_bits_value"], 10000 * expected_cpb)

        rendered = sb_bits.format_bits_roi(res_cli)
        self.assertIn("Statesperson", rendered)
        self.assertIn("[LOW-LIQ]", rendered)
        self.assertIn("10,000", rendered)

    def test_bits_roi_real_volume_oversupply_skips_best_liquid_and_ironman_skips_volume(self):
        catalog = [
            {"result_id": "OVERSUPPLIED_RELIC", "result_qty": 1, "bits_cost": 1000, "extra_costs": []},
            {"result_id": "KISMET_FEATHER", "result_qty": 1, "bits_cost": 1350, "extra_costs": []},
        ]
        prices = sb_prices.MarketPrices(
            bazaar={
                "BOOSTER_COOKIE": _bz_product(10_000_000.0, 9_500_000.0),
                "KISMET_FEATHER": {
                    "quick_status": {
                        "buyPrice": 1_500_000.0,
                        "sellPrice": 1_400_000.0,
                        "buyMovingWeek": 2500.0,
                        "sellMovingWeek": 2500.0,
                    }
                },
            },
            ah_live={
                # ah_count=20 would have looked "liquid" under listing-only rules!
                "OVERSUPPLIED_RELIC": {"lowest": 5_000_000.0, "second_lowest": 5_100_000.0, "count": 20},
            },
        )
        volume_map = {
            "OVERSUPPLIED_RELIC": {
                "market": "ah",
                "source": "coflnet_ah",
                "sales_1d": 0.0,
                "sales_7d": 2.0,
                "sales_30d": 6.0,
                "avg_per_day_7d": 2.0 / 7.0,
                "avg_per_day_30d": 6.0 / 30.0,
            },
        }
        with mock.patch("urllib.request.urlopen", side_effect=AssertionError("Network forbidden!")):
            res = sb_bits.compute_bits_roi(
                prices,
                catalog,
                volume_map=volume_map,
                allow_volume_network=False,
            )

        by_id = {r["item_id"]: r for r in res["rows"]}
        trap = by_id["OVERSUPPLIED_RELIC"]
        self.assertTrue(trap["low_liq"])
        self.assertTrue(trap["hard_to_sell"])
        self.assertEqual(trap["demand_tier"], "ILLIQUID")
        self.assertIsNotNone(trap["days_of_supply"])
        self.assertIn("volume", trap)

        # best_liquid must skip the oversupplied trap and pick KISMET_FEATHER (sales_7d=5000)
        self.assertEqual(res["best_liquid"]["item_id"], "KISMET_FEATHER")
        self.assertFalse(res["best_liquid_fallback"])
        self.assertEqual(by_id["KISMET_FEATHER"]["demand_tier"], "MEDIUM")

        rendered = sb_bits.format_bits_roi(res)
        self.assertIn("[ILLIQUID]", rendered)
        self.assertIn("[HARD-TO-SELL]", rendered)
        self.assertIn("0/2/6", rendered)
        header_line = next(ln for ln in rendered.splitlines() if "Sold(1d/7d/30d)" in ln)
        trap_line = next(ln for ln in rendered.splitlines() if "0/2/6 [ILLIQUID] [HARD-TO-SELL]" in ln)
        self.assertEqual(header_line.index("Notes / Flags"), trap_line.index("0/2/6 [ILLIQUID] [HARD-TO-SELL]") + 33)

        # Offline fallback (demand_tier == UNKNOWN) degrades cleanly without crashing
        with mock.patch("urllib.request.urlopen", side_effect=AssertionError("Network forbidden!")):
            res_offline = sb_bits.compute_bits_roi(prices, catalog, allow_volume_network=False)
        by_id_off = {r["item_id"]: r for r in res_offline["rows"]}
        self.assertEqual(by_id_off["OVERSUPPLIED_RELIC"]["demand_tier"], "UNKNOWN")
        self.assertFalse(by_id_off["OVERSUPPLIED_RELIC"]["low_liq"])  # ah_count=20 > 2 fallback
        rendered_off = sb_bits.format_bits_roi(res_offline)
        self.assertIn("[NO-VOL-DATA]", rendered_off)

        # Ironman skips all volume / CoflNet fetches cleanly
        with mock.patch.object(sb_volume, "fetch_volumes_batch", side_effect=AssertionError("Ironman must skip volume!")):
            res_iron = sb_bits.compute_bits_roi(prices, catalog, ironman=True)
        self.assertTrue(res_iron["ironman"])


class TestBitsRoiCLI(unittest.TestCase):
    def test_negative_top_returns_exit_code_2_before_loading_prices(self):
        err_buf = io.StringIO()
        with mock.patch.object(sb_prices, "load_market_prices") as mock_prices:
            with redirect_stderr(err_buf):
                rc = sb_opt.main(["bits-roi", "--top", "-1"])
        self.assertEqual(rc, 2)
        mock_prices.assert_not_called()
        self.assertIn("--top", err_buf.getvalue())

    def test_invalid_fame_rank_returns_exit_code_2_before_loading_prices(self):
        err_buf = io.StringIO()
        with mock.patch.object(sb_prices, "load_market_prices") as mock_prices:
            with redirect_stderr(err_buf):
                rc = sb_opt.main(["bits-roi", "--fame-rank", "NOT_A_RANK"])
        self.assertEqual(rc, 2)
        mock_prices.assert_not_called()

    def test_empty_fame_rank_returns_exit_code_2_before_loading_prices(self):
        err_buf = io.StringIO()
        with mock.patch.object(sb_prices, "load_market_prices") as mock_prices:
            with redirect_stderr(err_buf):
                rc = sb_opt.main(["bits-roi", "--fame-rank", ""])
        self.assertEqual(rc, 2)
        mock_prices.assert_not_called()

    def test_custom_local_fame_rank_accepted_by_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            inst = root / "mc"
            fame_path = inst / "skyhanni" / "shrepo" / "constants" / "FameRank.json"
            fame_path.parent.mkdir(parents=True, exist_ok=True)
            fame_path.write_text(
                json.dumps(
                    {
                        "fame_rank": {
                            "CUSTOM_LOCAL": {
                                "name": "Custom Local",
                                "bits_multiplier": 2.5,
                            }
                        }
                    }
                ),
                encoding="utf-8",
            )
            cfg_path = root / "config.json"
            cfg_path.write_text(json.dumps({"mc_instance_dir": str(inst)}), encoding="utf-8")
            prices = sb_prices.MarketPrices(
                bazaar={
                    "BOOSTER_COOKIE": _bz_product(10_000_000.0, 9_500_000.0),
                    "KISMET_FEATHER": _bz_product(1_500_000.0, 1_400_000.0),
                }
            )
            catalog = [{"result_id": "KISMET_FEATHER", "result_qty": 1, "bits_cost": 1350, "extra_costs": []}]
            out_buf = io.StringIO()
            with (
                mock.patch.object(sb_sync, "CONFIG_PATH", cfg_path),
                mock.patch.object(sb_sync, "DETAIL_PATH", root / "missing_detail.json"),
                mock.patch.object(sb_prices, "load_market_prices", return_value=prices),
                mock.patch.object(sb_bits, "load_bits_shop_catalog", return_value=(catalog, False)),
                mock.patch.object(sb_prices, "load_attribute_shards", return_value={}),
                mock.patch.object(sb_prices, "load_hypixel_items", return_value={}),
                mock.patch.object(sb_volume, "fetch_volumes_batch", return_value={}),
            ):
                with mock.patch("sys.stdout", out_buf):
                    rc = sb_opt.main(["bits-roi", "--fame-rank", "CUSTOM_LOCAL"])
            self.assertEqual(rc, 0)
            self.assertIn("Custom Local (CUSTOM_LOCAL, 2.50x via cli)", out_buf.getvalue())

    def test_guards_bits_bool_nonfinite_prices_and_negative_top(self):
        # 1. bitsAvailable: True / NaN in sb_bits & mc_local
        self.assertEqual(sb_bits._extract_bits_available({"bitsAvailable": True}), 0)
        self.assertEqual(sb_bits._extract_bits_available({"bits_available": float("nan")}), 0)

        uuid_dashless = "3168e3dcaf9b43ff98b2d3d72e12cb30"
        uuid_dashed = "3168e3dc-af9b-43ff-98b2-d3d72e12cb30"
        with tempfile.TemporaryDirectory() as tmp:
            inst = Path(tmp) / "mc"
            sbapi = inst / "config" / "skyblockapi"
            sbapi.mkdir(parents=True, exist_ok=True)
            (sbapi / "community_center.json").write_text(
                json.dumps(
                    {
                        "@skyblockapi:data": {
                            uuid_dashed: {"bitsAvailable": {"Banana": True}}
                        }
                    }
                ),
                encoding="utf-8",
            )
            snap = mc_local.read_skyblockapi_snapshot(inst, uuid_dashless, "Banana")
            self.assertEqual(snap["community_center"]["bitsAvailable"], 0)

        # 2. NaN / non-numeric / bool price does not crash
        prices = sb_prices.MarketPrices(
            bazaar={
                "KISMET_FEATHER": {"quick_status": {"buyPrice": float("nan"), "sellPrice": "bad"}},
                "HEAT_CORE": {"quick_status": {"buyPrice": True, "sellPrice": float("inf")}},
            },
        )
        prices.ah_live = {
            "KISMET_FEATHER": {"lowest": "not-a-num", "count": 5},
            "HEAT_CORE": {"lowest": float("nan"), "count": True},
        }
        res_k = sb_bits.resolve_bits_item_market("KISMET_FEATHER", prices)
        self.assertIsNone(res_k["net_proceeds"])
        self.assertEqual(res_k["status"], "no_supply")
        res_h = sb_bits.resolve_bits_item_market("HEAT_CORE", prices)
        self.assertIsNone(res_h["net_proceeds"])
        self.assertEqual(res_h["status"], "no_supply")

        # 3. compute_bits_roi top=-1 and fame_rank="" raise ValueError
        with self.assertRaises(ValueError):
            sb_bits.compute_bits_roi(sb_prices.MarketPrices(), [], top=-1)
        with self.assertRaises(ValueError):
            sb_bits.compute_bits_roi(sb_prices.MarketPrices(), [], fame_rank="")


if __name__ == "__main__":
    unittest.main()
