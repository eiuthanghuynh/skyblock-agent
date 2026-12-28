#!/usr/bin/env python3
"""Unit tests for sb_lookup.py (pet lookup, rendered wiki HTML, patch history, item pet-skin guard)."""

import argparse
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

if sys.stdout is not None and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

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


if __name__ == "__main__":
    unittest.main()
