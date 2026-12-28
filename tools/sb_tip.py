#!/usr/bin/env python3
"""Off-topic smart tip engine combining 2026 curated tips and live profile blind-spots."""

import argparse
import datetime
import json
import random
import sqlite3
import sys
from pathlib import Path

if sys.stdout is not None and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

TOOLS_DIR = Path(__file__).resolve().parent
ROOT = TOOLS_DIR.parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import mc_local  # noqa: E402
from sb_constants import (  # noqa: E402
    CROESUS_WINDOW_HOURS,
    DEFAULT_ATTRIBUTE_LEVELLING,
    FORGE_SLOTS_BY_HOTM,
    HUNTING_REQ_BY_RARITY,
)
import sb_ledger  # noqa: E402
import sb_prices  # noqa: E402

CATALOG_PATH = TOOLS_DIR / "tips_catalog.json"
CONFIG_PATH = ROOT / "profile" / "config.json"
DETAIL_PATH = TOOLS_DIR / ".cache" / "profile_detail.json"
DB_PATH = sb_ledger.DEFAULT_DB_PATH

DEFAULT_COOLDOWN_DAYS = 21
TIP_STALE_DAYS: int = 60


def _read_json_safe(path: Path):
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except (OSError, json.JSONDecodeError, ValueError):
        return None


def _normalize_utc(now_utc: datetime.datetime | None = None) -> datetime.datetime:
    if now_utc is None:
        return datetime.datetime.now(datetime.timezone.utc)
    if now_utc.tzinfo is None:
        return now_utc.replace(tzinfo=datetime.timezone.utc)
    return now_utc.astimezone(datetime.timezone.utc)


def _parse_utc_iso(ts: str) -> datetime.datetime | None:
    if not ts:
        return None
    raw = str(ts).strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        dt = datetime.datetime.fromisoformat(raw)
    except ValueError:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=datetime.timezone.utc)
    return dt.astimezone(datetime.timezone.utc)


def _fmt_duration(seconds: float) -> str:
    secs = max(0, int(seconds))
    if secs >= 86400:
        return f"{secs // 86400}d {(secs % 86400) // 3600}h"
    if secs >= 3600:
        return f"{secs // 3600}h {(secs % 3600) // 60}m"
    if secs >= 60:
        return f"{secs // 60}m"
    return f"{secs}s"


def load_tips_catalog(catalog_path: Path = CATALOG_PATH) -> list[dict]:
    """Load curated 2026 tips catalog from JSON, returning [] if absent/invalid."""
    data = _read_json_safe(Path(catalog_path))
    if not isinstance(data, list):
        return []
    return [dict(item) for item in data if isinstance(item, dict) and item.get("id")]


def tip_age_days(tip: dict, now_utc: datetime.datetime | None = None) -> int | None:
    """Return tip age in whole UTC days since `verified`, or None if missing/malformed."""
    if not isinstance(tip, dict):
        return None
    raw_verified = tip.get("verified")
    if not isinstance(raw_verified, str):
        return None
    verified_dt = _parse_utc_iso(raw_verified)
    if verified_dt is None:
        return None
    now = _normalize_utc(now_utc)
    return max(0, (now - verified_dt).days)


def is_tip_stale(
    tip: dict,
    now_utc: datetime.datetime | None = None,
    max_age_days: int = TIP_STALE_DAYS,
) -> bool:
    """Return True if a curated tip is older than max_age_days or lacks a valid verified date."""
    if not isinstance(tip, dict):
        return True
    if bool(tip.get("dynamic")) or tip.get("source") in {"dynamic", "local_telemetry"}:
        return False
    age = tip_age_days(tip, now_utc=now_utc)
    if age is None:
        return True
    return age > int(max_age_days)


def _annotate_tip_freshness(tip: dict, now_utc: datetime.datetime) -> dict:
    out = dict(tip)
    out["stale"] = is_tip_stale(out, now_utc=now_utc)
    raw_verified = out.get("verified")
    out["verified"] = str(raw_verified).strip() if isinstance(raw_verified, str) and raw_verified.strip() else None
    return out


def _attribute_meta_map(shards_catalog: dict | None) -> tuple[dict[str, dict], dict[str, list[int]], set[str]]:
    cat = shards_catalog if isinstance(shards_catalog, dict) else {}
    raw_levelling = cat.get("attribute_levelling")
    levelling = raw_levelling if isinstance(raw_levelling, dict) and raw_levelling else DEFAULT_ATTRIBUTE_LEVELLING
    unconsumable = {str(x).strip().upper() for x in (cat.get("unconsumable_attributes") or []) if x}
    by_id: dict[str, dict] = {}
    for entry in cat.get("attributes") or []:
        if not isinstance(entry, dict):
            continue
        sid = str(entry.get("shardId") or "").strip().lower()
        if sid:
            by_id[sid] = entry
    return by_id, levelling, unconsumable


def _resolve_attribute_level(
    shard_id: str,
    attributes: dict,
    shards_catalog: dict | None,
) -> int | None:
    entry = attributes.get(shard_id)
    if not isinstance(entry, dict):
        return None
    if "syphoned" not in entry and "level" in entry:
        try:
            return max(0, int(entry["level"]))
        except (TypeError, ValueError):
            return None

    by_id, levelling, _ = _attribute_meta_map(shards_catalog)
    meta = by_id.get(shard_id) or {}
    rarity = str(entry.get("rarity") or meta.get("rarity") or "").strip().upper()
    increments = levelling.get(rarity)
    if not isinstance(increments, list) or not increments:
        return None
    syphoned = max(0, int(entry.get("syphoned", 0) or 0))
    level, _ = sb_prices.attribute_level_from_syphoned(syphoned, increments)
    return level


def _has_king_talisman(detail: dict | None) -> bool:
    if not isinstance(detail, dict):
        return False
    gear = detail.get("gear")
    if not isinstance(gear, dict):
        return False
    for key in ("talisman_bag", "inventory", "ender_chest", "personal_vault", "wardrobe", "equipment_wardrobe"):
        for it in gear.get(key) or []:
            if isinstance(it, dict) and str(it.get("id") or "").upper() == "KING_TALISMAN":
                return True
    backpacks = gear.get("backpacks")
    if isinstance(backpacks, dict):
        for bp_items in backpacks.values():
            for it in bp_items or []:
                if isinstance(it, dict) and str(it.get("id") or "").upper() == "KING_TALISMAN":
                    return True
    return False


def evaluate_done_when(predicate: dict | None, ctx: dict | None) -> bool:
    """Evaluate a declarative done_when predicate; returns False safely when context is absent."""
    if not isinstance(predicate, dict) or not isinstance(ctx, dict):
        return False
    ptype = str(predicate.get("type") or "").strip()
    if not ptype:
        return False

    if ptype in {"all", "any"}:
        preds = predicate.get("predicates")
        if not isinstance(preds, list) or not preds:
            return False
        if ptype == "all":
            return all(evaluate_done_when(p, ctx) for p in preds)
        return any(evaluate_done_when(p, ctx) for p in preds)

    detail = ctx.get("detail") if isinstance(ctx.get("detail"), dict) else None
    local_mods = ctx.get("local_mods") if isinstance(ctx.get("local_mods"), dict) else None
    attributes = ctx.get("attributes") if isinstance(ctx.get("attributes"), dict) else None
    shards_catalog = ctx.get("shards_catalog") if isinstance(ctx.get("shards_catalog"), dict) else None

    if ptype == "skill_gte":
        if detail is None:
            return False
        skills = (detail.get("leveling") or {}).get("skills")
        sk_name = str(predicate.get("skill") or "").strip().lower()
        if not isinstance(skills, dict) or sk_name not in skills or not isinstance(skills[sk_name], dict):
            return False
        lvl = skills[sk_name].get("level")
        return lvl is not None and int(lvl) >= int(predicate["level"])

    if ptype == "slayer_gte":
        if detail is None:
            return False
        slayers = (detail.get("combat") or {}).get("slayers")
        sl_name = str(predicate.get("slayer") or "").strip().lower()
        if not isinstance(slayers, dict) or sl_name not in slayers or not isinstance(slayers[sl_name], dict):
            return False
        lvl = slayers[sl_name].get("level")
        return lvl is not None and int(lvl) >= int(predicate["level"])

    if ptype == "cata_gte":
        if detail is None:
            return False
        combat = detail.get("combat")
        if not isinstance(combat, dict) or combat.get("catacombs_level") is None:
            return False
        return int(combat["catacombs_level"]) >= int(predicate["level"])

    if ptype == "hotm_gte":
        if detail is None:
            return False
        hotm = detail.get("hotm")
        if not isinstance(hotm, dict) or hotm.get("tier") is None:
            return False
        return int(hotm["tier"]) >= int(predicate["tier"])

    if ptype == "hotf_gte":
        if detail is None:
            return False
        hotf = detail.get("hotf")
        if not isinstance(hotf, dict) or hotf.get("tier") is None:
            return False
        return int(hotf["tier"]) >= int(predicate["tier"])

    if ptype == "mp_gte":
        if detail is None:
            return False
        combat = detail.get("combat")
        if not isinstance(combat, dict) or combat.get("mp") is None:
            return False
        return int(combat["mp"]) >= int(predicate["mp"])

    if ptype == "fairy_souls_gte":
        if detail is None:
            return False
        misc = detail.get("misc")
        if not isinstance(misc, dict) or misc.get("fairy_souls") is None:
            return False
        return int(misc["fairy_souls"]) >= int(predicate["count"])

    if ptype == "kings_gte":
        target = int(predicate["count"])
        best = 0
        have_data = False
        if local_mods is not None:
            if local_mods.get("kings_met") is not None:
                best = max(best, int(local_mods["kings_met"]))
                have_data = True
            if isinstance(local_mods.get("kings_talked_to"), list):
                best = max(best, len(local_mods["kings_talked_to"]))
                have_data = True
        if _has_king_talisman(detail):
            best = max(best, 7)
            have_data = True
        return have_data and best >= target

    if ptype == "attribute_level_gte":
        if attributes is None:
            return False
        shard_id = str(predicate.get("shard_id") or "").strip().lower()
        if not shard_id:
            return False
        lvl = _resolve_attribute_level(shard_id, attributes, shards_catalog)
        return lvl is not None and lvl >= int(predicate["level"])

    if ptype == "garden_unlocked":
        if detail is None:
            return False
        garden = detail.get("garden")
        if not isinstance(garden, dict) or "enabled" not in garden:
            return False
        expected = bool(predicate.get("value", True))
        return bool(garden.get("enabled")) is expected

    if ptype == "museum_items_gte":
        if detail is None:
            return False
        museum = detail.get("museum")
        if not isinstance(museum, dict) or not museum.get("enabled"):
            return False
        return int(museum.get("items_count", 0) or 0) >= int(predicate["count"])

    if ptype == "rift_timecharms_gte":
        if detail is None:
            return False
        rift = detail.get("rift")
        if not isinstance(rift, dict) or rift.get("timecharms") is None:
            return False
        return int(rift["timecharms"]) >= int(predicate["count"])

    if ptype == "minions_unique_gte":
        if detail is None:
            return False
        minions = detail.get("minions")
        if not isinstance(minions, dict) or minions.get("unique_crafted") is None:
            return False
        return int(minions["unique_crafted"]) >= int(predicate["count"])

    return False


def _dyn_tip(tip_id: str, topic: str, title: str, body: str, *, min_sb: int = 0, max_sb: int = 9999) -> dict:
    return {
        "id": tip_id,
        "topic": topic,
        "min_sb": min_sb,
        "max_sb": max_sb,
        "title": title,
        "body": body,
        "done_when": None,
        "verified": "2026-12-28",
        "source": "local_telemetry",
        "dynamic": True,
    }


def _gen_croesus(local_mods: dict | None) -> dict | None:
    if not isinstance(local_mods, dict):
        return None
    unopened = local_mods.get("croesus_unopened")
    if not isinstance(unopened, list) or not unopened:
        return None
    has_kuudra = any(
        isinstance(r, dict) and str(r.get("floor") or "").strip().upper().startswith("T")
        for r in unopened
    )
    has_dungeon = any(
        isinstance(r, dict) and not str(r.get("floor") or "").strip().upper().startswith("T")
        for r in unopened
    )
    if has_kuudra and has_dungeon:
        chest_label = "Dungeon/Kuudra"
    elif has_kuudra:
        chest_label = "Kuudra"
    else:
        chest_label = "Dungeon"
    floors = ", ".join(str(r.get("floor") or "?") for r in unopened[:4] if isinstance(r, dict))
    soonest = min(
        (int(r.get("expires_in_sec", 0) or 0) for r in unopened if isinstance(r, dict)),
        default=0,
    )
    return _dyn_tip(
        "dyn_croesus_unopened",
        "dungeons",
        f"Croesus có {len(unopened)} rương {chest_label} chưa mở",
        f"Floor: {floors} (còn ~{_fmt_duration(soonest)} trước khi hết hạn {CROESUS_WINDOW_HOURS}h) — Croesus chỉ giữ tối đa {CROESUS_WINDOW_HOURS}h, hãy dùng /dhub và gặp NPC Croesus (-27.5 119 35.5) để kiểm tra.",
    )


def _gen_forge(detail: dict | None, local_mods: dict | None) -> dict | None:
    unlocked = 0
    api_active = 0
    api_ready = 0
    if isinstance(detail, dict):
        forge = detail.get("forge") if isinstance(detail.get("forge"), dict) else {}
        unlocked = int(forge.get("unlocked_slots", 0) or 0)
        api_active = int(forge.get("active_count", 0) or 0)
        api_ready = int(forge.get("ready_count", 0) or 0)
        if unlocked == 0:
            hotm_tier = int(((detail.get("hotm") or {}).get("tier") or 0))
            unlocked = FORGE_SLOTS_BY_HOTM.get(hotm_tier, 7 if hotm_tier >= 7 else 0)

    local_forge = local_mods.get("local_forge") if isinstance(local_mods, dict) else None
    if isinstance(local_forge, list):
        active_count = len(local_forge)
        ready_count = sum(1 for s in local_forge if isinstance(s, dict) and s.get("ready"))
    else:
        active_count = api_active
        ready_count = api_ready

    idle = max(0, unlocked - active_count) if unlocked > 0 else 0
    if ready_count == 0 and idle == 0:
        return None

    parts = []
    if ready_count > 0:
        parts.append(f"{ready_count} slot đã xong (READY)")
    if idle > 0:
        parts.append(f"{idle}/{unlocked} slot đang trống")
    return _dyn_tip(
        "dyn_forge_idle",
        "mining",
        "Dwarven Forge đang có slot chờ",
        f"Hiện có {' và '.join(parts)} — tranh thủ vào claim và đặt mẻ Forge mới để kiếm lời thụ động.",
    )


def _gen_hunting_free(detail: dict | None, attributes: dict | None, shards_catalog: dict | None) -> dict | None:
    if not isinstance(attributes, dict) or not attributes:
        return None
    hunting_lvl = 0
    if isinstance(detail, dict):
        sk = ((detail.get("leveling") or {}).get("skills") or {}).get("hunting")
        if isinstance(sk, dict) and sk.get("level") is not None:
            hunting_lvl = int(sk["level"])

    by_id, levelling, unconsumable = _attribute_meta_map(shards_catalog)
    free_items: list[tuple[int, str]] = []

    for shard_id, entry in sorted(attributes.items()):
        if not isinstance(entry, dict):
            continue
        owned = max(0, int(entry.get("owned", 0) or 0))
        if owned <= 0:
            continue
        sid = str(shard_id).strip().lower()
        meta = by_id.get(sid) or {}
        bazaar_name = str(meta.get("bazaarName") or "").strip().upper()
        if bazaar_name and bazaar_name in unconsumable:
            continue
        rarity = str(entry.get("rarity") or meta.get("rarity") or "").strip().upper()
        if hunting_lvl < HUNTING_REQ_BY_RARITY.get(rarity, 0):
            continue
        increments = levelling.get(rarity)
        if not isinstance(increments, list) or not increments:
            continue

        syphoned = max(0, int(entry.get("syphoned", 0) or 0))
        cur_lvl, partial = sb_prices.attribute_level_from_syphoned(syphoned, increments)
        rem_owned = owned
        free_lvls = 0
        idx = cur_lvl
        cur_partial = partial
        while idx < len(increments):
            need = int(increments[idx]) - cur_partial
            if need <= 0:
                idx += 1
                cur_partial = 0
                free_lvls += 1
                continue
            if rem_owned >= need:
                rem_owned -= need
                free_lvls += 1
                idx += 1
                cur_partial = 0
            else:
                break
        if free_lvls > 0:
            name = str(meta.get("displayName") or sid.upper())
            free_items.append((free_lvls, name))

    if not free_items:
        return None

    total_xp = sum(lvls for lvls, _ in free_items)
    free_items.sort(key=lambda x: (-x[0], x[1]))
    preview = ", ".join(f"{name} (+{lvls})" for lvls, name in free_items[:3])
    extra = f" (+{len(free_items) - 3} loại khác)" if len(free_items) > 3 else ""
    return _dyn_tip(
        "dyn_hunting_free_syphons",
        "hunting",
        f"Có +{total_xp} SB XP miễn phí trong Hunting Box",
        f"Bạn đang có sẵn shard dư để syphon 0 coin: {preview}{extra}. Dùng `/huntingbox` (`/hb`) để mở Hunting Box và nâng cấp ngay.",
    )


def _gen_rift_stale(detail: dict | None, daily_summary: dict | None, now_utc: datetime.datetime) -> dict | None:
    if isinstance(detail, dict):
        sb_lvl = (detail.get("leveling") or {}).get("sb_level")
        if sb_lvl is not None and float(sb_lvl) < 12:
            return None

    candidates_dt: list[datetime.datetime] = []
    if isinstance(daily_summary, dict) and daily_summary.get("last_rift_utc"):
        parsed = _parse_utc_iso(str(daily_summary["last_rift_utc"]))
        if parsed is not None:
            candidates_dt.append(parsed)
    if isinstance(detail, dict):
        rift = detail.get("rift") if isinstance(detail.get("rift"), dict) else {}
        ts = int(rift.get("charge_track_ts") or 0)
        if ts > 0:
            candidates_dt.append(datetime.datetime.fromtimestamp(ts, tz=datetime.timezone.utc))

    if not candidates_dt:
        return None
    last_dt = max(candidates_dt)
    elapsed_days = (now_utc - last_dt).total_seconds() / 86400.0
    if elapsed_days < 3.0:
        return None
    return _dyn_tip(
        "dyn_rift_stale",
        "rift",
        f"Đã ~{int(elapsed_days)} ngày chưa vào Rift",
        "3 charge Dimensional Infusion miễn phí (hồi 1 charge/4h) gần như chắc chắn đã đầy — ghé Wizard Tower xả charge để tránh lãng phí.",
    )


def _gen_alchemy_low(detail: dict | None) -> dict | None:
    if not isinstance(detail, dict):
        return None
    lvl = detail.get("leveling")
    if not isinstance(lvl, dict) or lvl.get("sb_level") is None:
        return None
    sb_lvl = float(lvl["sb_level"])
    skills = lvl.get("skills")
    if not isinstance(skills, dict) or not isinstance(skills.get("alchemy"), dict):
        return None
    alch_lvl = skills["alchemy"].get("level")
    if alch_lvl is None:
        return None
    if sb_lvl >= 40 and int(alch_lvl) < 20:
        return _dyn_tip(
            "dyn_alchemy_low",
            "alchemy",
            f"Alchemy mới Lv {int(alch_lvl)} ở SB {sb_lvl:.0f}",
            "Alchemy kéo Skill Average, Intelligence và God Potion duration lên rất rẻ bằng Enchanted Sugar Cane / Fermented Spider Eye (nhớ lắp Pet cần cày XP cùng lúc).",
        )
    return None


def _gen_slayer_untouched(detail: dict | None) -> dict | None:
    if not isinstance(detail, dict):
        return None
    sb_lvl = (detail.get("leveling") or {}).get("sb_level")
    if sb_lvl is None or float(sb_lvl) < 40:
        return None
    slayers = (detail.get("combat") or {}).get("slayers")
    if not isinstance(slayers, dict):
        return None
    untouched = []
    for key, label in (("wolf", "Wolf"), ("enderman", "Enderman")):
        obj = slayers.get(key)
        if isinstance(obj, dict) and obj.get("level") is not None and int(obj["level"]) == 0:
            untouched.append(label)
    if not untouched:
        return None
    return _dyn_tip(
        "dyn_slayer_untouched",
        "slayer",
        f"{' & '.join(untouched)} Slayer vẫn Lv 0",
        f"Ở SB {float(sb_lvl):.0f}, vài boss đầu {'/'.join(untouched)} Slayer cho SkyBlock XP và công thức phụ kiện/talisman rất dễ lấy.",
    )


def _gen_garden_locked(detail: dict | None) -> dict | None:
    if not isinstance(detail, dict):
        return None
    garden = detail.get("garden")
    if not isinstance(garden, dict) or "enabled" not in garden:
        return None
    lvl = detail.get("leveling")
    if isinstance(lvl, dict) and lvl.get("sb_level") is not None and float(lvl["sb_level"]) < 5:
        return None
    if not bool(garden.get("enabled")):
        return _dyn_tip(
            "dyn_garden_locked",
            "farming",
            "The Garden vẫn chưa mở khóa/ghé thăm",
            "Gặp Stranger (Sam) trên Private Island để mở Garden — nguồn cày Farming XP, Brass và Visitors rất ổn định.",
        )
    return None


def _gen_minions_close(detail: dict | None) -> dict | None:
    if not isinstance(detail, dict):
        return None
    minions = detail.get("minions")
    if not isinstance(minions, dict):
        return None
    next_slot_at = minions.get("next_slot_at")
    to_next = minions.get("to_next_slot")
    if not next_slot_at or to_next is None:
        return None
    rem = int(to_next)
    if 0 < rem <= 15:
        return _dyn_tip(
            "dyn_minions_close",
            "minions",
            f"Chỉ còn {rem} Unique Minions nữa là mở thêm Slot",
            f"Hiện có {int(minions.get('unique_crafted', 0) or 0)}/{int(next_slot_at)} unique crafts. Chạy `python tools/sb_opt.py cheapest-minions` để mở slot mới với chi phí thấp nhất.",
        )
    return None


def generate_dynamic_tips(ctx: dict | None) -> list[dict]:
    """Generate live profile & local-mod blind-spot tips (`dyn_*`) safely."""
    if not isinstance(ctx, dict):
        return []
    detail = ctx.get("detail") if isinstance(ctx.get("detail"), dict) else None
    local_mods = ctx.get("local_mods") if isinstance(ctx.get("local_mods"), dict) else None
    daily_summary = ctx.get("daily_summary") if isinstance(ctx.get("daily_summary"), dict) else None
    attributes = ctx.get("attributes") if isinstance(ctx.get("attributes"), dict) else None
    shards_catalog = ctx.get("shards_catalog") if isinstance(ctx.get("shards_catalog"), dict) else None
    now_utc = _normalize_utc(ctx.get("now_utc"))

    candidates = [
        _gen_croesus(local_mods),
        _gen_forge(detail, local_mods),
        _gen_hunting_free(detail, attributes, shards_catalog),
        _gen_rift_stale(detail, daily_summary, now_utc),
        _gen_alchemy_low(detail),
        _gen_slayer_untouched(detail),
        _gen_garden_locked(detail),
        _gen_minions_close(detail),
    ]
    return [t for t in candidates if t is not None]


def _pick_from_fresh(
    fresh: list[dict],
    tip_states: dict[str, dict],
    count: int,
    rng,
) -> list[dict]:
    def _bucket_sort(items: list[dict]) -> list[dict]:
        never_shown = [t for t in items if int((tip_states.get(t["id"]) or {}).get("shown_count", 0)) == 0]
        expired = [t for t in items if int((tip_states.get(t["id"]) or {}).get("shown_count", 0)) > 0]
        rng.shuffle(never_shown)
        rng.shuffle(expired)
        return never_shown + expired

    dyn_pool = _bucket_sort([t for t in fresh if t.get("dynamic")])
    cur_pool = _bucket_sort([t for t in fresh if not t.get("dynamic")])

    chosen: list[dict] = []
    if dyn_pool and cur_pool:
        use_dyn_first = rng.random() < 0.5
        while len(chosen) < count and (dyn_pool or cur_pool):
            if use_dyn_first and dyn_pool:
                chosen.append(dyn_pool.pop(0))
            elif cur_pool:
                chosen.append(cur_pool.pop(0))
            elif dyn_pool:
                chosen.append(dyn_pool.pop(0))
            use_dyn_first = not use_dyn_first
    else:
        combined = dyn_pool or cur_pool
        chosen.extend(combined[:count])
    return chosen


def pick_tips(
    conn: sqlite3.Connection | None,
    profile_name: str,
    ctx: dict | None,
    catalog: list[dict],
    *,
    exclude_topics: set[str] | None = None,
    only_topic: str | None = None,
    cooldown_days: int = DEFAULT_COOLDOWN_DAYS,
    count: int = 1,
    dry_run: bool = False,
    now_utc: datetime.datetime | None = None,
    rng=None,
) -> list[dict]:
    """Select eligible tips honoring exclude/only topics, done_when, dismiss, and cooldown."""
    target_count = max(0, int(count))
    if target_count == 0:
        return []

    now = _normalize_utc(now_utc)
    prng = rng or random
    excl = {str(t).strip().lower() for t in (exclude_topics or set()) if str(t).strip()}
    only = str(only_topic).strip().lower() if only_topic and str(only_topic).strip() else None

    ctx_eff = dict(ctx) if isinstance(ctx, dict) else {}
    ctx_eff.setdefault("now_utc", now)
    detail = ctx_eff.get("detail") if isinstance(ctx_eff.get("detail"), dict) else None
    sb_level: float | None = None
    if detail is not None:
        raw_sb = (detail.get("leveling") or {}).get("sb_level")
        if raw_sb is not None:
            sb_level = float(raw_sb)

    tip_states = sb_ledger.get_tip_states(conn, profile_name) if conn is not None else {}

    seen_ids: set[str] = set()
    pool: list[dict] = []
    for tip in [*generate_dynamic_tips(ctx_eff), *catalog]:
        if not isinstance(tip, dict) or not tip.get("id"):
            continue
        tid = str(tip["id"])
        if tid in seen_ids:
            continue
        seen_ids.add(tid)
        pool.append(tip)

    fresh: list[dict] = []
    on_cooldown: list[tuple[datetime.datetime, dict]] = []
    cooldown_secs = max(0, int(cooldown_days)) * 86400

    for tip in pool:
        tid = str(tip["id"])
        topic = str(tip.get("topic") or "").strip().lower()
        if excl and topic in excl:
            continue
        if only and topic != only:
            continue
        state = tip_states.get(tid) or {}
        if state.get("dismissed"):
            continue
        if evaluate_done_when(tip.get("done_when"), ctx_eff):
            continue
        if sb_level is not None and not tip.get("dynamic"):
            min_sb = float(tip.get("min_sb", 0) or 0)
            max_sb = float(tip.get("max_sb", 9999) or 9999)
            if not (min_sb <= sb_level <= max_sb):
                continue

        last_dt = _parse_utc_iso(str(state.get("last_shown_utc") or ""))
        if last_dt is not None and cooldown_secs > 0 and (now - last_dt).total_seconds() < cooldown_secs:
            on_cooldown.append((last_dt, tip))
        else:
            fresh.append(tip)

    fresh_non_stale = [t for t in fresh if not is_tip_stale(t, now_utc=now)]
    fresh_stale = [t for t in fresh if is_tip_stale(t, now_utc=now)]

    chosen = _pick_from_fresh(fresh_non_stale, tip_states, target_count, prng)
    if len(chosen) < target_count and fresh_stale:
        chosen.extend(_pick_from_fresh(fresh_stale, tip_states, target_count - len(chosen), prng))
    if len(chosen) < target_count and on_cooldown:
        on_cooldown.sort(key=lambda pair: (is_tip_stale(pair[1], now_utc=now), pair[0], str(pair[1]["id"])))
        needed = target_count - len(chosen)
        chosen.extend(tip for _, tip in on_cooldown[:needed])

    chosen = [_annotate_tip_freshness(tip, now) for tip in chosen]

    if not dry_run and conn is not None:
        for tip in chosen:
            sb_ledger.record_tip_shown(conn, profile_name, str(tip["id"]), now_utc=now)

    return chosen


def select_tip(
    conn: sqlite3.Connection | None,
    profile_name: str,
    ctx: dict | None,
    catalog: list[dict],
    *,
    exclude_topics: set[str] | None = None,
    only_topic: str | None = None,
    cooldown_days: int = DEFAULT_COOLDOWN_DAYS,
    dry_run: bool = False,
    now_utc: datetime.datetime | None = None,
    rng=None,
) -> dict | None:
    """Select a single eligible tip, prioritizing fresh tips over stale ones."""
    picked = pick_tips(
        conn,
        profile_name,
        ctx,
        catalog,
        exclude_topics=exclude_topics,
        only_topic=only_topic,
        cooldown_days=cooldown_days,
        count=1,
        dry_run=dry_run,
        now_utc=now_utc,
        rng=rng,
    )
    return picked[0] if picked else None


def _stale_suffix(tip: dict) -> str:
    if not tip.get("stale"):
        return ""
    raw_verified = tip.get("verified")
    if isinstance(raw_verified, str) and raw_verified.strip():
        parsed = _parse_utc_iso(raw_verified)
        if parsed is not None:
            return f" [cần kiểm chứng — verified {parsed.date().isoformat()}]"
    return " [cần kiểm chứng — thiếu ngày verify]"


def format_tip(tip: dict) -> str:
    """Format a single tip concisely for terminal or briefing output."""
    return f"💡 Tip [{tip['id']} | {tip['topic']}]: {tip['title']} — {tip['body']}{_stale_suffix(tip)}"


def format_tip_footer(tip: dict) -> str:
    """Format a tip for briefing footer output, including stale-verification warning when stale."""
    return format_tip(tip)


def build_tip_context(
    conn: sqlite3.Connection | None = None,
    profile_name: str | None = None,
    *,
    config_path: Path | None = None,
    detail_path: Path | None = None,
    now_utc: datetime.datetime | None = None,
) -> tuple[str, dict]:
    """Load profile config, cached detail, ledger daily summary, and local mod snapshots cleanly."""
    cfg_p = Path(config_path) if config_path is not None else CONFIG_PATH
    det_p = Path(detail_path) if detail_path is not None else DETAIL_PATH
    cfg_raw = _read_json_safe(cfg_p)
    cfg = cfg_raw if isinstance(cfg_raw, dict) else {}

    pname = str(profile_name or cfg.get("profile_name") or "Banana").strip() or "Banana"
    uuid = str(cfg.get("uuid") or "").strip()
    profile_id = str(cfg.get("profile_id") or "").strip()

    detail_raw = _read_json_safe(det_p)
    detail = detail_raw if isinstance(detail_raw, dict) else None

    instance_dir = mc_local.get_mc_instance_dir(cfg)
    if instance_dir is not None and instance_dir.is_dir():
        local_mods = mc_local.read_all_local_snapshots(
            instance_dir, uuid, pname, conn=conn, profile_id=profile_id
        )
        attributes = mc_local.read_skyblockapi_attributes(instance_dir, uuid, pname)
    else:
        local_mods = detail.get("local_mods") if isinstance(detail, dict) and isinstance(detail.get("local_mods"), dict) else None
        attributes = {}

    local_shards_exists = (
        instance_dir is not None
        and (instance_dir / "skyhanni" / "neurepo" / "constants" / "attribute_shards.json").is_file()
    )
    shards_cache_exists = (sb_prices.CACHE_DIR / "neu_attribute_shards.json").is_file()
    if local_shards_exists or shards_cache_exists:
        shards_catalog = sb_prices.load_attribute_shards(instance_dir=instance_dir)
    else:
        shards_catalog = {}

    now = _normalize_utc(now_utc)
    daily_summary = sb_ledger.get_daily_summary(conn, pname, now_utc=now) if conn is not None else None

    return pname, {
        "detail": detail,
        "local_mods": local_mods,
        "daily_summary": daily_summary,
        "attributes": attributes,
        "shards_catalog": shards_catalog,
        "now_utc": now,
    }


def get_briefing_tip(
    conn: sqlite3.Connection | None,
    profile_name: str,
    ctx: dict | None,
    *,
    exclude_topics: set[str] | None = None,
    dry_run: bool = False,
    now_utc: datetime.datetime | None = None,
) -> dict | None:
    """Pick 1 off-topic tip for session briefing, returning None if none eligible."""
    catalog = load_tips_catalog(CATALOG_PATH)
    picked = pick_tips(
        conn,
        profile_name,
        ctx,
        catalog,
        exclude_topics=exclude_topics,
        count=1,
        dry_run=dry_run,
        now_utc=now_utc,
    )
    return picked[0] if picked else None


def _parse_exclude_topics(raw: str | None) -> set[str]:
    if not raw:
        return set()
    return {part.strip().lower() for part in str(raw).split(",") if part.strip()}


def _run_pick(args) -> int:
    conn = sb_ledger.init_db(DB_PATH)
    try:
        pname, ctx = build_tip_context(conn, profile_name=args.profile)
        catalog = load_tips_catalog(CATALOG_PATH)
        picked = pick_tips(
            conn,
            pname,
            ctx,
            catalog,
            exclude_topics=_parse_exclude_topics(args.exclude_topic),
            only_topic=args.topic,
            cooldown_days=args.cooldown_days,
            count=args.count,
            dry_run=args.dry_run,
        )
    finally:
        conn.close()

    if not picked:
        print("No eligible tips available.")
        return 0
    for tip in picked:
        print(format_tip(tip))
    return 0


def _run_dismiss(args) -> int:
    conn = sb_ledger.init_db(DB_PATH)
    try:
        pname, _ = build_tip_context(conn, profile_name=args.profile)
        sb_ledger.dismiss_tip(conn, pname, args.tip_id)
    finally:
        conn.close()
    print(f"Dismissed tip '{args.tip_id}' for profile {pname}.")
    return 0


def _run_list(args) -> int:
    conn = sb_ledger.init_db(DB_PATH)
    try:
        pname, ctx = build_tip_context(conn, profile_name=args.profile)
        catalog = load_tips_catalog(CATALOG_PATH)
        tip_states = sb_ledger.get_tip_states(conn, pname)
        now = _normalize_utc(ctx.get("now_utc"))
        cooldown_secs = DEFAULT_COOLDOWN_DAYS * 86400
        all_tips = [*generate_dynamic_tips(ctx), *catalog]

        print(f"=== Tips ({pname} | {len(all_tips)} total) ===")
        for tip in all_tips:
            tid = str(tip["id"])
            st = tip_states.get(tid) or {}
            if st.get("dismissed"):
                if not args.include_dismissed:
                    continue
                tag = "DISMISSED"
            elif evaluate_done_when(tip.get("done_when"), ctx):
                tag = "DONE"
            else:
                last_dt = _parse_utc_iso(str(st.get("last_shown_utc") or ""))
                if last_dt is not None and (now - last_dt).total_seconds() < cooldown_secs:
                    tag = "COOLDOWN"
                else:
                    tag = "ELIGIBLE"
            print(f"- [{tag}] {tid} ({tip['topic']}): {tip['title']}")
    finally:
        conn.close()
    return 0


def _run_reset(args) -> int:
    conn = sb_ledger.init_db(DB_PATH)
    try:
        pname, _ = build_tip_context(conn, profile_name=args.profile)
        deleted = sb_ledger.reset_tip_history(conn, pname, include_dismissed=bool(args.all))
    finally:
        conn.close()
    print(f"Reset {deleted} tip state(s) for profile {pname}.")
    return 0


def main(argv: list[str] | None = None) -> int:
    argv_list = list(sys.argv[1:] if argv is None else argv)
    subcommands = {"dismiss", "list", "reset"}

    if argv_list and argv_list[0] in subcommands:
        sub_parser = argparse.ArgumentParser(
            prog="sb_tip.py",
            description="Manage SkyBlock tip history and dismissals",
        )
        sub = sub_parser.add_subparsers(dest="command", required=True)

        p_dismiss = sub.add_parser("dismiss", help="Permanently dismiss a tip for the active profile")
        p_dismiss.add_argument("tip_id", help="Tip ID to dismiss")
        p_dismiss.add_argument("--profile", help="Override profile cute name")

        p_list = sub.add_parser("list", help="List tips and their current status")
        p_list.add_argument("--include-dismissed", action="store_true", help="Include permanently dismissed tips")
        p_list.add_argument("--profile", help="Override profile cute name")

        p_reset = sub.add_parser("reset", help="Clear shown tip cooldown history")
        p_reset.add_argument("--all", action="store_true", help="Also clear permanent dismissals")
        p_reset.add_argument("--profile", help="Override profile cute name")

        args = sub_parser.parse_args(argv_list)
        if args.command == "dismiss":
            return _run_dismiss(args)
        if args.command == "list":
            return _run_list(args)
        return _run_reset(args)

    pick_parser = argparse.ArgumentParser(
        prog="sb_tip.py",
        description="Pick off-topic 2026 SkyBlock tips & manage tip history (subcommands: dismiss, list, reset)",
    )
    pick_parser.add_argument("--exclude-topic", help="Comma-separated topic(s) to exclude")
    pick_parser.add_argument("--topic", help="Restrict selection to a single topic")
    pick_parser.add_argument(
        "--cooldown-days",
        type=int,
        default=DEFAULT_COOLDOWN_DAYS,
        help=f"Repeat cooldown in days (default: {DEFAULT_COOLDOWN_DAYS})",
    )
    pick_parser.add_argument("--dry-run", action="store_true", help="Preview tip(s) without recording in shown_tips")
    pick_parser.add_argument("--count", type=int, default=1, help="Number of tips to pick (default: 1)")
    pick_parser.add_argument("--profile", help="Override profile cute name")
    args = pick_parser.parse_args(argv_list)
    return _run_pick(args)


if __name__ == "__main__":
    raise SystemExit(main())
