#!/usr/bin/env python3
"""Unit tests for the local telemetry pipeline (sb_ledger.py and upcoming local modules)."""

import contextlib
import datetime
import gzip
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import mc_local  # noqa: E402
import sb_inspect  # noqa: E402
import sb_ledger  # noqa: E402
import sb_watch  # noqa: E402


class TestLedger(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "data" / "ledger.db"
        self.conn = sb_ledger.init_db(self.db_path)

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def test_init_db_wal_and_schema(self):
        self.assertTrue(self.db_path.exists())
        mode = self.conn.execute("PRAGMA journal_mode;").fetchone()[0]
        timeout = self.conn.execute("PRAGMA busy_timeout;").fetchone()[0]
        self.assertEqual(str(mode).lower(), "wal")
        self.assertEqual(int(timeout), 5000)

        tables = {
            row[0]
            for row in self.conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        self.assertTrue({"events", "ingested_files", "watcher_state", "snapshots", "shown_tips"}.issubset(tables))

    def test_idempotent_insert_and_distinct_same_second_occurrences(self):
        ts = "2026-12-18T13:33:19Z"
        day = "2026-12-18"
        batch = [
            {
                "profile_name": "Banana",
                "utc_ts": ts,
                "utc_day": day,
                "event_type": "hotf_starlyn_daily",
                "detail": "+1,200 HOTF Exp (Daily Bonus)",
                "source_file": "latest.log",
                "occurrence_idx": 0,
            },
            {
                "profile_name": "Banana",
                "utc_ts": ts,
                "utc_day": day,
                "event_type": "hotf_starlyn_daily",
                "detail": "+1,200 HOTF Exp (Daily Bonus)",
                "source_file": "latest.log",
                "occurrence_idx": 1,
            },
        ]
        self.assertEqual(sb_ledger.insert_events(self.conn, batch), 2)
        self.assertEqual(sb_ledger.insert_events(self.conn, batch), 0)

        now_utc = datetime.datetime(2026, 12, 18, 14, 15, 0, tzinfo=datetime.timezone.utc)
        summary = sb_ledger.get_daily_summary(self.conn, "Banana", now_utc=now_utc)
        self.assertEqual(summary["utc_day"], "2026-12-18")
        self.assertEqual(summary["hotf_starlyn_daily"], 2)
        self.assertEqual(summary["reset_in_minutes"], 9 * 60 + 45)
        self.assertEqual(summary["reset_in_str"], "9h 45m")
        self.assertEqual(len(summary["events_today"]), 2)

    def test_profile_isolation_and_kings_met(self):
        day = "2026-12-18"
        events = [
            {
                "profile_name": "Banana",
                "utc_ts": f"{day}T10:0{i}:00Z",
                "utc_day": day,
                "event_type": "hotm_commission",
                "detail": f"Commission {i}",
                "source_file": "latest.log",
                "occurrence_idx": 0,
            }
            for i in range(4)
        ] + [
            {
                "profile_name": "Bingo",
                "utc_ts": f"{day}T11:0{i}:00Z",
                "utc_day": day,
                "event_type": "hotm_commission",
                "detail": f"Bingo Commission {i}",
                "source_file": "latest.log",
                "occurrence_idx": 0,
            }
            for i in range(2)
        ] + [
            {
                "profile_name": "Banana",
                "utc_ts": f"{day}T10:30:00Z",
                "utc_day": day,
                "event_type": "king_talked",
                "detail": "5/7",
                "source_file": "latest.log",
                "occurrence_idx": 0,
            }
        ]
        self.assertEqual(sb_ledger.insert_events(self.conn, events), 7)

        now_utc = datetime.datetime(2026, 12, 18, 12, 0, 0, tzinfo=datetime.timezone.utc)
        banana = sb_ledger.get_daily_summary(self.conn, "Banana", now_utc=now_utc)
        bingo = sb_ledger.get_daily_summary(self.conn, "Bingo", now_utc=now_utc)
        self.assertEqual(banana["hotm_commissions"], 4)
        self.assertEqual(bingo["hotm_commissions"], 2)
        self.assertEqual(sb_ledger.get_kings_met(self.conn, "Banana"), 5)
        self.assertEqual(sb_ledger.get_kings_met(self.conn, "Bingo"), 0)

    def test_snapshot_hourly_upsert_and_velocity(self):
        t0 = datetime.datetime(2026, 12, 16, 10, 10, 0, tzinfo=datetime.timezone.utc)
        t0_same_hour = datetime.datetime(2026, 12, 16, 10, 45, 0, tzinfo=datetime.timezone.utc)
        t1 = datetime.datetime(2026, 12, 18, 10, 45, 0, tzinfo=datetime.timezone.utc)

        sb_ledger.record_snapshot(
            self.conn,
            "Banana",
            {"sb_level": 50.0, "total_cash": 1_000_000, "mp": 200, "hotm_xp": 70_000},
            now_utc=t0,
        )
        sb_ledger.record_snapshot(
            self.conn,
            "Banana",
            {
                "leveling": {"sb_level": 51.0, "skill_avg": 20.5},
                "economy": {"total_cash": 2_000_000},
                "combat": {"mp": 210, "catacombs_xp": 5000.0},
                "hotm": {
                    "xp": 75_000,
                    "mithril_powder": {"total": 100_000},
                    "gemstone_powder": {"total": 5_000},
                },
                "hotf": {"xp": 15_000},
                "museum": {"items_count": 12},
                "minions": {"unique_crafted": 40},
            },
            now_utc=t0_same_hour,
        )
        count_after_same_hour = self.conn.execute("SELECT COUNT(*) FROM snapshots").fetchone()[0]
        self.assertEqual(count_after_same_hour, 1)

        sb_ledger.record_snapshot(
            self.conn,
            "Banana",
            {"sb_level": 53.0, "total_cash": 5_000_000, "mp": 225, "hotm_xp": 85_000},
            now_utc=t1,
        )

        vel = sb_ledger.get_velocity(self.conn, "Banana", days=7, now_utc=t1)
        self.assertEqual(vel["sample_count"], 2)
        self.assertAlmostEqual(vel["span_hours"], 48.0, places=2)
        self.assertAlmostEqual(vel["delta_sb_level"], 2.0, places=2)
        self.assertAlmostEqual(vel["delta_cash"], 3_000_000.0, places=2)
        self.assertEqual(vel["delta_mp"], 15)
        self.assertAlmostEqual(vel["delta_hotm_xp"], 10_000.0, places=1)
        self.assertAlmostEqual(vel["hotm_xp_per_day"], 5_000.0, places=1)
        self.assertEqual(vel["next_hotm_tier"], 5)
        self.assertAlmostEqual(vel["eta_days_next_hotm"], 2.4, places=2)

    def test_ingested_files_and_watcher_state(self):
        self.assertFalse(sb_ledger.is_file_ingested(self.conn, "2026-12-18-1.log.gz", 1024, 1700000000.0))
        sb_ledger.mark_file_ingested(self.conn, "2026-12-18-1.log.gz", 1024, 1700000000.0)
        self.assertTrue(sb_ledger.is_file_ingested(self.conn, "2026-12-18-1.log.gz", 1024, 1700000000.0))
        self.assertFalse(sb_ledger.is_file_ingested(self.conn, "2026-12-18-1.log.gz", 2048, 1700000000.0))

        self.assertIsNone(sb_ledger.get_state(self.conn, "last_heartbeat_utc"))
        self.assertEqual(sb_ledger.get_state(self.conn, "missing", "fallback"), "fallback")
        sb_ledger.set_state(self.conn, "last_heartbeat_utc", "2026-12-18T12:00:00Z")
        self.assertEqual(sb_ledger.get_state(self.conn, "last_heartbeat_utc"), "2026-12-18T12:00:00Z")

    def test_daily_summary_rift_experiments_and_history(self):
        events = [
            {
                "profile_name": "Banana",
                "utc_ts": "2026-12-17T23:30:00Z",
                "utc_day": "2026-12-17",
                "event_type": "rift_infusion_consumed",
                "detail": "consumed",
                "source_file": "2026-12-17-1.log.gz",
                "occurrence_idx": 0,
            },
            {
                "profile_name": "Banana",
                "utc_ts": "2026-12-17T23:45:00Z",
                "utc_day": "2026-12-17",
                "event_type": "sb_level_up",
                "detail": "145",
                "source_file": "2026-12-17-1.log.gz",
                "occurrence_idx": 0,
            },
            {
                "profile_name": "Banana",
                "utc_ts": "2026-12-18T01:00:00Z",
                "utc_day": "2026-12-18",
                "event_type": "experiment_superpairs",
                "detail": "Superpairs",
                "source_file": "latest.log",
                "occurrence_idx": 0,
            },
            {
                "profile_name": "Banana",
                "utc_ts": "2026-12-18T01:01:00Z",
                "utc_day": "2026-12-18",
                "event_type": "experiment_addon",
                "detail": "Chronomatron",
                "source_file": "latest.log",
                "occurrence_idx": 0,
            },
            {
                "profile_name": "Banana",
                "utc_ts": "2026-12-18T01:05:00Z",
                "utc_day": "2026-12-18",
                "event_type": "fetchur_done",
                "detail": "Fetchur",
                "source_file": "latest.log",
                "occurrence_idx": 0,
            },
            {
                "profile_name": "Banana",
                "utc_ts": "2026-12-18T01:06:00Z",
                "utc_day": "2026-12-18",
                "event_type": "puzzler_done",
                "detail": "Puzzler",
                "source_file": "latest.log",
                "occurrence_idx": 0,
            },
        ]
        sb_ledger.insert_events(self.conn, events)
        now_utc = datetime.datetime(2026, 12, 18, 2, 0, 0, tzinfo=datetime.timezone.utc)
        summary = sb_ledger.get_daily_summary(self.conn, "Banana", now_utc=now_utc)
        self.assertEqual(summary["experiments_superpairs"], 1)
        self.assertEqual(summary["experiments_addon"], 1)
        self.assertEqual(summary["rift_infusions"], 0)
        self.assertEqual(summary["last_rift_utc"], "2026-12-17T23:30:00Z")
        self.assertEqual(summary["last_rift_ago_str"], "2h 30m ago")
        self.assertTrue(summary["fetchur_done"])
        self.assertTrue(summary["puzzler_done"])

        history = sb_ledger.get_history(self.conn, "Banana", days=7, now_utc=now_utc)
        self.assertEqual(len(history), 2)
        by_day = {row["utc_day"]: row for row in history}
        self.assertEqual(by_day["2026-12-17"]["rift_infusions"], 1)
        self.assertIn("SB Level 145", by_day["2026-12-17"]["milestones"])
        self.assertEqual(by_day["2026-12-18"]["experiments_superpairs"], 1)
        self.assertTrue(by_day["2026-12-18"]["fetchur_done"])

    def test_shown_tips_record_dismiss_isolation_and_reset(self):
        t1 = datetime.datetime(2026, 12, 20, 10, 0, 0, tzinfo=datetime.timezone.utc)
        t2 = datetime.datetime(2026, 12, 21, 12, 30, 0, tzinfo=datetime.timezone.utc)

        # Initial empty state
        self.assertEqual(sb_ledger.get_tip_states(self.conn, "Banana"), {})

        # First show
        sb_ledger.record_tip_shown(self.conn, "Banana", "tip_daily_comm", now_utc=t1)
        states = sb_ledger.get_tip_states(self.conn, "Banana")
        self.assertEqual(
            states,
            {
                "tip_daily_comm": {
                    "last_shown_utc": "2026-12-20T10:00:00Z",
                    "shown_count": 1,
                    "dismissed": False,
                }
            },
        )

        # Second show increments shown_count and updates last_shown_utc
        sb_ledger.record_tip_shown(self.conn, "Banana", "tip_daily_comm", now_utc=t2)
        states = sb_ledger.get_tip_states(self.conn, "Banana")
        self.assertEqual(states["tip_daily_comm"]["shown_count"], 2)
        self.assertEqual(states["tip_daily_comm"]["last_shown_utc"], "2026-12-21T12:30:00Z")
        self.assertFalse(states["tip_daily_comm"]["dismissed"])

        # Dismiss preserves count and sets dismissed=True; subsequent show preserves dismissed=True
        sb_ledger.dismiss_tip(self.conn, "Banana", "tip_daily_comm", now_utc=t2)
        self.assertTrue(sb_ledger.get_tip_states(self.conn, "Banana")["tip_daily_comm"]["dismissed"])
        self.assertEqual(sb_ledger.get_tip_states(self.conn, "Banana")["tip_daily_comm"]["shown_count"], 2)

        t3 = datetime.datetime(2026, 12, 22, 8, 0, 0, tzinfo=datetime.timezone.utc)
        sb_ledger.record_tip_shown(self.conn, "Banana", "tip_daily_comm", now_utc=t3)
        states = sb_ledger.get_tip_states(self.conn, "Banana")
        self.assertEqual(states["tip_daily_comm"]["shown_count"], 3)
        self.assertTrue(states["tip_daily_comm"]["dismissed"])

        # Dismissing an unshown tip creates row with dismissed=True
        sb_ledger.dismiss_tip(self.conn, "Banana", "tip_never_shown", now_utc=t1)
        self.assertTrue(sb_ledger.get_tip_states(self.conn, "Banana")["tip_never_shown"]["dismissed"])

        # Another active tip on Banana + profile isolation on Bingo
        sb_ledger.record_tip_shown(self.conn, "Banana", "tip_active", now_utc=t1)
        sb_ledger.record_tip_shown(self.conn, "Bingo", "tip_active", now_utc=t1)
        self.assertEqual(list(sb_ledger.get_tip_states(self.conn, "Bingo").keys()), ["tip_active"])

        # Reset with include_dismissed=False removes only non-dismissed on Banana
        removed = sb_ledger.reset_tip_history(self.conn, "Banana", include_dismissed=False)
        self.assertEqual(removed, 1)
        banana_after = sb_ledger.get_tip_states(self.conn, "Banana")
        self.assertNotIn("tip_active", banana_after)
        self.assertIn("tip_daily_comm", banana_after)
        self.assertIn("tip_never_shown", banana_after)
        # Bingo untouched
        self.assertIn("tip_active", sb_ledger.get_tip_states(self.conn, "Bingo"))

        # Reset with include_dismissed=True removes remaining Banana rows
        removed_all = sb_ledger.reset_tip_history(self.conn, "Banana", include_dismissed=True)
        self.assertEqual(removed_all, 2)
        self.assertEqual(sb_ledger.get_tip_states(self.conn, "Banana"), {})
        self.assertIn("tip_active", sb_ledger.get_tip_states(self.conn, "Bingo"))

    def test_rift_overrides_crud_and_isolation(self):
        tables = {
            row[0]
            for row in self.conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        self.assertIn("rift_overrides", tables)

        t1 = datetime.datetime(2026, 12, 28, 10, 0, 0, tzinfo=datetime.timezone.utc)
        t2 = datetime.datetime(2026, 12, 28, 11, 30, 0, tzinfo=datetime.timezone.utc)

        self.assertEqual(sb_ledger.get_rift_overrides(self.conn, "Banana"), {})

        # Upsert guide & soul overrides on Banana, plus one on Bingo for isolation
        sb_ledger.set_rift_override(self.conn, "Banana", "guide", "rift_wyld_sirius", status="done", now_utc=t1)
        sb_ledger.set_rift_override(self.conn, "Banana", "soul", "wyld_1", now_utc=t1)
        sb_ledger.set_rift_override(self.conn, "Bingo", "guide", "rift_wyld_sirius", status="done", now_utc=t1)

        all_banana = sb_ledger.get_rift_overrides(self.conn, "Banana")
        self.assertEqual(
            all_banana,
            {
                ("guide", "rift_wyld_sirius"): {"status": "done", "updated_utc": "2026-12-28T10:00:00Z"},
                ("soul", "wyld_1"): {"status": "done", "updated_utc": "2026-12-28T10:00:00Z"},
            },
        )

        # Upsert updates status and updated_utc
        sb_ledger.set_rift_override(self.conn, "Banana", "guide", "rift_wyld_sirius", status="in_progress", now_utc=t2)
        guide_only = sb_ledger.get_rift_overrides(self.conn, "Banana", kind="guide")
        self.assertEqual(
            guide_only,
            {("guide", "rift_wyld_sirius"): {"status": "in_progress", "updated_utc": "2026-12-28T11:30:00Z"}},
        )
        soul_only = sb_ledger.get_rift_overrides(self.conn, "Banana", kind="soul")
        self.assertEqual(
            soul_only,
            {("soul", "wyld_1"): {"status": "done", "updated_utc": "2026-12-28T10:00:00Z"}},
        )

        # clear_rift_override returns True when deleted, False when absent, and isolates profiles
        self.assertTrue(sb_ledger.clear_rift_override(self.conn, "Banana", "guide", "rift_wyld_sirius"))
        self.assertFalse(sb_ledger.clear_rift_override(self.conn, "Banana", "guide", "rift_wyld_sirius"))
        self.assertEqual(
            sb_ledger.get_rift_overrides(self.conn, "Banana"),
            {("soul", "wyld_1"): {"status": "done", "updated_utc": "2026-12-28T10:00:00Z"}},
        )
        self.assertIn(("guide", "rift_wyld_sirius"), sb_ledger.get_rift_overrides(self.conn, "Bingo"))

    def test_hotm_xp_imported_from_sb_constants(self):
        import sb_constants
        self.assertIs(sb_ledger.HOTM_XP, sb_constants.HOTM_XP)

    def test_et_timezone_est_edt_dst_transitions_and_rolling_resets(self):
        # 1. Pure-Python fallback matches EST, EDT, and DST transition days
        cases = [
            # Winter EST (UTC-5): 04:59:59Z is still prev ET day; 05:00:00Z is new ET day
            (
                datetime.datetime(2026, 1, 15, 4, 59, 59, tzinfo=datetime.timezone.utc),
                "2026-01-14",
                datetime.datetime(2026, 1, 14, 5, 0, 0, tzinfo=datetime.timezone.utc),
                datetime.datetime(2026, 1, 15, 5, 0, 0, tzinfo=datetime.timezone.utc),
            ),
            (
                datetime.datetime(2026, 1, 15, 5, 0, 0, tzinfo=datetime.timezone.utc),
                "2026-01-15",
                datetime.datetime(2026, 1, 15, 5, 0, 0, tzinfo=datetime.timezone.utc),
                datetime.datetime(2026, 1, 16, 5, 0, 0, tzinfo=datetime.timezone.utc),
            ),
            # Spring forward (2nd Sunday of March 2026 = 2026-03-08): 23-hour ET day
            (
                datetime.datetime(2026, 3, 8, 12, 0, 0, tzinfo=datetime.timezone.utc),
                "2026-03-08",
                datetime.datetime(2026, 3, 8, 5, 0, 0, tzinfo=datetime.timezone.utc),
                datetime.datetime(2026, 3, 9, 4, 0, 0, tzinfo=datetime.timezone.utc),
            ),
            # Summer EDT (UTC-4): 03:59:59Z is prev ET day; 04:00:00Z is new ET day
            (
                datetime.datetime(2026, 7, 15, 3, 59, 59, tzinfo=datetime.timezone.utc),
                "2026-07-14",
                datetime.datetime(2026, 7, 14, 4, 0, 0, tzinfo=datetime.timezone.utc),
                datetime.datetime(2026, 7, 15, 4, 0, 0, tzinfo=datetime.timezone.utc),
            ),
            (
                datetime.datetime(2026, 7, 15, 4, 0, 0, tzinfo=datetime.timezone.utc),
                "2026-07-15",
                datetime.datetime(2026, 7, 15, 4, 0, 0, tzinfo=datetime.timezone.utc),
                datetime.datetime(2026, 7, 16, 4, 0, 0, tzinfo=datetime.timezone.utc),
            ),
            # Fall back (1st Sunday of November 2026 = 2026-11-01): 25-hour ET day
            (
                datetime.datetime(2026, 11, 1, 12, 0, 0, tzinfo=datetime.timezone.utc),
                "2026-11-01",
                datetime.datetime(2026, 11, 1, 4, 0, 0, tzinfo=datetime.timezone.utc),
                datetime.datetime(2026, 11, 2, 5, 0, 0, tzinfo=datetime.timezone.utc),
            ),
        ]
        for dt, exp_day, exp_start, exp_end in cases:
            self.assertEqual(sb_ledger._et_day_bounds_utc_fallback(dt), (exp_day, exp_start, exp_end))
            self.assertEqual(sb_ledger._et_day_bounds_utc(dt), (exp_day, exp_start, exp_end))

        # Force fallback path when ZoneInfoNotFoundError is raised
        import zoneinfo
        with mock.patch.object(zoneinfo, "ZoneInfo", side_effect=zoneinfo.ZoneInfoNotFoundError("no tzdata")):
            self.assertEqual(
                sb_ledger._et_day_bounds_utc(datetime.datetime(2026, 7, 15, 12, 0, 0, tzinfo=datetime.timezone.utc)),
                (
                    "2026-07-15",
                    datetime.datetime(2026, 7, 15, 4, 0, 0, tzinfo=datetime.timezone.utc),
                    datetime.datetime(2026, 7, 16, 4, 0, 0, tzinfo=datetime.timezone.utc),
                ),
            )

        # 2. get_daily_summary ET-midnight (comms/fetchur) + 24h rolling (puzzler/superpairs)
        events = [
            # Before ET midnight (03:30Z on 2026-07-15 = 23:30 EDT on 2026-07-14) -> NOT in 2026-07-15 ET day
            {
                "profile_name": "Banana",
                "utc_ts": "2026-07-15T03:30:00Z",
                "utc_day": "2026-07-15",
                "event_type": "hotm_commission",
                "detail": "Prev ET Comm",
                "source_file": "latest.log",
                "occurrence_idx": 0,
            },
            {
                "profile_name": "Banana",
                "utc_ts": "2026-07-15T03:35:00Z",
                "utc_day": "2026-07-15",
                "event_type": "fetchur_done",
                "detail": "Fetchur",
                "source_file": "latest.log",
                "occurrence_idx": 0,
            },
            # After ET midnight (04:30Z = 00:30 EDT on 2026-07-15) -> IN 2026-07-15 ET day
            {
                "profile_name": "Banana",
                "utc_ts": "2026-07-15T04:30:00Z",
                "utc_day": "2026-07-15",
                "event_type": "hotm_commission",
                "detail": "Curr ET Comm",
                "source_file": "latest.log",
                "occurrence_idx": 0,
            },
            # Rolling 24h window relative to 2026-07-15T12:00:00Z:
            # 11:59Z yesterday (>24h ago) -> excluded; 12:05Z yesterday (23h55m ago, prev UTC & ET day) -> included!
            {
                "profile_name": "Banana",
                "utc_ts": "2026-07-14T11:59:00Z",
                "utc_day": "2026-07-14",
                "event_type": "experiment_superpairs",
                "detail": "Superpairs",
                "source_file": "2026-07-14-1.log.gz",
                "occurrence_idx": 0,
            },
            {
                "profile_name": "Banana",
                "utc_ts": "2026-07-14T12:05:00Z",
                "utc_day": "2026-07-14",
                "event_type": "puzzler_done",
                "detail": "Puzzler",
                "source_file": "2026-07-14-1.log.gz",
                "occurrence_idx": 0,
            },
        ]
        sb_ledger.insert_events(self.conn, events)
        now_edt = datetime.datetime(2026, 7, 15, 12, 0, 0, tzinfo=datetime.timezone.utc)
        summary = sb_ledger.get_daily_summary(self.conn, "Banana", now_utc=now_edt)
        self.assertEqual(summary["utc_day"], "2026-07-15")
        self.assertEqual(summary["et_day"], "2026-07-15")
        self.assertEqual(summary["et_reset_in_str"], "16h 0m")
        self.assertEqual(summary["hotm_commissions"], 1)
        self.assertFalse(summary["fetchur_done"])
        self.assertEqual(summary["experiments_superpairs"], 0)
        self.assertTrue(summary["puzzler_done"])

    def test_chest_opens_profile_scoped_min_ts_and_kuudra(self):
        events = [
            {
                "profile_name": "Bingo",
                "utc_ts": "2026-12-01T00:00:00Z",
                "utc_day": "2026-12-01",
                "event_type": "hotm_commission",
                "detail": "Old Bingo",
                "source_file": "2026-12-01-1.log.gz",
                "occurrence_idx": 0,
            },
            {
                "profile_name": "Banana",
                "utc_ts": "2026-12-18T10:00:00Z",
                "utc_day": "2026-12-18",
                "event_type": "dungeon_chest_open",
                "detail": "OBSIDIAN",
                "source_file": "latest.log",
                "occurrence_idx": 0,
            },
            {
                "profile_name": "Banana",
                "utc_ts": "2026-12-18T10:15:00Z",
                "utc_day": "2026-12-18",
                "event_type": "kuudra_chest_open",
                "detail": "PAID",
                "source_file": "latest.log",
                "occurrence_idx": 0,
            },
        ]
        sb_ledger.insert_events(self.conn, events)
        exp_cov = int(datetime.datetime(2026, 12, 18, 10, 0, 0, tzinfo=datetime.timezone.utc).timestamp() * 1000)
        d_opens, d_cov = sb_ledger.get_dungeon_chest_opens(self.conn, "Banana")
        k_opens, k_cov = sb_ledger.get_kuudra_chest_opens(self.conn, "Banana")
        self.assertEqual(len(d_opens), 1)
        self.assertEqual(d_cov, exp_cov)
        self.assertEqual(len(k_opens), 1)
        self.assertEqual(k_cov, exp_cov)


class TestMcLocal(unittest.TestCase):
    GMT7 = datetime.timezone(datetime.timedelta(hours=7))

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self._tmp.name)
        self.db_path = self.tmp_path / "data" / "ledger.db"
        self.conn = sb_ledger.init_db(self.db_path)

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def test_utc_bucket_early_morning_gmt7(self):
        lines = [
            "[01:07:02] [Render thread/INFO]: [CHAT] LAVA SPRINGS MITHRIL Commission Complete! Visit the King to claim your rewards!",
            "[20:33:19] [Render thread/INFO]: [CHAT] TITANIUM MINER Commission Complete! Visit the King to claim your rewards!",
        ]
        events, prof = mc_local.parse_chat_lines(
            lines,
            base_local_date=datetime.date(2026, 12, 18),
            source_file="2026-12-18-1.log.gz",
            default_profile="Banana",
            local_tz=self.GMT7,
        )
        self.assertEqual(prof, "Banana")
        self.assertEqual(len(events), 2)
        self.assertEqual(events[0]["utc_ts"], "2026-12-17T18:07:02Z")
        self.assertEqual(events[0]["utc_day"], "2026-12-17")
        self.assertEqual(events[1]["utc_ts"], "2026-12-18T13:33:19Z")
        self.assertEqual(events[1]["utc_day"], "2026-12-18")

    def test_midnight_wraparound_inside_single_log(self):
        lines = [
            "[23:55:00] [Render thread/INFO]: [CHAT] RAMPART'S QUARRY MITHRIL Commission Complete! Visit the King to claim your rewards!",
            "[00:05:00] [Render thread/INFO]: [CHAT] ROYAL MINES TITANIUM Commission Complete! Visit the King to claim your rewards!",
        ]
        events, _ = mc_local.parse_chat_lines(
            lines,
            base_local_date=datetime.date(2026, 12, 17),
            source_file="2026-12-17-1.log.gz",
            default_profile="Banana",
            local_tz=self.GMT7,
        )
        self.assertEqual(len(events), 2)
        self.assertEqual(events[0]["utc_ts"], "2026-12-17T16:55:00Z")
        self.assertEqual(events[0]["utc_day"], "2026-12-17")
        self.assertEqual(events[1]["utc_ts"], "2026-12-17T17:05:00Z")
        self.assertEqual(events[1]["utc_day"], "2026-12-17")

    def test_chat_patches_suffix_and_all_verified_patterns(self):
        lines = [
            "[02:10:48] [Render thread/INFO]: [CHAT]     §7§8+§a1,200 HOTF Exp §e(Daily Bonus)",
            "[02:10:48] [Render thread/INFO]: [CHAT]     §7§8+§a1,200 HOTF Exp §e(Daily Bonus) (2)",
            "[02:10:48] [Render thread/INFO]: [CHAT]   STARLYN CONTEST REWARDS CLAIMED",
            "[02:10:49] [Render thread/INFO]: [CHAT] You claimed the Superpairs rewards!",
            "[02:10:50] [Render thread/INFO]: [CHAT] You claimed the Chronomatron rewards!",
            "[02:10:51] [Render thread/INFO]: [CHAT] You claimed the Ultrasequencer rewards!",
            "[02:10:52] [Render thread/INFO]: [CHAT] TITANIUM MINER Commission Complete! Visit the King to claim your rewards!",
            "[02:10:53] [Render thread/INFO]: [CHAT]     Your dimensional infusion has been consumed!",
            "[02:10:54] [Render thread/INFO]: [CHAT] You have met 5/7 Kings. A reward may follow.",
            "[02:10:55] [Render thread/INFO]: [CHAT]                               Level 36 ➡ [37]",
            "[02:10:56] [Render thread/INFO]: [CHAT]   §6§lCOLLECTION LEVEL UP §eMithril §8IV➜§eV",
            "[02:10:57] [Render thread/INFO]: [CHAT] [NPC] Fetchur: thanks thats probably what i needed",
            "[02:10:58] [Render thread/INFO]: [CHAT] [NPC] Puzzler: Nice! You solved it!",
        ]
        events, _ = mc_local.parse_chat_lines(
            lines,
            base_local_date=datetime.date(2026, 12, 18),
            source_file="latest.log",
            default_profile="Banana",
            local_tz=self.GMT7,
        )
        self.assertEqual(len(events), 13)
        self.assertEqual(events[0]["event_type"], "hotf_starlyn_daily")
        self.assertEqual(events[1]["event_type"], "hotf_starlyn_daily")
        self.assertEqual(events[0]["detail"], "+1,200 HOTF Exp (Daily Bonus)")
        self.assertEqual(events[1]["detail"], "+1,200 HOTF Exp (Daily Bonus)")
        self.assertNotEqual(events[0]["occurrence_idx"], events[1]["occurrence_idx"])
        self.assertEqual(sb_ledger.insert_events(self.conn, events), 13)

        types = [e["event_type"] for e in events]
        self.assertEqual(
            types,
            [
                "hotf_starlyn_daily",
                "hotf_starlyn_daily",
                "hotf_starlyn_claim",
                "experiment_superpairs",
                "experiment_addon",
                "experiment_addon",
                "hotm_commission",
                "rift_infusion_consumed",
                "king_talked",
                "sb_level_up",
                "collection_level_up",
                "fetchur_done",
                "puzzler_done",
            ],
        )
        self.assertEqual(events[4]["detail"], "Chronomatron")
        self.assertEqual(events[5]["detail"], "Ultrasequencer")
        self.assertEqual(events[6]["detail"], "TITANIUM MINER")
        self.assertEqual(events[8]["detail"], "5/7")
        self.assertEqual(events[9]["detail"], "37")
        self.assertIn("Mithril", events[10]["detail"])
        self.assertIn("V", events[10]["detail"])

    def test_profile_switch_isolates_bingo_events(self):
        lines = [
            "[12:00:00] [Render thread/INFO]: [CHAT] §aYou are playing on profile: §eBingo",
            "[12:05:00] [Render thread/INFO]: [CHAT] LAVA SPRINGS MITHRIL Commission Complete! Visit the King to claim your rewards!",
            "[12:10:00] [Render thread/INFO]: [CHAT] §aYou are playing on profile: §eBanana (2)",
            "[12:15:00] [Render thread/INFO]: [CHAT] TITANIUM MINER Commission Complete! Visit the King to claim your rewards!",
        ]
        events, ending = mc_local.parse_chat_lines(
            lines,
            base_local_date=datetime.date(2026, 12, 18),
            source_file="latest.log",
            default_profile="Banana",
            local_tz=self.GMT7,
        )
        self.assertEqual(ending, "Banana")
        self.assertEqual(len(events), 2)
        self.assertEqual(events[0]["profile_name"], "Bingo")
        self.assertEqual(events[1]["profile_name"], "Banana")

    def test_skyocean_chests_and_corrupt_json_resilience(self):
        inst = self.tmp_path / "mc_inst"
        uuid_dashless = "00000000000040008000000000000001"
        uuid_dashed = "00000000-0000-4000-8000-000000000001"

        # Valid SkyOcean chests.json with dict custom_name and nested extra list
        chests_path = inst / "config" / "skyocean" / "data" / uuid_dashed / "Banana" / "chests.json"
        chests_path.parent.mkdir(parents=True, exist_ok=True)
        chests_payload = {
            "@skyocean:data": [
                {
                    "item_stack": {
                        "id": "minecraft:player_head",
                        "components": {
                            "minecraft:custom_name": {"text": "Wheat Minion VII", "color": "blue"},
                            "minecraft:custom_data": {"id": "WHEAT_GENERATOR_7"},
                        },
                    },
                    "slot": 0,
                    "pos": [5, 100, 3],
                    "pos2": [6, 100, 3],
                },
                {
                    "item_stack": {
                        "id": "minecraft:diamond_pickaxe",
                        "count": 2,
                        "components": {
                            "minecraft:custom_name": {
                                "text": "",
                                "extra": [{"text": "Refined "}, {"text": "Mithril Pickaxe"}],
                            },
                            "minecraft:custom_data": {"id": "MITHRIL_PICKAXE"},
                        },
                    },
                    "slot": 1,
                    "pos": [5, 100, 3],
                },
                {
                    "item_stack": {
                        "id": "minecraft:emerald",
                        "count": 64,
                        "components": {
                            "minecraft:custom_name": ["§aEnchanted ", {"text": "Emerald"}],
                            "minecraft:custom_data": {"id": "ENCHANTED_EMERALD"},
                        },
                    },
                    "slot": 2,
                    "pos": [8, 100, 3],
                },
            ]
        }
        chests_path.write_text(json.dumps(chests_payload), encoding="utf-8")

        chests = mc_local.read_skyocean_chests(inst, uuid_dashless, "Banana")
        self.assertEqual(len(chests), 3)
        self.assertEqual(chests[0], {"name": "Wheat Minion VII", "id": "WHEAT_GENERATOR_7", "count": 1, "pos": [5, 100, 3]})
        self.assertEqual(chests[1], {"name": "Refined Mithril Pickaxe", "id": "MITHRIL_PICKAXE", "count": 2, "pos": [5, 100, 3]})
        self.assertEqual(chests[2], {"name": "Enchanted Emerald", "id": "ENCHANTED_EMERALD", "count": 64, "pos": [8, 100, 3]})

        # Corrupt SkyHanni & SkyBlockAPI JSON + valid partial SkyBlockAPI JSON + corrupt .log.gz
        sh_path = inst / "config" / "skyhanni" / "config.json"
        sh_path.parent.mkdir(parents=True, exist_ok=True)
        sh_path.write_text("{corrupt json", encoding="utf-8")

        sbapi_dir = inst / "config" / "skyblockapi"
        sbapi_dir.mkdir(parents=True, exist_ok=True)
        (sbapi_dir / "effects.json").write_text("{broken", encoding="utf-8")
        (sbapi_dir / "currency.json").write_text(
            json.dumps({"@skyblockapi:data": {uuid_dashed: {"Banana": {"purse": 123.0, "coopBank": 5000.0}}}}),
            encoding="utf-8",
        )

        logs_dir = inst / "logs"
        logs_dir.mkdir(parents=True, exist_ok=True)
        (logs_dir / "2026-12-17-1.log.gz").write_bytes(b"not a real gzip stream")
        with gzip.open(logs_dir / "2026-12-18-1.log.gz", "wt", encoding="utf-8") as gz:
            gz.write("[10:00:00] [Render thread/INFO]: [CHAT] You have met 6/7 Kings. A reward may follow.\n")

        bf = mc_local.backfill_logs(self.conn, inst, default_profile="Banana", local_tz=self.GMT7)
        self.assertEqual(bf["events_added"], 1)
        self.assertEqual(len(bf["errors"]), 1)
        self.assertIn("2026-12-17-1.log.gz", bf["errors"][0])

        # Re-running backfill skips already-ingested valid gz without duplicating events
        bf2 = mc_local.backfill_logs(self.conn, inst, default_profile="Banana", local_tz=self.GMT7)
        self.assertEqual(bf2["events_added"], 0)

        merged = mc_local.read_all_local_snapshots(inst, uuid_dashless, "Banana", conn=self.conn)
        self.assertEqual(merged["local_currency"]["purse"], 123.0)
        self.assertEqual(merged["island_chests_count"], 3)
        self.assertEqual(merged["kings_met"], 6)
        self.assertGreaterEqual(len(merged["errors"]), 2)

    def test_skyhanni_skyblockapi_snapshots_and_latest_log_midnight_anchor(self):
        inst = self.tmp_path / "mc_inst_2"
        uuid_dashless = "00000000000040008000000000000001"
        uuid_dashed = "00000000-0000-4000-8000-000000000001"

        sh_path = inst / "config" / "skyhanni" / "config.json"
        sh_path.parent.mkdir(parents=True, exist_ok=True)
        sh_path.write_text(
            json.dumps(
                {
                    "storage": {
                        "players": {
                            uuid_dashed: {
                                "profiles": {
                                    "banana": {
                                        "minions": {"1.5:100.0:2.5": {"displayName": "Redstone Minion 7", "lastClicked": 123}},
                                        "mining": {"kingsTalkedTo": ["King Brammor", "King Emkam"]},
                                        "bazaarOrders": {"buyOrders": {"ENCHANTED_REDSTONE": {}}, "sellOffers": {}},
                                        "chocolateFactory": {"rawChocPerSecond": 3625, "chocolateMultiplier": 1.183, "currentRabbits": 31, "maxRabbits": 40},
                                        "powderTracker": {"totalChestPicked": 29, "rewards": {"GEMSTONE_POWDER": 10480}},
                                        "experimentation": {"dryStreak": {"attemptsSince": 3, "xpSince": 433500}},
                                        "stats": {"health": 739.0, "mining_speed": 692.0},
                                    }
                                }
                            }
                        }
                    }
                }
            ),
            encoding="utf-8",
        )

        sbapi_dir = inst / "config" / "skyblockapi"
        sbapi_dir.mkdir(parents=True, exist_ok=True)
        (sbapi_dir / "effects.json").write_text(
            json.dumps({"@skyblockapi:data": {uuid_dashed: {"Banana": {"boosterCookieExpireTime": 1797606286610, "godPotionDuration": 0}}}}),
            encoding="utf-8",
        )
        (sbapi_dir / "personal_compactor.json").write_text(
            json.dumps({"@skyblockapi:data": {uuid_dashed: {"Banana": {"sack_threshold": {"mining": False}, "items": {"mining": {"item:enchanted_coal": True}}}}}}),
            encoding="utf-8",
        )
        (sbapi_dir / "crystal_data.json").write_text(
            json.dumps({"@skyblockapi:data": {uuid_dashed: {"Banana": {"crystals": {"JADE": "FOUND", "AMBER": "NOT_FOUND"}}}}}),
            encoding="utf-8",
        )
        (sbapi_dir / "community_center.json").write_text(
            json.dumps({"@skyblockapi:data": {uuid_dashed: {"rank": "new_player", "gems": 75, "bitsAvailable": {}}}}),
            encoding="utf-8",
        )
        (sbapi_dir / "currency.json").write_text(
            json.dumps({"@skyblockapi:data": {uuid_dashed: {"Banana": {"purse": 5.0, "coopBank": 17500000}}}}),
            encoding="utf-8",
        )

        # latest.log spanning midnight: 23:55 -> 00:05 GMT+7 on mtime 2026-12-18 00:05:10+07:00
        logs_dir = inst / "logs"
        logs_dir.mkdir(parents=True, exist_ok=True)
        latest = logs_dir / "latest.log"
        latest.write_text(
            "[23:55:00] [Render thread/INFO]: [CHAT] LAVA SPRINGS MITHRIL Commission Complete! Visit the King to claim your rewards!\n"
            "[00:05:00] [Render thread/INFO]: [CHAT] TITANIUM MINER Commission Complete! Visit the King to claim your rewards!\n",
            encoding="utf-8",
        )
        mtime_dt = datetime.datetime(2026, 12, 18, 0, 5, 10, tzinfo=self.GMT7)
        os.utime(latest, (mtime_dt.timestamp(), mtime_dt.timestamp()))

        bf = mc_local.backfill_logs(self.conn, inst, default_profile="Banana", local_tz=self.GMT7)
        self.assertEqual(bf["events_added"], 2)
        rows = self.conn.execute("SELECT utc_ts FROM events ORDER BY utc_ts ASC").fetchall()
        self.assertEqual([r[0] for r in rows], ["2026-12-17T16:55:00Z", "2026-12-17T17:05:00Z"])

        merged = mc_local.read_all_local_snapshots(inst, uuid_dashless, "Banana", conn=self.conn)
        self.assertEqual(len(merged["placed_minions"]), 1)
        self.assertEqual(merged["placed_minions"][0]["name"], "Redstone Minion 7")
        self.assertEqual(merged["bazaar_orders"]["buy_count"], 1)
        self.assertEqual(merged["bazaar_orders"]["sell_count"], 0)
        self.assertEqual(merged["crystals"]["JADE"], "FOUND")
        self.assertEqual(merged["community_center"]["gems"], 75)
        self.assertEqual(merged["kings_met"], 2)
        self.assertEqual(merged["errors"], [])

        self.assertEqual(mc_local.get_mc_instance_dir({"mc_instance_dir": str(inst)}), inst)
        self.assertIsNone(mc_local.get_mc_instance_dir({}))

    def test_read_skyblockapi_election_and_attributes(self):
        inst = self.tmp_path / "mc_inst_election_attr"
        uuid_dashless = "00000000000040008000000000000001"
        uuid_dashed = "00000000-0000-4000-8000-000000000001"
        sbapi_dir = inst / "config" / "skyblockapi"
        sbapi_dir.mkdir(parents=True, exist_ok=True)

        # Missing files degrade cleanly
        self.assertEqual(
            mc_local.read_skyblockapi_election(inst),
            {"mayor": {"id": "", "perks": []}, "minister": {"id": "", "perks": []}, "next_mayor_time": 0},
        )
        self.assertEqual(mc_local.read_skyblockapi_attributes(inst, uuid_dashless, "Banana"), {})

        # Valid election.json directly under @skyblockapi:data (no UUID nesting)
        (sbapi_dir / "election.json").write_text(
            json.dumps(
                {
                    "@skyblockapi:version": 0,
                    "@skyblockapi:data": {
                        "mayor": {"id": "cole", "perks": ["Prospection", "Mining Fiesta"]},
                        "minister": {"id": "paul", "perks": ["EZPZ"]},
                        "next_mayor_time": 1798500000000,
                    },
                }
            ),
            encoding="utf-8",
        )
        election = mc_local.read_skyblockapi_election(inst)
        self.assertEqual(election["mayor"], {"id": "cole", "perks": ["Prospection", "Mining Fiesta"]})
        self.assertEqual(election["minister"], {"id": "paul", "perks": ["EZPZ"]})
        self.assertEqual(election["next_mayor_time"], 1798500000000)

        sb_snap = mc_local.read_skyblockapi_snapshot(inst, uuid_dashless, "Banana")
        self.assertEqual(sb_snap["local_election"], election)

        merged = mc_local.read_all_local_snapshots(inst, uuid_dashless, "Banana", conn=self.conn)
        self.assertEqual(merged["local_election"], election)

        # Valid attribute_data.json with negative sentinel, mixed case, and profile isolation
        (sbapi_dir / "attribute_data.json").write_text(
            json.dumps(
                {
                    "@skyblockapi:version": 0,
                    "@skyblockapi:data": {
                        uuid_dashed: {
                            "Banana": {
                                "attribute:C12": {"owned": -1, "syphoned": 3, "rarity": "COMMON"},
                                "attribute:e26": {"owned": 4, "syphoned": -2, "rarity": "EPIC"},
                            },
                            "Bingo": {
                                "attribute:c1": {"owned": 5, "syphoned": 1, "rarity": "COMMON"},
                            },
                        }
                    },
                }
            ),
            encoding="utf-8",
        )
        attrs_banana = mc_local.read_skyblockapi_attributes(inst, uuid_dashless, "Banana")
        self.assertEqual(
            attrs_banana,
            {
                "c12": {"owned": 0, "syphoned": 3, "rarity": "COMMON"},
                "e26": {"owned": 4, "syphoned": 0, "rarity": "EPIC"},
            },
        )
        attrs_bingo = mc_local.read_skyblockapi_attributes(inst, uuid_dashless, "Bingo")
        self.assertEqual(
            attrs_bingo,
            {"c1": {"owned": 5, "syphoned": 1, "rarity": "COMMON"}},
        )

        # Corrupt election.json fallback
        (sbapi_dir / "election.json").write_text("{corrupt", encoding="utf-8")
        self.assertEqual(
            mc_local.read_skyblockapi_election(inst),
            {"mayor": {"id": "", "perks": []}, "minister": {"id": "", "perks": []}, "next_mayor_time": 0},
        )
        sb_snap_corrupt = mc_local.read_skyblockapi_snapshot(inst, uuid_dashless, "Banana")
        self.assertTrue(any("election.json" in err for err in sb_snap_corrupt["errors"]))

    def test_reconcile_croesus_unopened_with_chat_chest_opens(self):
        # 1. Chat parser captures all 6 Dungeon chest tiers including stacked (2)/(3)/(4)
        lines = [
            "[13:35:34] [Render thread/INFO]: [CHAT]   OBSIDIAN CHEST REWARDS",
            "[13:35:37] [Render thread/INFO]: [CHAT]   WOOD CHEST REWARDS",
            "[13:35:40] [Render thread/INFO]: [CHAT]   BEDROCK CHEST REWARDS",
            "[13:35:42] [Render thread/INFO]: [CHAT]   WOOD CHEST REWARDS (2)",
            "[13:35:45] [Render thread/INFO]: [CHAT]   GOLD CHEST REWARDS",
            "[13:35:46] [Render thread/INFO]: [CHAT]   DIAMOND CHEST REWARDS",
            "[13:35:47] [Render thread/INFO]: [CHAT]   EMERALD CHEST REWARDS",
        ]
        events, _ = mc_local.parse_chat_lines(
            lines,
            base_local_date=datetime.date(2026, 12, 28),
            source_file="latest.log",
            default_profile="Banana",
            local_tz=self.GMT7,
        )
        chest_events = [e for e in events if e["event_type"] == "dungeon_chest_open"]
        self.assertEqual(
            [e["detail"] for e in chest_events],
            ["OBSIDIAN", "WOOD", "BEDROCK", "WOOD", "GOLD", "DIAMOND", "EMERALD"],
        )

        # Helper to build synthetic SkyHanni runs (epoch ms)
        t0 = 1_798_438_000_000
        def _run(offset_sec: int, state: str, floor: str = "F5", ms_frac: int = 500) -> dict:
            rt = t0 + offset_sec * 1000 + ms_frac
            return {"floor": floor, "run_time_ms": rt, "expires_in_sec": 100_000 + offset_sec, "open_state": state}

        # 2. SkyHanni stale-last-chest case: 4 runs (3 OPENED + 1 UNOPENED) + 4 opens -> 0 unopened
        runs_4 = [_run(0, "OPENED"), _run(240, "OPENED"), _run(480, "OPENED"), _run(720, "UNOPENED")]
        opens_4 = [t0 + 760_000, t0 + 763_000, t0 + 766_000, t0 + 768_000]
        self.assertEqual(
            mc_local.reconcile_croesus_unopened(runs_4, opens_4, log_coverage_start_ms=t0 - 60_000),
            [],
        )

        # 3. Truly 1 chest still unopened: 4 runs (2 OPENED + 2 UNOPENED) + 3 opens -> 1 unopened (NOT blind -1)
        runs_3_opened = [_run(0, "OPENED"), _run(240, "OPENED"), _run(480, "UNOPENED", "F5"), _run(720, "UNOPENED", "F6")]
        opens_3 = [t0 + 760_000, t0 + 763_000, t0 + 766_000]
        rem = mc_local.reconcile_croesus_unopened(runs_3_opened, opens_3, log_coverage_start_ms=t0 - 60_000)
        self.assertEqual(len(rem), 1)
        self.assertEqual(rem[0]["floor"], "F6")

        # 4. Truly 2 unopened with 0 opens -> still 2 unopened
        runs_0_opened = [_run(0, "UNOPENED", "F5"), _run(300, "UNOPENED", "F6")]
        self.assertEqual(
            len(mc_local.reconcile_croesus_unopened(runs_0_opened, [], log_coverage_start_ms=t0 - 60_000)),
            2,
        )

        # 5. Same-second boss-room open (runTime 720.970s vs whole-second log 720.000s) -> 0 unopened
        runs_same_sec = [_run(720, "UNOPENED", "F5", ms_frac=970)]
        self.assertEqual(
            mc_local.reconcile_croesus_unopened(runs_same_sec, [t0 + 720_000], log_coverage_start_ms=t0 - 60_000),
            [],
        )

        # 6. Dungeon Chest Key (KEY_USED consumes 2 opens) does NOT erase a separate UNOPENED run
        runs_key = [_run(0, "KEY_USED", "F5"), _run(300, "UNOPENED", "F7")]
        opens_key = [t0 + 60_000, t0 + 65_000]
        rem_key = mc_local.reconcile_croesus_unopened(runs_key, opens_key, log_coverage_start_ms=t0 - 60_000)
        self.assertEqual([r["floor"] for r in rem_key], ["F7"])

        # 7. Expired/pre-existing chest open never goes negative to erase a later UNOPENED run
        runs_future = [_run(500, "UNOPENED", "F5")]
        opens_old = [t0 + 10_000, t0 + 20_000]
        rem_future = mc_local.reconcile_croesus_unopened(runs_future, opens_old, log_coverage_start_ms=t0 - 60_000)
        self.assertEqual(len(rem_future), 1)

    def test_end_to_end_croesus_reconciliation_with_parser_version_upgrade(self):
        inst = self.tmp_path / "mc_inst_croesus"
        uuid_dashless = "00000000000040008000000000000099"
        uuid_dashed = "00000000-0000-4000-8000-000000000099"

        # Simulate 2 runs on 2026-12-28 GMT+7: run 1 at 13:30:06 (OPENED), run 2 at 13:34:53 (UNOPENED stale)
        dt_r1 = datetime.datetime(2026, 12, 28, 13, 30, 6, 490_000, tzinfo=self.GMT7)
        dt_r2 = datetime.datetime(2026, 12, 28, 13, 34, 53, 970_000, tzinfo=self.GMT7)
        dt_now = datetime.datetime(2026, 12, 28, 14, 0, 0, tzinfo=self.GMT7)

        sh_path = inst / "config" / "skyhanni" / "config.json"
        sh_path.parent.mkdir(parents=True, exist_ok=True)
        sh_path.write_text(
            json.dumps(
                {
                    "storage": {
                        "players": {
                            uuid_dashed: {
                                "profiles": {
                                    "banana": {
                                        "dungeons": {
                                            "runs": [
                                                {"runTime": int(dt_r2.timestamp() * 1000), "floor": "F5", "openState": "UNOPENED"},
                                                {"runTime": int(dt_r1.timestamp() * 1000), "floor": "F5", "openState": "OPENED"},
                                            ]
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            ),
            encoding="utf-8",
        )

        logs_dir = inst / "logs"
        logs_dir.mkdir(parents=True, exist_ok=True)
        gz_path = logs_dir / "2026-12-28-1.log.gz"
        with gzip.open(gz_path, "wt", encoding="utf-8") as gz:
            gz.write("[13:35:34] [Render thread/INFO]: [CHAT]   OBSIDIAN CHEST REWARDS\n")
            gz.write("[13:35:37] [Render thread/INFO]: [CHAT]   WOOD CHEST REWARDS\n")

        # Pretend this .log.gz was already ingested under an older parser version (before dungeon_chest_open existed)
        st = gz_path.stat()
        sb_ledger.mark_file_ingested(self.conn, gz_path.name, st.st_size, st.st_mtime)

        bf = mc_local.backfill_logs(self.conn, inst, default_profile="Banana", local_tz=self.GMT7)
        self.assertEqual(bf["events_added"], 2)

        merged = mc_local.read_all_local_snapshots(
            inst,
            uuid_dashless,
            "Banana",
            conn=self.conn,
            now_ms=int(dt_now.timestamp() * 1000),
        )
        self.assertEqual(merged["croesus_unopened"], [])

    def test_log_parser_version_starlyn_claim_all_and_hotf8_whispers(self):
        self.assertEqual(mc_local.LOG_PARSER_VERSION, "5")
        lines = [
            # Claim All summary block without "(Daily Bonus)"
            "[12:00:00] [Render thread/INFO]: [CHAT]   STARLYN CONTEST REWARDS CLAIMED",
            "[12:00:00] [Render thread/INFO]: [CHAT]     §a+4,100 HOTF Exp",
            # Explicit (Daily Bonus) followed by base reward -> must NOT double-count
            "[12:05:00] [Render thread/INFO]: [CHAT]   STARLYN CONTEST REWARDS CLAIMED",
            "[12:05:00] [Render thread/INFO]: [CHAT]     §7§8+§a1,200 HOTF Exp §e(Daily Bonus)",
            "[12:05:00] [Render thread/INFO]: [CHAT]     §a+2,900 HOTF Exp",
            # Small non-daily Claim All (< 1200) -> no daily bonus
            "[12:10:00] [Render thread/INFO]: [CHAT]   STARLYN CONTEST REWARDS CLAIMED",
            "[12:10:00] [Render thread/INFO]: [CHAT]     §a+600 HOTF Exp",
            # HOTF 8 Whisper daily bonuses (explicit + inside Claim All)
            "[12:15:00] [Render thread/INFO]: [CHAT]     §a+1,200 Forest Whispers (Daily Bonus)",
            "[12:20:00] [Render thread/INFO]: [CHAT]   STARLYN CONTEST REWARDS CLAIMED",
            "[12:20:00] [Render thread/INFO]: [CHAT]     §a+1,200 Desert Whispers",
            # Normal foraging whisper outside Starlyn claim -> ignored
            "[12:25:00] [Render thread/INFO]: [CHAT]     §a+1,200 Forest Whispers",
        ]
        events, _ = mc_local.parse_chat_lines(
            lines,
            base_local_date=datetime.date(2026, 12, 28),
            source_file="latest.log",
            default_profile="Banana",
            local_tz=self.GMT7,
        )
        dailies = [e for e in events if e["event_type"] == "hotf_starlyn_daily"]
        claims = [e for e in events if e["event_type"] == "hotf_starlyn_claim"]
        self.assertEqual(len(claims), 4)
        self.assertEqual(len(dailies), 4)

    def test_rift_free_charge_tracked_separately_without_double_counting_infusions(self):
        lines = [
            "[14:00:00] [Render thread/INFO]: [CHAT] §5INFUSED! §r§dUsed one of your free Rift charges!",
            "[14:00:12] [Render thread/INFO]: [CHAT] §5Your dimensional infusion has been consumed!",
            "[14:30:00] [Render thread/INFO]: [CHAT] §5Your dimensional infusion has been consumed!",
        ]
        events, _ = mc_local.parse_chat_lines(
            lines,
            base_local_date=datetime.date(2026, 12, 29),
            source_file="latest.log",
            default_profile="Banana",
            local_tz=self.GMT7,
        )
        self.assertEqual(
            [(e["event_type"], e["detail"]) for e in events],
            [
                ("rift_free_charge_used", "free_charge"),
                ("rift_infusion_consumed", "consumed"),
                ("rift_infusion_consumed", "consumed"),
            ],
        )

        db_path = self.tmp_path / "rift_free_charge.db"
        conn = sb_ledger.init_db(db_path)
        try:
            self.assertEqual(sb_ledger.insert_events(conn, events), 3)
            now_utc = datetime.datetime(2026, 12, 29, 8, 0, 0, tzinfo=datetime.timezone.utc)
            summary = sb_ledger.get_daily_summary(conn, "Banana", now_utc=now_utc)
            # Paired INFUSED! + consumed = 1 infusion (not 2!), plus 1 paid infusion = 2 total infusions, 1 free
            self.assertEqual(summary["rift_infusions"], 2)
            self.assertEqual(summary["rift_free_charges"], 1)
            hist = sb_ledger.get_history(conn, "Banana", days=2, now_utc=now_utc)
            self.assertEqual(hist[0]["rift_infusions"], 2)
            self.assertEqual(hist[0]["rift_free_charges"], 1)
        finally:
            conn.close()

    def test_kuudra_chest_open_parsing_and_separate_croesus_queues(self):
        lines = [
            "[13:00:00] [Render thread/INFO]: [CHAT]   FREE CHEST REWARDS",
            "[13:05:00] [Render thread/INFO]: [CHAT]   PAID CHEST REWARDS",
            "[13:10:00] [Render thread/INFO]: [CHAT]   KUUDRA CHEST REWARDS",
            "[13:15:00] [Render thread/INFO]: [CHAT]   WOOD CHEST REWARDS",
        ]
        events, _ = mc_local.parse_chat_lines(
            lines,
            base_local_date=datetime.date(2026, 12, 28),
            source_file="latest.log",
            default_profile="Banana",
            local_tz=self.GMT7,
        )
        self.assertEqual(
            [(e["event_type"], e["detail"]) for e in events],
            [
                ("kuudra_chest_open", "FREE"),
                ("kuudra_chest_open", "PAID"),
                ("kuudra_chest_open", "KUUDRA"),
                ("dungeon_chest_open", "WOOD"),
            ],
        )

        t0 = 1_798_438_000_000
        runs = [
            {"floor": "F6", "run_time_ms": t0, "expires_in_sec": 100_000, "open_state": "UNOPENED"},
            {"floor": "T4", "run_time_ms": t0 + 60_000, "expires_in_sec": 100_060, "open_state": "UNOPENED"},
        ]
        # 1 Dungeon open clears F6 ONLY; T4 stays unopened
        rem1 = mc_local.reconcile_croesus_unopened(
            runs, [t0 + 120_000], kuudra_open_ts_ms=[], log_coverage_start_ms=t0 - 10_000
        )
        self.assertEqual([r["floor"] for r in rem1], ["T4"])

        # 1 Kuudra open clears T4 ONLY; F6 stays unopened
        rem2 = mc_local.reconcile_croesus_unopened(
            runs, [], kuudra_open_ts_ms=[t0 + 120_000], log_coverage_start_ms=t0 - 10_000
        )
        self.assertEqual([r["floor"] for r in rem2], ["F6"])

        # End-to-end read_all_local_snapshots reconciles Kuudra via ledger
        inst = self.tmp_path / "mc_inst_kuudra"
        uuid_dashless = "00000000000040008000000000000088"
        uuid_dashed = "00000000-0000-4000-8000-000000000088"
        dt_f6 = datetime.datetime(2026, 12, 28, 12, 50, 0, tzinfo=self.GMT7)
        dt_t4 = datetime.datetime(2026, 12, 28, 12, 55, 0, tzinfo=self.GMT7)
        dt_now = datetime.datetime(2026, 12, 28, 13, 30, 0, tzinfo=self.GMT7)

        sh_path = inst / "config" / "skyhanni" / "config.json"
        sh_path.parent.mkdir(parents=True, exist_ok=True)
        sh_path.write_text(
            json.dumps({
                "storage": {"players": {uuid_dashed: {"profiles": {"banana": {"dungeons": {"runs": [
                    {"runTime": int(dt_f6.timestamp() * 1000), "floor": "F6", "openState": "UNOPENED"},
                    {"runTime": int(dt_t4.timestamp() * 1000), "floor": "T4", "openState": "UNOPENED"},
                ]}}}}}}
            }),
            encoding="utf-8",
        )
        logs_dir = inst / "logs"
        logs_dir.mkdir(parents=True, exist_ok=True)
        with gzip.open(logs_dir / "2026-12-28-1.log.gz", "wt", encoding="utf-8") as gz:
            gz.write("[13:00:00] [Render thread/INFO]: [CHAT]   PAID CHEST REWARDS\n")
        mc_local.backfill_logs(self.conn, inst, default_profile="Banana", local_tz=self.GMT7)
        merged = mc_local.read_all_local_snapshots(
            inst, uuid_dashless, "Banana", conn=self.conn, now_ms=int(dt_now.timestamp() * 1000)
        )
        self.assertEqual([r["floor"] for r in merged["croesus_unopened"]], ["F6"])

    def test_kuudra_free_plus_paid_pair_coalesces_without_double_pop(self):
        t0 = 1_798_438_000_000
        runs = [
            {"floor": "T4", "run_time_ms": t0, "expires_in_sec": 100_000, "open_state": "UNOPENED"},
            {"floor": "T5", "run_time_ms": t0 + 120_000, "expires_in_sec": 100_120, "open_state": "UNOPENED"},
        ]
        # Single Kuudra run claiming BOTH Free + Paid chests 5s apart -> pops ONLY 1 run (T5 stays unopened)
        rem_pair = mc_local.reconcile_croesus_unopened(
            runs,
            [],
            kuudra_open_ts_ms=[(t0 + 180_000, "FREE"), (t0 + 185_000, "PAID")],
            log_coverage_start_ms=t0 - 10_000,
        )
        self.assertEqual([r["floor"] for r in rem_pair], ["T5"])

        # Two Kuudra runs claimed rapidly with PAID + PAID 5s apart -> pops BOTH runs
        rem_two_paid = mc_local.reconcile_croesus_unopened(
            runs,
            [],
            kuudra_open_ts_ms=[(t0 + 180_000, "PAID"), (t0 + 185_000, "PAID")],
            log_coverage_start_ms=t0 - 10_000,
        )
        self.assertEqual(rem_two_paid, [])

        # End-to-end read_all_local_snapshots via ledger FREE + PAID chat lines
        inst = self.tmp_path / "mc_inst_kuudra_pair"
        uuid_dashless = "00000000000040008000000000000089"
        uuid_dashed = "00000000-0000-4000-8000-000000000089"
        dt_r1 = datetime.datetime(2026, 12, 28, 12, 50, 0, tzinfo=self.GMT7)
        dt_r2 = datetime.datetime(2026, 12, 28, 12, 55, 0, tzinfo=self.GMT7)
        dt_now = datetime.datetime(2026, 12, 28, 13, 30, 0, tzinfo=self.GMT7)

        sh_path = inst / "config" / "skyhanni" / "config.json"
        sh_path.parent.mkdir(parents=True, exist_ok=True)
        sh_path.write_text(
            json.dumps({
                "storage": {"players": {uuid_dashed: {"profiles": {"banana": {"dungeons": {"runs": [
                    {"runTime": int(dt_r1.timestamp() * 1000), "floor": "T4", "openState": "UNOPENED"},
                    {"runTime": int(dt_r2.timestamp() * 1000), "floor": "T5", "openState": "UNOPENED"},
                ]}}}}}}
            }),
            encoding="utf-8",
        )
        logs_dir = inst / "logs"
        logs_dir.mkdir(parents=True, exist_ok=True)
        with gzip.open(logs_dir / "2026-12-28-1.log.gz", "wt", encoding="utf-8") as gz:
            gz.write("[13:00:00] [Render thread/INFO]: [CHAT]   FREE CHEST REWARDS\n")
            gz.write("[13:00:05] [Render thread/INFO]: [CHAT]   PAID CHEST REWARDS\n")
        conn_pair = sb_ledger.init_db(self.tmp_path / "data" / "ledger_pair.db")
        try:
            mc_local.backfill_logs(conn_pair, inst, default_profile="Banana", local_tz=self.GMT7)
            merged_pair = mc_local.read_all_local_snapshots(
                inst, uuid_dashless, "Banana", conn=conn_pair, now_ms=int(dt_now.timestamp() * 1000)
            )
        finally:
            conn_pair.close()
        self.assertEqual([r["floor"] for r in merged_pair["croesus_unopened"]], ["T5"])

    def test_read_skyblocker_accessories_shapes_uuids_and_resilience(self):
        uuid_dashless = "00000000000040008000000000000011"
        uuid_dashed = "00000000-0000-4000-8000-000000000011"
        prof_dashless = "11111111222243338444555555555555"
        prof_dashed = "11111111-2222-4333-8444-555555555555"

        # Missing file / None instance_dir
        self.assertEqual(
            mc_local.read_skyblocker_accessories(None, uuid_dashless, prof_dashless),
            {"accessories": [], "recombobulated": [], "errors": []},
        )
        inst_missing = self.tmp_path / "mc_acc_missing"
        self.assertEqual(
            mc_local.read_skyblocker_accessories(inst_missing, uuid_dashless, prof_dashless),
            {"accessories": [], "recombobulated": [], "errors": []},
        )

        # List shape [accessories, None] with dashed UUID in file, dashless lookup
        inst1 = self.tmp_path / "mc_acc_1"
        acc_path1 = inst1 / "config" / "skyblocker" / "collected_accessories.json"
        acc_path1.parent.mkdir(parents=True, exist_ok=True)
        acc_path1.write_text(
            json.dumps({uuid_dashed: {prof_dashed: [["WOLF_TALISMAN", "VAMPIRE_DENTIST_RELIC"], None]}}),
            encoding="utf-8",
        )
        res1 = mc_local.read_skyblocker_accessories(inst1, uuid_dashless, prof_dashless)
        self.assertEqual(
            res1,
            {
                "accessories": ["WOLF_TALISMAN", "VAMPIRE_DENTIST_RELIC"],
                "recombobulated": [],
                "errors": [],
            },
        )

        # List shape [accessories, recomb_list] with dashless UUID in file, dashed lookup
        acc_path1.write_text(
            json.dumps({uuid_dashless: {prof_dashless: [["WOLF_RING", "BLOOD_DONOR_ARTIFACT"], ["BLOOD_DONOR_ARTIFACT"]]}}),
            encoding="utf-8",
        )
        res2 = mc_local.read_skyblocker_accessories(inst1, uuid_dashed, prof_dashed)
        self.assertEqual(
            res2,
            {
                "accessories": ["WOLF_RING", "BLOOD_DONOR_ARTIFACT"],
                "recombobulated": ["BLOOD_DONOR_ARTIFACT"],
                "errors": [],
            },
        )

        # Dict shape fallback
        acc_path1.write_text(
            json.dumps(
                {
                    uuid_dashed: {
                        prof_dashless: {
                            "accessories": ["AGARIMOON_RING"],
                            "recombobulatedAccessories": ["AGARIMOON_RING"],
                        }
                    }
                }
            ),
            encoding="utf-8",
        )
        res3 = mc_local.read_skyblocker_accessories(inst1, uuid_dashless, prof_dashed)
        self.assertEqual(
            res3,
            {
                "accessories": ["AGARIMOON_RING"],
                "recombobulated": ["AGARIMOON_RING"],
                "errors": [],
            },
        )

        # Corrupt JSON returns empty lists + error entry
        acc_path1.write_text("{bad json", encoding="utf-8")
        res4 = mc_local.read_skyblocker_accessories(inst1, uuid_dashless, prof_dashless)
        self.assertEqual(res4["accessories"], [])
        self.assertEqual(res4["recombobulated"], [])
        self.assertEqual(len(res4["errors"]), 1)
        self.assertIn("collected_accessories.json", res4["errors"][0])

    def test_v5_chat_events_and_player_chat_negatives(self):
        sbe_escaped = (
            "---------------------------------\\n\\n"
            "            The Catacombs - F5\\n\\n"
            "         Defeated Livid in 03m 01s\\n"
            "               Score: 312 (S+)\\n"
            "+6,821.3 Cata EXP  +4,617.5 Berserk EXP"
        )
        sbe_m5_nodur = (
            "---------------------------------\n\n"
            "            The Catacombs - M5\n\n"
            "               Score: 300 (S)"
        )
        sbe_entrance = "The Catacombs - Entrance\\nDefeated The Watcher in 01m 12s\\nScore: 280 (S)"
        lines = [
            f"[12:00:00] [Render thread/INFO]: [CHAT] {sbe_escaped}",
            f"[12:05:00] [Render thread/INFO]: [CHAT] {sbe_m5_nodur}",
            f"[12:06:00] [Render thread/INFO]: [CHAT] {sbe_entrance}",
            "[12:10:00] [Render thread/INFO]: [CHAT] §eTeam Score: §a305 §7(§d§lS+§7)",
            "[12:15:00] [Render thread/INFO]: [CHAT]   NICE! SLAYER BOSS SLAIN!",
            "[12:20:00] [Render thread/INFO]: [CHAT] RARE DROP! Glacite Jewel (+42\ue01a Magic Find)",
            "[12:20:00] [Render thread/INFO]: [CHAT] RARE DROP! Glacite Jewel (+42\ue01a Magic Find) (2)",
            "[12:21:00] [Render thread/INFO]: [CHAT] CRAZY RARE DROP! (Nature Spirit) (+119 Magic Find)",
            "[12:22:00] [Render thread/INFO]: [CHAT] VERY RARE DROP! Ender Pearl",
            "[12:23:00] [Render thread/INFO]: [CHAT] PRAY RNGESUS DROP! Overflux Capacitor (+150 Magic Find)",
            "[12:24:00] [Render thread/INFO]: [CHAT] PET DROP! Baby Yeti (+88\ue01a Magic Find)",
            "[12:25:00] [Render thread/INFO]: [CHAT] INSANE DROP! Necron's Handle\ue01a (+200\ue01a Magic Find)",
            "[12:30:00] [Render thread/INFO]: [CHAT] §6§lBESTIARY §r§b§lCrypt Dreadlord §7§8XVI §8➡§b §bXVII",
            "[12:35:00] [Render thread/INFO]: [CHAT]   §b§lSKILL LEVEL UP §3Mining §8XXVIII➜§3XXIX",
            # Negative: player chat must NEVER match
            "[12:40:00] [Render thread/INFO]: [CHAT] [MVP+] Foo: RARE DROP! Necron's Handle",
            "[12:41:00] [Render thread/INFO]: [CHAT] [515] ⚜ ♲ [MVP+] MrEnes0: CRAZY RARE DROP! (Nature Spirit) (+119 Magic Find)",
            "[12:42:00] [Render thread/INFO]: [CHAT] [MVP+] Bob: NICE! SLAYER BOSS SLAIN!",
            "[12:43:00] [Render thread/INFO]: [CHAT] [MVP+] Bob: Team Score: 312 (S+)",
            "[12:44:00] [Render thread/INFO]: [CHAT] [MVP+] Bob: The Catacombs - F5 Score: 312 (S+)",
            "[12:45:00] [Render thread/INFO]: [CHAT] [MVP+] Bob: SKILL LEVEL UP Mining XXVIII➜XXIX",
            "[12:46:00] [Render thread/INFO]: [CHAT] [MVP+] Bob: BESTIARY Crypt Dreadlord XVI ➡ XVII",
        ]
        events, _ = mc_local.parse_chat_lines(
            lines,
            base_local_date=datetime.date(2026, 12, 30),
            source_file="latest.log",
            default_profile="Banana",
            local_tz=self.GMT7,
        )
        got = [(e["event_type"], e["detail"], e["occurrence_idx"]) for e in events]
        self.assertEqual(
            got,
            [
                ("dungeon_run_complete", "F5 Score 312 (S+) 03m 01s", 0),
                ("dungeon_run_complete", "M5 Score 300 (S)", 0),
                ("dungeon_run_complete", "Entrance Score 280 (S) 01m 12s", 0),
                ("dungeon_run_complete", "Score 305 (S+)", 0),
                ("slayer_boss_slain", "slain", 0),
                ("rare_drop", "Glacite Jewel", 0),
                ("rare_drop", "Glacite Jewel", 1),
                ("rare_drop", "(Nature Spirit)", 0),
                ("rare_drop", "Ender Pearl", 0),
                ("rare_drop", "Overflux Capacitor", 0),
                ("rare_drop", "Baby Yeti", 0),
                ("rare_drop", "Necron's Handle", 0),
                ("bestiary_level_up", "Crypt Dreadlord XVI->XVII", 0),
                ("skill_level_up", "Mining XXVIII->XXIX", 0),
            ],
        )

        # Ledger counters + milestones verification
        db_path = self.tmp_path / "v5_events.db"
        conn = sb_ledger.init_db(db_path)
        try:
            self.assertEqual(sb_ledger.insert_events(conn, events), 14)
            now_utc = datetime.datetime(2026, 12, 30, 8, 0, 0, tzinfo=datetime.timezone.utc)
            summary = sb_ledger.get_daily_summary(conn, "Banana", now_utc=now_utc)
            self.assertEqual(summary["dungeon_runs"], 4)
            self.assertEqual(summary["slayer_bosses"], 1)
            self.assertEqual(summary["rare_drops"], 7)
            self.assertTrue(
                any(ev["event_type"] == "rare_drop" and ev["detail"] == "Necron's Handle" for ev in summary["events_today"])
            )

            hist = sb_ledger.get_history(conn, "Banana", days=2, now_utc=now_utc)
            self.assertEqual(len(hist), 1)
            self.assertEqual(hist[0]["dungeon_runs"], 4)
            self.assertEqual(hist[0]["slayer_bosses"], 1)
            self.assertEqual(hist[0]["rare_drops"], 7)
            self.assertIn("Skill Mining XXVIII->XXIX", hist[0]["milestones"])
            self.assertIn("Bestiary Crypt Dreadlord XVI->XVII", hist[0]["milestones"])
            self.assertFalse(any("Glacite Jewel" in m or "Necron's Handle" in m for m in hist[0]["milestones"]))
        finally:
            conn.close()

    def test_v5_roman_40_to_60_and_dungeon_sbe_redos_guard(self):
        import time as _time

        lines = [
            "[12:00:00] [Render thread/INFO]: [CHAT] SKILL LEVEL UP Farming XXXIX ➜ XL",
            "[12:01:00] [Render thread/INFO]: [CHAT] SKILL LEVEL UP Mining XLIX ➜ L",
            "[12:02:00] [Render thread/INFO]: [CHAT] SKILL LEVEL UP Enchanting LIX ➜ LX",
            "[12:03:00] [Render thread/INFO]: [CHAT] BESTIARY Crypt Ghoul XXXIX ➜ XL",
        ]
        events, _ = mc_local.parse_chat_lines(
            lines,
            base_local_date=datetime.date(2026, 12, 30),
            source_file="latest.log",
            default_profile="Banana",
            local_tz=self.GMT7,
        )
        got = [(e["event_type"], e["detail"]) for e in events]
        self.assertEqual(
            got,
            [
                ("skill_level_up", "Farming XXXIX->XL"),
                ("skill_level_up", "Mining XLIX->L"),
                ("skill_level_up", "Enchanting LIX->LX"),
                ("bestiary_level_up", "Crypt Ghoul XXXIX->XL"),
            ],
        )

        # ReDoS guard: missing Score: with many literal \n must fail fast
        t0 = _time.monotonic()
        self.assertIsNone(mc_local._DUNGEON_SBE_RE.match("The Catacombs - F7 " + (r"\n" * 30)))
        elapsed = _time.monotonic() - t0
        self.assertLess(elapsed, 0.1)

        # Real SBE dungeon summary lines still match
        m1 = mc_local._DUNGEON_SBE_RE.match(
            "---------------------------------\\n\\n"
            "            The Catacombs - F5\\n\\n"
            "         Defeated Livid in 03m 01s\\n"
            "               Score: 312 (S+)\\n"
        )
        self.assertIsNotNone(m1)
        self.assertEqual(m1.groups(), ("F5", "03m 01s", "312", "S+"))
        m2 = mc_local._DUNGEON_SBE_RE.match(
            "The Catacombs - Entrance\\nDefeated The Watcher in 01m 12s\\nScore: 280 (S)"
        )
        self.assertIsNotNone(m2)
        self.assertEqual(m2.groups(), ("Entrance", "01m 12s", "280", "S"))

    def test_v5_modpack_readers_degradation_and_snapshot_wiring(self):
        uuid_dashless = "3168e3dcaf9b43ff98b2d3d72e12cb30"
        uuid_dashed = "3168e3dc-af9b-43ff-98b2-d3d72e12cb30"
        profile_id = "35ac7a2e-8174-4ccb-8bc8-dca206fec9ee"

        # 1. Missing directory / None degrades cleanly to {}
        missing_inst = self.tmp_path / "missing_inst"
        self.assertEqual(mc_local.read_skyblockapi_slayer(None, uuid_dashless, "Banana"), {})
        self.assertEqual(mc_local.read_skyblockapi_slayer(missing_inst, uuid_dashless, "Banana"), {})
        self.assertEqual(mc_local.read_skyblocker_dungeon_splits(None, uuid_dashless, profile_id), {})
        self.assertEqual(mc_local.read_skyblocker_dungeon_splits(missing_inst, uuid_dashless, profile_id), {})
        self.assertEqual(mc_local.read_skyhanni_fairy_souls(None, uuid_dashless, "Banana"), {})
        self.assertEqual(mc_local.read_skyhanni_fairy_souls(missing_inst, uuid_dashless, "Banana"), {})
        self.assertEqual(mc_local.read_skyhanni_slayer_data(None, uuid_dashless, "Banana"), {})
        self.assertEqual(mc_local.read_skyhanni_slayer_data(missing_inst, uuid_dashless, "Banana"), {})

        # 2. Corrupt JSON degrades cleanly to {}
        corrupt_inst = self.tmp_path / "corrupt_inst"
        (corrupt_inst / "config" / "skyblockapi").mkdir(parents=True, exist_ok=True)
        (corrupt_inst / "config" / "skyblockapi" / "slayer.json").write_text("{bad", encoding="utf-8")
        (corrupt_inst / "config" / "skyblocker").mkdir(parents=True, exist_ok=True)
        (corrupt_inst / "config" / "skyblocker" / "dungeon_split_bests.json").write_text("{bad", encoding="utf-8")
        (corrupt_inst / "config" / "skyhanni").mkdir(parents=True, exist_ok=True)
        (corrupt_inst / "config" / "skyhanni" / "config.json").write_text("{bad", encoding="utf-8")
        self.assertEqual(mc_local.read_skyblockapi_slayer(corrupt_inst, uuid_dashless, "Banana"), {})
        self.assertEqual(mc_local.read_skyblocker_dungeon_splits(corrupt_inst, uuid_dashless, profile_id), {})
        self.assertEqual(mc_local.read_skyhanni_fairy_souls(corrupt_inst, uuid_dashless, "Banana"), {})
        self.assertEqual(mc_local.read_skyhanni_slayer_data(corrupt_inst, uuid_dashless, "Banana"), {})

        # 3. Valid files with mixed UUID/profile casing
        inst = self.tmp_path / "valid_v5_inst"
        (inst / "config" / "skyblockapi").mkdir(parents=True, exist_ok=True)
        (inst / "config" / "skyblockapi" / "slayer.json").write_text(
            json.dumps(
                {
                    "@skyblockapi:version": 1,
                    "@skyblockapi:data": {
                        uuid_dashed: {
                            "BANANA": {
                                "slayers": {
                                    "REVENANT_HORROR": {"xp": 9260, "meterXp": 9230},
                                    "TARANTULA_BROODFATHER": {"xp": 277, "meterXp": 115},
                                }
                            }
                        }
                    },
                }
            ),
            encoding="utf-8",
        )
        (inst / "config" / "skyblocker").mkdir(parents=True, exist_ok=True)
        (inst / "config" / "skyblocker" / "dungeon_split_bests.json").write_text(
            json.dumps(
                {
                    uuid_dashless: {
                        profile_id: {
                            "F1": {
                                "skyblocker.dungeons.splits.portalEntry": 4414,
                                "skyblocker.dungeons.splits.bonzo": 8049,
                            },
                            "F5": {
                                "skyblocker.dungeons.splits.livid": 12050,
                            },
                        }
                    }
                }
            ),
            encoding="utf-8",
        )
        (inst / "config" / "skyhanni").mkdir(parents=True, exist_ok=True)
        (inst / "config" / "skyhanni" / "config.json").write_text(
            json.dumps(
                {
                    "misc": {"fastFairySouls": True},
                    "storage": {
                        "players": {
                            uuid_dashed: {
                                "profiles": {
                                    "banana": {
                                        "fairySouls": {
                                            "totalFound": {"HUB": 81, "THE_END": 0},
                                            "found": {"HUB": ["1,2,3", "4,5,6"], "GOLD_MINES": ["7,8,9"]},
                                        },
                                        "slayerRngMeter": {
                                            "Revenant Horror": {"currentMeter": 9230, "gainPerBoss": 500, "goalNeeded": -1, "itemGoal": "?"},
                                            "": {"currentMeter": -1, "gainPerBoss": -1, "goalNeeded": -1, "itemGoal": "?"},
                                            "Sven Packmaster": {"currentMeter": -1, "gainPerBoss": 250},
                                        },
                                        "slayerProfitData": {
                                            "Revenant Horror IV": {"slayerSpawnCost": 50000, "slayerCompletedCount": 18, "migrated": True},
                                            "": {"slayerSpawnCost": 0, "slayerCompletedCount": 0, "migrated": False},
                                        },
                                    }
                                }
                            }
                        }
                    },
                }
            ),
            encoding="utf-8",
        )

        self.assertEqual(
            mc_local.read_skyblockapi_slayer(inst, uuid_dashless, "Banana"),
            {
                "REVENANT_HORROR": {"xp": 9260, "meter_xp": 9230},
                "TARANTULA_BROODFATHER": {"xp": 277, "meter_xp": 115},
            },
        )
        self.assertEqual(
            mc_local.read_skyblocker_dungeon_splits(inst, uuid_dashed, profile_id.replace("-", "")),
            {
                "F1": {
                    "skyblocker.dungeons.splits.portalEntry": 4414,
                    "skyblocker.dungeons.splits.bonzo": 8049,
                },
                "F5": {
                    "skyblocker.dungeons.splits.livid": 12050,
                },
            },
        )
        self.assertEqual(
            mc_local.read_skyhanni_fairy_souls(inst, uuid_dashless, "Banana"),
            {
                "fast_fairy_souls_enabled": True,
                "total_found": {"HUB": 81, "THE_END": 0},
                "found_coords_count": {"HUB": 2, "GOLD_MINES": 1},
            },
        )
        self.assertEqual(
            mc_local.read_skyhanni_slayer_data(inst, uuid_dashless, "Banana"),
            {
                "rng_meter": {
                    "Revenant Horror": {"currentMeter": 9230, "gainPerBoss": 500, "goalNeeded": -1, "itemGoal": "?"},
                },
                "profit_summary": {
                    "Revenant Horror IV": {"completed_count": 18, "spawn_cost": 50000.0},
                },
            },
        )

        merged = mc_local.read_all_local_snapshots(
            inst, uuid_dashless, "Banana", conn=self.conn, profile_id=profile_id
        )
        self.assertIn("REVENANT_HORROR", merged["slayer_api"])
        self.assertIn("F5", merged["dungeon_splits"])
        self.assertTrue(merged["fairy_souls"]["fast_fairy_souls_enabled"])
        self.assertEqual(merged["fairy_souls"]["total_found"]["HUB"], 81)
        self.assertIn("Revenant Horror", merged["slayer_skyhanni"]["rng_meter"])
        self.assertEqual(merged["slayer_skyhanni"]["profit_summary"]["Revenant Horror IV"]["completed_count"], 18)


class TestWatcher(unittest.TestCase):
    GMT7 = datetime.timezone(datetime.timedelta(hours=7))

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self._tmp.name)
        self.db_path = self.tmp_path / "data" / "ledger.db"
        self.conn = sb_ledger.init_db(self.db_path)
        self.inst_dir = self.tmp_path / "mc_inst"
        self.logs_dir = self.inst_dir / "logs"
        self.logs_dir.mkdir(parents=True, exist_ok=True)

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def test_poll_once_tails_new_lines_and_recovers_from_truncation(self):
        latest = self.logs_dir / "latest.log"
        line1 = "[10:00:00] [Render thread/INFO]: [CHAT] LAVA SPRINGS MITHRIL Commission Complete! Visit the King to claim your rewards!\n"
        latest.write_text(line1, encoding="utf-8")
        t1 = datetime.datetime(2026, 12, 18, 10, 0, 5, tzinfo=self.GMT7)
        os.utime(latest, (t1.timestamp(), t1.timestamp()))

        state = {}
        r1 = sb_watch.poll_once(self.conn, self.inst_dir, "Banana", state, local_tz=self.GMT7, now_utc=t1.astimezone(datetime.timezone.utc))
        self.assertEqual(r1["new_events"], 1)
        self.assertFalse(r1["rotated"])
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM events").fetchone()[0], 1)

        # Append 1 more commission -> poll_once adds 1 more event (total 2, no dup)
        line2 = "[10:05:00] [Render thread/INFO]: [CHAT] TITANIUM MINER Commission Complete! Visit the King to claim your rewards!\n"
        with open(latest, "a", encoding="utf-8") as f:
            f.write(line2)
        t2 = datetime.datetime(2026, 12, 18, 10, 5, 5, tzinfo=self.GMT7)
        os.utime(latest, (t2.timestamp(), t2.timestamp()))

        r2 = sb_watch.poll_once(self.conn, self.inst_dir, "Banana", state, local_tz=self.GMT7, now_utc=t2.astimezone(datetime.timezone.utc))
        self.assertEqual(r2["new_events"], 1)
        self.assertFalse(r2["rotated"])
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM events").fetchone()[0], 2)

        # No-op poll adds 0 events
        r_noop = sb_watch.poll_once(self.conn, self.inst_dir, "Banana", state, local_tz=self.GMT7, now_utc=t2.astimezone(datetime.timezone.utc))
        self.assertEqual(r_noop["new_events"], 0)
        self.assertFalse(r_noop["rotated"])

        # Truncate & overwrite latest.log with brand-new session containing 1 Rift infusion
        line3 = "[11:00:00] [Render thread/INFO]: [CHAT] Your dimensional infusion has been consumed!\n"
        latest.write_text(line3, encoding="utf-8")
        t3 = datetime.datetime(2026, 12, 18, 11, 0, 5, tzinfo=self.GMT7)
        os.utime(latest, (t3.timestamp(), t3.timestamp()))

        r3 = sb_watch.poll_once(self.conn, self.inst_dir, "Banana", state, local_tz=self.GMT7, now_utc=t3.astimezone(datetime.timezone.utc))
        self.assertTrue(r3["rotated"])
        self.assertEqual(r3["new_events"], 1)
        types = [row[0] for row in self.conn.execute("SELECT event_type FROM events ORDER BY id ASC").fetchall()]
        self.assertEqual(types, ["hotm_commission", "hotm_commission", "rift_infusion_consumed"])
        self.assertEqual(
            sb_ledger.get_state(self.conn, "last_heartbeat_utc"),
            t3.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        )

    def test_poll_once_detects_first_line_hash_rotation_and_new_gz(self):
        latest = self.logs_dir / "latest.log"
        latest.write_text("[10:00:00] [Render thread/INFO]: [CHAT] [NPC] Fetchur: thanks\n", encoding="utf-8")
        t1 = datetime.datetime(2026, 12, 18, 10, 0, 5, tzinfo=self.GMT7)
        os.utime(latest, (t1.timestamp(), t1.timestamp()))

        state = {}
        r1 = sb_watch.poll_once(self.conn, self.inst_dir, "Banana", state, local_tz=self.GMT7, now_utc=t1.astimezone(datetime.timezone.utc))
        self.assertEqual(r1["new_events"], 1)
        self.assertFalse(r1["rotated"])

        # Overwrite with a LARGER file whose first line differs -> still detected as rotated=True
        latest.write_text(
            "[12:00:00] [Render thread/INFO]: [CHAT] LAVA SPRINGS MITHRIL Commission Complete! Visit the King to claim your rewards!\n"
            "[12:01:00] [Render thread/INFO]: [CHAT] [NPC] Puzzler: Nice! You solved it!\n",
            encoding="utf-8",
        )
        with gzip.open(self.logs_dir / "2026-12-18-1.log.gz", "wt", encoding="utf-8") as gz:
            gz.write("[09:00:00] [Render thread/INFO]: [CHAT] You claimed the Superpairs rewards!\n")

        t2 = datetime.datetime(2026, 12, 18, 12, 1, 5, tzinfo=self.GMT7)
        os.utime(latest, (t2.timestamp(), t2.timestamp()))

        r2 = sb_watch.poll_once(self.conn, self.inst_dir, "Banana", state, local_tz=self.GMT7, now_utc=t2.astimezone(datetime.timezone.utc))
        self.assertTrue(r2["rotated"])
        self.assertEqual(r2["new_events"], 3)

        # Subsequent poll skips already-ingested .log.gz
        r3 = sb_watch.poll_once(self.conn, self.inst_dir, "Banana", state, local_tz=self.GMT7, now_utc=t2.astimezone(datetime.timezone.utc))
        self.assertEqual(r3["new_events"], 0)
        self.assertFalse(r3["rotated"])

    def test_poll_once_preserves_profile_and_midnight_wrap_across_tails(self):
        latest = self.logs_dir / "latest.log"
        latest.write_text(
            "[23:55:00] [Render thread/INFO]: [CHAT] §aYou are playing on profile: §eBingo\n",
            encoding="utf-8",
        )
        t1 = datetime.datetime(2026, 12, 17, 23, 55, 10, tzinfo=self.GMT7)
        os.utime(latest, (t1.timestamp(), t1.timestamp()))

        state = {}
        r1 = sb_watch.poll_once(self.conn, self.inst_dir, "Banana", state, local_tz=self.GMT7, now_utc=t1.astimezone(datetime.timezone.utc))
        self.assertEqual(r1["new_events"], 0)

        with open(latest, "a", encoding="utf-8") as f:
            f.write("[00:05:00] [Render thread/INFO]: [CHAT] TITANIUM MINER Commission Complete! Visit the King to claim your rewards!\n")
        t2 = datetime.datetime(2026, 12, 18, 0, 5, 10, tzinfo=self.GMT7)
        os.utime(latest, (t2.timestamp(), t2.timestamp()))

        r2 = sb_watch.poll_once(self.conn, self.inst_dir, "Banana", state, local_tz=self.GMT7, now_utc=t2.astimezone(datetime.timezone.utc))
        self.assertEqual(r2["new_events"], 1)
        row = self.conn.execute("SELECT profile_name, utc_ts, utc_day FROM events").fetchone()
        self.assertEqual(row, ("Bingo", "2026-12-17T17:05:00Z", "2026-12-17"))

    def test_stale_pid_lock_is_reclaimed(self):
        pid_path = self.tmp_path / "data" / "watcher.pid"
        pid_path.parent.mkdir(parents=True, exist_ok=True)
        pid_path.write_text("99999999", encoding="utf-8")

        self.assertFalse(sb_watch.is_pid_running(99999999))
        self.assertTrue(sb_watch.is_pid_running(os.getpid()))

        acquired = sb_watch.acquire_pid_lock(pid_path)
        self.assertEqual(acquired, os.getpid())
        self.assertEqual(pid_path.read_text(encoding="utf-8").strip(), str(os.getpid()))

        sb_watch.release_pid_lock(pid_path)
        self.assertFalse(pid_path.exists())

    def test_active_pid_lock_rejects_duplicate(self):
        pid_path = self.tmp_path / "data" / "watcher.pid"
        pid_path.parent.mkdir(parents=True, exist_ok=True)
        other_pid = os.getpid() + 12345
        pid_path.write_text(str(other_pid), encoding="utf-8")

        orig_check = sb_watch.is_pid_running
        try:
            sb_watch.is_pid_running = lambda pid: pid == other_pid
            with self.assertRaises(RuntimeError):
                sb_watch.acquire_pid_lock(pid_path)
        finally:
            sb_watch.is_pid_running = orig_check

        # release_pid_lock must not delete another process's lock
        sb_watch.release_pid_lock(pid_path)
        self.assertTrue(pid_path.exists())

    def test_watcher_log_rotation(self):
        log_path = self.tmp_path / "data" / "watcher.log"
        old_path = self.tmp_path / "data" / "watcher.log.old"
        sb_watch.write_watcher_log("A" * 200, log_path=log_path, max_bytes=256)
        self.assertTrue(log_path.exists())
        self.assertFalse(old_path.exists())

        sb_watch.write_watcher_log("B" * 200, log_path=log_path, max_bytes=256)
        sb_watch.write_watcher_log("C" * 50, log_path=log_path, max_bytes=256)
        self.assertTrue(old_path.exists())
        self.assertIn("C" * 50, log_path.read_text(encoding="utf-8"))

    def test_schtasks_command_and_status_formatting(self):
        py_dir = self.tmp_path / "py"
        py_dir.mkdir(parents=True, exist_ok=True)
        py_exe = py_dir / "python.exe"
        pyw_exe = py_dir / "pythonw.exe"
        py_exe.write_bytes(b"")
        pyw_exe.write_bytes(b"")

        install_cmd = sb_watch.build_install_task_cmd(python_exe=py_exe)
        self.assertEqual(install_cmd[:6], ["schtasks", "/Create", "/TN", "SkyblockAgentWatcher", "/SC", "ONLOGON"])
        self.assertIn("/TR", install_cmd)
        tr_val = install_cmd[install_cmd.index("/TR") + 1]
        self.assertIn(str(pyw_exe), tr_val)
        self.assertIn("sb_watch.py", tr_val)
        self.assertTrue(tr_val.endswith(" run"))
        self.assertEqual(install_cmd[-1], "/F")

        uninstall_cmd = sb_watch.build_uninstall_task_cmd()
        self.assertEqual(uninstall_cmd, ["schtasks", "/Delete", "/TN", "SkyblockAgentWatcher", "/F"])

        status_text = sb_watch.format_status(
            self.conn,
            "Banana",
            pid_path=self.tmp_path / "data" / "watcher.pid",
            now_utc=datetime.datetime(2026, 12, 18, 12, 0, 0, tzinfo=datetime.timezone.utc),
        )
        self.assertIn("Stopped", status_text)
        self.assertIn("2026-12-18", status_text)
        self.assertIn("ET ", status_text)
        self.assertIn("(24h)", status_text)
        self.assertIn("HOTM Comms 0/4", status_text)

    def test_stop_watcher_cleans_stale_and_stops_process(self):
        pid_path = self.tmp_path / "data" / "watcher.pid"
        pid_path.parent.mkdir(parents=True, exist_ok=True)
        pid_path.write_text("99999999", encoding="utf-8")

        stopped, msg = sb_watch.stop_watcher(pid_path=pid_path, grace_seconds=0.1)
        self.assertFalse(stopped)
        self.assertIn("not running", msg.lower())
        self.assertFalse(pid_path.exists())

        proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(10)"])
        try:
            self.assertTrue(sb_watch.is_pid_running(proc.pid))
            pid_path.write_text(str(proc.pid), encoding="utf-8")
            stopped2, msg2 = sb_watch.stop_watcher(pid_path=pid_path, grace_seconds=0.1)
            proc.wait(timeout=2)
            self.assertTrue(stopped2)
            self.assertIn(str(proc.pid), msg2)
            self.assertFalse(sb_watch.is_pid_running(proc.pid))
            self.assertFalse(pid_path.exists())
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()

    def test_poll_once_defers_partial_line_and_split_utf8(self):
        latest = self.logs_dir / "latest.log"
        line1 = (
            "[10:00:00] [Render thread/INFO]: [CHAT] LAVA SPRINGS MITHRIL "
            "Commission Complete! Visit the King to claim your rewards!\n"
        ).encode("utf-8")
        line2 = (
            "[10:05:00] [Render thread/INFO]: [CHAT] §aTITANIUM MINER "
            "Commission Complete! Visit the King to claim your rewards!\n"
        ).encode("utf-8")
        split_idx = line2.index(b"\xc2\xa7") + 1  # split mid-char inside UTF-8 '§'
        part2_head, part2_tail = line2[:split_idx], line2[split_idx:]

        latest.write_bytes(line1 + part2_head)
        t1 = datetime.datetime(2026, 12, 18, 10, 0, 5, tzinfo=self.GMT7)
        os.utime(latest, (t1.timestamp(), t1.timestamp()))

        state = {}
        r1 = sb_watch.poll_once(self.conn, self.inst_dir, "Banana", state, local_tz=self.GMT7, now_utc=t1.astimezone(datetime.timezone.utc))
        self.assertEqual(r1["new_events"], 1)
        self.assertEqual(state["offset"], len(line1))
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM events").fetchone()[0], 1)

        # Polling again with no newline still defers consuming the partial line
        r_still_partial = sb_watch.poll_once(self.conn, self.inst_dir, "Banana", state, local_tz=self.GMT7, now_utc=t1.astimezone(datetime.timezone.utc))
        self.assertEqual(r_still_partial["new_events"], 0)
        self.assertEqual(state["offset"], len(line1))

        # Complete line2 by appending the remaining UTF-8 byte + rest of line + '\n'
        with open(latest, "ab") as f:
            f.write(part2_tail)
        t2 = datetime.datetime(2026, 12, 18, 10, 5, 5, tzinfo=self.GMT7)
        os.utime(latest, (t2.timestamp(), t2.timestamp()))

        r2 = sb_watch.poll_once(self.conn, self.inst_dir, "Banana", state, local_tz=self.GMT7, now_utc=t2.astimezone(datetime.timezone.utc))
        self.assertEqual(r2["new_events"], 1)
        self.assertEqual(state["offset"], len(line1) + len(line2))
        rows = self.conn.execute("SELECT event_type, detail FROM events ORDER BY id ASC").fetchall()
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1][0], "hotm_commission")
        self.assertIn("TITANIUM MINER", rows[1][1])

    def test_run_watcher_preserves_stop_sentinel_when_lock_held(self):
        data_dir = self.tmp_path / "data"
        data_dir.mkdir(parents=True, exist_ok=True)
        pid_path = data_dir / "watcher.pid"
        stop_path = data_dir / "watcher.stop"
        log_path = data_dir / "watcher.log"

        proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(10)"])
        try:
            self.assertTrue(sb_watch.is_pid_running(proc.pid))
            pid_path.write_text(str(proc.pid), encoding="utf-8")
            stop_path.write_text("stop\n", encoding="utf-8")

            with contextlib.redirect_stdout(io.StringIO()):
                rc = sb_watch.run_watcher(pid_path=pid_path, log_path=log_path, db_path=self.db_path)

            self.assertEqual(rc, 1)
            self.assertTrue(stop_path.exists())
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()


class TestInspectOffline(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self._tmp.name)
        self.db_path = self.tmp_path / "data" / "ledger.db"
        self.pid_path = self.tmp_path / "data" / "watcher.pid"
        self.detail_path = self.tmp_path / ".cache" / "missing_profile_detail.json"
        self.inst_dir = self.tmp_path / "mc_inst"
        self.cfg_path = self.tmp_path / "profile" / "config.json"
        self.cfg_path.parent.mkdir(parents=True, exist_ok=True)
        self.uuid_dashed = "00000000-0000-4000-8000-000000000001"
        self.uuid_dashless = "00000000000040008000000000000001"
        self.cfg_path.write_text(
            json.dumps({
                "ign": "TestPlayer",
                "uuid": self.uuid_dashless,
                "profile_name": "Banana",
                "mc_instance_dir": str(self.inst_dir),
            }),
            encoding="utf-8",
        )
        self._populate_fixtures()

    def tearDown(self):
        self._tmp.cleanup()

    def _populate_fixtures(self):
        logs_dir = self.inst_dir / "logs"
        logs_dir.mkdir(parents=True, exist_ok=True)
        local_now = datetime.datetime.now().astimezone()
        ts = local_now.strftime("%H:%M:%S")
        (logs_dir / "latest.log").write_text(
            "\n".join([
                f"[{ts}] [Render thread/INFO]: [CHAT] TITANIUM MINER Commission Complete! Visit the King to claim your rewards!",
                f"[{ts}] [Render thread/INFO]: [CHAT] +1,200 HOTF Exp (Daily Bonus)",
                f"[{ts}] [Render thread/INFO]: [CHAT] You claimed the Superpairs rewards!",
                f"[{ts}] [Render thread/INFO]: [CHAT] Your dimensional infusion has been consumed!",
                f"[{ts}] [Render thread/INFO]: [CHAT] [NPC] Fetchur: thanks thats probably what i needed",
                f"[{ts}] [Render thread/INFO]: [CHAT] [NPC] Puzzler: Nice! You solved it!",
            ]) + "\n",
            encoding="utf-8",
        )

        # SkyHanni fixture
        sh_path = self.inst_dir / "config" / "skyhanni" / "config.json"
        sh_path.parent.mkdir(parents=True, exist_ok=True)
        sh_path.write_text(
            json.dumps({
                "storage": {
                    "players": {
                        self.uuid_dashed: {
                            "profiles": {
                                "banana": {
                                    "minions": {
                                        "1.5:100.0:2.5": {"displayName": "Redstone Minion 7", "lastClicked": 123},
                                        "3.5:100.0:2.5": {"displayName": "Lapis Minion 5", "lastClicked": 124},
                                    },
                                    "mining": {"kingsTalkedTo": ["King Brammor", "King Emkam"]},
                                    "bazaarOrders": {
                                        "buyOrders": {"ENCHANTED_REDSTONE": {"amount": 64}},
                                        "sellOffers": {},
                                    },
                                    "stats": {
                                        "health": 739.0,
                                        "defense": 687.0,
                                        "mining_speed": 692.0,
                                        "mining_fortune": 148.6,
                                    },
                                }
                            }
                        }
                    }
                }
            }),
            encoding="utf-8",
        )

        # SkyBlockAPI fixtures
        sbapi_dir = self.inst_dir / "config" / "skyblockapi"
        sbapi_dir.mkdir(parents=True, exist_ok=True)
        future_ms = int((datetime.datetime.now(datetime.timezone.utc).timestamp() + 7200) * 1000)
        (sbapi_dir / "effects.json").write_text(
            json.dumps({"@skyblockapi:data": {self.uuid_dashed: {"Banana": {"boosterCookieExpireTime": future_ms, "godPotionDuration": 3_600_000}}}}),
            encoding="utf-8",
        )
        (sbapi_dir / "personal_compactor.json").write_text(
            json.dumps({"@skyblockapi:data": {self.uuid_dashed: {"Banana": {"sack_threshold": {"mining": False}, "items": {"mining": {"item:enchanted_coal": True, "item:enchanted_cobblestone": False}}}}}}),
            encoding="utf-8",
        )
        (sbapi_dir / "crystal_data.json").write_text(
            json.dumps({"@skyblockapi:data": {self.uuid_dashed: {"Banana": {"crystals": {"JADE": "FOUND", "AMBER": "NOT_FOUND"}}}}}),
            encoding="utf-8",
        )
        (sbapi_dir / "community_center.json").write_text(
            json.dumps({"@skyblockapi:data": {self.uuid_dashed: {"rank": "new_player", "gems": 75, "bitsAvailable": {}}}}),
            encoding="utf-8",
        )
        (sbapi_dir / "currency.json").write_text(
            json.dumps({"@skyblockapi:data": {self.uuid_dashed: {"Banana": {"purse": 500.0, "coopBank": 1000000.0}}}}),
            encoding="utf-8",
        )

        # SkyOcean chests fixture (same item across 4 chests + 1 non-minion item)
        chests_path = self.inst_dir / "config" / "skyocean" / "data" / self.uuid_dashed / "Banana" / "chests.json"
        chests_path.parent.mkdir(parents=True, exist_ok=True)
        chest_entries = [
            {
                "item_stack": {
                    "id": "minecraft:player_head",
                    "count": 1,
                    "components": {
                        "minecraft:custom_name": {"text": "Wheat Minion VII"},
                        "minecraft:custom_data": {"id": "WHEAT_GENERATOR_7"},
                    },
                },
                "slot": 0,
                "pos": [i, 100, 3],
            }
            for i in range(1, 5)
        ] + [
            {
                "item_stack": {
                    "id": "minecraft:emerald",
                    "count": 64,
                    "components": {
                        "minecraft:custom_name": {"text": "Enchanted Emerald"},
                        "minecraft:custom_data": {"id": "ENCHANTED_EMERALD"},
                    },
                },
                "slot": 1,
                "pos": [9, 100, 3],
            }
        ]
        chests_path.write_text(json.dumps({"@skyocean:data": chest_entries}), encoding="utf-8")

        # Seed ledger snapshots for velocity tests
        conn = sb_ledger.init_db(self.db_path)
        try:
            now_utc = datetime.datetime.now(datetime.timezone.utc)
            t0 = now_utc - datetime.timedelta(days=2)
            sb_ledger.record_snapshot(
                conn,
                "Banana",
                {"sb_level": 50.0, "total_cash": 1_000_000, "mp": 200, "hotm_xp": 70_000},
                now_utc=t0,
            )
            sb_ledger.record_snapshot(
                conn,
                "Banana",
                {"sb_level": 52.0, "total_cash": 3_500_000, "mp": 220, "hotm_xp": 80_000},
                now_utc=now_utc,
            )
            sb_ledger.set_state(conn, "last_heartbeat_utc", "2026-12-18T12:00:00Z")
        finally:
            conn.close()

    def _run_inspect_cli(self, *cli_args: str) -> str:
        buf = io.StringIO()
        with (
            mock.patch.object(sb_inspect, "DETAIL_PATH", self.detail_path),
            mock.patch.object(sb_inspect, "CONFIG_PATH", self.cfg_path),
            mock.patch.object(sb_inspect, "DB_PATH", self.db_path),
            mock.patch.object(sb_inspect, "PID_PATH", self.pid_path),
            mock.patch.object(sys, "argv", ["sb_inspect.py", *cli_args]),
            contextlib.redirect_stdout(buf),
        ):
            sb_inspect.main()
        return buf.getvalue()

    def test_show_hotm_prints_forge_slots(self):
        detail = {
            "hotm": {
                "tier": 4,
                "xp": 45000,
                "selected_ability": "mining_speed_boost",
                "greater_mines_visited": True,
                "mithril_powder": {"available": 1000, "spent": 500, "total": 1500},
                "gemstone_powder": {"available": 200, "spent": 100, "total": 300},
                "glacite_powder": {"available": 0, "spent": 0, "total": 0},
                "nodes": {"mining_speed": 10},
            },
            "forge": {
                "unlocked_slots": 4,
                "active_count": 2,
                "ready_count": 1,
                "slots": [
                    {"slot": 1, "id": "REFINED_DIAMOND", "start_time_ms": 1700000000000, "notified": False},
                    {"slot": 2, "id": "MITHRIL_PLATE", "start_time_ms": 1700000100000, "notified": True},
                ],
            },
        }
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            sb_inspect.show_hotm(detail, None)
        out = buf.getvalue()
        self.assertIn("2/4", out)
        self.assertIn("REFINED_DIAMOND", out)
        self.assertIn("MITHRIL_PLATE", out)
        self.assertIn("READY", out)

    def test_offline_sections_registered_and_work_without_detail_file(self):
        self.assertFalse(self.detail_path.exists())
        for key in ("dailies", "history", "local", "island-chests"):
            self.assertIn(key, sb_inspect.HANDLERS)
            self.assertIn(key, sb_inspect.LOCAL_HANDLERS)

        # 1. dailies
        dailies_out = self._run_inspect_cli("dailies")
        self.assertIn("HOTM Comms: 1/4", dailies_out)
        self.assertIn("HOTF Starlyn: 1/3", dailies_out)
        self.assertIn("Superpairs 1/1", dailies_out)
        self.assertIn("Rift Infusions: 1", dailies_out)
        self.assertIn("Fetchur: DONE", dailies_out)
        self.assertIn("Puzzler: DONE", dailies_out)
        self.assertIn("reset in", dailies_out)
        self.assertIn("ET ", dailies_out)
        self.assertIn("(24h)", dailies_out)
        self.assertIn("TITANIUM MINER", dailies_out)

        # 2. history --days 7
        history_out = self._run_inspect_cli("history", "--days", "7")
        self.assertIn("Last 7 day(s)", history_out)
        self.assertIn("Δ SB Level", history_out)
        self.assertIn("Δ Cash", history_out)
        self.assertIn("Δ MP", history_out)
        self.assertIn("Δ HOTM XP", history_out)
        self.assertIn("ETA to HOTM 5", history_out)

        # 3. local
        local_out = self._run_inspect_cli("local")
        self.assertIn("STOPPED", local_out)
        self.assertIn("2026-12-18T12:00:00Z", local_out)
        self.assertIn("last worn", local_out.lower())
        self.assertIn("739", local_out)
        self.assertIn("Redstone Minion 7", local_out)
        self.assertIn("1.5:100.0:2.5", local_out)
        self.assertIn("2/7", local_out)
        self.assertIn("ENCHANTED_REDSTONE", local_out)
        self.assertIn("JADE", local_out)
        self.assertIn("enchanted_coal", local_out)
        self.assertNotIn("enchanted_cobblestone", local_out)
        self.assertIn("Cookie", local_out)
        self.assertIn("GodPot", local_out)
        self.assertIn("75", local_out)

        # 4. island-chests (unfiltered & filtered)
        chests_all = self._run_inspect_cli("island-chests")
        self.assertIn("Wheat Minion VII", chests_all)
        self.assertIn("x4", chests_all)
        self.assertIn("[1, 100, 3]", chests_all)
        self.assertIn("[3, 100, 3]", chests_all)
        self.assertNotIn("[4, 100, 3]", chests_all)
        self.assertIn("+1 more", chests_all)
        self.assertIn("Enchanted Emerald", chests_all)

        chests_filtered = self._run_inspect_cli("island-chests", "--filter", "Minion")
        self.assertIn("Wheat Minion VII", chests_filtered)
        self.assertNotIn("Enchanted Emerald", chests_filtered)

    def test_modpack_602_puzzler_empty_chests_forge_croesus_marketguard_and_bits(self):
        # 1. Real Hypixel Puzzler chat line
        lines = [
            "[00:21:01] [Render thread/INFO]: [CHAT] Puzzler gave you 2,500 Mithril Powder for solving the puzzle!",
        ]
        events, _ = mc_local.parse_chat_lines(
            lines,
            base_local_date=datetime.date(2026, 12, 24),
            source_file="latest.log",
            default_profile="Banana",
            local_tz=datetime.timezone(datetime.timedelta(hours=7)),
        )
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["event_type"], "puzzler_done")

        # 2. SkyOcean chests with empty {} slots and minecraft:air filtered out
        with tempfile.TemporaryDirectory() as td:
            inst = Path(td)
            uuid_dashless = "00000000000040008000000000000001"
            uuid_dashed = "00000000-0000-4000-8000-000000000001"
            profile_id = "11111111-1111-4111-8111-111111111111"
            chests_p = inst / "config" / "skyocean" / "data" / uuid_dashed / "Banana" / "chests.json"
            chests_p.parent.mkdir(parents=True, exist_ok=True)
            chests_p.write_text(
                json.dumps(
                    {
                        "@skyocean:version": 0,
                        "@skyocean:data": [
                            {"item_stack": {}, "slot": 0, "pos": [2, 101, 5]},
                            {"item_stack": {"id": "minecraft:air", "count": 1}, "slot": 1, "pos": [2, 101, 5]},
                            {
                                "item_stack": {
                                    "id": "minecraft:emerald",
                                    "count": 16,
                                    "components": {
                                        "minecraft:custom_name": {"text": "Enchanted Emerald"},
                                        "minecraft:custom_data": {"id": "ENCHANTED_EMERALD"},
                                    },
                                },
                                "slot": 2,
                                "pos": [2, 101, 5],
                            },
                        ],
                    }
                ),
                encoding="utf-8",
            )
            chests = mc_local.read_skyocean_chests(inst, uuid_dashless, "Banana")
            self.assertEqual(len(chests), 1)
            self.assertEqual(chests[0]["id"], "ENCHANTED_EMERALD")
            self.assertEqual(chests[0]["count"], 16)

            # 3. SkyBlockAPI forge.json + dict bitsAvailable
            now_ms = 1_798_050_000_000
            sbapi = inst / "config" / "skyblockapi"
            sbapi.mkdir(parents=True, exist_ok=True)
            (sbapi / "forge.json").write_text(
                json.dumps(
                    {
                        "@skyblockapi:version": 1,
                        "@skyblockapi:data": {
                            uuid_dashed: {
                                "Banana": {
                                    "2": {"skyBlockId": "item:refined_mithril", "expiryTime": now_ms + 3600_000},
                                    "1": {"skyBlockId": "item:refined_diamond", "expiryTime": now_ms - 10_000},
                                }
                            }
                        },
                    }
                ),
                encoding="utf-8",
            )
            (sbapi / "community_center.json").write_text(
                json.dumps(
                    {
                        "@skyblockapi:version": 0,
                        "@skyblockapi:data": {
                            uuid_dashed: {"rank": "new_player", "gems": 75, "bitsAvailable": {"Banana": 4800}}
                        },
                    }
                ),
                encoding="utf-8",
            )
            sb_snap = mc_local.read_skyblockapi_snapshot(inst, uuid_dashless, "Banana", now_ms=now_ms)
            self.assertEqual(sb_snap["community_center"]["bitsAvailable"], 4800)
            self.assertEqual(len(sb_snap["local_forge"]), 2)
            self.assertEqual(sb_snap["local_forge"][0]["slot"], "1")
            self.assertEqual(sb_snap["local_forge"][0]["item_id"], "REFINED_DIAMOND")
            self.assertTrue(sb_snap["local_forge"][0]["ready"])
            self.assertEqual(sb_snap["local_forge"][1]["slot"], "2")
            self.assertFalse(sb_snap["local_forge"][1]["ready"])
            self.assertEqual(sb_snap["local_forge"][1]["remaining_sec"], 3600)

            # 4. SkyHanni Croesus unopened <72h filtering
            sh_p = inst / "config" / "skyhanni" / "config.json"
            sh_p.parent.mkdir(parents=True, exist_ok=True)
            sh_p.write_text(
                json.dumps(
                    {
                        "storage": {
                            "players": {
                                uuid_dashed: {
                                    "profiles": {
                                        "banana": {
                                            "dungeons": {
                                                "runs": [
                                                    {"runTime": now_ms - 10 * 3600_000, "floor": "F6", "openState": "UNOPENED"},
                                                    {"runTime": now_ms - 60 * 3600_000, "floor": "F5", "openState": "UNOPENED"},
                                                    {"runTime": now_ms - 73 * 3600_000, "floor": "F7", "openState": "UNOPENED"},
                                                    {"runTime": now_ms - 1 * 3600_000, "floor": "F5", "openState": "OPENED"},
                                                    {"runTime": now_ms + 3600_000, "floor": "F4", "openState": "UNOPENED"},
                                                ]
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }
                ),
                encoding="utf-8",
            )
            sh_snap = mc_local.read_skyhanni_snapshot(inst, uuid_dashless, "Banana", now_ms=now_ms)
            self.assertEqual(len(sh_snap["croesus_unopened"]), 2)
            self.assertEqual(sh_snap["croesus_unopened"][0]["floor"], "F5")
            self.assertEqual(sh_snap["croesus_unopened"][0]["expires_in_sec"], 12 * 3600)
            self.assertEqual(sh_snap["croesus_unopened"][1]["floor"], "F6")
            self.assertEqual(sh_snap["croesus_unopened"][1]["expires_in_sec"], 62 * 3600)

            # 5. MarketGuard profit_tracker.json
            mg_p = inst / "config" / "scamscreener_marketguard" / "profit_tracker.json"
            mg_p.parent.mkdir(parents=True, exist_ok=True)
            mg_p.write_text(
                json.dumps(
                    {
                        "schemaVersion": 5,
                        "profiles": {
                            profile_id: {
                                "bazaarAllTimeProfit": 89_500_000.0,
                                "auctionHouseAllTimeProfit": -200_000.0,
                                "pendingBazaarOrders": [
                                    {"kind": "BUY_ORDER", "itemId": "HOT_POTATO_BOOK", "itemName": "Hot Potato Book", "quantity": 10, "quotedTotalCoins": 375_000.0, "filled": False},
                                    {"kind": "SELL_OFFER", "itemId": "COAL", "itemName": "Coal", "quantity": 64, "quotedTotalCoins": 1_000.0, "filled": True},
                                ],
                                "pendingAuctionListings": [],
                            }
                        },
                    }
                ),
                encoding="utf-8",
            )
            mg_snap = mc_local.read_marketguard_snapshot(inst, profile_id)
            self.assertEqual(mg_snap["bazaar_all_time_profit"], 89_500_000.0)
            self.assertEqual(len(mg_snap["pending_bazaar_orders"]), 1)
            self.assertEqual(mg_snap["pending_bazaar_orders"][0]["itemName"], "Hot Potato Book")

            # Merged snapshot + show_local rendering
            merged = mc_local.read_all_local_snapshots(
                inst, uuid_dashless, "Banana", profile_id=profile_id, now_ms=now_ms
            )
            self.assertEqual(merged["island_chests_count"], 1)
            self.assertEqual(merged["island_chests_total_items"], 16)
            self.assertEqual(len(merged["local_forge"]), 2)
            self.assertEqual(len(merged["croesus_unopened"]), 2)
            self.assertEqual(len(merged["marketguard"]["pending_bazaar_orders"]), 1)

            cfg_p = inst / "config.json"
            cfg_p.write_text(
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
            buf = io.StringIO()
            with (
                mock.patch.object(sb_inspect, "CONFIG_PATH", cfg_p),
                mock.patch.object(sb_inspect, "DB_PATH", inst / "ledger.db"),
                mock.patch.object(sb_inspect, "PID_PATH", inst / "watcher.pid"),
                mock.patch.object(mc_local, "_now_ms", return_value=now_ms),
                contextlib.redirect_stdout(buf),
            ):
                sb_inspect.show_local(None, None)
            out = buf.getvalue()
            self.assertIn("Local Forge (SkyBlockAPI)", out)
            self.assertIn("REFINED_DIAMOND", out)
            self.assertIn("READY", out)
            self.assertIn("Croesus Unopened (<72h)", out)
            self.assertIn("F6", out)
            self.assertIn("MarketGuard", out)
            self.assertIn("Hot Potato Book", out)
            self.assertIn("BitsAvail=4800", out)

    def test_briefing_registered_and_offline_live_with_tip_controls(self):
        self.assertIn("briefing", sb_inspect.HANDLERS)
        self.assertIn("briefing", sb_inspect.LOCAL_HANDLERS)
        self.assertFalse(self.detail_path.exists())

        profile_id = "11111111-1111-4111-8111-111111111111"
        self.cfg_path.write_text(
            json.dumps({
                "ign": "TestPlayer",
                "uuid": self.uuid_dashless,
                "profile_id": profile_id,
                "profile_name": "Banana",
                "mc_instance_dir": str(self.inst_dir),
            }),
            encoding="utf-8",
        )

        now_ms = int(datetime.datetime.now(datetime.timezone.utc).timestamp() * 1000)
        sbapi_dir = self.inst_dir / "config" / "skyblockapi"
        (sbapi_dir / "election.json").write_text(
            json.dumps({
                "@skyblockapi:version": 0,
                "@skyblockapi:data": {
                    "mayor": {"id": "cole", "perks": ["Prospection", "Mining Fiesta"]},
                    "minister": {"id": "paul", "perks": ["EZPZ"]},
                    "next_mayor_time": now_ms + 86_400_000,
                },
            }),
            encoding="utf-8",
        )
        (sbapi_dir / "forge.json").write_text(
            json.dumps({
                "@skyblockapi:version": 1,
                "@skyblockapi:data": {
                    self.uuid_dashed: {
                        "Banana": {
                            "1": {"skyBlockId": "item:refined_diamond", "expiryTime": now_ms - 10_000},
                            "2": {"skyBlockId": "item:refined_mithril", "expiryTime": now_ms + 3_600_000},
                        }
                    }
                },
            }),
            encoding="utf-8",
        )

        # Add Croesus unopened chest (<72h) to existing SkyHanni config
        sh_path = self.inst_dir / "config" / "skyhanni" / "config.json"
        sh_data = json.loads(sh_path.read_text(encoding="utf-8"))
        sh_data["storage"]["players"][self.uuid_dashed]["profiles"]["banana"]["dungeons"] = {
            "runs": [
                {"runTime": now_ms - 10 * 3600_000, "floor": "F6", "openState": "UNOPENED"},
                {"runTime": now_ms - 80 * 3600_000, "floor": "F5", "openState": "UNOPENED"},
            ]
        }
        sh_path.write_text(json.dumps(sh_data), encoding="utf-8")

        # Add MarketGuard pending order + profit
        mg_p = self.inst_dir / "config" / "scamscreener_marketguard" / "profit_tracker.json"
        mg_p.parent.mkdir(parents=True, exist_ok=True)
        mg_p.write_text(
            json.dumps({
                "schemaVersion": 5,
                "profiles": {
                    profile_id: {
                        "bazaarAllTimeProfit": 12_500_000.0,
                        "auctionHouseAllTimeProfit": -100_000.0,
                        "pendingBazaarOrders": [
                            {"kind": "BUY_ORDER", "itemId": "HOT_POTATO_BOOK", "itemName": "Hot Potato Book", "quantity": 10, "quotedTotalCoins": 375_000.0, "filled": False},
                        ],
                        "pendingAuctionListings": [],
                    }
                },
            }),
            encoding="utf-8",
        )

        # 1. Run briefing with --no-tip first -> omits tip and does NOT write to shown_tips
        buf_no_tip = io.StringIO()
        with (
            mock.patch.object(sb_inspect, "DETAIL_PATH", self.detail_path),
            mock.patch.object(sb_inspect, "CONFIG_PATH", self.cfg_path),
            mock.patch.object(sb_inspect, "DB_PATH", self.db_path),
            mock.patch.object(sb_inspect, "PID_PATH", self.pid_path),
            contextlib.redirect_stdout(buf_no_tip),
        ):
            sb_inspect.main(["briefing", "--no-tip"])
        out_no_tip = buf_no_tip.getvalue()

        self.assertNotIn("💡 Tip", out_no_tip)
        self.assertIn("reset in", out_no_tip)
        self.assertIn("ET ", out_no_tip)
        self.assertIn("(24h)", out_no_tip)
        self.assertIn("1/4", out_no_tip)
        self.assertIn("Cole", out_no_tip)
        self.assertIn("Paul", out_no_tip)
        self.assertIn("REFINED_DIAMOND", out_no_tip)
        self.assertIn("READY", out_no_tip)
        self.assertIn("F6", out_no_tip)
        self.assertIn("BZ=1", out_no_tip)

        conn = sb_ledger.init_db(self.db_path)
        try:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM shown_tips").fetchone()[0], 0)
        finally:
            conn.close()

        # 2. Run briefing with --exclude-topic mining -> includes 1 non-mining tip & records shown_tips
        buf_tip = io.StringIO()
        with (
            mock.patch.object(sb_inspect, "DETAIL_PATH", self.detail_path),
            mock.patch.object(sb_inspect, "CONFIG_PATH", self.cfg_path),
            mock.patch.object(sb_inspect, "DB_PATH", self.db_path),
            mock.patch.object(sb_inspect, "PID_PATH", self.pid_path),
            contextlib.redirect_stdout(buf_tip),
        ):
            sb_inspect.main(["briefing", "--exclude-topic", "mining"])
        out_tip = buf_tip.getvalue()

        lines = [ln for ln in out_tip.splitlines() if ln.strip()]
        self.assertLessEqual(len(lines), 18)
        tip_lines = [ln for ln in lines if ln.startswith("💡 Tip [")]
        self.assertEqual(len(tip_lines), 1)
        self.assertNotIn("| mining]", tip_lines[0])

        conn = sb_ledger.init_db(self.db_path)
        try:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM shown_tips").fetchone()[0], 1)
        finally:
            conn.close()

    def test_briefing_degrades_gracefully_without_mods_or_election(self):
        cfg_min = self.tmp_path / "profile" / "config_min.json"
        cfg_min.write_text(json.dumps({"profile_name": "Banana"}), encoding="utf-8")
        db_min = self.tmp_path / "data" / "ledger_min.db"
        buf = io.StringIO()
        with (
            mock.patch.object(sb_inspect, "DETAIL_PATH", self.detail_path),
            mock.patch.object(sb_inspect, "CONFIG_PATH", cfg_min),
            mock.patch.object(sb_inspect, "DB_PATH", db_min),
            mock.patch.object(sb_inspect, "PID_PATH", self.pid_path),
            contextlib.redirect_stdout(buf),
        ):
            sb_inspect.main(["briefing", "--no-tip"])
        out = buf.getvalue()
        self.assertIn("N/A", out)
        self.assertIn("0/4", out)
        self.assertNotIn("MarketGuard:", out)

    def test_attributes_registered_and_offline_live_with_filters(self):
        self.assertIn("attributes", sb_inspect.HANDLERS)
        self.assertIn("attributes", sb_inspect.LOCAL_HANDLERS)
        self.assertFalse(self.detail_path.exists())

        shards_path = self.inst_dir / "skyhanni" / "neurepo" / "constants" / "attribute_shards.json"
        shards_path.parent.mkdir(parents=True, exist_ok=True)
        shards_path.write_text(
            json.dumps(
                {
                    "attribute_levelling": {
                        "COMMON": [1, 3, 5, 6, 7, 8, 10, 14, 18, 24],
                        "EPIC": [1, 1, 2, 2, 3, 3, 4, 4, 5, 7],
                    },
                    "attributes": [
                        {
                            "shardId": "E26",
                            "bazaarName": "SHARD_SHELLWISE",
                            "internalName": "ATTRIBUTE_SHELLWISE",
                            "displayName": "Shellwise",
                            "abilityName": "Shell",
                            "rarity": "EPIC",
                            "alignment": "Water",
                        },
                        {
                            "shardId": "C1",
                            "bazaarName": "SHARD_GROVE",
                            "internalName": "ATTRIBUTE_GROVE",
                            "displayName": "Grove",
                            "abilityName": "Grove",
                            "rarity": "COMMON",
                            "alignment": "Forest",
                        },
                    ],
                }
            ),
            encoding="utf-8",
        )

        items_dir = self.inst_dir / "skyhanni" / "neurepo" / "items"
        items_dir.mkdir(parents=True, exist_ok=True)
        (items_dir / "ATTRIBUTE_SHELLWISE.json").write_text(
            json.dumps(
                {
                    "internalname": "ATTRIBUTE_SHELLWISE",
                    "lore": ["§6Shell", "§7Grants immunity to knockback."],
                }
            ),
            encoding="utf-8",
        )
        (items_dir / "ATTRIBUTE_GROVE.json").write_text(
            json.dumps(
                {
                    "internalname": "ATTRIBUTE_GROVE",
                    "lore": ["§6Grove", "§7Grants +1 Foraging Fortune."],
                }
            ),
            encoding="utf-8",
        )

        attr_path = self.inst_dir / "config" / "skyblockapi" / "attribute_data.json"
        attr_path.parent.mkdir(parents=True, exist_ok=True)
        attr_path.write_text(
            json.dumps(
                {
                    "@skyblockapi:data": {
                        self.uuid_dashless: {
                            "Banana": {
                                "attribute:e26": {"owned": 3, "syphoned": 2, "rarity": "EPIC"},
                            }
                        }
                    }
                }
            ),
            encoding="utf-8",
        )

        with (
            mock.patch.object(sb_inspect.sb_prices, "CACHE_DIR", self.tmp_path / "cache"),
        ):
            out_all = self._run_inspect_cli("attributes")
            self.assertIn("1/2 syphoned", out_all)
            self.assertIn("box=3 shards", out_all)
            self.assertIn("Shellwise", out_all)
            self.assertIn("Grove", out_all)
            self.assertIn("Grants immunity to knockback.", out_all)

            out_owned = self._run_inspect_cli("attributes", "--owned-only")
            self.assertIn("owned-only", out_owned)
            self.assertIn("Shellwise", out_owned)
            self.assertNotIn("Grove", out_owned)

            out_flt = self._run_inspect_cli("attributes", "--filter", "grove")
            self.assertIn("filter='grove'", out_flt)
            self.assertIn("Grove", out_flt)
            self.assertNotIn("Shellwise", out_flt)

    def test_attributes_degrades_gracefully_without_skyblockapi_or_catalog(self):
        cfg_min = self.tmp_path / "profile" / "config_min.json"
        cfg_min.write_text(json.dumps({"profile_name": "Banana"}), encoding="utf-8")

        buf = io.StringIO()
        with (
            mock.patch.object(sb_inspect, "DETAIL_PATH", self.detail_path),
            mock.patch.object(sb_inspect, "CONFIG_PATH", cfg_min),
            mock.patch.object(sb_inspect, "DB_PATH", self.db_path),
            mock.patch.object(sb_inspect, "PID_PATH", self.pid_path),
            mock.patch.object(sb_inspect.sb_prices, "load_attribute_shards", return_value={}),
            contextlib.redirect_stdout(buf),
        ):
            sb_inspect.main(["attributes"])
        out = buf.getvalue()
        self.assertIn("0/0 syphoned", out)
        self.assertIn("SkyBlockAPI attribute_data.json not loaded", out)

    def test_marketguard_skipped_when_mod_uninstalled_or_disabled_in_mods_dir(self):
        inst = self.tmp_path / "inst_mg_removed"
        profile_id = "35ac7a2e-8174-4ccb-8bc8-dca206fec9ee"
        mg_path = inst / "config" / "scamscreener_marketguard" / "profit_tracker.json"
        mg_path.parent.mkdir(parents=True, exist_ok=True)
        mg_path.write_text(
            json.dumps(
                {
                    "profiles": {
                        profile_id: {
                            "bazaarAllTimeProfit": 12_345_678.0,
                            "auctionHouseAllTimeProfit": -50_000.0,
                            "pendingBazaarOrders": [
                                {"kind": "BUY_ORDER", "itemId": "COAL", "quantity": 10, "filled": False}
                            ],
                        }
                    }
                }
            ),
            encoding="utf-8",
        )

        # Without a mods/ directory (isolated config fixture), reader still works
        snap_no_mods = mc_local.read_marketguard_snapshot(inst, profile_id)
        self.assertEqual(snap_no_mods["bazaar_all_time_profit"], 12_345_678.0)
        self.assertEqual(len(snap_no_mods["pending_bazaar_orders"]), 1)

        # With mods/ present containing other mods + a disabled marketguard jar -> skip leftover config
        mods_dir = inst / "mods"
        mods_dir.mkdir(parents=True, exist_ok=True)
        (mods_dir / "SkyHanni-9.12.0-mc26.3.jar").write_bytes(b"")
        (mods_dir / "marketguard-1.0.jar.disabled").write_bytes(b"")
        snap_uninstalled = mc_local.read_marketguard_snapshot(inst, profile_id)
        self.assertEqual(snap_uninstalled["bazaar_all_time_profit"], 0.0)
        self.assertEqual(snap_uninstalled["pending_bazaar_orders"], [])

        # With active marketguard jar present -> reads normally again
        (mods_dir / "scamscreener-marketguard-1.2.jar").write_bytes(b"")
        snap_installed = mc_local.read_marketguard_snapshot(inst, profile_id)
        self.assertEqual(snap_installed["bazaar_all_time_profit"], 12_345_678.0)
        self.assertEqual(len(snap_installed["pending_bazaar_orders"]), 1)


class TestCrossPlatformWatcherAndInspectJson(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_build_launchd_plist_and_systemd_unit(self):
        import plistlib
        from pathlib import PurePosixPath

        py_exe = PurePosixPath("/opt/my python/bin/python3")
        script = PurePosixPath("/Users/tester/skyblock agent/tools/sb_watch.py")
        log_path = self.tmp_path / "data" / "watcher.log"

        plist_bytes = sb_watch.build_launchd_plist(
            python_exe=py_exe,
            script_path=script,
            label="com.skyblockagent.test",
            log_path=log_path,
        )
        parsed = plistlib.loads(plist_bytes)
        self.assertEqual(parsed["Label"], "com.skyblockagent.test")
        self.assertEqual(parsed["ProgramArguments"], [str(py_exe), str(script), "run"])
        self.assertTrue(parsed["RunAtLoad"])
        self.assertTrue(parsed["KeepAlive"])
        self.assertEqual(parsed["WorkingDirectory"], str(sb_watch.ROOT))
        self.assertTrue(parsed["StandardOutPath"].endswith("watcher.launchd.out.log"))
        self.assertTrue(parsed["StandardErrorPath"].endswith("watcher.launchd.err.log"))

        unit = sb_watch.build_systemd_unit(
            python_exe=py_exe,
            script_path=script,
            description="Custom Skyblock Watcher",
        )
        self.assertIn("[Unit]", unit)
        self.assertIn("Description=Custom Skyblock Watcher", unit)
        self.assertIn("[Service]", unit)
        self.assertIn("Restart=on-failure", unit)
        self.assertIn("RestartSec=5", unit)
        self.assertIn("[Install]", unit)
        self.assertIn("WantedBy=default.target", unit)
        self.assertIn(f'"{py_exe}" "{script}" run', unit)

    def test_install_and_uninstall_task_across_platforms(self):
        from types import SimpleNamespace

        home = self.tmp_path / "home"
        py_exe = self.tmp_path / "py" / "python.exe"
        py_exe.parent.mkdir(parents=True, exist_ok=True)
        py_exe.write_bytes(b"")
        script = self.tmp_path / "sb_watch.py"
        script.write_text("# stub\n", encoding="utf-8")

        # 1. win32
        win_cmds = []

        def win_runner(cmd, **_kw):
            win_cmds.append(cmd)
            return SimpleNamespace(returncode=0, stdout="SUCCESS", stderr="")

        rc, msg = sb_watch.install_task(
            platform="win32",
            runner=win_runner,
            home_dir=home,
            python_exe=py_exe,
            script_path=script,
        )
        self.assertEqual(rc, 0)
        self.assertIn("SUCCESS", msg)
        self.assertEqual(win_cmds[0][:2], ["schtasks", "/Create"])

        rc_u, _ = sb_watch.uninstall_task(platform="win32", runner=win_runner, home_dir=home)
        self.assertEqual(rc_u, 0)
        self.assertEqual(win_cmds[1][:2], ["schtasks", "/Delete"])

        # 2. darwin (bootstrap fails -> falls back to load -w; uninstall bootout -> unload & removes plist)
        mac_cmds = []

        def mac_runner(cmd, **_kw):
            mac_cmds.append(cmd)
            if cmd[:2] == ["launchctl", "bootstrap"]:
                return SimpleNamespace(returncode=1, stdout="", stderr="Bootstrap failed")
            if cmd[:2] == ["launchctl", "bootout"]:
                return SimpleNamespace(returncode=1, stdout="", stderr="Bootout failed")
            return SimpleNamespace(returncode=0, stdout="", stderr="")

        rc_m, _ = sb_watch.install_task(
            platform="darwin",
            runner=mac_runner,
            home_dir=home,
            python_exe=py_exe,
            script_path=script,
            label="com.test.watcher",
        )
        self.assertEqual(rc_m, 0)
        plist_path = home / "Library" / "LaunchAgents" / "com.test.watcher.plist"
        self.assertTrue(plist_path.is_file())
        self.assertEqual(mac_cmds[0][:2], ["launchctl", "bootstrap"])
        self.assertEqual(mac_cmds[1][:3], ["launchctl", "load", "-w"])

        rc_mu, _ = sb_watch.uninstall_task(
            platform="darwin",
            runner=mac_runner,
            home_dir=home,
            label="com.test.watcher",
        )
        self.assertEqual(rc_mu, 0)
        self.assertFalse(plist_path.exists())
        self.assertEqual(mac_cmds[2][:2], ["launchctl", "bootout"])
        self.assertEqual(mac_cmds[3][:2], ["launchctl", "unload"])

        # 3. linux (daemon-reload + enable --now; uninstall disable --now + remove + daemon-reload)
        lin_cmds = []

        def lin_runner(cmd, **_kw):
            lin_cmds.append(cmd)
            return SimpleNamespace(returncode=0, stdout="", stderr="")

        rc_l, _ = sb_watch.install_task(
            platform="linux",
            runner=lin_runner,
            home_dir=home,
            python_exe=py_exe,
            script_path=script,
        )
        self.assertEqual(rc_l, 0)
        unit_path = home / ".config" / "systemd" / "user" / "skyblock-agent-watcher.service"
        self.assertTrue(unit_path.is_file())
        self.assertEqual(lin_cmds[0], ["systemctl", "--user", "daemon-reload"])
        self.assertEqual(lin_cmds[1], ["systemctl", "--user", "enable", "--now", "skyblock-agent-watcher.service"])

        rc_lu, _ = sb_watch.uninstall_task(platform="linux", runner=lin_runner, home_dir=home)
        self.assertEqual(rc_lu, 0)
        self.assertFalse(unit_path.exists())
        self.assertEqual(lin_cmds[2], ["systemctl", "--user", "disable", "--now", "skyblock-agent-watcher.service"])
        self.assertEqual(lin_cmds[3], ["systemctl", "--user", "daemon-reload"])

        # 4. unsupported
        rc_bad, msg_bad = sb_watch.install_task(platform="freebsd", runner=lin_runner, home_dir=home)
        self.assertEqual(rc_bad, 1)
        self.assertIn("Unsupported platform", msg_bad)
        rc_bad_u, msg_bad_u = sb_watch.uninstall_task(platform="freebsd", runner=lin_runner, home_dir=home)
        self.assertEqual(rc_bad_u, 1)
        self.assertIn("Unsupported platform", msg_bad_u)

    def test_systemd_quote_dollar_working_dir_percent_and_darwin_log_dir(self):
        from types import SimpleNamespace

        self.assertEqual(sb_watch._systemd_quote("$HOME/50%"), '"$$HOME/50%%"')
        fake_root = self.tmp_path / "100%dir"
        with mock.patch.object(sb_watch, "ROOT", fake_root):
            unit = sb_watch.build_systemd_unit(
                python_exe=Path("/usr/bin/python3"),
                script_path=Path("/opt/sb_watch.py"),
            )
        self.assertIn(f"WorkingDirectory={str(fake_root).replace('%', '%%')}", unit)

        home = self.tmp_path / "mac_home"
        custom_log = self.tmp_path / "nested" / "logs" / "watcher.log"
        with mock.patch.object(sb_watch, "LOG_PATH", custom_log):
            rc, _ = sb_watch.install_task(
                platform="darwin",
                runner=lambda _cmd, **_kw: SimpleNamespace(returncode=0, stdout="OK", stderr=""),
                home_dir=home,
                python_exe=Path("/usr/bin/python3"),
                script_path=Path("/opt/sb_watch.py"),
            )
        self.assertEqual(rc, 0)
        self.assertTrue(custom_log.parent.is_dir())

    def test_sb_inspect_format_json_sections_and_missing(self):
        detail_path = self.tmp_path / "profile_detail.json"
        cfg_path = self.tmp_path / "config.json"
        db_path = self.tmp_path / "ledger.db"
        pid_path = self.tmp_path / "watcher.pid"

        cfg_path.write_text(json.dumps({"profile_name": "Banana", "uuid": "0" * 32}), encoding="utf-8")
        detail = {
            "meta": {
                "ign": "TestPlayer",
                "uuid": "0" * 32,
                "profile_id": "1" * 32,
                "profile_name": "Banana",
                "api_visibility": {"skills": True, "museum": True},
            },
            "leveling": {"sb_level": 120.5, "sb_xp": 12050, "skill_avg": 30.0, "skills": {"mining": {"level": 35, "xp": 1000.0}}},
            "combat": {
                "mp": 400,
                "selected_power": "silky",
                "unlocked_powers": ["silky"],
                "tuning_slot0": {"strength": 20},
                "tuning_spent": 20,
                "tuning_max": 40,
                "catacombs_level": 24,
                "catacombs_xp": 200000.0,
                "selected_dungeon_class": "mage",
                "dungeon_secrets": 1500,
                "classes": {"mage": {"level": 22, "xp": 150000.0}},
                "floor_completions": {"5": 10},
                "slayers": {"zombie": {"level": 7, "xp": 100000}},
            },
            "hotm": {"tier": 7, "xp": 400000, "selected_ability": "pickobulus", "mithril_powder": {"available": 10, "spent": 20, "total": 30}, "gemstone_powder": {"available": 0, "spent": 0, "total": 0}, "glacite_powder": {"available": 0, "spent": 0, "total": 0}, "nodes": {"mining_speed": 20}},
            "hotf": {"tier": 3, "xp": 15000, "selected_ability": "none", "forest_whispers": {"available": 10, "spent": 0, "total": 10}, "desert_whispers": {"available": 0, "spent": 0, "total": 0}, "nodes": {}},
            "forge": {"unlocked_slots": 5, "active_count": 0, "ready_count": 0, "slots": []},
            "gear": {"armor": [], "equipment": [], "inventory": [], "wardrobe": [], "equipment_wardrobe": [], "talisman_bag": [{"id": "TEST_TALISMAN", "name": "Test Talisman"}], "ender_chest": [], "personal_vault": [], "potion_bag": [], "quiver": [], "backpacks": {}, "sacks": {"COAL": 100}},
            "museum": {"enabled": True, "value": 500000, "items_count": 1, "special_count": 0, "items": {"TEST_ITEM": {"names": ["Test Item"], "borrowing": False}}},
            "garden": {"enabled": True, "level": 10, "xp": 5000},
            "rift": {"timecharms": 2, "enigma_souls": 5, "motes": 1000, "inventory": [], "armor": [], "equipment": [], "ender_chest": []},
            "crimson": {"faction": "MAGES", "mage_rep": 100, "barbarian_rep": 0, "kuudra_tiers": {}, "trophy_fish_total": 0, "trophy_fish_unique": 0, "dojo_score": 0},
            "minions": {"unique_crafted": 50, "next_slot_at": 75, "to_next_slot": 25, "by_type": {"COAL": 5}},
            "collections": {"COAL": {"name": "Coal", "amount": 50000, "tier": 7, "max_tier": 9}},
            "pets": {"active": "None", "count": 0, "list": [], "pet_score": 0, "pet_score_mf": 0, "pet_score_sb_xp": 0, "unique_pets": 0, "max_level_pets": 0, "sacrificed_pets": [], "pet_milestones": {}},
            "bestiary": {"kills": {"zombie": 120}, "deaths": {}, "total_kills": 120, "families_count": 1, "milestone": {}},
            "essence": {"balances": {"wither": 500}, "perks": {"catacombs_boss_luck": 1}},
            "misc": {"fairy_souls": 100},
        }
        detail_path.write_text(json.dumps(detail), encoding="utf-8")

        with (
            mock.patch.object(sb_inspect, "DETAIL_PATH", detail_path),
            mock.patch.object(sb_inspect, "CONFIG_PATH", cfg_path),
            mock.patch.object(sb_inspect, "DB_PATH", db_path),
            mock.patch.object(sb_inspect, "PID_PATH", pid_path),
        ):
            for section in ("skills", "dungeons", "slayers", "hotm", "bestiary", "essence", "fairy-souls", "dailies", "briefing"):
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    sb_inspect.main([section, "--format", "json"])
                parsed = json.loads(buf.getvalue())
                self.assertEqual(parsed["section"], section)

            # Flag before section also works
            buf_pre = io.StringIO()
            with contextlib.redirect_stdout(buf_pre):
                sb_inspect.main(["--format", "json", "skills"])
            parsed_pre = json.loads(buf_pre.getvalue())
            self.assertEqual(parsed_pre["sb_level"], 120.5)

        # Invalid section / missing detail handling
        with self.assertRaises(ValueError):
            sb_inspect.inspect_section_json("nonexistent", detail)

    def test_v050_modpack_repo_resolver_and_readonly_readers(self):
        inst = self.tmp_path / "sbe_instance"
        uuid_dashed = "3168e3dc-af9b-43ff-98b2-d3d72e12cb30"
        uuid_dashless = uuid_dashed.replace("-", "")

        # Repo layout files
        (inst / "skyhanni" / "neurepo" / "constants").mkdir(parents=True)
        (inst / "skyhanni" / "shrepo" / "constants").mkdir(parents=True)
        (inst / "meowdding-repo-cache" / "pv").mkdir(parents=True)
        (inst / "config" / "skyblocker" / "item-repo" / "constants").mkdir(parents=True)

        neu_garden = inst / "skyhanni" / "neurepo" / "constants" / "garden.json"
        neu_garden.write_text('{"crops": []}', encoding="utf-8")
        sh_garden = inst / "skyhanni" / "shrepo" / "constants" / "Garden.json"
        sh_garden.write_text('{"visitors": {}}', encoding="utf-8")
        meow_safari = inst / "meowdding-repo-cache" / "pv" / "safari.json"
        meow_safari.write_text('{"critters": []}', encoding="utf-8")
        sb_unique = inst / "config" / "skyblocker" / "item-repo" / "constants" / "abiphone.json"
        sb_unique.write_text('{"contacts": []}', encoding="utf-8")

        # Outside file for path traversal test
        secret = self.tmp_path / "outside.json"
        secret.write_text('{"secret": true}', encoding="utf-8")

        self.assertIsNone(mc_local.resolve_modpack_repo_file(None, "constants/garden.json"))
        self.assertEqual(
            mc_local.resolve_modpack_repo_file(inst, "constants/garden.json"),
            neu_garden.resolve(),
        )
        self.assertEqual(
            mc_local.resolve_modpack_repo_file(inst, "pv/safari.json"),
            meow_safari.resolve(),
        )
        self.assertEqual(
            mc_local.resolve_modpack_repo_file(inst, "constants/abiphone.json"),
            sb_unique.resolve(),
        )
        self.assertIsNone(mc_local.resolve_modpack_repo_file(inst, "../outside.json"))
        self.assertIsNone(mc_local.resolve_modpack_repo_file(inst, str(secret)))

        # SkyBlockAPI trophy_fish.json (12 Trophy Frogs only), hotf.json, whisper.json
        sbapi_dir = inst / "config" / "skyblockapi"
        sbapi_dir.mkdir(parents=True)
        (sbapi_dir / "trophy_fish.json").write_text(
            json.dumps({
                "@skyblockapi:version": 0,
                "@skyblockapi:data": {
                    uuid_dashed: {
                        "Banana": {
                            "data": {
                                "COMMON_FROG": {"BRONZE": 2, "SILVER": 1, "GOLD": -3, "DIAMOND": True},
                                "LEAP_FROG": {"GOLD": 1},
                            }
                        }
                    }
                },
            }),
            encoding="utf-8",
        )
        (sbapi_dir / "hotf.json").write_text(
            json.dumps({
                "@skyblockapi:version": 2,
                "@skyblockapi:data": {
                    uuid_dashed: {
                        "Banana": {
                            "currentLoadoutName": "Heart of the Forest 1",
                            "loadouts": [
                                {
                                    "name": "Heart of the Forest 1",
                                    "index": 0,
                                    "perks": {
                                        "Tree Whisperer": {"level": 5, "unlocked": True, "disabled": False},
                                        "Bad Perk": {"level": True, "unlocked": True, "disabled": False},
                                    },
                                }
                            ],
                        }
                    }
                },
            }),
            encoding="utf-8",
        )
        (sbapi_dir / "whisper.json").write_text(
            json.dumps({
                "@skyblockapi:version": 0,
                "@skyblockapi:data": {
                    uuid_dashed: {
                        "Banana": {
                            "currentLoadoutName": "Heart of the Forest 1",
                            "loadouts": [
                                {"name": "Heart of the Forest 1", "index": 0, "currencySpent": {"FOREST": 1000, "DESERT": -5}},
                            ],
                            "total": {"FOREST": 3500, "DESERT": True},
                        }
                    }
                },
            }),
            encoding="utf-8",
        )

        # SkyHanni section, Feesh, SkyOcean galatea_items
        (inst / "config" / "skyhanni").mkdir(parents=True)
        (inst / "config" / "skyhanni" / "config.json").write_text(
            json.dumps({
                "storage": {
                    "players": {
                        uuid_dashed: {
                            "profiles": {
                                "banana": {
                                    "garden": {"visitorDrops": {"copper": 120}},
                                    "crimsonIsle": {"quests": ["Rescue Mission"]},
                                    "badSection": "not-a-dict",
                                }
                            }
                        }
                    }
                }
            }),
            encoding="utf-8",
        )
        (inst / "config" / "feesh").mkdir(parents=True)
        (inst / "config" / "feesh" / "data.json").write_text(
            '{"seaCreatures": {"total": {"totalCount": 42}}, "lotusAtollTracker": {"frogs": 3}}',
            encoding="utf-8",
        )
        gal_dir = inst / "config" / "skyocean" / "data" / uuid_dashed / "Banana"
        gal_dir.mkdir(parents=True)
        (gal_dir / "galatea_items.json").write_text(
            json.dumps({
                "@skyocean:version": 0,
                "@skyocean:data": {
                    "huntaxeItem": {
                        "id": "minecraft:diamond_sword",
                        "count": 1,
                        "components": {
                            "minecraft:custom_name": {"text": "Huntaxe", "color": "gold"},
                            "minecraft:custom_data": {"id": "STARTER_HUNTAXE"},
                        },
                    },
                    "toolkitItems": [],
                },
            }),
            encoding="utf-8",
        )

        before_files = sorted(str(p.relative_to(inst)) for p in inst.rglob("*"))

        frogs = mc_local.read_skyblockapi_trophy_frogs(inst)
        self.assertEqual(frogs["frogs"]["COMMON_FROG"]["BRONZE"], 2)
        self.assertEqual(frogs["frogs"]["COMMON_FROG"]["SILVER"], 1)
        self.assertEqual(frogs["frogs"]["COMMON_FROG"]["GOLD"], 0)
        self.assertEqual(frogs["frogs"]["COMMON_FROG"]["DIAMOND"], 0)
        self.assertEqual(frogs["frogs"]["LEAP_FROG"]["GOLD"], 1)
        self.assertEqual(frogs["total_caught"], 4)

        hotf = mc_local.read_skyblockapi_hotf(inst)
        self.assertEqual(hotf["current_loadout"], "Heart of the Forest 1")
        self.assertEqual(hotf["perks"]["Tree Whisperer"]["level"], 5)
        self.assertEqual(hotf["perks"]["Bad Perk"]["level"], 0)

        whispers = mc_local.read_skyblockapi_whispers(inst)
        self.assertEqual(whispers["total"]["forest"], 3500)
        self.assertEqual(whispers["total"]["desert"], 0)
        self.assertEqual(whispers["spent"]["forest"], 1000)
        self.assertEqual(whispers["available"]["forest"], 2500)

        self.assertEqual(
            mc_local.read_skyhanni_profile_section(inst, uuid_dashless, "Banana", "garden"),
            {"visitorDrops": {"copper": 120}},
        )
        self.assertEqual(
            mc_local.read_skyhanni_profile_section(inst, uuid_dashless, "Banana", "crimsonIsle"),
            {"quests": ["Rescue Mission"]},
        )
        self.assertEqual(
            mc_local.read_skyhanni_profile_section(inst, uuid_dashless, "Banana", "badSection"),
            {},
        )

        feesh = mc_local.read_feesh_data(inst)
        self.assertEqual(feesh["seaCreatures"]["total"]["totalCount"], 42)
        self.assertEqual(feesh["lotusAtollTracker"]["frogs"], 3)

        gal = mc_local.read_skyocean_galatea_items(inst, uuid_dashless, "banana")
        self.assertEqual(gal["huntaxeItem"]["id"], "STARTER_HUNTAXE")
        self.assertEqual(gal["huntaxeItem"]["name"], "Huntaxe")
        self.assertEqual(gal["toolkitItems"], [])

        # Corrupt JSON & missing directory guards
        bad_inst = self.tmp_path / "corrupt_inst"
        (bad_inst / "config" / "skyblockapi").mkdir(parents=True)
        (bad_inst / "config" / "feesh").mkdir(parents=True)
        (bad_inst / "config" / "skyblockapi" / "trophy_fish.json").write_text("{bad", encoding="utf-8")
        (bad_inst / "config" / "skyblockapi" / "hotf.json").write_text("{bad", encoding="utf-8")
        (bad_inst / "config" / "skyblockapi" / "whisper.json").write_text("{bad", encoding="utf-8")
        (bad_inst / "config" / "feesh" / "data.json").write_text("{bad", encoding="utf-8")
        self.assertEqual(mc_local.read_skyblockapi_trophy_frogs(bad_inst), {})
        self.assertEqual(mc_local.read_skyblockapi_hotf(bad_inst), {})
        self.assertEqual(mc_local.read_skyblockapi_whispers(bad_inst), {})
        self.assertEqual(mc_local.read_feesh_data(bad_inst), {})
        self.assertEqual(mc_local.read_skyblockapi_trophy_frogs(None), {})
        self.assertEqual(mc_local.read_skyocean_galatea_items(None, uuid_dashless, "Banana"), {})

        # Verify zero files written inside fixture instance
        after_files = sorted(str(p.relative_to(inst)) for p in inst.rglob("*"))
        self.assertEqual(before_files, after_files)
        self.assertIsNone(mc_local.resolve_modpack_repo_file(inst, "C:foo"))

    def test_accessories_redundant_lower_tier_warning_offline(self):
        import sb_prices

        detail = {
            "combat": {
                "mp": 100,
                "selected_power": "silky",
                "unlocked_powers": ["silky"],
                "tuning_slot0": {"strength": 10},
                "tuning_spent": 10,
                "tuning_max": 20,
            },
            "gear": {
                "talisman_bag": [
                    {"id": "PESTHUNTER_BADGE", "name": "Pesthunter Badge", "recomb": 0},
                    {"id": "PESTHUNTER_RING", "name": "Pesthunter Ring", "recomb": 0},
                    {"id": "ZOMBIE_TALISMAN", "name": "Zombie Talisman", "recomb": 0},
                    {"id": "ZOMBIE_TALISMAN", "name": "Zombie Talisman", "recomb": 0},
                ]
            },
        }
        empty_cfg = self.tmp_path / "missing_cfg.json"
        empty_cache = self.tmp_path / "empty_cache"
        with (
            mock.patch.object(sb_inspect, "CONFIG_PATH", empty_cfg),
            mock.patch.object(sb_prices, "CACHE_DIR", empty_cache),
            mock.patch("urllib.request.urlopen", side_effect=AssertionError("must stay offline")),
        ):
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                sb_inspect.show_accessories(detail, None)
            out = buf.getvalue()
            self.assertIn("Warning: Duplicate accessory IDs in bag (no extra MP): ZOMBIE_TALISMAN x2", out)
            self.assertIn("[DUP]", out)
            self.assertIn("[LOWER-TIER OF PESTHUNTER_RING]", out)
            dup_pos = out.index("Warning: Duplicate accessory IDs")
            red_pos = out.index("Warning: Redundant lower-tier")
            self.assertLess(dup_pos, red_pos)

            payload = sb_inspect.inspect_section_json("accessories", detail)
            self.assertEqual(
                payload["redundant_lower_tiers"],
                [
                    {
                        "id": "PESTHUNTER_BADGE",
                        "name": "Pesthunter Badge",
                        "higher_tier_id": "PESTHUNTER_RING",
                        "higher_tier_name": "Pesthunter Ring",
                    }
                ],
            )

    def test_read_skyblockapi_plots_and_skyblocker_garden_plots(self):
        uuid_dashless = "00000000000040008000000000000077"
        uuid_dashed = "00000000-0000-4000-8000-000000000077"
        prof_dashless = "35ac7a2e81744ccb8bc8dca206fec9ee"
        prof_dashed = "35ac7a2e-8174-4ccb-8bc8-dca206fec9ee"

        self.assertEqual(mc_local.read_skyblockapi_plots(None, uuid_dashless, "Banana"), {})
        self.assertEqual(mc_local.read_skyblocker_garden_plots(None, prof_dashless), [])

        inst = self.tmp_path / "mc_garden_plots"
        (inst / "config" / "skyblockapi").mkdir(parents=True)
        (inst / "config" / "skyblocker" / "garden_plots").mkdir(parents=True)

        # Discovery-order list (NOT row-major) with bool/NaN/negative/out-of-range guards
        (inst / "config" / "skyblockapi" / "plots.json").write_text(
            json.dumps(
                {
                    "@skyblockapi:version": 0,
                    "@skyblockapi:data": {
                        uuid_dashed: {
                            "banana": [
                                {
                                    "id": 21,
                                    "name": "21",
                                    "pest": {"pest": -2, "inaccurate": True},
                                    "isGreenhouse": False,
                                    "locked": True,
                                },
                                {
                                    "id": 4,
                                    "name": "§aWheat Main",
                                    "pest": {"pest": 3, "inaccurate": False},
                                    "deskIcon": "minecraft:wheat",
                                    "isGreenhouse": False,
                                    "locked": False,
                                },
                                {
                                    "id": 0,
                                    "name": "",
                                    "pest": {"pest": 0, "inaccurate": False},
                                    "deskIcon": "minecraft:dark_oak_planks",
                                    "isGreenhouse": False,
                                    "locked": False,
                                },
                                {
                                    "id": 1,
                                    "name": "1",
                                    "pest": {"pest": True, "inaccurate": False},
                                    "isGreenhouse": True,
                                    "locked": False,
                                },
                                {"id": True, "name": "bad_bool"},
                                {"id": 99, "name": "out_of_range"},
                                {"id": -1, "name": "neg_id"},
                            ]
                        }
                    },
                }
            ),
            encoding="utf-8",
        )

        # Skyblocker 25-element row-major array (index 17 = (x=2, y=3) = Plot 4)
        sbk_arr = [None] * 25
        sbk_arr[17] = {"icon": "minecraft:lime_stained_glass_pane", "name": "4"}
        sbk_arr[11] = {"icon": "minecraft:sugar_cane", "name": "§bCane"}
        sbk_arr[0] = "not_a_dict"
        (inst / "config" / "skyblocker" / "garden_plots" / f"{prof_dashed}.json").write_text(
            json.dumps(sbk_arr), encoding="utf-8"
        )
        # Alpha variant must NOT collide with exact profile_id lookup
        (inst / "config" / "skyblocker" / "garden_plots" / f"{prof_dashed}-alpha.json").write_text(
            json.dumps([{"icon": "minecraft:cactus", "name": "Alpha"}] * 25), encoding="utf-8"
        )
        # Escape file outside garden_plots/ to verify path-traversal guard
        (inst / "config" / "skyblocker" / "escape.json").write_text(
            json.dumps([{"icon": "minecraft:wheat", "name": "Escaped"}] * 25),
            encoding="utf-8",
        )

        before_files = sorted(str(p.relative_to(inst)) for p in inst.rglob("*"))

        sbapi_plots = mc_local.read_skyblockapi_plots(inst, uuid_dashless, "Banana")
        self.assertEqual(set(sbapi_plots.keys()), {0, 1, 4, 21})
        self.assertEqual(sbapi_plots[4]["name"], "Wheat Main")
        self.assertEqual(sbapi_plots[4]["pest"], 3)
        self.assertEqual(sbapi_plots[4]["desk_icon"], "minecraft:wheat")
        self.assertFalse(sbapi_plots[4]["locked"])
        self.assertEqual(sbapi_plots[21]["pest"], 0)
        self.assertTrue(sbapi_plots[21]["pest_inaccurate"])
        self.assertTrue(sbapi_plots[21]["locked"])
        self.assertEqual(sbapi_plots[1]["pest"], 0)
        self.assertTrue(sbapi_plots[1]["is_greenhouse"])

        sbk_plots = mc_local.read_skyblocker_garden_plots(inst, prof_dashless)
        self.assertEqual(len(sbk_plots), 25)
        self.assertIsNone(sbk_plots[0])
        self.assertEqual(sbk_plots[17], {"icon": "minecraft:lime_stained_glass_pane", "name": "4"})
        self.assertEqual(sbk_plots[11], {"icon": "minecraft:sugar_cane", "name": "Cane"})

        # Corrupt / wrong-length guards
        bad_inst = self.tmp_path / "mc_garden_bad"
        (bad_inst / "config" / "skyblockapi").mkdir(parents=True)
        (bad_inst / "config" / "skyblocker" / "garden_plots").mkdir(parents=True)
        (bad_inst / "config" / "skyblockapi" / "plots.json").write_text("{corrupt", encoding="utf-8")
        (bad_inst / "config" / "skyblocker" / "garden_plots" / f"{prof_dashless}.json").write_text(
            json.dumps([None] * 10), encoding="utf-8"
        )
        self.assertEqual(mc_local.read_skyblockapi_plots(bad_inst, uuid_dashless, "Banana"), {})
        self.assertEqual(mc_local.read_skyblocker_garden_plots(bad_inst, prof_dashless), [])

        self.assertEqual(mc_local.read_skyblocker_garden_plots(inst, "../escape"), [])
        self.assertEqual(mc_local.read_skyblocker_garden_plots(inst, "..\\escape"), [])
        self.assertEqual(mc_local.read_skyblocker_garden_plots(inst, "sub/escape"), [])

        after_files = sorted(str(p.relative_to(inst)) for p in inst.rglob("*"))
        self.assertEqual(before_files, after_files)

    def test_read_skyblocker_greenhouse_presets(self):
        self.assertEqual(mc_local.read_skyblocker_greenhouse_presets(None), {})

        inst = self.tmp_path / "mc_gh_presets"
        gh_path = inst / "config" / "skyblocker" / "greenhouse_presets.json"
        gh_path.parent.mkdir(parents=True)
        gh_path.write_text(
            json.dumps(
                {
                    "Dustgrain": "https://greenhouse.skyshards.com/designer?layout=abc123",
                    "BadInt": 42,
                    "BadNull": None,
                    "SkyMut": "https://skymutations.eu/share/xyz",
                }
            ),
            encoding="utf-8",
        )
        before_text = gh_path.read_text(encoding="utf-8")
        presets = mc_local.read_skyblocker_greenhouse_presets(inst)
        self.assertEqual(
            presets,
            {
                "Dustgrain": "https://greenhouse.skyshards.com/designer?layout=abc123",
                "SkyMut": "https://skymutations.eu/share/xyz",
            },
        )
        self.assertEqual(gh_path.read_text(encoding="utf-8"), before_text)

        bad_inst = self.tmp_path / "mc_gh_presets_bad"
        (bad_inst / "config" / "skyblocker").mkdir(parents=True)
        (bad_inst / "config" / "skyblocker" / "greenhouse_presets.json").write_text(
            json.dumps(["not", "a", "dict"]), encoding="utf-8"
        )
        self.assertEqual(mc_local.read_skyblocker_greenhouse_presets(bad_inst), {})

        corrupt_inst = self.tmp_path / "mc_gh_presets_corrupt"
        (corrupt_inst / "config" / "skyblocker").mkdir(parents=True)
        (corrupt_inst / "config" / "skyblocker" / "greenhouse_presets.json").write_text(
            "{corrupt", encoding="utf-8"
        )
        self.assertEqual(mc_local.read_skyblocker_greenhouse_presets(corrupt_inst), {})


if __name__ == "__main__":
    unittest.main()
