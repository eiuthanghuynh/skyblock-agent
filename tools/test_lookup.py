#!/usr/bin/env python3
"""Unit tests for sb_lookup.py (pet lookup, rendered wiki HTML, patch history, item pet-skin guard)."""

import argparse
import datetime
import io
import json
import os
import sys
import tempfile
import time
import unittest
import urllib.error
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

if sys.stdout is not None and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import sb_constants  # noqa: E402
import sb_lookup  # noqa: E402
import sb_prices  # noqa: E402


SAMPLE_PETNUMS = {
    "BABY_YETI": {
        "EPIC": {
            "1": {
                "otherNums": [1, 0.5, 0.2],
                "statNums": {"STRENGTH": 0.75, "FISHING_SPEED": 0.5},
            },
            "100": {
                "otherNums": [100, 50, 20],
                "statNums": {"STRENGTH": 75, "FISHING_SPEED": 50},
            },
        },
        "LEGENDARY": {
            "1": {
                "otherNums": [1, 0.5, 0.2, 0.1],
                "statNums": {"STRENGTH": 0.75, "FISHING_SPEED": 0.5, "SEA_CREATURE_CHANCE": 0.05},
            },
            "100": {
                "otherNums": [100, 50, 20, 10],
                "statNums": {"STRENGTH": 75, "FISHING_SPEED": 50, "SEA_CREATURE_CHANCE": 5},
            },
        },
    },
    "GOLDEN_DRAGON": {
        "LEGENDARY": {
            "1": {
                "otherNums": [5.05, 0.25, 2.5, 0.125, 126.2],
                "statNums": {"ATTACK_SPEED": 25.0, "STRENGTH": 25.0},
            },
            "100": {
                "otherNums": [10, 0.5, 5.0, 0.25, 250],
                "statNums": {"ATTACK_SPEED": 50.0, "STRENGTH": 50.0},
            },
            "stats_levelling_curve": "101:200:1",
        }
    },
}

SAMPLE_YETI_ITEM = {
    "internalname": "BABY_YETI;4",
    "displayname": "§7[Lvl {LVL}] §z§6Baby Yeti",
    "lore": [
        "§8Fishing Pet",
        "",
        "§7Strength: §c+{STRENGTH}",
        "§7Fishing Speed: §b+{FISHING_SPEED}",
        "§7Sea Creature Chance: §3+{SEA_CREATURE_CHANCE}%",
        "",
        "§6Yeti Fury",
        "§7Buffs the §6Yeti Sword §7by §a{0} §cDamage and reduces cooldown by §a{1}%§7.",
        "",
        "§6Cold Breeze",
        "§7Increases Combat & Fishing Stats by §a{2}% §7while on Jerry's Workshop.",
        "",
        "§6Frosty Familiarity",
        "§7Grants §b+{3} Magic Find §7against Winter Sea Creatures.",
        "§6§lLEGENDARY PET",
    ],
}

SAMPLE_GDRAG_ITEM = {
    "internalname": "GOLDEN_DRAGON;4",
    "displayname": "§7[Lvl {LVL}] §6Golden Dragon",
    "lore": [
        "§8Combat Pet",
        "§7Strength: §c+{STRENGTH}",
        "§7Bonus Attack Speed: §e+{ATTACK_SPEED}%",
        "§6Gold's Power",
        "§7Adds §c+{0} Strength §7to all golden weapons.",
    ],
}


class TestLookup(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.inst = self.root / "mc_instance"
        self.cache = self.root / "cache"
        (self.inst / "skyhanni" / "neurepo" / "constants").mkdir(parents=True, exist_ok=True)
        (self.inst / "skyhanni" / "neurepo" / "items").mkdir(parents=True, exist_ok=True)
        (self.inst / "skyhanni" / "neurepo" / "constants" / "petnums.json").write_text(
            json.dumps(SAMPLE_PETNUMS), encoding="utf-8"
        )
        (self.inst / "skyhanni" / "neurepo" / "items" / "BABY_YETI;4.json").write_text(
            json.dumps(SAMPLE_YETI_ITEM), encoding="utf-8"
        )
        (self.inst / "skyhanni" / "neurepo" / "items" / "GOLDEN_DRAGON;4.json").write_text(
            json.dumps(SAMPLE_GDRAG_ITEM), encoding="utf-8"
        )

    def tearDown(self):
        self._tmp.cleanup()

    def test_clean_wiki_html_strips_noise_and_preserves_tables_and_lists(self):
        html = """
        <div class="mw-parser-output">
          <style>.mw-table { color: red; }</style>
          <script>alert('xss');</script>
          <h2>Tier 2</h2>
          <p>Quick Forge reduces forge time.<sup class="reference">[1]</sup></p>
          <table class="wikitable">
            <tr><th>Perk</th><th>Max Level</th><th>Effect</th></tr>
            <tr><td>Quick Forge</td><td>20</td><td>-30% Forge Time</td></tr>
          </table>
          <ul><li>Costs Mithril Powder</li><li>Unlocked at HOTM 2</li></ul>
          <div class="navbox"><table><tr><td>Navbox Junk</td></tr></table></div>
        </div>
        """
        cleaned = sb_lookup.clean_wiki_html(html)
        self.assertNotIn("color: red", cleaned)
        self.assertNotIn("alert", cleaned)
        self.assertNotIn("[1]", cleaned)
        self.assertNotIn("Navbox Junk", cleaned)
        self.assertIn("Quick Forge | 20 | -30% Forge Time", cleaned)
        self.assertIn("- Costs Mithril Powder", cleaned)

    def test_clean_wiki_html_nested_tables_and_void_tags_in_skipped_navbox(self):
        nested_html = """
        <div class="mw-parser-output">
          <table class="wikitable">
            <tr>
              <th>0.24.3</th>
              <td>Reworked perks: <table><tr><td>Yeti Fury</td><td>+100 DMG</td></tr></table> Done.</td>
            </tr>
            <tr>
              <th>0.27.3</th>
              <td>Drop chance increased.</td>
            </tr>
          </table>
          <div class="navbox">
            <table><colgroup><col class="w1"><col class="w2"></colgroup><tr><td>Hidden Nav</td></tr></table>
          </div>
          <p>After Navbox Visible Text</p>
        </div>
        """
        cleaned = sb_lookup.clean_wiki_html(nested_html)
        self.assertNotIn("Hidden Nav", cleaned)
        self.assertIn("After Navbox Visible Text", cleaned)
        rows = sb_lookup.parse_wiki_history_rows(nested_html)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0][0], "0.24.3")
        self.assertIn("Reworked perks:", rows[0][1])
        self.assertIn("Yeti Fury", rows[0][1])
        self.assertIn("Done.", rows[0][1])
        self.assertEqual(rows[1], ("0.27.3", "Drop chance increased."))

    def test_parse_wiki_history_rows_extracts_entries_and_flags_recent_reworks(self):
        html = """
        <div class="mw-parser-output">
          <table class="wikitable">
            <tr><th colspan="3">SkyBlock Beta</th></tr>
            <tr><th>0.7.8</th><td>Added Baby Yeti Pet.</td></tr>
            <tr><th>2022/Feb 2</th><td>Changed Ice Shields scaling.</td></tr>
            <tr><th>0.24.3</th><td>Reworked Baby Yeti Pet perks.</td></tr>
            <tr><th>2026/Mar 23</th><td>Added Mythic Baby Yeti Pet.</td></tr>
          </table>
        </div>
        """
        rows = sb_lookup.parse_wiki_history_rows(html)
        self.assertEqual(len(rows), 4)
        self.assertEqual(rows[-2], ("0.24.3", "Reworked Baby Yeti Pet perks."))
        self.assertEqual(rows[-1], ("2026/Mar 23", "Added Mythic Baby Yeti Pet."))

        # Run cmd_history via mocked wiki fetches
        def fake_fetch(url: str, timeout: int = 15):
            if "action=opensearch" in url:
                return ["Baby Yeti Pet", ["Baby Yeti Pet"], [""], ["https://hypixelskyblock.minecraft.wiki/w/Baby_Yeti_Pet"]]
            if "prop=sections" in url:
                return {"parse": {"title": "Baby Yeti Pet", "sections": [{"index": "7", "line": "History"}]}}
            if "prop=text" in url:
                return {"parse": {"text": {"*": html}}}
            raise AssertionError(f"Unexpected URL: {url}")

        buf = io.StringIO()
        with mock.patch.object(sb_lookup, "fetch_json", side_effect=fake_fetch):
            with redirect_stdout(buf):
                sb_lookup.cmd_history(argparse.Namespace(query=["Baby", "Yeti", "Pet"], limit=3))
        out = buf.getvalue()
        self.assertIn("[RECENT REWORK/CHANGE]", out)
        self.assertIn("0.24.3", out)
        self.assertIn("2026/Mar 23", out)

    def test_interpolate_pet_numbers_and_format_lore_including_gdrag_and_chroma(self):
        lvl, stats, others = sb_lookup.interpolate_pet_numbers(SAMPLE_PETNUMS["BABY_YETI"], "LEGENDARY", 100)
        self.assertEqual(lvl, 100)
        self.assertEqual(stats["STRENGTH"], 75)
        self.assertEqual(others, [100, 50, 20, 10])

        lvl50, stats50, others50 = sb_lookup.interpolate_pet_numbers(SAMPLE_PETNUMS["BABY_YETI"], "LEGENDARY", 50)
        self.assertEqual(lvl50, 50)
        self.assertAlmostEqual(stats50["STRENGTH"], 37.5, places=1)
        self.assertAlmostEqual(others50[0], 50.0, places=1)

        # Golden Dragon defaults to Lv 200 (101:200:1 curve) when level is None
        glvl, gstats, gothers = sb_lookup.interpolate_pet_numbers(SAMPLE_PETNUMS["GOLDEN_DRAGON"], "LEGENDARY", None)
        self.assertEqual(glvl, 200)
        self.assertEqual(gstats["STRENGTH"], 50.0)
        self.assertEqual(gothers[0], 10)

        formatted = sb_lookup.format_pet_lore(SAMPLE_YETI_ITEM["lore"], lvl, stats, others)
        joined = "\n".join(formatted)
        self.assertIn("Strength: +75", joined)
        self.assertIn("Buffs the Yeti Sword by 100 Damage and reduces cooldown by 50%.", joined)
        self.assertIn("while on Jerry's Workshop.", joined)
        self.assertNotIn("§", sb_lookup.strip_mc_colors(SAMPLE_YETI_ITEM["displayname"]))

    def test_cmd_pet_offline_default_and_live_ah_price_flag(self):
        buf_offline = io.StringIO()
        with mock.patch.object(sb_lookup.mc_local, "get_mc_instance_dir", return_value=self.inst), \
             mock.patch.object(sb_lookup.sb_prices, "load_market_prices") as m_prices:
            with redirect_stdout(buf_offline):
                sb_lookup.cmd_pet(
                    argparse.Namespace(query=["Baby", "Yeti"], rarity="LEGENDARY", level=100, price=False, refresh=False)
                )
        m_prices.assert_not_called()
        out_off = buf_offline.getvalue()
        self.assertIn("[Verified | NEU Pet Repo + petnums.json", out_off)
        self.assertIn("Baby Yeti", out_off)
        self.assertIn("Yeti Fury", out_off)
        self.assertIn("Cold Breeze", out_off)

        fake_prices = sb_prices.MarketPrices(
            ah_pets={
                "BABY_YETI;4": {
                    "any": {"lowest": 15_000_000.0, "second_lowest": 16_000_000.0, "count": 5},
                    "lvl1": {"lowest": 15_000_000.0, "second_lowest": 16_000_000.0, "count": 2},
                    "max": {"lowest": 24_000_000.0, "second_lowest": None, "count": 1},
                }
            }
        )
        buf_price = io.StringIO()
        with mock.patch.object(sb_lookup.mc_local, "get_mc_instance_dir", return_value=self.inst), \
             mock.patch.object(sb_lookup.sb_prices, "load_market_prices", return_value=fake_prices) as m_prices2:
            with redirect_stdout(buf_price):
                sb_lookup.cmd_pet(
                    argparse.Namespace(query=["Baby", "Yeti"], rarity="LEGENDARY", level=100, price=True, refresh=False)
                )
        m_prices2.assert_called_once()
        out_price = buf_price.getvalue()
        self.assertIn("Live AH (LEGENDARY)", out_price)
        self.assertIn("Lvl 1 LBIN=15.00M", out_price)
        self.assertIn("Max Lvl (100) LBIN=24.00M", out_price)

    def test_cmd_item_redirects_pet_skin_mismatch_to_real_pet(self):
        fake_items_resp = {
            "items": [
                {
                    "id": "PET_SKIN_YETI_GROWN_UP",
                    "name": "Grown-up Baby Yeti",
                    "tier": "EPIC",
                    "category": "COSMETIC",
                }
            ]
        }
        buf = io.StringIO()
        with mock.patch.object(sb_lookup, "load_cached_json", return_value=fake_items_resp), \
             mock.patch.object(sb_lookup.mc_local, "get_mc_instance_dir", return_value=self.inst):
            with redirect_stdout(buf):
                sb_lookup.cmd_item(argparse.Namespace(query=["Baby", "Yeti"]))
        out = buf.getvalue()
        self.assertIn("Pet detected", out)
        self.assertIn("Yeti Fury", out)
        self.assertIn("Cold Breeze", out)

    def test_parse_wiki_sections_splits_headings_skips_noise_and_extracts_body_links(self):
        html = """
        <div class="mw-parser-output">
          <p>The <a href="/w/Rift_Dimension">Rift Dimension</a> is an alternate world.
             Self link: <a href="/w/Sample_Zone">Sample Zone</a>.
             Asset: <a href="/w/File:Example.png">Image</a>,
             <a href="/w/Category:Zones">Zones</a>,
             <a href="/w/Special:Search">Search</a>,
             <a href="/w/Template:ZoneBox">Tpl</a>,
             <a href="/w/Rift_Motes%27s_Guide#Details">Motes Guide</a>.
          </p>
          <div id="toc" class="toc">
            <div class="toctitle"><h2>Contents</h2></div>
            <ul><li><a href="#Features">1 Features</a></li></ul>
          </div>
          <div class="mw-heading mw-heading2">
            <h2 id="Features">Features</h2>
            <span class="mw-editsection"><a href="/w/index.php?title=Sample_Zone&action=edit">edit</a></span>
          </div>
          <p>Contains <a href="/w/Timecharm">Timecharm</a>.<sup class="reference"><a href="/w/Cite_Note">[1]</a></sup></p>
          <table class="wikitable">
            <tr><th>Zone</th><th>Info</th></tr>
            <tr><td>Alpha</td><td>Nested: <table><tr><td>Beta</td><td><a href="/w/Enigma_Soul">Enigma Soul</a></td></tr></table></td></tr>
          </table>
          <h2>Dialogue</h2>
          <p>NPC says hello near <a href="/w/Plaza_Portal">Plaza Portal</a>.</p>
          <h2>History</h2>
          <p>Added in 0.19.</p>
          <div class="navbox">
            <table><tr><td><a href="/w/Navbox_Target">Navbox Target</a></td></tr></table>
          </div>
        </div>
        """
        sections, all_links = sb_lookup.parse_wiki_sections(html, page_title="Sample Zone")
        titles = [s["title"] for s in sections]
        self.assertEqual(titles, ["Intro", "Features", "Dialogue", "History"])
        self.assertNotIn("Contents", titles)

        intro = sections[0]
        self.assertIn("Rift Dimension", intro["links"])
        self.assertIn("Rift Motes's Guide", intro["links"])
        self.assertNotIn("Sample Zone", intro["links"])
        for bad in ("File:Example.png", "Category:Zones", "Special:Search", "Template:ZoneBox"):
            self.assertNotIn(bad, intro["links"])

        features = sections[1]
        self.assertIn("Alpha | Nested: Beta / Enigma Soul", features["text"])
        self.assertNotIn("[1]", features["text"])
        self.assertNotIn("edit", features["text"].lower())
        self.assertEqual(features["links"], ["Timecharm", "Enigma Soul"])

        self.assertNotIn("Navbox Target", all_links)
        self.assertNotIn("Cite Note", all_links)
        self.assertEqual(
            all_links,
            ["Rift Dimension", "Rift Motes's Guide", "Timecharm", "Enigma Soul", "Plaza Portal"],
        )

    def test_resolve_and_load_wiki_page_caches_recovers_corrupt_and_expires(self):
        wiki_cache = self.cache / "wiki"
        sample_html = "<p>Intro text with <a href='/w/Timecharm'>Timecharm</a>.</p><h2>Features</h2><p>Zone features.</p>"
        calls = []

        def fake_fetcher(url: str):
            calls.append(url)
            if "action=opensearch" in url:
                return ["sample", ["Sample Zone"], [""], ["https://hypixelskyblock.minecraft.wiki/w/Sample_Zone"]]
            if "action=parse" in url:
                return {
                    "parse": {
                        "title": "Sample Zone",
                        "sections": [{"index": "1", "line": "Features"}],
                        "text": {"*": sample_html},
                    }
                }
            raise AssertionError(f"Unexpected URL: {url}")

        # 1. Cold fetch -> cache MISS
        p1, hit1 = sb_lookup.resolve_and_load_wiki_page(
            "Sample Zone", cache_dir=wiki_cache, fetcher=fake_fetcher
        )
        self.assertFalse(hit1)
        self.assertIsNotNone(p1)
        self.assertEqual(p1["resolved_title"], "Sample Zone")
        self.assertEqual(len(calls), 2)
        self.assertTrue((wiki_cache / "index.json").is_file())

        # 2. Warm fetch -> cache HIT with 0 HTTP calls
        p2, hit2 = sb_lookup.resolve_and_load_wiki_page(
            "  sample   zone ", cache_dir=wiki_cache, fetcher=fake_fetcher
        )
        self.assertTrue(hit2)
        self.assertEqual(p2["html"], sample_html)
        self.assertEqual(len(calls), 2)

        # 3. refresh=True forces fresh fetch -> cache MISS
        p3, hit3 = sb_lookup.resolve_and_load_wiki_page(
            "Sample Zone", cache_dir=wiki_cache, refresh=True, fetcher=fake_fetcher
        )
        self.assertFalse(hit3)
        self.assertEqual(len(calls), 4)

        # 4. Corrupt page JSON recovers cleanly
        page_files = [p for p in wiki_cache.glob("*.json") if p.name != "index.json"]
        self.assertEqual(len(page_files), 1)
        page_files[0].write_text("{corrupt-json", encoding="utf-8")
        p4, hit4 = sb_lookup.resolve_and_load_wiki_page(
            "Sample Zone", cache_dir=wiki_cache, fetcher=fake_fetcher
        )
        self.assertFalse(hit4)
        self.assertEqual(p4["resolved_title"], "Sample Zone")
        self.assertEqual(len(calls), 6)

        # 5. Corrupt index.json recovers cleanly
        (wiki_cache / "index.json").write_text("{bad-index", encoding="utf-8")
        p5, hit5 = sb_lookup.resolve_and_load_wiki_page(
            "Sample Zone", cache_dir=wiki_cache, fetcher=fake_fetcher
        )
        self.assertFalse(hit5)
        self.assertEqual(p5["resolved_title"], "Sample Zone")
        self.assertEqual(len(calls), 8)

        # 6. Expired cache (ttl_seconds=0) triggers fresh fetch
        p6, hit6 = sb_lookup.resolve_and_load_wiki_page(
            "Sample Zone", cache_dir=wiki_cache, ttl_seconds=0, fetcher=fake_fetcher
        )
        self.assertFalse(hit6)
        self.assertEqual(len(calls), 10)

    def test_cmd_wiki_modes_observability_and_defaults(self):
        wiki_cache = self.cache / "wiki"
        html = """
        <div class="mw-parser-output">
          <p>Intro summary mentioning <a href="/w/Rift_Motes">Rift Motes</a>.</p>
          <h2>Features</h2>
          <p>Main features with <a href="/w/Timecharm">Timecharm</a>.</p>
          <h2>Dialogue</h2>
          <p>NPC dialogue line with <a href="/w/Dialogue_Link">Dialogue Link</a>.</p>
          <h2>History</h2>
          <p>Added in 0.19.</p>
          <h2>Navigation</h2>
          <div class="navbox"><a href="/w/Nav_Only">Nav Only</a></div>
        </div>
        """

        def fake_fetch(url: str, timeout: int = 15):
            if "action=opensearch" in url:
                return ["Sample Zone", ["Sample Zone"], [""], ["https://hypixelskyblock.minecraft.wiki/w/Sample_Zone"]]
            if "action=parse" in url:
                return {
                    "parse": {
                        "title": "Sample Zone",
                        "sections": [
                            {"index": "1", "line": "Features"},
                            {"index": "2", "line": "Dialogue"},
                            {"index": "3", "line": "History"},
                            {"index": "4", "line": "Navigation"},
                        ],
                        "text": {"*": html},
                    }
                }
            raise AssertionError(f"Unexpected URL: {url}")

        with mock.patch.object(sb_lookup, "WIKI_CACHE_DIR", wiki_cache), \
             mock.patch.object(sb_lookup, "fetch_json", side_effect=fake_fetch):
            # Default intro mode -> MISS
            buf_intro = io.StringIO()
            with redirect_stdout(buf_intro):
                sb_lookup.cmd_wiki(
                    argparse.Namespace(query=["Sample", "Zone"], full=False, include_dialogue=False, section=None, chars=None, refresh=False)
                )
            out_intro = buf_intro.getvalue()
            self.assertIn("cache: MISS", out_intro)
            self.assertIn("Intro summary mentioning Rift Motes.", out_intro)
            self.assertNotIn("NPC dialogue line", out_intro)

            # --full mode -> HIT, skips History/Navigation/Dialogue
            buf_full = io.StringIO()
            with redirect_stdout(buf_full):
                sb_lookup.cmd_wiki(
                    argparse.Namespace(query=["Sample", "Zone"], full=True, include_dialogue=False, section=None, chars=None, refresh=False)
                )
            out_full = buf_full.getvalue()
            self.assertIn("cache: HIT", out_full)
            self.assertIn("Sections read: Intro, Features", out_full)
            self.assertIn("Skipped: Dialogue, History, Navigation", out_full)
            self.assertIn("Linked pages (2): Rift Motes, Timecharm", out_full)
            self.assertNotIn("NPC dialogue line", out_full)

            # --full --include-dialogue -> includes Dialogue
            buf_dlg = io.StringIO()
            with redirect_stdout(buf_dlg):
                sb_lookup.cmd_wiki(
                    argparse.Namespace(query=["Sample", "Zone"], full=True, include_dialogue=True, section=None, chars=None, refresh=False)
                )
            out_dlg = buf_dlg.getvalue()
            self.assertIn("Sections read: Intro, Features, Dialogue", out_dlg)
            self.assertIn("NPC dialogue line", out_dlg)
            self.assertIn("Dialogue Link", out_dlg)

            # --section Features -> renders matching section + Linked pages
            buf_sec = io.StringIO()
            with redirect_stdout(buf_sec):
                sb_lookup.cmd_wiki(
                    argparse.Namespace(query=["Sample", "Zone"], full=False, include_dialogue=False, section="Features", chars=None, refresh=False)
                )
            out_sec = buf_sec.getvalue()
            self.assertIn("Sections read: Features", out_sec)
            self.assertIn("Main features with Timecharm.", out_sec)
            self.assertIn("Linked pages (1): Timecharm", out_sec)

            # Default --chars truncation: 1600 for intro vs 6000 for --full
            long_intro = "A" * 2000
            long_feat = "B" * 4500
            long_html = f"<p>{long_intro}</p><h2>Features</h2><p>{long_feat}</p>"
            with mock.patch.object(
                sb_lookup,
                "resolve_and_load_wiki_page",
                return_value=(
                    {
                        "title": "Long Page",
                        "resolved_title": "Long Page",
                        "page_url": "https://hypixelskyblock.minecraft.wiki/w/Long_Page",
                        "sections_meta": [],
                        "html": long_html,
                        "fetched_at": 1766500000.0,
                    },
                    True,
                ),
            ):
                buf_short = io.StringIO()
                with redirect_stdout(buf_short):
                    sb_lookup.cmd_wiki(
                        argparse.Namespace(query=["Long", "Page"], full=False, include_dialogue=False, section=None, chars=None, refresh=False)
                    )
                self.assertIn("[truncated at 1600 chars;", buf_short.getvalue())

                buf_long = io.StringIO()
                with redirect_stdout(buf_long):
                    sb_lookup.cmd_wiki(
                        argparse.Namespace(query=["Long", "Page"], full=True, include_dialogue=False, section=None, chars=None, refresh=False)
                    )
                self.assertIn("[truncated at 6000 chars;", buf_long.getvalue())

    def test_cmd_rift_guide_zone_query_and_empty_catalog(self):
        guide_data = {
            "wyld_woods": [
                {
                    "id": "SYNTH_W_1",
                    "name": "Alpha Task",
                    "description": "Collect synthetic petals",
                    "wiki": "https://hypixelskyblock.minecraft.wiki/w/Wyld_Woods",
                }
            ],
            "black_lagoon": [
                {
                    "id": "SYNTH_L_1",
                    "name": "Beta Objective",
                    "description": "Visit the synthetic dock",
                    "wiki": "https://hypixelskyblock.minecraft.wiki/w/Black_Lagoon",
                },
                {
                    "id": "SYNTH_L_2",
                    "name": "Gamma Objective",
                    "description": "Find the hidden emblem",
                    "wiki": "https://hypixelskyblock.minecraft.wiki/w/Black_Lagoon",
                },
            ],
        }

        with mock.patch.object(sb_lookup.mc_local, "get_mc_instance_dir", return_value=self.inst), \
             mock.patch.object(sb_lookup.sb_prices, "load_rift_guide", return_value=guide_data):
            buf1 = io.StringIO()
            with redirect_stdout(buf1):
                sb_lookup.cmd_rift_guide(
                    argparse.Namespace(zone="Black Lagoon", query=None, refresh=False)
                )
            out1 = buf1.getvalue()
            self.assertIn("Black Lagoon (black_lagoon)", out1)
            self.assertIn("Beta Objective", out1)
            self.assertNotIn("Alpha Task", out1)

            buf2 = io.StringIO()
            with redirect_stdout(buf2):
                sb_lookup.cmd_rift_guide(
                    argparse.Namespace(zone="lagoon", query="emblem", refresh=False)
                )
            out2 = buf2.getvalue()
            self.assertIn("Gamma Objective", out2)
            self.assertNotIn("Beta Objective", out2)

        with mock.patch.object(sb_lookup.mc_local, "get_mc_instance_dir", return_value=self.inst), \
             mock.patch.object(sb_lookup.sb_prices, "load_rift_guide", return_value={}):
            buf_empty = io.StringIO()
            with redirect_stdout(buf_empty):
                sb_lookup.cmd_rift_guide(
                    argparse.Namespace(zone=None, query=None, refresh=False)
                )
            self.assertIn("empty or unavailable", buf_empty.getvalue().lower())

    def _write_sample_tips_and_cache(self, now_utc: datetime.datetime | None = None):
        cat_path = self.root / "tips_catalog.json"
        tips = [
            {
                "id": "tip_fresh",
                "topic": "mining",
                "title": "Fresh tip",
                "body": "Fresh body",
                "verified": "2026-03-15",
                "source": "https://hypixelskyblock.minecraft.wiki/w/Mining",
            },
            {
                "id": "tip_stale",
                "topic": "farming",
                "title": "Old tip",
                "body": "Old body",
                "verified": "2025-12-01",
                "source": "https://hypixelskyblock.minecraft.wiki/w/Farming",
            },
            {
                "id": "tip_no_source",
                "topic": "qol",
                "title": "No source tip",
                "body": "Missing source",
                "verified": "2026-03-20",
            },
        ]
        cat_path.write_text(json.dumps(tips), encoding="utf-8")

        wiki_cache = self.cache / "wiki"
        wiki_cache.mkdir(parents=True, exist_ok=True)
        (wiki_cache / "index.json").write_text("{}", encoding="utf-8")

        fresh_file = wiki_cache / "Fresh_Page_11111111.json"
        fresh_file.write_text('{"resolved_title":"Fresh Page"}', encoding="utf-8")
        now_ts = now_utc.timestamp() if now_utc is not None else time.time()
        os.utime(fresh_file, (now_ts - 86400, now_ts - 86400))

        expired_file = wiki_cache / "Old_Page_22222222.json"
        expired_file.write_text('{"resolved_title":"Old Page"}', encoding="utf-8")
        os.utime(expired_file, (now_ts - 4 * 86400, now_ts - 4 * 86400))
        return cat_path, wiki_cache

    def test_wiki_cache_ttl_is_three_days(self):
        self.assertEqual(sb_lookup.WIKI_CACHE_TTL_SECONDS, 3 * 86400)

    def test_audit_freshness_offline_skips_network_and_detects_stale_tips_and_expired_cache(self):
        now_utc = datetime.datetime(2026, 4, 1, tzinfo=datetime.timezone.utc)
        cat_path, wiki_cache = self._write_sample_tips_and_cache(now_utc=now_utc)
        called_pages = []

        def fail_if_called(page: str, refresh: bool = False):
            called_pages.append(page)
            raise AssertionError("wiki_loader must not be called in offline mode")

        with mock.patch.object(sb_lookup, "resolve_and_load_wiki_page", side_effect=fail_if_called):
            report = sb_lookup.audit_freshness(
                offline=True,
                stale_days=60,
                catalog_path=cat_path,
                wiki_cache_dir=wiki_cache,
                now_utc=now_utc,
                wiki_loader=fail_if_called,
            )

        self.assertEqual(called_pages, [])
        self.assertFalse(report["has_drift"])
        self.assertEqual(report["tips"]["total"], 3)
        stale_ids = [t["id"] for t in report["tips"]["stale"]]
        self.assertEqual(stale_ids, ["tip_stale"])
        self.assertEqual(report["tips"]["missing_source"], ["tip_no_source"])

        self.assertEqual(report["wiki_cache"]["total"], 2)
        self.assertEqual(report["wiki_cache"]["ttl_days"], 3)
        self.assertEqual(report["wiki_cache"]["expired"], ["Old_Page_22222222.json"])

        self.assertEqual(len(report["constants"]), len(sb_constants.CONSTANTS_METADATA))
        for entry in report["constants"]:
            self.assertEqual(entry["status"], "SKIPPED")

        formatted = sb_lookup.format_audit_freshness(report)
        self.assertIn("[Freshness Audit | OK]", formatted)
        self.assertIn("tip_stale", formatted)
        self.assertIn("tip_no_source", formatted)
        self.assertIn("Old_Page_22222222.json", formatted)
        self.assertIn("SKIPPED", formatted)

        # Confirm now_utc governs wiki cache expiration as well as tip staleness
        earlier_report = sb_lookup.audit_freshness(
            offline=True,
            stale_days=60,
            catalog_path=cat_path,
            wiki_cache_dir=wiki_cache,
            now_utc=now_utc - datetime.timedelta(days=2),
            wiki_loader=fail_if_called,
        )
        self.assertEqual(earlier_report["wiki_cache"]["expired"], [])

    def test_audit_freshness_online_ok_and_default_loader_html_parsing(self):
        now_utc = datetime.datetime(2026, 4, 1, tzinfo=datetime.timezone.utc)
        cat_path, wiki_cache = self._write_sample_tips_and_cache(now_utc=now_utc)
        ok_texts = {
            "The Garden": "Garden Level 15 cumulative XP is 60,120.",
            "Croesus": "Croesus holds chests for 72 hours before expiring.",
            "Maddox Batphone": "Requires Zombie Slayer III to unlock.",
            "Minions": "Max crafted minion slot threshold is 700 unique minions.",
            "Accessory Power": "SPECIAL | 0\nVERY SPECIAL | 0",
            "Heart of the Mountain": "Tier 10 needs 1,247,000 HOTM XP.",
            "Heart of the Forest": "Tier 8 needs 547,000 HOTF XP.",
            "Brass": "Brass is a Currency used within The Garden.",
            "Fairy Souls": "There are currently 295 Fairy Souls in total.",
            "Slayer": "Zombie, Spider and Wolf Slayers\nAuto-Slayer | Ⅵ",
            "Abicases": "They grant +1 Accessory Power for every 2 Abiphone Contacts the Player has.",
            "Commissions": "The first 4 Commissions reset at midnight Hypixel Server Time (ET).",
            "Drain": "Drain regenerates Vitality.\nV | 2.5",
        }

        def mock_ok(page: str, refresh: bool = False) -> str:
            return ok_texts[page]

        report = sb_lookup.audit_freshness(
            offline=False,
            stale_days=60,
            catalog_path=cat_path,
            wiki_cache_dir=wiki_cache,
            now_utc=now_utc,
            wiki_loader=mock_ok,
        )
        self.assertFalse(report["has_drift"])
        self.assertTrue(all(c["status"] == "OK" for c in report["constants"]))

        # Verify default loader extracts parsed section headings & texts via resolve_and_load_wiki_page
        html_pages = {
            "The Garden": "<h2>Leveling</h2><p>Level 15 needs 60,120 XP.</p>",
            "Croesus": "<p>Holds chests for 72 hours.</p>",
            "Maddox Batphone": "<p>Requires zombie slayer iii.</p>",
            "Minions": "<p>Up to 700 unique minions.</p>",
            "Accessory Power": "<table><tr><th>Rarity</th><th>MP</th></tr><tr><td>SPECIAL</td><td>0</td></tr></table>",
            "Heart of the Mountain": "<p>Tier 10: 1,247,000 XP.</p>",
            "Heart of the Forest": "<p>Tier 8: 547,000 XP.</p>",
            "Brass": "<p>Brass is a Currency used within The Garden.</p>",
            "Fairy Souls": "<p>There are currently 295 Fairy Souls in total.</p>",
            "Slayer": "<p>Zombie, Spider and Wolf Slayers</p><table><tr><td>Auto-Slayer</td><td>Ⅵ</td></tr></table>",
            "Abicases": "<p>They grant +1 Accessory Power for every 2 Abiphone Contacts.</p>",
            "Commissions": "<p>The first 4 Commissions reset at midnight Hypixel Server Time (ET).</p>",
            "Drain": "<p>Drain regenerates Vitality.</p><table><tr><td>V</td><td>2.5</td></tr></table>",
        }

        def fake_resolve(page: str, **kwargs):
            return (
                {
                    "title": page,
                    "resolved_title": page,
                    "page_url": f"https://hypixelskyblock.minecraft.wiki/w/{page}",
                    "sections_meta": [],
                    "html": html_pages[page],
                    "fetched_at": 1766500000.0,
                },
                True,
            )

        with mock.patch.object(sb_lookup, "resolve_and_load_wiki_page", side_effect=fake_resolve):
            default_report = sb_lookup.audit_freshness(
                offline=False,
                stale_days=60,
                catalog_path=cat_path,
                wiki_cache_dir=wiki_cache,
                now_utc=now_utc,
            )
        self.assertFalse(default_report["has_drift"])
        self.assertTrue(all(c["status"] == "OK" for c in default_report["constants"]))

    def test_audit_freshness_detects_drift_and_cli_exits_nonzero(self):
        now_utc = datetime.datetime(2026, 4, 1, tzinfo=datetime.timezone.utc)
        cat_path, wiki_cache = self._write_sample_tips_and_cache(now_utc=now_utc)
        drift_texts = {
            "The Garden": "Garden Level 15 XP was changed to 75,000.",
            "Croesus": "Croesus holds chests for 72 hours.",
            "Maddox Batphone": "Requires Zombie Slayer III.",
            "Minions": "Max 700 unique minions.",
            "Accessory Power": "SPECIAL | 0",
            "Heart of the Mountain": "1,247,000 XP.",
            "Heart of the Forest": "547,000 XP.",
            "Brass": "Brass is a Currency.",
            "Fairy Souls": "295 Fairy Souls.",
            "Slayer": "Zombie, Spider and Wolf Slayers\nAuto-Slayer | VI",
            "Abicases": "+1 Accessory Power for every 2 Abiphone Contacts",
            "Commissions": "first 4 Commissions at midnight Hypixel Server Time (ET)",
            "Drain": "Drain regenerates Vitality\nV | 2.5",
        }

        def mock_drift(page: str, refresh: bool = False) -> str:
            return drift_texts[page]

        report = sb_lookup.audit_freshness(
            offline=False,
            stale_days=60,
            catalog_path=cat_path,
            wiki_cache_dir=wiki_cache,
            now_utc=now_utc,
            wiki_loader=mock_drift,
        )
        self.assertTrue(report["has_drift"])
        by_id = {c["id"]: c for c in report["constants"]}
        self.assertEqual(by_id["garden_xp"]["status"], "DRIFT")
        self.assertEqual(by_id["croesus_window"]["status"], "OK")

        # Verify CLI main(["audit-freshness", ...]) exits/returns code 1 on drift, 0 offline
        with mock.patch.object(sb_lookup, "audit_freshness", return_value=report):
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = sb_lookup.main(["audit-freshness", "--stale-days", "60"])
            self.assertEqual(rc, 1)
            self.assertIn("[Freshness Audit | DRIFT]", buf.getvalue())

        ok_report = dict(report, has_drift=False)
        with mock.patch.object(sb_lookup, "audit_freshness", return_value=ok_report):
            buf_ok = io.StringIO()
            with redirect_stdout(buf_ok):
                rc_ok = sb_lookup.main(["audit-freshness", "--offline"])
            self.assertEqual(rc_ok, 0)

    def test_audit_freshness_network_error_marks_warn_without_crashing(self):
        now_utc = datetime.datetime(2026, 4, 1, tzinfo=datetime.timezone.utc)
        cat_path, wiki_cache = self._write_sample_tips_and_cache(now_utc=now_utc)

        def mock_network_error(page: str, refresh: bool = False) -> str:
            if page == "The Garden":
                raise urllib.error.URLError("offline or timeout")
            if page == "Croesus":
                raise OSError("connection reset")
            return {
                "Maddox Batphone": "Zombie Slayer III",
                "Minions": "700",
                "Accessory Power": "SPECIAL | 0",
                "Heart of the Mountain": "1,247,000",
                "Heart of the Forest": "547,000",
                "Brass": "Brass is a Currency",
                "Fairy Souls": "295 Fairy Souls",
                "Slayer": "Zombie, Spider and Wolf Slayers\nAuto-Slayer | VI",
                "Abicases": "+1 Accessory Power for every 2 Abiphone Contacts",
                "Commissions": "first 4 Commissions at midnight Hypixel Server Time (ET)",
                "Drain": "Drain regenerates Vitality\nV | 2.5",
            }[page]

        report = sb_lookup.audit_freshness(
            offline=False,
            stale_days=60,
            catalog_path=cat_path,
            wiki_cache_dir=wiki_cache,
            now_utc=now_utc,
            wiki_loader=mock_network_error,
        )
        self.assertFalse(report["has_drift"])
        by_id = {c["id"]: c for c in report["constants"]}
        self.assertEqual(by_id["garden_xp"]["status"], "WARN")
        self.assertEqual(by_id["croesus_window"]["status"], "WARN")
        self.assertEqual(by_id["maddox_batphone"]["status"], "OK")
        formatted = sb_lookup.format_audit_freshness(report)
        self.assertIn("[Freshness Audit | WARN]", formatted)

        # Verify default now_utc=None works against current wall-clock cache mtime
        cat_wall, wiki_wall = self._write_sample_tips_and_cache()
        wall_report = sb_lookup.audit_freshness(
            offline=True,
            stale_days=60,
            catalog_path=cat_wall,
            wiki_cache_dir=wiki_wall,
        )
        self.assertEqual(wall_report["wiki_cache"]["expired"], ["Old_Page_22222222.json"])

    def test_cmd_item_reads_local_neurepo_before_remote_https(self):
        items_dir = self.inst / "skyhanni" / "neurepo" / "items"
        (items_dir / "HYPERION.json").write_text(
            json.dumps(
                {
                    "internalname": "HYPERION",
                    "displayname": "§6Hyperion",
                    "lore": ["§7Local NEU Lore Line"],
                    "recipe": {"B2": "NECRON_BLADE:1"},
                    "crafttext": "Requires: Catacombs 24",
                }
            ),
            encoding="utf-8",
        )
        fake_items_resp = {
            "items": [
                {
                    "id": "HYPERION",
                    "name": "Hyperion",
                    "tier": "LEGENDARY",
                    "category": "SWORD",
                }
            ]
        }
        buf = io.StringIO()
        with mock.patch.object(sb_lookup, "load_cached_json", return_value=fake_items_resp), \
             mock.patch.object(sb_lookup.mc_local, "get_mc_instance_dir", return_value=self.inst), \
             mock.patch.object(sb_lookup, "fetch_json", side_effect=AssertionError("Should not hit remote NEU_RAW")):
            with redirect_stdout(buf):
                sb_lookup.cmd_item(argparse.Namespace(query=["Hyperion"]))
        out = buf.getvalue()
        self.assertIn("Local NEU Lore Line", out)
        self.assertIn("B2=NECRON_BLADE:1", out)

    def test_pet_aliases_displayname_matching_and_wiki_fallback_for_missing_pet(self):
        petnums_golem = {
            "GOLEM": {
                "LEGENDARY": {
                    "1": {"otherNums": [0.5, 1, 0.2], "statNums": {"DEFENSE": 1, "STRENGTH": 0.5}},
                    "100": {"otherNums": [50, 100, 20], "statNums": {"DEFENSE": 100, "STRENGTH": 50}},
                }
            },
            "MITHRIL_GOLEM": {
                "LEGENDARY": {
                    "1": {"otherNums": [1], "statNums": {"TRUE_DEFENSE": 0.5}},
                    "100": {"otherNums": [100], "statNums": {"TRUE_DEFENSE": 50}},
                }
            },
            "CRYPTIC_INTERNAL": {
                "LEGENDARY": {
                    "1": {"otherNums": [1], "statNums": {"INTELLIGENCE": 1}},
                    "100": {"otherNums": [100], "statNums": {"INTELLIGENCE": 100}},
                }
            },
        }
        items_dir = self.inst / "skyhanni" / "neurepo" / "items"
        (items_dir / "GOLEM;4.json").write_text(
            json.dumps(
                {
                    "internalname": "GOLEM;4",
                    "displayname": "§7[Lvl {LVL}] §6Iron Golem",
                    "lore": ["§8Mining Pet", "§7Defense: §a+{DEFENSE}", "§6Subterranean Battler"],
                }
            ),
            encoding="utf-8",
        )
        (items_dir / "CRYPTIC_INTERNAL;4.json").write_text(
            json.dumps(
                {
                    "internalname": "CRYPTIC_INTERNAL;4",
                    "displayname": "§7[Lvl {LVL}] §6Starlight Owl",
                    "lore": ["§8Alchemy Pet", "§7Intelligence: §b+{INTELLIGENCE}"],
                }
            ),
            encoding="utf-8",
        )
        (self.inst / "skyhanni" / "neurepo" / "constants" / "petnums.json").write_text(
            json.dumps(petnums_golem), encoding="utf-8"
        )

        # Iron Golem resolves cleanly to GOLEM via alias / displayname
        buf_iron = io.StringIO()
        with mock.patch.object(sb_lookup.mc_local, "get_mc_instance_dir", return_value=self.inst):
            with redirect_stdout(buf_iron):
                sb_lookup.cmd_pet(
                    argparse.Namespace(query=["Iron", "Golem"], rarity=None, level=100, price=False, refresh=False)
                )
        out_iron = buf_iron.getvalue()
        self.assertIn("Iron Golem", out_iron)
        self.assertIn("ID: GOLEM;4", out_iron)
        self.assertIn("Subterranean Battler", out_iron)

        # Non-aliased pet resolves by NEU displayname
        self.assertEqual(
            sb_lookup._match_pet_id("Starlight Owl", petnums_golem, instance_dir=self.inst),
            "CRYPTIC_INTERNAL",
        )

        # Missing pet (Gold Golem) falls back cleanly to Official Wiki
        wiki_payload = {
            "title": "Gold Golem Pet",
            "resolved_title": "Gold Golem Pet",
            "page_url": "https://hypixelskyblock.minecraft.wiki/w/Gold_Golem_Pet",
            "sections_meta": [],
            "html": "<p>The Gold Golem Pet is a Mining Pet.</p><h2>Stats &amp; Abilities</h2><p>Gilded Touch grants Mining Fortune.</p>",
            "fetched_at": 1766500000.0,
        }
        buf_gold = io.StringIO()
        with mock.patch.object(sb_lookup.mc_local, "get_mc_instance_dir", return_value=self.inst), \
             mock.patch.object(sb_lookup, "resolve_and_load_wiki_page", return_value=(wiki_payload, False)) as m_wiki:
            with redirect_stdout(buf_gold):
                sb_lookup.cmd_pet(
                    argparse.Namespace(query=["Gold", "Golem"], rarity=None, level=None, price=False, refresh=False)
                )
        m_wiki.assert_called_once()
        self.assertEqual(m_wiki.call_args[0][0], "Gold Golem Pet")
        out_gold = buf_gold.getvalue()
        self.assertIn("[NEU Pet Repo missing 'Gold Golem'; falling back to Official Wiki]", out_gold)
        self.assertIn("Gold_Golem_Pet", out_gold)
        self.assertIn("Gilded Touch grants Mining Fortune.", out_gold)

    def test_verified_patch_028_pet_overrides_for_baby_yeti_and_copper_golem(self):
        petnums_drift = {
            "BABY_YETI": {
                **SAMPLE_PETNUMS["BABY_YETI"],
                "MYTHIC": {
                    "1": {"otherNums": [1, 0.5, 0.2, 0.1], "statNums": {"STRENGTH": 0.75, "FISHING_SPEED": 0.5, "SEA_CREATURE_CHANCE": 0.05, "COLD_RESISTANCE": 0}},
                    "100": {"otherNums": [100, 50, 20, 10], "statNums": {"STRENGTH": 75, "FISHING_SPEED": 50, "SEA_CREATURE_CHANCE": 5, "COLD_RESISTANCE": 10}},
                },
            },
            "COPPER_GOLEM": {
                "RARE": {
                    "1": {"otherNums": [1, 0.75, 0.5], "statNums": {"MINING_SPEED": 1.5}},
                    "100": {"otherNums": [100, 75, 50], "statNums": {"MINING_SPEED": 150}},
                },
                "EPIC": {
                    "1": {"otherNums": [1, 1.5, 1], "statNums": {"MINING_SPEED": 1.5}},
                    "100": {"otherNums": [100, 150, 100], "statNums": {"MINING_SPEED": 150}},
                },
                "LEGENDARY": {
                    "1": {"otherNums": [1, 1.5, 1], "statNums": {"MINING_SPEED": 1.5}},
                    "100": {"otherNums": [100, 150, 100], "statNums": {"MINING_SPEED": 150}},
                },
            },
        }
        items_dir = self.inst / "skyhanni" / "neurepo" / "items"
        (self.inst / "skyhanni" / "neurepo" / "constants" / "petnums.json").write_text(
            json.dumps(petnums_drift), encoding="utf-8"
        )
        (items_dir / "BABY_YETI;5.json").write_text(
            json.dumps(
                {
                    "internalname": "BABY_YETI;5",
                    "displayname": "§7[Lvl {LVL}] §dBaby Yeti",
                    "lore": [
                        "§7Strength: §c+{STRENGTH}",
                        "§6Yeti Fury",
                        "§7Buffs the Yeti Sword by {0} Damage and Intelligence and reduces its cooldown by {1}%.",
                    ],
                }
            ),
            encoding="utf-8",
        )
        for idx in (2, 3, 4):
            (items_dir / f"COPPER_GOLEM;{idx}.json").write_text(
                json.dumps(
                    {
                        "internalname": f"COPPER_GOLEM;{idx}",
                        "displayname": "§7[Lvl {LVL}] §6Copper Golem",
                        "lore": [
                            "§7Mining Speed: §6+{MINING_SPEED}",
                            "§6Well-Oiled",
                            "§7Grants +{1} Mining Speed and +{2} Mining Fortune for 60s.",
                        ],
                    }
                ),
                encoding="utf-8",
            )

        with mock.patch.object(sb_lookup.mc_local, "get_mc_instance_dir", return_value=self.inst):
            buf_yeti_leg = io.StringIO()
            with redirect_stdout(buf_yeti_leg):
                sb_lookup.cmd_pet(argparse.Namespace(query=["Baby", "Yeti"], rarity="LEGENDARY", level=100, price=False, refresh=False))
            out_yeti_leg = buf_yeti_leg.getvalue()
            self.assertIn("[Verified Patch 0.28 Wiki override]", out_yeti_leg)
            self.assertIn("STRENGTH=+50", out_yeti_leg)

            buf_yeti_mythic = io.StringIO()
            with redirect_stdout(buf_yeti_mythic):
                sb_lookup.cmd_pet(argparse.Namespace(query=["Baby", "Yeti"], rarity="MYTHIC", level=100, price=False, refresh=False))
            out_yeti_mythic = buf_yeti_mythic.getvalue()
            self.assertIn("[Verified Patch 0.28 Wiki override]", out_yeti_mythic)
            self.assertIn("STRENGTH=+50", out_yeti_mythic)
            self.assertIn("150 Damage and Intelligence and reduces its cooldown by 75%.", out_yeti_mythic)

            buf_cg_rare = io.StringIO()
            with redirect_stdout(buf_cg_rare):
                sb_lookup.cmd_pet(argparse.Namespace(query=["Copper", "Golem"], rarity="RARE", level=100, price=False, refresh=False))
            out_cg_rare = buf_cg_rare.getvalue()
            self.assertIn("[Verified Patch 0.28 Wiki override]", out_cg_rare)
            self.assertIn("MINING_SPEED=+100", out_cg_rare)
            self.assertIn("Grants +50 Mining Speed and +50 Mining Fortune for 60s.", out_cg_rare)

            buf_cg_leg = io.StringIO()
            with redirect_stdout(buf_cg_leg):
                sb_lookup.cmd_pet(argparse.Namespace(query=["Copper", "Golem"], rarity="LEGENDARY", level=100, price=False, refresh=False))
            out_cg_leg = buf_cg_leg.getvalue()
            self.assertIn("[Verified Patch 0.28 Wiki override]", out_cg_leg)
            self.assertIn("MINING_SPEED=+100", out_cg_leg)
            self.assertIn("Grants +100 Mining Speed and +100 Mining Fortune for 60s.", out_cg_leg)

    def test_render_pet_price_lvl_200_label_for_all_three_dragons(self):
        petnums_sample = {
            pet_id: {
                "LEGENDARY": {
                    "1": {"otherNums": [], "statNums": {"STRENGTH": 1}},
                    "100": {"otherNums": [], "statNums": {"STRENGTH": 50}},
                }
            }
            for pet_id in ("GOLDEN_DRAGON", "JADE_DRAGON", "ROSE_DRAGON", "BABY_YETI")
        }
        fake_prices = mock.MagicMock()
        fake_prices.stale_sources = set()
        fake_prices.ah_est = {}
        fake_prices.pet_ah_stats.return_value = {
            "lvl1": {"lbin": 100_000_000.0, "count": 2},
            "max": {"lbin": 500_000_000.0, "count": 1},
            "any": {"lbin": 100_000_000.0, "count": 3},
        }
        with (
            mock.patch.object(sb_lookup.sb_prices, "load_market_prices", return_value=fake_prices),
            mock.patch.object(sb_lookup, "load_pet_item_json", return_value=None),
        ):
            for dragon_id in ("GOLDEN_DRAGON", "JADE_DRAGON", "ROSE_DRAGON"):
                buf = io.StringIO()
                with redirect_stdout(buf):
                    sb_lookup._render_pet(
                        dragon_id,
                        petnums_sample,
                        rarity="LEGENDARY",
                        level=200,
                        show_price=True,
                        refresh=False,
                    )
                self.assertIn("Max Lvl (200)", buf.getvalue(), msg=dragon_id)

            buf_yeti = io.StringIO()
            with redirect_stdout(buf_yeti):
                sb_lookup._render_pet(
                    "BABY_YETI",
                    petnums_sample,
                    rarity="LEGENDARY",
                    level=100,
                    show_price=True,
                    refresh=False,
                )
            self.assertIn("Max Lvl (100)", buf_yeti.getvalue())

    def test_cmd_volume_ah_and_bazaar_offline(self):
        fake_prices = sb_prices.MarketPrices(
            bazaar={
                "ENCHANTED_DIAMOND": {
                    "quick_status": {
                        "buyPrice": 1300.0,
                        "sellPrice": 1200.0,
                        "buyMovingWeek": 70000.0,
                        "sellMovingWeek": 35000.0,
                    }
                }
            },
            ah_live={
                "HYPERION": {"lowest": 1_500_000_000.0, "second_lowest": 1_520_000_000.0, "count": 10},
                "OVERSTOCKED_RELIC": {"lowest": 5_000_000.0, "second_lowest": 5_200_000.0, "count": 25},
            },
            ah_est={"HYPERION": 1_480_000_000.0},
        )
        vol_cache = self.cache / "market_volume.json"

        today_utc = datetime.datetime.now(datetime.timezone.utc).date()

        def fake_cofl_fetch(url: str):
            if "/api/item/price/HYPERION/history/month" in url:
                return [
                    {"volume": 20, "time": f"{(today_utc - datetime.timedelta(days=15 - i)).isoformat()}T00:00:00Z"}
                    for i in range(15)
                ]
            if "/api/item/price/HYPERION/history/day" in url:
                return [
                    {"volume": 22, "time": (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%SZ")}
                ]
            if "/api/item/price/OVERSTOCKED_RELIC/history/month" in url:
                return [
                    {"volume": 1, "time": f"{(today_utc - datetime.timedelta(days=15 - i)).isoformat()}T00:00:00Z"}
                    for i in range(15)
                ]
            if "/api/bazaar/ENCHANTED_DIAMOND/history" in url:
                return [
                    {"buyMovingWeek": 70000.0, "sellMovingWeek": 35000.0, "time": f"{(today_utc - datetime.timedelta(days=15 - i)).isoformat()}T00:00:00Z"}
                    for i in range(15)
                ]
            raise AssertionError(f"Unexpected URL: {url}")

        with mock.patch("urllib.request.urlopen", side_effect=AssertionError("Real network forbidden!")), \
             mock.patch.object(sb_lookup.sb_prices, "load_market_prices", return_value=fake_prices), \
             mock.patch.object(sb_lookup.sb_volume, "VOLUME_CACHE_PATH", vol_cache):
            # 1. `volume HYPERION` (AH)
            buf_vol_ah = io.StringIO()
            with mock.patch.object(sb_lookup.sb_volume, "_default_fetch_json", side_effect=fake_cofl_fetch):
                with redirect_stdout(buf_vol_ah):
                    rc = sb_lookup.main(["volume", "HYPERION"])
            self.assertEqual(rc, 0)
            out_vol_ah = buf_vol_ah.getvalue()
            self.assertIn("HYPERION", out_vol_ah)
            self.assertIn("1d=22", out_vol_ah)
            self.assertIn("7d=140", out_vol_ah)
            self.assertIn("30d=300", out_vol_ah)
            self.assertIn("HIGH", out_vol_ah)

            # 2. `volume ENCHANTED_DIAMOND` (Bazaar)
            buf_vol_bz = io.StringIO()
            with mock.patch.object(sb_lookup.sb_volume, "_default_fetch_json", side_effect=fake_cofl_fetch):
                with redirect_stdout(buf_vol_bz):
                    rc_bz = sb_lookup.main(["volume", "ENCHANTED_DIAMOND"])
            self.assertEqual(rc_bz, 0)
            out_vol_bz = buf_vol_bz.getvalue()
            self.assertIn("ENCHANTED_DIAMOND", out_vol_bz)
            self.assertIn("7d=105k", out_vol_bz)
            self.assertIn("30d=450k", out_vol_bz)
            self.assertIn("HIGH", out_vol_bz)

            # 3. `ah OVERSTOCKED_RELIC` displays Sold(1d/7d/30d) + [HARD-TO-SELL] without [LOW-LIQ]
            buf_ah = io.StringIO()
            with mock.patch.object(sb_lookup.sb_volume, "_default_fetch_json", side_effect=fake_cofl_fetch):
                with redirect_stdout(buf_ah):
                    rc_ah = sb_lookup.main(["ah", "OVERSTOCKED_RELIC"])
            self.assertEqual(rc_ah, 0)
            out_ah = buf_ah.getvalue()
            self.assertIn("ActiveBINs=25", out_ah)
            self.assertIn("Sold(1d/7d/30d)=", out_ah)
            self.assertIn("[HARD-TO-SELL]", out_ah)
            self.assertNotIn("[LOW-LIQ]", out_ah)

            # 4. `bazaar ENCHANTED_DIAMOND` uses zero extra network calls and shows Buy7d / Sell7d (~1d) + tier
            buf_bz = io.StringIO()
            with mock.patch.object(
                sb_lookup,
                "fetch_json",
                return_value={"products": fake_prices.bazaar},
            ), mock.patch.object(
                sb_lookup.sb_volume,
                "_default_fetch_json",
                side_effect=AssertionError("bazaar cmd must not hit CoflNet"),
            ):
                with redirect_stdout(buf_bz):
                    rc_b = sb_lookup.main(["bazaar", "ENCHANTED_DIAMOND"])
            self.assertEqual(rc_b, 0)
            out_bz = buf_bz.getvalue()
            self.assertIn("Buy7d=70k", out_bz)
            self.assertIn("Sell7d=35k", out_bz)
            self.assertIn("[HIGH]", out_bz)

            # 5. `--no-network` prevents CoflNet calls in both `volume` and `ah`
            buf_nonet = io.StringIO()
            with mock.patch.object(
                sb_lookup.sb_volume,
                "_default_fetch_json",
                side_effect=AssertionError("--no-network must not hit CoflNet"),
            ):
                with redirect_stdout(buf_nonet):
                    rc_nn = sb_lookup.main(["volume", "OVERSTOCKED_RELIC", "--no-network"])
            self.assertEqual(rc_nn, 0)
            self.assertIn("[NO-VOL-DATA]", buf_nonet.getvalue())

            # 6. `bazaar INK_SACK:3` matches colon-delimited product IDs
            bz_colon = {
                "INK_SACK:3": {
                    "quick_status": {
                        "buyPrice": 50.0,
                        "sellPrice": 40.0,
                        "buyMovingWeek": 7000.0,
                        "sellMovingWeek": 7000.0,
                    }
                }
            }
            buf_bz_col = io.StringIO()
            with mock.patch.object(sb_lookup, "fetch_json", return_value={"products": bz_colon}):
                with redirect_stdout(buf_bz_col):
                    rc_bc = sb_lookup.main(["bazaar", "INK_SACK:3"])
            self.assertEqual(rc_bc, 0)
            self.assertIn("INK_SACK:3:", buf_bz_col.getvalue())

            # 7. Punctuation-only query "---" short-circuits cleanly without hitting network/CoflNet
            for subcmd in ("ah", "bazaar", "volume"):
                buf_empty = io.StringIO()
                with mock.patch.object(
                    sb_lookup,
                    "fetch_json",
                    side_effect=AssertionError(f"{subcmd} --- must not hit network"),
                ), mock.patch.object(
                    sb_lookup.sb_volume,
                    "_default_fetch_json",
                    side_effect=AssertionError(f"{subcmd} --- must not hit CoflNet"),
                ):
                    with redirect_stdout(buf_empty):
                        rc_e = sb_lookup.main([subcmd, "--", "---"])
                self.assertEqual(rc_e, 0)
                self.assertIn("No ", buf_empty.getvalue())


if __name__ == "__main__":
    unittest.main()
