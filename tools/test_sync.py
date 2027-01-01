#!/usr/bin/env python3
"""Unit tests for nbt_parser.py, sb_sync.py (Official Hypixel API v2), and sb_inspect.py."""

import base64
import contextlib
import datetime
import gzip
import io
import json
import os
import struct
import subprocess
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

TOOLS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS_DIR))

import nbt_parser  # noqa: E402
import sb_inspect  # noqa: E402
import sb_prices  # noqa: E402
import sb_sync  # noqa: E402


# Minimal NBT binary encoder for realistic fixture creation
def _nbt_str(s: str) -> bytes:
    b = s.encode("utf-8")
    return struct.pack(">H", len(b)) + b


def _nbt_tag(tag_type: int, name: str, payload: bytes) -> bytes:
    return struct.pack(">b", tag_type) + _nbt_str(name) + payload


def _nbt_compound(fields: list[bytes]) -> bytes:
    return b"".join(fields) + b"\x00"


def _nbt_list(elem_type: int, items: list[bytes]) -> bytes:
    return struct.pack(">bi", elem_type, len(items)) + b"".join(items)


def make_item_nbt_compound(
    name: str,
    item_id: str,
    count: int = 1,
    reforge: str = "",
    stars: int = 0,
    hpb: int = 0,
    recomb: int = 0,
    enchants: dict | None = None,
    lore: list[str] | None = None,
    gems: dict | None = None,
    donated_museum: bool = False,
    pet_info: str | None = None,
    drill_parts: dict[str, str] | None = None,
    ability_scroll: list[str] | None = None,
    ethermerge: int = 0,
    talisman_enrichment: str = "",
    attributes: dict[str, int] | None = None,
) -> bytes:
    extra_fields = [_nbt_tag(8, "id", _nbt_str(item_id))]
    if reforge:
        extra_fields.append(_nbt_tag(8, "modifier", _nbt_str(reforge)))
    if stars:
        extra_fields.append(_nbt_tag(3, "upgrade_level", struct.pack(">i", stars)))
    if hpb:
        extra_fields.append(_nbt_tag(3, "hot_potato_count", struct.pack(">i", hpb)))
    if recomb:
        extra_fields.append(_nbt_tag(3, "rarity_upgrades", struct.pack(">i", recomb)))
    if donated_museum:
        extra_fields.append(_nbt_tag(1, "donated_museum", struct.pack(">b", 1)))
    if pet_info is not None:
        extra_fields.append(_nbt_tag(8, "petInfo", _nbt_str(pet_info)))
    if drill_parts:
        for dk, dv in drill_parts.items():
            extra_fields.append(_nbt_tag(8, dk, _nbt_str(dv)))
    if ability_scroll:
        extra_fields.append(_nbt_tag(9, "ability_scroll", _nbt_list(8, [_nbt_str(s) for s in ability_scroll])))
    if ethermerge:
        extra_fields.append(_nbt_tag(1, "ethermerge", struct.pack(">b", ethermerge)))
    if talisman_enrichment:
        extra_fields.append(_nbt_tag(8, "talisman_enrichment", _nbt_str(talisman_enrichment)))
    if attributes:
        a_fields = [_nbt_tag(3, k, struct.pack(">i", v)) for k, v in attributes.items()]
        extra_fields.append(_nbt_tag(10, "attributes", _nbt_compound(a_fields)))
    if enchants:
        e_fields = [_nbt_tag(3, k, struct.pack(">i", v)) for k, v in enchants.items()]
        extra_fields.append(_nbt_tag(10, "enchantments", _nbt_compound(e_fields)))
    if gems:
        g_fields = [_nbt_tag(8, k, _nbt_str(v)) for k, v in gems.items()]
        extra_fields.append(_nbt_tag(10, "gems", _nbt_compound(g_fields)))

    disp_fields = [_nbt_tag(8, "Name", _nbt_str(name))]
    if lore:
        disp_fields.append(_nbt_tag(9, "Lore", _nbt_list(8, [_nbt_str(l) for l in lore])))

    tag_comp = _nbt_compound([
        _nbt_tag(10, "display", _nbt_compound(disp_fields)),
        _nbt_tag(10, "ExtraAttributes", _nbt_compound(extra_fields)),
    ])
    return _nbt_compound([
        _nbt_tag(1, "Count", struct.pack(">b", count)),
        _nbt_tag(10, "tag", tag_comp),
    ])


def encode_inv_b64(item_compounds: list[bytes]) -> str:
    root = _nbt_tag(10, "", _nbt_compound([_nbt_tag(9, "i", _nbt_list(10, item_compounds))]))
    gz = gzip.compress(root)
    return base64.b64encode(gz).decode("ascii")


class TestSkyBlockOfficialSync(unittest.TestCase):
    def test_nbt_parser_decodes_full_item_metadata(self):
        b64 = encode_inv_b64([
            _nbt_compound([]),  # empty slot 0
            make_item_nbt_compound(
                "§6Sharp Aspect of the Dragons",
                "ASPECT_OF_THE_DRAGON",
                reforge="sharp",
                stars=5,
                hpb=10,
                recomb=1,
                enchants={"sharpness": 6, "critical": 6},
                gems={"JASPER_0": "FINE"},
                lore=["§7Damage: §c+225", "§8* Co-op Soulbound *"],
                donated_museum=True,
            ),
        ])
        items = nbt_parser.decode_inventory_b64(b64)
        self.assertEqual(len(items), 1)
        it = items[0]
        self.assertEqual(it["slot"], 1)
        self.assertEqual(it["name"], "Sharp Aspect of the Dragons")
        self.assertEqual(it["id"], "ASPECT_OF_THE_DRAGON")
        self.assertEqual(it["stars"], 5)
        self.assertEqual(it["hpb"], 10)
        self.assertEqual(it["recomb"], 1)
        self.assertEqual(it["enchants"], {"sharpness": 6, "critical": 6})
        self.assertEqual(it["gems"], {"JASPER_0": "FINE"})
        self.assertTrue(it["soulbound"])

    def test_build_detail_render_state_and_inspect_all_sections(self):
        uuid = "00000000000040008000000000000001"
        armor_b64 = encode_inv_b64([
            make_item_nbt_compound("§6Fierce Strong Dragon Boots", "STRONG_DRAGON_BOOTS", reforge="fierce", hpb=10),
            make_item_nbt_compound("§6Fierce Strong Dragon Helmet", "STRONG_DRAGON_HELMET", reforge="fierce"),
        ])
        inv_b64 = encode_inv_b64([
            make_item_nbt_compound("§6Spicy Aspect of the Dragons", "ASPECT_OF_THE_DRAGON", reforge="spicy", stars=3, enchants={"sharpness": 5}),
            make_item_nbt_compound("§5Pickonimbus 2000", "PICKONIMBUS"),
        ])
        acc_b64 = encode_inv_b64([
            make_item_nbt_compound("§5Cheetah Talisman", "CHEETAH_TALISMAN", lore=["§8* Soulbound *"]),
            make_item_nbt_compound("§9Night Crystal", "NIGHT_CRYSTAL", recomb=1),
        ])
        bp_b64 = encode_inv_b64([
            make_item_nbt_compound("§9Enchanted Redstone Block", "ENCHANTED_REDSTONE_BLOCK", count=32),
        ])
        museum_item_b64 = encode_inv_b64([
            make_item_nbt_compound("§5Treecapitator", "TREECAPITATOR_AXE", donated_museum=True),
        ])

        now = datetime.datetime(2026, 12, 14, 20, 0)
        last_save_ms = int((now - datetime.timedelta(minutes=2)).timestamp() * 1000)

        profile_obj = {
            "profile_id": "11111111111141118111111111111111",
            "cute_name": "Banana",
            "banking": {"balance": 14_800_000.0},
            "members": {
                uuid: {
                    "profile": {"last_save": last_save_ms, "bank_account": 200_000.0, "cookie_buff_active": False},
                    "currencies": {"coin_purse": 57_031.5, "motes": 4200},
                    "leveling": {"experience": 3510},
                    "player_data": {
                        "experience": {"SKILL_MINING": 500_000, "SKILL_COMBAT": 300_000, "SKILL_HUNTING": 8_250},
                        "crafted_generators": ["REDSTONE_1", "REDSTONE_2", "REDSTONE_10", "SNOW_1", "SNOW_2"],
                    },
                    "accessory_bag_storage": {
                        "highest_magical_power": 215,
                        "selected_power": "silky",
                        "unlocked_powers": ["silky", "sighted"],
                        "tuning": {"slot_0": {"strength": 10, "critical_damage": 10}},
                    },
                    "dungeons": {
                        "dungeon_types": {"catacombs": {"experience": 500, "tier_completions": {"0": 1, "1": 2}}},
                        "player_classes": {"berserk": {"experience": 300}},
                    },
                    "slayer": {
                        "slayer_bosses": {"zombie": {"xp": 250}, "wolf": {"xp": 15}},
                    },
                    "skill_tree": {
                        "experience": {"mining": 45_000, "foraging": 15_000},
                        "nodes": {
                            "mining": {"mining_speed": 25, "mining_fortune": 15, "mining_speed_boost": 1},
                            "foraging": {"sweep_boost": 10},
                        },
                        "selected_ability": {"mining": "mining_speed_boost", "foraging": "maniac_chop"},
                    },
                    "mining_core": {
                        "powder_mithril": 315_000,
                        "powder_spent_mithril": 148_000,
                        "powder_gemstone": 7_000,
                        "powder_spent_gemstone": 3_000,
                        "greater_mines_last_access": last_save_ms,
                    },
                    "foraging_core": {"forests_whispers": 2_500, "forests_whispers_spent": 1_000},
                    "inventory": {
                        "inv_armor": {"data": armor_b64},
                        "inv_contents": {"data": inv_b64},
                        "bag_contents": {"talisman_bag": {"data": acc_b64}},
                        "backpack_contents": {"0": {"data": bp_b64}},
                        "personal_vault_contents": {"data": encode_inv_b64([])},
                        "sacks_counts": {"MITHRIL_ORE": 1200},
                    },
                    "pets_data": {"pets": [{"type": "SILVERFISH", "tier": "LEGENDARY", "exp": 2_300_000, "active": True, "heldItem": "PET_ITEM_MINING_SKILL_BOOST_RARE"}]},
                    "collection": {"REDSTONE": 10_000_000, "EMERALD": 1_500},
                    "fairy_soul": {"total_collected": 11},
                    "events": {"easter": {"chocolate_level": 2, "rabbits": {"r1": 1, "r2": 2}}},
                    "attributes": {"stacks": {"speed": 1}},
                    "shards": {"owned": ["A", "B"]},
                    "rift": {"gallery": {"secured_trophies": [{"type": "a"}]}, "enigma": {"found_souls": ["s1", "s2"]}, "lifetime_motes": 10000},
                    "nether_island_player_data": {"selected_faction": "MAGES", "mages_reputation": 120, "barbarians_reputation": 0, "kuudra_completed_tiers": {"none": 1}},
                    "trophy_fish": {"total_caught": 5, "blobfish_bronze": 2},
                }
            },
        }
        museum_resp = {
            "success": True,
            "members": {
                uuid: {
                    "value": 1_250_000,
                    "appraisal": True,
                    "items": {"TREECAPITATOR_AXE": {"borrowing": True, "items": {"data": museum_item_b64}}},
                    "special": [],
                }
            },
        }
        garden_resp = {
            "success": True,
            "garden": {
                "garden_experience": 1_500,
                "unlocked_plots_ids": ["beginning", "plot1"],
                "commission_data": {"total_completed": 12, "unique_npcs_served": 8},
                "resources_collected": {"WHEAT": 50000},
            },
        }
        skills_res = {
            "skills": {
                "MINING": {"levels": [{"level": 1, "totalExpRequired": 50}, {"level": 20, "totalExpRequired": 400_000}]},
                "COMBAT": {"levels": [{"level": 1, "totalExpRequired": 50}, {"level": 18, "totalExpRequired": 220_000}]},
                "HUNTING": {"levels": [{"level": 1, "totalExpRequired": 50}, {"level": 5, "totalExpRequired": 5_000}]},
            }
        }
        colls_res = {
            "collections": {
                "MINING": {
                    "items": {
                        "REDSTONE": {"name": "Redstone Dust", "maxTiers": 16, "tiers": [{"tier": 11, "amountRequired": 1_000_000}]},
                        "EMERALD": {"name": "Emerald", "maxTiers": 9, "tiers": [{"tier": 3, "amountRequired": 1_000}, {"tier": 5, "amountRequired": 5_000}]},
                    }
                }
            }
        }

        detail = sb_sync.build_profile_detail("TestPlayer", uuid, profile_obj, museum_resp, garden_resp, skills_res, colls_res, now_dt=now)
        self.assertEqual(detail["economy"]["total_bank"], 15_000_000.0)
        self.assertAlmostEqual(detail["economy"]["total_cash"], 15_057_031.5)
        self.assertEqual(detail["hotm"]["tier"], 4)
        self.assertEqual(detail["hotm"]["selected_ability"], "mining_speed_boost")
        self.assertEqual(detail["hotf"]["tier"], 3)
        self.assertEqual(detail["leveling"]["skills"]["hunting"]["level"], 5)
        self.assertEqual(detail["combat"]["slayers"]["zombie"]["level"], 3)
        self.assertEqual(detail["combat"]["slayers"]["wolf"]["level"], 1)
        self.assertEqual(detail["combat"]["catacombs_level"], 4)
        self.assertTrue(detail["museum"]["enabled"])
        self.assertEqual(detail["museum"]["items_count"], 1)
        self.assertEqual(detail["garden"]["level"], 6)
        self.assertEqual(detail["rift"]["timecharms"], 1)
        self.assertEqual(detail["crimson"]["faction"], "MAGES")
        self.assertEqual(detail["minions"]["unique_crafted"], 5)

        md = sb_sync.render_state_md(detail, deltas=["- [2026-12-14 20:01] Bought Tiger pet"], now_dt=now)
        self.assertIn("Total Cash 15.06M", md)
        self.assertIn("HOTM:** Tier 4", md)
        self.assertIn("HOTF:** Tier 3", md)
        self.assertIn("Whispers (avail/tot): Forest 2.5k/3.5k, Desert 0/0", md)
        self.assertIn("Museum:** ON (1 items, 1.25M val)", md)
        self.assertIn("Bought Tiger pet", md)
        self.assertNotIn("Networth", md)

        # Verify all 12 detail-based sb_inspect handlers work on the built detail
        for name, fn in sb_inspect.HANDLERS.items():
            if name in sb_inspect.LOCAL_HANDLERS:
                continue
            fn(detail, None)

    def test_missing_key_fails_fast_without_3rd_party_fallback(self):
        env = dict(os.environ)
        env.pop("HYPIXEL_API_KEY", None)
        with tempfile.TemporaryDirectory() as tmp:
            # Point sb_sync temporarily at empty env by running with a patched script snippet
            code = (
                f"import sys; sys.path.insert(0, r'{TOOLS_DIR}'); "
                f"from pathlib import Path; import sb_sync; "
                f"sb_sync.ENV_PATH = Path(r'{tmp}') / '.env'; "
                f"sys.argv = ['sb_sync.py']; sb_sync.main()"
            )
            proc = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True)
            self.assertEqual(proc.returncode, 2)
            self.assertIn("HYPIXEL_API_KEY", proc.stderr)

    def test_parse_forge_slots_and_hotm_tier(self):
        self.assertEqual(sb_sync.FORGE_SLOTS_BY_HOTM[0], 0)
        self.assertEqual(sb_sync.FORGE_SLOTS_BY_HOTM[1], 0)
        self.assertEqual(sb_sync.FORGE_SLOTS_BY_HOTM[4], 4)
        self.assertEqual(sb_sync.FORGE_SLOTS_BY_HOTM[7], 7)
        self.assertEqual(sb_sync.FORGE_SLOTS_BY_HOTM[10], 7)

        member = {
            "forge": {
                "forge_processes": {
                    "forge_1": {
                        "1": {"type": "FORGE", "id": "REFINED_DIAMOND", "startTime": 1700000000000, "slot": 1, "notified": False},
                        "2": {"type": "FORGE", "id": "MITHRIL_PLATE", "startTime": 1700000100000, "slot": 2, "notified": True},
                    }
                }
            }
        }
        parsed = sb_sync.parse_forge(member, hotm_tier=4)
        self.assertEqual(parsed["unlocked_slots"], 4)
        self.assertEqual(parsed["active_count"], 2)
        self.assertEqual(parsed["ready_count"], 1)
        self.assertEqual(len(parsed["slots"]), 2)
        self.assertEqual(
            parsed["slots"][0],
            {"slot": 1, "id": "REFINED_DIAMOND", "start_time_ms": 1700000000000, "notified": False},
        )
        self.assertEqual(
            parsed["slots"][1],
            {"slot": 2, "id": "MITHRIL_PLATE", "start_time_ms": 1700000100000, "notified": True},
        )

    def test_render_state_md_dailies_local_mods_and_gap_flags(self):
        uuid = "00000000000040008000000000000001"
        now = datetime.datetime(2026, 12, 18, 19, 45)
        acc_b64 = encode_inv_b64([
            make_item_nbt_compound("§5Cheetah Talisman", "CHEETAH_TALISMAN"),
        ])
        profile_obj = {
            "profile_id": "11111111111141118111111111111111",
            "cute_name": "Banana",
            "banking": {"balance": 10_000_000.0},
            "members": {
                uuid: {
                    "profile": {"last_save": int(now.timestamp() * 1000)},
                    "currencies": {"coin_purse": 1_000.0},
                    "leveling": {"experience": 3700},
                    "skill_tree": {"experience": {"mining": 45_000}},
                    "inventory": {"bag_contents": {"talisman_bag": {"data": acc_b64}}},
                    "forge": {
                        "forge_processes": {
                            "forge_1": {
                                "1": {"id": "REFINED_DIAMOND", "startTime": 1700000000000, "slot": 1, "notified": False},
                                "2": {"id": "MITHRIL_PLATE", "startTime": 1700000100000, "slot": 2, "notified": True},
                            }
                        }
                    },
                }
            },
        }
        detail = sb_sync.build_profile_detail("TestPlayer", uuid, profile_obj, None, None, {}, {}, now_dt=now)
        self.assertEqual(detail["forge"]["unlocked_slots"], 4)
        self.assertEqual(detail["forge"]["active_count"], 2)
        self.assertEqual(detail["forge"]["ready_count"], 1)

        daily_summary = {
            "utc_day": "2026-12-18",
            "reset_in_str": "4h 15m",
            "hotm_commissions": 5,
            "hotf_starlyn_daily": 2,
            "experiments_superpairs": 0,
            "rift_infusions": 1,
        }
        local_mods = {
            "kings_met": 5,
            "placed_minions": 5,
            "bazaar_orders": {"buy_count": 2, "sell_count": 1},
            "island_chests_total_items": 648,
            "effects": {"boosterCookieExpireTime": int((now.timestamp() + 3600 * 5) * 1000), "godPotionDuration": 0},
        }
        md = sb_sync.render_state_md(detail, now_dt=now, daily_summary=daily_summary, local_mods=local_mods)

        self.assertIn("| Forge: 2/4 active (1 ready)", md)
        self.assertIn(
            "- **Dailies (UTC 2026-12-18, reset in 4h 15m):** HOTM Comms 5/4 | HOTF Starlyn 2/3 | Experiments 0/1 | Rift Infusions 1 used",
            md,
        )
        self.assertIn("- **Local Mods:** Placed Minions 5 | Kings 5/7 | BZ Orders 2/1 | Island Chests 648 items |", md)
        self.assertNotIn("Keep doing 4 Daily Commissions", md)
        self.assertIn("Experimentation Table (0/1 today)", md)
        self.assertIn("King Talisman (5/7 Kings met)", md)
        self.assertIn("**Forge", md)

        # When KING_TALISMAN is present, experiments done, and all forge slots active & unready, flags disappear
        acc_with_king = encode_inv_b64([
            make_item_nbt_compound("§aKing Talisman", "KING_TALISMAN"),
        ])
        profile_obj["members"][uuid]["inventory"]["bag_contents"]["talisman_bag"]["data"] = acc_with_king
        profile_obj["members"][uuid]["forge"]["forge_processes"]["forge_1"] = {
            str(i): {"id": "TITANIUM_TESSERACT", "startTime": 1700000000000, "slot": i, "notified": False}
            for i in range(1, 5)
        }
        detail2 = sb_sync.build_profile_detail("TestPlayer", uuid, profile_obj, None, None, {}, {}, now_dt=now)
        md2 = sb_sync.render_state_md(
            detail2,
            now_dt=now,
            daily_summary={**daily_summary, "experiments_superpairs": 1},
            local_mods=local_mods,
        )
        self.assertNotIn("Experimentation Table", md2)
        self.assertNotIn("King Talisman", md2)
        self.assertNotIn("**Forge", md2)

    def test_local_only_cli_runs_without_api_key_and_preserves_state_md(self):
        env = dict(os.environ)
        env.pop("HYPIXEL_API_KEY", None)
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            mc_inst = tmp_path / "mc_inst"
            logs_dir = mc_inst / "logs"
            logs_dir.mkdir(parents=True, exist_ok=True)
            latest_log = logs_dir / "latest.log"
            now_utc = datetime.datetime.now(datetime.timezone.utc)
            local_now = now_utc.astimezone()
            ts_str = local_now.strftime("%H:%M:%S")
            latest_log.write_text(
                f"[{ts_str}] [Render thread/INFO]: [CHAT] TITANIUM MINER Commission Complete! Visit the King to claim your rewards!\n",
                encoding="utf-8",
            )

            cfg_path = tmp_path / "config.json"
            cfg_path.write_text(
                json.dumps({
                    "ign": "TestPlayer",
                    "uuid": "00000000000040008000000000000001",
                    "profile_name": "Banana",
                    "mc_instance_dir": str(mc_inst),
                }),
                encoding="utf-8",
            )
            state_path = tmp_path / "state.md"
            state_path.write_text("SENTINEL_STATE_DO_NOT_TOUCH\n", encoding="utf-8")
            db_path = tmp_path / "ledger.db"

            code = (
                f"import sys; sys.path.insert(0, r'{TOOLS_DIR}'); "
                f"from pathlib import Path; import sb_sync; "
                f"sb_sync.ENV_PATH = Path(r'{tmp}') / '.env'; "
                f"sb_sync.CONFIG_PATH = Path(r'{cfg_path}'); "
                f"sb_sync.STATE_PATH = Path(r'{state_path}'); "
                f"sb_sync.DB_PATH = Path(r'{db_path}'); "
                f"sys.argv = ['sb_sync.py', '--local-only']; sb_sync.main()"
            )
            proc = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            self.assertIn("HOTM Comms 1/4", proc.stdout)
            self.assertIn("Local Mods:", proc.stdout)
            self.assertEqual(state_path.read_text(encoding="utf-8"), "SENTINEL_STATE_DO_NOT_TOUCH\n")

    def test_full_main_sync_integrates_forge_ledger_snapshot_and_local_mods(self):
        import sb_ledger

        uuid = "00000000000040008000000000000001"
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            mc_inst = tmp_path / "mc_inst"
            logs_dir = mc_inst / "logs"
            logs_dir.mkdir(parents=True, exist_ok=True)
            local_now = datetime.datetime.now().astimezone()
            ts_str = local_now.strftime("%H:%M:%S")
            (logs_dir / "latest.log").write_text(
                f"[{ts_str}] [Render thread/INFO]: [CHAT] TITANIUM MINER Commission Complete! Visit the King to claim your rewards!\n"
                f"[{ts_str}] [Render thread/INFO]: [CHAT] You have met 4/7 Kings. A reward may follow.\n",
                encoding="utf-8",
            )

            cfg_path = tmp_path / "profile" / "config.json"
            cfg_path.parent.mkdir(parents=True, exist_ok=True)
            cfg_path.write_text(
                json.dumps({"ign": "TestPlayer", "uuid": uuid, "profile_name": "Banana", "mc_instance_dir": str(mc_inst)}),
                encoding="utf-8",
            )
            state_path = tmp_path / "profile" / "state.md"
            env_path = tmp_path / ".env"
            env_path.write_text("HYPIXEL_API_KEY=test-key-123\n", encoding="utf-8")
            cache_dir = tmp_path / ".cache"
            detail_path = cache_dir / "profile_detail.json"
            db_path = tmp_path / "data" / "ledger.db"

            now_ms = int(datetime.datetime.now(datetime.timezone.utc).timestamp() * 1000)
            prof_resp = {
                "success": True,
                "profiles": [
                    {
                        "profile_id": "pid-1",
                        "cute_name": "Banana",
                        "selected": True,
                        "banking": {"balance": 5_000_000.0},
                        "members": {
                            uuid: {
                                "profile": {"last_save": now_ms},
                                "currencies": {"coin_purse": 500.0},
                                "leveling": {"experience": 3500},
                                "skill_tree": {"experience": {"mining": 45_000}},
                                "forge": {
                                    "forge_processes": {
                                        "forge_1": {
                                            "1": {"id": "REFINED_DIAMOND", "startTime": now_ms - 1000, "slot": 1, "notified": True}
                                        }
                                    }
                                },
                            }
                        },
                    }
                ],
            }

            def fake_fetch(url, headers=None, timeout=20):
                if "skyblock/profiles" in url:
                    return prof_resp
                return {"success": False}

            buf = io.StringIO()
            with (
                mock.patch.object(sb_sync, "CONFIG_PATH", cfg_path),
                mock.patch.object(sb_sync, "STATE_PATH", state_path),
                mock.patch.object(sb_sync, "ENV_PATH", env_path),
                mock.patch.object(sb_sync, "CACHE_DIR", cache_dir),
                mock.patch.object(sb_sync, "DETAIL_PATH", detail_path),
                mock.patch.object(sb_sync, "DB_PATH", db_path),
                mock.patch.object(sb_sync, "fetch_json", side_effect=fake_fetch),
                mock.patch.object(sb_sync, "load_cached_resource", return_value={}),
                mock.patch.object(sb_sync.sb_pets, "load_pet_leveling_constants", return_value=(None, False)),
                mock.patch.object(sys, "argv", ["sb_sync.py"]),
                contextlib.redirect_stdout(buf),
            ):
                sb_sync.main()

            state_text = state_path.read_text(encoding="utf-8")
            self.assertIn("| Forge: 1/4 active (1 ready)", state_text)
            self.assertIn("HOTM Comms 1/4", state_text)
            self.assertIn("Kings 4/7", state_text)
            self.assertIn("King Talisman (4/7 Kings met)", state_text)

            saved_detail = json.loads(detail_path.read_text(encoding="utf-8"))
            self.assertEqual(saved_detail["forge"]["ready_count"], 1)
            self.assertEqual(saved_detail["local_mods"]["kings_met"], 4)

            conn = sb_ledger.init_db(db_path)
            try:
                snap_cnt = conn.execute("SELECT COUNT(*) FROM snapshots WHERE profile_name = 'Banana'").fetchone()[0]
                self.assertEqual(snap_cnt, 1)
            finally:
                conn.close()

    def test_render_state_md_croesus_flag_and_marketguard_bz_fallback(self):
        now = datetime.datetime(2026, 12, 24, 1, 0, tzinfo=datetime.timezone(datetime.timedelta(hours=7)))
        uuid = "00000000000040008000000000000001"
        profile_obj = {
            "profile_id": "11111111111141118111111111111111",
            "cute_name": "Banana",
            "members": {uuid: {"currencies": {"coin_purse": 100.0}, "leveling": {"experience": 1000}}},
        }
        detail = sb_sync.build_profile_detail("TestPlayer", uuid, profile_obj, None, None, {}, {}, now_dt=now)
        local_mods = {
            "placed_minions": [{"name": "Redstone Minion 7", "pos": "1:100:2"}],
            "kings_met": 7,
            "bazaar_orders": {"buy_count": 0, "sell_count": 0},
            "marketguard": {
                "pending_bazaar_orders": [
                    {"kind": "BUY_ORDER", "itemName": "Hot Potato Book", "quantity": 5},
                    {"kind": "SELL_OFFER", "itemName": "Enchanted Coal", "quantity": 10},
                ],
                "pending_auction_listings": [],
            },
            "croesus_unopened": [
                {"floor": "F6", "run_time_ms": 1, "expires_in_sec": 36000},
                {"floor": "F5", "run_time_ms": 2, "expires_in_sec": 18000},
            ],
            "island_chests_total_items": 100,
            "effects": {},
        }
        md = sb_sync.render_state_md(detail, now_dt=now, local_mods=local_mods)
        self.assertIn("BZ Orders 1/1", md)
        self.assertIn("Croesus: 2 unopened", md)
        self.assertIn("Croesus", md)
        self.assertIn("2 unopened dungeon chest(s)", md)

        # When croesus_unopened is empty, no Croesus flag or suffix appears
        local_mods_clean = dict(local_mods, croesus_unopened=[])
        md_clean = sb_sync.render_state_md(detail, now_dt=now, local_mods=local_mods_clean)
        self.assertNotIn("Croesus", md_clean)

    def test_parse_rift_and_crimson_expanded_telemetry(self):
        rift_inv_b64 = encode_inv_b64([
            make_item_nbt_compound("§dAspect of the Leech", "ASPECT_OF_THE_LEECH", stars=1),
        ])
        rift_armor_b64 = encode_inv_b64([
            make_item_nbt_compound("§9Wyld Boots", "WYLD_BOOTS"),
        ])
        rift_equip_b64 = encode_inv_b64([
            make_item_nbt_compound("§aRift Necklace", "RIFT_NECKLACE"),
        ])
        rift_ec_b64 = encode_inv_b64([
            make_item_nbt_compound("§fBerberis Fuel Injector", "BERBERIS_FUEL_INJECTOR", count=2),
        ])
        member = {
            "currencies": {"motes_purse": 12345},
            "player_stats": {"rift": {"lifetime_motes_earned": 99999, "visits": 12}},
            "rift": {
                "gallery": {
                    "secured_trophies": [
                        {"type": "wyld", "timestamp": 1700000000000, "visits": 3},
                        "lagoon",
                    ]
                },
                "enigma": {"found_souls": ["soul_1", "soul_2"], "bought_cloak": True},
                "dead_cats": {"found_cats": ["cat_wyld", "cat_village"], "unlocked_pet": False},
                "access": {"last_free": 1700000000000, "charge_track_timestamp": 1700001000000},
                "lifetime_motes": 88888,
                "inventory": {
                    "inv_contents": {"data": rift_inv_b64},
                    "inv_armor": {"data": rift_armor_b64},
                    "equipment_contents": {"data": rift_equip_b64},
                    "ender_chest_contents": {"data": rift_ec_b64},
                },
                "wyld_woods": {"talked_sirius": True},
                "black_lagoon": {"step": 2},
                "dreadfarm": {"volt_crux": 4},
                "castle": {"talked_barry": True},
                "empty_zone": {},
                "none_zone": None,
            },
        }
        rift, _crimson = sb_sync.parse_rift_and_crimson(member)
        self.assertEqual(rift["timecharms"], 2)
        self.assertEqual(
            rift["secured_trophies"],
            [
                {"type": "wyld", "timestamp": 1700000000000, "visits": 3},
                {"type": "lagoon", "timestamp": 0, "visits": 0},
            ],
        )
        self.assertEqual(rift["found_cats"], ["cat_wyld", "cat_village"])
        self.assertEqual(rift["montezuma_cats"], 2)
        self.assertEqual(rift["wyld_woods"], {"talked_sirius": True})
        self.assertEqual(
            rift["zone_progress"],
            {
                "wyld_woods": {"talked_sirius": True},
                "black_lagoon": {"step": 2},
                "dreadfarm": {"volt_crux": 4},
                "castle": {"talked_barry": True},
            },
        )
        for excluded in ("inventory", "enigma", "gallery", "dead_cats", "access", "lifetime_motes", "empty_zone", "none_zone"):
            self.assertNotIn(excluded, rift["zone_progress"])
        self.assertEqual(rift["inventory"][0]["id"], "ASPECT_OF_THE_LEECH")
        self.assertEqual(rift["armor"][0]["id"], "WYLD_BOOTS")
        self.assertEqual(rift["equipment"][0]["id"], "RIFT_NECKLACE")
        self.assertEqual(rift["ender_chest"][0]["id"], "BERBERIS_FUEL_INJECTOR")
        self.assertEqual(rift["accessories"], [])

    def test_parse_rift_and_crimson_future_proof_accessory_bag(self):
        rift_bag_b64 = encode_inv_b64([
            make_item_nbt_compound("§5Blood Donor Artifact", "BLOOD_DONOR_ARTIFACT"),
        ])
        member = {
            "rift": {
                "inventory": {
                    "bag_contents": {
                        "talisman_bag": {"data": rift_bag_b64},
                    }
                }
            }
        }
        rift, _crimson = sb_sync.parse_rift_and_crimson(member)
        self.assertEqual(len(rift["accessories"]), 1)
        self.assertEqual(rift["accessories"][0]["id"], "BLOOD_DONOR_ARTIFACT")

        # Fallback keys: inventory.talisman_bag and inventory.accessory_bag
        rift2, _ = sb_sync.parse_rift_and_crimson({"rift": {"inventory": {"talisman_bag": {"data": rift_bag_b64}}}})
        self.assertEqual(rift2["accessories"][0]["id"], "BLOOD_DONOR_ARTIFACT")
        rift3, _ = sb_sync.parse_rift_and_crimson({"rift": {"inventory": {"accessory_bag": {"data": rift_bag_b64}}}})
        self.assertEqual(rift3["accessories"][0]["id"], "BLOOD_DONOR_ARTIFACT")

    def test_show_rift_displays_expanded_sections_filter_and_legacy_compat(self):
        detail = {
            "rift": {
                "timecharms": 2,
                "secured_trophies": [
                    {"type": "wyld", "timestamp": 1700000000000, "visits": 3},
                    {"type": "lagoon", "timestamp": 1700000500000, "visits": 5},
                ],
                "enigma_souls": 10,
                "found_souls": ["soul_a"],
                "bought_cloak": True,
                "motes": 5000,
                "lifetime_motes": 25000,
                "visits": 7,
                "montezuma_cats": 2,
                "montezuma_unlocked": False,
                "found_cats": ["cat_wyld", "cat_lagoon"],
                "wyld_woods": {"talked_sirius": True},
                "zone_progress": {
                    "wyld_woods": {"talked_sirius": True},
                    "black_lagoon": {"step": 2},
                    "dreadfarm": {"volt_crux": 4},
                },
                "equipment": [{"name": "Rift Necklace", "id": "RIFT_NECKLACE", "count": 1}],
                "armor": [{"name": "Wyld Boots", "id": "WYLD_BOOTS", "count": 1, "recomb": 1}],
                "inventory": [{"name": "Aspect of the Leech", "id": "ASPECT_OF_THE_LEECH", "count": 1, "enchants": {"sharpness": 5}}],
                "ender_chest": [{"name": "Berberis Fuel Injector", "id": "BERBERIS_FUEL_INJECTOR", "count": 2}],
            },
            "combat": {"slayers": {"vampire": {"level": 2, "xp": 350}}},
        }

        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            sb_inspect.show_rift(detail, None)
        out = buf.getvalue()
        self.assertIn("Secured Timecharms", out)
        self.assertIn("wyld", out)
        self.assertIn("lagoon", out)
        self.assertIn("Montezuma Cats", out)
        self.assertIn("cat_wyld", out)
        self.assertIn("cat_lagoon", out)
        self.assertIn("Zone Progress", out)
        self.assertIn("black_lagoon", out)
        self.assertIn("dreadfarm", out)
        self.assertIn("Rift Equipment", out)
        self.assertIn("RIFT_NECKLACE", out)
        self.assertIn("Rift Armor", out)
        self.assertIn("WYLD_BOOTS, Recomb", out)
        self.assertIn("Rift Inventory", out)
        self.assertIn("Enchants: sharpness:5", out)
        self.assertIn("Rift Enderchest", out)
        self.assertIn("Berberis Fuel Injector x2 (BERBERIS_FUEL_INJECTOR)", out)

        buf_flt = io.StringIO()
        with contextlib.redirect_stdout(buf_flt):
            sb_inspect.show_rift(detail, "lagoon")
        out_flt = buf_flt.getvalue()
        self.assertIn("black_lagoon", out_flt)
        self.assertNotIn("dreadfarm", out_flt)
        self.assertNotIn("RIFT_NECKLACE", out_flt)

        # Legacy detail["rift"] lacking secured_trophies, found_cats, and zone_progress
        legacy_detail = {
            "rift": {
                "timecharms": 1,
                "enigma_souls": 2,
                "found_souls": ["s1"],
                "bought_cloak": False,
                "motes": 1000,
                "lifetime_motes": 5000,
                "visits": 1,
                "montezuma_cats": 1,
                "montezuma_unlocked": False,
                "wyld_woods": {"sirius": True},
                "equipment": [],
                "armor": [],
                "inventory": [],
                "ender_chest": [],
            },
            "combat": {"slayers": {"vampire": {"level": 0, "xp": 0}}},
        }
        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp)
            with mock.patch.object(sb_inspect, "CONFIG_PATH", tmp_root / "config.json"), \
                 mock.patch.object(sb_prices, "CACHE_DIR", tmp_root / "cache"):
                buf_leg = io.StringIO()
                with contextlib.redirect_stdout(buf_leg):
                    sb_inspect.show_rift(legacy_detail, None)
        out_leg = buf_leg.getvalue()
        self.assertIn("=== Rift ===", out_leg)
        self.assertIn("wyld_woods", out_leg)

    def test_show_rift_merges_non_duplicate_skyblocker_accessories_and_degrades_cleanly(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            inst = root / "mc_instance"
            cache_dir = root / "cache"
            cache_dir.mkdir(parents=True, exist_ok=True)
            cfg_path = root / "config.json"

            uuid_dashless = "00000000000040008000000000000001"
            profile_id = "11111111-2222-4333-8444-555555555555"

            acc_path = inst / "config" / "skyblocker" / "collected_accessories.json"
            acc_path.parent.mkdir(parents=True, exist_ok=True)
            acc_path.write_text(
                json.dumps(
                    {
                        uuid_dashless: {
                            profile_id: [
                                ["CRUX_TALISMAN_1", "RIFT_PRISM", "ALREADY_IN_INV_ACC"],
                                None,
                            ]
                        }
                    }
                ),
                encoding="utf-8",
            )

            items_path = cache_dir / "hypixel_items.json"
            items_path.write_text(
                json.dumps(
                    {
                        "fetched_at": 9999999999.0,
                        "items": [
                            {
                                "id": "CRUX_TALISMAN_1",
                                "name": "Crux Talisman",
                                "origin": "RIFT",
                                "category": "ACCESSORY",
                            },
                            {
                                "id": "RIFT_PRISM",
                                "name": "Rift Prism",
                                "origin": "RIFT",
                                "category": "ACCESSORY",
                                "rift_transferrable": True,
                            },
                            {
                                "id": "ALREADY_IN_INV_ACC",
                                "name": "Already Inv Accessory",
                                "origin": "RIFT",
                                "category": "ACCESSORY",
                            },
                        ],
                    }
                ),
                encoding="utf-8",
            )

            cfg_path.write_text(
                json.dumps(
                    {
                        "ign": "TestPlayer",
                        "uuid": uuid_dashless,
                        "profile_id": profile_id,
                        "profile_name": "Banana",
                        "mc_instance_dir": str(inst),
                    }
                ),
                encoding="utf-8",
            )

            detail = {
                "meta": {"uuid": uuid_dashless, "profile_id": profile_id, "profile_name": "Banana"},
                "rift": {
                    "timecharms": 1,
                    "enigma_souls": 0,
                    "motes": 100,
                    "lifetime_motes": 100,
                    "visits": 1,
                    "montezuma_cats": 0,
                    "montezuma_unlocked": False,
                    "equipment": [],
                    "armor": [],
                    "inventory": [
                        {"name": "Already Inv Accessory", "id": "ALREADY_IN_INV_ACC", "count": 1}
                    ],
                    "ender_chest": [],
                    "accessories": [],
                },
                "combat": {"slayers": {"vampire": {"level": 0, "xp": 0}}},
            }

            with mock.patch.object(sb_inspect, "CONFIG_PATH", cfg_path), \
                 mock.patch.object(sb_prices, "CACHE_DIR", cache_dir), \
                 mock.patch("urllib.request.urlopen", side_effect=AssertionError("network call not allowed")):
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    sb_inspect.show_rift(detail, None)
                out = buf.getvalue()
                self.assertIn("=== Rift Inventory (2) ===", out)
                self.assertIn("Crux Talisman (CRUX_TALISMAN_1)", out)
                self.assertNotIn("RIFT_PRISM", out)
                self.assertEqual(out.count("ALREADY_IN_INV_ACC"), 1)

                buf_flt = io.StringIO()
                with contextlib.redirect_stdout(buf_flt):
                    sb_inspect.show_rift(detail, "crux")
                out_flt = buf_flt.getvalue()
                self.assertIn("=== Rift Inventory (1) ===", out_flt)
                self.assertIn("CRUX_TALISMAN_1", out_flt)
                self.assertNotIn("ALREADY_IN_INV_ACC", out_flt)

                # Degrade cleanly when hypixel_items.json is missing
                items_path.unlink()
                buf_noitems = io.StringIO()
                with contextlib.redirect_stdout(buf_noitems):
                    sb_inspect.show_rift(detail, None)
                self.assertIn("=== Rift Inventory (1) ===", buf_noitems.getvalue())

                # Degrade cleanly when mc_instance_dir is missing
                cfg_path.write_text(
                    json.dumps({"uuid": uuid_dashless, "profile_id": profile_id}),
                    encoding="utf-8",
                )
                buf_noinst = io.StringIO()
                with contextlib.redirect_stdout(buf_noinst):
                    sb_inspect.show_rift(detail, None)
                self.assertIn("=== Rift Inventory (1) ===", buf_noinst.getvalue())

    def test_patch_028_garden_xp_minions_and_croesus_72h(self):
        cases = [(0, 1), (69, 1), (70, 2), (1_500, 6), (60_120, 15), (99_999, 15)]
        for xp, expected_lvl in cases:
            g = sb_sync.parse_garden({"garden": {"garden_experience": xp}}, {})
            self.assertEqual(g["level"], expected_lvl, msg=f"xp={xp}")

        crafted = [f"TYPE_{i // 11}_{(i % 11) + 1}" for i in range(660)]
        mns = sb_sync.parse_minions(crafted)
        self.assertEqual(mns["unique_crafted"], 660)
        self.assertEqual(mns["next_slot_at"], 700)
        self.assertEqual(mns["to_next_slot"], 40)

        now = datetime.datetime(2026, 12, 28, 12, 0, tzinfo=datetime.timezone.utc)
        uuid = "00000000000040008000000000000001"
        profile_obj = {
            "profile_id": "11111111111141118111111111111111",
            "cute_name": "Banana",
            "members": {uuid: {"currencies": {"coin_purse": 100.0}, "leveling": {"experience": 1000}}},
        }
        detail = sb_sync.build_profile_detail("TestPlayer", uuid, profile_obj, None, None, {}, {}, now_dt=now)
        md = sb_sync.render_state_md(
            detail,
            now_dt=now,
            local_mods={
                "placed_minions": [],
                "kings_met": 7,
                "bazaar_orders": {"buy_count": 0, "sell_count": 0},
                "croesus_unopened": [{"floor": "F6", "run_time_ms": 1, "expires_in_sec": 3600}],
                "island_chests_total_items": 0,
                "effects": {},
            },
        )
        self.assertIn("72h", md)
        self.assertNotIn("48h", md)

    def test_nbt_parser_strips_pua_and_extracts_extended_fields(self):
        self.assertEqual(nbt_parser.strip_mc("§6\ue067 Titanium Drill \uf8ff"), "Titanium Drill")

        pet_json = json.dumps({"type": "SILVERFISH", "tier": "LEGENDARY", "exp": 2300000})
        b64 = encode_inv_b64([
            make_item_nbt_compound(
                "§6\ue028 Titanium Drill DR-X655",
                "TITANIUM_DRILL_4",
                drill_parts={
                    "drill_part_fuel_tank": "PERFECTLY_CUT_FUEL_TANK",
                    "drill_part_engine": "AMBER_POLISHED_DRILL_ENGINE",
                    "drill_part_upgrade_module": "GOBLIN_OMELETTE_SUNNY_SIDE",
                },
            ),
            make_item_nbt_compound(
                "§dWithered Hyperion",
                "HYPERION",
                ability_scroll=["IMPLOSION_SCROLL", "WITHER_SHIELD_SCROLL", "SHADOW_WARP_SCROLL"],
                ethermerge=1,
            ),
            make_item_nbt_compound(
                "§6Hegemony Artifact",
                "HEGEMONY_ARTIFACT",
                talisman_enrichment="magic_find",
                attributes={"mana_pool": 5, "dominance": 4},
            ),
            make_item_nbt_compound("§6[Lvl 100] Silverfish", "PET", pet_info=pet_json),
            make_item_nbt_compound("§7Corrupt Pet", "PET", pet_info="{bad-json"),
        ])
        items = nbt_parser.decode_inventory_b64(b64)
        self.assertEqual(len(items), 5)

        drill, hyp, hege, pet_ok, pet_bad = items
        self.assertEqual(drill["name"], "Titanium Drill DR-X655")
        self.assertEqual(
            drill["drill_parts"],
            {
                "fuel_tank": "PERFECTLY_CUT_FUEL_TANK",
                "engine": "AMBER_POLISHED_DRILL_ENGINE",
                "upgrade_module": "GOBLIN_OMELETTE_SUNNY_SIDE",
            },
        )
        self.assertEqual(hyp["ability_scroll"], ["IMPLOSION_SCROLL", "WITHER_SHIELD_SCROLL", "SHADOW_WARP_SCROLL"])
        self.assertTrue(hyp["ethermerge"])
        self.assertEqual(hege["enrichment"], "magic_find")
        self.assertEqual(hege["attributes"], {"mana_pool": 5, "dominance": 4})
        self.assertEqual(pet_ok["pet_info"], pet_json)
        self.assertEqual(pet_ok["pet_info_parsed"], {"type": "SILVERFISH", "tier": "LEGENDARY", "exp": 2300000})
        self.assertEqual(pet_bad["pet_info"], "{bad-json")
        self.assertIsNone(pet_bad["pet_info_parsed"])

    def test_sync_v2_timestamps_deltas_wardrobe_brass_greenhouse_abiphone_hotm_hotf(self):
        uuid = "00000000000040008000000000000001"
        now = datetime.datetime(2026, 12, 28, 22, 18)
        now_ts = int(now.timestamp())

        w_helm_b64 = encode_inv_b64([make_item_nbt_compound("§6Jaded Sorrow Helmet", "SORROW_HELMET")])
        w_equip_b64 = encode_inv_b64([make_item_nbt_compound("§5Royal Mithril Necklace", "MITHRIL_NECKLACE")])

        profile_obj = {
            "profile_id": "11111111111141118111111111111111",
            "cute_name": "Banana",
            "members": {
                uuid: {
                    "currencies": {"coin_purse": 500.0},
                    "leveling": {"experience": 5000},
                    "objectives": {
                        "tutorial": [
                            "first_join",
                            "stat_unlock_notification_mining_fortune",
                            "commission_milestone_reward_royal_compass",
                            "commission_milestone_reward_mining_xp_tier_1",
                        ]
                    },
                    "skill_tree": {
                        "selected_loadout": 2,
                        "experience": {"foraging": 15_000},
                    },
                    "foraging_core": {
                        "whispers": {
                            "forest": {"total": 5_000, "1": {"spent": 500}, "2": {"spent": 2_000}},
                            "desert": {"total": 1_200, "3": {"spent": 400}},
                        }
                    },
                    "loadout": {
                        "armor": {"2": {"HELMET": {"data": w_helm_b64}}},
                        "equipment": {"3": {"EQUIPMENT_SLOT_1": {"data": w_equip_b64}}},
                    },
                    "nether_island_player_data": {
                        "abiphone": {"active_contacts": ["Maddox", "Elizabeth", "Sirius"]},
                    },
                }
            },
        }
        garden_resp = {
            "success": True,
            "garden": {
                "garden_experience": 1_500,
                "unlocked_plots_ids": ["beginning"],
                "commission_data": {"total_completed": 5, "unique_npcs_served": 3},
                "resources_collected": {"WHEAT": 1000},
                "greenhouse": {"slots": 4, "growth_stage": 2},
                "composter_data": {"organic_matter": 5000, "fuel_units": 1200},
            },
        }
        profile_obj["members"][uuid]["garden_player_data"] = {"copper": 350}

        detail = sb_sync.build_profile_detail(
            "TestPlayer", uuid, profile_obj, None, garden_resp, {}, {}, now_dt=now
        )
        self.assertEqual(detail["meta"]["last_save_ts"], 0)
        self.assertEqual(detail["meta"]["synced_at_ts"], now_ts)
        self.assertEqual(detail["hotm"]["commissions_milestones"], [
            "commission_milestone_reward_royal_compass",
            "commission_milestone_reward_mining_xp_tier_1",
        ])
        self.assertEqual(detail["hotf"]["forest_whispers"], {"available": 3_000, "spent": 2_000, "total": 5_000})
        self.assertEqual(detail["hotf"]["desert_whispers"], {"available": 1_200, "spent": 0, "total": 1_200})
        self.assertEqual(len(detail["gear"]["wardrobe"]), 1)
        self.assertEqual(detail["gear"]["wardrobe"][0]["id"], "SORROW_HELMET")
        self.assertEqual(detail["gear"]["wardrobe"][0]["wardrobe_slot"], 2)
        self.assertEqual(len(detail["gear"]["equipment_wardrobe"]), 1)
        self.assertEqual(detail["gear"]["equipment_wardrobe"][0]["id"], "MITHRIL_NECKLACE")
        self.assertEqual(detail["gear"]["equipment_wardrobe"][0]["wardrobe_slot"], 3)
        self.assertEqual(detail["garden"]["brass"], 350)
        self.assertEqual(detail["garden"]["copper"], 350)
        self.assertEqual(detail["garden"]["greenhouse"], {"slots": 4, "growth_stage": 2})
        self.assertEqual(detail["garden"]["composter"], {"organic_matter": 5000, "fuel_units": 1200})
        self.assertEqual(detail["misc"]["abiphone_contacts"], 3)

        md = sb_sync.render_state_md(detail, now_dt=now)
        self.assertIn("**Synced:** 2026-12-28 22:18 (Hypixel API v2)", md)
        self.assertNotIn("API Saved:", md)
        self.assertIn("Brass 350", md)

        buf_gear = io.StringIO()
        with contextlib.redirect_stdout(buf_gear):
            sb_inspect.show_gear(detail, None)
        gear_out = buf_gear.getvalue()
        self.assertIn("=== Equipment Wardrobe (1) ===", gear_out)
        self.assertIn("MITHRIL_NECKLACE", gear_out)

        buf_gdn = io.StringIO()
        with contextlib.redirect_stdout(buf_gdn):
            sb_inspect.show_garden(detail, None)
        gdn_out = buf_gdn.getvalue()
        self.assertIn("Brass: 350", gdn_out)
        self.assertIn("Greenhouse (Garden 7+):", gdn_out)
        self.assertIn("Composter:", gdn_out)

        with tempfile.TemporaryDirectory() as tmp:
            st_path = Path(tmp) / "state.md"
            st_path.write_text(
                "## Session Delta (Overrides older API Snapshot)\n"
                "- [2026-12-28 22:10] Old delta before sync\n"
                "- [2026-12-28 22:18] Exact sync boundary delta\n"
                "- [2026-12-28 22:25] Newer delta after sync\n",
                encoding="utf-8",
            )
            kept = sb_sync.extract_existing_deltas(
                st_path, detail["meta"]["last_save_ts"], detail["meta"]["synced_at_ts"]
            )
            self.assertEqual(kept, ["- [2026-12-28 22:25] Newer delta after sync"])

    def test_auto_gap_flags_gating_king_talisman_containers_and_api_visibility(self):
        uuid = "00000000000040008000000000000001"
        now = datetime.datetime(2026, 12, 28, 22, 30)
        skills_res = {
            "skills": {
                "ENCHANTING": {"levels": [{"level": 1, "totalExpRequired": 50}, {"level": 10, "totalExpRequired": 5_000}]},
                "COMBAT": {"levels": [{"level": 1, "totalExpRequired": 50}, {"level": 15, "totalExpRequired": 50_000}]},
            }
        }
        empty_b64 = encode_inv_b64([])
        profile_obj = {
            "profile_id": "pid-1",
            "cute_name": "Banana",
            "members": {
                uuid: {
                    "currencies": {"coin_purse": 100.0},
                    "leveling": {"experience": 1000},
                    "player_data": {"experience": {"SKILL_ENCHANTING": 100, "SKILL_COMBAT": 100}},
                    "inventory": {
                        "inv_contents": {"data": empty_b64},
                        "personal_vault_contents": {"data": empty_b64},
                    },
                }
            },
        }
        museum_resp = {"success": True, "members": {uuid: {"value": 0, "items": {}, "special": []}}}
        detail = sb_sync.build_profile_detail(
            "TestPlayer", uuid, profile_obj, museum_resp, None, skills_res, {}, now_dt=now
        )
        self.assertTrue(detail["meta"]["api_visibility"]["vault"])
        self.assertTrue(detail["meta"]["api_visibility"]["museum"])

        md = sb_sync.render_state_md(
            detail,
            now_dt=now,
            daily_summary={"utc_day": "2026-12-28", "reset_in_str": "1h 30m", "experiments_superpairs": 0},
            local_mods={"kings_met": 3, "placed_minions": [], "bazaar_orders": {}, "effects": {}},
        )
        self.assertNotIn("Experimentation Table", md)
        self.assertNotIn("Catacombs 0", md)
        self.assertIn("King Talisman (3/7 Kings met)", md)

        # Put KING_TALISMAN in ender_chest and raise Enchanting>=10, Combat>=15
        king_b64 = encode_inv_b64([make_item_nbt_compound("§aKing Talisman", "KING_TALISMAN")])
        profile_obj["members"][uuid]["player_data"]["experience"] = {
            "SKILL_ENCHANTING": 10_000,
            "SKILL_COMBAT": 60_000,
        }
        profile_obj["members"][uuid]["inventory"]["ender_chest_contents"] = {"data": king_b64}
        detail2 = sb_sync.build_profile_detail(
            "TestPlayer", uuid, profile_obj, museum_resp, None, skills_res, {}, now_dt=now
        )
        md2 = sb_sync.render_state_md(
            detail2,
            now_dt=now,
            daily_summary={"utc_day": "2026-12-28", "reset_in_str": "1h 30m", "experiments_superpairs": 0},
            local_mods={"kings_met": 3, "placed_minions": [], "bazaar_orders": {}, "effects": {}},
        )
        self.assertIn("Experimentation Table (0/1 today)", md2)
        self.assertIn("Catacombs 0", md2)
        self.assertNotIn("King Talisman", md2)

    def test_dev_api_key_expiry_notice_72h(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            cfg_path = tmp_path / "config.json"
            cfg_path.write_text(
                json.dumps({"ign": "TestPlayer", "uuid": "00000000000040008000000000000001"}),
                encoding="utf-8",
            )
            env_path = tmp_path / ".env"
            env_path.write_text("HYPIXEL_API_KEY=expired-key\n", encoding="utf-8")

            err_403 = urllib.error.HTTPError("https://api.hypixel.net", 403, "Forbidden", {}, None)
            stderr_buf = io.StringIO()
            with (
                mock.patch.object(sb_sync, "CONFIG_PATH", cfg_path),
                mock.patch.object(sb_sync, "ENV_PATH", env_path),
                mock.patch.object(sb_sync, "fetch_json", side_effect=err_403),
                mock.patch.object(sys, "argv", ["sb_sync.py"]),
                contextlib.redirect_stderr(stderr_buf),
            ):
                with self.assertRaises(SystemExit) as ctx:
                    sb_sync.main()
            self.assertEqual(ctx.exception.code, 3)
            err_text = stderr_buf.getvalue()
            self.assertIn("72h (3 days)", err_text)
            self.assertNotIn("24h", err_text)

    def test_render_state_md_croesus_kuudra_mixed_labels_and_et_dailies(self):
        now = datetime.datetime(2026, 7, 15, 12, 0, tzinfo=datetime.timezone.utc)
        uuid = "00000000000040008000000000000001"
        profile_obj = {
            "profile_id": "11111111111141118111111111111111",
            "cute_name": "Banana",
            "members": {uuid: {"currencies": {"coin_purse": 100.0}, "leveling": {"experience": 1000}}},
        }
        detail = sb_sync.build_profile_detail("TestPlayer", uuid, profile_obj, None, None, {}, {}, now_dt=now)
        base_mods = {
            "placed_minions": [],
            "kings_met": 7,
            "bazaar_orders": {"buy_count": 0, "sell_count": 0},
            "island_chests_total_items": 0,
            "effects": {},
        }
        md_kuudra = sb_sync.render_state_md(
            detail,
            now_dt=now,
            daily_summary={
                "utc_day": "2026-07-15",
                "reset_in_str": "12h 0m",
                "et_day": "2026-07-15",
                "et_reset_in_str": "16h 0m",
                "hotm_commissions": 2,
                "hotf_starlyn_daily": 1,
                "experiments_superpairs": 1,
                "rift_infusions": 0,
            },
            local_mods={**base_mods, "croesus_unopened": [{"floor": "T4", "run_time_ms": 1, "expires_in_sec": 3600}]},
        )
        self.assertIn("unopened Kuudra chest(s)", md_kuudra)
        self.assertIn("ET 2026-07-15", md_kuudra)
        self.assertIn("16h 0m", md_kuudra)

        md_mixed = sb_sync.render_state_md(
            detail,
            now_dt=now,
            local_mods={
                **base_mods,
                "croesus_unopened": [
                    {"floor": "F6", "run_time_ms": 1, "expires_in_sec": 3600},
                    {"floor": "T4", "run_time_ms": 2, "expires_in_sec": 7200},
                ],
            },
        )
        self.assertIn("unopened dungeon/Kuudra chest(s)", md_mixed)

    def test_hotf_whisper_pool_active_slot_no_silent_fallback_and_dict_loadout(self):
        # Explicit dict-shaped selected_loadout {"foraging": 2}; slot "2" absent -> spent MUST be 0 (never slot "1")
        member_dict_loadout = {
            "skill_tree": {
                "selected_loadout": {"mining": 1, "foraging": 2},
                "experience": {"foraging": 15_000},
            },
            "foraging_core": {
                "whispers": {
                    "forest": {"total": 5_000, "1": {"spent": 500}},
                    "desert": {"total": 1_200, "1": {"spent": 300}, "2": {"spent": 400}},
                }
            },
        }
        _, hotf = sb_sync.parse_skill_tree(member_dict_loadout)
        self.assertEqual(hotf["forest_whispers"], {"available": 5_000, "spent": 0, "total": 5_000})
        self.assertEqual(hotf["desert_whispers"], {"available": 800, "spent": 400, "total": 1_200})

        # When active_slot is None, fallback to slot "1" still works
        member_no_loadout = {
            "skill_tree": {"experience": {"foraging": 15_000}},
            "foraging_core": {
                "whispers": {
                    "forest": {"total": 5_000, "1": {"spent": 500}},
                }
            },
        }
        _, hotf_fallback = sb_sync.parse_skill_tree(member_no_loadout)
        self.assertEqual(hotf_fallback["forest_whispers"], {"available": 4_500, "spent": 500, "total": 5_000})

    def test_fmt_item_full_displays_parsed_nbt_fields(self):
        item = {
            "name": "Hyperion",
            "id": "HYPERION",
            "count": 1,
            "reforge": "heroic",
            "stars": 5,
            "recomb": 1,
            "hpb": 15,
            "ethermerge": True,
            "soulbound": True,
            "enchants": {"ultimate_wise": 5},
            "gems": {"SAPPHIRE_0": "PERFECT"},
            "ability_scroll": ["IMPLOSION_SCROLL", "WITHER_SHIELD_SCROLL", "SHADOW_WARP_SCROLL"],
            "drill_parts": {"engine": "AMBER_POLISHED_DRILL_ENGINE", "fuel_tank": "PERFECTLY_CUT_FUEL_TANK"},
            "attributes": {"breeze": 5, "mana_pool": 6},
        }
        out = sb_inspect.fmt_item_full(item)
        self.assertIn("Reforge:heroic", out)
        self.assertIn("Etherwarp", out)
        self.assertIn("Scrolls: IMPLOSION_SCROLL, WITHER_SHIELD_SCROLL, SHADOW_WARP_SCROLL", out)
        self.assertIn("Drill Parts: engine:AMBER_POLISHED_DRILL_ENGINE, fuel_tank:PERFECTLY_CUT_FUEL_TANK", out)
        self.assertIn("Attributes: breeze:5, mana_pool:6", out)

    def test_show_accessories_enrichment_and_duplicate_warning(self):
        detail = {
            "combat": {
                "mp": 520,
                "selected_power": "silky",
                "unlocked_powers": ["silky"],
                "tuning_slot0": {"attack_speed": 20},
                "tuning_spent": 20,
                "tuning_max": 52,
            },
            "gear": {
                "talisman_bag": [
                    {"name": "Titanium Relic", "id": "TITANIUM_RELIC", "recomb": 1, "enrichment": "magic_find"},
                    {"name": "Zombie Ring", "id": "ZOMBIE_RING", "soulbound": True},
                    {"name": "Zombie Ring", "id": "ZOMBIE_RING"},
                ]
            },
        }
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            sb_inspect.show_accessories(detail, None)
        out = buf.getvalue()
        self.assertIn("Enrich:magic_find", out)
        self.assertIn("DUP", out)
        self.assertIn("ZOMBIE_RING x2", out)

        # Even with a filter matching only one duplicate entry, DUP tag still triggers
        buf_flt = io.StringIO()
        with contextlib.redirect_stdout(buf_flt):
            sb_inspect.show_accessories(detail, "zombie")
        self.assertIn("DUP", buf_flt.getvalue())

    def test_show_chests_potion_bag_quiver_and_all_sacks_flag(self):
        sacks = {f"ITEM_{i:02d}": 100 - i for i in range(30)}
        detail = {
            "gear": {
                "ender_chest": [],
                "personal_vault": [],
                "potion_bag": [{"name": "Dungeon VII Potion", "id": "POTION", "count": 1}],
                "quiver": [{"name": "Flint Arrow", "id": "ARROW", "count": 64}],
                "backpacks": {},
                "sacks": sacks,
            }
        }
        buf_default = io.StringIO()
        with contextlib.redirect_stdout(buf_default):
            sb_inspect.show_chests(detail, None)
        out_def = buf_default.getvalue()
        self.assertIn("=== Potion Bag (1) ===", out_def)
        self.assertIn("Dungeon VII Potion", out_def)
        self.assertIn("=== Quiver (1) ===", out_def)
        self.assertIn("Flint Arrow x64", out_def)
        self.assertIn("ITEM_00", out_def)
        self.assertNotIn("ITEM_29", out_def)

        buf_all = io.StringIO()
        with contextlib.redirect_stdout(buf_all):
            sb_inspect.show_chests(detail, None, show_all=True)
        out_all = buf_all.getvalue()
        self.assertIn("ITEM_00", out_all)
        self.assertIn("ITEM_29", out_all)

        # CLI --all wiring
        with mock.patch.object(sb_inspect, "load_detail", return_value=detail):
            buf_cli = io.StringIO()
            with contextlib.redirect_stdout(buf_cli):
                sb_inspect.main(["chests", "--all"])
            self.assertIn("ITEM_29", buf_cli.getvalue())

    def test_show_hotm_and_hotf_surface_tokens_toggles_and_milestones(self):
        detail = {
            "hotm": {
                "tier": 7,
                "xp": 400_000,
                "selected_ability": "mining_speed_boost",
                "tokens_spent": 14,
                "greater_mines_visited": True,
                "mithril_powder": {"available": 1000, "spent": 2000, "total": 3000},
                "gemstone_powder": {"available": 500, "spent": 500, "total": 1000},
                "glacite_powder": {"available": 0, "spent": 0, "total": 0},
                "nodes": {"mining_speed": 50, "great_explorer": 20},
                "toggles": {"toggle_great_explorer": False, "toggle_mining_speed": True},
                "commissions_milestones": [
                    "commission_milestone_reward_mining_xp_tier_1",
                    "commission_milestone_reward_mining_xp_tier_4",
                ],
            },
            "hotf": {
                "tier": 5,
                "xp": 60_000,
                "selected_ability": "maniac_miner",
                "tokens_spent": 8,
                "forest_whispers": {"available": 100, "spent": 200, "total": 300},
                "desert_whispers": {"available": 0, "spent": 0, "total": 0},
                "nodes": {"sweep": 10},
            },
            "forge": {"unlocked_slots": 5, "active_count": 0, "ready_count": 0, "slots": []},
        }
        buf_m = io.StringIO()
        with contextlib.redirect_stdout(buf_m):
            sb_inspect.show_hotm(detail, None)
        out_m = buf_m.getvalue()
        self.assertIn("Tokens Spent: 14", out_m)
        self.assertIn("Tier 4 (2 rewards)", out_m)
        self.assertIn("great_explorer: Lv 20 [DISABLED]", out_m)
        self.assertNotIn("mining_speed: Lv 50 [DISABLED]", out_m)

        buf_f = io.StringIO()
        with contextlib.redirect_stdout(buf_f):
            sb_inspect.show_hotf(detail, None)
        self.assertIn("Tokens Spent: 8", buf_f.getvalue())

    def test_show_skills_dungeons_and_slayers_sections(self):
        detail = {
            "meta": {"api_visibility": {"skills": True}},
            "leveling": {
                "sb_level": 142.5,
                "sb_xp": 14250,
                "skill_avg": 34.2,
                "skills": {
                    "mining": {"level": 45, "xp": 35_000_000},
                    "combat": {"level": 38, "xp": 15_000_000},
                    "hunting": {"level": 12, "xp": 50_000},
                },
            },
            "combat": {
                "catacombs_level": 24,
                "catacombs_xp": 1_500_000,
                "classes": {
                    "berserk": {"level": 22, "xp": 800_000},
                    "mage": {"level": 18, "xp": 200_000},
                },
                "floor_completions": {"0": 5, "1": 10, "6": 25, "7": 3, "total": 43},
                "slayers": {
                    "zombie": {"level": 7, "xp": 120_000},
                    "spider": {"level": 6, "xp": 25_000},
                    "wolf": {"level": 6, "xp": 20_000},
                    "enderman": {"level": 5, "xp": 5_000},
                    "blaze": {"level": 0, "xp": 0},
                    "vampire": {"level": 4, "xp": 450},
                },
            },
        }
        self.assertIn("skills", sb_inspect.HANDLERS)
        self.assertIn("dungeons", sb_inspect.HANDLERS)
        self.assertIn("slayers", sb_inspect.HANDLERS)

        buf_s = io.StringIO()
        with contextlib.redirect_stdout(buf_s):
            sb_inspect.HANDLERS["skills"](detail, None)
        out_s = buf_s.getvalue()
        self.assertIn("SB Level: 142.5", out_s)
        self.assertIn("Skill Avg: 34.2", out_s)
        self.assertIn("mining: Lv 45", out_s)
        self.assertIn("hunting: Lv 12", out_s)

        buf_d = io.StringIO()
        with contextlib.redirect_stdout(buf_d):
            sb_inspect.HANDLERS["dungeons"](detail, None)
        out_d = buf_d.getvalue()
        self.assertIn("Catacombs Lv 24", out_d)
        self.assertIn("berserk: Lv 22", out_d)
        self.assertIn("Entrance: 5", out_d)
        self.assertIn("F7: 3", out_d)
        self.assertIn("Total: 43", out_d)

        buf_sl = io.StringIO()
        with contextlib.redirect_stdout(buf_sl):
            sb_inspect.HANDLERS["slayers"](detail, "vamp")
        out_sl = buf_sl.getvalue()
        self.assertIn("vampire: Lv 4 (450 XP)", out_sl)
        self.assertNotIn("zombie", out_sl)

    def test_fetch_target_profile_single_endpoint_and_fallbacks(self):
        import urllib.error

        uuid = "3168e3dcaf9b43ff98b2d3d72e12cb30"
        pid = "35ac7a2e-8174-4ccb-8bc8-dca206fec9ee"
        cfg = {
            "ign": "funung",
            "uuid": uuid,
            "profile_id": pid,
            "profile_name": "Banana",
        }

        # 1. Pinned profile uses lightweight /v2/skyblock/profile and preserves cute_name when API omits it
        calls = []

        def fake_single_ok(url, headers=None):
            calls.append(url)
            self.assertIn(f"/v2/skyblock/profile?profile={pid}", url)
            return {"success": True, "profile": {"profile_id": pid, "members": {uuid: {"coin_purse": 100}}}}

        chosen = sb_sync.fetch_target_profile(
            "funung", uuid, cfg, headers={"API-Key": "k"}, fetcher=fake_single_ok
        )
        self.assertEqual(len(calls), 1)
        self.assertEqual(chosen["profile_id"], pid)
        self.assertEqual(chosen["cute_name"], "Banana")

        # 2. --profile override skips single-profile and fetches /v2/skyblock/profiles
        calls.clear()

        def fake_multi(url, headers=None):
            calls.append(url)
            return {
                "success": True,
                "profiles": [
                    {"profile_id": pid, "cute_name": "Banana", "selected": True, "members": {uuid: {}}},
                    {"profile_id": "other-pid", "cute_name": "Pineapple", "selected": False, "members": {uuid: {}}},
                ],
            }

        chosen_override = sb_sync.fetch_target_profile(
            "funung", uuid, cfg, profile_override="Pineapple", headers={"API-Key": "k"}, fetcher=fake_multi
        )
        self.assertEqual(len(calls), 1)
        self.assertIn(f"/v2/skyblock/profiles?uuid={uuid}", calls[0])
        self.assertEqual(chosen_override["profile_id"], "other-pid")

        # 3. Single-profile missing member or non-auth failure falls back seamlessly to /v2/skyblock/profiles
        calls.clear()

        def fake_single_missing_member_then_multi(url, headers=None):
            calls.append(url)
            if "/v2/skyblock/profile?" in url:
                return {"success": True, "profile": {"profile_id": pid, "members": {"someone_else": {}}}}
            return {
                "success": True,
                "profiles": [
                    {"profile_id": pid, "cute_name": "Banana", "selected": True, "members": {uuid: {}}},
                ],
            }

        chosen_fb = sb_sync.fetch_target_profile(
            "funung", uuid, cfg, headers={"API-Key": "k"}, fetcher=fake_single_missing_member_then_multi
        )
        self.assertEqual(len(calls), 2)
        self.assertIn("/v2/skyblock/profile?", calls[0])
        self.assertIn("/v2/skyblock/profiles?", calls[1])
        self.assertEqual(chosen_fb["cute_name"], "Banana")

        # 4. HTTP 403 on single-profile MUST re-raise immediately without fallback
        calls.clear()

        def fake_auth_fail(url, headers=None):
            calls.append(url)
            raise urllib.error.HTTPError(url, 403, "Forbidden", {}, None)

        with self.assertRaises(urllib.error.HTTPError) as ctx:
            sb_sync.fetch_target_profile(
                "funung", uuid, cfg, headers={"API-Key": "bad"}, fetcher=fake_auth_fail
            )
        self.assertEqual(ctx.exception.code, 403)
        self.assertEqual(len(calls), 1)

    def test_v030_api_v2_expansion_essence_bestiary_pets_combat_and_state_md(self):
        uuid = "00000000000040008000000000000001"
        now = datetime.datetime(2026, 12, 30, 12, 0)
        profile_obj = {
            "profile_id": "11111111111141118111111111111111",
            "cute_name": "Banana",
            "members": {
                uuid: {
                    "currencies": {
                        "coin_purse": 1000.0,
                        # Both dict {"current": N} and plain int shapes
                        "essence": {
                            "WITHER": {"current": 1250},
                            "UNDEAD": 500,
                            "DRAGON": {"current": 250},
                            "CRIMSON": 100,
                            "SPIDER": 50,
                            "BAD_BOOL": True,
                        },
                    },
                    "player_data": {
                        "perks": {
                            "forbidden_blessing": 5,
                            "wither_siphoning": 2,
                            "ignore_bool": False,
                        }
                    },
                    "bestiary": {
                        "kills": {
                            "zombie_1": 1200,
                            "enderman_42": 300,
                            "zero_mob": 0,
                            "last_killed_mob": "zombie_1",
                        },
                        "deaths": {"zombie_1": 3, "bad": True},
                        "milestone": {"last_claimed_milestone": 42},
                    },
                    "pets_data": {
                        "pets": [
                            {
                                "type": "GOLDEN_DRAGON",
                                "tier": "LEGENDARY",
                                "exp": 214_023_230,
                                "active": True,
                                "heldItem": "PET_ITEM_MINOS_RELIC",
                                "candyUsed": 3,
                                "skin": "GOLDEN_DRAGON_ANCIENT",
                            },
                            {
                                "type": "BEE",
                                "tier": "COMMON",
                                "exp": 5_624_785,
                                "active": False,
                            },
                        ],
                        "pet_care": {
                            "coins_spent": 500_000,
                            "pet_types_sacrificed": ["ROCK", "DOLPHIN"],
                        },
                    },
                    "player_stats": {
                        "pets": {
                            "milestone": {"ores_mined": 250_000, "sea_creatures_killed": 1_200}
                        }
                    },
                    "dungeons": {
                        "selected_dungeon_class": "mage",
                        "secrets": 4321,
                        "dungeon_types": {
                            "catacombs": {
                                "experience": 569_809_640,
                                "tier_completions": {"5": 40, "7": 12},
                                "fastest_time_s_plus": {"5": 181_000, "7": 312_000},
                                "best_score": {"5": 312, "7": 305},
                            },
                            "master_catacombs": {
                                "tier_completions": {"1": 10, "3": 4},
                                "fastest_time_s_plus": {"1": 140_000},
                                "best_score": {"1": 305},
                            },
                        },
                        "player_classes": {"mage": {"experience": 100_000}},
                    },
                    "slayer": {
                        "slayer_bosses": {
                            "zombie": {
                                "xp": 120_000,
                                "boss_kills_tier_0": 5,
                                "boss_kills_tier_3": 20,
                                "boss_kills_tier_4": 15,
                                "boss_attempts_tier_4": 17,
                                "claimed_levels": {"level_7": True},
                            },
                            "enderman": {
                                "xp": 5_000,
                                "boss_kills_tier_1": 10,
                            },
                        },
                        "slayer_quest": {
                            "type": "zombie",
                            "tier": 5,
                            "start_timestamp": 1700000000000,
                            "completion_state": 1,
                        },
                    },
                }
            },
        }

        detail = sb_sync.build_profile_detail("TestPlayer", uuid, profile_obj, None, None, {}, {}, now_dt=now)

        # Essence
        self.assertEqual(
            detail["essence"]["balances"],
            {"WITHER": 1250, "UNDEAD": 500, "DRAGON": 250, "CRIMSON": 100, "SPIDER": 50},
        )
        self.assertEqual(detail["essence"]["perks"], {"forbidden_blessing": 5, "wither_siphoning": 2})

        # Bestiary
        self.assertEqual(detail["bestiary"]["kills"], {"zombie_1": 1200, "enderman_42": 300, "zero_mob": 0})
        self.assertEqual(detail["bestiary"]["deaths"], {"zombie_1": 3})
        self.assertEqual(detail["bestiary"]["total_kills"], 1500)
        self.assertEqual(detail["bestiary"]["families_count"], 2)
        self.assertEqual(detail["bestiary"]["milestone"], {"last_claimed_milestone": 42})

        # Pets
        gdrag = detail["pets"]["list"][0]
        self.assertEqual(gdrag["level"], 200)
        self.assertEqual(gdrag["max_level"], 200)
        self.assertEqual(gdrag["candyUsed"], 3)
        self.assertEqual(gdrag["skin"], "GOLDEN_DRAGON_ANCIENT")
        # GDrag (5+1=6) + Bee (1+1=2) = 8 Pet Score
        self.assertEqual(detail["pets"]["pet_score"], 8)
        self.assertEqual(detail["pets"]["pet_score_mf"], 0)
        self.assertEqual(detail["pets"]["pet_score_sb_xp"], 24)
        self.assertEqual(detail["pets"]["unique_pets"], 2)
        self.assertEqual(detail["pets"]["max_level_pets"], 2)
        self.assertEqual(detail["pets"]["sacrificed_pets"], ["ROCK", "DOLPHIN"])
        self.assertEqual(detail["pets"]["pet_milestones"], {"ores_mined": 250_000, "sea_creatures_killed": 1_200})

        # Combat (Dungeons + Master Mode + Slayers)
        cbt = detail["combat"]
        self.assertEqual(cbt["selected_dungeon_class"], "mage")
        self.assertEqual(cbt["dungeon_secrets"], 4321)
        self.assertEqual(cbt["fastest_time_s_plus"], {"5": 181_000, "7": 312_000})
        self.assertEqual(cbt["best_score"], {"5": 312, "7": 305})
        self.assertEqual(
            cbt["master_catacombs"],
            {
                "floor_completions": {"1": 10, "3": 4},
                "fastest_time_s_plus": {"1": 140_000},
                "best_score": {"1": 305},
            },
        )
        self.assertEqual(cbt["slayers"]["zombie"]["kills_by_tier"], {"T1": 5, "T4": 20, "T5": 15})
        self.assertEqual(cbt["slayers"]["zombie"]["attempts_by_tier"], {"T5": 17})
        self.assertEqual(cbt["slayers"]["zombie"]["claimed_levels"], {"level_7": True})
        self.assertEqual(cbt["slayers"]["enderman"]["kills_by_tier"], {"T2": 10})
        self.assertEqual(cbt["active_slayer_quest"]["type"], "zombie")
        self.assertEqual(cbt["active_slayer_quest"]["tier"], 5)

        # Tier-1 state.md compactness: Pet Score suffix + top-4 essences & bestiary line
        md = sb_sync.render_state_md(detail, now_dt=now)
        self.assertIn("| Pet Score 8 (+0 MF)", md)
        self.assertIn("- **Bestiary & Essence:** Bestiary 1.5k kills (2 mobs) | Essence: Wither 1.2k, Undead 500, Dragon 250, Crimson 100", md)
        self.assertNotIn("Spider 50", md)

        # When bestiary & essence are empty and pet_score == 0, neither appears
        detail_empty = sb_sync.build_profile_detail(
            "TestPlayer",
            uuid,
            {"profile_id": "p", "cute_name": "Banana", "members": {uuid: {"currencies": {"coin_purse": 10}}}},
            None,
            None,
            {},
            {},
            now_dt=now,
        )
        md_empty = sb_sync.render_state_md(detail_empty, now_dt=now)
        self.assertNotIn("Pet Score", md_empty)
        self.assertNotIn("Bestiary & Essence", md_empty)

    def test_show_fairy_souls_offline_filter_and_mod_states(self):
        self.assertIn("fairy-souls", sb_inspect.LOCAL_HANDLERS)
        self.assertIn("fairy-souls", sb_inspect.HANDLERS)

        uuid = "00000000000040008000000000000001"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            missing_cfg = root / "missing_config.json"
            missing_detail = root / "missing_detail.json"

            # 1. Completely offline without profile_detail.json or mc_instance_dir
            with mock.patch.object(sb_inspect, "CONFIG_PATH", missing_cfg), \
                 mock.patch.object(sb_inspect, "DETAIL_PATH", missing_detail):
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    sb_inspect.main(["fairy-souls"])
            out_off = buf.getvalue()
            self.assertIn("0 / 295", out_off)
            self.assertIn("SkyHanni Fast Fairy Souls: UNKNOWN", out_off)
            self.assertIn("HUB: 0/81 (81 missing)", out_off)
            self.assertIn("GLACITE_TUNNELS: 0/3 (3 missing)", out_off)
            self.assertIn("TORRHUS_CANYON: 0/12 (12 missing)", out_off)
            self.assertIn("SAFARI: 0/4 (4 missing)", out_off)
            self.assertIn("/sh -> Misc -> Fast Fairy Souls", out_off)
            self.assertIn("/shnavall Fairy Soul", out_off)
            self.assertIn("/sbmenu -> Quest Log -> Fairy Souls Guide", out_off)
            self.assertIn("/shsoulsreloadpath", out_off)
            self.assertIn("/skyblocker config", out_off)
            self.assertIn("Enable Fairy Souls Helper", out_off)
            self.assertIn("Enable Fairy Soul Waypoints", out_off)
            self.assertIn("Dungeons (8 souls)", out_off)
            self.assertIn("Fishing (5 souls)", out_off)
            self.assertIn("The Garden (2 souls)", out_off)
            self.assertIn("Glacite Mineshafts (1 soul)", out_off)
            self.assertIn("The Rift (1 soul)", out_off)
            self.assertIn("253, 123, 90", out_off)
            self.assertIn("Placeable Fairy Soul (1 soul)", out_off)

            # 2. Live SkyHanni config ON + live island_graphs + no detail cache -> sum of total_found
            inst = root / "mc_inst"
            graphs_dir = inst / "skyhanni" / "shrepo" / "constants" / "island_graphs"
            graphs_dir.mkdir(parents=True, exist_ok=True)
            (graphs_dir / "HUB.json").write_text(
                json.dumps({
                    "0": {"Tags": ["area"]},
                    "1": {"Tags": ["fairy_soul"]},
                    "2": {"Tags": ["fairy_soul"]},
                }),
                encoding="utf-8",
            )
            sh_cfg = inst / "config" / "skyhanni" / "config.json"
            sh_cfg.parent.mkdir(parents=True, exist_ok=True)
            sh_cfg.write_text(
                json.dumps({
                    "misc": {"fastFairySouls": True},
                    "storage": {
                        "players": {
                            uuid: {
                                "profiles": {
                                    "banana": {
                                        "fairySouls": {
                                            "totalFound": {"HUB": 2, "THE_END": 5},
                                            "found": {"HUB": ["1", "2"]},
                                        }
                                    }
                                }
                            }
                        }
                    },
                }),
                encoding="utf-8",
            )
            cfg_path = root / "config.json"
            cfg_path.write_text(
                json.dumps({"uuid": uuid, "profile_name": "Banana", "mc_instance_dir": str(inst)}),
                encoding="utf-8",
            )

            with mock.patch.object(sb_inspect, "CONFIG_PATH", cfg_path), \
                 mock.patch.object(sb_inspect, "DETAIL_PATH", missing_detail):
                buf_on = io.StringIO()
                with contextlib.redirect_stdout(buf_on):
                    sb_inspect.main(["fairy-souls"])
            out_on = buf_on.getvalue()
            self.assertIn("7 / 295", out_on)
            self.assertIn("SkyHanni Fast Fairy Souls: ON", out_on)
            self.assertIn("HUB: 2/2 (0 missing)", out_on)

            # 3. SkyHanni OFF + cached profile_detail.json overrides total collected + --filter
            sh_data = json.loads(sh_cfg.read_text(encoding="utf-8"))
            sh_data["misc"]["fastFairySouls"] = False
            sh_cfg.write_text(json.dumps(sh_data), encoding="utf-8")
            (graphs_dir / "CRIMSON_ISLE.json").write_text(
                json.dumps({"0": {"Tags": ["fairy_soul"]}}),
                encoding="utf-8",
            )
            detail_path = root / "profile_detail.json"
            detail_path.write_text(json.dumps({"misc": {"fairy_souls": 191}}), encoding="utf-8")

            with mock.patch.object(sb_inspect, "CONFIG_PATH", cfg_path), \
                 mock.patch.object(sb_inspect, "DETAIL_PATH", detail_path):
                buf_off_flt = io.StringIO()
                with contextlib.redirect_stdout(buf_off_flt):
                    sb_inspect.main(["fairy-souls", "--filter", "hub"])
            out_flt = buf_off_flt.getvalue()
            self.assertIn("191 / 295", out_flt)
            self.assertIn("SkyHanni Fast Fairy Souls: OFF", out_flt)
            self.assertIn("HUB: 2/2 (0 missing)", out_flt)
            self.assertNotIn("CRIMSON_ISLE", out_flt)

    def test_show_bestiary_and_essence_sections(self):
        self.assertIn("bestiary", sb_inspect.HANDLERS)
        self.assertIn("essence", sb_inspect.HANDLERS)

        kills = {f"mob_{i:02d}": (i + 1) * 10 for i in range(35)}
        kills["zero_slime"] = 0
        detail = {
            "bestiary": {
                "kills": kills,
                "deaths": {"mob_34": 4},
                "total_kills": sum(kills.values()),
                "families_count": 35,
                "milestone": {"last_claimed_milestone": 42},
            },
            "essence": {
                "balances": {"WITHER": 1250, "UNDEAD": 500, "ICE": 0},
                "perks": {"forbidden_blessing": 5, "wither_siphoning": 2},
            },
        }

        # Bestiary default (top 30 + truncation notice)
        buf_b = io.StringIO()
        with contextlib.redirect_stdout(buf_b):
            sb_inspect.HANDLERS["bestiary"](detail, None)
        out_b = buf_b.getvalue()
        self.assertIn("mob_34: 350 kills (4 deaths)", out_b)
        self.assertIn("42", out_b)
        self.assertIn("--all", out_b)
        self.assertNotIn("zero_slime", out_b)

        # Bestiary --filter finds zero-kill entry too
        buf_bf = io.StringIO()
        with contextlib.redirect_stdout(buf_bf):
            sb_inspect.HANDLERS["bestiary"](detail, "zero_slime")
        self.assertIn("zero_slime: 0 kills", buf_bf.getvalue())

        # Bestiary --all via main()
        with tempfile.TemporaryDirectory() as tmp:
            dp = Path(tmp) / "profile_detail.json"
            dp.write_text(json.dumps(detail), encoding="utf-8")
            with mock.patch.object(sb_inspect, "DETAIL_PATH", dp):
                buf_ba = io.StringIO()
                with contextlib.redirect_stdout(buf_ba):
                    sb_inspect.main(["bestiary", "--all"])
            out_ba = buf_ba.getvalue()
            self.assertIn("mob_00: 10 kills", out_ba)
            self.assertNotIn("more hidden", out_ba)

        # Essence default hides 0 balance, shows non-zero sorted desc + perks
        buf_e = io.StringIO()
        with contextlib.redirect_stdout(buf_e):
            sb_inspect.HANDLERS["essence"](detail, None)
        out_e = buf_e.getvalue()
        self.assertIn("WITHER: 1,250", out_e)
        self.assertIn("UNDEAD: 500", out_e)
        self.assertNotIn("ICE:", out_e)
        self.assertIn("forbidden_blessing: Lv 5", out_e)

        # Essence --filter shows matching zero balance too
        buf_ef = io.StringIO()
        with contextlib.redirect_stdout(buf_ef):
            sb_inspect.HANDLERS["essence"](detail, "ice")
        self.assertIn("ICE: 0", buf_ef.getvalue())

        # Empty essence degrades cleanly
        buf_ee = io.StringIO()
        with contextlib.redirect_stdout(buf_ee):
            sb_inspect.HANDLERS["essence"]({"essence": {"balances": {}, "perks": {}}}, None)
        self.assertIn("empty", buf_ee.getvalue().lower())

    def test_show_pets_upgraded_and_legacy_fallback(self):
        detail = {
            "pets": {
                "active": "GOLDEN_DRAGON",
                "count": 2,
                "pet_score": 8,
                "pet_score_mf": 0,
                "pet_score_sb_xp": 24,
                "unique_pets": 2,
                "max_level_pets": 2,
                "sacrificed_pets": ["ROCK", "DOLPHIN"],
                "pet_milestones": {"ores_mined": 250_000},
                "list": [
                    {
                        "type": "GOLDEN_DRAGON",
                        "tier": "LEGENDARY",
                        "exp": 214_023_230,
                        "level": 200,
                        "max_level": 200,
                        "active": True,
                        "heldItem": "PET_ITEM_MINOS_RELIC",
                        "candyUsed": 3,
                        "skin": "GOLDEN_DRAGON_ANCIENT",
                    },
                    {
                        "type": "BEE",
                        "tier": "COMMON",
                        "exp": 5_624_785,
                        "level": 100,
                        "max_level": 100,
                        "active": False,
                        "heldItem": None,
                        "candyUsed": 0,
                    },
                ],
            }
        }
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            sb_inspect.HANDLERS["pets"](detail, None)
        out = buf.getvalue()
        self.assertIn("Pet Score: 8 (+0 MF | 24 SB XP)", out)
        self.assertIn("Unique Pets: 2", out)
        self.assertIn("Max Level Pets: 2", out)
        self.assertIn("Sacrificed (George): 2", out)
        self.assertIn("Pet Milestones:", out)
        self.assertIn("[Lvl 200/200] Legendary GOLDEN_DRAGON", out)
        self.assertIn("Candy: 3", out)
        self.assertIn("Skin: GOLDEN_DRAGON_ANCIENT", out)
        self.assertIn("[ACTIVE]", out)
        self.assertIn("[Lvl 100/100] Common BEE", out)

        # Legacy detail["pets"] missing level/max_level/pet_score fields
        legacy_detail = {
            "pets": {
                "active": "GOLDEN_DRAGON",
                "count": 2,
                "list": [
                    {"type": "GOLDEN_DRAGON", "tier": "LEGENDARY", "exp": 214_023_230, "active": True, "heldItem": "MINOS_RELIC"},
                    {"type": "SILVERFISH", "tier": "LEGENDARY", "exp": 26_000_000, "active": False, "heldItem": None},
                ],
            }
        }
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(sb_inspect, "CONFIG_PATH", Path(tmp) / "missing.json"), \
                 mock.patch.object(sb_prices, "CACHE_DIR", Path(tmp) / "cache"):
                buf_leg = io.StringIO()
                with contextlib.redirect_stdout(buf_leg):
                    sb_inspect.HANDLERS["pets"](legacy_detail, None)
        out_leg = buf_leg.getvalue()
        self.assertIn("Pet Score: 12 (+1 MF | 36 SB XP)", out_leg)
        self.assertIn("[Lvl 200/200] Legendary GOLDEN_DRAGON", out_leg)
        self.assertIn("[Lvl 100/100] Legendary SILVERFISH", out_leg)

    def test_show_dungeons_upgraded_with_master_mode_and_skyblocker_splits(self):
        uuid = "00000000000040008000000000000001"
        pid = "11111111111141118111111111111111"
        detail = {
            "meta": {"uuid": uuid, "profile_id": pid},
            "combat": {
                "catacombs_level": 35,
                "catacombs_xp": 50_000_000,
                "selected_dungeon_class": "mage",
                "dungeon_secrets": 4321,
                "classes": {"mage": {"level": 33, "xp": 30_000_000}},
                "floor_completions": {"0": 2, "5": 40, "7": 12, "total": 54},
                "fastest_time_s_plus": {"5": 181_000, "7": 312_000},
                "best_score": {"5": 312, "7": 305},
                "master_catacombs": {
                    "floor_completions": {"1": 10, "3": 4},
                    "fastest_time_s_plus": {"1": 140_000},
                    "best_score": {"1": 305},
                },
            },
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            inst = root / "mc_inst"
            sb_dir = inst / "config" / "skyblocker"
            sb_dir.mkdir(parents=True, exist_ok=True)
            (sb_dir / "dungeon_split_bests.json").write_text(
                json.dumps({
                    uuid: {
                        pid: {
                            "F5": {
                                "skyblocker.dungeons.splits.portalEntry": 4414,
                                "skyblocker.dungeons.splits.livid": 12050,
                            }
                        }
                    }
                }),
                encoding="utf-8",
            )
            cfg_path = root / "config.json"
            cfg_path.write_text(
                json.dumps({"uuid": uuid, "profile_id": pid, "mc_instance_dir": str(inst)}),
                encoding="utf-8",
            )
            with mock.patch.object(sb_inspect, "CONFIG_PATH", cfg_path):
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    sb_inspect.HANDLERS["dungeons"](detail, None)
        out = buf.getvalue()
        self.assertIn("Selected Class: mage", out)
        self.assertIn("Secrets: 4,321", out)
        self.assertIn("F5: 40", out)
        self.assertIn("03m 01s", out)
        self.assertIn("Best: 312", out)
        self.assertIn("Master Mode", out)
        self.assertIn("M1: 10", out)
        self.assertIn("M3: 4", out)
        self.assertIn("Skyblocker Split PBs", out)
        self.assertIn("portalEntry", out)
        self.assertIn("livid", out)

        # Missing config/instance degrades cleanly
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(sb_inspect, "CONFIG_PATH", Path(tmp) / "missing.json"):
                buf_clean = io.StringIO()
                with contextlib.redirect_stdout(buf_clean):
                    sb_inspect.HANDLERS["dungeons"](detail, None)
        self.assertIn("M1: 10", buf_clean.getvalue())

    def test_show_slayers_upgraded_with_tiers_active_quest_and_rng_meter(self):
        uuid = "00000000000040008000000000000001"
        detail = {
            "meta": {"uuid": uuid, "profile_name": "Banana"},
            "combat": {
                "active_slayer_quest": {"type": "zombie", "tier": 5},
                "slayers": {
                    "zombie": {
                        "level": 7,
                        "xp": 120_000,
                        "kills_by_tier": {"T1": 5, "T4": 20, "T5": 15},
                    },
                    "spider": {"level": 6, "xp": 25_000, "kills_by_tier": {}},
                },
            },
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            inst = root / "mc_inst"
            (inst / "config" / "skyblockapi").mkdir(parents=True, exist_ok=True)
            (inst / "config" / "skyblockapi" / "slayer.json").write_text(
                json.dumps({
                    "@skyblockapi:data": {
                        uuid: {
                            "Banana": {
                                "slayers": {
                                    "REVENANT_HORROR": {"xp": 120000, "meterXp": 9230},
                                    "TARANTULA_BROODFATHER": {"xp": 25000, "meterXp": 115},
                                }
                            }
                        }
                    }
                }),
                encoding="utf-8",
            )
            (inst / "config" / "skyhanni").mkdir(parents=True, exist_ok=True)
            (inst / "config" / "skyhanni" / "config.json").write_text(
                json.dumps({
                    "storage": {
                        "players": {
                            uuid: {
                                "profiles": {
                                    "banana": {
                                        "slayerRngMeter": {
                                            "Revenant Horror": {
                                                "currentMeter": 9230,
                                                "goalNeeded": 50000,
                                                "itemGoal": "Warden Heart",
                                            },
                                            "Tarantula Broodfather": {
                                                "currentMeter": 115,
                                                "goalNeeded": -1,
                                                "itemGoal": "?",
                                            },
                                        }
                                    }
                                }
                            }
                        }
                    }
                }),
                encoding="utf-8",
            )
            cfg_path = root / "config.json"
            cfg_path.write_text(
                json.dumps({"uuid": uuid, "profile_name": "Banana", "mc_instance_dir": str(inst)}),
                encoding="utf-8",
            )
            with mock.patch.object(sb_inspect, "CONFIG_PATH", cfg_path):
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    sb_inspect.HANDLERS["slayers"](detail, None)
        out = buf.getvalue()
        self.assertIn("Active Quest: zombie T5", out)
        self.assertIn("zombie: Lv 7 (120,000 XP)", out)
        self.assertIn("T1:5 T4:20 T5:15", out)
        self.assertIn("9,230/50,000", out)
        self.assertIn("Warden Heart", out)
        self.assertIn("spider: Lv 6 (25,000 XP)", out)
        self.assertIn("115", out)
        self.assertNotIn("-1", out)

        # Missing mod files degrade cleanly
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(sb_inspect, "CONFIG_PATH", Path(tmp) / "missing.json"):
                buf_clean = io.StringIO()
                with contextlib.redirect_stdout(buf_clean):
                    sb_inspect.HANDLERS["slayers"](detail, None)
        self.assertIn("zombie: Lv 7 (120,000 XP) | T1:5 T4:20 T5:15", buf_clean.getvalue())

    def test_v030_inspect_malformed_input_guards(self):
        # 1. show_bestiary & show_essence malformed containers, bools, and empty bestiary notice
        buf_empty_b = io.StringIO()
        with contextlib.redirect_stdout(buf_empty_b):
            sb_inspect.HANDLERS["bestiary"]({"bestiary": {}}, None)
        self.assertIn("empty in API", buf_empty_b.getvalue())

        malformed_be = {
            "bestiary": {
                "kills": {"zombie_1": True, "spider_1": "bad", "skeleton_1": 42},
                "deaths": ["not-a-dict"],
                "total_kills": True,
                "families_count": "NaN",
            },
            "essence": {
                "balances": {"WITHER": {"current": 300}, "BAD_BOOL": True, "BAD_STR": "oops"},
                "perks": "not-a-dict",
            },
        }
        buf_mbe = io.StringIO()
        with contextlib.redirect_stdout(buf_mbe):
            sb_inspect.HANDLERS["bestiary"](malformed_be, None)
            sb_inspect.HANDLERS["essence"](malformed_be, None)
        out_mbe = buf_mbe.getvalue()
        self.assertIn("skeleton_1: 42 kills", out_mbe)
        self.assertIn("WITHER: 300", out_mbe)
        self.assertNotIn("WITHER: 1", out_mbe)

        # Non-dict top-level bestiary / essence containers
        buf_nondict = io.StringIO()
        with contextlib.redirect_stdout(buf_nondict):
            sb_inspect.HANDLERS["bestiary"]({"bestiary": ["bad"]}, None)
            sb_inspect.HANDLERS["essence"]({"essence": "bad"}, None)
        self.assertIn("empty in API", buf_nondict.getvalue())

        # 2. show_pets partial summary dict & non-dict pets / non-list list
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(sb_inspect, "CONFIG_PATH", Path(tmp) / "missing.json"), \
                 mock.patch.object(sb_prices, "CACHE_DIR", Path(tmp) / "cache"):
                buf_p1 = io.StringIO()
                with contextlib.redirect_stdout(buf_p1):
                    sb_inspect.HANDLERS["pets"]({"pets": "bad"}, None)
                self.assertIn("Pets (0 total)", buf_p1.getvalue())

                buf_p2 = io.StringIO()
                with contextlib.redirect_stdout(buf_p2):
                    sb_inspect.HANDLERS["pets"](
                        {
                            "pets": {
                                "pet_score": 5,
                                "list": [
                                    {"type": "SILVERFISH", "tier": "LEGENDARY", "exp": 26_000_000, "candyUsed": True}
                                ],
                            }
                        },
                        None,
                    )
                out_p2 = buf_p2.getvalue()
                self.assertIn("Pet Score: 5 (+0 MF | 18 SB XP)", out_p2)
                self.assertIn("Unique Pets: 1 | Max Level Pets: 1", out_p2)
                self.assertNotIn("Candy:", out_p2)

        # 3. _load_fairy_soul_island_totals with top-level list & malformed Tags
        with tempfile.TemporaryDirectory() as tmp:
            inst = Path(tmp) / "mc_inst"
            gdir = inst / "skyhanni" / "shrepo" / "constants" / "island_graphs"
            gdir.mkdir(parents=True, exist_ok=True)
            (gdir / "HUB.json").write_text(
                json.dumps([
                    {"Tags": ["fairy_soul"]},
                    {"Tags": "fairy_soul"},
                    {"Tags": None},
                    {"Tags": ["fairy_soul", "area"]},
                ]),
                encoding="utf-8",
            )
            totals, src = sb_inspect._load_fairy_soul_island_totals(inst)
            self.assertEqual(src, "SkyHanni island_graphs")
            self.assertEqual(totals, {"HUB": 2})

        # 4. show_dungeons & show_slayers defensive coercion
        dng_bad = {
            "combat": {
                "dungeon_secrets": True,
                "floor_completions": {"5": "bad"},
                "best_score": {"5": True},
                "fastest_time_s_plus": {"5": True},
                "master_catacombs": {
                    "floor_completions": {"1": "bad"},
                    "best_score": {"1": "bad"},
                    "fastest_time_s_plus": {"1": "bad"},
                },
            }
        }
        slayer_bad = {
            "meta": {"uuid": "00000000000040008000000000000001", "profile_name": "Banana"},
            "combat": {
                "active_slayer_quest": {"type": "zombie", "tier": None},
                "slayers": {
                    "zombie": {"level": True, "xp": "bad", "kills_by_tier": {"T1": "bad"}}
                },
            },
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            inst = root / "mc_inst"
            (inst / "config" / "skyhanni").mkdir(parents=True, exist_ok=True)
            (inst / "config" / "skyhanni" / "config.json").write_text(
                json.dumps({
                    "storage": {
                        "players": {
                            "00000000000040008000000000000001": {
                                "profiles": {
                                    "banana": {
                                        "slayerRngMeter": {
                                            "Revenant Horror": {
                                                "currentMeter": True,
                                                "goalNeeded": "bad",
                                                "itemGoal": "?",
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }
                }),
                encoding="utf-8",
            )
            cfg_p = root / "cfg.json"
            cfg_p.write_text(json.dumps({"mc_instance_dir": str(inst)}), encoding="utf-8")
            with mock.patch.object(sb_inspect, "CONFIG_PATH", cfg_p):
                buf_ds = io.StringIO()
                with contextlib.redirect_stdout(buf_ds):
                    sb_inspect.HANDLERS["dungeons"](dng_bad, None)
                    sb_inspect.HANDLERS["slayers"](slayer_bad, None)
        out_ds = buf_ds.getvalue()
        self.assertIn("Secrets: 0", out_ds)
        self.assertIn("F5: 0", out_ds)
        self.assertIn("M1: 0", out_ds)
        self.assertIn("Active Quest: zombie T?", out_ds)
        self.assertNotIn("TNone", out_ds)
        self.assertIn("zombie: Lv 0 (0 XP) | T1:0", out_ds)
        self.assertNotIn("RNG Meter:", out_ds)

    def test_v030_build_profile_detail_malformed_fields(self):
        uuid = "00000000000040008000000000000001"
        profile_obj = {
            "profile_id": "11111111111141118111111111111111",
            "cute_name": "Banana",
            "members": {
                uuid: {
                    "currencies": {"coin_purse": 100.0, "essence": "bad"},
                    "player_data": {"perks": "bad"},
                    "dungeons": {"secrets": "bad"},
                    "slayer": {
                        "slayer_quest": {
                            "type": "zombie",
                            "tier": "bad",
                            "start_timestamp": True,
                            "completion_state": float("nan"),
                        }
                    },
                    "bestiary": {
                        "kills": "bad",
                        "deaths": ["bad"],
                        "milestone": {"last_claimed_milestone": 5},
                    },
                    "pets_data": {
                        "pets": [
                            None,
                            "bad-entry",
                            {"type": "WOLF", "tier": "LEGENDARY", "exp": "bad", "candyUsed": "bad"},
                        ]
                    },
                }
            },
        }
        detail = sb_sync.build_profile_detail("TestPlayer", uuid, profile_obj, None, None, {}, {})
        self.assertEqual(detail["combat"]["dungeon_secrets"], 0)
        self.assertEqual(
            detail["combat"]["active_slayer_quest"],
            {"type": "zombie", "tier": 0, "start_timestamp": 0, "completion_state": 0},
        )
        self.assertEqual(detail["essence"]["balances"], {})
        self.assertEqual(detail["essence"]["perks"], {})
        self.assertEqual(detail["bestiary"]["kills"], {})
        self.assertEqual(detail["bestiary"]["deaths"], {})
        self.assertEqual(detail["bestiary"]["milestone"], {"last_claimed_milestone": 5})
        self.assertEqual(detail["pets"]["count"], 1)
        self.assertEqual(detail["pets"]["list"][0]["exp"], 0.0)
        self.assertEqual(detail["pets"]["list"][0]["candyUsed"], 0)

    def test_game_mode_island_maps_to_stranded_and_leveling_pet_score_fields(self):
        uuid = "00000000000040008000000000000001"
        base_member = {"currencies": {"coin_purse": 100.0}}

        for raw_mode, expected_mode in (
            ("island", "Stranded"),
            ("ISLAND", "Stranded"),
            ("normal", "Normal"),
            ("ironman", "Ironman"),
            ("bingo", "Bingo"),
            (None, "Normal"),
        ):
            prof = {
                "profile_id": "pid-mode",
                "cute_name": "Test",
                "members": {uuid: dict(base_member)},
            }
            if raw_mode is not None:
                prof["game_mode"] = raw_mode
            d = sb_sync.build_profile_detail("Test", uuid, prof, None, None, {}, {})
            self.assertEqual(d["meta"]["mode"], expected_mode, raw_mode)

        # Valid highest_pet_score & completed_tasks
        prof_ok = {
            "profile_id": "pid-lvl",
            "cute_name": "Test",
            "game_mode": "island",
            "members": {
                uuid: {
                    "currencies": {"coin_purse": 0.0},
                    "leveling": {
                        "experience": 5000,
                        "highest_pet_score": 128,
                        "completed_tasks": ["TASK_1", "TASK_2"],
                    },
                }
            },
        }
        d_ok = sb_sync.build_profile_detail("Test", uuid, prof_ok, None, None, {}, {})
        self.assertEqual(d_ok["leveling"]["highest_pet_score"], 128)
        self.assertEqual(d_ok["leveling"]["completed_tasks"], ["TASK_1", "TASK_2"])

        # Absent fields default cleanly
        prof_absent = {
            "profile_id": "pid-absent",
            "cute_name": "Test",
            "members": {uuid: {"currencies": {"coin_purse": 0.0}, "leveling": {"experience": 100}}},
        }
        d_abs = sb_sync.build_profile_detail("Test", uuid, prof_absent, None, None, {}, {})
        self.assertIsNone(d_abs["leveling"]["highest_pet_score"])
        self.assertEqual(d_abs["leveling"]["completed_tasks"], [])

        # Malformed fields degrade safely
        prof_bad = {
            "profile_id": "pid-bad",
            "cute_name": "Test",
            "members": {
                uuid: {
                    "currencies": {"coin_purse": 0.0},
                    "leveling": {
                        "experience": True,
                        "highest_pet_score": True,
                        "completed_tasks": ["VALID_TASK", 123, None, True],
                    },
                }
            },
        }
        d_bad = sb_sync.build_profile_detail("Test", uuid, prof_bad, None, None, {}, {})
        self.assertIsNone(d_bad["leveling"]["highest_pet_score"])
        self.assertEqual(d_bad["leveling"]["completed_tasks"], ["VALID_TASK"])

        prof_bad2 = {
            "profile_id": "pid-bad2",
            "cute_name": "Test",
            "members": {
                uuid: {
                    "currencies": {"coin_purse": 0.0},
                    "leveling": {
                        "highest_pet_score": float("nan"),
                        "completed_tasks": "not-a-list",
                    },
                }
            },
        }
        d_bad2 = sb_sync.build_profile_detail("Test", uuid, prof_bad2, None, None, {}, {})
        self.assertIsNone(d_bad2["leveling"]["highest_pet_score"])
        self.assertEqual(d_bad2["leveling"]["completed_tasks"], [])


class TestSyncDiff(unittest.TestCase):
    def _base_detail(self, *, uuid="00000000-0000-4000-8000-000000000001", pid="11111111-1111-4111-8111-111111111111"):
        return {
            "meta": {
                "ign": "TestPlayer",
                "uuid": uuid,
                "profile_id": pid,
                "profile_name": "Banana",
                "api_visibility": {
                    "skills": True,
                    "inventories": True,
                    "collections": True,
                    "vault": True,
                    "banking": True,
                    "museum": True,
                },
            },
            "economy": {"purse": 1_000_000.0, "total_bank": 10_000_000.0, "total_cash": 11_000_000.0},
            "leveling": {
                "sb_level": 120.0,
                "sb_xp": 12000,
                "skill_avg": 25.0,
                "skills": {"combat": {"level": 24, "xp": 1000.0}, "mining": {"level": 30, "xp": 5000.0}},
            },
            "combat": {
                "mp": 300,
                "selected_power": "silky",
                "catacombs_level": 20,
                "catacombs_xp": 100000.0,
                "dungeon_secrets": 500,
                "slayers": {"zombie": {"level": 5, "xp": 5000}, "spider": {"level": 4, "xp": 1000}},
            },
            "hotm": {
                "tier": 6,
                "xp": 200000.0,
                "mithril_powder": {"total": 100000},
                "gemstone_powder": {"total": 50000},
                "glacite_powder": {"total": 0},
            },
            "hotf": {
                "tier": 3,
                "xp": 15000.0,
                "forest_whispers": {"total": 5000},
                "desert_whispers": {"total": 0},
            },
            "minions": {"unique_crafted": 60},
            "museum": {"enabled": True, "items_count": 20, "value": 5_000_000},
            "pets": {"count": 10, "pet_score": 80, "unique_pets": 8, "max_level_pets": 2},
            "bestiary": {"total_kills": 1000, "families_count": 15},
            "essence": {"balances": {"wither": 200, "undead": 500}},
            "collections": {"REDSTONE": {"name": "Redstone Dust", "tier": 10, "amount": 500000}},
            "misc": {"fairy_souls": 150},
        }

    def test_compute_sync_diff_normal_deltas_and_zero_changes(self):
        prev = self._base_detail(uuid="00000000000040008000000000000001", pid="11111111111141118111111111111111")
        # Zero changes (normalized UUIDs with dashes should match)
        same = self._base_detail()
        res_same = sb_sync.compute_sync_diff(prev, same)
        self.assertTrue(res_same["ok"])
        self.assertFalse(res_same["has_changes"])
        self.assertEqual(res_same["changes"], {})
        self.assertIn("No progression changes", sb_sync.format_sync_diff(res_same))

        # Normal deltas
        nxt = self._base_detail()
        nxt["leveling"]["sb_level"] = 122.0
        nxt["leveling"]["sb_xp"] = 12200
        nxt["leveling"]["skills"]["combat"]["level"] = 25
        nxt["economy"]["purse"] = 2_500_000.0
        nxt["economy"]["total_cash"] = 12_500_000.0
        nxt["combat"]["mp"] = 315
        nxt["combat"]["slayers"]["zombie"] = {"level": 6, "xp": 20000}
        nxt["minions"]["unique_crafted"] = 62
        nxt["essence"]["balances"]["wither"] = 350

        res = sb_sync.compute_sync_diff(prev, nxt)
        self.assertTrue(res["ok"])
        self.assertTrue(res["has_changes"])
        self.assertEqual(res["changes"]["sb_level"]["delta"], 2)
        self.assertEqual(res["changes"]["mp"]["delta"], 15)
        self.assertEqual(res["changes"]["skills"]["combat"]["delta"], 1)
        self.assertEqual(res["changes"]["slayers"]["zombie"]["delta"], 1)
        self.assertEqual(res["changes"]["minions_unique_crafted"]["delta"], 2)
        self.assertEqual(res["changes"]["essence"]["wither"]["delta"], 150)

        formatted = sb_sync.format_sync_diff(res)
        self.assertIn("SB Level:", formatted)
        self.assertIn("+2", formatted)
        self.assertIn("Combat +1", formatted)

    def test_compute_sync_diff_guards_mismatch_visibility_and_bad_numbers(self):
        prev = self._base_detail()
        # Missing previous snapshot
        res_none = sb_sync.compute_sync_diff(None, prev)
        self.assertFalse(res_none["ok"])
        self.assertEqual(res_none["reason"], "no_previous_snapshot")

        # Profile mismatch
        other_prof = self._base_detail(pid="22222222-2222-4222-8222-222222222222")
        res_mis = sb_sync.compute_sync_diff(prev, other_prof)
        self.assertFalse(res_mis["ok"])
        self.assertEqual(res_mis["reason"], "profile_mismatch")

        # api_visibility False -> True must skip that section
        prev_off = self._base_detail()
        prev_off["meta"]["api_visibility"]["skills"] = False
        prev_off["meta"]["api_visibility"]["banking"] = False
        prev_off["leveling"]["skills"]["combat"]["level"] = 0
        prev_off["economy"]["total_bank"] = 0.0
        nxt_on = self._base_detail()
        nxt_on["leveling"]["skills"]["combat"]["level"] = 25
        nxt_on["economy"]["total_bank"] = 10_000_000.0
        res_vis = sb_sync.compute_sync_diff(prev_off, nxt_on)
        self.assertTrue(res_vis["ok"])
        self.assertNotIn("skills", res_vis["changes"])
        self.assertNotIn("total_bank", res_vis["changes"])
        self.assertIn("skills", res_vis["skipped_sections"])
        self.assertIn("banking", res_vis["skipped_sections"])

        # bool / NaN guards
        prev_bad = self._base_detail()
        prev_bad["combat"]["mp"] = True
        prev_bad["economy"]["purse"] = float("nan")
        nxt_ok = self._base_detail()
        res_bad = sb_sync.compute_sync_diff(prev_bad, nxt_ok)
        self.assertTrue(res_bad["ok"])
        self.assertNotIn("mp", res_bad["changes"])
        self.assertNotIn("purse", res_bad["changes"])

    def test_prev_detail_backup_not_clobbered_by_corrupt_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache_dir = Path(tmp)
            detail_path = cache_dir / "profile_detail.json"
            prev_path = cache_dir / "profile_detail.prev.json"

            good_prev = self._base_detail()
            prev_path.write_text(json.dumps(good_prev), encoding="utf-8")
            detail_path.write_text("{corrupt json", encoding="utf-8")

            loaded = sb_sync._backup_prev_detail(detail_path, prev_path)
            self.assertEqual(loaded["meta"]["profile_name"], "Banana")
            self.assertEqual(json.loads(prev_path.read_text(encoding="utf-8"))["meta"]["profile_name"], "Banana")

    def test_format_sync_diff_extra_labels_bestiary_clamp_sacrificed_guard_and_atomic_backup(self):
        prev = self._base_detail()
        nxt = self._base_detail()
        nxt["combat"]["catacombs_xp"] = 150_000.0
        nxt["museum"]["value"] = 8_000_000
        nxt["pets"]["count"] = 12
        nxt["bestiary"]["families_count"] = 18

        diff_res = sb_sync.compute_sync_diff(prev, nxt)
        formatted = sb_sync.format_sync_diff(diff_res)
        self.assertIn("Catacombs XP:", formatted)
        self.assertIn("Museum Value:", formatted)
        self.assertIn("Pets Count:", formatted)
        self.assertIn("Bestiary Families:", formatted)

        # Negative bestiary_kills clamped to 0 & non-iterable pet_types_sacrificed guarded
        uid = "00000000000040008000000000000001"
        member = {
            "bestiary": {"kills": {"zombie": -42, "skeleton": 10}},
            "pets_data": {"pets": [], "pet_care": {"pet_types_sacrificed": True}},
        }
        profile_obj = {
            "profile_id": "11111111111141118111111111111111",
            "cute_name": "Banana",
            "members": {uid: member},
        }
        detail = sb_sync.build_profile_detail(
            "Player",
            uid,
            profile_obj,
            None,
            None,
            {},
            {},
            pets_const={"pet_levels": [100] * 119, "pet_rarity_offset": {"COMMON": 0}},
        )
        self.assertEqual(detail["bestiary"]["kills"]["zombie"], 0)
        self.assertEqual(detail["bestiary"]["kills"]["skeleton"], 10)
        self.assertEqual(detail["pets"]["sacrificed_pets"], [])

        # Atomic backup leaves no .tmp files
        with tempfile.TemporaryDirectory() as tmp:
            dpath = Path(tmp) / "profile_detail.json"
            ppath = Path(tmp) / "profile_detail.prev.json"
            dpath.write_text(json.dumps(prev), encoding="utf-8")
            loaded = sb_sync._backup_prev_detail(dpath, ppath)
            self.assertIsNotNone(loaded)
            self.assertTrue(ppath.is_file())
            self.assertEqual(list(Path(tmp).glob("*.tmp")), [])

    def test_v050_expanded_api_v2_extraction_guards_and_inspect_slayers_json(self):
        uid = "00000000000040008000000000000001"
        member = {
            "garden_player_data": {
                "brass": 420,
                "copper": 100,
                "larva_consumed": 5,
                "analyzed_greenhouse_crops": ["WHEAT", "SUNFLOWER"],
            },
            "garden_chips": {"crops": 12, "rare_crops": True, "bad_neg": -4},
            "jacobs_contest": {"medals_inv": {"gold": 3}, "perks": {"farming_level_cap": 2}},
            "glacite_player_data": {
                "fossils_donated": ["HELIX", "CLAW_FOSSIL"],
                "fossil_dust": 1500,
                "corpses_looted": {"lapis": 8, "umber": -2, "vanguard": True},
                "mineshafts_entered": 19,
            },
            "mining_core": {
                "crystals": {"jade_crystal": {"state": "FOUND"}},
                "biomes": {"precursor": {}},
                "greater_mines_last_access": 1700000000000,
            },
            "objectives": {"tutorial": ["fossil_excavation_1", "commission_milestone_reward_1"]},
            "skill_tree": {
                "experience": {"foraging": 40_000},
                "nodes": {"foraging": {"tree_whisperer": 5, "daily_wishes": True}},
            },
            "foraging_core": {
                "daily_trees_cut": 120,
                "daily_trees_cut_day": 20100,
                "daily_log_cut": 45,
                "daily_log_cut_day": 20100,
                "daily_gifts": 18,
            },
            "foraging": {
                "starlyn": {"personal_bests": {"fig": 125000, "mangrove": 80000, "helix": -10}},
                "tree_gifts": {"fig": 300, "mangrove": 100},
                "fish_family": ["SALMON", "COD"],
                "extra_level_cap": 3,
            },
            "safari": {
                "discovered_critters": ["CAVERNFISH", "FLITTER"],
                "discovered_sparkling_critters": ["CAVERNFISH"],
                "total_captured_sparkling_critters": 4,
                "milestone_claimed_tiers": [1, 2],
                "tickets": {"basic": 3},
                "biome_captures": {"CAVERN": 12},
            },
            "trophy_fish": {
                "total_caught": 47,
                "rewards": [1, 2],
                "last_caught": "SULPHUR_SKITTER_SILVER",
                "sulphur_skitter": 5,
                "sulphur_skitter_bronze": 3,
                "sulphur_skitter_silver": 2,
                "obfuscated_fish_1_gold": 1,
            },
            "player_stats": {
                "items_fished": {
                    "total": 500,
                    "normal": 400,
                    "treasure": 50,
                    "large_treasure": 10,
                    "trophy_fish": 35,
                    "trophy_frog": 5,
                },
                "fishing_treasure_caught": 60,
                "fishing_festival_sharks_killed": 14,
            },
            "nether_island_player_data": {
                "selected_faction": "MAGES",
                "mages_reputation": 3500,
                "matriarch": {"pearls_collected": 21, "last_attempt": 1700001000, "recent_attempts": [1700001000]},
                "dojo": {"dojo_points_mob_kb": 1050, "dojo_time_mob_kb": 60, "dojo_points_snake": 900},
                "quests": {"quest_data": {"rescue": "done"}},
                "abiphone": {"active_contacts": ["Maddox", "Elizabeth"]},
            },
            "dungeons": {
                "dungeon_types": {
                    "catacombs": {
                        "experience": 5000,
                        "rng_meter": {"7": {"selected_drop": "NECRON_HANDLE", "stored_xp": 125000.0}},
                    },
                    "master_catacombs": {
                        "rng_meter": {"5": {"selected_drop": "MASTER_STAR_SECOND", "stored_xp": 50000}},
                    },
                }
            },
        }
        garden_resp = {
            "success": True,
            "garden": {
                "garden_experience": 1500,
                "active_commissions": {"Jerry": {"requirement": []}},
                "unlocked_plots_ids": ["beginner_1", "beginner_2"],
                "crop_upgrade_levels": {"WHEAT": 4, "CARROT_ITEM": -1},
                "selected_barn_skin": "cozy_cottage",
            },
        }
        profile_obj = {
            "profile_id": "11111111111141118111111111111111",
            "cute_name": "Banana",
            "members": {uid: member},
        }
        detail = sb_sync.build_profile_detail(
            "Player",
            uid,
            profile_obj,
            None,
            garden_resp,
            {},
            {},
            pets_const={"pet_levels": [100] * 119, "pet_rarity_offset": {"COMMON": 0}},
        )

        # Garden
        self.assertEqual(detail["garden"]["brass"], 420)
        self.assertEqual(detail["garden"]["copper"], 420)
        self.assertEqual(detail["garden"]["active_commissions"], {"Jerry": {"requirement": []}})
        self.assertEqual(detail["garden"]["unlocked_plots_ids"], ["beginner_1", "beginner_2"])
        self.assertEqual(detail["garden"]["crop_upgrade_levels"], {"WHEAT": 4, "CARROT_ITEM": 0})
        self.assertEqual(detail["garden"]["selected_barn_skin"], "cozy_cottage")
        self.assertEqual(detail["garden"]["garden_chips"], {"crops": 12, "bad_neg": 0})
        self.assertEqual(detail["garden"]["jacobs_contest"]["medals_inv"]["gold"], 3)
        self.assertEqual(detail["garden"]["larva_consumed"], 5)
        self.assertEqual(detail["garden"]["analyzed_greenhouse_crops"], ["WHEAT", "SUNFLOWER"])

        # Glacite
        self.assertEqual(detail["glacite"]["fossils_donated"], ["HELIX", "CLAW_FOSSIL"])
        self.assertEqual(detail["glacite"]["fossil_dust"], 1500)
        self.assertEqual(detail["glacite"]["corpses_looted"], {"lapis": 8, "umber": 0})
        self.assertEqual(detail["glacite"]["mineshafts_entered"], 19)
        self.assertEqual(detail["glacite"]["crystals"], {"jade_crystal": {"state": "FOUND"}})
        self.assertEqual(detail["glacite"]["biomes"], {"precursor": {}})
        self.assertEqual(detail["glacite"]["greater_mines_last_access"], 1700000000000)
        self.assertEqual(detail["glacite"]["tutorial_tasks"], ["fossil_excavation_1", "commission_milestone_reward_1"])

        # HOTF + Foraging + Safari
        self.assertEqual(detail["hotf"]["toggles"], {"daily_wishes": True})
        self.assertEqual(detail["hotf"]["daily_trees_cut"], 120)
        self.assertEqual(detail["hotf"]["daily_trees_cut_day"], 20100)
        self.assertEqual(detail["hotf"]["daily_log_cut"], 45)
        self.assertEqual(detail["hotf"]["daily_log_cut_day"], 20100)
        self.assertEqual(detail["hotf"]["daily_gifts"], 18)
        self.assertEqual(detail["foraging"]["starlyn_pbs"], {"fig": 125000, "mangrove": 80000, "helix": 0})
        self.assertEqual(detail["foraging"]["tree_gifts"], {"fig": 300, "mangrove": 100})
        self.assertEqual(detail["foraging"]["fish_family"], ["SALMON", "COD"])
        self.assertEqual(detail["foraging"]["extra_level_cap"], 3)
        self.assertEqual(detail["safari"]["discovered_critters"], ["CAVERNFISH", "FLITTER"])
        self.assertEqual(detail["safari"]["discovered_sparkling_critters"], ["CAVERNFISH"])
        self.assertEqual(detail["safari"]["total_captured_sparkling_critters"], 4)
        self.assertEqual(detail["safari"]["milestone_claimed_tiers"], [1, 2])
        self.assertEqual(detail["safari"]["tickets"], {"basic": 3})
        self.assertEqual(detail["safari"]["biome_captures"], {"CAVERN": 12})

        # Fishing
        self.assertEqual(detail["fishing"]["trophy_fish"]["counts"]["sulphur_skitter"], 5)
        self.assertEqual(detail["fishing"]["trophy_fish"]["tiers"]["sulphur_skitter"]["silver"], 2)
        self.assertEqual(detail["fishing"]["trophy_fish"]["tiers"]["obfuscated_fish_1"]["gold"], 1)
        self.assertEqual(detail["fishing"]["trophy_fish"]["rewards"], [1, 2])
        self.assertEqual(detail["fishing"]["trophy_fish"]["last_caught"], "SULPHUR_SKITTER_SILVER")
        self.assertEqual(detail["fishing"]["items_fished"]["trophy_frog"], 5)
        self.assertEqual(detail["fishing"]["fishing_treasure_caught"], 60)
        self.assertEqual(detail["fishing"]["fishing_festival_sharks_killed"], 14)

        # Crimson + Misc + Dungeons RNG meter
        self.assertEqual(detail["crimson"]["matriarch"]["pearls_collected"], 21)
        self.assertEqual(detail["crimson"]["dojo_tests"]["mob_kb"], {"points": 1050, "time": 60})
        self.assertEqual(detail["crimson"]["quests"], {"quest_data": {"rescue": "done"}})
        self.assertEqual(detail["misc"]["abiphone_contacts"], 2)
        self.assertEqual(detail["misc"]["abiphone_active_contacts"], ["Maddox", "Elizabeth"])
        self.assertEqual(
            detail["combat"]["dungeons"]["rng_meter"]["catacombs"]["7"],
            {"selected_drop": "NECRON_HANDLE", "stored_xp": 125000.0},
        )
        self.assertEqual(
            detail["combat"]["dungeons"]["rng_meter"]["master_catacombs"]["5"],
            {"selected_drop": "MASTER_STAR_SECOND", "stored_xp": 50000.0},
        )

        # Legacy "copper" fallback + NaN/bool/malformed payload guards
        bad_member = {
            "garden_player_data": {"copper": 88, "larva_consumed": True},
            "glacite_player_data": {"fossil_dust": float("nan"), "mineshafts_entered": -5, "corpses_looted": "bad"},
            "foraging_core": {"daily_gifts": float("inf")},
            "foraging": "not-a-dict",
            "safari": "not-a-dict",
            "trophy_fish": {"total_caught": -7, "sulphur_skitter": True},
            "player_stats": {"items_fished": {"total": float("nan"), "trophy_frog": -3}},
        }
        bad_detail = sb_sync.build_profile_detail(
            "Player",
            uid,
            {"profile_id": "1" * 32, "cute_name": "Banana", "members": {uid: bad_member}},
            None,
            None,
            {},
            {},
            pets_const={"pet_levels": [100] * 119, "pet_rarity_offset": {"COMMON": 0}},
        )
        self.assertEqual(bad_detail["garden"]["brass"], 88)
        self.assertEqual(bad_detail["garden"]["larva_consumed"], 0)
        self.assertEqual(bad_detail["glacite"]["fossil_dust"], 0)
        self.assertEqual(bad_detail["glacite"]["mineshafts_entered"], 0)
        self.assertEqual(bad_detail["hotf"]["daily_gifts"], 0)
        self.assertEqual(bad_detail["fishing"]["items_fished"]["trophy_frog"], 0)

        # sb_inspect: GOLEMFORGE fairy soul key & slayers JSON meter_xp / rng_meter
        self.assertEqual(sb_inspect.BUILTIN_FAIRY_SOUL_ISLANDS.get("GOLEMFORGE"), 15)
        self.assertNotIn("GOLD_MINES", sb_inspect.BUILTIN_FAIRY_SOUL_ISLANDS)
        self.assertEqual(sum(sb_inspect.BUILTIN_FAIRY_SOUL_ISLANDS.values()), 277)

        with tempfile.TemporaryDirectory() as tmp:
            inst = Path(tmp) / "inst"
            (inst / "config" / "skyblockapi").mkdir(parents=True)
            (inst / "config" / "skyhanni").mkdir(parents=True)
            (inst / "config" / "skyblockapi" / "slayer.json").write_text(
                json.dumps({"@skyblockapi:data": {uid: {"Banana": {"slayers": {"REVENANT_HORROR": {"xp": 1000, "meterXp": 9230}}}}}}),
                encoding="utf-8",
            )
            (inst / "config" / "skyhanni" / "config.json").write_text(
                json.dumps({"storage": {"players": {uid: {"profiles": {"banana": {"slayerRngMeter": {"Revenant Horror": {"currentMeter": 9230, "goalNeeded": 50000, "itemGoal": "Warden Heart"}}}}}}}}),
                encoding="utf-8",
            )
            cfg_path = Path(tmp) / "config.json"
            cfg_path.write_text(json.dumps({"profile_name": "Banana", "uuid": uid, "mc_instance_dir": str(inst)}), encoding="utf-8")
            sl_detail = {
                "meta": {"uuid": uid, "profile_name": "Banana"},
                "combat": {"slayers": {"zombie": {"level": 7, "xp": 100000}}},
            }
            with mock.patch.object(sb_inspect, "CONFIG_PATH", cfg_path):
                sl_json = sb_inspect.inspect_section_json("slayers", sl_detail)
            self.assertEqual(sl_json["slayers"]["zombie"]["meter_xp"], 9230)
            self.assertEqual(sl_json["slayers"]["zombie"]["rng_meter"]["item_goal"], "Warden Heart")
            self.assertEqual(sl_json["rng_meter"]["zombie"]["meter_xp"], 9230)

    def test_compute_sync_diff_v050_island_deltas_and_guards(self):
        prev = self._base_detail()
        prev["leveling"]["completed_tasks"] = ["TROPHY_COMMON_FROG_BRONZE"]
        prev["garden"] = {"enabled": True, "level": 8, "brass": 150, "unique_visitors": 20}
        prev["glacite"] = {"fossils_donated": ["HELIX"], "corpses_looted": {"lapis": 5, "umber": 1}}
        prev["safari"] = {"discovered_critters": ["CAVERNFISH"]}
        prev["fishing"] = {"trophy_fish": {"total_caught": 40}}
        prev["crimson"] = {"dojo_score": 1200, "matriarch": {"pearls_collected": 10}}

        # Unchanged snapshot stays silent
        same = json.loads(json.dumps(prev))
        res_same = sb_sync.compute_sync_diff(prev, same)
        self.assertTrue(res_same["ok"])
        self.assertFalse(res_same["has_changes"])
        self.assertEqual(res_same["changes"], {})

        # Real deltas on all 10 v0.5.0 fields
        nxt = json.loads(json.dumps(prev))
        nxt["leveling"]["completed_tasks"] = ["TROPHY_COMMON_FROG_BRONZE", "TROPHY_LEAP_FROG_BRONZE"]
        nxt["garden"] = {"enabled": True, "level": 9, "brass": 325, "unique_visitors": 23}
        nxt["glacite"] = {"fossils_donated": ["HELIX", "CLAW_FOSSIL"], "corpses_looted": {"lapis": 8, "umber": 2}}
        nxt["safari"] = {"discovered_critters": ["CAVERNFISH", "FLITTER", "GLOWWORM"]}
        nxt["fishing"] = {"trophy_fish": {"total_caught": 55}}
        nxt["crimson"] = {"dojo_score": 1650, "matriarch": {"pearls_collected": 14}}

        res = sb_sync.compute_sync_diff(prev, nxt)
        self.assertTrue(res["ok"])
        self.assertTrue(res["has_changes"])
        ch = res["changes"]
        self.assertEqual(ch["garden_level"]["delta"], 1)
        self.assertEqual(ch["garden_brass"]["delta"], 175)
        self.assertEqual(ch["garden_visitors_unique"]["delta"], 3)
        self.assertEqual(ch["glacite_fossils_donated"]["delta"], 1)
        self.assertEqual(ch["glacite_corpses_total"]["delta"], 4)
        self.assertEqual(ch["safari_discovered"]["delta"], 2)
        self.assertEqual(ch["trophy_fish_total"]["delta"], 15)
        self.assertEqual(ch["trophy_frogs_unlocked"]["delta"], 1)
        self.assertEqual(ch["crimson_dojo_score"]["delta"], 450)
        self.assertEqual(ch["crimson_matriarch_pearls"]["delta"], 4)

        formatted = sb_sync.format_sync_diff(res)
        for label in (
            "Garden Lv:",
            "Garden Brass:",
            "Garden Unique Visitors:",
            "Glacite Fossils:",
            "Frozen Corpses Looted:",
            "Safari Critters:",
            "Trophy Fish Caught:",
            "Trophy Frogs Unlocked:",
            "Crimson Dojo Score:",
            "Matriarch Pearls:",
        ):
            self.assertIn(label, formatted)

        # Legacy "copper" key fallback in garden
        prev_legacy = json.loads(json.dumps(prev))
        prev_legacy["garden"] = {"enabled": True, "level": 8, "copper": 100, "unique_visitors": 20}
        res_leg = sb_sync.compute_sync_diff(prev_legacy, nxt)
        self.assertEqual(res_leg["changes"]["garden_brass"]["delta"], 225)

        # Mismatched profile rejected cleanly
        other_prof = json.loads(json.dumps(nxt))
        other_prof["meta"]["profile_id"] = "99999999-9999-4999-8999-999999999999"
        self.assertFalse(sb_sync.compute_sync_diff(prev, other_prof)["ok"])

        # bool / NaN / malformed container guards
        bad_prev = json.loads(json.dumps(prev))
        bad_prev["garden"]["brass"] = True
        bad_prev["crimson"]["dojo_score"] = float("nan")
        bad_prev["glacite"]["fossils_donated"] = "bad"
        bad_prev["glacite"]["corpses_looted"] = True
        res_bad = sb_sync.compute_sync_diff(bad_prev, nxt)
        self.assertTrue(res_bad["ok"])
        self.assertNotIn("garden_brass", res_bad["changes"])
        self.assertNotIn("crimson_dojo_score", res_bad["changes"])
        self.assertNotIn("glacite_fossils_donated", res_bad["changes"])
        self.assertNotIn("glacite_corpses_total", res_bad["changes"])

        # Nested lists-of-lists NaN/Inf sanitized recursively
        san = sb_sync._sanitize_dict({"nested": [[float("nan"), {"x": float("inf")}]]})
        self.assertEqual(san, {"nested": [[0.0, {"x": 0.0}]]})

        # trophy_fish.total_caught None falls back to crimson.trophy_fish_total
        prev_tf_none = json.loads(json.dumps(prev))
        prev_tf_none["fishing"] = {"trophy_fish": {"total_caught": None}}
        prev_tf_none["crimson"]["trophy_fish_total"] = 40
        res_tf = sb_sync.compute_sync_diff(prev_tf_none, nxt)
        self.assertEqual(res_tf["changes"]["trophy_fish_total"]["delta"], 15)

    def test_v052_greenhouse_sync_extraction_and_guards(self):
        garden_resp = {
            "success": True,
            "garden": {
                "garden_experience": 15_000,
                "unlocked_plots_ids": ["beginner_1", "beginner_2"],
                "greenhouse_slots": [
                    {"x": 6, "z": 3},
                    {"x": 6, "z": 3},
                    {"x": 99, "z": -1},
                    {"x": True, "z": 2},
                    {"x": 1.5, "z": 2},
                    {"x": "4", "z": 5},
                    "bad",
                ],
                "last_growth_stage_time": 1798796560397,
                "garden_upgrades": {
                    "GROWTH_SPEED": 9,
                    "YIELD": 9,
                    "PLOT_LIMIT": 2,
                    "BETTER_ADVERTISING": 5,
                    "MAX_OCCUPANCY": 3,
                },
            },
        }
        member = {
            "garden_player_data": {
                "brass": 900,
                "discovered_greenhouse_crops": ["lonelily", "dustgrain", "LONELILY", "", 123],
                "analyzed_greenhouse_crops": ["lonelily"],
            }
        }
        parsed = sb_sync.parse_garden(garden_resp, member)
        self.assertTrue(parsed["enabled"])
        self.assertEqual(parsed["brass"], 900)
        self.assertEqual(parsed["copper"], 900)
        self.assertEqual(parsed["greenhouse_slots"], [{"x": 6, "z": 3}])
        self.assertEqual(parsed["last_growth_stage_time"], 1798796560397)
        self.assertEqual(
            parsed["garden_upgrades"],
            {
                "GROWTH_SPEED": 9,
                "YIELD": 9,
                "PLOT_LIMIT": 2,
                "BETTER_ADVERTISING": 5,
                "MAX_OCCUPANCY": 3,
            },
        )
        self.assertEqual(parsed["discovered_greenhouse_crops"], ["DUSTGRAIN", "LONELILY"])
        self.assertEqual(parsed["analyzed_greenhouse_crops"], ["lonelily"])
        gh_ups = {k.upper(): v for k, v in (parsed["greenhouse"].get("upgrades") or {}).items()}
        self.assertEqual(gh_ups.get("GROWTH_SPEED"), 9)
        self.assertEqual(gh_ups.get("YIELD"), 9)
        self.assertEqual(gh_ups.get("PLOT_LIMIT"), 2)

        # Preserve existing greenhouse.upgrades keys and fallback discovered/analyzed from member & garden root
        parsed_merge = sb_sync.parse_garden(
            {
                "garden": {
                    "garden_experience": 15_000,
                    "greenhouse": {"upgrades": {"GROWTH_SPEED": 4}},
                    "garden_upgrades": {"GROWTH_SPEED": 9, "YIELD": 6},
                    "last_growth_stage_time": 1798796560397.0,
                    "discovered_greenhouse_crops": ["shadevine", "dustgrain"],
                    "analyzed_greenhouse_crops": ["shadevine"],
                }
            },
            {},
        )
        self.assertEqual(parsed_merge["greenhouse"]["upgrades"]["GROWTH_SPEED"], 4)
        self.assertEqual(parsed_merge["greenhouse"]["upgrades"]["YIELD"], 6)
        self.assertEqual(parsed_merge["last_growth_stage_time"], 1798796560397)
        self.assertEqual(parsed_merge["discovered_greenhouse_crops"], ["DUSTGRAIN", "SHADEVINE"])
        self.assertEqual(parsed_merge["analyzed_greenhouse_crops"], ["shadevine"])

        # Invalid last_growth_stage_time & disabled garden
        for bad_ts in (0, 0.5, -5, True, "1798796560397", float("nan")):
            res_bad_ts = sb_sync.parse_garden(
                {"garden": {"garden_experience": 100, "last_growth_stage_time": bad_ts}},
                {},
            )
            self.assertIsNone(res_bad_ts["last_growth_stage_time"])

        res_disabled = sb_sync.parse_garden(
            None,
            {"discovered_greenhouse_crops": ["lonelily"], "analyzed_greenhouse_crops": ["lonelily"]},
        )
        self.assertFalse(res_disabled["enabled"])
        self.assertEqual(res_disabled["greenhouse_slots"], [])
        self.assertIsNone(res_disabled["last_growth_stage_time"])
        self.assertEqual(res_disabled["garden_upgrades"], {})
        self.assertEqual(res_disabled["discovered_greenhouse_crops"], ["LONELILY"])
        self.assertEqual(res_disabled["analyzed_greenhouse_crops"], ["lonelily"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
