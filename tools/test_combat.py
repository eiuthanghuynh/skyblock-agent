#!/usr/bin/env python3
"""Offline unit tests for tools/sb_combat.py and combat/crimson CLI integrations."""

import contextlib
import io
import json
import math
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

import sb_combat  # noqa: E402
import sb_inspect  # noqa: E402
import sb_opt  # noqa: E402
import sb_prices  # noqa: E402


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def _bz(buy: float, sell: float | None = None) -> dict:
    return {"quick_status": {"buyPrice": buy, "sellPrice": sell if sell is not None else buy * 0.96}}


def _make_prices() -> sb_prices.MarketPrices:
    return sb_prices.MarketPrices(
        bazaar={
            "HEAVY_PEARL": _bz(410_000.0, 405_000.0),
            "ENCHANTED_MYCELIUM": _bz(85_000.0, 82_000.0),
            "ENCHANTED_RED_SAND": _bz(90_000.0, 87_000.0),
            "NETHER_STAR": _bz(200_000.0, 190_000.0),
            "RECOMBOBULATOR_3000": _bz(8_200_000.0, 8_050_000.0),
            "HAMSTER_WHEEL": _bz(22_000.0, 21_000.0),
            "GOLDEN_TOOTH": _bz(95_000.0, 92_000.0),
            "FUMING_POTATO_BOOK": _bz(1_400_000.0, 1_350_000.0),
            "CRITICAL;6": _bz(1_100_000.0, 1_050_000.0),
            "WITHER_CATALYST": _bz(1_500_000.0, 1_450_000.0),
        },
        ah_live={
            "NECRON_HANDLE": {"lowest": 820_000_000.0, "second_lowest": 830_000_000.0, "count": 5},
            "SHADOW_WARP_SCROLL": {"lowest": 260_000_000.0, "second_lowest": 265_000_000.0, "count": 4},
            "IMPLOSION_SCROLL": {"lowest": 240_000_000.0, "second_lowest": 245_000_000.0, "count": 4},
            "WITHER_SHIELD_SCROLL": {"lowest": 210_000_000.0, "second_lowest": 215_000_000.0, "count": 4},
            "OVERFLUX_CAPACITOR": {"lowest": 75_000_000.0, "second_lowest": 76_000_000.0, "count": 6},
            "SOUL_OF_THE_OMEGA": {"lowest": 190_000_000.0, "second_lowest": 195_000_000.0, "count": 3},
            "EVER_REGENERATING_HEART": {"lowest": 45_000_000.0, "second_lowest": 47_000_000.0, "count": 3},
            "NATURE_SPIRIT": {"lowest": 60_000_000.0, "second_lowest": 62_000_000.0, "count": 3},
            "POINTY_EYE": {"lowest": 55_000_000.0, "second_lowest": 58_000_000.0, "count": 3},
            "PLASMA_NUCLEUS": {"lowest": 220_000_000.0, "second_lowest": 225_000_000.0, "count": 2},
            "SLAYENT_RING": {"lowest": 28_000_000.0, "second_lowest": 29_000_000.0, "count": 4},
            "BOWL_OF_FRESH_AIR": {"lowest": 35_000_000.0, "second_lowest": 36_000_000.0, "count": 4},
            "DARK_CLAYMORE": {"lowest": 180_000_000.0, "second_lowest": 185_000_000.0, "count": 4},
            "GIANTS_SWORD": {"lowest": 140_000_000.0, "second_lowest": 142_000_000.0, "count": 5},
        },
    )


def _make_ready_detail(mode: str = "normal") -> dict:
    return {
        "meta": {
            "ign": "EndgameTester",
            "uuid": "0" * 32,
            "profile_id": "1" * 32,
            "profile_name": "Banana",
            "mode": mode,
        },
        "leveling": {
            "skills": {
                "combat": {"level": 48, "xp": 55_000_000.0},
            }
        },
        "accessories": {"mp": 950},
        "combat": {
            "mp": 950,
            "catacombs_level": 38,
            "catacombs_xp": 42_000_000.0,
            "floor_completions": {"7": 120, "6": 80, "5": 50},
            "master_catacombs": {"floor_completions": {"5": 40, "6": 25, "7": 10}},
            "dungeons": {
                "rng_meter": {
                    "catacombs": {
                        "7": {"selected_drop": "NECRON_HANDLE", "stored_xp": 90_000.0},
                    },
                    "master_catacombs": {
                        "7": {"selected_drop": "DARK_CLAYMORE", "stored_xp": 30_000.0},
                    },
                }
            },
            "slayers": {
                "zombie": {"level": 8, "xp": 450_000, "kills_by_tier": {"tier_4": 200, "tier_5": 150}},
                "spider": {"level": 7, "xp": 150_000, "kills_by_tier": {"tier_4": 120}},
                "wolf": {"level": 8, "xp": 420_000, "kills_by_tier": {"tier_4": 180, "tier_5": 25}},
                "enderman": {"level": 7, "xp": 180_000, "kills_by_tier": {"tier_4": 120}},
                "blaze": {"level": 6, "xp": 45_000, "kills_by_tier": {"tier_4": 30}},
                "vampire": {"level": 5, "xp": 2_800, "kills_by_tier": {"tier_5": 10}},
            },
        },
        "crimson": {
            "faction": "MAGES",
            "mage_rep": 8_500,
            "barbarian_rep": 1_200,
            "kuudra_tiers": {"none": 25, "hot": 20, "burning": 15, "fiery": 8},
            "trophy_fish_total": 350,
            "trophy_fish_unique": 14,
            "dojo_score": 6_150,
            "dojo_tests": {
                "mob_kb": {"points": 1_050, "time": 60},
                "wall_jump": {"points": 950, "time": 55},
                "archer": {"points": 1_100, "time": 60},
                "sword_swap": {"points": 820, "time": 50},
                "snake": {"points": 730, "time": 45},
                "fireball": {"points": 900, "time": 55},
                "lock_head": {"points": 600, "time": 40},
            },
            "matriarch": {
                "pearls_collected": 42,
                "last_attempt": 1766330000000,
                "recent_attempts": [1766330000000],
            },
            "quests": {"quest_data": {"rescue": "available"}},
        },
        "misc": {
            "abiphone_contacts": 4,
            "abiphone_active_contacts": ["Elle", "Dean", "Aranya", "alchemist"],
        },
        "pets": {
            "list": [
                {"type": "BABY_YETI", "tier": "LEGENDARY", "exp": 25_500_000.0, "level": 100, "active": False},
                {"type": "GOLDEN_DRAGON", "tier": "LEGENDARY", "exp": 210_000_000.0, "level": 200, "active": True},
            ]
        },
        "gear": {
            "armor": [
                {"id": "NECRON_HELMET", "name": "Necron's Helmet", "stars": 5, "hpb": 10, "recomb": 1, "reforge": "ancient", "enchants": {"growth": 6, "protection": 6, "rejuvenate": 5}},
                {"id": "NECRON_CHESTPLATE", "name": "Necron's Chestplate", "stars": 5, "hpb": 10, "recomb": 1, "reforge": "ancient", "enchants": {"growth": 6, "protection": 6, "rejuvenate": 5}},
                {"id": "NECRON_LEGGINGS", "name": "Necron's Leggings", "stars": 5, "hpb": 10, "recomb": 1, "reforge": "ancient", "enchants": {"growth": 6, "protection": 6, "rejuvenate": 5}},
                {"id": "NECRON_BOOTS", "name": "Necron's Boots", "stars": 5, "hpb": 10, "recomb": 1, "reforge": "ancient", "enchants": {"growth": 6, "protection": 6, "rejuvenate": 5}},
            ],
            "inventory": [
                {"id": "HYPERION", "name": "Hyperion", "stars": 5, "hpb": 15, "recomb": 1, "reforge": "heroic", "enchants": {"sharpness": 6, "critical": 6, "smite": 7, "ultimate_wither_shield": 1, "syphon": 4, "giant_killer": 6}},
                {"id": "TERMINATOR", "name": "Terminator", "stars": 5, "hpb": 15, "recomb": 1, "reforge": "precise", "enchants": {"power": 7, "overload": 5, "ultimate_duplex": 5}},
            ],
            "equipment": [],
            "wardrobe": [],
            "equipment_wardrobe": [],
            "ender_chest": [],
            "personal_vault": [],
            "backpacks": {},
        },
    }


def _make_undergeared_detail(mode: str = "normal") -> dict:
    return {
        "meta": {
            "ign": "NewbieTester",
            "uuid": "2" * 32,
            "profile_id": "3" * 32,
            "profile_name": "Lime",
            "mode": mode,
        },
        "leveling": {"skills": {"combat": {"level": 18, "xp": 200_000.0}}},
        "accessories": {"mp": 120},
        "combat": {
            "mp": 120,
            "catacombs_level": 12,
            "catacombs_xp": 15_000.0,
            "floor_completions": {"1": 5},
            "master_catacombs": {"floor_completions": {}},
            "dungeons": {"rng_meter": {}},
            "slayers": {
                "zombie": {"level": 4, "xp": 1_200, "kills_by_tier": {"tier_3": 5}},
                "spider": {"level": 3, "xp": 300, "kills_by_tier": {"tier_2": 4}},
                "wolf": {"level": 5, "xp": 6_000, "kills_by_tier": {"tier_3": 10}},
                "enderman": {"level": 2, "xp": 40, "kills_by_tier": {"tier_1": 5}},
                "blaze": {"level": 0, "xp": 0, "kills_by_tier": {}},
                "vampire": {"level": 0, "xp": 0, "kills_by_tier": {}},
            },
        },
        "crimson": {
            "faction": "None",
            "mage_rep": 0,
            "barbarian_rep": 0,
            "kuudra_tiers": {},
            "dojo_score": 0,
            "dojo_tests": {},
            "matriarch": {"pearls_collected": 0, "last_attempt": 0, "recent_attempts": []},
            "quests": {},
        },
        "misc": {"abiphone_contacts": 0, "abiphone_active_contacts": []},
        "pets": {"list": [{"type": "BEE", "tier": "COMMON", "exp": 500.0, "level": 10, "active": True}]},
        "gear": {
            "armor": [
                {"id": "STRONG_DRAGON_HELMET", "name": "Strong Dragon Helmet", "stars": 0, "hpb": 0, "reforge": "", "enchants": {}},
            ],
            "inventory": [
                {"id": "ASPECT_OF_THE_DRAGONS", "name": "Aspect of the Dragons", "stars": 0, "hpb": 0, "reforge": "", "enchants": {"sharpness": 5}},
            ],
            "equipment": [],
            "wardrobe": [],
            "equipment_wardrobe": [],
        },
    }


def _populate_modpack_fixtures(inst: Path) -> None:
    # rngscore.json (NEU)
    _write_json(
        inst / "skyhanni" / "neurepo" / "constants" / "rngscore.json",
        {
            "catacombs": {
                "F7": {
                    "NECRON_HANDLE": 274119,
                    "SHADOW_WARP_SCROLL": 205590,
                    "IMPLOSION_SCROLL": 205590,
                    "WITHER_SHIELD_SCROLL": 205590,
                    "RECOMBOBULATOR_3000": 10279,
                },
                "M7": {
                    "DARK_CLAYMORE": 216888,
                    "NECRON_HANDLE": 270000,
                    "RECOMBOBULATOR_3000": 8336,
                },
            },
            "slayer": {
                "Sven Packmaster": {
                    "OVERFLUX_CAPACITOR": 500000,
                    "HAMSTER_WHEEL": 10000,
                    "GOLDEN_TOOTH": 5000,
                    "CRITICAL;6": 200000,
                    "SOUL_OF_THE_OMEGA": 1666666,
                    "EVER_REGENERATING_HEART": 333333,
                    "NATURE_SPIRIT": 666666,
                    "POINTY_EYE": 666666,
                    "PLASMA_NUCLEUS": 2500000,
                    "SLAYENT_RING": 333333,
                    "BOWL_OF_FRESH_AIR": 500000,
                },
                "Voidgloom Seraph": {
                    "JUDGEMENT_CORE": 885000,
                    "SUMMONING_EYE": 50000,
                },
            },
        },
    )
    # Deliberately omit SVEN tier 5 in Slayer.json (just like real shrepo!) to verify 0.28 override
    _write_json(
        inst / "skyhanni" / "shrepo" / "constants" / "Slayer.json",
        {
            "spawn_costs": {
                "REVENANT": {"1": 2000, "2": 7500, "3": 20000, "4": 50000, "5": 100000},
                "TARANTULA": {"1": 2000, "2": 7500, "3": 20000, "4": 50000, "5": 100000},
                "SVEN": {"1": 2000, "2": 7500, "3": 20000, "4": 50000},
                "VOID": {"1": 2000, "2": 7500, "3": 20000, "4": 50000},
                "INFERNO": {"1": 10000, "2": 25000, "3": 60000, "4": 150000},
                "VAMPIRE": {"1": 2000, "2": 4000, "3": 5000, "4": 7000, "5": 10000},
            },
            "xp_gains": {
                "REVENANT": {"1": 5, "2": 25, "3": 100, "4": 500, "5": 1500},
                "TARANTULA": {"1": 5, "2": 25, "3": 100, "4": 500, "5": 1500},
                "SVEN": {"1": 5, "2": 25, "3": 100, "4": 500},
                "VOID": {"1": 5, "2": 25, "3": 100, "4": 500},
                "INFERNO": {"1": 5, "2": 25, "3": 100, "4": 500},
                "VAMPIRE": {"1": 10, "2": 25, "3": 60, "4": 120, "5": 160},
            },
            "aatrox_slayer_xp_buff_multiplier": 1.25,
        },
    )
    _write_json(
        inst / "skyhanni" / "shrepo" / "constants" / "SlayerProfitTrackerItems.json",
        {
            "slayers": {
                "Sven Packmaster": [
                    "SOUL_OF_THE_OMEGA",
                    "EVER_REGENERATING_HEART",
                    "NATURE_SPIRIT",
                    "POINTY_EYE",
                    "PLASMA_NUCLEUS",
                    "SLAYENT_RING",
                    "BOWL_OF_FRESH_AIR",
                    "OVERFLUX_CAPACITOR",
                ]
            }
        },
    )
    # 87 Abiphone contacts matching real catalog size
    abi = {
        "Elle": {"id": "ELLE_NPC", "requirement": ["§6- Part of Mage Faction Quest"], "island": "crimson_isle"},
        "Dean": {"id": "DEAN_NPC", "requirement": ["§6- Part of Mage Faction Quest"], "island": "crimson_isle"},
        "Aranya": {"id": "ARANYA_NPC", "requirement": ["§7- No Requirement"], "island": "crimson_isle"},
        "Alchemist": {"id": "ALCHEMIST_NPC", "requirement": ["§6- 64x Mutant Nether Wart."], "island": "hub"},
        "Crag": {"id": "CRAG_NPC", "requirement": ["§6- 1x Bezal Shard."], "island": "crimson_isle"},
        "Queen Nyx": {"id": "QUEEN_NYX_NPC", "requirement": ["§6- 1,000 Mage Rep"], "island": "crimson_isle"},
    }
    for idx in range(len(abi), 87):
        abi[f"Contact_{idx}"] = {
            "id": f"CONTACT_{idx}_NPC",
            "requirement": ["§7- No Requirement"],
            "island": "hub",
        }
    _write_json(inst / "skyhanni" / "neurepo" / "constants" / "abiphone.json", abi)
    _write_json(
        inst / "skyhanni" / "shrepo" / "constants" / "CrimsonIsleReputation.json",
        {
            "DOJO": {"Mastery": {}, "Tenacity": {}, "Stamina": {}, "Swiftness": {}, "Discipline": {}, "Control": {}, "Force": {}},
            "KUUDRA": {"Basic": {}, "Hot": {}, "Burning": {}, "Fiery": {}, "Infernal": {}},
        },
    )


class TestReadinessGate(unittest.TestCase):
    def test_ready_borderline_and_undergeared_with_explicit_gaps(self):
        ready = _make_ready_detail()
        res_ready = sb_combat.evaluate_readiness(ready, "dungeon", "F7")
        self.assertEqual(res_ready["status"], "READY")
        self.assertTrue(res_ready["advisory_only"])
        self.assertTrue(res_ready["requirements_met"])
        self.assertEqual(res_ready["gaps"], [])

        # Borderline: requirements met, but low MP & missing stars/HPB
        borderline = _make_ready_detail()
        borderline["combat"]["mp"] = 380
        borderline["accessories"]["mp"] = 380
        borderline["gear"]["armor"][0]["stars"] = 2
        res_border = sb_combat.evaluate_readiness(borderline, "dungeon", "F7")
        self.assertEqual(res_border["status"], "BORDERLINE")
        self.assertTrue(res_border["requirements_met"])
        self.assertIn("mp", res_border["gap_codes"])
        self.assertIn("stars", res_border["gap_codes"])

        # Undergeared: fails official Cata/Combat/Slayer/MP/Pet/Enchants
        under = _make_undergeared_detail()
        res_under_d = sb_combat.evaluate_readiness(under, "dungeon", "F7")
        self.assertEqual(res_under_d["status"], "UNDERGEARED")
        self.assertFalse(res_under_d["requirements_met"])
        self.assertTrue(any("Catacombs" in g for g in res_under_d["gaps"]))
        self.assertIn("pet", res_under_d["gap_codes"])
        self.assertIn("mp", res_under_d["gap_codes"])

        # Sven T5 0.28 official reqs: Wolf 7, Combat 25, Sven T4 clear
        res_under_sven = sb_combat.evaluate_readiness(under, "slayer", "wolf_t5", ironman=True)
        self.assertEqual(res_under_sven["status"], "UNDERGEARED")
        self.assertFalse(res_under_sven["requirements_met"])
        self.assertIn("wolf_slayer", res_under_sven["gap_codes"])
        self.assertIn("combat_level", res_under_sven["gap_codes"])
        self.assertIn("sven_t4_clear", res_under_sven["gap_codes"])
        self.assertTrue(res_under_sven["ironman_notes"])

        # Kuudra Fiery rep & Combat reqs + Basic Kuudra Elle quest req
        res_under_kuudra = sb_combat.evaluate_readiness(under, "kuudra", "fiery")
        self.assertEqual(res_under_kuudra["status"], "UNDERGEARED")
        self.assertIn("reputation", res_under_kuudra["gap_codes"])
        self.assertIn("combat_level", res_under_kuudra["gap_codes"])

        res_basic_kuudra = sb_combat.evaluate_readiness(under, "kuudra", "basic")
        self.assertEqual(res_basic_kuudra["status"], "UNDERGEARED")
        self.assertIn("elle_quest", res_basic_kuudra["gap_codes"])


class TestSvenT5AndSlayerPlan(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.inst = Path(self._tmp.name) / "mc_instance"
        _populate_modpack_fixtures(self.inst)

    def tearDown(self):
        self._tmp.cleanup()

    def test_sven_t5_028_overrides_shrepo_t4_cap_and_flags_disabled_chase_redemption(self):
        detail = _make_ready_detail()
        prices = _make_prices()
        res = sb_combat.compute_slayer_plan(
            detail,
            prices,
            boss="wolf",
            instance_dir=self.inst,
        )
        t5 = res["sven_t5_028"]
        self.assertEqual(t5["wolf_slayer_req"], 7)
        self.assertEqual(t5["combat_level_req"], 25)
        self.assertTrue(t5["sven_t4_clear_req"])
        self.assertEqual(t5["spawn_cost"], 100_000)
        self.assertEqual(t5["combat_xp_to_spawn"], 20_000)
        self.assertEqual(t5["slayer_xp"], 1_500)
        self.assertEqual(t5["boss_hp"], 60_000_000)
        self.assertEqual(t5["true_damage"], 400)
        self.assertEqual(t5["alpha_chiefs"], 4)
        self.assertIn("Restless Cave", t5["location"])
        self.assertTrue(t5["redemption_disabled_028"])

        by_id = {r["item_id"]: r for r in res["rows"]}
        for chase_id in (
            "SOUL_OF_THE_OMEGA",
            "EVER_REGENERATING_HEART",
            "NATURE_SPIRIT",
            "POINTY_EYE",
            "PLASMA_NUCLEUS",
            "SLAYENT_RING",
            "BOWL_OF_FRESH_AIR",
        ):
            self.assertIn(chase_id, by_id)
            self.assertTrue(by_id[chase_id]["redemption_disabled_028"])

        txt = sb_combat.format_slayer_plan(res)
        self.assertIn("Restless Cave", txt)
        self.assertIn("disabled on 0.28 release", txt)

    def test_slayer_plan_merges_sbapi_skyhanni_and_aatrox_and_never_blocks_ev(self):
        under = _make_undergeared_detail()
        uuid = under["meta"]["uuid"]
        pname = under["meta"]["profile_name"]
        _write_json(
            self.inst / "config" / "skyblockapi" / "slayer.json",
            {
                "@skyblockapi:data": {
                    uuid: {
                        pname: {
                            "slayers": {
                                "SVEN_PACKMASTER": {"xp": 6_000, "meterXp": 120_000},
                            }
                        }
                    }
                }
            },
        )
        _write_json(
            self.inst / "config" / "skyhanni" / "config.json",
            {
                "storage": {
                    "players": {
                        uuid: {
                            "profiles": {
                                pname: {
                                    "slayerRngMeter": {
                                        "Sven Packmaster": {
                                            "currentMeter": 95_000,
                                            "goalNeeded": 500_000,
                                            "itemGoal": "Overflux Capacitor",
                                        }
                                    },
                                    "slayerProfitData": {
                                        "Sven Packmaster Tier 4": {
                                            "slayerCompletedCount": 20,
                                            "slayerSpawnCost": 1_000_000,
                                        }
                                    },
                                }
                            }
                        }
                    }
                }
            },
        )
        mayor = {
            "mayor": {
                "name": "Aatrox",
                "perks": [
                    {"name": "Slayer XP Buff", "description": "Earn 25% more Slayer XP."},
                    {"name": "Slashed Pricing", "description": "Slayer quests cost half price."},
                    {"name": "Pathfinder", "description": "Gain 20% more rare drops."},
                ],
            }
        }
        res = sb_combat.compute_slayer_plan(
            under,
            _make_prices(),
            boss="wolf",
            mayor_info=mayor,
            instance_dir=self.inst,
        )
        # Advisory gate is UNDERGEARED, yet EV table MUST still be present and populated!
        self.assertEqual(res["readiness"]["status"], "UNDERGEARED")
        self.assertTrue(len(res["rows"]) >= 7)
        self.assertEqual(res["stored_xp"], 120_000)
        self.assertEqual(res["meter_source"], "skyblockapi")
        self.assertEqual(res["skyhanni_meter"]["item_goal"], "Overflux Capacitor")
        self.assertTrue(res["aatrox"]["active"])
        self.assertAlmostEqual(res["aatrox"]["xp_multiplier"], 1.25)
        self.assertAlmostEqual(res["aatrox"]["cost_multiplier"], 0.5)
        # T5 effective XP = 1500 * 1.25 = 1875, effective spawn cost = 50000
        self.assertEqual(res["effective_slayer_xp"], 1875)
        self.assertEqual(res["effective_spawn_cost"], 50_000)

        # Ironman skips coin EV values cleanly
        res_im = sb_combat.compute_slayer_plan(
            under,
            None,
            boss="wolf",
            ironman=True,
            instance_dir=self.inst,
        )
        self.assertTrue(res_im["ironman"])
        self.assertTrue(all(r["sell_value"] is None for r in res_im["rows"]))

    def test_skyblockapi_election_aatrox_pre028_rngscore_and_punctuation_target(self):
        # 1. SkyBlockAPI election.json uses id="AATROX" and underscore perk strings
        detail = _make_ready_detail()
        _write_json(
            self.inst / "config" / "skyblockapi" / "election.json",
            {
                "@skyblockapi:data": {
                    "mayor": {"id": "AATROX", "perks": ["SLAYER_XP_BUFF", "SLASHED_PRICING", "PATHFINDER"]},
                    "minister": {"id": "", "perks": []},
                    "next_mayor_time": 1766400000000,
                }
            },
        )
        # 2. Pre-0.28 rngscore.json only has legacy Sven drops
        _write_json(
            self.inst / "skyhanni" / "neurepo" / "constants" / "rngscore.json",
            {
                "catacombs": {"F7": {"NECRON_HANDLE": 274119}},
                "slayer": {
                    "Sven Packmaster": {
                        "OVERFLUX_CAPACITOR": 500000,
                        "HAMSTER_WHEEL": 10000,
                    }
                },
            },
        )
        res = sb_combat.compute_slayer_plan(
            detail,
            _make_prices(),
            boss="wolf",
            target="???",
            mayor_info=None,
            instance_dir=self.inst,
        )
        self.assertTrue(res["aatrox"]["active"])
        self.assertAlmostEqual(res["aatrox"]["xp_multiplier"], 1.25)
        self.assertAlmostEqual(res["aatrox"]["cost_multiplier"], 0.5)
        self.assertEqual(res["effective_slayer_xp"], 1875)
        self.assertEqual(res["effective_spawn_cost"], 50_000)
        self.assertIsNone(res["target_row"])

        by_id = {r["item_id"]: r for r in res["rows"]}
        for chase_id in (
            "SOUL_OF_THE_OMEGA",
            "EVER_REGENERATING_HEART",
            "NATURE_SPIRIT",
            "POINTY_EYE",
            "PLASMA_NUCLEUS",
            "SLAYENT_RING",
            "BOWL_OF_FRESH_AIR",
        ):
            self.assertIn(chase_id, by_id)
            self.assertTrue(by_id[chase_id]["redemption_disabled_028"])


class TestDungeonPlan(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.inst = Path(self._tmp.name) / "mc_instance"
        _populate_modpack_fixtures(self.inst)

    def tearDown(self):
        self._tmp.cleanup()

    def test_dungeon_plan_api_meter_fallback_best_ev_and_overrides(self):
        detail = _make_ready_detail()
        prices = _make_prices()

        # 1. With API rng_meter populated
        res_api = sb_combat.compute_dungeon_plan(
            detail,
            prices,
            floor="F7",
            instance_dir=self.inst,
        )
        self.assertEqual(res_api["floor"], "F7")
        self.assertEqual(res_api["meter_source"], "api")
        self.assertEqual(res_api["selected_drop"], "NECRON_HANDLE")
        self.assertEqual(res_api["stored_xp"], 90_000)
        self.assertEqual(res_api["readiness"]["status"], "READY")
        self.assertEqual(res_api["best_ev"]["item_id"], "NECRON_HANDLE")

        # 2. Missing rng_meter falls back to Best-EV, still works with UNDERGEARED readiness
        under = _make_undergeared_detail()
        res_fb = sb_combat.compute_dungeon_plan(
            under,
            prices,
            floor="F7",
            stored_xp=120_000,
            target="SHADOW_WARP_SCROLL",
            instance_dir=self.inst,
        )
        self.assertEqual(res_fb["readiness"]["status"], "UNDERGEARED")
        self.assertEqual(res_fb["meter_source"], "override")
        self.assertEqual(res_fb["stored_xp"], 120_000)
        self.assertEqual(res_fb["target_row"]["item_id"], "SHADOW_WARP_SCROLL")
        # 205590 - 120000 = 85590 -> ceil(85590/300) = 286 S+ runs
        self.assertEqual(res_fb["target_row"]["remaining_xp"], 85_590)
        self.assertEqual(res_fb["target_row"]["runs_s_plus"], math.ceil(85_590 / 300))
        self.assertEqual(res_fb["target_row"]["runs_s"], math.ceil(85_590 / 270))
        self.assertTrue(len(res_fb["rows"]) >= 4)

        # 3. Missing API rng_meter without override uses fallback_best_ev
        res_no_ov = sb_combat.compute_dungeon_plan(under, prices, floor="F7", instance_dir=self.inst)
        self.assertEqual(res_no_ov["meter_source"], "fallback_best_ev")
        self.assertEqual(res_no_ov["stored_xp"], 0)
        self.assertIsNotNone(res_no_ov["best_ev"])

        # 4. Ironman mode skips prices
        res_im = sb_combat.compute_dungeon_plan(detail, None, floor="F7", ironman=True, instance_dir=self.inst)
        self.assertTrue(res_im["ironman"])
        self.assertTrue(all(r["sell_value"] is None for r in res_im["rows"]))

        # 5. Skyblocker dungeon splits surfaced when present
        _write_json(
            self.inst / "config" / "skyblocker" / "dungeon_split_bests.json",
            {
                detail["meta"]["uuid"]: {
                    detail["meta"]["profile_id"]: {
                        "F7": {"blood_done": 185_000, "boss": 120_000},
                    }
                }
            },
        )
        res_splits = sb_combat.compute_dungeon_plan(detail, prices, floor="F7", instance_dir=self.inst)
        self.assertEqual(res_splits["skyblocker_splits"]["boss"], 120_000)

        # 6. Malformed/bool/NaN detail degrades cleanly
        malformed = {
            "combat": {"mp": True, "catacombs_level": -5},
            "leveling": {"skills": {"combat": {"level": float("nan")}}},
        }
        res_mal = sb_combat.compute_dungeon_plan(malformed, prices, floor="F7", instance_dir=self.inst)
        self.assertEqual(res_mal["readiness"]["status"], "UNDERGEARED")
        self.assertEqual(res_mal["readiness"]["checks"]["mp"], 0)
        self.assertEqual(res_mal["readiness"]["checks"]["catacombs_level"], 0)


class TestCrimsonInspect(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.inst = Path(self._tmp.name) / "mc_instance"
        _populate_modpack_fixtures(self.inst)

    def tearDown(self):
        self._tmp.cleanup()

    def test_crimson_normal_vs_ironman_dojo_kuudra_abiphone_and_quests(self):
        detail = _make_ready_detail("normal")
        uuid = detail["meta"]["uuid"]
        pname = detail["meta"]["profile_name"]
        _write_json(
            self.inst / "config" / "skyhanni" / "config.json",
            {
                "storage": {
                    "players": {
                        uuid: {
                            "profiles": {
                                pname: {
                                    "crimsonIsle": {
                                        "quests": ["Rescue Mission", "Fetch Magmag"],
                                        "miniBossesDoneToday": ["Bladesoul", "Mage Outlaw"],
                                        "kuudraTiersDone": ["Basic", "Hot"],
                                    }
                                }
                            }
                        }
                    }
                }
            },
        )
        prices = _make_prices()
        insp_norm = sb_combat.build_crimson_inspect(detail, prices, ironman=False, instance_dir=self.inst)
        self.assertNotIn("~1.2M/day easy profit", insp_norm["matriarch"]["reminder"])
        self.assertIn("/day", insp_norm["matriarch"]["reminder"])
        self.assertAlmostEqual(insp_norm["matriarch"]["daily_bz_profit"], 405_000.0 * (1 - 0.0125) * 3, delta=50000.0)
        insp_fallback = sb_combat.build_crimson_inspect(detail, None, ironman=False, instance_dir=self.inst)
        self.assertIn("~1.2M/day easy profit", insp_fallback["matriarch"]["reminder"])
        self.assertIsNone(insp_fallback["matriarch"]["daily_bz_profit"])
        self.assertEqual(insp_norm["dojo"]["total_score"], 6_150)
        self.assertEqual(insp_norm["dojo"]["points_to_black_belt"], 850)
        self.assertEqual(insp_norm["dojo"]["weakest_tests"][0]["key"], "lock_head")
        self.assertEqual(insp_norm["abiphone"]["total_catalog_contacts"], 87)
        self.assertEqual(insp_norm["abiphone"]["active_count"], 4)
        self.assertEqual(insp_norm["abiphone"]["missing_count"], 83)
        self.assertEqual(insp_norm["kuudra"]["tiers"][4]["rep_req"], 12_000)
        self.assertEqual(insp_norm["kuudra"]["tiers"][4]["combat_armor_req"], 42)
        self.assertEqual(insp_norm["kuudra"]["tiers"][4]["key_coins"], 3_000_000)
        self.assertIn("Bladesoul", insp_norm["daily_quests"]["minibosses_done_today"])
        self.assertIn("Rescue Mission", insp_norm["daily_quests"]["skyhanni_quests"])

        insp_im = sb_combat.build_crimson_inspect(detail, None, ironman=True, instance_dir=self.inst)
        self.assertIn("strict daily time-gate", insp_im["matriarch"]["reminder"])
        self.assertIsNone(insp_im["matriarch"]["daily_bz_profit"])

        txt = sb_combat.format_crimson_inspect(insp_im)
        self.assertIn("strict daily time-gate", txt)
        self.assertIn("850", txt)

    def test_crimson_early_profile_and_sb_inspect_cli(self):
        early = _make_undergeared_detail("ironman")
        early["misc"]["abiphone_contacts"] = 12
        insp = sb_combat.build_crimson_inspect(early, None, ironman=True, instance_dir=self.inst)
        self.assertTrue(insp["early_profile"])
        self.assertTrue(insp["unlock_checklist"])
        self.assertEqual(insp["abiphone"]["active_count"], 12)
        self.assertEqual(insp["abiphone"]["missing_count"], 75)

        with (
            mock.patch.object(sb_inspect, "load_detail", return_value=early),
            mock.patch.object(sb_inspect, "_load_config", return_value=({}, "Lime", early["meta"]["uuid"], self.inst)),
        ):
            buf_json = io.StringIO()
            with contextlib.redirect_stdout(buf_json):
                sb_inspect.main(["crimson", "--format", "json"])
            parsed = json.loads(buf_json.getvalue())
            self.assertEqual(parsed["section"], "crimson")
            self.assertIn("matriarch", parsed)
            self.assertIn("strict daily time-gate", parsed["matriarch"]["reminder"])

            buf_txt = io.StringIO()
            with contextlib.redirect_stdout(buf_txt):
                sb_inspect.main(["crimson", "--format", "text"])
            self.assertIn("Crimson Isle", buf_txt.getvalue())


class TestCombatOptCli(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.inst = Path(self._tmp.name) / "mc_instance"
        _populate_modpack_fixtures(self.inst)

    def tearDown(self):
        self._tmp.cleanup()

    def test_dungeon_and_slayer_plan_cli_formats_and_ironman_no_network(self):
        im_detail = _make_ready_detail("ironman")
        with (
            mock.patch.object(
                sb_opt,
                "_load_runtime_context",
                return_value=(im_detail, {"profile_name": "Banana"}, sb_prices.MarketPrices(), [], self.inst),
            ),
            mock.patch.object(
                sb_prices,
                "load_market_prices",
                side_effect=AssertionError("Must not load market prices in Ironman mode"),
            ),
        ):
            buf_d = io.StringIO()
            with contextlib.redirect_stdout(buf_d):
                rc_d = sb_opt.main(["--format", "json", "dungeon-plan", "--floor", "F7"])
            self.assertEqual(rc_d, 0)
            d_json = json.loads(buf_d.getvalue())
            self.assertEqual(d_json["command"], "dungeon-plan")
            self.assertTrue(d_json["ironman"])

            buf_s = io.StringIO()
            with contextlib.redirect_stdout(buf_s):
                rc_s = sb_opt.main(["slayer-plan", "--boss", "wolf", "--format", "md"])
            self.assertEqual(rc_s, 0)
            self.assertIn("# Skyblock Optimizer: `slayer-plan`", buf_s.getvalue())

        # detail is None fallback still exits 0 cleanly in Ironman mode
        with mock.patch.object(
            sb_opt,
            "_load_runtime_context",
            return_value=(None, {"profile_name": "Banana"}, sb_prices.MarketPrices(), [], self.inst),
        ):
            buf_none = io.StringIO()
            with contextlib.redirect_stdout(buf_none):
                rc_none = sb_opt.main(["slayer-plan", "--boss", "wolf", "--mode", "ironman", "--format", "json"])
            self.assertEqual(rc_none, 0)
            self.assertEqual(json.loads(buf_none.getvalue())["command"], "slayer-plan")

        # CLI validation errors return 2
        with mock.patch.object(
            sb_opt,
            "_load_runtime_context",
            return_value=(im_detail, {"profile_name": "Banana"}, sb_prices.MarketPrices(), [], self.inst),
        ):
            buf_err = io.StringIO()
            with contextlib.redirect_stderr(buf_err):
                self.assertEqual(sb_opt.main(["dungeon-plan", "--stored-xp", "-1"]), 2)
                self.assertEqual(sb_opt.main(["slayer-plan", "--boss", "unknown_boss"]), 2)

    def test_v050_final_fix_wave_slayer_t4_key_aatrox_best_ev_and_gross_label(self):
        # 1. sb_sync writes uppercase "T1".."T5" keys in kills_by_tier -> Sven T5 must pass prior-tier clear
        detail = _make_ready_detail("normal")
        detail["combat"]["slayers"]["wolf"]["kills_by_tier"] = {"T1": 5, "T2": 4, "T3": 3, "T4": 1}
        rdy = sb_combat.evaluate_readiness(detail, "slayer", "wolf_t5")
        self.assertNotIn("sven_t4_clear", rdy["gap_codes"])
        self.assertEqual(rdy["status"], "READY")

        # 2. Aatrox cost-modifier should NOT trigger on unrelated descriptions containing "cost"
        unrelated_mayor = {
            "mayor": {
                "name": "Aatrox",
                "perks": [{"name": "Pathfinder", "description": "Rare drops at no extra cost."}],
            }
        }
        aatrox_unrel = sb_combat._parse_aatrox_modifiers(unrelated_mayor, 1.25)
        self.assertEqual(aatrox_unrel["cost_multiplier"], 1.0)
        slayer_cost_mayor = {
            "mayor": {
                "name": "Aatrox",
                "perks": [{"name": "Slayer Discount", "description": "Slayer quest cost reduced by 50%."}],
            }
        }
        aatrox_disc = sb_combat._parse_aatrox_modifiers(slayer_cost_mayor, 1.25)
        self.assertEqual(aatrox_disc["cost_multiplier"], 0.5)

        # 3. Slayer best_ev prefers top redeemable row over disabled 0.28 T5 chase drops
        prices = _make_prices()
        splan = sb_combat.compute_slayer_plan(detail, prices, boss="wolf", instance_dir=self.inst)
        self.assertIsNotNone(splan["best_ev"])
        self.assertFalse(splan["best_ev"].get("redemption_disabled_028"))
        self.assertTrue(any(r.get("redemption_disabled_028") for r in splan["rows"]))

        # 4. Dungeon EV text labels gross drop EV explicitly (chest cost not subtracted)
        dplan = sb_combat.compute_dungeon_plan(detail, prices, floor="F7", instance_dir=self.inst)
        dtxt = sb_combat.format_dungeon_plan(dplan)
        self.assertIn("Gross EV/S+", dtxt)


if __name__ == "__main__":
    unittest.main(verbosity=2)
