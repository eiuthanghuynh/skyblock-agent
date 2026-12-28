#!/usr/bin/env python3
"""Offline unit tests for tools/sb_rift_state.py (synthetic fixtures only)."""

import json
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest import mock

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import sb_lookup  # noqa: E402
import sb_rift_state  # noqa: E402


def _make_sample_hypixel_items() -> list[dict]:
    return [
        {
            "id": "CRUX_TALISMAN_1",
            "name": "§aCrux Talisman",
            "origin": "RIFT",
            "category": "ACCESSORY",
        },
        {
            "id": "CRUX_TALISMAN_2",
            "name": "§9Crux Ring",
            "origin": "RIFT",
            "category": "ACCESSORY",
        },
        {
            "id": "CRUX_TALISMAN_3",
            "name": "§5Crux Artifact",
            "origin": "RIFT",
            "category": "ACCESSORY",
        },
        {
            "id": "WARDING_TRINKET",
            "name": "§aWarding Trinket",
            "origin": "RIFT",
            "category": "ACCESSORY",
        },
        {
            "id": "RIFT_PRISM",
            "name": "§5Rift Prism",
            "origin": "RIFT",
            "category": "ACCESSORY",
            "rift_transferrable": True,
        },
        {
            "id": "TINY_DANCER",
            "name": "§9Tiny Dancer",
            "origin": "RIFT",
            "category": "ACCESSORY",
            "rift_transferrable": True,
        },
        {
            "id": "BLUETOOTH_RING",
            "name": "§9Bluetooth Ring",
            "origin": "RIFT",
            "category": "ACCESSORY",
            "rift_transferrable": True,
        },
        {
            "id": "VAMPIRE_DENTIST_RELIC",
            "name": "§5Vampire Dentist Relic",
            "origin": "RIFT",
            "category": "ACCESSORY",
            "rift_transferrable": True,
        },
        {
            "id": "IQ_POINT",
            "name": "§aIQ Point",
            "origin": "RIFT",
            "category": "ACCESSORY",
            "rift_transferrable": True,
        },
        {
            "id": "LEECH_SWORD",
            "name": "§dLeech Sword",
            "origin": "RIFT",
            "category": "SWORD",
        },
        {
            "id": "OVERWORLD_TALISMAN",
            "name": "§aOverworld Talisman",
            "category": "ACCESSORY",
        },
    ]


def _make_full_9_zone_guide() -> dict:
    """Synthetic 9-zone guide matching all 73 top-level entry slots."""
    return {
        "wyld_woods": [
            {"id": "rift_accessory_1", "name": "Craft the Crux Talisman", "description": "", "wiki": ""},
            {"id": "rift_boat_1", "name": "Reed's Boat: Powerful Glue", "description": "", "wiki": ""},
            {"id": "rift_bughunter", "name": "Help out Bughunter", "description": "", "wiki": ""},
            {"id": "rift_dead_cat_1", "name": "Montezuma's First", "description": "", "wiki": ""},
            {"id": "rift_dead_cat_2", "name": "Montezuma's Second", "description": "", "wiki": ""},
            {"id": "rift_eye_1", "name": "Eye: The Intruder", "description": "", "wiki": ""},
            {"id": "rift_inverted_sirius", "name": "Help Inverted Sirius", "description": "", "wiki": ""},
            {"id": "rift_jacquelle", "name": "Talk to Sad Jacquelle", "description": "", "wiki": ""},
            {"id": "rift_porhtal", "name": "Talk to Porhtal", "description": "", "wiki": ""},
            {"id": "rift_talk_to_enigma", "name": "Wear Enigma's Cloak", "description": "", "wiki": ""},
            {"id": "rift_threebrothers", "name": "Talk to the Threebrothers", "description": "", "wiki": ""},
            {"id": "rift_trafficker", "name": "Wear the Wyld Armor Set", "description": "", "wiki": ""},
            {"id": None, "name": "Enigma Souls", "description": "", "wiki": ""},
        ],
        "black_lagoon": [
            {"id": "rift_dead_cat_3", "name": "Montezuma's Third", "description": "", "wiki": ""},
            {"id": "rift_deadgehog_helmet", "name": "Slay Deadgehogs", "description": "", "wiki": ""},
            {"id": "rift_defeat_leech_supreme", "name": "Defeat the Leech Supreme", "description": "", "wiki": ""},
            {"id": "rift_eye_2", "name": "Eye: The Gillman", "description": "", "wiki": ""},
            {"id": "rift_reed", "name": "Talk to Reed", "description": "", "wiki": ""},
            {"id": None, "name": "Enigma Souls", "description": "", "wiki": ""},
        ],
        "west_village": [
            {"id": "rift_accessory_2", "name": "Craft the Crux Ring", "description": "", "wiki": ""},
            {"id": "rift_complete_mirrorverse", "name": "Complete the Mirrorverse", "description": "", "wiki": ""},
            {"id": "rift_complete_okron", "name": "Ward against the fireball", "description": "", "wiki": ""},
            {"id": "rift_dead_cat_4", "name": "Montezuma's Fourth", "description": "", "wiki": ""},
            {"id": "rift_disinfestor", "name": "Cleanup the Infested House", "description": "", "wiki": ""},
            {"id": "rift_unhinged_kloon", "name": "Hacking for dummies", "description": "", "wiki": ""},
            {"id": "rift_west_parkour", "name": "Gunther's Race", "description": "", "wiki": ""},
            {"id": None, "name": "Enigma Souls", "description": "", "wiki": ""},
        ],
        "dreadfarm": [
            {"id": "rift_accessory_3", "name": "Craft the Crux Artifact", "description": "", "wiki": ""},
            {"id": "rift_boat_2", "name": "Reed's Boat: Replacement Wood", "description": "", "wiki": ""},
            {"id": "rift_dead_cat_5", "name": "Montezuma's Fifth", "description": "", "wiki": ""},
            {"id": "rift_eye_3", "name": "Eye: The Baba Yaga", "description": "", "wiki": ""},
            {"id": "rift_shania", "name": "Harvest for Shania", "description": "", "wiki": ""},
            {"id": None, "name": "Enigma Souls", "description": "", "wiki": ""},
        ],
        "village_plaza": [
            {"id": "rift_accessory_4", "name": "Craft the Crux Relic", "description": "", "wiki": ""},
            {"id": "rift_barry", "name": "Barry, Premier Leader of Skyblock", "description": "", "wiki": ""},
            {"id": "rift_bid_shen", "name": "Shen Auctions", "description": "", "wiki": ""},
            {"id": "rift_boat_3", "name": "Reed's Boat: Tasty Provisions", "description": "", "wiki": ""},
            {"id": "rift_carrots", "name": "Cowboy Nick's Rabbits", "description": "", "wiki": ""},
            {"id": "rift_dead_cat_6", "name": "Montezuma's Sixth", "description": "", "wiki": ""},
            {"id": "rift_dead_cat_7", "name": "Montezuma's Seventh", "description": "", "wiki": ""},
            {"id": "rift_detective", "name": "Reverse-Murder Investigation", "description": "", "wiki": ""},
            {"id": "rift_eye_4", "name": "Eye: The Bankster", "description": "", "wiki": ""},
            {"id": "rift_seraphine", "name": "Seraphine's Horrible Face", "description": "", "wiki": ""},
            {"id": "rift_seymour", "name": "Fancy Sneakers", "description": "", "wiki": ""},
            {"id": None, "name": "Enigma Souls", "description": "", "wiki": ""},
        ],
        "living_cave": [
            {"id": "rift_accessory_5", "name": "Craft the Crux Heirloom", "description": "", "wiki": ""},
            {"id": "rift_boat_4", "name": "Reed's Boat: Living Anchor", "description": "", "wiki": ""},
            {"id": "rift_cave_1_craft_pickaxe", "name": "Craft Self-Recursive Pickaxe", "description": "", "wiki": ""},
            {"id": "rift_cave_2_juice_piece", "name": "Juice up an Armor Piece", "description": "", "wiki": ""},
            {"id": "rift_cave_3_max_suit", "name": "Max out your Suit", "description": "", "wiki": ""},
            {"id": "rift_cave_4_craft_timecharm", "name": "Craft the Living Timecharm", "description": "", "wiki": ""},
            {"id": "rift_cave_5_unlock_collection", "name": "Obtain a Living Metal Heart", "description": "", "wiki": ""},
            {"id": "rift_dead_cat_8", "name": "Montezuma's Eight", "description": "", "wiki": ""},
            {"id": None, "name": "Enigma Souls", "description": "", "wiki": ""},
        ],
        "colosseum": [
            {"id": "rift_boat_5", "name": "Reed's Boat: Powerful Glue", "description": "", "wiki": ""},
            {"id": "rift_defeat_bacte", "name": "Defeat Bacte", "description": "", "wiki": ""},
            {"id": "rift_eye_5", "name": "Eye: Gooey", "description": "", "wiki": ""},
            {"id": None, "name": "Enigma Souls", "description": "", "wiki": ""},
        ],
        "stillgore_chateau": [
            {"id": "rift_accessory_6", "name": "Craft the Crux Chronomicon", "description": "", "wiki": ""},
            {"id": "rift_dead_cat_9", "name": "Montezuma's Ninth", "description": "", "wiki": ""},
            {"id": "rift_eye_6", "name": "Eye: The Prince", "description": "", "wiki": ""},
            {"id": "rift_obtain_healing_melon", "name": "Obtain Healing Melon", "description": "", "wiki": ""},
            {"id": None, "name": "Enigma Souls", "description": "", "wiki": ""},
        ],
        "mountaintop": [
            {"id": "rift_accessory_7", "name": "Craft the Celestial Starstone", "description": "", "wiki": ""},
            {"id": "rift_eye_7", "name": "Eye: The 7th Sin", "description": "", "wiki": ""},
            {"id": "rift_find_shen", "name": "The Richest Man in the Multiverse", "description": "", "wiki": ""},
            {"id": "rift_mountain_close_breach", "name": "Close the Breach", "description": "", "wiki": ""},
            {"id": "rift_mountain_unlock_timite", "name": "Unlock Timite Collection", "description": "", "wiki": ""},
            {"id": "rift_mountain_wizardman_trials", "name": "Wizardman Trials", "description": "", "wiki": ""},
            {"id": "rift_reverse_murder_part_three", "name": "Third Reverse-Murder", "description": "", "wiki": ""},
            {"id": "rift_reverse_murder_part_two", "name": "Second Reverse-Murder", "description": "", "wiki": ""},
            {"id": None, "name": "Eleanor", "description": "", "wiki": ""},
            {"id": None, "name": "Enigma Souls", "description": "", "wiki": ""},
        ],
    }


class TestNormalizeAndCanonicalIds(unittest.TestCase):
    def test_normalize_soul_key_strips_accents_glyphs_and_punctuation(self):
        self.assertEqual(
            sb_rift_state.normalize_soul_key("§aLonely Ăvaeìkx \ue020"),
            sb_rift_state.normalize_soul_key("Lonely Ävaeìkx"),
        )
        self.assertEqual(
            sb_rift_state.normalize_soul_key("Rabbit in the Hat!"),
            "rabbit_in_the_hat",
        )
        self.assertEqual(
            sb_rift_state.normalize_soul_key("Ubik's Averages"),
            "ubiks_averages",
        )

    def test_canonical_guide_task_id_handles_explicit_and_null_ids(self):
        self.assertEqual(
            sb_rift_state.canonical_guide_task_id("wyld_woods", {"id": "rift_reed", "name": "Talk to Reed"}),
            "rift_reed",
        )
        self.assertEqual(
            sb_rift_state.canonical_guide_task_id("black_lagoon", {"id": None, "name": "Enigma Souls"}),
            "rift_enigma_souls_black_lagoon",
        )
        self.assertEqual(
            sb_rift_state.canonical_guide_task_id("mountaintop", {"id": None, "name": "Eleanor"}),
            "rift_mountaintop_eleanor",
        )


class TestLoadCachedHypixelItemsReadonly(unittest.TestCase):
    def test_reads_cached_file_only_and_never_calls_network(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache_dir = Path(tmp)
            with mock.patch("urllib.request.urlopen", side_effect=AssertionError("no network allowed")):
                self.assertEqual(sb_rift_state.load_cached_hypixel_items_readonly(cache_dir), [])
                items_path = cache_dir / "hypixel_items.json"
                items_path.write_text("{corrupt", encoding="utf-8")
                self.assertEqual(sb_rift_state.load_cached_hypixel_items_readonly(cache_dir), [])
                items_path.write_text(json.dumps({"items": _make_sample_hypixel_items()}), encoding="utf-8")
                loaded = sb_rift_state.load_cached_hypixel_items_readonly(cache_dir)
                self.assertEqual(len(loaded), len(_make_sample_hypixel_items()))


class TestExtractRiftAccessories(unittest.TestCase):
    def test_filters_skyblocker_dedups_tiers_excludes_transferrable_and_overworld(self):
        items = _make_sample_hypixel_items()
        skyblocker = {
            "accessories": [
                "CRUX_TALISMAN_1",
                "CRUX_TALISMAN_2",
                "WARDING_TRINKET",
                "RIFT_PRISM",
                "TINY_DANCER",
                "BLUETOOTH_RING",
                "VAMPIRE_DENTIST_RELIC",
                "IQ_POINT",
                "OVERWORLD_TALISMAN",
            ],
            "recombobulated": [],
            "errors": [],
        }
        detail = {
            "gear": {
                "talisman_bag": [{"id": "TINY_DANCER", "name": "Tiny Dancer"}],
                "inventory": [{"id": "WARDING_TRINKET", "name": "Warding Trinket"}],
                "ender_chest": [],
                "backpacks": {},
            },
            "rift": {
                # Future-proof API bag unconditionally includes items even if transferrable
                "accessories": [{"id": "BLUETOOTH_RING", "name": "Bluetooth Ring", "count": 1}],
                "inventory": [
                    {"id": "LEECH_SWORD", "name": "Leech Sword", "count": 1},
                    {"id": "CRUX_TALISMAN_3", "name": "Crux Artifact", "count": 1},
                ],
                "ender_chest": [],
            },
        }
        out = sb_rift_state.extract_rift_accessories(detail, skyblocker, items)
        by_id = {x["id"]: x for x in out}

        # Tiered family deduplication: CRUX_TALISMAN_1/2 collapsed into highest CRUX_TALISMAN_3
        self.assertNotIn("CRUX_TALISMAN_1", by_id)
        self.assertNotIn("CRUX_TALISMAN_2", by_id)
        self.assertIn("CRUX_TALISMAN_3", by_id)

        # WARDING_TRINKET was in Overworld gear.inventory -> excluded
        self.assertNotIn("WARDING_TRINKET", by_id)

        # Transferrable items from Skyblocker only -> excluded
        self.assertNotIn("RIFT_PRISM", by_id)
        self.assertNotIn("TINY_DANCER", by_id)
        self.assertNotIn("VAMPIRE_DENTIST_RELIC", by_id)
        self.assertNotIn("IQ_POINT", by_id)
        self.assertNotIn("OVERWORLD_TALISMAN", by_id)
        self.assertNotIn("LEECH_SWORD", by_id)

        # API rift.accessories item included unconditionally
        self.assertIn("BLUETOOTH_RING", by_id)

    def test_skyblocker_includes_non_transferrable_when_not_in_overworld(self):
        items = _make_sample_hypixel_items()
        skyblocker = {
            "accessories": ["CRUX_TALISMAN_1", "CRUX_TALISMAN_2", "WARDING_TRINKET", "RIFT_PRISM"],
            "recombobulated": [],
            "errors": [],
        }
        detail = {"gear": {"talisman_bag": [], "inventory": [], "ender_chest": [], "backpacks": {}}, "rift": {}}
        out = sb_rift_state.extract_rift_accessories(detail, skyblocker, items)
        ids = [x["id"] for x in out]
        self.assertEqual(sorted(ids), ["CRUX_TALISMAN_2", "WARDING_TRINKET"])
        self.assertTrue(all(x["source"] == "skyblocker_bag" for x in out))

        # If WARDING_TRINKET is stored in equipment_wardrobe, it is treated as Overworld and excluded
        detail_ew = {"gear": {"equipment_wardrobe": [{"id": "WARDING_TRINKET"}]}, "rift": {}}
        out_ew = sb_rift_state.extract_rift_accessories(detail_ew, skyblocker, items)
        self.assertEqual([x["id"] for x in out_ew], ["CRUX_TALISMAN_2"])


class TestEnigmaSoulsWikiParserAndLoader(unittest.TestCase):
    def test_parses_6_column_and_7_column_rows_and_strips_glyphs(self):
        wiki_html = """
        <h2>Locations</h2>
        <table>
          <tr><th>Name</th><th>Minimap</th><th>X</th><th>Y</th><th>Z</th><th>Location</th><th>Description</th></tr>
          <tr>
            <td>§aTough Bark</td><td></td><td>-14.5</td><td>91</td><td>94.5</td>
            <td>\ue020 The Bastion</td><td>Revealed after clicking a tree with 20 Muted Bark.</td>
          </tr>
          <tr>
            <td>Lonely Ăvaeìkx</td><td>[Map]</td><td>-33.5</td><td>66</td><td>-24.5</td>
            <td>\ue021 Lonely Terrace</td><td>Found on the terrace.</td>
          </tr>
        </table>
        """
        parsed = sb_rift_state.parse_enigma_souls_wiki_table(wiki_html)
        self.assertEqual(set(parsed.keys()), {"tough_bark", "lonely_avaeikx"})
        self.assertEqual(
            parsed["tough_bark"],
            {
                "name": "Tough Bark",
                "position": "-14.5:91:94.5",
                "location": "The Bastion",
                "guide": "Revealed after clicking a tree with 20 Muted Bark.",
            },
        )
        self.assertEqual(
            parsed["lonely_avaeikx"],
            {
                "name": "Lonely Ăvaeìkx",
                "position": "-33.5:66:-24.5",
                "location": "Lonely Terrace",
                "guide": "Found on the terrace.",
            },
        )

    def test_load_enigma_soul_guides_offline_never_calls_network(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache_dir = Path(tmp)
            with mock.patch("urllib.request.urlopen", side_effect=AssertionError("no network allowed")):
                self.assertEqual(
                    sb_rift_state.load_enigma_soul_guides(cache_dir=cache_dir, allow_network=False),
                    {},
                )

                # Now seed cached Wiki page via index.json + cache path
                payload = {
                    "title": "Enigma Souls",
                    "resolved_title": "Enigma Souls",
                    "page_url": "https://hypixelskyblock.minecraft.wiki/w/Enigma_Souls",
                    "sections_meta": [{"line": "Locations"}],
                    "html": (
                        "<h2>Locations</h2><table>"
                        "<tr><th>Name</th><th>X</th><th>Y</th><th>Z</th><th>Location</th><th>Description</th></tr>"
                        "<tr><td>Next to Enigma</td><td>-26.5</td><td>71</td><td>90.5</td>"
                        "<td>\ue020 Enigma's Crib</td><td>Located in the pool of water.</td></tr>"
                        "</table>"
                    ),
                    "fetched_at": time.time(),
                }
                cache_path = sb_lookup._wiki_cache_path(cache_dir, "Enigma Souls")
                cache_path.write_text(json.dumps(payload), encoding="utf-8")
                (cache_dir / "index.json").write_text(
                    json.dumps({"enigma souls": "Enigma Souls"}), encoding="utf-8"
                )

                loaded = sb_rift_state.load_enigma_soul_guides(
                    cache_dir=cache_dir, allow_network=False
                )
                self.assertIn("next_to_enigma", loaded)
                self.assertEqual(loaded["next_to_enigma"]["location"], "Enigma's Crib")

    def test_load_enigma_soul_guides_with_synthetic_fetcher_caches_for_offline_reuse(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache_dir = Path(tmp)
            calls = []

            def fake_fetcher(url: str):
                calls.append(url)
                if "action=opensearch" in url:
                    return ["Enigma Souls", ["Enigma Souls"], [""], [""]]
                return {
                    "parse": {
                        "title": "Enigma Souls",
                        "sections": [{"line": "Locations"}],
                        "text": {
                            "*": (
                                "<h2>Locations</h2><table>"
                                "<tr><th>Name</th><th>Minimap</th><th>X</th><th>Y</th><th>Z</th><th>Location</th><th>Description</th></tr>"
                                "<tr><td>Woods Flower Pot</td><td></td><td>-5.5</td><td>60</td><td>226.5</td>"
                                "<td>\ue020 The Bastion</td><td>At the end of a string of Flower Pots.</td></tr>"
                                "</table>"
                            )
                        },
                    }
                }

            guides = sb_rift_state.load_enigma_soul_guides(
                cache_dir=cache_dir, fetcher=fake_fetcher, allow_network=True
            )
            self.assertEqual(len(calls), 2)
            self.assertIn("woods_flower_pot", guides)

            with mock.patch("urllib.request.urlopen", side_effect=AssertionError("no network allowed")):
                cached = sb_rift_state.load_enigma_soul_guides(
                    cache_dir=cache_dir, allow_network=False
                )
                self.assertEqual(cached, guides)

    def test_preserves_duplicate_fleespook_variants_and_resolves_by_coord(self):
        wiki_html = """
        <h2>Locations</h2>
        <table>
          <tr><th>Name</th><th>Minimap</th><th>X</th><th>Y</th><th>Z</th><th>Location</th><th>Description</th></tr>
          <tr>
            <td>Fleespook</td><td></td><td>-26.5</td><td>89</td><td>136.5</td>
            <td>\ue020 Wyld Woods</td><td>Found inside the Wyld Woods hollow.</td>
          </tr>
          <tr>
            <td>Fleespook</td><td></td><td>22.5</td><td>208</td><td>-4.5</td>
            <td>\ue021 Mountaintop</td><td>Found at the end of the Time-Torn Isles.</td>
          </tr>
        </table>
        """
        parsed = sb_rift_state.parse_enigma_souls_wiki_table(wiki_html)
        self.assertIn("fleespook", parsed)
        self.assertEqual(len(parsed["fleespook"].get("variants") or []), 2)
        self.assertEqual(
            sb_rift_state.lookup_enigma_soul_guide(parsed, "Fleespook", "-27:89:136"),
            "Found inside the Wyld Woods hollow.",
        )
        self.assertEqual(
            sb_rift_state.lookup_enigma_soul_guide(parsed, "Fleespook", "22:208:-5"),
            "Found at the end of the Time-Torn Isles.",
        )
        self.assertEqual(
            sb_rift_state.lookup_enigma_soul_guide(parsed, "Fleespook"),
            "Found inside the Wyld Woods hollow.",
        )


class TestEvaluateRiftGuide(unittest.TestCase):
    def test_evaluates_all_9_zones_73_tasks_rules_and_override_precedence(self):
        guide = _make_full_9_zone_guide()
        enigma_areas = [
            {"area": "Wyld Woods", "total": 9, "found_count": 9, "missing_count": 0},
            {"area": "Black Lagoon", "total": 5, "found_count": 3, "missing_count": 2},
            {"area": "West Village", "total": 7, "found_count": 0, "missing_count": 7},
        ]
        detail = {
            "rift": {
                "bought_cloak": True,
                "found_cats": ["first", "third"],
                "secured_trophies": [{"type": "chicken_n_egg"}],
                "wyld_woods": {
                    "bughunter_step": 3,
                    "sirius_started_q_a": True,
                    "talked_threebrothers": ["threebrother_0", "threebrother_1"],
                },
                "zone_progress": {
                    "wither_cage": {"killed_eyes": ["wizard_tower", "fisherman_hut"]},
                    "village_plaza": {"barry_center": {"step": 1}, "cowboy": {}},
                    "mirrorverse": {"upside_down": True},
                },
                "inventory": [],
                "armor": [
                    {"id": "WYLD_BOOTS", "name": "Wyld Boots"},
                    {"id": "WYLD_LEGGINGS", "name": "Wyld Leggings"},
                ],
                "equipment": [],
                "ender_chest": [],
                "accessories": [],
            }
        }
        rift_accessories = [
            {"id": "CRUX_TALISMAN_2", "name": "Crux Ring", "count": 1, "source": "skyblocker_bag"},
            {"id": "WARDING_TRINKET", "name": "Warding Trinket", "count": 1, "source": "skyblocker_bag"},
        ]
        overrides = {
            ("guide", "rift_reed"): {"status": "done", "updated_utc": "2026-12-28T00:00:00Z"},
            ("guide", "rift_mountaintop_eleanor"): {"status": "done", "updated_utc": "2026-12-28T00:00:00Z"},
            # Auto-superseded because API proves first cat & mod proves CRUX_TALISMAN_2:
            ("guide", "rift_dead_cat_1"): {"status": "done", "updated_utc": "2026-12-28T00:00:00Z"},
            ("guide", "rift_accessory_1"): {"status": "done", "updated_utc": "2026-12-28T00:00:00Z"},
        }

        zones = sb_rift_state.evaluate_rift_guide(
            detail,
            guide,
            enigma_areas=enigma_areas,
            rift_accessories=rift_accessories,
            overrides=overrides,
        )
        self.assertEqual(len(zones), 9)
        tasks = {t["id"]: t for z in zones for t in z["tasks"]}
        self.assertEqual(len(tasks), 73)

        # Tiered accessories via mod
        self.assertEqual((tasks["rift_accessory_1"]["status"], tasks["rift_accessory_1"]["evidence"]), ("done", "mod"))
        self.assertEqual((tasks["rift_accessory_2"]["status"], tasks["rift_accessory_2"]["evidence"]), ("done", "mod"))
        self.assertEqual(tasks["rift_accessory_3"]["status"], "unknown")
        self.assertEqual(tasks["rift_accessory_7"]["status"], "unknown")

        # Cats
        self.assertEqual((tasks["rift_dead_cat_1"]["status"], tasks["rift_dead_cat_1"]["evidence"]), ("done", "api"))
        self.assertEqual((tasks["rift_dead_cat_3"]["status"], tasks["rift_dead_cat_3"]["evidence"]), ("done", "api"))
        self.assertEqual(tasks["rift_dead_cat_2"]["status"], "todo")
        self.assertEqual(tasks["rift_dead_cat_9"]["status"], "todo")

        # Eyes
        self.assertEqual((tasks["rift_eye_1"]["status"], tasks["rift_eye_1"]["evidence"]), ("done", "api"))
        self.assertEqual((tasks["rift_eye_2"]["status"], tasks["rift_eye_2"]["evidence"]), ("done", "api"))
        self.assertEqual(tasks["rift_eye_3"]["status"], "todo")
        self.assertEqual(tasks["rift_eye_7"]["status"], "todo")

        # Enigma Souls per zone
        self.assertEqual(tasks["rift_enigma_souls_wyld_woods"]["status"], "done")
        self.assertEqual(tasks["rift_enigma_souls_black_lagoon"]["status"], "in_progress")
        self.assertEqual(tasks["rift_enigma_souls_black_lagoon"]["note"], "3/5 souls")
        self.assertEqual(tasks["rift_enigma_souls_west_village"]["status"], "todo")
        self.assertEqual(tasks["rift_enigma_souls_dreadfarm"]["status"], "unknown")

        # Wyld Woods quests
        self.assertEqual(tasks["rift_talk_to_enigma"]["status"], "done")
        self.assertEqual(tasks["rift_bughunter"]["status"], "in_progress")
        self.assertEqual(tasks["rift_bughunter"]["note"], "step 3/6")
        self.assertEqual(tasks["rift_inverted_sirius"]["status"], "in_progress")
        self.assertEqual(tasks["rift_threebrothers"]["status"], "in_progress")
        self.assertEqual(tasks["rift_porhtal"]["status"], "done")
        self.assertEqual(tasks["rift_trafficker"]["status"], "in_progress")

        # Trophies & item-gated (chicken_n_egg does NOT complete Leech Supreme)
        self.assertEqual(tasks["rift_defeat_leech_supreme"]["status"], "todo")
        self.assertEqual(tasks["rift_complete_mirrorverse"]["status"], "in_progress")
        self.assertEqual(tasks["rift_cave_4_craft_timecharm"]["status"], "todo")
        self.assertEqual(tasks["rift_defeat_bacte"]["status"], "todo")
        self.assertEqual(tasks["rift_complete_okron"]["status"], "done")
        self.assertEqual(tasks["rift_deadgehog_helmet"]["status"], "unknown")
        self.assertEqual(tasks["rift_disinfestor"]["status"], "unknown")
        self.assertEqual(tasks["rift_cave_1_craft_pickaxe"]["status"], "unknown")

        # Plaza partial vs empty
        self.assertEqual(tasks["rift_barry"]["status"], "in_progress")
        self.assertEqual(tasks["rift_carrots"]["status"], "unknown")

        # Manual overrides on unverifiable tasks
        self.assertEqual((tasks["rift_reed"]["status"], tasks["rift_reed"]["evidence"]), ("done", "manual"))
        self.assertEqual(
            (tasks["rift_mountaintop_eleanor"]["status"], tasks["rift_mountaintop_eleanor"]["evidence"]),
            ("done", "manual"),
        )
        # found_cats non-empty proves Sad Jacquelle; unmarked unverifiable task stays unknown
        self.assertEqual((tasks["rift_jacquelle"]["status"], tasks["rift_jacquelle"]["evidence"]), ("done", "api"))
        self.assertEqual(tasks["rift_shania"]["status"], "unknown")

    def test_wyld_armor_0_vs_4_and_no_api_detail_degradation(self):
        guide = _make_full_9_zone_guide()
        # No API detail -> authoritative flags return unknown, not todo
        zones_no_api = sb_rift_state.evaluate_rift_guide(None, guide)
        tasks_no_api = {t["id"]: t for z in zones_no_api for t in z["tasks"]}
        self.assertEqual(tasks_no_api["rift_trafficker"]["status"], "unknown")
        self.assertEqual(tasks_no_api["rift_dead_cat_1"]["status"], "unknown")
        self.assertEqual(tasks_no_api["rift_eye_1"]["status"], "unknown")
        self.assertEqual(tasks_no_api["rift_talk_to_enigma"]["status"], "unknown")
        self.assertEqual(tasks_no_api["rift_porhtal"]["status"], "unknown")
        self.assertEqual(tasks_no_api["rift_defeat_leech_supreme"]["status"], "unknown")

        # Full 4/4 Wyld Armor + bughunter 6 + sirius done + 3 brothers + mirrorverse/bacte/living trophies
        detail_done = {
            "rift": {
                "bought_cloak": False,
                "secured_trophies": [
                    {"type": "mirrored"},
                    {"type": "lazy_living"},
                    {"type": "slime"},
                ],
                "wyld_woods": {
                    "bughunter_step": 6,
                    "sirius_completed_q_a": True,
                    "talked_threebrothers": ["a", "b", "c"],
                },
                "armor": [
                    {"id": "WYLD_HELMET"},
                    {"id": "WYLD_CHESTPLATE"},
                    {"id": "WYLD_LEGGINGS"},
                    {"id": "WYLD_BOOTS"},
                ],
                "inventory": [
                    {"id": "CRUX_TALISMAN_3"},
                    {"id": "NOT_DEADGEHOG_MASK"},
                    {"id": "DISINFESTOR_GLOVES"},
                    {"id": "SELF_RECURSIVE_PICKAXE"},
                ],
            }
        }
        zones_done = sb_rift_state.evaluate_rift_guide(detail_done, guide)
        tasks_done = {t["id"]: t for z in zones_done for t in z["tasks"]}
        self.assertEqual(tasks_done["rift_trafficker"]["status"], "done")
        self.assertEqual(tasks_done["rift_bughunter"]["status"], "done")
        self.assertEqual(tasks_done["rift_inverted_sirius"]["status"], "done")
        self.assertEqual(tasks_done["rift_threebrothers"]["status"], "done")
        self.assertEqual(tasks_done["rift_talk_to_enigma"]["status"], "todo")
        self.assertEqual(tasks_done["rift_porhtal"]["status"], "unknown")
        self.assertEqual(tasks_done["rift_complete_mirrorverse"]["status"], "done")
        self.assertEqual(tasks_done["rift_cave_4_craft_timecharm"]["status"], "done")
        self.assertEqual(tasks_done["rift_defeat_bacte"]["status"], "done")
        self.assertEqual((tasks_done["rift_accessory_3"]["status"], tasks_done["rift_accessory_3"]["evidence"]), ("done", "api"))
        self.assertEqual(tasks_done["rift_deadgehog_helmet"]["status"], "done")
        self.assertEqual(tasks_done["rift_disinfestor"]["status"], "done")
        self.assertEqual(tasks_done["rift_cave_1_craft_pickaxe"]["status"], "done")

    def test_leech_supreme_trophy_and_proof_items(self):
        guide = _make_full_9_zone_guide()

        def eval_leech(rift_payload: dict) -> tuple[str, str]:
            zones = sb_rift_state.evaluate_rift_guide({"rift": rift_payload}, guide)
            tasks = {t["id"]: t for z in zones for t in z["tasks"]}
            t = tasks["rift_defeat_leech_supreme"]
            return t["status"], t["evidence"]

        self.assertEqual(eval_leech({"secured_trophies": [{"type": "chicken_n_egg"}]}), ("todo", "api"))
        self.assertEqual(eval_leech({"secured_trophies": [{"type": "wyldly_supreme"}]}), ("done", "api"))
        self.assertEqual(eval_leech({"inventory": [{"id": "RIFT_TROPHY_WYLDLY_SUPREME"}]}), ("done", "api"))
        for proof_id in (
            "LEECH_SWORD",
            "SELF_RECURSIVE_PICKAXE",
            "ANTI_SENTIENT_PICKAXE",
            "EON_PICKAXE",
            "CHRONO_PICKAXE",
            "LEECH_SUPREME_FRAGMENT",
        ):
            self.assertEqual(eval_leech({"inventory": [{"id": proof_id}]}), ("done", "api"), msg=proof_id)

    def test_wyld_armor_upgrade_chains_4_slots(self):
        guide = _make_full_9_zone_guide()

        def eval_trafficker(armor_ids: list[str]) -> tuple[str, str, str]:
            zones = sb_rift_state.evaluate_rift_guide(
                {"rift": {"armor": [{"id": iid} for iid in armor_ids]}}, guide
            )
            tasks = {t["id"]: t for z in zones for t in z["tasks"]}
            t = tasks["rift_trafficker"]
            return t["status"], t["evidence"], t["note"]

        self.assertEqual(
            eval_trafficker(["NOT_DEADGEHOG_MASK", "WYLD_CHESTPLATE", "WYLD_LEGGINGS", "WYLD_BOOTS"]),
            ("done", "api", "4/4 pieces"),
        )
        self.assertEqual(
            eval_trafficker(["AGARICUS_CAP_CAP", "ETALPTSEHC_NORI", "CHICKEN_LEGGS", "GUNTHER_SNEAKERS"]),
            ("done", "api", "4/4 pieces"),
        )
        self.assertEqual(
            eval_trafficker(["WYLD_HELMET", "NOT_DEADGEHOG_MASK"]),
            ("in_progress", "api", "1/4 pieces"),
        )
        self.assertEqual(
            eval_trafficker(["VAMPIRE_WITCH_MASK"]),
            ("unknown", "", ""),
        )
        self.assertEqual(
            eval_trafficker(["ORANGE_CHESTPLATE"]),
            ("in_progress", "api", "1/4 pieces"),
        )
        self.assertEqual(
            eval_trafficker(["WYLD_HELMET", "ORANGE_CHESTPLATE", "WYLD_LEGGINGS", "WYLD_BOOTS"]),
            ("done", "api", "4/4 pieces"),
        )

    def test_porhtal_barry_jacquelle_and_manual_enigma_souls_evidence(self):
        guide = _make_full_9_zone_guide()
        enigma_areas = [
            {
                "area": "Wyld Woods",
                "total": 1,
                "found_count": 1,
                "missing_count": 0,
                "found_souls": [
                    {"name": "Tough Bark", "matched_api": False, "matched_skyblocker": False, "matched_manual": True}
                ],
            },
            {
                "area": "Black Lagoon",
                "total": 2,
                "found_count": 1,
                "missing_count": 1,
                "found_souls": [
                    {"name": "Tel Kar", "matched_api": False, "matched_skyblocker": False, "matched_manual": True}
                ],
            },
        ]
        detail = {
            "rift": {
                "secured_trophies": [{"type": "citizen"}],
                "montezuma_unlocked": True,
                "wyld_woods": {"talked_porhtal": True},
            }
        }
        zones = sb_rift_state.evaluate_rift_guide(detail, guide, enigma_areas=enigma_areas)
        tasks = {t["id"]: t for z in zones for t in z["tasks"]}
        self.assertEqual((tasks["rift_porhtal"]["status"], tasks["rift_porhtal"]["evidence"]), ("done", "api"))
        self.assertEqual((tasks["rift_barry"]["status"], tasks["rift_barry"]["evidence"]), ("done", "api"))
        self.assertEqual((tasks["rift_jacquelle"]["status"], tasks["rift_jacquelle"]["evidence"]), ("done", "api"))
        self.assertEqual(
            (tasks["rift_enigma_souls_wyld_woods"]["status"], tasks["rift_enigma_souls_wyld_woods"]["evidence"]),
            ("done", "manual"),
        )
        self.assertEqual(
            (tasks["rift_enigma_souls_black_lagoon"]["status"], tasks["rift_enigma_souls_black_lagoon"]["evidence"]),
            ("in_progress", "manual"),
        )

        # RIFT_TROPHY_CITIZEN item also completes rift_barry; empty flags leave jacquelle/porhtal unknown
        zones2 = sb_rift_state.evaluate_rift_guide(
            {"rift": {"inventory": [{"id": "RIFT_TROPHY_CITIZEN"}]}}, guide
        )
        tasks2 = {t["id"]: t for z in zones2 for t in z["tasks"]}
        self.assertEqual((tasks2["rift_barry"]["status"], tasks2["rift_barry"]["evidence"]), ("done", "api"))
        self.assertEqual(tasks2["rift_jacquelle"]["status"], "unknown")
        self.assertEqual(tasks2["rift_porhtal"]["status"], "unknown")

    def test_unnumbered_rift_accessory_upgrade_chain_deduplication(self):
        items = _make_sample_hypixel_items() + [
            {"id": "TWO_IQ_POINT", "name": "§92 IQ Point", "origin": "RIFT", "category": "ACCESSORY", "rift_transferrable": True},
            {"id": "BLOOD_DONOR_TALISMAN", "name": "§aBlood Donor Talisman", "origin": "RIFT", "category": "ACCESSORY", "rift_transferrable": True},
            {"id": "BLOOD_DONOR_RING", "name": "§9Blood Donor Ring", "origin": "RIFT", "category": "ACCESSORY", "rift_transferrable": True},
            {"id": "RING_OF_BROKEN_LOVE", "name": "§aRing of Broken Love", "origin": "RIFT", "category": "ACCESSORY"},
            {"id": "RING_OF_ETERNAL_LOVE", "name": "§5Ring of Eternal Love", "origin": "RIFT", "category": "ACCESSORY"},
        ]
        skyblocker = {
            "accessories": [
                "RING_OF_BROKEN_LOVE",
                "RING_OF_ETERNAL_LOVE",
            ],
            "recombobulated": [],
            "errors": [],
        }
        detail = {
            "gear": {"talisman_bag": [], "inventory": [], "ender_chest": [], "backpacks": {}},
            "rift": {
                "accessories": [
                    {"id": "IQ_POINT", "name": "IQ Point"},
                    {"id": "TWO_IQ_POINT", "name": "2 IQ Point"},
                    {"id": "BLOOD_DONOR_TALISMAN", "name": "Blood Donor Talisman"},
                    {"id": "BLOOD_DONOR_RING", "name": "Blood Donor Ring"},
                ],
                "inventory": [],
                "ender_chest": [],
            },
        }
        out = sb_rift_state.extract_rift_accessories(detail, skyblocker, items)
        ids = {x["id"] for x in out}
        self.assertEqual(ids, {"TWO_IQ_POINT", "BLOOD_DONOR_RING", "RING_OF_ETERNAL_LOVE"})

    def test_deadgehog_disinfestor_variants_and_all_9_missed_guide_tasks(self):
        guide = _make_full_9_zone_guide()

        # Deadgehog helmet upgrade variants
        for helm_id in ("NOT_DEADGEHOG_MASK", "AGARICUS_CAP_CAP", "ANTI_BITE_SCARF", "DETRANSFIGURED_MASK"):
            zones = sb_rift_state.evaluate_rift_guide({"rift": {"armor": [{"id": helm_id}]}}, guide)
            tasks = {t["id"]: t for z in zones for t in z["tasks"]}
            self.assertEqual(tasks["rift_deadgehog_helmet"]["status"], "done", msg=helm_id)

        # SHENS_RINGALIA proves both rift_disinfestor and rift_find_shen
        zones_shen = sb_rift_state.evaluate_rift_guide(
            {"rift": {"equipment": [{"id": "SHENS_RINGALIA"}]}},
            guide,
        )
        tasks_shen = {t["id"]: t for z in zones_shen for t in z["tasks"]}
        self.assertEqual(tasks_shen["rift_disinfestor"]["status"], "done")
        self.assertEqual(tasks_shen["rift_find_shen"]["status"], "done")

        # All 9 missed tasks via deterministic API/item signals
        detail_9 = {
            "collections": {
                "METAL_HEART": {"name": "Living Metal Heart", "amount": 2, "tier": 1, "max_tier": 5},
                "TIMITE": {"name": "Timite", "amount": 10, "tier": 1, "max_tier": 6},
            },
            "rift": {
                "secured_trophies": [{"type": "mountain"}],
                "armor": [
                    {"id": "DETRANSFIGURED_MASK"},
                    {"id": "CHICKEN_LEGGS"},
                    {"id": "GUNTHER_SNEAKERS"},
                ],
                "inventory": [
                    {"id": "JUICY_HEALING_MELON"},
                    {"id": "EXCEEDINGLY_COMFY_SNEAKERS"},
                ],
                "equipment": [{"id": "SHENS_RINGALIA"}],
            },
        }
        zones_9 = sb_rift_state.evaluate_rift_guide(detail_9, guide)
        tasks_9 = {t["id"]: t for z in zones_9 for t in z["tasks"]}
        for tid in (
            "rift_seraphine",
            "rift_cave_5_unlock_collection",
            "rift_mountain_unlock_timite",
            "rift_find_shen",
            "rift_obtain_healing_melon",
            "rift_reverse_murder_part_three",
            "rift_shania",
            "rift_seymour",
            "rift_west_parkour",
        ):
            self.assertEqual(tasks_9[tid]["status"], "done", msg=tid)

        # Without signals, none of the 9 falsely mark as done
        zones_empty = sb_rift_state.evaluate_rift_guide({"collections": {}, "rift": {}}, guide)
        tasks_empty = {t["id"]: t for z in zones_empty for t in z["tasks"]}
        for tid in (
            "rift_seraphine",
            "rift_cave_5_unlock_collection",
            "rift_mountain_unlock_timite",
            "rift_find_shen",
            "rift_obtain_healing_melon",
            "rift_reverse_murder_part_three",
            "rift_shania",
            "rift_seymour",
            "rift_west_parkour",
        ):
            self.assertNotEqual(tasks_empty[tid]["status"], "done", msg=tid)

        # Dict-valued zone_progress with completed=False must NOT falsely mark as done
        zones_false_dicts = sb_rift_state.evaluate_rift_guide(
            {
                "rift": {
                    "zone_progress": {
                        "dreadfarm": {"shania": {"completed": False}},
                        "village_plaza": {"seymour": {"completed": False}},
                        "west_village": {"gunther_race": {"completed": False}},
                        "mountaintop": {"found_shen": {"completed": False}},
                        "shen": {"completed": False},
                    }
                }
            },
            guide,
        )
        tasks_false = {t["id"]: t for z in zones_false_dicts for t in z["tasks"]}
        for tid in ("rift_shania", "rift_seymour", "rift_west_parkour", "rift_find_shen"):
            self.assertNotEqual(tasks_false[tid]["status"], "done", msg=tid)


if __name__ == "__main__":
    unittest.main()
