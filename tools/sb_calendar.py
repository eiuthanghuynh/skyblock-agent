#!/usr/bin/env python3
"""Live Hypixel SkyBlock epoch calendar, recurring/yearly events, and Mayor/Minister modifiers."""

from __future__ import annotations

import datetime
import re

SB_EPOCH_SEC = 1_559_829_300
SB_DAY_SEC = 1_200
SB_MONTH_DAYS = 31
SB_MONTH_SEC = 37_200
SB_YEAR_MONTHS = 12
SB_YEAR_SEC = 446_400

SB_MONTHS: tuple[str, ...] = (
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
)

YEARLY_EVENTS: tuple[tuple[str, int, int, int, int], ...] = (
    ("Hoppity's Hunt", 1, 1, 3, 31),
    ("Election Over", 3, 27, 3, 27),
    ("Traveling Zoo (Summer)", 4, 1, 4, 3),
    ("Election Booth Opens", 6, 27, 6, 27),
    ("Harvest Feast", 7, 1, 9, 31),
    ("Spooky Festival", 8, 29, 8, 31),
    ("Traveling Zoo (Winter)", 10, 1, 10, 3),
    ("Jerry's Workshop Open", 12, 1, 12, 31),
    ("Season of Jerry", 12, 24, 12, 26),
    ("New Year Celebration", 12, 29, 12, 31),
)

_CULT_DAYS: tuple[int, ...] = (7, 14, 21, 28)

_MAYOR_PERK_RULES: tuple[tuple[str, str, re.Pattern[str], bool], ...] = (
    ("Cole", "Mining Fiesta", re.compile(r"\bmining\s+fiesta\b", re.I), True),
    ("Marina", "Fishing Festival", re.compile(r"\bfishing\s+festival\b", re.I), True),
    ("Diana", "Mythological Ritual", re.compile(r"\bmythological\s+ritual\b", re.I), True),
    (
        "Foxy",
        "Extra Event / Carnival",
        re.compile(r"\b(extra\s+event|carnival|time\s+for\s+giving)\b", re.I),
        True,
    ),
    ("Jerry", "Perkpocalypse", re.compile(r"\bperkpocalypse\b", re.I), True),
    (
        "Derpy",
        "Derpy",
        re.compile(r"\b(double\s+mobs|moar\s+skillz|turbo\s+minions|quad\s+taxes)\b", re.I),
        True,
    ),
    ("Scorpius", "Darker Auctions", re.compile(r"\b(darker\s+auctions?|bribe)\b", re.I), True),
    (
        "Finnegan",
        "Finnegan",
        re.compile(r"\b(pelt-?pocalypse|goated|blooming\s+business|pest\s+eradicator)\b", re.I),
        False,
    ),
    (
        "Aatrox",
        "Aatrox",
        re.compile(r"\b(slayer\s+xp|slashed\s+pricing|pathfinder)\b", re.I),
        False,
    ),
    ("Paul", "Paul", re.compile(r"\b(ezpz|marauder|benediction)\b", re.I), False),
)

_TRACKED_OFFICIAL_NAMES = frozenset(
    {"derpy", "scorpius", "finnegan", "aatrox", "paul", "jerry", "foxy"}
)
_SPECIAL_OFFICIAL_NAMES = frozenset({"derpy", "scorpius", "jerry"})


def _normalize_utc(now_utc: datetime.datetime | None) -> datetime.datetime:
    if now_utc is None:
        return datetime.datetime.now(datetime.timezone.utc)
    if now_utc.tzinfo is None:
        return now_utc.replace(tzinfo=datetime.timezone.utc)
    return now_utc.astimezone(datetime.timezone.utc)


def _strip_mc_colors(text: str) -> str:
    return re.sub(r"§[0-9a-fk-orA-FK-ORzZ]", "", text or "")


def _fmt_countdown(sec: float) -> str:
    total = max(0, int(round(sec)))
    if total < 60:
        return f"{total}s"
    if total < 3600:
        m, s = divmod(total, 60)
        return f"{m}m {s}s" if s else f"{m}m"
    if total < 86400:
        h, rem = divmod(total, 3600)
        m = rem // 60
        return f"{h}h {m}m" if m else f"{h}h"
    d, rem = divmod(total, 86400)
    h = rem // 3600
    return f"{d}d {h}h" if h else f"{d}d"


def _sb_date_to_ts(year: int, month: int, day: int) -> int:
    return (
        SB_EPOCH_SEC
        + int(year) * SB_YEAR_SEC
        + (int(month) - 1) * SB_MONTH_SEC
        + (int(day) - 1) * SB_DAY_SEC
    )


def skyblock_time_from_utc(now_utc: datetime.datetime | None = None) -> dict:
    """Convert a UTC datetime into SkyBlock Year, Month (1..12), Day (1..31), Hour, and Minute."""
    now = _normalize_utc(now_utc)
    ts = now.timestamp()
    year = int((ts - SB_EPOCH_SEC) // SB_YEAR_SEC)
    year_start_ts = SB_EPOCH_SEC + year * SB_YEAR_SEC
    next_year_ts = year_start_ts + SB_YEAR_SEC

    in_year = ts - year_start_ts
    month_idx0 = min(SB_YEAR_MONTHS - 1, max(0, int(in_year // SB_MONTH_SEC)))
    month_index = month_idx0 + 1
    month_name = SB_MONTHS[month_idx0]

    in_month = in_year - month_idx0 * SB_MONTH_SEC
    day_idx0 = min(SB_MONTH_DAYS - 1, max(0, int(in_month // SB_DAY_SEC)))
    day = day_idx0 + 1

    in_day = max(0.0, in_month - day_idx0 * SB_DAY_SEC)
    sb_total_minutes = min(1439, max(0, int((in_day / SB_DAY_SEC) * 1440)))
    hour = sb_total_minutes // 60
    minute = sb_total_minutes % 60

    return {
        "year": year,
        "month_index": month_index,
        "month_name": month_name,
        "day": day,
        "hour": hour,
        "minute": minute,
        "year_start_ts": year_start_ts,
        "next_year_ts": next_year_ts,
    }


def _make_event(
    *,
    name: str,
    category: str,
    start_ts: float,
    end_ts: float,
    now_ts: float,
    sb_window: str,
) -> dict:
    active = start_ts <= now_ts < end_ts
    return {
        "name": name,
        "category": category,
        "start_ts": int(start_ts) if float(start_ts).is_integer() else start_ts,
        "end_ts": int(end_ts) if float(end_ts).is_integer() else end_ts,
        "duration_sec": int(round(end_ts - start_ts)),
        "active": active,
        "starts_in_sec": 0.0 if active else max(0.0, start_ts - now_ts),
        "ends_in_sec": max(0.0, end_ts - now_ts) if active else None,
        "sb_window": sb_window,
    }


def _id_to_display_name(raw_id: object) -> str:
    text = str(raw_id or "").strip()
    if not text:
        return ""
    return text.replace("_", " ").title()


def _extract_perks(official: dict) -> list[tuple[str, str]]:
    perks: list[tuple[str, str]] = []
    raw_perks = official.get("perks")
    if isinstance(raw_perks, list):
        for item in raw_perks:
            if isinstance(item, str):
                name = _strip_mc_colors(item).strip()
                if name:
                    perks.append((name, ""))
            elif isinstance(item, dict):
                name = _strip_mc_colors(str(item.get("name") or "")).strip()
                desc = _strip_mc_colors(str(item.get("description") or "")).strip()
                if name:
                    perks.append((name, desc))
    raw_single = official.get("perk")
    if isinstance(raw_single, dict):
        name = _strip_mc_colors(str(raw_single.get("name") or "")).strip()
        desc = _strip_mc_colors(str(raw_single.get("description") or "")).strip()
        if name:
            perks.append((name, desc))
    elif isinstance(raw_single, str) and raw_single.strip():
        perks.append((_strip_mc_colors(raw_single).strip(), ""))
    return perks


def _extract_officials(election: dict | None) -> list[tuple[str, str, list[tuple[str, str]]]]:
    if not isinstance(election, dict):
        return []
    data = election.get("@skyblockapi:data")
    root = data if isinstance(data, dict) else election

    officials: list[tuple[str, str, list[tuple[str, str]]]] = []
    mayor = root.get("mayor")
    if isinstance(mayor, dict):
        m_name = str(mayor.get("name") or "").strip() or _id_to_display_name(
            mayor.get("id") or mayor.get("key")
        )
        m_perks = _extract_perks(mayor)
        if m_name:
            officials.append(("Mayor", m_name, m_perks))

    minister = root.get("minister")
    if not isinstance(minister, dict) and isinstance(mayor, dict):
        minister = mayor.get("minister")
    if isinstance(minister, dict):
        min_name = str(minister.get("name") or "").strip() or _id_to_display_name(
            minister.get("id") or minister.get("key")
        )
        min_perks = _extract_perks(minister)
        if min_name:
            officials.append(("Minister", min_name, min_perks))

    return officials


def _detect_mayor_events(election: dict | None) -> list[dict]:
    events: list[dict] = []
    seen: set[tuple[str, str, str]] = set()
    for role, official_name, perks in _extract_officials(election):
        official_low = official_name.lower()
        for perk_name, perk_desc in perks:
            combined = f"{perk_name} {perk_desc}".strip()
            matched_kind: str | None = None
            is_special = False
            for _cand_name, event_kind, pat, special_flag in _MAYOR_PERK_RULES:
                if pat.search(combined):
                    matched_kind = event_kind
                    is_special = special_flag
                    break
            if matched_kind is None and official_low in _TRACKED_OFFICIAL_NAMES:
                matched_kind = official_name
                is_special = official_low in _SPECIAL_OFFICIAL_NAMES
            if matched_kind is None:
                continue
            key = (role, official_name, perk_name)
            if key in seen:
                continue
            seen.add(key)
            events.append(
                {
                    "role": role,
                    "official_name": official_name,
                    "perk": perk_name,
                    "description": perk_desc,
                    "event_kind": matched_kind,
                    "special_event": is_special,
                    "label": f"Active under {role} {official_name}: {perk_name}",
                    "timed": False,
                }
            )
    return events


def _collect_hourly_utc_events(
    *,
    name: str,
    offset_sec: int,
    duration_sec: int,
    sb_window: str,
    now_ts: float,
    window_end_ts: float,
) -> tuple[list[dict], dict | None]:
    active_list: list[dict] = []
    next_upcoming: dict | None = None
    hour_floor = int(now_ts // 3600) * 3600
    for h_off in (0, 3600):
        start_ts = hour_floor + h_off + offset_sec
        end_ts = start_ts + duration_sec
        ev = _make_event(
            name=name,
            category="recurring",
            start_ts=start_ts,
            end_ts=end_ts,
            now_ts=now_ts,
            sb_window=sb_window,
        )
        if ev["active"]:
            active_list.append(ev)
        elif start_ts > now_ts and start_ts <= window_end_ts:
            if next_upcoming is None or start_ts < next_upcoming["start_ts"]:
                next_upcoming = ev
    return active_list, next_upcoming


def compute_calendar_events(
    now_utc: datetime.datetime | None = None,
    *,
    election: dict | None = None,
    window_hours: float = 24.0,
    include_all_yearly: bool = False,
) -> dict:
    """Compute active/upcoming SkyBlock calendar events and Mayor/Minister modifiers."""
    now = _normalize_utc(now_utc)
    now_ts = now.timestamp()
    sb_time = skyblock_time_from_utc(now)
    window_sec = max(0.0, float(window_hours)) * 3600.0
    window_end_ts = now_ts + window_sec

    active_events: list[dict] = []
    upcoming_by_name: dict[str, dict] = {}

    def _consider_upcoming(ev: dict | None) -> None:
        if ev is None or ev["active"]:
            return
        name = ev["name"]
        prev = upcoming_by_name.get(name)
        if prev is None or ev["start_ts"] < prev["start_ts"]:
            upcoming_by_name[name] = ev

    # 1. Hourly UTC events: Dark Auction (:55..:00), Jacob's Farming Contest (:15..:35)
    for ev_name, off_sec, dur_sec, lbl in (
        ("Dark Auction", 55 * 60, 5 * 60, "Every hour :55-:00"),
        ("Jacob's Farming Contest", 15 * 60, 20 * 60, "Every hour :15-:35"),
    ):
        act, up = _collect_hourly_utc_events(
            name=ev_name,
            offset_sec=off_sec,
            duration_sec=dur_sec,
            sb_window=lbl,
            now_ts=now_ts,
            window_end_ts=window_end_ts,
        )
        active_events.extend(act)
        _consider_upcoming(up)

    # 2. Cult of the Fallen Star: days 7, 14, 21, 28 of every SB month (1 SB day = 20m)
    cur_abs_month = int((now_ts - SB_EPOCH_SEC) // SB_MONTH_SEC)
    end_abs_month = int((window_end_ts - SB_EPOCH_SEC) // SB_MONTH_SEC) + 1
    for abs_m in range(cur_abs_month, max(cur_abs_month + 1, end_abs_month) + 1):
        month_start_ts = SB_EPOCH_SEC + abs_m * SB_MONTH_SEC
        m_num = (abs_m % SB_YEAR_MONTHS) + 1
        for d in _CULT_DAYS:
            start_ts = month_start_ts + (d - 1) * SB_DAY_SEC
            end_ts = start_ts + SB_DAY_SEC
            ev = _make_event(
                name="Cult of the Fallen Star",
                category="recurring",
                start_ts=start_ts,
                end_ts=end_ts,
                now_ts=now_ts,
                sb_window=f"M{m_num} D{d}",
            )
            if ev["active"]:
                active_events.append(ev)
            elif start_ts > now_ts and start_ts <= window_end_ts:
                _consider_upcoming(ev)

    # 3. Yearly SkyBlock events: evaluate current year & next year (or further if large window)
    cur_year = sb_time["year"]
    max_year = max(cur_year + 1, int((window_end_ts - SB_EPOCH_SEC) // SB_YEAR_SEC))
    for y in range(cur_year, max_year + 1):
        for ev_name, sm, sd, em, ed in YEARLY_EVENTS:
            start_ts = _sb_date_to_ts(y, sm, sd)
            end_ts = _sb_date_to_ts(y, em, ed) + SB_DAY_SEC
            sb_win = f"M{sm} D{sd}" if (sm, sd) == (em, ed) else f"M{sm} D{sd} - M{em} D{ed}"
            ev = _make_event(
                name=ev_name,
                category="yearly",
                start_ts=start_ts,
                end_ts=end_ts,
                now_ts=now_ts,
                sb_window=sb_win,
            )
            if ev["active"]:
                active_events.append(ev)
            elif start_ts > now_ts and (include_all_yearly or start_ts <= window_end_ts):
                _consider_upcoming(ev)

    active_events.sort(key=lambda e: (e["ends_in_sec"] or 0.0, e["name"]))
    upcoming_events = sorted(
        upcoming_by_name.values(), key=lambda e: (e["starts_in_sec"], e["name"])
    )
    mayor_events = _detect_mayor_events(election)

    return {
        "now_ts": now_ts,
        "now_iso": now.isoformat(),
        "skyblock_time": sb_time,
        "window_hours": float(window_hours),
        "active_events": active_events,
        "upcoming_events": upcoming_events,
        "mayor_events": mayor_events,
    }


def format_calendar(res: dict) -> str:
    """Format a compute_calendar_events() result into a crisp, scannable CLI table."""
    sb = res["skyblock_time"]
    next_year_in = _fmt_countdown(sb["next_year_ts"] - res["now_ts"])
    lines: list[str] = [
        (
            f"SkyBlock Date: Year {sb['year']}, {sb['month_name']} {sb['day']} "
            f"({sb['hour']:02d}:{sb['minute']:02d}) | Next Year in {next_year_in}"
        ),
        f"Window: next {res['window_hours']:g}h",
        "",
        "Active Events:",
    ]

    active = res.get("active_events") or []
    if active:
        for ev in active:
            lines.append(
                f"  - {ev['name']} (ends in {_fmt_countdown(ev['ends_in_sec'])}, {ev['sb_window']})"
            )
    else:
        lines.append("  (none)")

    lines.append("")
    lines.append("Active Mayor/Minister Events:")
    mayor_events = res.get("mayor_events") or []
    if mayor_events:
        for me in mayor_events:
            lines.append(f"  - {me['label']}")
    else:
        lines.append("  (none)")

    lines.append("")
    lines.append("Upcoming Events:")
    upcoming = res.get("upcoming_events") or []
    if upcoming:
        lines.append(f"  {'Event':<26} {'Starts In':<12} {'Duration':<10} SB Window")
        for ev in upcoming:
            starts_str = _fmt_countdown(ev["starts_in_sec"])
            dur_str = _fmt_countdown(ev["duration_sec"])
            lines.append(
                f"  {ev['name']:<26} {starts_str:<12} {dur_str:<10} {ev['sb_window']}"
            )
    else:
        lines.append("  (none within window)")

    return "\n".join(lines)


def format_briefing_calendar_line(res: dict, *, horizon_hours: float = 2.0) -> str:
    """Format 1 compact Calendar summary line for `sb_inspect.py briefing`."""
    sb = res["skyblock_time"]
    parts: list[str] = [f"Y{sb['year']} {sb['month_name']} {sb['day']}"]

    active = res.get("active_events") or []
    active_names = {ev["name"] for ev in active}
    if active:
        act_str = ", ".join(
            f"{ev['name']} ({_fmt_countdown(ev['ends_in_sec'])} left)" for ev in active[:3]
        )
        if len(active) > 3:
            act_str += f" (+{len(active) - 3})"
        parts.append(f"Active: {act_str}")

    horizon_sec = max(0.0, float(horizon_hours)) * 3600.0
    soon = [
        ev
        for ev in (res.get("upcoming_events") or [])
        if ev["starts_in_sec"] <= horizon_sec and ev["name"] not in active_names
    ]
    if soon:
        soon_str = ", ".join(
            f"{ev['name']} in {_fmt_countdown(ev['starts_in_sec'])}" for ev in soon[:3]
        )
        if len(soon) > 3:
            soon_str += f" (+{len(soon) - 3})"
        parts.append(f"Soon (<{horizon_hours:g}h): {soon_str}")
    elif not active:
        parts.append(f"Soon (<{horizon_hours:g}h): none")

    special_mayor = [
        me for me in (res.get("mayor_events") or []) if me.get("special_event")
    ]
    if special_mayor:
        parts.append(special_mayor[0]["label"])

    return "Calendar: " + " | ".join(parts)
