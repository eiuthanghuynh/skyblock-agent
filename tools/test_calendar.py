#!/usr/bin/env python3
"""Unit tests for sb_calendar.py, `sb_lookup.py calendar`, and `sb_inspect.show_briefing` calendar line."""

import datetime
import io
import json
import sys
import tempfile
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

import sb_calendar  # noqa: E402
import sb_inspect  # noqa: E402
import sb_ledger  # noqa: E402
import sb_lookup  # noqa: E402


class TestSkyBlockEpochMath(unittest.TestCase):
    def test_constants_and_months(self):
        self.assertEqual(sb_calendar.SB_EPOCH_SEC, 1_559_829_300)
        self.assertEqual(sb_calendar.SB_DAY_SEC, 1_200)
        self.assertEqual(sb_calendar.SB_MONTH_DAYS, 31)
        self.assertEqual(sb_calendar.SB_MONTH_SEC, 37_200)
        self.assertEqual(sb_calendar.SB_YEAR_MONTHS, 12)
        self.assertEqual(sb_calendar.SB_YEAR_SEC, 446_400)
        self.assertEqual(
            sb_calendar.SB_MONTHS,
            (
                "Early Spring",
                "Spring",
                "Late Spring",
                "Early Summer",
                "Summer",
                "Late Summer",
                "Early Autumn",
                "Autumn",
                "Late Autumn",
                "Early Winter",
                "Winter",
                "Late Winter",
            ),
        )

    def test_2026_12_30_matches_year_534(self):
        now = datetime.datetime(2026, 12, 30, 15, 14, 34, tzinfo=datetime.timezone.utc)
        st = sb_calendar.skyblock_time_from_utc(now)
        self.assertEqual(st["year"], 534)
        self.assertGreaterEqual(st["month_index"], 1)
        self.assertLessEqual(st["month_index"], 12)
        self.assertEqual(st["month_name"], sb_calendar.SB_MONTHS[st["month_index"] - 1])
        self.assertGreaterEqual(st["day"], 1)
        self.assertLessEqual(st["day"], 31)
        self.assertGreaterEqual(st["hour"], 0)
        self.assertLessEqual(st["hour"], 23)
        self.assertGreaterEqual(st["minute"], 0)
        self.assertLessEqual(st["minute"], 59)
        self.assertEqual(st["next_year_ts"] - st["year_start_ts"], sb_calendar.SB_YEAR_SEC)
        self.assertEqual(st["year_start_ts"], sb_calendar.SB_EPOCH_SEC + 534 * sb_calendar.SB_YEAR_SEC)

    def test_exact_year_and_month_rollover(self):
        y534_start = sb_calendar.SB_EPOCH_SEC + 534 * sb_calendar.SB_YEAR_SEC
        st_start = sb_calendar.skyblock_time_from_utc(
            datetime.datetime.fromtimestamp(y534_start, tz=datetime.timezone.utc)
        )
        self.assertEqual(st_start["year"], 534)
        self.assertEqual(st_start["month_index"], 1)
        self.assertEqual(st_start["month_name"], "Early Spring")
        self.assertEqual(st_start["day"], 1)
        self.assertEqual(st_start["hour"], 0)
        self.assertEqual(st_start["minute"], 0)

        st_prev = sb_calendar.skyblock_time_from_utc(
            datetime.datetime.fromtimestamp(y534_start - 1, tz=datetime.timezone.utc)
        )
        self.assertEqual(st_prev["year"], 533)
        self.assertEqual(st_prev["month_index"], 12)
        self.assertEqual(st_prev["month_name"], "Late Winter")
        self.assertEqual(st_prev["day"], 31)
        self.assertEqual(st_prev["hour"], 23)

        # Month 1 Day 31 -> Month 2 Day 1
        m2_start = y534_start + sb_calendar.SB_MONTH_SEC
        st_m1_end = sb_calendar.skyblock_time_from_utc(
            datetime.datetime.fromtimestamp(m2_start - 1, tz=datetime.timezone.utc)
        )
        self.assertEqual((st_m1_end["month_index"], st_m1_end["day"]), (1, 31))
        st_m2 = sb_calendar.skyblock_time_from_utc(
            datetime.datetime.fromtimestamp(m2_start, tz=datetime.timezone.utc)
        )
        self.assertEqual((st_m2["month_index"], st_m2["month_name"], st_m2["day"]), (2, "Spring", 1))

    def test_naive_and_offset_datetimes_normalized_to_utc(self):
        naive = datetime.datetime(2026, 12, 30, 15, 0, 0)
        aware_utc = datetime.datetime(2026, 12, 30, 15, 0, 0, tzinfo=datetime.timezone.utc)
        aware_gmt7 = datetime.datetime(
            2026, 12, 30, 22, 0, 0, tzinfo=datetime.timezone(datetime.timedelta(hours=7))
        )
        self.assertEqual(sb_calendar.skyblock_time_from_utc(naive), sb_calendar.skyblock_time_from_utc(aware_utc))
        self.assertEqual(sb_calendar.skyblock_time_from_utc(aware_gmt7), sb_calendar.skyblock_time_from_utc(aware_utc))


class TestCalendarEvents(unittest.TestCase):
    @staticmethod
    def _dt_from_sb(year: int, month: int, day: int, offset_sec: int = 0) -> datetime.datetime:
        ts = (
            sb_calendar.SB_EPOCH_SEC
            + year * sb_calendar.SB_YEAR_SEC
            + (month - 1) * sb_calendar.SB_MONTH_SEC
            + (day - 1) * sb_calendar.SB_DAY_SEC
            + offset_sec
        )
        return datetime.datetime.fromtimestamp(ts, tz=datetime.timezone.utc)

    def test_dark_auction_active_and_upcoming(self):
        t_active = datetime.datetime(2026, 12, 30, 14, 56, 30, tzinfo=datetime.timezone.utc)
        res_a = sb_calendar.compute_calendar_events(t_active, window_hours=2.0)
        active_da = [e for e in res_a["active_events"] if e["name"] == "Dark Auction"]
        self.assertEqual(len(active_da), 1)
        self.assertTrue(active_da[0]["active"])
        self.assertEqual(active_da[0]["starts_in_sec"], 0)
        self.assertAlmostEqual(active_da[0]["ends_in_sec"], 210.0)
        self.assertEqual(active_da[0]["duration_sec"], 300)

        t_before = datetime.datetime(2026, 12, 30, 14, 50, 0, tzinfo=datetime.timezone.utc)
        res_u = sb_calendar.compute_calendar_events(t_before, window_hours=2.0)
        self.assertFalse(any(e["name"] == "Dark Auction" for e in res_u["active_events"]))
        up_da = [e for e in res_u["upcoming_events"] if e["name"] == "Dark Auction"]
        self.assertEqual(len(up_da), 1)
        self.assertFalse(up_da[0]["active"])
        self.assertAlmostEqual(up_da[0]["starts_in_sec"], 300.0)
        self.assertIsNone(up_da[0]["ends_in_sec"])

    def test_jacob_contest_active_and_upcoming(self):
        t_active = datetime.datetime(2026, 12, 30, 14, 20, 0, tzinfo=datetime.timezone.utc)
        res_a = sb_calendar.compute_calendar_events(t_active, window_hours=2.0)
        active_j = [e for e in res_a["active_events"] if e["name"] == "Jacob's Farming Contest"]
        self.assertEqual(len(active_j), 1)
        self.assertAlmostEqual(active_j[0]["ends_in_sec"], 900.0)
        self.assertEqual(active_j[0]["duration_sec"], 1200)

        t_after = datetime.datetime(2026, 12, 30, 14, 35, 0, tzinfo=datetime.timezone.utc)
        res_u = sb_calendar.compute_calendar_events(t_after, window_hours=2.0)
        self.assertFalse(any(e["name"] == "Jacob's Farming Contest" for e in res_u["active_events"]))
        up_j = [e for e in res_u["upcoming_events"] if e["name"] == "Jacob's Farming Contest"]
        self.assertEqual(len(up_j), 1)
        self.assertAlmostEqual(up_j[0]["starts_in_sec"], 2400.0)

    def test_cult_of_the_fallen_star_days(self):
        for d in (7, 14, 21, 28):
            now = self._dt_from_sb(534, 4, d, offset_sec=300)
            res = sb_calendar.compute_calendar_events(now, window_hours=4.0)
            active = [e for e in res["active_events"] if e["name"] == "Cult of the Fallen Star"]
            self.assertEqual(len(active), 1, f"Expected Cult active on day {d}")
            self.assertAlmostEqual(active[0]["ends_in_sec"], 900.0)

        # Day 28 ended -> next is next month Day 7 (4 days = 4800s later)
        now_d29 = self._dt_from_sb(534, 4, 29, offset_sec=0)
        res_next = sb_calendar.compute_calendar_events(now_d29, window_hours=4.0)
        up = [e for e in res_next["upcoming_events"] if e["name"] == "Cult of the Fallen Star"]
        self.assertEqual(len(up), 1)
        # D29, D30, D31 + D1..D6 = 9 SB days = 9 * 1200 = 10800s
        self.assertAlmostEqual(up[0]["starts_in_sec"], 9 * 1200.0)

    def test_yearly_events_and_include_all_yearly(self):
        # Spooky Festival active on M8 D30
        now_spooky = self._dt_from_sb(534, 8, 30, offset_sec=100)
        res_spooky = sb_calendar.compute_calendar_events(now_spooky, window_hours=24.0)
        active_names = {e["name"] for e in res_spooky["active_events"]}
        self.assertIn("Spooky Festival", active_names)
        self.assertIn("Harvest Feast", active_names)

        # Season of Jerry active on M12 D25, Jerry's Workshop Open active on M12 D25
        now_jerry = self._dt_from_sb(534, 12, 25, offset_sec=0)
        res_jerry = sb_calendar.compute_calendar_events(now_jerry, window_hours=24.0)
        active_jerry = {e["name"] for e in res_jerry["active_events"]}
        self.assertIn("Season of Jerry", active_jerry)
        self.assertIn("Jerry's Workshop Open", active_jerry)
        up_jerry = {e["name"] for e in res_jerry["upcoming_events"]}
        self.assertIn("New Year Celebration", up_jerry)
        # Year 535 Hoppity's Hunt starts right after M12 D31 (7 days away = 8400s < 24h)
        self.assertIn("Hoppity's Hunt", up_jerry)

        # New Year Celebration active on M12 D29
        now_ny = self._dt_from_sb(534, 12, 29, offset_sec=600)
        res_ny = sb_calendar.compute_calendar_events(now_ny, window_hours=1.0, include_all_yearly=True)
        self.assertIn("New Year Celebration", {e["name"] for e in res_ny["active_events"]})

        expected_yearly = {
            "Hoppity's Hunt",
            "Election Over",
            "Traveling Zoo (Summer)",
            "Election Booth Opens",
            "Harvest Feast",
            "Spooky Festival",
            "Traveling Zoo (Winter)",
            "Jerry's Workshop Open",
            "Season of Jerry",
            "New Year Celebration",
        }
        upcoming_names = [e["name"] for e in res_ny["upcoming_events"]]
        self.assertEqual(len(upcoming_names), len(set(upcoming_names)), "upcoming_events must be deduplicated")
        for yname in expected_yearly:
            self.assertIn(yname, set(upcoming_names))

        # Sorted ascending by starts_in_sec
        starts = [e["starts_in_sec"] for e in res_ny["upcoming_events"]]
        self.assertEqual(starts, sorted(starts))


class TestElectionModifiersAndFormatting(unittest.TestCase):
    def test_hypixel_api_election_shape_and_no_fabricated_timestamps(self):
        election = {
            "success": True,
            "mayor": {
                "key": "cole",
                "name": "Cole",
                "perks": [
                    {"name": "Prospection", "description": "§7Mining minions work §a25% §7faster."},
                    {"name": "Mining Fiesta", "description": "§7Schedules Mining Fiestas during the year."},
                ],
                "minister": {
                    "key": "marina",
                    "name": "Marina",
                    "perk": {"name": "Fishing Festival", "description": "§7Starts Fishing Festivals."},
                },
            },
        }
        now = datetime.datetime(2026, 12, 30, 15, 14, 34, tzinfo=datetime.timezone.utc)
        res = sb_calendar.compute_calendar_events(now, election=election, window_hours=6.0)
        labels = [m["label"] for m in res["mayor_events"]]
        self.assertIn("Active under Mayor Cole: Mining Fiesta", labels)
        self.assertIn("Active under Minister Marina: Fishing Festival", labels)
        for m in res["mayor_events"]:
            self.assertFalse(m["timed"])
            self.assertNotIn("start_ts", m)
            self.assertNotIn("end_ts", m)

    def test_skyblockapi_local_election_shape_all_notable_mayors(self):
        cases = [
            ("diana", ["Mythological Ritual"], "Active under Mayor Diana: Mythological Ritual"),
            ("foxy", ["Extra Event"], "Active under Mayor Foxy: Extra Event"),
            ("foxy", ["Chivalrous Carnival"], "Active under Mayor Foxy: Chivalrous Carnival"),
            ("jerry", ["Perkpocalypse"], "Active under Mayor Jerry: Perkpocalypse"),
            ("derpy", ["TURBO MINIONS!!!"], "Active under Mayor Derpy: TURBO MINIONS!!!"),
            ("scorpius", ["Darker Auctions"], "Active under Mayor Scorpius: Darker Auctions"),
            ("finnegan", ["Pelt-pocalypse"], "Active under Mayor Finnegan: Pelt-pocalypse"),
            ("aatrox", ["SLASHED Pricing"], "Active under Mayor Aatrox: SLASHED Pricing"),
            ("paul", ["EZPZ"], "Active under Mayor Paul: EZPZ"),
        ]
        now = datetime.datetime(2026, 12, 30, 15, 14, 34, tzinfo=datetime.timezone.utc)
        for mayor_id, perks, expected_label in cases:
            election = {
                "mayor": {"id": mayor_id, "perks": perks},
                "minister": {"id": "cole", "perks": ["Mining Fiesta"]},
                "next_mayor_time": 1798700000000,
            }
            res = sb_calendar.compute_calendar_events(now, election=election, window_hours=2.0)
            labels = [m["label"] for m in res["mayor_events"]]
            self.assertIn(expected_label, labels)
            self.assertIn("Active under Minister Cole: Mining Fiesta", labels)

    def test_format_calendar_and_briefing_line(self):
        now = datetime.datetime(2026, 12, 30, 14, 56, 0, tzinfo=datetime.timezone.utc)
        election = {
            "mayor": {"id": "cole", "perks": ["Mining Fiesta"]},
            "minister": {"id": "paul", "perks": ["EZPZ"]},
        }
        res = sb_calendar.compute_calendar_events(now, election=election, window_hours=6.0)
        cal_text = sb_calendar.format_calendar(res)
        self.assertIn("Year 534", cal_text)
        self.assertIn("Active Events", cal_text)
        self.assertIn("Dark Auction", cal_text)
        self.assertIn("Active Mayor/Minister Events", cal_text)
        self.assertIn("Active under Mayor Cole: Mining Fiesta", cal_text)
        self.assertIn("Upcoming Events", cal_text)
        self.assertIn("Jacob's Farming Contest", cal_text)

        line = sb_calendar.format_briefing_calendar_line(res, horizon_hours=2.0)
        self.assertEqual(len(line.splitlines()), 1)
        self.assertTrue(line.startswith("Calendar: Y534 "))
        self.assertIn("Dark Auction", line)
        self.assertIn("Jacob's Farming Contest", line)
        self.assertIn("Mining Fiesta", line)


class TestCalendarCliAndBriefingIntegration(unittest.TestCase):
    def test_sb_lookup_calendar_mocked_and_offline_fallback(self):
        mock_election = {
            "mayor": {
                "key": "marina",
                "name": "Marina",
                "perks": [{"name": "Fishing Festival", "description": "Fishing Festivals."}],
                "minister": {
                    "key": "diana",
                    "name": "Diana",
                    "perk": {"name": "Mythological Ritual", "description": "Mythological burrows."},
                },
            }
        }
        buf = io.StringIO()
        with mock.patch.object(sb_lookup, "fetch_json", return_value=mock_election), redirect_stdout(buf):
            rc = sb_lookup.main(["calendar", "--hours", "6", "--all-yearly"])
        self.assertEqual(rc, 0)
        out = buf.getvalue()
        self.assertIn("Active under Mayor Marina: Fishing Festival", out)
        self.assertIn("Active under Minister Diana: Mythological Ritual", out)
        self.assertIn("Spooky Festival", out)

        buf_off = io.StringIO()
        with (
            mock.patch.object(sb_lookup, "fetch_json", side_effect=urllib.error.URLError("offline")),
            redirect_stdout(buf_off),
        ):
            rc_off = sb_lookup.main(["calendar", "--hours", "6"])
        self.assertEqual(rc_off, 0)
        out_off = buf_off.getvalue()
        self.assertIn("offline", out_off.lower())
        self.assertIn("Dark Auction", out_off)
        self.assertIn("Upcoming Events", out_off)

    def test_show_briefing_prints_calendar_line_without_network(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg_path = root / "config.json"
            inst_dir = root / "mc"
            sbapi_dir = inst_dir / "config" / "skyblockapi"
            sbapi_dir.mkdir(parents=True, exist_ok=True)
            cfg_path.write_text(
                json.dumps(
                    {
                        "profile_name": "Banana",
                        "uuid": "00000000000000000000000000000001",
                        "mc_instance_dir": str(inst_dir),
                    }
                ),
                encoding="utf-8",
            )
            (sbapi_dir / "election.json").write_text(
                json.dumps(
                    {
                        "@skyblockapi:version": 0,
                        "@skyblockapi:data": {
                            "mayor": {"id": "cole", "perks": ["Mining Fiesta"]},
                            "minister": {"id": "paul", "perks": ["EZPZ"]},
                            "next_mayor_time": 1798700000000,
                        },
                    }
                ),
                encoding="utf-8",
            )
            db_path = root / "ledger.db"
            detail_path = root / "detail.json"
            pid_path = root / "watch.pid"

            buf = io.StringIO()
            with (
                mock.patch.object(sb_inspect, "CONFIG_PATH", cfg_path),
                mock.patch.object(sb_inspect, "DB_PATH", db_path),
                mock.patch.object(sb_inspect, "DETAIL_PATH", detail_path),
                mock.patch.object(sb_inspect, "PID_PATH", pid_path),
                mock.patch("urllib.request.urlopen", side_effect=AssertionError("network call forbidden")),
                redirect_stdout(buf),
            ):
                sb_inspect.show_briefing(None, None, no_tip=True)
            out = buf.getvalue()
            cal_lines = [ln for ln in out.splitlines() if ln.startswith("Calendar:")]
            self.assertEqual(len(cal_lines), 1)
            self.assertIn("Y534", cal_lines[0])
            self.assertIn("Mining Fiesta", cal_lines[0])


if __name__ == "__main__":
    unittest.main()
