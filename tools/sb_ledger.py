#!/usr/bin/env python3
"""SQLite WAL event ledger, file ingestion tracking, and velocity snapshots."""

import datetime
import hashlib
import json
import re
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from sb_constants import HOTM_XP  # noqa: E402

DEFAULT_DB_PATH: Path = ROOT / "data" / "ledger.db"

_EVENT_COUNTER_MAP = {
    "hotm_commission": "hotm_commissions",
    "hotf_starlyn_daily": "hotf_starlyn_daily",
    "hotf_starlyn_claim": "hotf_starlyn_claims",
    "experiment_superpairs": "experiments_superpairs",
    "experiment_addon": "experiments_addon",
    "rift_infusion_consumed": "rift_infusions",
    "rift_free_charge_used": "rift_free_charges",
    "dungeon_run_complete": "dungeon_runs",
    "slayer_boss_slain": "slayer_bosses",
    "rare_drop": "rare_drops",
}


def _normalize_utc(now_utc: datetime.datetime | None = None) -> datetime.datetime:
    if now_utc is None:
        return datetime.datetime.now(datetime.timezone.utc)
    if now_utc.tzinfo is None:
        return now_utc.replace(tzinfo=datetime.timezone.utc)
    return now_utc.astimezone(datetime.timezone.utc)


def _us_eastern_dst_bounds_utc(year: int) -> tuple[datetime.datetime, datetime.datetime]:
    """Return (dst_start_utc, dst_end_utc) for US Eastern (2nd Sun Mar 07:00Z .. 1st Sun Nov 06:00Z)."""
    mar1 = datetime.date(year, 3, 1)
    mar_second_sun = mar1 + datetime.timedelta(days=((6 - mar1.weekday()) % 7) + 7)
    dst_start = datetime.datetime(
        mar_second_sun.year, 3, mar_second_sun.day, 7, 0, 0, tzinfo=datetime.timezone.utc
    )

    nov1 = datetime.date(year, 11, 1)
    nov_first_sun = nov1 + datetime.timedelta(days=(6 - nov1.weekday()) % 7)
    dst_end = datetime.datetime(
        nov_first_sun.year, 11, nov_first_sun.day, 6, 0, 0, tzinfo=datetime.timezone.utc
    )
    return dst_start, dst_end


def _et_offset_for_utc(dt_utc: datetime.datetime) -> datetime.timedelta:
    dst_start, dst_end = _us_eastern_dst_bounds_utc(dt_utc.year)
    if dst_start <= dt_utc < dst_end:
        return datetime.timedelta(hours=-4)
    return datetime.timedelta(hours=-5)


def _et_midnight_utc_for_date(et_date: datetime.date) -> datetime.datetime:
    dst_start, dst_end = _us_eastern_dst_bounds_utc(et_date.year)
    cand_edt = datetime.datetime(
        et_date.year, et_date.month, et_date.day, 4, 0, 0, tzinfo=datetime.timezone.utc
    )
    if dst_start <= cand_edt < dst_end:
        return cand_edt
    return datetime.datetime(
        et_date.year, et_date.month, et_date.day, 5, 0, 0, tzinfo=datetime.timezone.utc
    )


def _et_day_bounds_utc_fallback(
    now_utc: datetime.datetime,
) -> tuple[str, datetime.datetime, datetime.datetime]:
    now = _normalize_utc(now_utc)
    et_date = (now + _et_offset_for_utc(now)).date()
    start_utc = _et_midnight_utc_for_date(et_date)
    end_utc = _et_midnight_utc_for_date(et_date + datetime.timedelta(days=1))
    return et_date.isoformat(), start_utc, end_utc


def _et_day_bounds_utc(
    now_utc: datetime.datetime,
) -> tuple[str, datetime.datetime, datetime.datetime]:
    """Return (et_day, start_utc, end_utc) for US Eastern midnight bounds with pure-Python fallback."""
    now = _normalize_utc(now_utc)
    try:
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
    except ImportError:
        return _et_day_bounds_utc_fallback(now)
    try:
        et_tz = ZoneInfo("America/New_York")
    except (ZoneInfoNotFoundError, KeyError, OSError):
        return _et_day_bounds_utc_fallback(now)

    et_now = now.astimezone(et_tz)
    et_date = et_now.date()
    next_date = et_date + datetime.timedelta(days=1)
    start_et = datetime.datetime(et_date.year, et_date.month, et_date.day, 0, 0, 0, tzinfo=et_tz)
    end_et = datetime.datetime(next_date.year, next_date.month, next_date.day, 0, 0, 0, tzinfo=et_tz)
    return (
        et_date.isoformat(),
        start_et.astimezone(datetime.timezone.utc),
        end_et.astimezone(datetime.timezone.utc),
    )


def _parse_utc_iso(ts: str) -> datetime.datetime:
    if ts.endswith("Z"):
        ts = ts[:-1] + "+00:00"
    dt = datetime.datetime.fromisoformat(ts)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=datetime.timezone.utc)
    return dt.astimezone(datetime.timezone.utc)


def _format_elapsed(seconds: int) -> str:
    seconds = max(0, seconds)
    if seconds < 60:
        return f"{seconds}s ago"
    if seconds < 3600:
        return f"{seconds // 60}m ago"
    if seconds < 86400:
        return f"{seconds // 3600}h {(seconds % 3600) // 60}m ago"
    return f"{seconds // 86400}d {(seconds % 86400) // 3600}h ago"


def _hotm_tier_from_xp(xp: float) -> int:
    if xp <= 0:
        return 0
    tier = 1
    for idx, req in enumerate(HOTM_XP, 1):
        if xp >= req:
            tier = idx
        else:
            break
    return tier


def _empty_day_bucket() -> dict:
    return {
        "hotm_commissions": 0,
        "hotf_starlyn_daily": 0,
        "hotf_starlyn_claims": 0,
        "experiments_superpairs": 0,
        "experiments_addon": 0,
        "rift_infusions": 0,
        "rift_free_charges": 0,
        "dungeon_runs": 0,
        "slayer_bosses": 0,
        "rare_drops": 0,
        "fetchur_done": False,
        "puzzler_done": False,
    }


def _tally_event(bucket: dict, event_type: str) -> None:
    counter_key = _EVENT_COUNTER_MAP.get(event_type)
    if counter_key is not None:
        bucket[counter_key] += 1
    elif event_type == "fetchur_done":
        bucket["fetchur_done"] = True
    elif event_type == "puzzler_done":
        bucket["puzzler_done"] = True


def init_db(db_path: Path = DEFAULT_DB_PATH) -> sqlite3.Connection:
    """Create parent directory if needed, open SQLite WAL connection, and ensure schema."""
    db_path = Path(db_path)
    if str(db_path) != ":memory:":
        db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=5.0)
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA busy_timeout=5000;")
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            event_hash TEXT UNIQUE NOT NULL,
            profile_name TEXT NOT NULL,
            utc_ts TEXT NOT NULL,
            utc_day TEXT NOT NULL,
            event_type TEXT NOT NULL,
            detail TEXT NOT NULL DEFAULT '',
            source_file TEXT NOT NULL DEFAULT '',
            occurrence_idx INTEGER NOT NULL DEFAULT 0
        );
        CREATE INDEX IF NOT EXISTS idx_events_profile_day
            ON events(profile_name, utc_day);
        CREATE INDEX IF NOT EXISTS idx_events_profile_type_day
            ON events(profile_name, event_type, utc_day);

        CREATE TABLE IF NOT EXISTS ingested_files (
            filename TEXT PRIMARY KEY,
            size INTEGER NOT NULL,
            mtime REAL NOT NULL,
            ingested_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS watcher_state (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS snapshots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            profile_name TEXT NOT NULL,
            utc_ts TEXT NOT NULL,
            utc_hour TEXT NOT NULL,
            sb_level REAL NOT NULL DEFAULT 0.0,
            skill_avg REAL NOT NULL DEFAULT 0.0,
            total_cash REAL NOT NULL DEFAULT 0.0,
            mp INTEGER NOT NULL DEFAULT 0,
            hotm_xp REAL NOT NULL DEFAULT 0.0,
            hotf_xp REAL NOT NULL DEFAULT 0.0,
            cata_xp REAL NOT NULL DEFAULT 0.0,
            mithril_powder INTEGER NOT NULL DEFAULT 0,
            gemstone_powder INTEGER NOT NULL DEFAULT 0,
            museum_items INTEGER NOT NULL DEFAULT 0,
            minions_unique INTEGER NOT NULL DEFAULT 0,
            UNIQUE(profile_name, utc_hour)
        );

        CREATE TABLE IF NOT EXISTS shown_tips (
            profile_name TEXT NOT NULL,
            tip_id TEXT NOT NULL,
            last_shown_utc TEXT NOT NULL,
            shown_count INTEGER NOT NULL DEFAULT 0,
            dismissed INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (profile_name, tip_id)
        );

        CREATE TABLE IF NOT EXISTS rift_overrides (
            profile_name TEXT NOT NULL,
            kind TEXT NOT NULL,
            item_id TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'done',
            updated_utc TEXT NOT NULL,
            PRIMARY KEY (profile_name, kind, item_id)
        );
        """
    )
    conn.commit()
    return conn


def make_event_hash(
    profile_name: str,
    utc_ts: str,
    event_type: str,
    detail: str,
    occurrence_idx: int,
) -> str:
    """Compute a deterministic SHA-256 hash for idempotent event deduplication."""
    payload = json.dumps(
        [profile_name, utc_ts, event_type, detail, int(occurrence_idx)],
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def insert_events(conn: sqlite3.Connection, events: list[dict]) -> int:
    """Insert events idempotently via INSERT OR IGNORE and return newly inserted row count."""
    if not events:
        return 0
    rows = []
    for ev in events:
        profile_name = str(ev["profile_name"])
        utc_ts = str(ev["utc_ts"])
        utc_day = str(ev["utc_day"])
        event_type = str(ev["event_type"])
        detail = str(ev.get("detail") or "")
        source_file = str(ev.get("source_file") or "")
        occurrence_idx = int(ev.get("occurrence_idx", 0))
        event_hash = make_event_hash(profile_name, utc_ts, event_type, detail, occurrence_idx)
        rows.append(
            (
                event_hash,
                profile_name,
                utc_ts,
                utc_day,
                event_type,
                detail,
                source_file,
                occurrence_idx,
            )
        )

    before = conn.total_changes
    conn.executemany(
        """
        INSERT OR IGNORE INTO events (
            event_hash, profile_name, utc_ts, utc_day, event_type, detail, source_file, occurrence_idx
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        rows,
    )
    conn.commit()
    return conn.total_changes - before


def is_file_ingested(conn: sqlite3.Connection, filename: str, size: int, mtime: float) -> bool:
    """Return True if filename was already ingested with matching size and mtime."""
    row = conn.execute(
        "SELECT size, mtime FROM ingested_files WHERE filename = ?",
        (filename,),
    ).fetchone()
    if row is None:
        return False
    return int(row[0]) == int(size) and abs(float(row[1]) - float(mtime)) < 1e-6


def mark_file_ingested(conn: sqlite3.Connection, filename: str, size: int, mtime: float) -> None:
    """Record or update an ingested rotated log file entry."""
    ingested_at = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    conn.execute(
        """
        INSERT INTO ingested_files (filename, size, mtime, ingested_at)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(filename) DO UPDATE SET
            size = excluded.size,
            mtime = excluded.mtime,
            ingested_at = excluded.ingested_at
        """,
        (filename, int(size), float(mtime), ingested_at),
    )
    conn.commit()


def clear_ingested_files(conn: sqlite3.Connection) -> None:
    """Clear ingested_files tracking so rotated logs can be re-parsed after a parser upgrade."""
    conn.execute("DELETE FROM ingested_files")
    conn.commit()


def _parse_utc_ts_ms(utc_ts: str | None) -> int | None:
    if not utc_ts:
        return None
    try:
        dt = datetime.datetime.strptime(utc_ts, "%Y-%m-%dT%H:%M:%SZ").replace(
            tzinfo=datetime.timezone.utc
        )
        return int(dt.timestamp() * 1000)
    except ValueError:
        return None


def _get_chest_opens(
    conn: sqlite3.Connection,
    profile_name: str,
    event_type: str,
    since_utc: str | None = None,
    *,
    include_detail: bool = False,
) -> tuple[list, int | None]:
    if since_utc:
        rows = conn.execute(
            """
            SELECT utc_ts, detail FROM events
            WHERE profile_name = ? AND event_type = ? AND utc_ts >= ?
            ORDER BY utc_ts ASC, occurrence_idx ASC
            """,
            (profile_name, event_type, since_utc),
        ).fetchall()
    else:
        rows = conn.execute(
            """
            SELECT utc_ts, detail FROM events
            WHERE profile_name = ? AND event_type = ?
            ORDER BY utc_ts ASC, occurrence_idx ASC
            """,
            (profile_name, event_type),
        ).fetchall()

    opens: list = []
    for ts, detail in rows:
        ms = _parse_utc_ts_ms(ts)
        if ms is not None:
            opens.append((ms, str(detail or "").upper()) if include_detail else ms)

    min_row = conn.execute(
        "SELECT MIN(utc_ts) FROM events WHERE profile_name = ?",
        (profile_name,),
    ).fetchone()
    coverage_start_ms = _parse_utc_ts_ms(min_row[0]) if (min_row and min_row[0]) else None
    return opens, coverage_start_ms


def get_dungeon_chest_opens(
    conn: sqlite3.Connection,
    profile_name: str,
    since_utc: str | None = None,
) -> tuple[list[int], int | None]:
    """Return (sorted open_ts_ms, earliest_logged_event_ms) for Dungeon Croesus reconciliation."""
    return _get_chest_opens(conn, profile_name, "dungeon_chest_open", since_utc=since_utc)


def get_kuudra_chest_opens(
    conn: sqlite3.Connection,
    profile_name: str,
    since_utc: str | None = None,
) -> tuple[list[int], int | None]:
    """Return (sorted open_ts_ms, earliest_logged_event_ms) for Kuudra Croesus reconciliation."""
    return _get_chest_opens(conn, profile_name, "kuudra_chest_open", since_utc=since_utc)


def get_kuudra_chest_open_details(
    conn: sqlite3.Connection,
    profile_name: str,
    since_utc: str | None = None,
) -> tuple[list[tuple[int, str]], int | None]:
    """Return (sorted (open_ts_ms, chest_type), earliest_logged_event_ms) for Kuudra Croesus reconciliation."""
    return _get_chest_opens(conn, profile_name, "kuudra_chest_open", since_utc=since_utc, include_detail=True)


def get_state(conn: sqlite3.Connection, key: str, default: str | None = None) -> str | None:
    """Fetch a value from watcher_state, returning default if absent."""
    row = conn.execute("SELECT value FROM watcher_state WHERE key = ?", (key,)).fetchone()
    return row[0] if row is not None else default


def set_state(conn: sqlite3.Connection, key: str, value: str) -> None:
    """Upsert a key-value pair in watcher_state."""
    conn.execute(
        """
        INSERT INTO watcher_state (key, value) VALUES (?, ?)
        ON CONFLICT(key) DO UPDATE SET value = excluded.value
        """,
        (key, str(value)),
    )
    conn.commit()


def _extract_snapshot_fields(detail: dict) -> dict:
    leveling = detail.get("leveling") if isinstance(detail.get("leveling"), dict) else {}
    economy = detail.get("economy") if isinstance(detail.get("economy"), dict) else {}
    combat = detail.get("combat") if isinstance(detail.get("combat"), dict) else {}
    hotm = detail.get("hotm") if isinstance(detail.get("hotm"), dict) else {}
    hotf = detail.get("hotf") if isinstance(detail.get("hotf"), dict) else {}
    museum = detail.get("museum") if isinstance(detail.get("museum"), dict) else {}
    minions = detail.get("minions") if isinstance(detail.get("minions"), dict) else {}

    def _powder_total(val: object) -> int:
        if isinstance(val, dict):
            return int(val.get("total", 0) or 0)
        return int(val or 0)

    mith = detail.get("mithril_powder")
    if mith is None:
        mith = hotm.get("mithril_powder")
    gem = detail.get("gemstone_powder")
    if gem is None:
        gem = hotm.get("gemstone_powder")

    return {
        "sb_level": float(detail.get("sb_level") if detail.get("sb_level") is not None else (leveling.get("sb_level") or 0.0)),
        "skill_avg": float(detail.get("skill_avg") if detail.get("skill_avg") is not None else (leveling.get("skill_avg") or 0.0)),
        "total_cash": float(detail.get("total_cash") if detail.get("total_cash") is not None else (economy.get("total_cash") or 0.0)),
        "mp": int(detail.get("mp") if detail.get("mp") is not None else (combat.get("mp") or 0)),
        "hotm_xp": float(detail.get("hotm_xp") if detail.get("hotm_xp") is not None else (hotm.get("xp") or 0.0)),
        "hotf_xp": float(detail.get("hotf_xp") if detail.get("hotf_xp") is not None else (hotf.get("xp") or 0.0)),
        "cata_xp": float(detail.get("cata_xp") if detail.get("cata_xp") is not None else (combat.get("catacombs_xp") or 0.0)),
        "mithril_powder": _powder_total(mith),
        "gemstone_powder": _powder_total(gem),
        "museum_items": int(detail.get("museum_items") if detail.get("museum_items") is not None else (museum.get("items_count") or 0)),
        "minions_unique": int(detail.get("minions_unique") if detail.get("minions_unique") is not None else (minions.get("unique_crafted") or 0)),
    }


def record_snapshot(
    conn: sqlite3.Connection,
    profile_name: str,
    detail: dict,
    now_utc: datetime.datetime | None = None,
) -> None:
    """Upsert at most one progression snapshot per (profile_name, utc_hour)."""
    now = _normalize_utc(now_utc)
    utc_ts = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    utc_hour = now.strftime("%Y-%m-%dT%H")
    fields = _extract_snapshot_fields(detail)
    conn.execute(
        """
        INSERT INTO snapshots (
            profile_name, utc_ts, utc_hour, sb_level, skill_avg, total_cash,
            mp, hotm_xp, hotf_xp, cata_xp, mithril_powder, gemstone_powder,
            museum_items, minions_unique
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(profile_name, utc_hour) DO UPDATE SET
            utc_ts = excluded.utc_ts,
            sb_level = excluded.sb_level,
            skill_avg = excluded.skill_avg,
            total_cash = excluded.total_cash,
            mp = excluded.mp,
            hotm_xp = excluded.hotm_xp,
            hotf_xp = excluded.hotf_xp,
            cata_xp = excluded.cata_xp,
            mithril_powder = excluded.mithril_powder,
            gemstone_powder = excluded.gemstone_powder,
            museum_items = excluded.museum_items,
            minions_unique = excluded.minions_unique
        """,
        (
            profile_name,
            utc_ts,
            utc_hour,
            fields["sb_level"],
            fields["skill_avg"],
            fields["total_cash"],
            fields["mp"],
            fields["hotm_xp"],
            fields["hotf_xp"],
            fields["cata_xp"],
            fields["mithril_powder"],
            fields["gemstone_powder"],
            fields["museum_items"],
            fields["minions_unique"],
        ),
    )
    conn.commit()


def get_daily_summary(
    conn: sqlite3.Connection,
    profile_name: str,
    now_utc: datetime.datetime | None = None,
) -> dict:
    """Return daily counters (UTC, ET-midnight, and 24h rolling), reset countdowns, Rift timer, and today's events."""
    now = _normalize_utc(now_utc)
    utc_day = now.strftime("%Y-%m-%d")
    now_iso = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    next_reset = datetime.datetime(now.year, now.month, now.day, tzinfo=datetime.timezone.utc) + datetime.timedelta(days=1)
    reset_in_minutes = max(0, int((next_reset - now).total_seconds() // 60))
    reset_in_str = f"{reset_in_minutes // 60}h {reset_in_minutes % 60}m"

    et_day, et_start_utc, et_end_utc = _et_day_bounds_utc(now)
    et_reset_in_minutes = max(0, int((et_end_utc - now).total_seconds() // 60))
    et_reset_in_str = f"{et_reset_in_minutes // 60}h {et_reset_in_minutes % 60}m"
    et_start_iso = et_start_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
    et_end_iso = et_end_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
    rolling_start_iso = (now - datetime.timedelta(hours=24)).strftime("%Y-%m-%dT%H:%M:%SZ")

    rows = conn.execute(
        """
        SELECT utc_ts, event_type, detail, source_file, occurrence_idx
        FROM events
        WHERE profile_name = ? AND utc_day = ?
        ORDER BY utc_ts ASC, id ASC
        """,
        (profile_name, utc_day),
    ).fetchall()

    counts = _empty_day_bucket()
    events_today = []
    utc_day_types = {
        "hotf_starlyn_daily",
        "hotf_starlyn_claim",
        "experiment_addon",
        "rift_infusion_consumed",
        "rift_free_charge_used",
        "dungeon_run_complete",
        "slayer_boss_slain",
        "rare_drop",
    }
    for utc_ts, event_type, detail, source_file, occurrence_idx in rows:
        if event_type in utc_day_types:
            _tally_event(counts, event_type)
        events_today.append(
            {
                "utc_ts": utc_ts,
                "event_type": event_type,
                "detail": detail,
                "source_file": source_file,
                "occurrence_idx": occurrence_idx,
            }
        )

    et_rows = conn.execute(
        """
        SELECT event_type
        FROM events
        WHERE profile_name = ? AND event_type IN ('hotm_commission', 'fetchur_done')
          AND utc_ts >= ? AND utc_ts < ?
        """,
        (profile_name, et_start_iso, et_end_iso),
    ).fetchall()
    for (event_type,) in et_rows:
        _tally_event(counts, event_type)

    rolling_rows = conn.execute(
        """
        SELECT event_type
        FROM events
        WHERE profile_name = ? AND event_type IN ('experiment_superpairs', 'puzzler_done')
          AND utc_ts >= ? AND utc_ts <= ?
        """,
        (profile_name, rolling_start_iso, now_iso),
    ).fetchall()
    for (event_type,) in rolling_rows:
        _tally_event(counts, event_type)

    rift_row = conn.execute(
        """
        SELECT MAX(utc_ts)
        FROM events
        WHERE profile_name = ? AND event_type = 'rift_infusion_consumed' AND utc_ts <= ?
        """,
        (profile_name, now_iso),
    ).fetchone()
    last_rift_utc = rift_row[0] if rift_row and rift_row[0] else None
    last_rift_ago_str = (
        _format_elapsed(int((now - _parse_utc_iso(last_rift_utc)).total_seconds()))
        if last_rift_utc
        else None
    )

    return {
        "utc_day": utc_day,
        "reset_in_minutes": reset_in_minutes,
        "reset_in_str": reset_in_str,
        "et_day": et_day,
        "et_reset_in_minutes": et_reset_in_minutes,
        "et_reset_in_str": et_reset_in_str,
        **counts,
        "last_rift_utc": last_rift_utc,
        "last_rift_ago_str": last_rift_ago_str,
        "events_today": events_today,
    }


def get_kings_met(conn: sqlite3.Connection, profile_name: str) -> int:
    """Return the highest X from king_talked events for profile_name, defaulting to 0."""
    rows = conn.execute(
        "SELECT detail FROM events WHERE profile_name = ? AND event_type = 'king_talked'",
        (profile_name,),
    ).fetchall()
    best = 0
    for (detail,) in rows:
        m = re.search(r"(\d+)", str(detail or ""))
        if m:
            best = max(best, int(m.group(1)))
    return best


def _format_milestone(event_type: str, detail: str) -> str | None:
    if event_type == "sb_level_up":
        return f"SB Level {detail}" if str(detail).isdigit() else (detail or "SB Level Up")
    if event_type == "collection_level_up":
        return detail or "Collection Level Up"
    if event_type == "king_talked":
        return f"Kings {detail}" if detail else "King Talked"
    if event_type == "skill_level_up":
        return f"Skill {detail}" if detail else "Skill Level Up"
    if event_type == "bestiary_level_up":
        return f"Bestiary {detail}" if detail else "Bestiary Level Up"
    return None


def get_history(
    conn: sqlite3.Connection,
    profile_name: str,
    days: int = 7,
    now_utc: datetime.datetime | None = None,
) -> list[dict]:
    """Return per-UTC-day event counts and milestones for the last `days` UTC days."""
    now = _normalize_utc(now_utc)
    span = max(1, int(days))
    start_day = (now.date() - datetime.timedelta(days=span - 1)).strftime("%Y-%m-%d")
    end_day = now.date().strftime("%Y-%m-%d")

    rows = conn.execute(
        """
        SELECT utc_day, event_type, detail
        FROM events
        WHERE profile_name = ? AND utc_day >= ? AND utc_day <= ?
        ORDER BY utc_day DESC, utc_ts ASC, id ASC
        """,
        (profile_name, start_day, end_day),
    ).fetchall()

    by_day: dict[str, dict] = {}
    for utc_day, event_type, detail in rows:
        entry = by_day.get(utc_day)
        if entry is None:
            entry = {
                "utc_day": utc_day,
                **_empty_day_bucket(),
                "milestones": [],
                "total_events": 0,
            }
            by_day[utc_day] = entry
        _tally_event(entry, event_type)
        entry["total_events"] += 1
        milestone = _format_milestone(event_type, detail)
        if milestone and milestone not in entry["milestones"]:
            entry["milestones"].append(milestone)

    return list(by_day.values())


def get_velocity(
    conn: sqlite3.Connection,
    profile_name: str,
    days: int = 7,
    now_utc: datetime.datetime | None = None,
) -> dict:
    """Compute progression deltas and HOTM tier ETA from stored snapshots."""
    now = _normalize_utc(now_utc)
    cutoff_iso = (now - datetime.timedelta(days=max(1, int(days)))).strftime("%Y-%m-%dT%H:%M:%SZ")
    now_iso = now.strftime("%Y-%m-%dT%H:%M:%SZ")

    rows = conn.execute(
        """
        SELECT utc_ts, sb_level, total_cash, mp, hotm_xp
        FROM snapshots
        WHERE profile_name = ? AND utc_ts >= ? AND utc_ts <= ?
        ORDER BY utc_ts ASC
        """,
        (profile_name, cutoff_iso, now_iso),
    ).fetchall()

    sample_count = len(rows)
    if sample_count == 0:
        return {
            "span_hours": 0.0,
            "delta_sb_level": 0.0,
            "delta_cash": 0.0,
            "delta_mp": 0,
            "delta_hotm_xp": 0.0,
            "hotm_xp_per_day": 0.0,
            "next_hotm_tier": None,
            "eta_days_next_hotm": None,
            "sample_count": 0,
        }

    first = rows[0]
    last = rows[-1]
    last_hotm_xp = float(last[4])
    cur_tier = _hotm_tier_from_xp(last_hotm_xp)
    if cur_tier < len(HOTM_XP):
        next_hotm_tier: int | None = cur_tier + 1
        target_xp = HOTM_XP[cur_tier]
    else:
        next_hotm_tier = None
        target_xp = 0

    span_seconds = max(0.0, (_parse_utc_iso(last[0]) - _parse_utc_iso(first[0])).total_seconds())
    span_hours = round(span_seconds / 3600.0, 2)
    delta_sb_level = round(float(last[1]) - float(first[1]), 2)
    delta_cash = round(float(last[2]) - float(first[2]), 2)
    delta_mp = int(last[3]) - int(first[3])
    delta_hotm_xp = round(last_hotm_xp - float(first[4]), 1)

    if span_seconds > 0:
        hotm_xp_per_day = round(delta_hotm_xp / (span_seconds / 86400.0), 1)
    else:
        hotm_xp_per_day = 0.0

    if next_hotm_tier is not None and hotm_xp_per_day > 0:
        remaining = max(0.0, target_xp - last_hotm_xp)
        eta_days_next_hotm: float | None = round(remaining / hotm_xp_per_day, 2)
    else:
        eta_days_next_hotm = None

    return {
        "span_hours": span_hours,
        "delta_sb_level": delta_sb_level,
        "delta_cash": delta_cash,
        "delta_mp": delta_mp,
        "delta_hotm_xp": delta_hotm_xp,
        "hotm_xp_per_day": hotm_xp_per_day,
        "next_hotm_tier": next_hotm_tier,
        "eta_days_next_hotm": eta_days_next_hotm,
        "sample_count": sample_count,
    }


def record_tip_shown(
    conn: sqlite3.Connection,
    profile_name: str,
    tip_id: str,
    now_utc: datetime.datetime | None = None,
) -> None:
    """Record a tip display for profile_name, incrementing shown_count and preserving dismissed."""
    utc_ts = _normalize_utc(now_utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    conn.execute(
        """
        INSERT INTO shown_tips (profile_name, tip_id, last_shown_utc, shown_count, dismissed)
        VALUES (?, ?, ?, 1, 0)
        ON CONFLICT(profile_name, tip_id) DO UPDATE SET
            last_shown_utc = excluded.last_shown_utc,
            shown_count = shown_tips.shown_count + 1
        """,
        (str(profile_name), str(tip_id), utc_ts),
    )
    conn.commit()


def dismiss_tip(
    conn: sqlite3.Connection,
    profile_name: str,
    tip_id: str,
    now_utc: datetime.datetime | None = None,
) -> None:
    """Mark a tip as dismissed for profile_name, creating a row if not previously shown."""
    utc_ts = _normalize_utc(now_utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    conn.execute(
        """
        INSERT INTO shown_tips (profile_name, tip_id, last_shown_utc, shown_count, dismissed)
        VALUES (?, ?, ?, 0, 1)
        ON CONFLICT(profile_name, tip_id) DO UPDATE SET
            dismissed = 1
        """,
        (str(profile_name), str(tip_id), utc_ts),
    )
    conn.commit()


def get_tip_states(conn: sqlite3.Connection, profile_name: str) -> dict[str, dict]:
    """Return {tip_id: {last_shown_utc, shown_count, dismissed}} for profile_name."""
    rows = conn.execute(
        """
        SELECT tip_id, last_shown_utc, shown_count, dismissed
        FROM shown_tips
        WHERE profile_name = ?
        """,
        (str(profile_name),),
    ).fetchall()
    return {
        str(tip_id): {
            "last_shown_utc": str(last_shown_utc),
            "shown_count": int(shown_count),
            "dismissed": bool(dismissed),
        }
        for tip_id, last_shown_utc, shown_count, dismissed in rows
    }


def reset_tip_history(
    conn: sqlite3.Connection,
    profile_name: str,
    include_dismissed: bool = False,
) -> int:
    """Delete shown_tips rows for profile_name and return deleted row count."""
    before = conn.total_changes
    if include_dismissed:
        conn.execute(
            "DELETE FROM shown_tips WHERE profile_name = ?",
            (str(profile_name),),
        )
    else:
        conn.execute(
            "DELETE FROM shown_tips WHERE profile_name = ? AND dismissed = 0",
            (str(profile_name),),
        )
    conn.commit()
    return conn.total_changes - before


def set_rift_override(
    conn: sqlite3.Connection,
    profile_name: str,
    kind: str,
    item_id: str,
    status: str = "done",
    now_utc: datetime.datetime | None = None,
) -> None:
    """Upsert a manual Rift guide/soul override for profile_name."""
    utc_ts = _normalize_utc(now_utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    conn.execute(
        """
        INSERT INTO rift_overrides (profile_name, kind, item_id, status, updated_utc)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(profile_name, kind, item_id) DO UPDATE SET
            status = excluded.status,
            updated_utc = excluded.updated_utc
        """,
        (str(profile_name), str(kind), str(item_id), str(status), utc_ts),
    )
    conn.commit()


def clear_rift_override(
    conn: sqlite3.Connection,
    profile_name: str,
    kind: str,
    item_id: str,
) -> bool:
    """Delete a manual Rift override row and return True if a row was removed."""
    before = conn.total_changes
    conn.execute(
        "DELETE FROM rift_overrides WHERE profile_name = ? AND kind = ? AND item_id = ?",
        (str(profile_name), str(kind), str(item_id)),
    )
    conn.commit()
    return (conn.total_changes - before) > 0


def get_rift_overrides(
    conn: sqlite3.Connection,
    profile_name: str,
    kind: str | None = None,
) -> dict[tuple[str, str], dict]:
    """Return {(kind, item_id): {status, updated_utc}} for profile_name, optionally filtered by kind."""
    sql = "SELECT kind, item_id, status, updated_utc FROM rift_overrides WHERE profile_name = ?"
    params: tuple[str, ...] = (str(profile_name),)
    if kind is not None:
        sql += " AND kind = ?"
        params = (str(profile_name), str(kind))
    rows = conn.execute(sql, params).fetchall()
    return {
        (str(r_kind), str(item_id)): {
            "status": str(status),
            "updated_utc": str(updated_utc),
        }
        for r_kind, item_id, status, updated_utc in rows
    }
