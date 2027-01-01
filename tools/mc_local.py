#!/usr/bin/env python3
"""Read-only Minecraft log parser, backfill, and local mod JSON snapshot readers."""

import datetime
import gzip
import json
import math
import re
import sqlite3
import sys
import zlib
from collections import deque
from pathlib import Path

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from sb_constants import CROESUS_WINDOW_MS  # noqa: E402
import sb_ledger  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_PATH = ROOT / "profile" / "config.json"
LOG_PARSER_VERSION = "5"

_MC_COLOR_RE = re.compile(r"§[0-9a-fk-orA-FK-ORzZ]")
_PUA_RE = re.compile(r"[\ue000-\uf8ff]+")
_LOG_TIME_RE = re.compile(r"^\[(\d{2}):(\d{2}):(\d{2})\]")
_CHAT_LINE_RE = re.compile(r"^\[(\d{2}):(\d{2}):(\d{2})\]\s+\[[^\]]+\]:\s+\[CHAT\]\s+(.*)$", re.DOTALL)
_CHAT_REPEAT_RE = re.compile(r"^(.*?)(?:\s*\((\d+)\))?$", re.DOTALL)
_GZ_DATE_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})(?:-|\.)")

_PROFILE_SWITCH_RE = re.compile(r"^You are playing on profile:\s+([A-Za-z0-9_]+)")
_HOTM_COMMISSION_RE = re.compile(r"^(.+?)\s+Commission Complete!")
_HOTF_STARLYN_DAILY_RE = re.compile(r"\+\s*[\d,]+\s+HOTF Exp\s+\(Daily Bonus\)")
_HOTF_STARLYN_WHISPER_DAILY_RE = re.compile(
    r"\+\s*[\d,]+\s+(?:Forest|Desert)\s+Whispers\s+\(Daily Bonus\)",
    re.IGNORECASE,
)
_HOTF_STARLYN_SUMMARY_RE = re.compile(
    r"^\+\s*([\d,]+)\s+(?:HOTF Exp|(?:Forest|Desert)\s+Whispers)$",
    re.IGNORECASE,
)
_HOTF_STARLYN_CLAIM_RE = re.compile(r"^STARLYN CONTEST REWARDS CLAIMED$")
_EXP_SUPERPAIRS_RE = re.compile(r"^You claimed the Superpairs rewards!$")
_EXP_ADDON_RE = re.compile(r"^You claimed the (Chronomatron|Ultrasequencer) rewards!$")
_RIFT_INFUSION_RE = re.compile(r"^Your dimensional infusion has been consumed!$")
_RIFT_FREE_CHARGE_RE = re.compile(r"^INFUSED!\s+Used one of your free Rift charges!$", re.IGNORECASE)
_KING_TALKED_RE = re.compile(r"^You have met (\d+)/7 Kings\.")
_FETCHUR_DONE_RE = re.compile(r"^\[NPC\]\s*Fetchur:\s*thanks\b", re.IGNORECASE)
_PUZZLER_DONE_RE = re.compile(
    r"^(?:Puzzler gave you [\d,]+ Mithril Powder for solving the puzzle!|\[NPC\]\s*Puzzler:.*\bsolved\b)",
    re.IGNORECASE,
)
_CROESUS_WINDOW_MS = CROESUS_WINDOW_MS
_KUUDRA_PAIR_WINDOW_MS = 120_000
_DUNGEON_CHEST_OPEN_RE = re.compile(
    r"^(WOOD|GOLD|DIAMOND|EMERALD|OBSIDIAN|BEDROCK)\s+CHEST\s+REWARDS$",
    re.IGNORECASE,
)
_KUUDRA_CHEST_OPEN_RE = re.compile(
    r"^(FREE|PAID|KUUDRA(?:\s+[A-Z]+)*)\s+CHEST\s+REWARDS$",
    re.IGNORECASE,
)


def _now_ms() -> int:
    return int(datetime.datetime.now(datetime.timezone.utc).timestamp() * 1000)
_SB_LEVEL_UP_RE = re.compile(r"^Level \d+\s*[-➡➜→>]+\s*\[(\d+)\]")
_COLLECTION_UP_RE = re.compile(
    r"^COLLECTION LEVEL UP\s+(.+?)\s+([IVX\d]+)(?:\s*[-➜➡→>]+\s*([IVX\d]+))?$"
)
_DUNGEON_SBE_RE = re.compile(
    r"^(?:-+(?:\\n|\s)+)?The Catacombs\s*-\s*(Entrance|[FM]\d+)\b"
    r"(?:.*?(?:(?<=\\n)|\b)in\s+((?:\d+h\s*)?(?:\d+m\s*)?\d+s))?"
    r".*?(?:(?<=\\n)|\b)Score:\s*(\d+)\s*\(([A-S]\+?)\)",
    re.DOTALL,
)
_DUNGEON_TEAM_SCORE_RE = re.compile(r"^Team Score:\s*(\d+)\s*\(([A-S]\+?)\)")
_SLAYER_BOSS_SLAIN_RE = re.compile(r"^NICE!\s+SLAYER BOSS SLAIN!$")
_RARE_DROP_RE = re.compile(
    r"^(?:(?:CRAZY|VERY)\s+)?(?:RARE|INSANE|PRAY RNGESUS|PET)\s+DROP!\s+(.+?)(?:\s*\(\+\d+[^)]*\))?$"
)
_BESTIARY_UP_RE = re.compile(r"^BESTIARY\s+(.+?)\s+([IVXLCDM\d]+)\s*[-➡➜→>]+\s*([IVXLCDM\d]+)$")
_SKILL_UP_RE = re.compile(r"^SKILL LEVEL UP\s+([A-Za-z]+)\s+([IVXLCDM\d]+)\s*[-➡➜→>]+\s*([IVXLCDM\d]+)$")


def _local_tzinfo(local_tz: datetime.tzinfo | None = None) -> datetime.tzinfo:
    if local_tz is not None:
        return local_tz
    return datetime.datetime.now().astimezone().tzinfo or datetime.timezone.utc


def _uuid_variants(uuid: str) -> tuple[str, str]:
    raw = str(uuid or "").strip().lower().replace("-", "")
    if len(raw) == 32:
        dashed = f"{raw[:8]}-{raw[8:12]}-{raw[12:16]}-{raw[16:20]}-{raw[20:]}"
        return dashed, raw
    return str(uuid or "").strip().lower(), raw


def _lookup_uuid_key(mapping: object, uuid: str):
    if not isinstance(mapping, dict):
        return None
    dashed, dashless = _uuid_variants(uuid)
    for key in (dashed, dashless):
        if key in mapping:
            return mapping[key]
    for k, v in mapping.items():
        if str(k).strip().lower().replace("-", "") == dashless:
            return v
    return None


def _lookup_profile_key(mapping: object, profile_name: str):
    if not isinstance(mapping, dict):
        return None
    target = str(profile_name or "").strip()
    for key in (target, target.lower(), target.capitalize()):
        if key in mapping:
            return mapping[key]
    target_low = target.lower()
    for k, v in mapping.items():
        if str(k).strip().lower() == target_low:
            return v
    return None


def _read_json_readonly(path: Path) -> tuple[object | None, str | None]:
    if not path.exists():
        return None, None
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return json.load(f), None
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        return None, f"{path.name}: {exc}"


def get_mc_instance_dir(cfg: dict | None = None) -> Path | None:
    """Return configured Minecraft instance Path from cfg or profile/config.json, else None."""
    data = cfg
    if data is None:
        loaded, err = _read_json_readonly(DEFAULT_CONFIG_PATH)
        if err or not isinstance(loaded, dict):
            return None
        data = loaded
    if not isinstance(data, dict):
        return None
    raw = str(data.get("mc_instance_dir") or "").strip()
    return Path(raw) if raw else None


def strip_mc(text: str) -> str:
    """Strip Minecraft color and formatting codes (§0-§9, §a-§f, §k-§o, §r)."""
    return _MC_COLOR_RE.sub("", text)


def _match_chat_event(text: str) -> tuple[str, str] | None:
    if m := _HOTM_COMMISSION_RE.match(text):
        return "hotm_commission", m.group(1).strip()
    if _HOTF_STARLYN_DAILY_RE.search(text) or _HOTF_STARLYN_WHISPER_DAILY_RE.search(text):
        return "hotf_starlyn_daily", text
    if _HOTF_STARLYN_CLAIM_RE.match(text):
        return "hotf_starlyn_claim", "Starlyn Contest"
    if _EXP_SUPERPAIRS_RE.match(text):
        return "experiment_superpairs", "Superpairs"
    if m := _EXP_ADDON_RE.match(text):
        return "experiment_addon", m.group(1)
    if _RIFT_INFUSION_RE.match(text):
        return "rift_infusion_consumed", "consumed"
    if _RIFT_FREE_CHARGE_RE.match(text):
        return "rift_free_charge_used", "free_charge"
    if m := _KING_TALKED_RE.match(text):
        return "king_talked", f"{m.group(1)}/7"
    if _FETCHUR_DONE_RE.match(text):
        return "fetchur_done", "Fetchur"
    if m := _PUZZLER_DONE_RE.match(text):
        return "puzzler_done", "Puzzler"
    if m := _KUUDRA_CHEST_OPEN_RE.match(text):
        return "kuudra_chest_open", m.group(1).upper()
    if m := _DUNGEON_CHEST_OPEN_RE.match(text):
        return "dungeon_chest_open", m.group(1).upper()
    if m := _SB_LEVEL_UP_RE.match(text):
        return "sb_level_up", m.group(1)
    if m := _COLLECTION_UP_RE.match(text):
        item, tier_from, tier_to = m.group(1).strip(), m.group(2), m.group(3)
        detail = f"{item} {tier_from}->{tier_to}" if tier_to else f"{item} {tier_from}"
        return "collection_level_up", detail
    if m := _DUNGEON_SBE_RE.match(text):
        floor, duration, score, grade = m.group(1), m.group(2), m.group(3), m.group(4)
        detail = f"{floor} Score {score} ({grade})"
        if duration:
            detail = f"{detail} {' '.join(duration.split())}"
        return "dungeon_run_complete", detail
    if m := _DUNGEON_TEAM_SCORE_RE.match(text):
        return "dungeon_run_complete", f"Score {m.group(1)} ({m.group(2)})"
    if _SLAYER_BOSS_SLAIN_RE.match(text):
        return "slayer_boss_slain", "slain"
    if "DROP!" in text:
        clean_drop_line = _PUA_RE.sub("", text).strip()
        if m := _RARE_DROP_RE.match(clean_drop_line):
            item = m.group(1).strip()
            if item:
                return "rare_drop", item
    if m := _BESTIARY_UP_RE.match(text):
        return "bestiary_level_up", f"{m.group(1).strip()} {m.group(2)}->{m.group(3)}"
    if m := _SKILL_UP_RE.match(text):
        return "skill_level_up", f"{m.group(1)} {m.group(2)}->{m.group(3)}"
    return None


def parse_chat_lines(
    lines: list[str],
    base_local_date: datetime.date,
    source_file: str,
    default_profile: str = "Banana",
    local_tz: datetime.tzinfo | None = None,
) -> tuple[list[dict], str]:
    """Parse log lines into UTC-bucketed event dicts and return (events, ending_profile_name)."""
    tz = _local_tzinfo(local_tz)
    cur_date = base_local_date
    prev_secs: int | None = None
    active_profile = str(default_profile or "Banana")
    events: list[dict] = []
    seen_in_sec: dict[tuple[str, str, str, str], int] = {}
    starlyn_claim: dict | None = None

    for raw_line in lines:
        line = raw_line.rstrip("\r\n")
        tm = _LOG_TIME_RE.match(line)
        if not tm:
            continue
        hh, mm, ss = int(tm.group(1)), int(tm.group(2)), int(tm.group(3))
        if not (0 <= hh <= 23 and 0 <= mm <= 59 and 0 <= ss <= 59):
            continue
        cur_secs = hh * 3600 + mm * 60 + ss
        if prev_secs is not None and cur_secs + 3600 < prev_secs:
            cur_date += datetime.timedelta(days=1)
        prev_secs = cur_secs

        cm = _CHAT_LINE_RE.match(line)
        if not cm:
            continue

        cleaned = strip_mc(cm.group(4)).strip()
        if not cleaned:
            continue

        rm = _CHAT_REPEAT_RE.match(cleaned)
        base_text = rm.group(1).strip() if rm else cleaned
        repeat_num = int(rm.group(2)) if (rm and rm.group(2)) else None

        if pm := _PROFILE_SWITCH_RE.match(base_text):
            active_profile = pm.group(1)
            starlyn_claim = None
            continue

        if starlyn_claim is not None:
            if (
                cur_date != starlyn_claim["date"]
                or cur_secs < starlyn_claim["secs"]
                or (cur_secs - starlyn_claim["secs"]) > 2
                or starlyn_claim["lines_left"] <= 0
            ):
                starlyn_claim = None
            else:
                starlyn_claim["lines_left"] -= 1

        matched = _match_chat_event(base_text)
        if matched is None:
            if starlyn_claim is not None:
                sm = _HOTF_STARLYN_SUMMARY_RE.match(base_text)
                if sm:
                    amt = int(sm.group(1).replace(",", ""))
                    if amt >= 1200 and not starlyn_claim["saw_explicit"] and not starlyn_claim["emitted_summary"]:
                        matched = ("hotf_starlyn_daily", base_text)
                        starlyn_claim["emitted_summary"] = True
            if matched is None:
                continue

        event_type, detail = matched
        if event_type == "hotf_starlyn_claim":
            starlyn_claim = {
                "date": cur_date,
                "secs": cur_secs,
                "lines_left": 8,
                "saw_explicit": False,
                "emitted_summary": False,
            }
        elif event_type == "hotf_starlyn_daily":
            if starlyn_claim is not None:
                starlyn_claim["saw_explicit"] = True
        else:
            starlyn_claim = None
        local_dt = datetime.datetime(
            cur_date.year, cur_date.month, cur_date.day, hh, mm, ss, tzinfo=tz
        )
        utc_dt = local_dt.astimezone(datetime.timezone.utc)
        utc_ts = utc_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
        utc_day = utc_dt.strftime("%Y-%m-%d")

        sec_key = (active_profile, utc_ts, event_type, detail)
        next_idx = seen_in_sec.get(sec_key, 0)
        occ_idx = max(next_idx, repeat_num - 1) if repeat_num is not None else next_idx
        seen_in_sec[sec_key] = occ_idx + 1

        events.append(
            {
                "profile_name": active_profile,
                "utc_ts": utc_ts,
                "utc_day": utc_day,
                "event_type": event_type,
                "detail": detail,
                "source_file": source_file,
                "occurrence_idx": occ_idx,
            }
        )

    return events, active_profile


def anchor_latest_log_date(
    lines: list[str],
    mtime: float,
    local_tz: datetime.tzinfo | None = None,
) -> datetime.date:
    """Resolve starting local calendar date of latest.log from file mtime and midnight wraps."""
    tz = _local_tzinfo(local_tz)
    mtime_dt = datetime.datetime.fromtimestamp(mtime, tz=tz)
    end_date = mtime_dt.date()
    mtime_secs = mtime_dt.hour * 3600 + mtime_dt.minute * 60 + mtime_dt.second

    prev_secs: int | None = None
    last_secs: int | None = None
    wrap_count = 0
    for line in lines:
        tm = _LOG_TIME_RE.match(line)
        if not tm:
            continue
        hh, mm, ss = int(tm.group(1)), int(tm.group(2)), int(tm.group(3))
        if not (0 <= hh <= 23 and 0 <= mm <= 59 and 0 <= ss <= 59):
            continue
        cur_secs = hh * 3600 + mm * 60 + ss
        if prev_secs is not None and cur_secs + 3600 < prev_secs:
            wrap_count += 1
        prev_secs = cur_secs
        last_secs = cur_secs

    if last_secs is not None and last_secs > mtime_secs + 3600:
        end_date -= datetime.timedelta(days=1)

    return end_date - datetime.timedelta(days=wrap_count)


def backfill_logs(
    conn: sqlite3.Connection,
    instance_dir: Path,
    default_profile: str = "Banana",
    local_tz: datetime.tzinfo | None = None,
) -> dict:
    """Read-only scan of un-ingested *.log.gz archives and latest.log into SQLite ledger."""
    logs_dir = Path(instance_dir) / "logs"
    result = {"files_scanned": 0, "events_added": 0, "errors": []}
    if not logs_dir.is_dir():
        return result

    tz = _local_tzinfo(local_tz)
    if sb_ledger.get_state(conn, "log_parser_version") != LOG_PARSER_VERSION:
        sb_ledger.clear_ingested_files(conn)
        sb_ledger.set_state(conn, "log_parser_version", LOG_PARSER_VERSION)

    gz_files = sorted(
        (p for p in logs_dir.iterdir() if p.is_file() and p.name.endswith(".log.gz")),
        key=lambda p: p.name,
    )

    for gz_path in gz_files:
        try:
            st = gz_path.stat()
        except OSError as exc:
            result["errors"].append(f"{gz_path.name}: {exc}")
            continue

        if sb_ledger.is_file_ingested(conn, gz_path.name, st.st_size, st.st_mtime):
            continue

        dm = _GZ_DATE_RE.match(gz_path.name)
        if dm:
            try:
                base_date = datetime.date.fromisoformat(dm.group(1))
            except ValueError:
                base_date = datetime.datetime.fromtimestamp(st.st_mtime, tz=tz).date()
        else:
            base_date = datetime.datetime.fromtimestamp(st.st_mtime, tz=tz).date()

        try:
            with gzip.open(gz_path, "rt", encoding="utf-8", errors="replace") as f:
                lines = f.readlines()
        except (OSError, EOFError, gzip.BadGzipFile, zlib.error) as exc:
            result["errors"].append(f"{gz_path.name}: {exc}")
            continue

        events, _ = parse_chat_lines(
            lines,
            base_local_date=base_date,
            source_file=gz_path.name,
            default_profile=default_profile,
            local_tz=tz,
        )
        result["events_added"] += sb_ledger.insert_events(conn, events)
        sb_ledger.mark_file_ingested(conn, gz_path.name, st.st_size, st.st_mtime)
        result["files_scanned"] += 1

    latest_path = logs_dir / "latest.log"
    if latest_path.is_file():
        try:
            st = latest_path.stat()
            with open(latest_path, "r", encoding="utf-8", errors="replace") as f:
                lines = f.readlines()
            base_date = anchor_latest_log_date(lines, st.st_mtime, local_tz=tz)
            events, _ = parse_chat_lines(
                lines,
                base_local_date=base_date,
                source_file="latest.log",
                default_profile=default_profile,
                local_tz=tz,
            )
            result["events_added"] += sb_ledger.insert_events(conn, events)
            result["files_scanned"] += 1
        except OSError as exc:
            result["errors"].append(f"latest.log: {exc}")

    return result


def read_skyhanni_snapshot(
    instance_dir: Path,
    uuid: str,
    profile_name: str,
    *,
    now_ms: int | None = None,
) -> dict:
    """Read SkyHanni config/skyhanni/config.json profile storage read-only."""
    out = {
        "placed_minions": [],
        "kings_talked_to": [],
        "bazaar_orders": {"buy_count": 0, "sell_count": 0, "buy_orders": {}, "sell_offers": {}},
        "chocolate_factory": {},
        "powder_tracker": {},
        "experimentation": {},
        "stats": {},
        "croesus_unopened": [],
        "croesus_runs": [],
        "errors": [],
    }
    cfg_path = Path(instance_dir) / "config" / "skyhanni" / "config.json"
    data, err = _read_json_readonly(cfg_path)
    if err:
        out["errors"].append(f"skyhanni/{err}")
        return out
    if not isinstance(data, dict):
        return out

    storage = data.get("storage") if isinstance(data.get("storage"), dict) else {}
    players = storage.get("players") if isinstance(storage.get("players"), dict) else {}
    player_obj = _lookup_uuid_key(players, uuid)
    if not isinstance(player_obj, dict):
        return out

    prof = _lookup_profile_key(player_obj.get("profiles", {}), profile_name)
    if not isinstance(prof, dict):
        return out

    minions_raw = prof.get("minions")
    if isinstance(minions_raw, dict):
        out["placed_minions"] = [
            {
                "name": str(val.get("displayName") or ""),
                "pos": str(pos),
                "last_clicked": val.get("lastClicked", 0),
            }
            for pos, val in sorted(minions_raw.items())
            if isinstance(val, dict)
        ]

    mining = prof.get("mining")
    if isinstance(mining, dict) and isinstance(mining.get("kingsTalkedTo"), list):
        out["kings_talked_to"] = list(mining["kingsTalkedTo"])

    bz = prof.get("bazaarOrders")
    if isinstance(bz, dict):
        buy_orders = bz.get("buyOrders") if isinstance(bz.get("buyOrders"), dict) else {}
        sell_offers = bz.get("sellOffers") if isinstance(bz.get("sellOffers"), dict) else {}
        out["bazaar_orders"] = {
            "buy_count": len(buy_orders),
            "sell_count": len(sell_offers),
            "buy_orders": buy_orders,
            "sell_offers": sell_offers,
        }

    cf = prof.get("chocolateFactory")
    if isinstance(cf, dict):
        out["chocolate_factory"] = {
            k: cf[k]
            for k in (
                "rawChocPerSecond",
                "chocolateMultiplier",
                "currentRabbits",
                "maxRabbits",
                "currentChocolate",
                "maxChocolate",
            )
            if k in cf
        }

    pt = prof.get("powderTracker")
    if isinstance(pt, dict):
        out["powder_tracker"] = {
            "totalChestPicked": pt.get("totalChestPicked", 0),
            "totalHardStoneCompacted": pt.get("totalHardStoneCompacted", 0),
            "rewards": pt.get("rewards") if isinstance(pt.get("rewards"), dict) else {},
        }

    exp = prof.get("experimentation")
    if isinstance(exp, dict):
        dry = exp.get("dryStreak") if isinstance(exp.get("dryStreak"), dict) else {}
        tracker = exp.get("experimentsProfitTracker") if isinstance(exp.get("experimentsProfitTracker"), dict) else {}
        out["experimentation"] = {
            "dryStreak": dry,
            "experimentsDone": tracker.get("experimentsDone", 0),
            "xpGained": tracker.get("xpGained", 0),
        }

    stats = prof.get("stats")
    if isinstance(stats, dict):
        out["stats"] = dict(stats)

    dungeons = prof.get("dungeons")
    if isinstance(dungeons, dict) and isinstance(dungeons.get("runs"), list):
        ref_ms = _now_ms() if now_ms is None else int(now_ms)
        all_runs: list[dict] = []
        unopened: list[dict] = []
        for run in dungeons["runs"]:
            if not isinstance(run, dict):
                continue
            rt = run.get("runTime")
            if not isinstance(rt, (int, float)):
                continue
            age_ms = ref_ms - int(rt)
            if 0 <= age_ms <= _CROESUS_WINDOW_MS:
                state = str(run.get("openState") or "").upper()
                entry = {
                    "floor": str(run.get("floor") or "?"),
                    "run_time_ms": int(rt),
                    "expires_in_sec": max(0, int((_CROESUS_WINDOW_MS - age_ms) / 1000)),
                }
                all_runs.append({**entry, "open_state": state})
                if state == "UNOPENED":
                    unopened.append(entry)
        unopened.sort(key=lambda r: r["expires_in_sec"])
        out["croesus_runs"] = all_runs
        out["croesus_unopened"] = unopened

    return out


def _reconcile_croesus_queue(
    runs: list[dict],
    open_ts_ms: list[int],
    log_coverage_start_ms: int | None = None,
) -> list[dict]:
    unopened_fallback = sorted(
        (
            {
                "floor": str(r.get("floor") or "?"),
                "run_time_ms": int(r["run_time_ms"]),
                "expires_in_sec": int(r["expires_in_sec"]),
            }
            for r in runs
            if str(r.get("open_state") or "").upper() == "UNOPENED"
        ),
        key=lambda r: r["expires_in_sec"],
    )
    if not unopened_fallback or not open_ts_ms:
        return unopened_fallback

    opens_sorted = sorted(int(ts) for ts in open_ts_ms)
    coverage_start = int(log_coverage_start_ms) if log_coverage_start_ms is not None else opens_sorted[0]

    # Build chronological event list: kind 0 = run completed (whole-second floor to match MC log timestamps),
    # kind 1 = chest opened in chat.
    timeline: list[tuple[int, int, int, dict | None]] = []
    seq = 0
    for r in sorted(runs, key=lambda x: int(x["run_time_ms"])):
        state = str(r.get("open_state") or "").upper()
        run_sec_ms = (int(r["run_time_ms"]) // 1000) * 1000
        if state in ("OPENED", "KEY_USED") and run_sec_ms < coverage_start:
            continue
        timeline.append((run_sec_ms, 0, seq, r))
        seq += 1

    for ts_ms in opens_sorted:
        timeline.append((ts_ms, 1, seq, None))
        seq += 1

    timeline.sort(key=lambda item: (item[0], item[1], item[2]))

    pending_opened_slots = 0
    pending_unopened: deque[dict] = deque()
    for _, kind, _, payload in timeline:
        if kind == 0 and payload is not None:
            state = str(payload.get("open_state") or "").upper()
            if state == "UNOPENED":
                pending_unopened.append(
                    {
                        "floor": str(payload.get("floor") or "?"),
                        "run_time_ms": int(payload["run_time_ms"]),
                        "expires_in_sec": int(payload["expires_in_sec"]),
                    }
                )
            elif state == "KEY_USED":
                pending_opened_slots += 2
            elif state == "OPENED":
                pending_opened_slots += 1
        else:
            if pending_opened_slots > 0:
                pending_opened_slots -= 1
            elif pending_unopened:
                pending_unopened.popleft()

    return sorted(pending_unopened, key=lambda r: r["expires_in_sec"])


def _coalesce_kuudra_opens(opens: list[int | tuple[int, str]]) -> list[int]:
    """Pair opposite-type FREE+PAID Kuudra chest opens within 120s into single run claims."""
    if not opens:
        return []
    norm: list[tuple[int, str]] = []
    for entry in opens:
        if isinstance(entry, (tuple, list)) and len(entry) >= 2:
            norm.append((int(entry[0]), str(entry[1] or "").strip().upper()))
        else:
            norm.append((int(entry), ""))
    norm.sort(key=lambda item: item[0])

    coalesced: list[int] = []
    used = [False] * len(norm)
    for i, (ts_a, det_a) in enumerate(norm):
        if used[i]:
            continue
        used[i] = True
        coalesced.append(ts_a)
        if det_a in ("FREE", "PAID"):
            partner = "PAID" if det_a == "FREE" else "FREE"
            for j in range(i + 1, len(norm)):
                if used[j]:
                    continue
                ts_b, det_b = norm[j]
                if ts_b - ts_a > _KUUDRA_PAIR_WINDOW_MS:
                    break
                if det_b == partner:
                    used[j] = True
                    break
    return coalesced


def reconcile_croesus_unopened(
    runs: list[dict],
    chest_open_ts_ms: list[int],
    *,
    kuudra_open_ts_ms: list[int | tuple[int, str]] | None = None,
    log_coverage_start_ms: int | None = None,
) -> list[dict]:
    """Reconcile SkyHanni Croesus runs against Dungeon and Kuudra chat chest-open FIFO queues.

    SkyHanni only updates run openState to OPENED when the Croesus main menu is
    re-opened, leaving the last claimed chest (or chests claimed inside the
    boss room) stuck as UNOPENED. Dungeon (non-T*) and Kuudra (T1-T5) runs are
    reconciled in independent FIFO queues so Dungeon opens never clear Kuudra runs
    and vice versa. Paired FREE+PAID Kuudra opens within 120s coalesce to 1 claim.
    """
    dungeon_runs = [r for r in runs if not str(r.get("floor") or "").strip().upper().startswith("T")]
    kuudra_runs = [r for r in runs if str(r.get("floor") or "").strip().upper().startswith("T")]
    kuudra_claims = _coalesce_kuudra_opens(list(kuudra_open_ts_ms or []))
    rem = _reconcile_croesus_queue(
        dungeon_runs,
        list(chest_open_ts_ms or []),
        log_coverage_start_ms=log_coverage_start_ms,
    ) + _reconcile_croesus_queue(
        kuudra_runs,
        kuudra_claims,
        log_coverage_start_ms=log_coverage_start_ms,
    )
    return sorted(rem, key=lambda r: r["expires_in_sec"])


def _read_skyblockapi_file(
    sbapi_dir: Path,
    filename: str,
    uuid: str,
    profile_name: str | None,
    errors: list[str],
) -> dict:
    data, err = _read_json_readonly(sbapi_dir / filename)
    if err:
        errors.append(f"skyblockapi/{err}")
        return {}
    if not isinstance(data, dict):
        return {}
    root_data = data.get("@skyblockapi:data")
    user_obj = _lookup_uuid_key(root_data, uuid)
    if not isinstance(user_obj, dict):
        return {}
    if profile_name is None:
        return dict(user_obj)
    prof_obj = _lookup_profile_key(user_obj, profile_name)
    return dict(prof_obj) if isinstance(prof_obj, dict) else {}


def _empty_election() -> dict:
    return {
        "mayor": {"id": "", "perks": []},
        "minister": {"id": "", "perks": []},
        "next_mayor_time": 0,
    }


def _norm_election_candidate(raw: object) -> dict:
    if not isinstance(raw, dict):
        return {"id": "", "perks": []}
    perks_raw = raw.get("perks")
    perks = [str(p) for p in perks_raw if p is not None] if isinstance(perks_raw, list) else []
    return {"id": str(raw.get("id") or ""), "perks": perks}


def _read_skyblockapi_election_with_errors(sbapi_dir: Path, errors: list[str]) -> dict:
    data, err = _read_json_readonly(sbapi_dir / "election.json")
    if err:
        errors.append(f"skyblockapi/{err}")
        return _empty_election()
    if not isinstance(data, dict):
        return _empty_election()
    root_data = data.get("@skyblockapi:data")
    if not isinstance(root_data, dict):
        return _empty_election()
    raw_nmt = root_data.get("next_mayor_time")
    try:
        next_mayor_time = int(raw_nmt) if raw_nmt is not None else 0
    except (TypeError, ValueError):
        next_mayor_time = 0
    return {
        "mayor": _norm_election_candidate(root_data.get("mayor")),
        "minister": _norm_election_candidate(root_data.get("minister")),
        "next_mayor_time": next_mayor_time,
    }


def read_skyblockapi_election(instance_dir: Path | None) -> dict:
    """Read SkyBlockAPI election.json (@skyblockapi:data directly, no UUID nesting)."""
    if instance_dir is None:
        return _empty_election()
    sbapi_dir = Path(instance_dir) / "config" / "skyblockapi"
    return _read_skyblockapi_election_with_errors(sbapi_dir, [])


def _clamp_nonneg_int(val: object) -> int:
    if isinstance(val, bool) or val is None:
        return 0
    try:
        num = float(val)
    except (TypeError, ValueError):
        return 0
    if not math.isfinite(num):
        return 0
    return max(0, int(num))


def _sanitize_json_value(val: object):
    """Sanitize nested JSON values: convert non-finite floats to 0.0, copy containers."""
    if isinstance(val, bool) or val is None or isinstance(val, (str, int)):
        return val
    if isinstance(val, float):
        return val if math.isfinite(val) else 0.0
    if isinstance(val, list):
        return [_sanitize_json_value(x) for x in val]
    if isinstance(val, dict):
        return {str(k): _sanitize_json_value(v) for k, v in val.items()}
    return str(val)


def resolve_modpack_repo_file(instance_dir: Path | None, *rel_candidates: str) -> Path | None:
    """Resolve a read-only modpack repo file safely within instance_dir without path traversal."""
    if instance_dir is None or not rel_candidates:
        return None
    try:
        base = Path(instance_dir).resolve()
    except OSError:
        return None
    if not base.is_dir():
        return None

    roots = (
        base / "skyhanni" / "neurepo",
        base / "skyhanni" / "shrepo",
        base / "meowdding-repo-cache",
        base / "config" / "skyblocker" / "item-repo",
        base,
    )
    for rel in rel_candidates:
        raw_rel = str(rel or "").strip()
        if not raw_rel:
            continue
        norm_rel = raw_rel.replace("\\", "/")
        rel_path = Path(norm_rel)
        if (
            rel_path.is_absolute()
            or rel_path.drive
            or rel_path.anchor
            or (len(norm_rel) >= 2 and norm_rel[1] == ":" and norm_rel[0].isalpha())
            or ".." in rel_path.parts
            or ".." in norm_rel.split("/")
        ):
            continue
        for root in roots:
            if not root.is_dir():
                continue
            try:
                root_resolved = root.resolve()
                cand = (root_resolved / rel_path).resolve()
            except OSError:
                continue
            if not cand.is_relative_to(base) or not cand.is_relative_to(root_resolved):
                continue
            if cand.is_file():
                return cand
    return None


def _resolve_sbapi_profile_entry(
    instance_dir: Path | None,
    filename: str,
    uuid: str = "",
    profile_name: str = "",
) -> dict:
    """Read a SkyBlockAPI player/profile entry, supporting optional uuid/profile fallback."""
    if instance_dir is None:
        return {}
    sbapi_dir = Path(instance_dir) / "config" / "skyblockapi"
    data, err = _read_json_readonly(sbapi_dir / filename)
    if err or not isinstance(data, dict):
        return {}
    root_data = data.get("@skyblockapi:data")
    if not isinstance(root_data, dict) or not root_data:
        return {}

    cfg_uuid = ""
    cfg_prof = ""
    if not uuid or not profile_name:
        cfg_data, cfg_err = _read_json_readonly(DEFAULT_CONFIG_PATH)
        if not cfg_err and isinstance(cfg_data, dict):
            cfg_uuid = str(cfg_data.get("uuid") or "").strip()
            cfg_prof = str(cfg_data.get("profile_name") or "").strip()

    user_obj = None
    if str(uuid or "").strip():
        user_obj = _lookup_uuid_key(root_data, uuid)
    else:
        if cfg_uuid:
            user_obj = _lookup_uuid_key(root_data, cfg_uuid)
        if not isinstance(user_obj, dict):
            for key in sorted(root_data.keys(), key=str):
                if isinstance(root_data[key], dict):
                    user_obj = root_data[key]
                    break
    if not isinstance(user_obj, dict) or not user_obj:
        return {}

    prof_obj = None
    if str(profile_name or "").strip():
        prof_obj = _lookup_profile_key(user_obj, profile_name)
    else:
        if cfg_prof:
            prof_obj = _lookup_profile_key(user_obj, cfg_prof)
        if not isinstance(prof_obj, dict):
            for key in sorted(user_obj.keys(), key=str):
                if isinstance(user_obj[key], dict):
                    prof_obj = user_obj[key]
                    break
    return dict(prof_obj) if isinstance(prof_obj, dict) else {}


def read_skyblockapi_trophy_frogs(
    instance_dir: Path | None,
    uuid: str = "",
    profile_name: str = "",
) -> dict:
    """Read SkyBlockAPI config/skyblockapi/trophy_fish.json (stores 12 Lotus Atoll Trophy Frogs only)."""
    prof = _resolve_sbapi_profile_entry(instance_dir, "trophy_fish.json", uuid, profile_name)
    if not prof:
        return {}
    raw_map = prof.get("data") if isinstance(prof.get("data"), dict) else prof
    if not isinstance(raw_map, dict):
        return {}
    frogs: dict[str, dict[str, int]] = {}
    total_caught = 0
    unlocked = 0
    for frog_id, tier_counts in raw_map.items():
        fkey = str(frog_id).strip().upper()
        if not fkey or not isinstance(tier_counts, dict):
            continue
        tiers_out = {
            t: _clamp_nonneg_int(tier_counts.get(t, tier_counts.get(t.lower())))
            for t in ("BRONZE", "SILVER", "GOLD", "DIAMOND")
        }
        frog_sum = sum(tiers_out.values())
        total_caught += frog_sum
        if frog_sum > 0:
            unlocked += 1
        frogs[fkey] = tiers_out
    if not frogs:
        return {}
    return {
        "frogs": frogs,
        "total_caught": total_caught,
        "unlocked_frogs": unlocked,
    }


def read_skyblockapi_hotf(
    instance_dir: Path | None,
    uuid: str = "",
    profile_name: str = "",
) -> dict:
    """Read SkyBlockAPI config/skyblockapi/hotf.json read-only."""
    prof = _resolve_sbapi_profile_entry(instance_dir, "hotf.json", uuid, profile_name)
    if not prof:
        return {}
    cur_name = str(prof.get("currentLoadoutName") or "").strip()
    raw_loadouts = prof.get("loadouts")
    loadouts_out: list[dict] = []
    if isinstance(raw_loadouts, list):
        for entry in raw_loadouts:
            if not isinstance(entry, dict):
                continue
            perks_raw = entry.get("perks") if isinstance(entry.get("perks"), dict) else {}
            perks_out: dict[str, dict] = {}
            for pname, pinfo in perks_raw.items():
                key = str(pname).strip()
                if not key or not isinstance(pinfo, dict):
                    continue
                perks_out[key] = {
                    "level": _clamp_nonneg_int(pinfo.get("level")),
                    "unlocked": bool(pinfo.get("unlocked", False)),
                    "disabled": bool(pinfo.get("disabled", False)),
                }
            loadouts_out.append({
                "name": str(entry.get("name") or ""),
                "index": _clamp_nonneg_int(entry.get("index")),
                "perks": perks_out,
            })

    active_perks: dict[str, dict] = {}
    for ld in loadouts_out:
        if cur_name and ld["name"] == cur_name:
            active_perks = dict(ld["perks"])
            break
    if not active_perks and loadouts_out:
        active_perks = dict(loadouts_out[0]["perks"])
    if not loadouts_out and isinstance(prof.get("perks"), dict):
        for pname, pinfo in prof["perks"].items():
            key = str(pname).strip()
            if key and isinstance(pinfo, dict):
                active_perks[key] = {
                    "level": _clamp_nonneg_int(pinfo.get("level")),
                    "unlocked": bool(pinfo.get("unlocked", False)),
                    "disabled": bool(pinfo.get("disabled", False)),
                }
    if not loadouts_out and not active_perks:
        return {}
    return {
        "current_loadout": cur_name,
        "loadouts": loadouts_out,
        "perks": active_perks,
    }


def read_skyblockapi_whispers(
    instance_dir: Path | None,
    uuid: str = "",
    profile_name: str = "",
) -> dict:
    """Read SkyBlockAPI config/skyblockapi/whisper.json read-only."""
    prof = _resolve_sbapi_profile_entry(instance_dir, "whisper.json", uuid, profile_name)
    if not prof:
        return {}
    cur_name = str(prof.get("currentLoadoutName") or "").strip()
    total_raw = prof.get("total") if isinstance(prof.get("total"), dict) else {}
    forest_tot = _clamp_nonneg_int(total_raw.get("FOREST", total_raw.get("forest")))
    desert_tot = _clamp_nonneg_int(total_raw.get("DESERT", total_raw.get("desert")))

    loadouts_out: list[dict] = []
    raw_loadouts = prof.get("loadouts")
    if isinstance(raw_loadouts, list):
        for entry in raw_loadouts:
            if not isinstance(entry, dict):
                continue
            cs_raw = entry.get("currencySpent") if isinstance(entry.get("currencySpent"), dict) else {}
            loadouts_out.append({
                "name": str(entry.get("name") or ""),
                "index": _clamp_nonneg_int(entry.get("index")),
                "spent": {
                    "forest": _clamp_nonneg_int(cs_raw.get("FOREST", cs_raw.get("forest"))),
                    "desert": _clamp_nonneg_int(cs_raw.get("DESERT", cs_raw.get("desert"))),
                },
            })

    active_spent = {"forest": 0, "desert": 0}
    for ld in loadouts_out:
        if cur_name and ld["name"] == cur_name:
            active_spent = dict(ld["spent"])
            break
    if active_spent == {"forest": 0, "desert": 0} and loadouts_out:
        for ld in loadouts_out:
            if ld["spent"]["forest"] > 0 or ld["spent"]["desert"] > 0:
                active_spent = dict(ld["spent"])
                break

    if not total_raw and not loadouts_out:
        return {}
    return {
        "current_loadout": cur_name,
        "total": {"forest": forest_tot, "desert": desert_tot},
        "spent": active_spent,
        "available": {
            "forest": max(0, forest_tot - active_spent["forest"]),
            "desert": max(0, desert_tot - active_spent["desert"]),
        },
        "loadouts": loadouts_out,
    }


def read_skyhanni_profile_section(
    instance_dir: Path | None,
    uuid: str,
    profile_name: str,
    section: str,
) -> dict:
    """Read a named section from SkyHanni storage.players.<uuid>.profiles.<profile_name>.<section>."""
    sec_key = str(section or "").strip()
    if not instance_dir or not str(uuid or "").strip() or not str(profile_name or "").strip() or not sec_key:
        return {}
    _, prof = _read_skyhanni_player_profile(instance_dir, uuid, profile_name)
    if not isinstance(prof, dict):
        return {}
    val = prof.get(sec_key)
    if val is None:
        sec_low = sec_key.lower()
        for k, v in prof.items():
            if str(k).strip().lower() == sec_low:
                val = v
                break
    return _sanitize_json_value(val) if isinstance(val, dict) else {}


def read_feesh_data(instance_dir: Path | None) -> dict:
    """Read config/feesh/data.json read-only."""
    if instance_dir is None:
        return {}
    feesh_path = Path(instance_dir) / "config" / "feesh" / "data.json"
    data, err = _read_json_readonly(feesh_path)
    if err or not isinstance(data, dict):
        return {}
    return _sanitize_json_value(data)


def read_skyblockapi_attributes(instance_dir: Path | None, uuid: str, profile_name: str) -> dict[str, dict]:
    """Read SkyBlockAPI attribute_data.json into {shard_id_lower: {owned, syphoned, rarity}}."""
    if instance_dir is None:
        return {}
    sbapi_dir = Path(instance_dir) / "config" / "skyblockapi"
    raw = _read_skyblockapi_file(sbapi_dir, "attribute_data.json", uuid, profile_name, [])
    out: dict[str, dict] = {}
    for key, val in raw.items():
        if not isinstance(val, dict):
            continue
        shard_id = str(key).strip().lower().removeprefix("attribute:")
        if not shard_id:
            continue
        out[shard_id] = {
            "owned": _clamp_nonneg_int(val.get("owned")),
            "syphoned": _clamp_nonneg_int(val.get("syphoned")),
            "rarity": str(val.get("rarity") or "").strip().upper(),
        }
    return out


def read_skyblockapi_snapshot(
    instance_dir: Path,
    uuid: str,
    profile_name: str,
    *,
    now_ms: int | None = None,
) -> dict:
    """Read SkyBlockAPI JSONs (effects, personal_compactor, crystal_data, community_center, currency, forge, election)."""
    sbapi_dir = Path(instance_dir) / "config" / "skyblockapi"
    errors: list[str] = []

    effects = _read_skyblockapi_file(sbapi_dir, "effects.json", uuid, profile_name, errors)
    compactor = _read_skyblockapi_file(sbapi_dir, "personal_compactor.json", uuid, profile_name, errors)
    crystal_raw = _read_skyblockapi_file(sbapi_dir, "crystal_data.json", uuid, profile_name, errors)
    crystals = crystal_raw.get("crystals") if isinstance(crystal_raw.get("crystals"), dict) else crystal_raw
    community_center = _read_skyblockapi_file(sbapi_dir, "community_center.json", uuid, None, errors)
    if isinstance(community_center, dict) and isinstance(community_center.get("bitsAvailable"), dict):
        bits_map = community_center["bitsAvailable"]
        val = _lookup_profile_key(bits_map, profile_name)
        community_center = dict(community_center)
        community_center["bitsAvailable"] = (
            int(val)
            if isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(val)
            else 0
        )
    local_currency = _read_skyblockapi_file(sbapi_dir, "currency.json", uuid, profile_name, errors)
    local_election = _read_skyblockapi_election_with_errors(sbapi_dir, errors)

    forge_raw = _read_skyblockapi_file(sbapi_dir, "forge.json", uuid, profile_name, errors)
    ref_ms = _now_ms() if now_ms is None else int(now_ms)
    local_forge: list[dict] = []
    if isinstance(forge_raw, dict):
        for slot_key, entry in forge_raw.items():
            if not isinstance(entry, dict):
                continue
            raw_id = str(entry.get("skyBlockId") or "").strip()
            if not raw_id:
                continue
            item_id = raw_id.removeprefix("item:").upper()
            expiry_ms = int(entry.get("expiryTime") or 0)
            remaining_sec = max(0, int((expiry_ms - ref_ms) / 1000)) if expiry_ms > 0 else 0
            ready = expiry_ms > 0 and expiry_ms <= ref_ms
            local_forge.append(
                {
                    "slot": str(slot_key),
                    "item_id": item_id,
                    "expiry_ms": expiry_ms,
                    "ready": ready,
                    "remaining_sec": remaining_sec,
                }
            )
        local_forge.sort(key=lambda s: (int(s["slot"]) if s["slot"].isdigit() else 999, s["slot"]))

    return {
        "effects": effects,
        "personal_compactor": compactor,
        "crystals": crystals if isinstance(crystals, dict) else {},
        "community_center": community_center,
        "local_currency": local_currency,
        "local_forge": local_forge,
        "local_election": local_election,
        "errors": errors,
    }


def _extract_mc_text_component(comp: object) -> str:
    if comp is None:
        return ""
    if isinstance(comp, str):
        return strip_mc(comp)
    if isinstance(comp, list):
        return "".join(_extract_mc_text_component(item) for item in comp)
    if isinstance(comp, dict):
        parts = [_extract_mc_text_component(comp.get("text"))]
        extra = comp.get("extra")
        if isinstance(extra, list):
            parts.append("".join(_extract_mc_text_component(item) for item in extra))
        return "".join(parts)
    return str(comp)


def _resolve_skyocean_profile_file(
    instance_dir: Path, uuid: str, profile_name: str, filename: str
) -> Path | None:
    data_dir = Path(instance_dir) / "config" / "skyocean" / "data"
    if not data_dir.is_dir():
        return None

    dashed, dashless = _uuid_variants(uuid)
    uuid_dir: Path | None = None
    for cand in (dashed, dashless):
        p = data_dir / cand
        if p.is_dir():
            uuid_dir = p
            break
    if uuid_dir is None:
        for child in data_dir.iterdir():
            if child.is_dir() and child.name.lower().replace("-", "") == dashless:
                uuid_dir = child
                break
    if uuid_dir is None:
        return None

    target_low = str(profile_name or "").strip().lower()
    prof_dir = uuid_dir / str(profile_name or "").strip()
    if not prof_dir.is_dir():
        prof_dir = None
        for child in uuid_dir.iterdir():
            if child.is_dir() and child.name.lower() == target_low:
                prof_dir = child
                break
    if prof_dir is None:
        return None

    target_path = prof_dir / filename
    return target_path if target_path.is_file() else None


def _resolve_skyocean_chests_path(instance_dir: Path, uuid: str, profile_name: str) -> Path | None:
    return _resolve_skyocean_profile_file(instance_dir, uuid, profile_name, "chests.json")


def _normalize_mc_item_stack(stack: object) -> dict | None:
    if not isinstance(stack, dict) or not stack:
        return None
    comps = stack.get("components") if isinstance(stack.get("components"), dict) else {}
    custom_data = comps.get("minecraft:custom_data") if isinstance(comps.get("minecraft:custom_data"), dict) else {}
    mc_id = str(stack.get("id") or "").strip()
    sb_id = str(custom_data.get("id") or mc_id).strip()
    if not sb_id or mc_id == "minecraft:air":
        return None
    name = _extract_mc_text_component(comps.get("minecraft:custom_name")).strip()
    if not name:
        name = mc_id.removeprefix("minecraft:").replace("_", " ").title()
    raw_cnt = stack.get("count", 1)
    count = _clamp_nonneg_int(raw_cnt) if raw_cnt is not None else 1
    if count == 0 and raw_cnt is None:
        count = 1
    return {
        "name": name,
        "id": sb_id,
        "mc_id": mc_id,
        "count": count,
    }


def _read_skyocean_chests_with_errors(
    instance_dir: Path,
    uuid: str,
    profile_name: str,
) -> tuple[list[dict], list[str]]:
    chests_path = _resolve_skyocean_chests_path(instance_dir, uuid, profile_name)
    if chests_path is None:
        return [], []

    data, err = _read_json_readonly(chests_path)
    if err:
        return [], [f"skyocean/{err}"]
    if not isinstance(data, dict):
        return [], []

    raw_items = data.get("@skyocean:data")
    if not isinstance(raw_items, list):
        return [], []

    normalized: list[dict] = []
    for entry in raw_items:
        if not isinstance(entry, dict):
            continue
        item = _normalize_mc_item_stack(entry.get("item_stack"))
        if item is None:
            continue
        pos = entry.get("pos")
        normalized.append(
            {
                "name": item["name"],
                "id": item["id"],
                "count": item["count"],
                "pos": list(pos) if isinstance(pos, list) else pos,
            }
        )
    return normalized, []


def read_skyocean_chests(instance_dir: Path, uuid: str, profile_name: str) -> list[dict]:
    """Read SkyOcean chests.json and return normalized [{name, id, count, pos}]."""
    items, _ = _read_skyocean_chests_with_errors(instance_dir, uuid, profile_name)
    return items


def read_skyocean_galatea_items(instance_dir: Path | None, uuid: str, profile_name: str) -> dict:
    """Read SkyOcean config/skyocean/data/<uuid>/<profile>/galatea_items.json read-only."""
    if not instance_dir or not str(uuid or "").strip() or not str(profile_name or "").strip():
        return {}
    gal_path = _resolve_skyocean_profile_file(Path(instance_dir), uuid, profile_name, "galatea_items.json")
    if gal_path is None:
        return {}
    data, err = _read_json_readonly(gal_path)
    if err or not isinstance(data, dict):
        return {}
    raw = data.get("@skyocean:data")
    if not isinstance(raw, dict):
        return {}
    huntaxe = _normalize_mc_item_stack(raw.get("huntaxeItem"))
    toolkit_raw = raw.get("toolkitItems")
    toolkit: list[dict] = []
    if isinstance(toolkit_raw, list):
        for entry in toolkit_raw:
            stack = entry.get("item_stack") if isinstance(entry, dict) and "item_stack" in entry else entry
            item = _normalize_mc_item_stack(stack)
            if item is not None:
                toolkit.append(item)
    return {
        "huntaxeItem": huntaxe,
        "toolkitItems": toolkit,
    }


def _is_mod_installed(instance_dir: Path, keywords: tuple[str, ...]) -> bool | None:
    """Return True/False if mods/ exists and has an active matching .jar, or None if mods/ is absent."""
    mods_dir = Path(instance_dir) / "mods"
    if not mods_dir.is_dir():
        return None
    try:
        for p in mods_dir.iterdir():
            if p.is_file() and p.suffix.lower() == ".jar":
                low = p.name.lower()
                if any(k in low for k in keywords):
                    return True
    except OSError:
        return None
    return False


def read_marketguard_snapshot(instance_dir: Path, profile_id: str) -> dict:
    """Read MarketGuard config/scamscreener_marketguard/profit_tracker.json read-only."""
    out = {
        "bazaar_all_time_profit": 0.0,
        "ah_all_time_profit": 0.0,
        "pending_bazaar_orders": [],
        "pending_auction_listings": [],
        "errors": [],
    }
    if not str(profile_id or "").strip():
        return out
    if _is_mod_installed(instance_dir, ("marketguard", "scamscreener")) is False:
        return out
    mg_path = Path(instance_dir) / "config" / "scamscreener_marketguard" / "profit_tracker.json"
    data, err = _read_json_readonly(mg_path)
    if err:
        out["errors"].append(f"marketguard/{err}")
        return out
    if not isinstance(data, dict):
        return out
    profiles = data.get("profiles")
    prof = _lookup_uuid_key(profiles, profile_id)
    if not isinstance(prof, dict):
        return out

    out["bazaar_all_time_profit"] = float(prof.get("bazaarAllTimeProfit") or 0.0)
    out["ah_all_time_profit"] = float(prof.get("auctionHouseAllTimeProfit") or 0.0)
    raw_bz = prof.get("pendingBazaarOrders")
    if isinstance(raw_bz, list):
        out["pending_bazaar_orders"] = [
            {
                "kind": str(o.get("kind") or "").upper(),
                "itemId": str(o.get("itemId") or ""),
                "itemName": str(o.get("itemName") or o.get("itemId") or "Unknown"),
                "quantity": int(o.get("quantity") or 0),
                "quotedTotalCoins": float(o.get("quotedTotalCoins") or 0.0),
            }
            for o in raw_bz
            if isinstance(o, dict) and not o.get("filled")
        ]
    raw_ah = prof.get("pendingAuctionListings")
    if isinstance(raw_ah, list):
        out["pending_auction_listings"] = [dict(a) for a in raw_ah if isinstance(a, dict)]
    return out


def _normalize_id_list(raw: object) -> list[str]:
    if not isinstance(raw, list):
        return []
    return [str(x).strip() for x in raw if x is not None and str(x).strip()]


def read_skyblocker_accessories(instance_dir: Path | None, uuid: str, profile_id: str) -> dict:
    """Read Skyblocker config/skyblocker/collected_accessories.json read-only."""
    out: dict = {"accessories": [], "recombobulated": [], "errors": []}
    if not instance_dir or not str(uuid or "").strip() or not str(profile_id or "").strip():
        return out
    acc_path = Path(instance_dir) / "config" / "skyblocker" / "collected_accessories.json"
    data, err = _read_json_readonly(acc_path)
    if err:
        out["errors"].append(f"skyblocker/{err}")
        return out
    if not isinstance(data, dict):
        return out
    player_entry = _lookup_uuid_key(data, uuid)
    if not isinstance(player_entry, dict):
        return out
    prof_entry = _lookup_uuid_key(player_entry, profile_id)
    if isinstance(prof_entry, list):
        acc_raw = prof_entry[0] if len(prof_entry) >= 1 else None
        recomb_raw = prof_entry[1] if len(prof_entry) >= 2 else None
    elif isinstance(prof_entry, dict):
        acc_raw = prof_entry.get("accessories")
        recomb_raw = (
            prof_entry.get("recombobulatedAccessories")
            if prof_entry.get("recombobulatedAccessories") is not None
            else prof_entry.get("recombobulated")
        )
    else:
        return out
    out["accessories"] = _normalize_id_list(acc_raw)
    out["recombobulated"] = _normalize_id_list(recomb_raw)
    return out


def read_skyblockapi_slayer(instance_dir: Path | None, uuid: str, profile_name: str) -> dict:
    """Read SkyBlockAPI config/skyblockapi/slayer.json into {slayer_key: {xp, meter_xp}}."""
    if not instance_dir or not str(uuid or "").strip() or not str(profile_name or "").strip():
        return {}
    sbapi_dir = Path(instance_dir) / "config" / "skyblockapi"
    prof = _read_skyblockapi_file(sbapi_dir, "slayer.json", uuid, profile_name, [])
    slayers = prof.get("slayers") if isinstance(prof, dict) else None
    if not isinstance(slayers, dict):
        return {}
    out: dict[str, dict] = {}
    for slayer_key, entry in slayers.items():
        key = str(slayer_key).strip()
        if not key or not isinstance(entry, dict):
            continue
        meter_raw = entry.get("meterXp") if "meterXp" in entry else entry.get("meter_xp")
        out[key] = {
            "xp": _clamp_nonneg_int(entry.get("xp")),
            "meter_xp": _clamp_nonneg_int(meter_raw),
        }
    return out


def read_skyblocker_dungeon_splits(
    instance_dir: Path | None, uuid: str, profile_id: str
) -> dict:
    """Read Skyblocker config/skyblocker/dungeon_split_bests.json into {floor: {split_key: ms}}."""
    if not instance_dir or not str(uuid or "").strip() or not str(profile_id or "").strip():
        return {}
    splits_path = Path(instance_dir) / "config" / "skyblocker" / "dungeon_split_bests.json"
    data, err = _read_json_readonly(splits_path)
    if err or not isinstance(data, dict):
        return {}
    player_entry = _lookup_uuid_key(data, uuid)
    if not isinstance(player_entry, dict):
        return {}
    prof_entry = _lookup_uuid_key(player_entry, profile_id)
    if not isinstance(prof_entry, dict):
        return {}
    out: dict[str, dict[str, int]] = {}
    for floor, splits in prof_entry.items():
        floor_key = str(floor).strip()
        if not floor_key or not isinstance(splits, dict):
            continue
        out[floor_key] = {
            str(sk): int(ms)
            for sk, ms in splits.items()
            if str(sk).strip() and isinstance(ms, (int, float)) and not isinstance(ms, bool)
        }
    return out


def _read_skyhanni_player_profile(
    instance_dir: Path | None, uuid: str, profile_name: str
) -> tuple[dict | None, dict | None]:
    if not instance_dir:
        return None, None
    cfg_path = Path(instance_dir) / "config" / "skyhanni" / "config.json"
    data, err = _read_json_readonly(cfg_path)
    if err or not isinstance(data, dict):
        return None, None
    storage = data.get("storage") if isinstance(data.get("storage"), dict) else {}
    players = storage.get("players") if isinstance(storage.get("players"), dict) else {}
    player_obj = _lookup_uuid_key(players, uuid) if str(uuid or "").strip() else None
    prof = (
        _lookup_profile_key(player_obj.get("profiles", {}), profile_name)
        if isinstance(player_obj, dict) and str(profile_name or "").strip()
        else None
    )
    return data, prof if isinstance(prof, dict) else None


def read_skyhanni_fairy_souls(
    instance_dir: Path | None, uuid: str, profile_name: str
) -> dict:
    """Read SkyHanni config/skyhanni/config.json fairySouls + misc.fastFairySouls read-only."""
    data, prof = _read_skyhanni_player_profile(instance_dir, uuid, profile_name)
    if data is None:
        return {}
    misc = data.get("misc") if isinstance(data.get("misc"), dict) else {}
    if prof is None and "fastFairySouls" not in misc:
        return {}
    fs = prof.get("fairySouls") if isinstance(prof, dict) and isinstance(prof.get("fairySouls"), dict) else {}
    total_raw = fs.get("totalFound") if isinstance(fs.get("totalFound"), dict) else {}
    total_found = {
        str(k).strip(): _clamp_nonneg_int(v)
        for k, v in total_raw.items()
        if str(k).strip()
    }
    found_raw = fs.get("found") if isinstance(fs.get("found"), dict) else {}
    found_coords_count = {
        str(k).strip(): len(v)
        for k, v in found_raw.items()
        if str(k).strip() and isinstance(v, list)
    }
    return {
        "fast_fairy_souls_enabled": bool(misc.get("fastFairySouls", False)),
        "total_found": total_found,
        "found_coords_count": found_coords_count,
    }


def read_skyhanni_slayer_data(
    instance_dir: Path | None, uuid: str, profile_name: str
) -> dict:
    """Read SkyHanni config/skyhanni/config.json slayerRngMeter + slayerProfitData read-only."""
    if not str(uuid or "").strip() or not str(profile_name or "").strip():
        return {}
    _, prof = _read_skyhanni_player_profile(instance_dir, uuid, profile_name)
    if prof is None:
        return {}
    if "slayerRngMeter" not in prof and "slayerProfitData" not in prof:
        return {}

    rng_meter: dict[str, dict] = {}
    rng_raw = prof.get("slayerRngMeter")
    if isinstance(rng_raw, dict):
        for boss_name, entry in rng_raw.items():
            key = str(boss_name).strip()
            if not key or not isinstance(entry, dict):
                continue
            cur = entry.get("currentMeter")
            if isinstance(cur, (int, float)) and not isinstance(cur, bool) and cur < 0:
                continue
            rng_meter[key] = dict(entry)

    profit_summary: dict[str, dict] = {}
    profit_raw = prof.get("slayerProfitData")
    if isinstance(profit_raw, dict):
        for boss_tier, entry in profit_raw.items():
            key = str(boss_tier).strip()
            if not key or not isinstance(entry, dict):
                continue
            completed = entry.get("slayerCompletedCount", entry.get("completedCount", 0))
            spawn_cost = entry.get("slayerSpawnCost", entry.get("spawnCost", 0.0))
            try:
                spawn_val = float(spawn_cost or 0.0)
            except (TypeError, ValueError):
                spawn_val = 0.0
            profit_summary[key] = {
                "completed_count": _clamp_nonneg_int(completed),
                "spawn_cost": spawn_val,
            }

    return {
        "rng_meter": rng_meter,
        "profit_summary": profit_summary,
    }


def read_skyblockapi_plots(
    instance_dir: Path | None, uuid: str = "", profile_name: str = ""
) -> dict[int, dict]:
    """Read SkyBlockAPI config/skyblockapi/plots.json strictly keyed by entry['id'] (0..24)."""
    if not instance_dir or not str(uuid or "").strip() or not str(profile_name or "").strip():
        return {}
    sbapi_dir = Path(instance_dir) / "config" / "skyblockapi"
    data, err = _read_json_readonly(sbapi_dir / "plots.json")
    if err or not isinstance(data, dict):
        return {}
    root_data = data.get("@skyblockapi:data")
    user_obj = _lookup_uuid_key(root_data, uuid)
    prof_list = _lookup_profile_key(user_obj, profile_name)
    if not isinstance(prof_list, list):
        return {}

    out: dict[int, dict] = {}
    for entry in prof_list:
        if not isinstance(entry, dict):
            continue
        raw_id = entry.get("id")
        if isinstance(raw_id, bool) or raw_id is None:
            continue
        try:
            id_num = float(raw_id)
        except (TypeError, ValueError):
            continue
        if not math.isfinite(id_num) or id_num != int(id_num):
            continue
        pid = int(id_num)
        if not (0 <= pid <= 24):
            continue

        pest_raw = entry.get("pest")
        if isinstance(pest_raw, dict):
            pest_count = _clamp_nonneg_int(pest_raw.get("pest"))
            pest_inaccurate = pest_raw.get("inaccurate") is True
        else:
            pest_count = _clamp_nonneg_int(pest_raw)
            pest_inaccurate = False

        raw_icon = entry.get("deskIcon") if "deskIcon" in entry else entry.get("desk_icon")
        desk_icon = str(raw_icon).strip() if isinstance(raw_icon, str) else ""
        raw_name = entry.get("name")
        name = strip_mc(raw_name).strip() if isinstance(raw_name, str) else ""
        is_greenhouse = entry.get("isGreenhouse") is True or entry.get("is_greenhouse") is True
        locked = entry.get("locked") is True

        out[pid] = {
            "id": pid,
            "name": name,
            "pest": pest_count,
            "pest_inaccurate": pest_inaccurate,
            "desk_icon": desk_icon,
            "is_greenhouse": is_greenhouse,
            "locked": locked,
        }
    return out


def read_skyblocker_garden_plots(
    instance_dir: Path | None, profile_id: str = ""
) -> list[dict | None]:
    """Read Skyblocker config/skyblocker/garden_plots/<profile_id>.json (25-element row-major)."""
    raw_pid = str(profile_id or "").strip()
    if not instance_dir or not raw_pid:
        return []
    if ".." in raw_pid or "/" in raw_pid or "\\" in raw_pid or "\x00" in raw_pid:
        return []
    plots_dir = Path(instance_dir) / "config" / "skyblocker" / "garden_plots"
    if not plots_dir.is_dir():
        return []
    try:
        plots_root = plots_dir.resolve()
    except OSError:
        return []

    dashed, dashless = _uuid_variants(raw_pid)
    target_path: Path | None = None
    for cand in (f"{dashed}.json", f"{dashless}.json"):
        cand_path = plots_dir / cand
        try:
            resolved = cand_path.resolve()
        except OSError:
            continue
        if resolved.is_relative_to(plots_root) and resolved.is_file():
            target_path = resolved
            break
    if target_path is None:
        try:
            for p in plots_dir.iterdir():
                if p.is_file() and p.suffix.lower() == ".json" and p.stem.lower().replace("-", "") == dashless:
                    resolved = p.resolve()
                    if resolved.is_relative_to(plots_root):
                        target_path = resolved
                        break
        except OSError:
            return []
    if target_path is None:
        return []

    data, err = _read_json_readonly(target_path)
    if err or not isinstance(data, list) or len(data) != 25:
        return []

    out: list[dict | None] = []
    for entry in data:
        if not isinstance(entry, dict):
            out.append(None)
            continue
        icon = str(entry.get("icon") or "").strip() if isinstance(entry.get("icon"), str) else ""
        name = strip_mc(entry.get("name")).strip() if isinstance(entry.get("name"), str) else ""
        out.append({"icon": icon, "name": name})
    return out


def read_skyblocker_greenhouse_presets(mc_dir: Path | str | None) -> dict[str, str]:
    """Read Skyblocker config/skyblocker/greenhouse_presets.json strictly read-only."""
    if not mc_dir:
        return {}
    path = Path(mc_dir) / "config" / "skyblocker" / "greenhouse_presets.json"
    data, err = _read_json_readonly(path)
    if err or not isinstance(data, dict):
        return {}
    return {
        k: v
        for k, v in data.items()
        if isinstance(k, str) and isinstance(v, str)
    }


def read_all_local_snapshots(
    instance_dir: Path,
    uuid: str,
    profile_name: str,
    conn: sqlite3.Connection | None = None,
    *,
    profile_id: str = "",
    now_ms: int | None = None,
) -> dict:
    """Merge SkyHanni, SkyBlockAPI, Skyblocker, SkyOcean chests, MarketGuard, and ledger kings_met."""
    sh = read_skyhanni_snapshot(instance_dir, uuid, profile_name, now_ms=now_ms)
    sbapi = read_skyblockapi_snapshot(instance_dir, uuid, profile_name, now_ms=now_ms)
    chests, chest_errors = _read_skyocean_chests_with_errors(instance_dir, uuid, profile_name)
    mg = read_marketguard_snapshot(instance_dir, profile_id)
    slayer_api = read_skyblockapi_slayer(instance_dir, uuid, profile_name)
    dungeon_splits = read_skyblocker_dungeon_splits(instance_dir, uuid, profile_id)
    fairy_souls = read_skyhanni_fairy_souls(instance_dir, uuid, profile_name)
    slayer_skyhanni = read_skyhanni_slayer_data(instance_dir, uuid, profile_name)

    ledger_kings = sb_ledger.get_kings_met(conn, profile_name) if conn is not None else 0
    kings_met = max(len(sh.get("kings_talked_to", [])), ledger_kings)

    croesus_unopened = sh["croesus_unopened"]
    if conn is not None and croesus_unopened:
        open_ts_ms, d_cov = sb_ledger.get_dungeon_chest_opens(conn, profile_name)
        kuudra_open_ts_ms, k_cov = sb_ledger.get_kuudra_chest_open_details(conn, profile_name)
        coverage_start_ms = d_cov if d_cov is not None else k_cov
        if open_ts_ms or kuudra_open_ts_ms:
            croesus_unopened = reconcile_croesus_unopened(
                sh.get("croesus_runs") or [],
                open_ts_ms,
                kuudra_open_ts_ms=kuudra_open_ts_ms,
                log_coverage_start_ms=coverage_start_ms,
            )

    errors = [*sh.get("errors", []), *sbapi.get("errors", []), *chest_errors, *mg.get("errors", [])]

    return {
        "placed_minions": sh["placed_minions"],
        "kings_talked_to": sh["kings_talked_to"],
        "kings_met": kings_met,
        "bazaar_orders": sh["bazaar_orders"],
        "chocolate_factory": sh["chocolate_factory"],
        "powder_tracker": sh["powder_tracker"],
        "experimentation": sh["experimentation"],
        "stats": sh["stats"],
        "croesus_unopened": croesus_unopened,
        "effects": sbapi["effects"],
        "personal_compactor": sbapi["personal_compactor"],
        "crystals": sbapi["crystals"],
        "community_center": sbapi["community_center"],
        "local_currency": sbapi["local_currency"],
        "local_forge": sbapi["local_forge"],
        "local_election": sbapi["local_election"],
        "marketguard": {
            "bazaar_all_time_profit": mg["bazaar_all_time_profit"],
            "ah_all_time_profit": mg["ah_all_time_profit"],
            "pending_bazaar_orders": mg["pending_bazaar_orders"],
            "pending_auction_listings": mg["pending_auction_listings"],
        },
        "island_chests_count": len(chests),
        "island_chests_total_items": sum(int(c.get("count", 1)) for c in chests),
        "slayer_api": slayer_api,
        "dungeon_splits": dungeon_splits,
        "fairy_souls": fairy_souls,
        "slayer_skyhanni": slayer_skyhanni,
        "errors": errors,
    }
