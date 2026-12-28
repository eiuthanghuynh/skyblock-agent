#!/usr/bin/env python3
"""Unit tests for the off-topic smart tip engine (sb_tip.py) and curated 2026 catalog."""

import contextlib
import datetime
import io
import json
import random
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import sb_ledger  # noqa: E402
import sb_tip  # noqa: E402

CATALOG_PATH = TOOLS_DIR / "tips_catalog.json"

ALLOWED_TOPICS = {
    "dungeons",
    "mining",
    "rift",
    "combat",
    "slayer",
    "hunting",
    "foraging",
    "farming",
    "economy",
    "museum",
    "qol",
    "social",
}

SUPPORTED_PREDICATE_TYPES = {
    "skill_gte",
    "slayer_gte",
    "cata_gte",
    "hotm_gte",
    "hotf_gte",
    "mp_gte",
    "fairy_souls_gte",
    "kings_gte",
    "attribute_level_gte",
    "garden_unlocked",
    "museum_items_gte",
    "rift_timecharms_gte",
    "minions_unique_gte",
    "all",
    "any",
}

SAMPLE_SHARDS_CATALOG = {
    "attribute_levelling": {
        "COMMON": [1, 3, 5, 6, 7, 8, 10, 14, 18, 24],
        "UNCOMMON": [1, 2, 3, 4, 5, 6, 7, 8, 12, 16],
        "RARE": [1, 2, 3, 3, 4, 4, 5, 6, 8, 12],
        "EPIC": [1, 1, 2, 2, 3, 3, 4, 4, 5, 7],
        "LEGENDARY": [1, 1, 1, 2, 2, 2, 3, 3, 4, 5],
    },
    "unconsumable_attributes": ["SHARD_CHAMELEON"],
    "attributes": [
        {
            "shardId": "C1",
            "bazaarName": "SHARD_GROVE",
            "displayName": "Grove",
            "rarity": "COMMON",
        },
        {
            "shardId": "E26",
            "bazaarName": "SHARD_SHELLWISE",
            "displayName": "Shellwise",
            "rarity": "EPIC",
        },
        {
            "shardId": "L1",
            "bazaarName": "SHARD_CHAMELEON",
            "displayName": "Chameleon",
            "rarity": "LEGENDARY",
        },
    ],
}


def _sample_detail(
    *,
    sb_level: float = 80.0,
    hunting: int = 10,
    alchemy: int = 25,
    farming: int = 25,
    enchanting: int = 30,
    wolf: int = 4,
    enderman: int = 1,
    zombie: int = 4,
    cata: int = 20,
    hotm_tier: int = 5,
    hotf_tier: int = 3,
    mp: int = 350,
    fairy_souls: int = 150,
    garden_enabled: bool = True,
    museum_enabled: bool = True,
    museum_items: int = 40,
    timecharms: int = 2,
    minions_unique: int = 180,
    to_next_slot: int = 20,
    next_slot_at: int | None = 200,
    forge_unlocked: int = 5,
    forge_active: int = 5,
    forge_ready: int = 0,
) -> dict:
    return {
        "leveling": {
            "sb_level": sb_level,
            "skills": {
                "hunting": {"level": hunting},
                "alchemy": {"level": alchemy},
                "farming": {"level": farming},
                "enchanting": {"level": enchanting},
            },
        },
        "combat": {
            "mp": mp,
            "catacombs_level": cata,
            "slayers": {
                "zombie": {"level": zombie},
                "spider": {"level": 3},
                "wolf": {"level": wolf},
                "enderman": {"level": enderman},
                "blaze": {"level": 0},
                "vampire": {"level": 1},
            },
        },
        "hotm": {"tier": hotm_tier},
        "hotf": {"tier": hotf_tier},
        "forge": {
            "unlocked_slots": forge_unlocked,
            "active_count": forge_active,
            "ready_count": forge_ready,
            "slots": [],
        },
        "gear": {"talisman_bag": []},
        "museum": {"enabled": museum_enabled, "items_count": museum_items},
        "garden": {"enabled": garden_enabled},
        "rift": {"timecharms": timecharms, "visits": 5, "charge_track_ts": 0},
        "minions": {
            "unique_crafted": minions_unique,
            "next_slot_at": next_slot_at,
            "to_next_slot": to_next_slot,
        },
        "misc": {"fairy_souls": fairy_souls},
    }


class TestTipsCatalog(unittest.TestCase):
    def test_catalog_schema_and_2026_accuracy(self):
        self.assertTrue(CATALOG_PATH.is_file(), f"Missing {CATALOG_PATH}")
        raw_text = CATALOG_PATH.read_text(encoding="utf-8")
        data = json.loads(raw_text)
        self.assertIsInstance(data, list)
        self.assertGreaterEqual(len(data), 22)
        self.assertLessEqual(len(data), 25)

        seen_ids: set[str] = set()
        topics: set[str] = set()
        required_keys = {
            "id",
            "topic",
            "min_sb",
            "max_sb",
            "title",
            "body",
            "done_when",
            "verified",
            "source",
        }
        shellwise_tip = None

        for entry in data:
            self.assertIsInstance(entry, dict)
            self.assertEqual(set(entry.keys()), required_keys)
            tip_id = entry["id"]
            self.assertIsInstance(tip_id, str)
            self.assertTrue(tip_id.strip())
            self.assertNotIn(tip_id, seen_ids)
            seen_ids.add(tip_id)

            topic = entry["topic"]
            self.assertIn(topic, ALLOWED_TOPICS)
            topics.add(topic)

            self.assertIsInstance(entry["min_sb"], (int, float))
            self.assertIsInstance(entry["max_sb"], (int, float))
            self.assertLessEqual(entry["min_sb"], entry["max_sb"])

            self.assertTrue(str(entry["title"]).strip())
            self.assertTrue(str(entry["body"]).strip())
            self.assertEqual(entry["verified"], "2026-12-28")
            self.assertTrue(str(entry["source"]).startswith("https://"))

            dw = entry["done_when"]
            if dw is not None:
                self.assertIsInstance(dw, dict)
                self.assertIn(dw.get("type"), SUPPORTED_PREDICATE_TYPES)

            combined = f"{entry['title']} {entry['body']}".lower()
            self.assertNotIn("baby yeti", combined)
            if dw and dw.get("type") == "attribute_level_gte" and dw.get("shard_id") == "e26":
                shellwise_tip = entry

        self.assertGreaterEqual(len(topics), 10)
        self.assertIsNotNone(shellwise_tip, "Catalog must include Shellwise tip with shard_id 'e26'")
        self.assertEqual(shellwise_tip["done_when"]["level"], 10)

        by_id = {entry["id"]: entry for entry in data}
        self.assertNotIn("slayer_wolf3_batphone", by_id)
        batphone_tip = by_id.get("slayer_zombie3_batphone")
        self.assertIsNotNone(batphone_tip, "Catalog must include slayer_zombie3_batphone")
        self.assertEqual(
            batphone_tip["done_when"],
            {"type": "slayer_gte", "slayer": "zombie", "level": 3},
        )
        self.assertIn("zombie slayer 3", f"{batphone_tip['title']} {batphone_tip['body']}".lower())

        secret_tip = by_id.get("dungeons_secret_items")
        self.assertIsNotNone(secret_tip)
        secret_text = f"{secret_tip['title']} {secret_tip['body']}"
        self.assertIn("Dungeonbreaker", secret_text)
        self.assertIn("500 Wither Essence", secret_text)
        self.assertNotIn("Stonk", secret_text)

        compactor_tip = by_id.get("qol_personal_compactor_accessory_bag")
        self.assertIsNotNone(compactor_tip)
        compactor_text = f"{compactor_tip['title']} {compactor_tip['body']}"
        self.assertIn("Sacks", compactor_text)
        self.assertIn("/compactor", compactor_text)
        self.assertNotIn("Personal_Compactor_4000", compactor_tip["source"])

        mp_tip = by_id.get("combat_magical_power_tuning")
        self.assertIsNotNone(mp_tip)
        self.assertIn("Accessory Power", f"{mp_tip['title']} {mp_tip['body']}")

        for entry in data:
            self.assertNotIn("/croesus", f"{entry['title']} {entry['body']}".lower())

        enigma_tip = by_id.get("rift_enigma_souls_cloak")
        self.assertIsNotNone(enigma_tip)
        self.assertIn("Speed", enigma_tip["body"])
        self.assertNotIn("Intelligence", enigma_tip["body"])

        forge_tip = by_id.get("economy_forge_passive")
        self.assertIsNotNone(forge_tip)
        self.assertIn("python tools/sb_opt.py forge-profit", forge_tip["body"])
        self.assertIsNone(re.search(r"sb_opt\.py forge(?!-profit)\b", forge_tip["body"]))

        mining_daily_tip = by_id.get("mining_daily_comms_fetchur_puzzler")
        self.assertIsNotNone(mining_daily_tip)
        mining_text = f"{mining_daily_tip['title']} {mining_daily_tip['body']}"
        self.assertNotIn("00:00 UTC", mining_text)
        self.assertIn("nửa đêm giờ Hypixel", mining_text)
        self.assertIn("ET", mining_text)
        self.assertIn("Fetchur", mining_text)
        self.assertIn("04:00/05:00 UTC", mining_text)
        self.assertIn("Puzzler", mining_text)
        self.assertIn("24h", mining_text)
        self.assertNotIn("Fetchur và Puzzler reset theo ngày UTC", mining_text)

        garden_unlock_tip = by_id.get("farming_unlock_garden")
        self.assertIsNotNone(garden_unlock_tip)
        self.assertIn("Brass", garden_unlock_tip["body"])
        self.assertNotIn("Copper", f"{garden_unlock_tip['title']} {garden_unlock_tip['body']}")

        visitors_tip = by_id.get("farming_garden_visitors")
        self.assertIsNotNone(visitors_tip)
        visitors_text = f"{visitors_tip['title']} {visitors_tip['body']}"
        self.assertIn("Brass", visitors_text)
        self.assertNotIn("Copper", visitors_text)
        self.assertEqual(visitors_tip["done_when"], {"type": "skill_gte", "skill": "farming", "level": 60})

        starlyn_tip = by_id.get("foraging_starlyn_daily")
        self.assertIsNotNone(starlyn_tip)
        starlyn_text = f"{starlyn_tip['title']} {starlyn_tip['body']}"
        self.assertEqual(starlyn_tip["done_when"], {"type": "hotf_gte", "tier": 8})
        self.assertIn("Torrhus Canyon", starlyn_text)
        self.assertIn("Miria", starlyn_text)
        self.assertIn("Desert Whispers", starlyn_text)
        self.assertIn("mỗi ngày thực", starlyn_text)
        self.assertNotIn("mỗi ngày UTC", starlyn_text)

        whispers_tip = by_id.get("foraging_whispers_perks")
        self.assertIsNotNone(whispers_tip)
        whispers_text = f"{whispers_tip['title']} {whispers_tip['body']}"
        self.assertEqual(whispers_tip["done_when"], {"type": "hotf_gte", "tier": 8})
        self.assertIn("Forest Whispers", whispers_text)
        self.assertIn("Desert Whispers", whispers_text)
        self.assertIn("HOTF 4–8", whispers_text)

        auto_slayer_tip = by_id.get("slayer_wolf6_auto_slayer")
        self.assertIsNotNone(auto_slayer_tip)
        self.assertEqual(
            auto_slayer_tip["done_when"],
            {
                "type": "all",
                "predicates": [
                    {"type": "slayer_gte", "slayer": "zombie", "level": 6},
                    {"type": "slayer_gte", "slayer": "spider", "level": 6},
                    {"type": "slayer_gte", "slayer": "wolf", "level": 6},
                ],
            },
        )

        fairy_tip = by_id.get("combat_fairy_souls_xp")
        self.assertIsNotNone(fairy_tip)
        fairy_text = f"{fairy_tip['title']} {fairy_tip['body']}"
        self.assertEqual(fairy_tip["done_when"], {"type": "fairy_souls_gte", "count": 295})
        self.assertNotIn("HP/Strength", fairy_text)
        self.assertIn("220", fairy_text)
        self.assertIn("295", fairy_text)

        exp_tip = by_id.get("qol_experimentation_superpairs")
        self.assertIsNotNone(exp_tip)
        exp_text = f"{exp_tip['title']} {exp_tip['body']}"
        self.assertIn("3 charges", exp_text)
        self.assertIn("24h", exp_text)
        self.assertIn("Bits", exp_text)
        self.assertIn("00:00 UTC", exp_text)

        eliz_tip = by_id.get("social_elizabeth_upgrades")
        self.assertIsNotNone(eliz_tip)
        eliz_text = eliz_tip["body"]
        for needle in (
            "Minion Slots",
            "+5",
            "Accessory Bag",
            "+12",
            "Garden Fortune",
            "+40 FF",
            "Magic Find",
            "Coins Allowance",
            "+50k",
            "Bazaar Flipper I",
            "Ender Chest",
            "+1 page free",
            "Sack of Sacks",
            "+4 slots free",
        ):
            self.assertIn(needle, eliz_text)

        museum_tip = by_id.get("museum_milestone_bank_xp")
        self.assertIsNotNone(museum_tip)
        museum_text = museum_tip["body"]
        for needle in ("SkyBlock XP", "100 Museum SB XP", "1 Milestone", "III/VI/X/XIV/XVIII", "The Hex", "Shen's Auction"):
            self.assertIn(needle, museum_text)

        self.assertNotIn("dungeons_croesus_48h", by_id)
        croesus_tip = by_id.get("dungeons_croesus_72h")
        self.assertIsNotNone(croesus_tip)
        croesus_text = f"{croesus_tip['title']} {croesus_tip['body']}"
        self.assertIn("72", croesus_text)
        self.assertIn("60", croesus_text)
        self.assertIn("/dhub", croesus_text)
        self.assertNotIn("48", croesus_text)

        # Ensure zero personal/machine paths
        lowered = raw_text.lower()
        for forbidden in ("c:\\users", "e:\\modrinth", "modrinth", "app-data"):
            self.assertNotIn(forbidden, lowered)
        self.assertIsNone(
            re.search(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", lowered)
        )


class TestEvaluateDoneWhen(unittest.TestCase):
    def test_missing_context_returns_false_cleanly(self):
        for pred in [
            None,
            {"type": "skill_gte", "skill": "hunting", "level": 20},
            {"type": "slayer_gte", "slayer": "zombie", "level": 3},
            {"type": "cata_gte", "level": 10},
            {"type": "hotm_gte", "tier": 5},
            {"type": "hotf_gte", "tier": 3},
            {"type": "mp_gte", "mp": 500},
            {"type": "fairy_souls_gte", "count": 100},
            {"type": "kings_gte", "count": 7},
            {"type": "attribute_level_gte", "shard_id": "e26", "level": 10},
            {"type": "garden_unlocked"},
            {"type": "museum_items_gte", "count": 50},
            {"type": "rift_timecharms_gte", "count": 5},
            {"type": "minions_unique_gte", "count": 100},
        ]:
            self.assertFalse(sb_tip.evaluate_done_when(pred, {}), msg=f"Failed for {pred}")

    def test_all_13_predicates_threshold_behavior(self):
        low_ctx = {
            "detail": _sample_detail(
                hunting=19,
                zombie=2,
                cata=34,
                hotm_tier=9,
                hotf_tier=6,
                mp=799,
                fairy_souls=229,
                garden_enabled=False,
                museum_items=49,
                timecharms=7,
                minions_unique=199,
            ),
            "local_mods": {"kings_met": 6},
            "attributes": {"e26": {"owned": 5, "syphoned": 25, "rarity": "EPIC"}},
            "shards_catalog": SAMPLE_SHARDS_CATALOG,
        }
        high_ctx = {
            "detail": _sample_detail(
                hunting=20,
                zombie=3,
                cata=35,
                hotm_tier=10,
                hotf_tier=7,
                mp=800,
                fairy_souls=230,
                garden_enabled=True,
                museum_items=50,
                timecharms=8,
                minions_unique=200,
            ),
            "local_mods": {"kings_met": 7},
            "attributes": {"e26": {"owned": 0, "syphoned": 32, "rarity": "EPIC"}},
            "shards_catalog": SAMPLE_SHARDS_CATALOG,
        }

        cases = [
            {"type": "skill_gte", "skill": "hunting", "level": 20},
            {"type": "slayer_gte", "slayer": "zombie", "level": 3},
            {"type": "cata_gte", "level": 35},
            {"type": "hotm_gte", "tier": 10},
            {"type": "hotf_gte", "tier": 7},
            {"type": "mp_gte", "mp": 800},
            {"type": "fairy_souls_gte", "count": 230},
            {"type": "kings_gte", "count": 7},
            {"type": "attribute_level_gte", "shard_id": "e26", "level": 10},
            {"type": "garden_unlocked"},
            {"type": "museum_items_gte", "count": 50},
            {"type": "rift_timecharms_gte", "count": 8},
            {"type": "minions_unique_gte", "count": 200},
        ]
        for pred in cases:
            self.assertFalse(sb_tip.evaluate_done_when(pred, low_ctx), msg=f"Expected False for {pred}")
            self.assertTrue(sb_tip.evaluate_done_when(pred, high_ctx), msg=f"Expected True for {pred}")

    def test_museum_disabled_returns_false(self):
        ctx = {"detail": _sample_detail(museum_enabled=False, museum_items=0)}
        self.assertFalse(sb_tip.evaluate_done_when({"type": "museum_items_gte", "count": 0}, ctx))

    def test_composite_all_and_any_predicates(self):
        base_ctx = {"detail": _sample_detail(zombie=4, wolf=6)}
        auto_slayer_pred = {
            "type": "all",
            "predicates": [
                {"type": "slayer_gte", "slayer": "zombie", "level": 6},
                {"type": "slayer_gte", "slayer": "spider", "level": 6},
                {"type": "slayer_gte", "slayer": "wolf", "level": 6},
            ],
        }
        # Empty or invalid predicates list always returns False
        self.assertFalse(sb_tip.evaluate_done_when({"type": "all", "predicates": []}, base_ctx))
        self.assertFalse(sb_tip.evaluate_done_when({"type": "any", "predicates": []}, base_ctx))
        self.assertFalse(sb_tip.evaluate_done_when({"type": "all", "predicates": None}, base_ctx))
        self.assertFalse(sb_tip.evaluate_done_when({"type": "any"}, base_ctx))

        # Wolf=6 alone does NOT satisfy Auto-Slayer (zombie=4, spider=3)
        self.assertFalse(sb_tip.evaluate_done_when(auto_slayer_pred, base_ctx))

        # With zombie=6, spider=6, wolf=6 -> True
        all_6_ctx = {"detail": _sample_detail(zombie=6, wolf=6)}
        all_6_ctx["detail"]["combat"]["slayers"]["spider"]["level"] = 6
        self.assertTrue(sb_tip.evaluate_done_when(auto_slayer_pred, all_6_ctx))

        # Any predicate: True if at least one matches, False if none
        any_pred = {
            "type": "any",
            "predicates": [
                {"type": "slayer_gte", "slayer": "zombie", "level": 6},
                {"type": "slayer_gte", "slayer": "wolf", "level": 6},
            ],
        }
        self.assertTrue(sb_tip.evaluate_done_when(any_pred, base_ctx))
        self.assertFalse(sb_tip.evaluate_done_when(any_pred, {"detail": _sample_detail(zombie=3, wolf=3)}))

        # Nested all/any
        nested = {
            "type": "all",
            "predicates": [
                any_pred,
                {"type": "hotf_gte", "tier": 8},
            ],
        }
        self.assertFalse(sb_tip.evaluate_done_when(nested, base_ctx))
        self.assertTrue(
            sb_tip.evaluate_done_when(nested, {"detail": _sample_detail(zombie=3, wolf=6, hotf_tier=8)})
        )


class TestGenerateDynamicTips(unittest.TestCase):
    def test_all_8_dynamic_rules_emit_and_clear(self):
        now_utc = datetime.datetime(2026, 12, 28, 12, 0, 0, tzinfo=datetime.timezone.utc)
        dirty_ctx = {
            "detail": _sample_detail(
                sb_level=50,
                hunting=10,
                alchemy=15,
                wolf=0,
                enderman=0,
                garden_enabled=False,
                minions_unique=190,
                next_slot_at=200,
                to_next_slot=10,
                forge_unlocked=5,
                forge_active=3,
                forge_ready=1,
            ),
            "local_mods": {
                "croesus_unopened": [{"floor": "F6", "expires_in_sec": 3600}],
                "local_forge": [{"slot": "1", "item_id": "REFINED_DIAMOND", "ready": True, "remaining_sec": 0}],
            },
            "daily_summary": {
                "last_rift_utc": "2026-12-24T10:00:00Z",
            },
            "attributes": {
                "c1": {"owned": 3, "syphoned": 1, "rarity": "COMMON"},  # Lv 1, needs 3 for Lv 2 -> FREE
                "e26": {"owned": 5, "syphoned": 0, "rarity": "EPIC"},  # Blocked by Hunting 10 < 15
            },
            "shards_catalog": SAMPLE_SHARDS_CATALOG,
            "now_utc": now_utc,
        }

        emitted = {t["id"]: t for t in sb_tip.generate_dynamic_tips(dirty_ctx)}
        expected_ids = {
            "dyn_croesus_unopened",
            "dyn_forge_idle",
            "dyn_hunting_free_syphons",
            "dyn_rift_stale",
            "dyn_alchemy_low",
            "dyn_slayer_untouched",
            "dyn_garden_locked",
            "dyn_minions_close",
        }
        self.assertEqual(set(emitted.keys()), expected_ids)
        self.assertIn("Grove", emitted["dyn_hunting_free_syphons"]["body"])
        self.assertNotIn("Shellwise", emitted["dyn_hunting_free_syphons"]["body"])
        self.assertIn("/huntingbox", emitted["dyn_hunting_free_syphons"]["body"])
        self.assertIn("/hb", emitted["dyn_hunting_free_syphons"]["body"])
        self.assertIn("72h", emitted["dyn_croesus_unopened"]["body"])
        self.assertIn("/dhub", emitted["dyn_croesus_unopened"]["body"])
        self.assertIn("-27.5 119 35.5", emitted["dyn_croesus_unopened"]["body"])
        self.assertNotIn("48h", emitted["dyn_croesus_unopened"]["body"])
        self.assertNotIn("/croesus", emitted["dyn_croesus_unopened"]["body"])
        self.assertIn("Intelligence", emitted["dyn_alchemy_low"]["body"])
        self.assertNotIn("Wisdom", emitted["dyn_alchemy_low"]["body"])
        self.assertIn("Brass", emitted["dyn_garden_locked"]["body"])
        self.assertNotIn("Copper", emitted["dyn_garden_locked"]["body"])

        clean_ctx = {
            "detail": _sample_detail(
                sb_level=50,
                hunting=10,
                alchemy=20,
                wolf=3,
                enderman=1,
                garden_enabled=True,
                minions_unique=180,
                next_slot_at=200,
                to_next_slot=20,
                forge_unlocked=5,
                forge_active=5,
                forge_ready=0,
            ),
            "local_mods": {
                "croesus_unopened": [],
                "local_forge": [
                    {"slot": str(i), "item_id": "REFINED_MITHRIL", "ready": False, "remaining_sec": 3600}
                    for i in range(1, 6)
                ],
            },
            "daily_summary": {
                "last_rift_utc": "2026-12-27T10:00:00Z",
            },
            "attributes": {
                "c1": {"owned": 2, "syphoned": 1, "rarity": "COMMON"},  # needs 3
                "e26": {"owned": 5, "syphoned": 0, "rarity": "EPIC"},  # locked at Hunting 10
            },
            "shards_catalog": SAMPLE_SHARDS_CATALOG,
            "now_utc": now_utc,
        }
        self.assertEqual(sb_tip.generate_dynamic_tips(clean_ctx), [])

    def test_empty_context_safe(self):
        self.assertEqual(sb_tip.generate_dynamic_tips({}), [])

    def test_king_talisman_detected_across_owned_containers_and_croesus_kuudra_labels(self):
        for container_kw in (
            {"ender_chest": [{"id": "KING_TALISMAN"}]},
            {"personal_vault": [{"id": "KING_TALISMAN"}]},
            {"equipment_wardrobe": [{"id": "KING_TALISMAN"}]},
            {"backpacks": {"1": [{"id": "KING_TALISMAN"}]}},
        ):
            ctx = {
                "detail": {"gear": container_kw},
                "local_mods": {"kings_met": 2},
            }
            self.assertTrue(
                sb_tip.evaluate_done_when({"type": "kings_gte", "count": 7}, ctx),
                msg=f"Expected KING_TALISMAN detected in {container_kw}",
            )

        kuudra_tip = sb_tip._gen_croesus({"croesus_unopened": [{"floor": "T4", "expires_in_sec": 3600}]})
        self.assertIsNotNone(kuudra_tip)
        self.assertIn("rương Kuudra", kuudra_tip["title"])

        mixed_tip = sb_tip._gen_croesus({
            "croesus_unopened": [
                {"floor": "F6", "expires_in_sec": 3600},
                {"floor": "T4", "expires_in_sec": 7200},
            ]
        })
        self.assertIsNotNone(mixed_tip)
        self.assertIn("rương Dungeon/Kuudra", mixed_tip["title"])

    def test_forge_empty_local_list_vs_none_fallback(self):
        # API reports all 5 slots full, but local SkyBlockAPI file explicitly shows 0 active ([])
        detail_full = _sample_detail(forge_unlocked=5, forge_active=5, forge_ready=0)
        tip_empty_local = sb_tip._gen_forge(detail_full, {"local_forge": []})
        self.assertIsNotNone(tip_empty_local)
        self.assertEqual(tip_empty_local["id"], "dyn_forge_idle")
        self.assertIn("5/5", tip_empty_local["body"])

        # When local_forge is None (mod absent), fall back to detail["forge"]
        self.assertIsNone(sb_tip._gen_forge(detail_full, {"local_forge": None}))
        self.assertIsNone(sb_tip._gen_forge(detail_full, None))

    def test_rift_stale_uses_newer_charge_track_ts(self):
        now_utc = datetime.datetime(2026, 12, 28, 12, 0, 0, tzinfo=datetime.timezone.utc)
        recent_ts = int((now_utc - datetime.timedelta(hours=12)).timestamp())
        detail = _sample_detail(sb_level=50)
        detail["rift"]["charge_track_ts"] = recent_ts
        daily_summary = {"last_rift_utc": "2026-12-20T10:00:00Z"}  # 8 days old in log, but API is 12h ago
        self.assertIsNone(sb_tip._gen_rift_stale(detail, daily_summary, now_utc))

        # Conversely, if daily_summary is newer (12h ago) and charge_track_ts is stale (8 days ago), stay quiet
        stale_ts = int((now_utc - datetime.timedelta(days=8)).timestamp())
        detail["rift"]["charge_track_ts"] = stale_ts
        daily_summary_recent = {"last_rift_utc": (now_utc - datetime.timedelta(hours=12)).isoformat()}
        self.assertIsNone(sb_tip._gen_rift_stale(detail, daily_summary_recent, now_utc))

        # When both are >= 3 days old, pick the newer one for elapsed_days display (4 days, not 10 days)
        four_days_ts = int((now_utc - datetime.timedelta(days=4)).timestamp())
        detail["rift"]["charge_track_ts"] = four_days_ts
        daily_summary_older = {"last_rift_utc": (now_utc - datetime.timedelta(days=10)).isoformat()}
        tip = sb_tip._gen_rift_stale(detail, daily_summary_older, now_utc)
        self.assertIsNotNone(tip)
        self.assertIn("~4 ngày", tip["title"])


class TestPickTipsAndBriefing(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "ledger.db"
        self.conn = sb_ledger.init_db(self.db_path)
        self.catalog = [
            {
                "id": "tip_dng",
                "topic": "dungeons",
                "min_sb": 10,
                "max_sb": 300,
                "title": "Dungeon Tip",
                "body": "Dungeon body",
                "done_when": None,
                "verified": "2026-12-28",
                "source": "https://hypixelskyblock.minecraft.wiki/w/Dungeons",
            },
            {
                "id": "tip_min",
                "topic": "mining",
                "min_sb": 10,
                "max_sb": 300,
                "title": "Mining Tip",
                "body": "Mining body",
                "done_when": {"type": "hotm_gte", "tier": 7},
                "verified": "2026-12-28",
                "source": "https://hypixelskyblock.minecraft.wiki/w/Mining",
            },
            {
                "id": "tip_rift",
                "topic": "rift",
                "min_sb": 10,
                "max_sb": 300,
                "title": "Rift Tip",
                "body": "Rift body",
                "done_when": None,
                "verified": "2026-12-28",
                "source": "https://hypixelskyblock.minecraft.wiki/w/The_Rift",
            },
        ]

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def test_exclude_done_dismiss_cooldown_and_relaxation(self):
        ctx = {"detail": _sample_detail(sb_level=50, hotm_tier=7)}  # tip_min done_when is True!
        t0 = datetime.datetime(2026, 12, 1, 12, 0, 0, tzinfo=datetime.timezone.utc)
        t1 = t0 + datetime.timedelta(days=1)
        t2 = t0 + datetime.timedelta(days=2)

        # Dry run must NOT record shown_tips
        picked_dry = sb_tip.pick_tips(
            self.conn,
            "TestProfile",
            ctx,
            self.catalog,
            exclude_topics={"dungeons"},
            dry_run=True,
            now_utc=t0,
            rng=random.Random(1),
        )
        self.assertEqual([t["id"] for t in picked_dry], ["tip_rift"])
        self.assertEqual(sb_ledger.get_tip_states(self.conn, "TestProfile"), {})

        # Non-dry run records tip_rift; tip_min is suppressed by done_when; tip_dng excluded
        picked = sb_tip.pick_tips(
            self.conn,
            "TestProfile",
            ctx,
            self.catalog,
            exclude_topics={"dungeons"},
            dry_run=False,
            now_utc=t0,
            rng=random.Random(1),
        )
        self.assertEqual([t["id"] for t in picked], ["tip_rift"])
        states = sb_ledger.get_tip_states(self.conn, "TestProfile")
        self.assertEqual(states["tip_rift"]["shown_count"], 1)

        # Without exclude_topics, tip_dng is fresh while tip_rift is on 21-day cooldown
        picked2 = sb_tip.pick_tips(
            self.conn,
            "TestProfile",
            ctx,
            self.catalog,
            dry_run=False,
            now_utc=t1,
            rng=random.Random(1),
        )
        self.assertEqual([t["id"] for t in picked2], ["tip_dng"])

        # Now both tip_rift (t0) and tip_dng (t1) are on cooldown -> relax to oldest-shown (tip_rift)!
        picked3 = sb_tip.pick_tips(
            self.conn,
            "TestProfile",
            ctx,
            self.catalog,
            cooldown_days=21,
            dry_run=False,
            now_utc=t2,
            rng=random.Random(1),
        )
        self.assertEqual([t["id"] for t in picked3], ["tip_rift"])

        # Dismiss tip_rift -> even under cooldown relaxation, tip_rift is NEVER returned; tip_dng is oldest non-dismissed
        sb_ledger.dismiss_tip(self.conn, "TestProfile", "tip_rift", now_utc=t2)
        picked4 = sb_tip.pick_tips(
            self.conn,
            "TestProfile",
            ctx,
            self.catalog,
            cooldown_days=21,
            dry_run=True,
            now_utc=t2,
            rng=random.Random(1),
        )
        self.assertEqual([t["id"] for t in picked4], ["tip_dng"])

        # Exclude dungeons too -> nothing left (done_when, dismissed, and exclude_topics are NEVER relaxed)
        picked5 = sb_tip.pick_tips(
            self.conn,
            "TestProfile",
            ctx,
            self.catalog,
            exclude_topics={"dungeons"},
            cooldown_days=21,
            dry_run=True,
            now_utc=t2,
        )
        self.assertEqual(picked5, [])

        # Respect only_topic and min_sb/max_sb bounds when detail is present
        sb_ledger.reset_tip_history(self.conn, "TestProfile", include_dismissed=True)
        low_sb_ctx = {"detail": _sample_detail(sb_level=5, hotm_tier=1)}
        self.assertEqual(
            sb_tip.pick_tips(
                self.conn,
                "TestProfile",
                low_sb_ctx,
                self.catalog,
                only_topic="mining",
                dry_run=True,
                now_utc=t0,
            ),
            [],
        )
        picked_only = sb_tip.pick_tips(
            self.conn,
            "TestProfile",
            {"detail": _sample_detail(sb_level=50, hotm_tier=1)},
            self.catalog,
            only_topic="mining",
            dry_run=True,
            now_utc=t0,
        )
        self.assertEqual([t["id"] for t in picked_only], ["tip_min"])

    def test_format_tip_and_get_briefing_tip(self):
        ctx = {"detail": _sample_detail(sb_level=50, hotm_tier=4)}
        now = datetime.datetime(2026, 12, 28, 12, 0, tzinfo=datetime.timezone.utc)
        with mock.patch.object(sb_tip, "load_tips_catalog", return_value=self.catalog):
            tip = sb_tip.get_briefing_tip(
                self.conn,
                "TestProfile",
                ctx,
                exclude_topics={"dungeons", "mining"},
                dry_run=True,
                now_utc=now,
            )
        self.assertIsNotNone(tip)
        self.assertEqual(tip["id"], "tip_rift")
        self.assertEqual(
            sb_tip.format_tip(tip),
            "💡 Tip [tip_rift | rift]: Rift Tip — Rift body",
        )

    def test_stale_tip_age_and_is_tip_stale(self):
        self.assertEqual(sb_tip.TIP_STALE_DAYS, 60)
        now = datetime.datetime(2026, 12, 28, 12, 0, 0, tzinfo=datetime.timezone.utc)
        fresh_exact = {"id": "t1", "verified": "2026-10-29"}  # 60 days
        stale_one = {"id": "t2", "verified": "2026-10-28"}  # 61 days
        iso_ts = {"id": "t3", "verified": "2026-12-28T06:00:00Z"}
        missing = {"id": "t4"}
        malformed = {"id": "t5", "verified": "not-a-date"}
        non_str = {"id": "t6", "verified": 20261228}
        dynamic_tip = {"id": "dyn_1", "verified": "2020-01-01", "source": "dynamic"}
        local_tel_tip = {"id": "dyn_2", "verified": "2020-01-01", "dynamic": True, "source": "local_telemetry"}

        self.assertEqual(sb_tip.tip_age_days(fresh_exact, now_utc=now), 60)
        self.assertEqual(sb_tip.tip_age_days(stale_one, now_utc=now), 61)
        self.assertEqual(sb_tip.tip_age_days(iso_ts, now_utc=now), 0)
        self.assertIsNone(sb_tip.tip_age_days(missing, now_utc=now))
        self.assertIsNone(sb_tip.tip_age_days(malformed, now_utc=now))
        self.assertIsNone(sb_tip.tip_age_days(non_str, now_utc=now))

        self.assertFalse(sb_tip.is_tip_stale(fresh_exact, now_utc=now))
        self.assertTrue(sb_tip.is_tip_stale(stale_one, now_utc=now))
        self.assertFalse(sb_tip.is_tip_stale(iso_ts, now_utc=now))
        self.assertTrue(sb_tip.is_tip_stale(missing, now_utc=now))
        self.assertTrue(sb_tip.is_tip_stale(malformed, now_utc=now))
        self.assertFalse(sb_tip.is_tip_stale(dynamic_tip, now_utc=now))
        self.assertFalse(sb_tip.is_tip_stale(local_tel_tip, now_utc=now))

    def test_select_tip_prefers_fresh_and_falls_back_to_stale(self):
        now = datetime.datetime(2026, 12, 28, 12, 0, 0, tzinfo=datetime.timezone.utc)
        stale_tip = {
            "id": "tip_stale",
            "topic": "qol",
            "min_sb": 0,
            "max_sb": 500,
            "title": "Stale Tip",
            "body": "Old body",
            "done_when": None,
            "verified": "2026-01-01",
            "source": "https://hypixelskyblock.minecraft.wiki/w/Sacks",
        }
        fresh_tip = {
            "id": "tip_fresh",
            "topic": "qol",
            "min_sb": 0,
            "max_sb": 500,
            "title": "Fresh Tip",
            "body": "New body",
            "done_when": None,
            "verified": "2026-12-28",
            "source": "https://hypixelskyblock.minecraft.wiki/w/Sacks",
        }

        for seed in range(10):
            chosen = sb_tip.select_tip(
                self.conn,
                "TestProfile",
                {"detail": _sample_detail(sb_level=50)},
                [stale_tip, fresh_tip],
                dry_run=True,
                now_utc=now,
                rng=random.Random(seed),
            )
            self.assertIsNotNone(chosen)
            self.assertEqual(chosen["id"], "tip_fresh")
            self.assertFalse(chosen["stale"])
            self.assertEqual(chosen["verified"], "2026-12-28")

        only_stale_chosen = sb_tip.select_tip(
            self.conn,
            "TestProfile",
            {"detail": _sample_detail(sb_level=50)},
            [stale_tip],
            dry_run=True,
            now_utc=now,
            rng=random.Random(1),
        )
        self.assertIsNotNone(only_stale_chosen)
        self.assertEqual(only_stale_chosen["id"], "tip_stale")
        self.assertTrue(only_stale_chosen["stale"])
        self.assertEqual(only_stale_chosen["verified"], "2026-01-01")

    def test_format_tip_footer_stale_labels(self):
        stale_verified = {
            "id": "tip_stale",
            "topic": "qol",
            "title": "Stale Tip",
            "body": "Body",
            "verified": "2026-01-01",
            "stale": True,
        }
        stale_missing_date = {
            "id": "tip_missing",
            "topic": "qol",
            "title": "Missing Date",
            "body": "Body",
            "verified": None,
            "stale": True,
        }
        fresh_tip = {
            "id": "tip_fresh",
            "topic": "qol",
            "title": "Fresh Tip",
            "body": "Body",
            "verified": "2026-12-28",
            "stale": False,
        }
        self.assertIn("[cần kiểm chứng — verified 2026-01-01]", sb_tip.format_tip_footer(stale_verified))
        self.assertIn("[cần kiểm chứng — thiếu ngày verify]", sb_tip.format_tip_footer(stale_missing_date))
        fresh_rendered = sb_tip.format_tip_footer(fresh_tip)
        self.assertNotIn("cần kiểm chứng", fresh_rendered)
        self.assertEqual(fresh_rendered, sb_tip.format_tip(fresh_tip))


class TestCLI(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_root = Path(self._tmp.name)
        self.db_path = self.tmp_root / "ledger.db"
        self.cfg_path = self.tmp_root / "config.json"
        self.detail_path = self.tmp_root / "profile_detail.json"
        self.cfg_path.write_text(json.dumps({"profile_name": "TestProfile"}), encoding="utf-8")

    def tearDown(self):
        self._tmp.cleanup()

    def _run_cli(self, argv: list[str]) -> tuple[int, str]:
        buf = io.StringIO()
        with (
            mock.patch.object(sb_tip, "DB_PATH", self.db_path),
            mock.patch.object(sb_tip, "CONFIG_PATH", self.cfg_path),
            mock.patch.object(sb_tip, "DETAIL_PATH", self.detail_path),
            contextlib.redirect_stdout(buf),
        ):
            rc = sb_tip.main(argv)
        return rc, buf.getvalue()

    def test_cli_pick_offline_and_subcommands(self):
        # Offline degradation: profile_detail.json does NOT exist, mc_instance_dir absent
        rc, out = self._run_cli(["--exclude-topic", "dungeons,combat", "--dry-run", "--count", "1"])
        self.assertEqual(rc, 0)
        self.assertIn("💡 Tip [", out)
        self.assertNotIn("| dungeons]", out)
        self.assertNotIn("| combat]", out)

        # Pick with --topic mining (non-dry-run)
        rc, out = self._run_cli(["--topic", "mining", "--count", "1", "--cooldown-days", "21"])
        self.assertEqual(rc, 0)
        self.assertIn("| mining]:", out)

        # Dismiss and verify list hides by default, shows with --include-dismissed
        rc, out = self._run_cli(["dismiss", "mining_7_kings"])
        self.assertEqual(rc, 0)
        self.assertIn("mining_7_kings", out)

        rc, out_list = self._run_cli(["list"])
        self.assertEqual(rc, 0)
        self.assertNotIn("mining_7_kings", out_list)

        rc, out_list_all = self._run_cli(["list", "--include-dismissed"])
        self.assertEqual(rc, 0)
        self.assertIn("mining_7_kings", out_list_all)
        self.assertIn("DISMISSED", out_list_all)

        # Reset without --all keeps dismissed
        rc, _ = self._run_cli(["reset"])
        self.assertEqual(rc, 0)
        rc, out_list_after = self._run_cli(["list", "--include-dismissed"])
        self.assertEqual(rc, 0)
        self.assertIn("mining_7_kings", out_list_after)

        # Reset --all clears dismissed too
        rc, _ = self._run_cli(["reset", "--all"])
        self.assertEqual(rc, 0)
        rc, out_list_final = self._run_cli(["list"])
        self.assertEqual(rc, 0)
        self.assertIn("mining_7_kings", out_list_final)

    def test_build_tip_context_skips_network_when_shards_files_missing(self):
        inst_dir = self.tmp_root / "mc_instance"
        sbapi_dir = inst_dir / "config" / "skyblockapi"
        sbapi_dir.mkdir(parents=True, exist_ok=True)
        (sbapi_dir / "attribute_data.json").write_text(
            json.dumps(
                {
                    "@skyblockapi:data": {
                        "test-uuid": {
                            "TestProfile": {
                                "attribute:c1": {"owned": 3, "syphoned": 1, "rarity": "COMMON"}
                            }
                        }
                    }
                }
            ),
            encoding="utf-8",
        )
        self.cfg_path.write_text(
            json.dumps(
                {
                    "profile_name": "TestProfile",
                    "uuid": "test-uuid",
                    "mc_instance_dir": str(inst_dir),
                }
            ),
            encoding="utf-8",
        )
        fake_cache_dir = self.tmp_root / "empty_cache"
        fake_cache_dir.mkdir(parents=True, exist_ok=True)

        conn = sb_ledger.init_db(self.db_path)
        try:
            with (
                mock.patch.object(sb_tip.sb_prices, "CACHE_DIR", fake_cache_dir),
                mock.patch.object(
                    sb_tip.sb_prices,
                    "load_attribute_shards",
                    side_effect=AssertionError("Must not call load_attribute_shards without local or cached shards"),
                ),
            ):
                pname, ctx = sb_tip.build_tip_context(
                    conn,
                    config_path=self.cfg_path,
                    detail_path=self.detail_path,
                )
        finally:
            conn.close()

        self.assertEqual(pname, "TestProfile")
        self.assertEqual(ctx["shards_catalog"], {})
        self.assertIn("c1", ctx["attributes"])
        dyn = {t["id"] for t in sb_tip.generate_dynamic_tips(ctx)}
        self.assertIn("dyn_hunting_free_syphons", dyn)


if __name__ == "__main__":
    unittest.main()
