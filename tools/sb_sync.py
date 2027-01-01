#!/usr/bin/env python3
"""Official Hypixel API v2 SkyBlock profile sync (2-tier: compact profile/state.md + tools/.cache/profile_detail.json)."""

import argparse
import datetime
import json
import math
import os
import re
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parent.parent
TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from nbt_parser import decode_inventory_b64, format_item_brief, strip_mc  # noqa: E402
import mc_local  # noqa: E402
from sb_constants import (  # noqa: E402
    CATA_XP,
    COSMETIC_SKILLS,
    CROESUS_WINDOW_HOURS,
    FORGE_SLOTS_BY_HOTM,
    GARDEN_XP,
    HOTF_XP,
    HOTM_XP,
    MINION_SLOT_THRESHOLDS,
    SLAYER_XP_DEFAULT,
    SLAYER_XP_MAP,
)
import sb_ledger  # noqa: E402
import sb_pets  # noqa: E402

CONFIG_PATH = ROOT / "profile" / "config.json"
STATE_PATH = ROOT / "profile" / "state.md"
ENV_PATH = ROOT / ".env"
CACHE_DIR = TOOLS_DIR / ".cache"
DETAIL_PATH = CACHE_DIR / "profile_detail.json"
PREV_DETAIL_PATH = CACHE_DIR / "profile_detail.prev.json"
DB_PATH = sb_ledger.DEFAULT_DB_PATH
UA = "SkyblockAgent/2.0 (official Hypixel API v2 CLI)"


def fetch_json(url: str, headers: dict | None = None, timeout: int = 20):
    hdrs = {"User-Agent": UA}
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(url, headers=hdrs)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def load_cached_resource(name: str, url: str, ttl_seconds: int = 86400) -> dict:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    path = CACHE_DIR / name
    if path.exists() and (time.time() - path.stat().st_mtime) < ttl_seconds:
        return json.loads(path.read_text(encoding="utf-8"))
    data = fetch_json(url, timeout=20)
    path.write_text(json.dumps(data), encoding="utf-8")
    return data


def read_api_key() -> str | None:
    env_key = os.environ.get("HYPIXEL_API_KEY", "").strip()
    if env_key:
        return env_key
    if ENV_PATH.exists():
        for raw in ENV_PATH.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            if k.strip() == "HYPIXEL_API_KEY":
                val = v.strip().strip('"').strip("'")
                if val:
                    return val
    return None


def save_api_key(key: str):
    key = key.strip()
    lines = []
    replaced = False
    if ENV_PATH.exists():
        for raw in ENV_PATH.read_text(encoding="utf-8", errors="replace").splitlines():
            if raw.strip().startswith("HYPIXEL_API_KEY="):
                lines.append(f"HYPIXEL_API_KEY={key}")
                replaced = True
            else:
                lines.append(raw)
    if not replaced:
        lines.append(f"HYPIXEL_API_KEY={key}")
    ENV_PATH.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")


def fmt_num(val) -> str:
    if val is None:
        return "N/A"
    val = float(val)
    if val >= 1_000_000_000:
        return f"{val / 1_000_000_000:.2f}B"
    if val >= 1_000_000:
        return f"{val / 1_000_000:.2f}M"
    if val >= 1_000:
        return f"{val / 1_000:.1f}k"
    return f"{int(val):,}"


def xp_to_level(xp: float, thresholds: list[float], base_level: int = 0) -> int:
    lvl = base_level
    for i, req in enumerate(thresholds):
        if xp >= req:
            lvl = base_level + i + (0 if base_level == 1 else 1)
        else:
            break
    return lvl


def hot_tier_from_xp(xp: float, table: list[int]) -> int:
    if xp <= 0:
        return 0
    tier = 1
    for idx, req in enumerate(table, 1):
        if xp >= req:
            tier = idx
        else:
            break
    return tier


def compute_skill_levels(raw_exp: dict, skills_resource: dict) -> tuple[dict, float]:
    skills_def = (skills_resource or {}).get("skills") or {}
    levels = {}
    avg_vals = []
    for key_upper, sdef in skills_def.items():
        sk = key_upper.lower()
        xp = float(raw_exp.get(f"SKILL_{key_upper}", 0) or 0)
        lvl = 0
        for row in sdef.get("levels") or []:
            if xp >= float(row.get("totalExpRequired", 0)):
                lvl = int(row.get("level", lvl))
            else:
                break
        levels[sk] = {"level": lvl, "xp": round(xp, 1)}
        if sk not in COSMETIC_SKILLS:
            avg_vals.append(lvl)
    skill_avg = round(sum(avg_vals) / len(avg_vals), 2) if avg_vals else 0.0
    return levels, skill_avg


def compute_collection_tiers(raw_colls: dict, colls_resource: dict) -> dict:
    cats = (colls_resource or {}).get("collections") or {}
    out = {}
    for cat_data in cats.values():
        for cid, cdef in (cat_data.get("items") or {}).items():
            amt = int(raw_colls.get(cid, 0) or 0)
            tier = 0
            max_tier = int(cdef.get("maxTiers", 0) or 0)
            for t in cdef.get("tiers") or []:
                if amt >= int(t.get("amountRequired", 0)):
                    tier = int(t.get("tier", tier))
            if amt > 0 or cid in raw_colls:
                out[cid] = {
                    "name": cdef.get("name", cid),
                    "amount": amt,
                    "tier": tier,
                    "max_tier": max_tier,
                }
    return out


def parse_minions(crafted_list: list[str]) -> dict:
    unique = set(crafted_list or [])
    by_type = {}
    for entry in unique:
        m = re.match(r"^(.+)_(\d+)$", str(entry))
        if m:
            mtype, tier = m.group(1), int(m.group(2))
            if tier > by_type.get(mtype, 0):
                by_type[mtype] = tier
    nxt = next((t for t in MINION_SLOT_THRESHOLDS if len(unique) < t), None)
    return {
        "unique_crafted": len(unique),
        "next_slot_at": nxt,
        "to_next_slot": (nxt - len(unique)) if nxt else 0,
        "by_type": dict(sorted(by_type.items())),
    }


def _parse_whisper_pool(
    wh_obj: dict,
    fc: dict,
    active_slot: str | None,
    legacy_keys: tuple[str, ...],
    legacy_spent_keys: tuple[str, ...],
) -> dict[str, int]:
    """Parse a HOTF whisper pool across multi-loadout and legacy flat schemas."""
    has_loadout_dict = isinstance(wh_obj, dict) and (
        "total" in wh_obj or any(isinstance(v, dict) and "spent" in v for v in wh_obj.values())
    )
    if has_loadout_dict:
        total = int(wh_obj.get("total", 0) or 0)
        spent = 0
        if active_slot is not None:
            slot_obj = wh_obj.get(active_slot)
            if isinstance(slot_obj, dict):
                spent = int(slot_obj.get("spent", 0) or 0)
        elif isinstance(wh_obj.get("1"), dict) and "spent" in wh_obj["1"]:
            spent = int(wh_obj["1"].get("spent", 0) or 0)
        else:
            for val in wh_obj.values():
                if isinstance(val, dict) and "spent" in val:
                    spent = int(val.get("spent", 0) or 0)
                    break
        return {"available": max(0, total - spent), "spent": spent, "total": total}

    avail = 0
    for k in legacy_keys:
        if k in fc:
            avail = int(fc.get(k, 0) or 0)
            break
    spent = 0
    for k in legacy_spent_keys:
        if k in fc:
            spent = int(fc.get(k, 0) or 0)
            break
    return {"available": avail, "spent": spent, "total": avail + spent}


def parse_skill_tree(member: dict) -> tuple[dict, dict]:
    """Parse HOTM (mining) & HOTF (foraging) from v2 skill_tree with mining_core/foraging_core fallback."""
    st = member.get("skill_tree") or {}
    mc = member.get("mining_core") or {}
    fc = member.get("foraging_core") or {}

    st_exp = st.get("experience") or {}
    st_nodes = st.get("nodes") or {}
    st_abil = st.get("selected_ability") or {}

    # HOTM
    hotm_xp = float(st_exp.get("mining") if st_exp.get("mining") is not None else (mc.get("experience") or 0))
    hotm_nodes_raw = st_nodes.get("mining") if isinstance(st_nodes.get("mining"), dict) else (mc.get("nodes") or {})
    hotm_nodes = {k: int(v) for k, v in hotm_nodes_raw.items() if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0}
    hotm_toggles = {k: v for k, v in hotm_nodes_raw.items() if isinstance(v, bool)}
    hotm_ability = st_abil.get("mining") or mc.get("selected_pickaxe_ability") or "None"
    hotm_tier = hot_tier_from_xp(hotm_xp, HOTM_XP)
    if hotm_tier == 0 and (hotm_nodes or mc.get("received_free_tier")):
        hotm_tier = 1

    # In Hypixel API v2, powder_<type> already includes powder_spent_<type> (available = total - spent)
    mith_total = int(mc.get("powder_mithril", 0) or 0)
    mith_spent = int(mc.get("powder_spent_mithril", 0) or 0)
    mith_avail = max(0, mith_total - mith_spent)
    gem_total = int(mc.get("powder_gemstone", 0) or 0)
    gem_spent = int(mc.get("powder_spent_gemstone", 0) or 0)
    gem_avail = max(0, gem_total - gem_spent)
    glac_total = int(mc.get("powder_glacite", 0) or 0)
    glac_spent = int(mc.get("powder_spent_glacite", 0) or 0)
    glac_avail = max(0, glac_total - glac_spent)

    raw_tutorial = (member.get("objectives") or {}).get("tutorial") or []
    commissions_milestones = [
        s for s in raw_tutorial if isinstance(s, str) and "commission_milestone_reward" in s
    ]

    hotm = {
        "tier": hotm_tier,
        "xp": round(hotm_xp, 1),
        "selected_ability": hotm_ability,
        "tokens_spent": int((st.get("tokens_spent") or {}).get("mountain", 0) or 0),
        "mithril_powder": {"available": mith_avail, "spent": mith_spent, "total": max(mith_total, mith_spent)},
        "gemstone_powder": {"available": gem_avail, "spent": gem_spent, "total": max(gem_total, gem_spent)},
        "glacite_powder": {"available": glac_avail, "spent": glac_spent, "total": max(glac_total, glac_spent)},
        "nodes": hotm_nodes,
        "toggles": hotm_toggles,
        "greater_mines_visited": bool(mc.get("greater_mines_last_access")),
        "commissions_milestones": commissions_milestones,
    }

    # HOTF (Heart of the Forest)
    hotf_xp = float(st_exp.get("foraging") if st_exp.get("foraging") is not None else (fc.get("experience") or 0))
    hotf_nodes_raw = st_nodes.get("foraging") if isinstance(st_nodes.get("foraging"), dict) else (fc.get("nodes") or {})
    hotf_nodes = {k: int(v) for k, v in hotf_nodes_raw.items() if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0}
    hotf_toggles = {k: v for k, v in hotf_nodes_raw.items() if isinstance(v, bool)}
    hotf_ability = st_abil.get("foraging") or fc.get("selected_axe_ability") or "None"
    hotf_tier = hot_tier_from_xp(hotf_xp, HOTF_XP)
    if hotf_tier == 0 and hotf_nodes:
        hotf_tier = 1

    wh = fc.get("whispers") or {}
    raw_loadout = st.get("selected_loadout")
    if isinstance(raw_loadout, dict):
        raw_loadout = raw_loadout.get("foraging")
    if raw_loadout is None:
        raw_loadout = fc.get("active_loadout") if fc.get("active_loadout") is not None else fc.get("selected_loadout")
        if isinstance(raw_loadout, dict):
            raw_loadout = raw_loadout.get("foraging")
    active_loadout = str(raw_loadout).strip() if raw_loadout is not None and str(raw_loadout).strip() else None
    forest_whispers = _parse_whisper_pool(
        wh.get("forest") or {},
        fc,
        active_loadout,
        ("forests_whispers", "forest_whispers"),
        ("forests_whispers_spent", "forest_whispers_spent"),
    )
    desert_whispers = _parse_whisper_pool(
        wh.get("desert") or {},
        fc,
        active_loadout,
        ("deserts_whispers", "desert_whispers"),
        ("deserts_whispers_spent", "desert_whispers_spent"),
    )

    hotf = {
        "tier": hotf_tier,
        "xp": round(hotf_xp, 1),
        "selected_ability": hotf_ability,
        "tokens_spent": int((st.get("tokens_spent") or {}).get("forest", 0) or 0),
        "forest_whispers": forest_whispers,
        "desert_whispers": desert_whispers,
        "nodes": hotf_nodes,
        "toggles": hotf_toggles,
        "daily_trees_cut": max(0, _safe_int(fc.get("daily_trees_cut"), 0)),
        "daily_trees_cut_day": max(0, _safe_int(fc.get("daily_trees_cut_day"), 0)),
        "daily_log_cut": max(0, _safe_int(fc.get("daily_log_cut"), 0)),
        "daily_log_cut_day": max(0, _safe_int(fc.get("daily_log_cut_day"), 0)),
        "daily_gifts": max(0, _safe_int(fc.get("daily_gifts"), 0)),
    }
    return hotm, hotf


def parse_forge(member: dict, hotm_tier: int) -> dict:
    """Parse member.forge.forge_processes.forge_1 into unlocked/active/ready counts and slot items."""
    tier = int(hotm_tier or 0)
    unlocked_slots = FORGE_SLOTS_BY_HOTM.get(tier, 7 if tier >= 7 else 0)
    forge_root = (member.get("forge") or {}) if isinstance(member, dict) else {}
    processes = forge_root.get("forge_processes") if isinstance(forge_root, dict) else {}
    forge_1 = processes.get("forge_1") if isinstance(processes, dict) else {}

    slots = []
    if isinstance(forge_1, dict):
        for raw_key, entry in forge_1.items():
            if not isinstance(entry, dict) or not entry.get("id"):
                continue
            raw_slot = entry.get("slot") if entry.get("slot") is not None else raw_key
            try:
                slot_val: int | str = int(raw_slot)
            except (TypeError, ValueError):
                slot_val = str(raw_slot)
            slots.append({
                "slot": slot_val,
                "id": str(entry.get("id")),
                "start_time_ms": int(entry.get("startTime") or entry.get("start_time_ms") or 0),
                "notified": bool(entry.get("notified", False)),
            })
    slots.sort(key=lambda s: (0, s["slot"]) if isinstance(s["slot"], int) else (1, str(s["slot"])))

    return {
        "unlocked_slots": unlocked_slots,
        "active_count": len(slots),
        "ready_count": sum(1 for s in slots if s["notified"]),
        "slots": slots,
    }


def parse_inventories(member: dict) -> tuple[dict, dict]:
    inv_root = member.get("inventory") or {}
    bags = inv_root.get("bag_contents") or {}

    def dec(obj):
        if isinstance(obj, dict) and obj.get("data"):
            return decode_inventory_b64(obj["data"])
        return []

    backpacks = {}
    bp_raw = inv_root.get("backpack_contents") or {}
    if isinstance(bp_raw, dict):
        for bp_slot, bp_blob in sorted(bp_raw.items(), key=lambda kv: int(kv[0]) if str(kv[0]).isdigit() else 999):
            items = dec(bp_blob)
            if items:
                backpacks[str(bp_slot)] = items

    def _extract_loadout_slot_items(loadout_section: dict | None, piece_keys: tuple[str, ...]) -> list[dict]:
        out: list[dict] = []
        if not isinstance(loadout_section, dict):
            return out
        for slot_key, slot_obj in sorted(
            loadout_section.items(),
            key=lambda kv: int(kv[0]) if str(kv[0]).lstrip("-").isdigit() else 999,
        ):
            if not isinstance(slot_obj, dict):
                continue
            try:
                w_slot: int | None = int(slot_key)
            except (TypeError, ValueError):
                w_slot = None
            for pk in piece_keys:
                for it in dec(slot_obj.get(pk)):
                    if w_slot is not None:
                        it["wardrobe_slot"] = w_slot
                    out.append(it)
        return out

    wardrobe_items = dec(inv_root.get("wardrobe_contents"))
    loadout = member.get("loadout") or {}
    if not wardrobe_items:
        wardrobe_items = _extract_loadout_slot_items(
            loadout.get("armor"), ("HELMET", "CHESTPLATE", "LEGGINGS", "BOOTS")
        )
    equipment_wardrobe_items = _extract_loadout_slot_items(
        loadout.get("equipment"),
        ("EQUIPMENT_SLOT_1", "EQUIPMENT_SLOT_2", "EQUIPMENT_SLOT_3", "EQUIPMENT_SLOT_4"),
    )

    gear = {
        "armor": dec(inv_root.get("inv_armor")),
        "equipment": dec(inv_root.get("equipment_contents")),
        "inventory": dec(inv_root.get("inv_contents")),
        "wardrobe": wardrobe_items,
        "equipment_wardrobe": equipment_wardrobe_items,
        "talisman_bag": dec(bags.get("talisman_bag")),
        "ender_chest": dec(inv_root.get("ender_chest_contents")),
        "personal_vault": dec(inv_root.get("personal_vault_contents")),
        "potion_bag": dec(bags.get("potion_bag")),
        "quiver": dec(bags.get("quiver")),
        "backpacks": backpacks,
        "sacks": {k: v for k, v in (inv_root.get("sacks_counts") or {}).items() if v},
    }
    vis = {
        "inventories": bool(inv_root.get("inv_contents") or inv_root.get("inv_armor")),
        "vault": "personal_vault_contents" in inv_root and inv_root.get("personal_vault_contents") is not None,
    }
    return gear, vis


def parse_museum(museum_resp: dict | None, uuid: str) -> dict:
    if not museum_resp or not museum_resp.get("success"):
        return {"enabled": False, "value": 0, "appraisal": False, "items_count": 0, "special_count": 0, "items": {}}
    members = museum_resp.get("members") or {}
    m = members.get(uuid)
    if m is None:
        m = members.get(uuid.replace("-", ""))
    if not isinstance(m, dict):
        return {"enabled": False, "value": 0, "appraisal": False, "items_count": 0, "special_count": 0, "items": {}}
    raw_items = m.get("items") or {}
    parsed_items = {}
    for item_id, entry in raw_items.items():
        names = []
        blob = (entry.get("items") or {}).get("data") if isinstance(entry, dict) else None
        if blob:
            names = [it["name"] for it in decode_inventory_b64(blob)]
        parsed_items[item_id] = {
            "borrowing": bool(entry.get("borrowing", False)) if isinstance(entry, dict) else False,
            "donated_time": entry.get("donated_time") if isinstance(entry, dict) else None,
            "names": names,
        }
    return {
        "enabled": True,
        "value": int(m.get("value", 0) or 0),
        "appraisal": bool(m.get("appraisal", False)),
        "items_count": len(parsed_items),
        "special_count": len(m.get("special") or []),
        "items": parsed_items,
    }


def _normalize_greenhouse_slots(val: object) -> list[dict[str, int]]:
    if not isinstance(val, (list, tuple)):
        return []
    seen: set[tuple[int, int]] = set()
    for entry in val:
        if not isinstance(entry, dict):
            continue
        x = entry.get("x")
        z = entry.get("z")
        if (
            isinstance(x, int)
            and not isinstance(x, bool)
            and isinstance(z, int)
            and not isinstance(z, bool)
            and 0 <= x <= 9
            and 0 <= z <= 9
        ):
            seen.add((z, x))
    return [{"x": x, "z": z} for z, x in sorted(seen)]


def _normalize_positive_ms(val: object) -> int | None:
    if isinstance(val, bool) or val is None:
        return None
    if isinstance(val, (int, float)) and math.isfinite(val) and val > 0:
        iv = int(val)
        return iv if iv > 0 else None
    return None


def _normalize_upper_str_set(val: object) -> list[str]:
    if not isinstance(val, (list, tuple, set)):
        return []
    out: set[str] = set()
    for entry in val:
        if isinstance(entry, str):
            norm = entry.strip().upper()
            if norm:
                out.add(norm)
    return sorted(out)


def parse_garden(garden_resp: dict | None, member: dict) -> dict:
    member = _as_dict(member)
    g = (garden_resp or {}).get("garden") if isinstance(garden_resp, dict) else None
    g_mem = _as_dict(member.get("garden_player_data"))
    raw_brass = g_mem.get("brass") if g_mem.get("brass") is not None else g_mem.get("copper")
    brass_val = max(0, _safe_int(raw_brass, 0))
    larva_consumed = max(0, _safe_int(g_mem.get("larva_consumed"), 0))
    discovered_raw = g_mem.get("discovered_greenhouse_crops")
    if discovered_raw is None:
        discovered_raw = member.get("discovered_greenhouse_crops")
    if discovered_raw is None and isinstance(g, dict):
        discovered_raw = g.get("discovered_greenhouse_crops")
    discovered_crops = _normalize_upper_str_set(discovered_raw)
    analyzed_raw = g_mem.get("analyzed_greenhouse_crops")
    if analyzed_raw is None:
        analyzed_raw = member.get("analyzed_greenhouse_crops")
    if analyzed_raw is None and isinstance(g, dict):
        analyzed_raw = g.get("analyzed_greenhouse_crops")
    analyzed_crops = _safe_str_list(analyzed_raw)
    garden_chips = _safe_nonneg_int_dict(member.get("garden_chips"))
    jacobs_contest = _sanitize_dict(member.get("jacobs_contest"))

    if not isinstance(g, dict) or not g:
        return {
            "enabled": False,
            "level": 0,
            "xp": 0,
            "brass": brass_val,
            "copper": brass_val,
            "active_commissions": {},
            "unlocked_plots_ids": [],
            "crop_upgrade_levels": {},
            "selected_barn_skin": None,
            "garden_chips": garden_chips,
            "jacobs_contest": jacobs_contest,
            "larva_consumed": larva_consumed,
            "greenhouse_slots": [],
            "last_growth_stage_time": None,
            "garden_upgrades": {},
            "discovered_greenhouse_crops": discovered_crops,
            "analyzed_greenhouse_crops": analyzed_crops,
        }
    xp = max(0.0, _safe_float(g.get("garden_experience"), 0.0))
    lvl = xp_to_level(xp, GARDEN_XP, base_level=1)
    comp_data = _as_dict(g.get("commission_data"))
    unlocked_plots_ids = _safe_str_list(g.get("unlocked_plots_ids"))
    raw_skin = g.get("selected_barn_skin")
    selected_barn_skin = str(raw_skin).strip() if isinstance(raw_skin, str) and raw_skin.strip() else None
    greenhouse_slots = _normalize_greenhouse_slots(g.get("greenhouse_slots"))
    last_growth_stage_time = _normalize_positive_ms(g.get("last_growth_stage_time"))
    garden_upgrades = _safe_nonneg_int_dict(g.get("garden_upgrades"))
    greenhouse = dict(_as_dict(g.get("greenhouse")))
    if garden_upgrades:
        existing_ups = dict(_as_dict(greenhouse.get("upgrades")))
        existing_upper = {str(k).strip().upper() for k in existing_ups}
        for k, v in garden_upgrades.items():
            k_up = str(k).strip().upper()
            if k_up and k_up not in existing_upper:
                existing_ups[k_up] = v
                existing_upper.add(k_up)
        if existing_ups or "upgrades" in greenhouse:
            greenhouse["upgrades"] = existing_ups

    return {
        "enabled": True,
        "level": lvl,
        "xp": round(xp, 1),
        "brass": brass_val,
        "copper": brass_val,
        "visitors_served": max(0, _safe_int(comp_data.get("total_completed"), 0)),
        "unique_visitors": max(0, _safe_int(comp_data.get("unique_npcs_served"), 0)),
        "unlocked_plots": len(unlocked_plots_ids),
        "unlocked_plots_ids": unlocked_plots_ids,
        "crop_milestones": _as_dict(g.get("resources_collected")),
        "greenhouse": greenhouse,
        "greenhouse_slots": greenhouse_slots,
        "last_growth_stage_time": last_growth_stage_time,
        "garden_upgrades": garden_upgrades,
        "composter": _as_dict(g.get("composter_data")),
        "active_commissions": _sanitize_dict(g.get("active_commissions")),
        "crop_upgrade_levels": _safe_nonneg_int_dict(g.get("crop_upgrade_levels")),
        "selected_barn_skin": selected_barn_skin,
        "garden_chips": garden_chips,
        "jacobs_contest": jacobs_contest,
        "larva_consumed": larva_consumed,
        "discovered_greenhouse_crops": discovered_crops,
        "analyzed_greenhouse_crops": analyzed_crops,
    }


_RIFT_META_KEYS = {"inventory", "enigma", "gallery", "dead_cats", "access", "lifetime_motes"}


def parse_rift_and_crimson(member: dict) -> tuple[dict, dict]:
    r = member.get("rift") or {}
    r_access = r.get("access") or {}
    r_enigma = r.get("enigma") or {}
    r_gallery = r.get("gallery") or {}
    r_dead_cats = r.get("dead_cats") or {}
    r_curr = member.get("currencies") or {}
    r_stats = (member.get("player_stats") or {}).get("rift") or {}
    r_inv_root = r.get("inventory") or {}

    def dec_rift(obj):
        if isinstance(obj, dict) and obj.get("data"):
            return decode_inventory_b64(obj["data"])
        return []

    r_bag_contents = r_inv_root.get("bag_contents") if isinstance(r_inv_root.get("bag_contents"), dict) else {}
    r_talisman_bag = (
        r_bag_contents.get("talisman_bag")
        or r_inv_root.get("talisman_bag")
        or r_inv_root.get("accessory_bag")
    )

    motes = int(r_curr.get("motes_purse") if r_curr.get("motes_purse") is not None else (r_curr.get("motes", 0) or 0))
    lifetime_motes = int(r_stats.get("lifetime_motes_earned") if r_stats.get("lifetime_motes_earned") is not None else (r.get("lifetime_motes") or 0))

    secured_trophies = []
    for entry in r_gallery.get("secured_trophies") or []:
        if isinstance(entry, dict):
            secured_trophies.append({
                "type": str(entry.get("type") or ""),
                "timestamp": int(entry.get("timestamp") or 0),
                "visits": int(entry.get("visits") or 0),
            })
        elif entry:
            secured_trophies.append({
                "type": str(entry),
                "timestamp": 0,
                "visits": 0,
            })

    found_cats = [str(c) for c in (r_dead_cats.get("found_cats") or []) if c]
    zone_progress = {
        k: v
        for k, v in r.items()
        if k not in _RIFT_META_KEYS and v not in (None, {}, [], "")
    }

    rift = {
        "timecharms": len(secured_trophies),
        "secured_trophies": secured_trophies,
        "enigma_souls": len(r_enigma.get("found_souls") or []),
        "found_souls": r_enigma.get("found_souls") or [],
        "bought_cloak": bool(r_enigma.get("bought_cloak", False)),
        "motes": motes,
        "lifetime_motes": lifetime_motes,
        "visits": int(r_stats.get("visits") or (1 if r_access.get("last_free", 0) > 0 else 0)),
        "charge_track_ts": int((r_access.get("charge_track_timestamp") or 0) / 1000) if (r_access.get("charge_track_timestamp") or 0) > 10_000_000_000 else int(r_access.get("charge_track_timestamp") or 0),
        "montezuma_cats": len(found_cats),
        "found_cats": found_cats,
        "montezuma_unlocked": bool(r_dead_cats.get("unlocked_pet", False)),
        "wyld_woods": r.get("wyld_woods") or {},
        "zone_progress": zone_progress,
        "inventory": dec_rift(r_inv_root.get("inv_contents")),
        "armor": dec_rift(r_inv_root.get("inv_armor")),
        "equipment": dec_rift(r_inv_root.get("equipment_contents")),
        "ender_chest": dec_rift(r_inv_root.get("ender_chest_contents")),
        "accessories": dec_rift(r_talisman_bag),
    }

    n = _as_dict(member.get("nether_island_player_data"))
    tf = _as_dict(member.get("trophy_fish"))
    tf_unique = sum(
        1 for k, v in tf.items()
        if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and v > 0 and k != "total_caught"
    )
    kuudra = _as_dict(n.get("kuudra_completed_tiers"))
    kuudra_clean = {k: v for k, v in kuudra.items() if not str(k).startswith("highest_wave")}
    dojo = _as_dict(n.get("dojo"))
    dojo_total = sum(
        v for k, v in dojo.items()
        if str(k).startswith("dojo_points_") and isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and v > 0
    )
    dojo_test_names: set[str] = set()
    for dk in dojo:
        sk = str(dk)
        if sk.startswith("dojo_points_"):
            dojo_test_names.add(sk.removeprefix("dojo_points_"))
        elif sk.startswith("dojo_time_"):
            dojo_test_names.add(sk.removeprefix("dojo_time_"))
    dojo_tests = {
        tname: {
            "points": max(0, _safe_int(dojo.get(f"dojo_points_{tname}"), 0)),
            "time": max(0, _safe_int(dojo.get(f"dojo_time_{tname}"), 0)),
        }
        for tname in sorted(dojo_test_names)
        if tname
    }
    mat_raw = _as_dict(n.get("matriarch"))
    recent_raw = mat_raw.get("recent_attempts")
    matriarch = {
        "pearls_collected": max(0, _safe_int(mat_raw.get("pearls_collected"), 0)),
        "last_attempt": max(0, _safe_int(mat_raw.get("last_attempt"), 0)),
        "recent_attempts": [
            max(0, _safe_int(x, 0))
            for x in recent_raw
            if isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) and x >= 0
        ] if isinstance(recent_raw, list) else [],
    }
    crimson = {
        "faction": n.get("selected_faction") or "None",
        "mage_rep": max(0, _safe_int(n.get("mages_reputation"), 0)),
        "barbarian_rep": max(0, _safe_int(n.get("barbarians_reputation"), 0)),
        "kuudra_tiers": kuudra_clean,
        "trophy_fish_total": max(0, _safe_int(tf.get("total_caught"), 0)),
        "trophy_fish_unique": tf_unique,
        "dojo_score": int(dojo_total),
        "matriarch": matriarch,
        "dojo_tests": dojo_tests,
        "quests": _sanitize_dict(n.get("quests")),
    }
    return rift, crimson


def _safe_str_list(val: object) -> list[str]:
    if not isinstance(val, (list, tuple, set)):
        return []
    return [str(x) for x in val if isinstance(x, str) and x]


def _safe_nonneg_int_dict(val: object) -> dict[str, int]:
    if not isinstance(val, dict):
        return {}
    out: dict[str, int] = {}
    for k, v in val.items():
        if isinstance(v, bool) or v is None:
            continue
        if isinstance(v, (int, float)) and math.isfinite(v):
            out[str(k)] = max(0, int(v))
    return out


def _sanitize_value(v: object) -> object:
    if isinstance(v, float) and not math.isfinite(v):
        return 0.0
    if isinstance(v, dict):
        return _sanitize_dict(v)
    if isinstance(v, list):
        return [_sanitize_value(x) for x in v]
    return v


def _sanitize_dict(val: object) -> dict:
    if not isinstance(val, dict):
        return {}
    return {str(k): _sanitize_value(v) for k, v in val.items()}


def _parse_glacite(member: dict) -> dict:
    gl = _as_dict(member.get("glacite_player_data"))
    mc = _as_dict(member.get("mining_core"))
    obj = _as_dict(member.get("objectives"))
    fossil_dust_raw = gl.get("fossil_dust") if gl.get("fossil_dust") is not None else mc.get("fossil_dust")
    return {
        "fossils_donated": _safe_str_list(gl.get("fossils_donated")),
        "fossil_dust": max(0, _safe_int(fossil_dust_raw, 0)),
        "corpses_looted": _safe_nonneg_int_dict(gl.get("corpses_looted")),
        "mineshafts_entered": max(0, _safe_int(gl.get("mineshafts_entered"), 0)),
        "crystals": _sanitize_dict(mc.get("crystals")),
        "biomes": _sanitize_dict(mc.get("biomes")),
        "greater_mines_last_access": max(0, _safe_int(mc.get("greater_mines_last_access"), 0)),
        "tutorial_tasks": _safe_str_list(obj.get("tutorial")),
    }


def _parse_foraging(member: dict) -> dict:
    fr = _as_dict(member.get("foraging"))
    starlyn = _as_dict(fr.get("starlyn"))
    raw_pbs = _as_dict(starlyn.get("personal_bests") if starlyn else fr.get("personal_bests"))
    starlyn_pbs = {
        "fig": max(0, _safe_int(raw_pbs.get("fig"), 0)),
        "mangrove": max(0, _safe_int(raw_pbs.get("mangrove"), 0)),
        "helix": max(0, _safe_int(raw_pbs.get("helix"), 0)),
    }
    for pk, pv in raw_pbs.items():
        lpk = str(pk).lower()
        if lpk not in starlyn_pbs and not isinstance(pv, bool) and isinstance(pv, (int, float)) and math.isfinite(pv):
            starlyn_pbs[lpk] = max(0, int(pv))

    tree_gifts = {
        str(k).lower(): v
        for k, v in _safe_nonneg_int_dict(fr.get("tree_gifts")).items()
    }
    raw_ff = fr.get("fish_family")
    if isinstance(raw_ff, dict):
        fish_family: list[str] | dict = _sanitize_dict(raw_ff)
    elif isinstance(raw_ff, list):
        fish_family = _safe_str_list(raw_ff)
    else:
        fish_family = []

    return {
        "starlyn_pbs": starlyn_pbs,
        "tree_gifts": tree_gifts,
        "fish_family": fish_family,
        "extra_level_cap": max(0, _safe_int(fr.get("extra_level_cap"), 0)),
    }


def _parse_safari(member: dict) -> dict:
    fr = _as_dict(member.get("foraging"))
    sf = _as_dict(member.get("safari") if member.get("safari") is not None else fr.get("safari"))
    raw_tiers = sf.get("milestone_claimed_tiers")
    tiers: list = []
    if isinstance(raw_tiers, list):
        for item in raw_tiers:
            if isinstance(item, bool):
                continue
            if isinstance(item, (int, float)) and math.isfinite(item):
                tiers.append(int(item))
            elif isinstance(item, str) and item:
                tiers.append(item)
    return {
        "discovered_critters": _safe_str_list(sf.get("discovered_critters")),
        "discovered_sparkling_critters": _safe_str_list(sf.get("discovered_sparkling_critters")),
        "total_captured_sparkling_critters": max(0, _safe_int(sf.get("total_captured_sparkling_critters"), 0)),
        "milestone_claimed_tiers": tiers,
        "tickets": _safe_nonneg_int_dict(sf.get("tickets")),
        "biome_captures": _safe_nonneg_int_dict(sf.get("biome_captures")),
    }


_TROPHY_TIER_SUFFIXES = ("_bronze", "_silver", "_gold", "_diamond")


def _parse_fishing(member: dict) -> dict:
    tf_raw = _as_dict(member.get("trophy_fish"))
    counts: dict[str, int] = {}
    tiers: dict[str, dict[str, int]] = {}
    for k, v in tf_raw.items():
        sk = str(k)
        if sk in ("total_caught", "rewards", "last_caught"):
            continue
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
            continue
        cnt = max(0, int(v))
        matched_tier = next((suf for suf in _TROPHY_TIER_SUFFIXES if sk.endswith(suf)), None)
        if matched_tier is not None:
            fish_id = sk[: -len(matched_tier)]
            tier_name = matched_tier.lstrip("_")
            if fish_id:
                t_entry = tiers.setdefault(fish_id, {"bronze": 0, "silver": 0, "gold": 0, "diamond": 0})
                t_entry[tier_name] = cnt
        else:
            counts[sk] = cnt

    for fish_id, t_entry in tiers.items():
        if fish_id not in counts:
            counts[fish_id] = sum(t_entry.values())

    raw_rewards = tf_raw.get("rewards")
    rewards = (
        [r for r in raw_rewards if isinstance(r, (int, str)) and not isinstance(r, bool)]
        if isinstance(raw_rewards, list)
        else []
    )
    raw_last = tf_raw.get("last_caught")
    last_caught = str(raw_last) if isinstance(raw_last, str) and raw_last.strip() else None

    pstats = _as_dict(member.get("player_stats"))
    raw_fished = _as_dict(pstats.get("items_fished"))
    items_fished = {
        "total": max(0, _safe_int(raw_fished.get("total"), 0)),
        "normal": max(0, _safe_int(raw_fished.get("normal"), 0)),
        "treasure": max(0, _safe_int(raw_fished.get("treasure"), 0)),
        "large_treasure": max(0, _safe_int(raw_fished.get("large_treasure"), 0)),
        "trophy_fish": max(0, _safe_int(raw_fished.get("trophy_fish"), 0)),
        "trophy_frog": max(0, _safe_int(raw_fished.get("trophy_frog"), 0)),
    }
    treasure_raw = pstats.get("fishing_treasure_caught")
    if treasure_raw is None:
        treasure_raw = member.get("fishing_treasure_caught")
    return {
        "trophy_fish": {
            "total_caught": max(0, _safe_int(tf_raw.get("total_caught"), 0)),
            "counts": counts,
            "tiers": tiers,
            "rewards": rewards,
            "last_caught": last_caught,
        },
        "items_fished": items_fished,
        "fishing_treasure_caught": max(0, _safe_int(treasure_raw, 0)),
        "fishing_festival_sharks_killed": max(0, _safe_int(pstats.get("fishing_festival_sharks_killed"), 0)),
    }


def _parse_dungeon_rng_meter(dng_types: dict) -> dict[str, dict[str, dict]]:
    out: dict[str, dict[str, dict]] = {"catacombs": {}, "master_catacombs": {}}
    for dtype in ("catacombs", "master_catacombs"):
        raw_rm = _as_dict(_as_dict(dng_types.get(dtype)).get("rng_meter"))
        floors_map = _as_dict(raw_rm.get("floors")) if isinstance(raw_rm.get("floors"), dict) else raw_rm
        parsed: dict[str, dict] = {}
        for fk, fv in floors_map.items():
            fstr = str(fk).strip()
            if not fstr or fstr in ("selected_drop", "stored_xp", "xp", "meter_xp", "floors"):
                continue
            if isinstance(fv, dict):
                drop = fv.get("selected_drop")
                drop_str = str(drop).strip() if isinstance(drop, str) and drop.strip() else None
                xp_raw = fv.get("stored_xp", fv.get("xp", fv.get("meter_xp")))
                parsed[fstr] = {
                    "selected_drop": drop_str,
                    "stored_xp": max(0.0, _safe_float(xp_raw, 0.0)),
                }
            elif isinstance(fv, (int, float)) and not isinstance(fv, bool) and math.isfinite(fv):
                parsed[fstr] = {
                    "selected_drop": None,
                    "stored_xp": max(0.0, float(fv)),
                }
        out[dtype] = parsed
    return out


def _as_dict(val: object) -> dict:
    return val if isinstance(val, dict) else {}


def _safe_int(val: object, default: int | None = 0) -> int | None:
    if isinstance(val, bool) or val is None:
        return default
    if isinstance(val, int):
        return val
    try:
        num = float(val)
    except (TypeError, ValueError):
        return default
    if not math.isfinite(num):
        return default
    return int(num)


def _safe_float(val: object, default: float = 0.0) -> float:
    if isinstance(val, bool) or val is None:
        return default
    try:
        num = float(val)
    except (TypeError, ValueError):
        return default
    if not math.isfinite(num):
        return default
    return num


def _parse_tier_map(raw: dict, prefix: str) -> dict[str, int]:
    out: dict[str, int] = {}
    for idx in range(5):
        key = f"{prefix}{idx}"
        if key in raw and raw[key] is not None:
            val = raw[key]
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                out[f"T{idx + 1}"] = int(val)
    return out


def build_profile_detail(
    ign: str,
    uuid: str,
    profile_obj: dict,
    museum_resp: dict | None,
    garden_resp: dict | None,
    skills_res: dict,
    colls_res: dict,
    now_dt: datetime.datetime | None = None,
    pets_const: dict | None = None,
) -> dict:
    now = now_dt or datetime.datetime.now()
    pid = profile_obj.get("profile_id", "")
    pname = profile_obj.get("cute_name", "Unknown")
    raw_mode = str(profile_obj.get("game_mode") or "Normal").strip()
    mode = "Stranded" if raw_mode.lower() == "island" else (raw_mode or "Normal").title()
    member = (profile_obj.get("members") or {}).get(uuid) or {}

    # Timestamps
    prof_meta = member.get("profile") or {}
    last_save_ms = prof_meta.get("last_save") or member.get("last_save") or 0
    last_save_ts = int(last_save_ms / 1000) if last_save_ms > 10_000_000_000 else int(last_save_ms)

    # Economy (exact Purse + Bank, no Networth)
    curr = member.get("currencies") or {}
    purse = float(curr.get("coin_purse") if curr.get("coin_purse") is not None else (member.get("coin_purse") or 0))
    banking = profile_obj.get("banking") or {}
    banking_visible = "balance" in banking
    main_bank = float(banking.get("balance", 0) or 0)
    personal_bank = float(prof_meta.get("bank_account", 0) or 0)
    total_bank = main_bank + personal_bank

    # Skills
    pdata = member.get("player_data") or {}
    raw_exp = pdata.get("experience") or {}
    skills_visible = bool(raw_exp)
    skill_levels, skill_avg = compute_skill_levels(raw_exp, skills_res)

    # SkyBlock Level
    leveling_obj = _as_dict(member.get("leveling"))
    sb_xp = _safe_int(leveling_obj.get("experience"), 0)
    sb_level = round(sb_xp / 100.0, 2)
    highest_pet_score = _safe_int(leveling_obj.get("highest_pet_score"), None)
    raw_completed_tasks = leveling_obj.get("completed_tasks")
    completed_tasks = (
        [str(t) for t in raw_completed_tasks if isinstance(t, str)]
        if isinstance(raw_completed_tasks, list)
        else []
    )

    # Accessories / MP / Tuning
    acc = member.get("accessory_bag_storage") or {}
    mp = int(acc.get("highest_magical_power", 0) or 0)
    power = acc.get("selected_power") or "none"
    tuning_slot0 = (acc.get("tuning") or {}).get("slot_0") or {}
    tuning_spent = int(sum(v for v in tuning_slot0.values() if isinstance(v, (int, float))))

    # Dungeons
    dng = member.get("dungeons") or {}
    dng_types = dng.get("dungeon_types") or {}
    cata_obj = dng_types.get("catacombs") or {}
    mcata_obj = dng_types.get("master_catacombs") or {}
    cata_xp = float(cata_obj.get("experience", 0) or 0)
    cata_lvl = xp_to_level(cata_xp, CATA_XP, base_level=0)
    classes = {}
    for cname, cdata in (dng.get("player_classes") or {}).items():
        cxp = float((cdata or {}).get("experience", 0) or 0)
        classes[cname] = {"level": xp_to_level(cxp, CATA_XP, base_level=0), "xp": round(cxp, 1)}

    # Slayers
    slayer_obj = member.get("slayer") or {}
    slayer_bosses = slayer_obj.get("slayer_bosses") or {}
    slayers = {}
    for sname in ("zombie", "spider", "wolf", "enderman", "blaze", "vampire"):
        sdata = slayer_bosses.get(sname) or {}
        sxp = float(sdata.get("xp", 0) or 0)
        claimed = sdata.get("claimed_levels")
        slayers[sname] = {
            "level": xp_to_level(sxp, SLAYER_XP_MAP.get(sname, SLAYER_XP_DEFAULT), base_level=0),
            "xp": int(sxp),
            "kills_by_tier": _parse_tier_map(sdata, "boss_kills_tier_"),
            "attempts_by_tier": _parse_tier_map(sdata, "boss_attempts_tier_"),
            "claimed_levels": dict(claimed) if isinstance(claimed, dict) else {},
        }
    sq_raw = slayer_obj.get("slayer_quest")
    active_slayer_quest = (
        {
            "type": sq_raw.get("type"),
            "tier": _safe_int(sq_raw.get("tier"), 0),
            "start_timestamp": _safe_int(sq_raw.get("start_timestamp"), 0),
            "completion_state": _safe_int(sq_raw.get("completion_state"), 0),
        }
        if isinstance(sq_raw, dict) and sq_raw
        else None
    )

    # Skill Trees (HOTM & HOTF) & Forge
    hotm, hotf = parse_skill_tree(member)
    forge = parse_forge(member, hotm["tier"])

    # Inventories (pure-Python NBT)
    gear, inv_vis = parse_inventories(member)

    # Museum & Garden
    museum = parse_museum(museum_resp, uuid)
    garden = parse_garden(garden_resp, member)

    # Rift & Crimson Isle
    rift, crimson = parse_rift_and_crimson(member)
    glacite = _parse_glacite(member)
    foraging = _parse_foraging(member)
    safari = _parse_safari(member)
    fishing = _parse_fishing(member)
    dungeon_rng_meter = _parse_dungeon_rng_meter(dng_types)

    # Essence & Perks
    essence_balances: dict[str, int] = {}
    for ek, ev in _as_dict(curr.get("essence")).items():
        if isinstance(ev, dict):
            cur_v = ev.get("current")
            if isinstance(cur_v, (int, float)) and not isinstance(cur_v, bool) and math.isfinite(cur_v):
                essence_balances[str(ek)] = int(cur_v)
        elif isinstance(ev, (int, float)) and not isinstance(ev, bool) and math.isfinite(ev):
            essence_balances[str(ek)] = int(ev)
    essence_perks = {
        str(pk): int(pv)
        for pk, pv in _as_dict(pdata.get("perks")).items()
        if isinstance(pv, (int, float)) and not isinstance(pv, bool) and math.isfinite(pv)
    }

    # Bestiary
    bestiary_raw = _as_dict(member.get("bestiary"))
    bestiary_kills = {
        str(bk): max(0, int(bv))
        for bk, bv in _as_dict(bestiary_raw.get("kills")).items()
        if isinstance(bv, (int, float)) and not isinstance(bv, bool) and math.isfinite(bv)
    }
    bestiary_deaths = {
        str(bk): int(bv)
        for bk, bv in _as_dict(bestiary_raw.get("deaths")).items()
        if isinstance(bv, (int, float)) and not isinstance(bv, bool) and math.isfinite(bv)
    }
    bestiary_milestone = dict(_as_dict(bestiary_raw.get("milestone")))

    # Pets
    if pets_const is None:
        pets_const, _ = sb_pets.load_pet_leveling_constants(cache_dir=CACHE_DIR, allow_network=False)
    pets_data = _as_dict(member.get("pets_data"))
    raw_pets_candidate = pets_data.get("pets") or member.get("pets") or []
    pets_raw = [p for p in raw_pets_candidate if isinstance(p, dict)] if isinstance(raw_pets_candidate, list) else []
    active_pet_obj = next((p for p in pets_raw if p.get("active")), None)
    active_pet = (
        f"{str(active_pet_obj.get('tier', '')).title()} {str(active_pet_obj.get('type', '?')).replace('_', ' ').title()}"
        + (f" ({active_pet_obj.get('heldItem')})" if active_pet_obj.get("heldItem") else "")
        if active_pet_obj
        else "None"
    )
    pets_list = []
    for p in pets_raw:
        p_exp = round(_safe_float(p.get("exp"), 0.0), 1)
        p_lvl, p_max_lvl = sb_pets.compute_pet_level(p.get("type"), p.get("tier"), p_exp, pets_const)
        pets_list.append({
            "type": p.get("type"),
            "tier": p.get("tier"),
            "exp": p_exp,
            "heldItem": p.get("heldItem"),
            "active": bool(p.get("active")),
            "level": p_lvl,
            "max_level": p_max_lvl,
            "candyUsed": _safe_int(p.get("candyUsed"), 0),
            "skin": p.get("skin"),
        })
    pet_score_info = sb_pets.compute_pet_score(pets_list, pets_const)
    pet_care = pets_data.get("pet_care") if isinstance(pets_data.get("pet_care"), dict) else {}
    raw_sacrificed = pet_care.get("pet_types_sacrificed")
    sacrificed_pets = (
        [str(s) for s in raw_sacrificed if isinstance(s, str) and s.strip()]
        if isinstance(raw_sacrificed, (list, tuple, set))
        else []
    )
    pstats_pets = (member.get("player_stats") or {}).get("pets")
    pet_milestones = dict(pstats_pets.get("milestone") or {}) if isinstance(pstats_pets, dict) and isinstance(pstats_pets.get("milestone"), dict) else {}

    # Minions & Collections
    minions = parse_minions(pdata.get("crafted_generators") or [])
    raw_colls = member.get("collection") or {}
    colls_visible = bool(raw_colls)
    collections = compute_collection_tiers(raw_colls, colls_res)

    # Misc (Fairy Souls, Chocolate Factory, Hunting Attributes/Shards, Cookie)
    fairy_souls = int((member.get("fairy_soul") or {}).get("total_collected", 0) or 0)
    cf = (member.get("events") or {}).get("easter") or {}
    cf_rabbits = sum(1 for k, v in (cf.get("rabbits") or {}).items() if isinstance(v, int) and v > 0)
    cookie_buff = bool(prof_meta.get("cookie_buff_active", False))
    attrs = (member.get("attributes") or {}).get("stacks") or {}
    shards = ((member.get("shards") or {}).get("owned") or [])
    abiphone_data = (member.get("nether_island_player_data") or {}).get("abiphone") or {}
    raw_contacts = abiphone_data.get("active_contacts")
    if isinstance(raw_contacts, (list, tuple, set)):
        abiphone_active_contacts = [str(x) for x in raw_contacts if isinstance(x, str) and x]
        abiphone_contacts = len(raw_contacts)
    elif isinstance(raw_contacts, dict):
        abiphone_active_contacts = [str(k) for k in raw_contacts.keys()]
        abiphone_contacts = len(raw_contacts)
    else:
        abiphone_active_contacts = []
        abiphone_contacts = max(0, _safe_int(raw_contacts, 0))

    api_vis = {
        "skills": skills_visible,
        "inventories": inv_vis["inventories"],
        "collections": colls_visible,
        "vault": inv_vis["vault"],
        "banking": banking_visible,
        "museum": museum["enabled"],
    }

    return {
        "meta": {
            "ign": ign,
            "uuid": uuid,
            "profile_id": pid,
            "profile_name": pname,
            "mode": mode,
            "synced_at": now.strftime("%Y-%m-%d %H:%M"),
            "synced_at_ts": int(now.timestamp()),
            "last_save_ts": last_save_ts,
            "api_visibility": api_vis,
        },
        "economy": {
            "purse": round(purse, 2),
            "main_bank": round(main_bank, 2),
            "personal_bank": round(personal_bank, 2),
            "total_bank": round(total_bank, 2),
            "total_cash": round(purse + total_bank, 2),
        },
        "leveling": {
            "sb_level": sb_level,
            "sb_xp": sb_xp,
            "skill_avg": skill_avg,
            "skills": skill_levels,
            "highest_pet_score": highest_pet_score,
            "completed_tasks": completed_tasks,
        },
        "combat": {
            "mp": mp,
            "selected_power": power,
            "unlocked_powers": acc.get("unlocked_powers") or [],
            "tuning_slot0": tuning_slot0,
            "tuning_spent": tuning_spent,
            "tuning_max": mp // 10,
            "catacombs_level": cata_lvl,
            "catacombs_xp": round(cata_xp, 1),
            "selected_dungeon_class": dng.get("selected_dungeon_class"),
            "dungeon_secrets": _safe_int(dng.get("secrets"), 0),
            "classes": classes,
            "floor_completions": cata_obj.get("tier_completions") or {},
            "fastest_time_s_plus": cata_obj.get("fastest_time_s_plus") or {},
            "best_score": cata_obj.get("best_score") or {},
            "master_catacombs": {
                "floor_completions": mcata_obj.get("tier_completions") or {},
                "fastest_time_s_plus": mcata_obj.get("fastest_time_s_plus") or {},
                "best_score": mcata_obj.get("best_score") or {},
            },
            "dungeons": {
                "rng_meter": dungeon_rng_meter,
            },
            "slayers": slayers,
            "active_slayer_quest": active_slayer_quest,
        },
        "essence": {
            "balances": essence_balances,
            "perks": essence_perks,
        },
        "bestiary": {
            "kills": bestiary_kills,
            "deaths": bestiary_deaths,
            "total_kills": sum(bestiary_kills.values()),
            "families_count": sum(1 for v in bestiary_kills.values() if v > 0),
            "milestone": bestiary_milestone,
        },
        "hotm": hotm,
        "hotf": hotf,
        "glacite": glacite,
        "foraging": foraging,
        "safari": safari,
        "fishing": fishing,
        "forge": forge,
        "gear": gear,
        "museum": museum,
        "garden": garden,
        "rift": rift,
        "crimson": crimson,
        "pets": {
            "active": active_pet,
            "count": len(pets_list),
            "list": pets_list,
            "pet_score": pet_score_info["pet_score"],
            "pet_score_mf": pet_score_info["magic_find"],
            "pet_score_sb_xp": pet_score_info["sb_xp"],
            "unique_pets": pet_score_info["unique_pets"],
            "max_level_pets": pet_score_info["max_level_pets"],
            "sacrificed_pets": sacrificed_pets,
            "pet_milestones": pet_milestones,
        },
        "minions": minions,
        "collections": collections,
        "misc": {
            "fairy_souls": fairy_souls,
            "cookie_buff": cookie_buff,
            "chocolate_prestige": int(cf.get("chocolate_level", 0) or 0),
            "chocolate_rabbits": cf_rabbits,
            "attributes_count": len(attrs),
            "shards_count": len(shards),
            "abiphone_contacts": abiphone_contacts,
            "abiphone_active_contacts": abiphone_active_contacts,
        },
    }


def extract_existing_deltas(
    state_path: Path, api_ts_sec: int | None, synced_at_ts: int | None = None
) -> list[str]:
    if not state_path.exists():
        return []
    text = state_path.read_text(encoding="utf-8", errors="replace")
    m = re.search(r"## Session Delta[^\n]*\n(.*?)(?=\n## |\Z)", text, re.S)
    if not m:
        return []
    cutoff_ts = api_ts_sec if api_ts_sec else synced_at_ts
    kept = []
    for raw in m.group(1).splitlines():
        line = raw.strip()
        if not line.startswith("- "):
            continue
        ts_m = re.match(r"-\s*\[(\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2})\]", line)
        if ts_m and cutoff_ts:
            try:
                dt = datetime.datetime.strptime(ts_m.group(1), "%Y-%m-%d %H:%M")
                if dt.timestamp() <= cutoff_ts:
                    continue
            except ValueError:
                pass
        kept.append(line)
    return kept


def _format_duration_compact(seconds: float) -> str:
    total_secs = max(0, int(seconds))
    if total_secs >= 86400:
        return f"{total_secs // 86400}d {(total_secs % 86400) // 3600}h"
    if total_secs >= 3600:
        return f"{total_secs // 3600}h {(total_secs % 3600) // 60}m"
    return f"{max(1, total_secs // 60)}m"


def _format_dailies_line(daily_summary: dict, now_dt: datetime.datetime) -> str:
    now_utc = (
        now_dt.astimezone(datetime.timezone.utc)
        if now_dt.tzinfo
        else now_dt.astimezone().astimezone(datetime.timezone.utc)
    )
    utc_day = str(daily_summary.get("utc_day") or now_utc.strftime("%Y-%m-%d"))
    reset_in_str = daily_summary.get("reset_in_str")
    if not reset_in_str:
        next_reset = (
            datetime.datetime(now_utc.year, now_utc.month, now_utc.day, tzinfo=datetime.timezone.utc)
            + datetime.timedelta(days=1)
        )
        mins = max(0, int((next_reset - now_utc).total_seconds() // 60))
        reset_in_str = f"{mins // 60}h {mins % 60}m"
    comms = int(daily_summary.get("hotm_commissions", 0) or 0)
    starlyn = int(daily_summary.get("hotf_starlyn_daily", 0) or 0)
    exps = int(daily_summary.get("experiments_superpairs", 0) or 0)
    rift = int(daily_summary.get("rift_infusions", 0) or 0)
    free_rift = int(daily_summary.get("rift_free_charges", 0) or 0)
    free_rift_part = f" ({free_rift} free)" if free_rift > 0 else ""
    et_day = daily_summary.get("et_day")
    et_reset = daily_summary.get("et_reset_in_str")
    et_part = f" | ET {et_day}, reset in {et_reset}" if (et_day and et_reset) else ""
    return (
        f"- **Dailies (UTC {utc_day}, reset in {reset_in_str}{et_part}):** "
        f"HOTM Comms {comms}/4 | HOTF Starlyn {starlyn}/3 | Experiments {exps}/1 | Rift Infusions {rift} used{free_rift_part}"
    )


def _local_mods_counts(local_mods: dict) -> tuple[int, int]:
    raw_minions = local_mods.get("placed_minions")
    placed_minions = len(raw_minions) if isinstance(raw_minions, (list, tuple, set, dict)) else int(raw_minions or 0)
    kings_raw = local_mods.get("kings_met")
    kings_met = int(kings_raw) if kings_raw is not None else len(local_mods.get("kings_talked_to") or [])
    return placed_minions, kings_met


def _format_local_mods_line(local_mods: dict, now_dt: datetime.datetime) -> str:
    placed_minions, kings_met = _local_mods_counts(local_mods)
    bz = local_mods.get("bazaar_orders") or {}
    bz_buy = int(bz.get("buy_count", 0) or 0)
    bz_sell = int(bz.get("sell_count", 0) or 0)
    if bz_buy == 0 and bz_sell == 0:
        mg = local_mods.get("marketguard") or {}
        for o in mg.get("pending_bazaar_orders") or []:
            if not isinstance(o, dict):
                continue
            kind = str(o.get("kind") or "").upper()
            if "BUY" in kind:
                bz_buy += 1
            elif "SELL" in kind:
                bz_sell += 1
    croesus_unopened = local_mods.get("croesus_unopened") or []
    croesus_suffix = f" | Croesus: {len(croesus_unopened)} unopened" if croesus_unopened else ""
    chests_items = int(
        local_mods.get("island_chests_total_items")
        if local_mods.get("island_chests_total_items") is not None
        else (local_mods.get("island_chests_count") or 0)
    )
    effects = local_mods.get("effects") or {}
    now_ms = int(now_dt.timestamp() * 1000)
    cookie_exp = effects.get("boosterCookieExpireTime") or 0
    cookie_str = (
        f"Cookie {_format_duration_compact((cookie_exp - now_ms) / 1000)}"
        if isinstance(cookie_exp, (int, float)) and cookie_exp > now_ms
        else "Cookie OFF"
    )
    god_dur = effects.get("godPotionDuration") or 0
    god_str = (
        f"GodPot {_format_duration_compact(god_dur / 1000)}"
        if isinstance(god_dur, (int, float)) and god_dur > 0
        else "GodPot OFF"
    )
    return (
        f"- **Local Mods:** Placed Minions {placed_minions} | Kings {kings_met}/7 | "
        f"BZ Orders {bz_buy}/{bz_sell} | Island Chests {chests_items} items | {cookie_str}/{god_str}{croesus_suffix}"
    )


def _all_owned_items(gear: dict) -> list[dict]:
    items: list[dict] = []
    for key in (
        "talisman_bag",
        "inventory",
        "ender_chest",
        "personal_vault",
        "wardrobe",
        "equipment_wardrobe",
        "armor",
        "equipment",
    ):
        items.extend(it for it in (gear.get(key) or []) if isinstance(it, dict))
    for bp_items in (gear.get("backpacks") or {}).values():
        items.extend(it for it in (bp_items or []) if isinstance(it, dict))
    return items


def render_state_md(
    detail: dict,
    deltas: list[str] | None = None,
    now_dt: datetime.datetime | None = None,
    daily_summary: dict | None = None,
    local_mods: dict | None = None,
) -> str:
    now = now_dt or datetime.datetime.now()
    meta = detail["meta"]
    eco = detail["economy"]
    lvl = detail["leveling"]
    cbt = detail["combat"]
    hotm = detail["hotm"]
    hotf = detail["hotf"]
    forge = detail.get("forge") or {"unlocked_slots": 0, "active_count": 0, "ready_count": 0, "slots": []}
    gear = detail["gear"]
    mus = detail["museum"]
    gdn = detail["garden"]
    rft = detail["rift"]
    crm = detail["crimson"]
    pets = detail["pets"]
    mns = detail["minions"]
    misc = detail["misc"]

    api_ts = meta.get("last_save_ts") or 0
    if api_ts > 0:
        api_dt = datetime.datetime.fromtimestamp(api_ts)
        age_min = max(0, int((now.timestamp() - api_ts) / 60))
        synced_str = f"{meta['synced_at']} | **API Saved:** {api_dt.strftime('%Y-%m-%d %H:%M')} (~{age_min}m ago)"
    else:
        synced_str = f"{meta['synced_at']} (Hypixel API v2)"

    vis = meta["api_visibility"]
    vis_str = ", ".join(f"{k}={'ON' if v else 'OFF'}" for k, v in vis.items())

    skills_str = ", ".join(
        f"{k.title()}:{v['level']}" for k, v in sorted(lvl["skills"].items()) if k not in COSMETIC_SKILLS
    )
    slayer_str = ", ".join(
        f"{k[:3].title()}:{cbt['slayers'][k]['level']}" for k in ("zombie", "spider", "wolf", "enderman", "blaze", "vampire")
    )

    # Compact gear highlights
    armor_str = ", ".join(format_item_brief(x) for x in reversed(gear["armor"])) or "None"
    equip_str = ", ".join(format_item_brief(x) for x in gear["equipment"]) or "None"
    inv_top = ", ".join(format_item_brief(x) for x in gear["inventory"][:8]) or "None"
    if len(gear["inventory"]) > 8:
        inv_top += f" (+{len(gear['inventory']) - 8} more)"

    # Auto Gap Flags (deterministic)
    gaps = []
    off_apis = [k for k, v in vis.items() if not v]
    if off_apis:
        gaps.append(f"**API OFF ({', '.join(off_apis)}):** Enable in SkyBlock Settings (Banking is in Island Settings).")
    if cbt["mp"] < 250:
        gaps.append(f"**Low Accessory Power ({cbt['mp']} MP, {cbt['selected_power']}):** High-ROI damage/stat upgrade.")
    if cbt["tuning_max"] > cbt["tuning_spent"]:
        gaps.append(f"**Unspent Tuning ({cbt['tuning_max'] - cbt['tuning_spent']} pts unused):** Visit Maxwell in Hub.")
    skills_map = lvl.get("skills") or {}
    skills_known = bool(vis.get("skills"))
    combat_ok_for_cata = not skills_known or "combat" not in skills_map or int(skills_map["combat"].get("level", 0) or 0) >= 15
    ench_ok_for_exp = not skills_known or "enchanting" not in skills_map or int(skills_map["enchanting"].get("level", 0) or 0) >= 10

    if misc["fairy_souls"] < 100:
        gaps.append(f"**Low Fairy Souls ({misc['fairy_souls']}):** Free SkyBlock XP + Backpack slots.")
    if cbt["catacombs_level"] == 0 and combat_ok_for_cata:
        gaps.append("**Catacombs 0:** Dungeons untouched.")
    if cbt["slayers"]["zombie"]["level"] < 3:
        gaps.append("**Zombie Slayer < 3:** Zombie 3 unlocks Maddox Batphone.")
    if mns["next_slot_at"]:
        gaps.append(f"**Minions ({mns['unique_crafted']} unique):** {mns['to_next_slot']} more crafts -> next Minion Slot ({mns['next_slot_at']}).")
    hotm_comms_done = daily_summary is not None and int(daily_summary.get("hotm_commissions", 0) or 0) >= 4
    if hotm["tier"] > 0 and hotm["tier"] < 7 and not hotm_comms_done:
        gaps.append(f"**HOTM {hotm['tier']}:** Keep doing 4 Daily Commissions to reach HOTM 7.")
    unlocked_forge = int(forge.get("unlocked_slots", 0) or 0)
    active_forge = int(forge.get("active_count", 0) or 0)
    ready_forge = int(forge.get("ready_count", 0) or 0)
    if unlocked_forge > 0 and (ready_forge > 0 or active_forge < unlocked_forge):
        if ready_forge > 0 and active_forge < unlocked_forge:
            gaps.append(
                f"**Forge ({active_forge}/{unlocked_forge} active, {ready_forge} ready):** "
                f"Claim finished item(s) and fill {unlocked_forge - active_forge} idle slot(s)."
            )
        elif ready_forge > 0:
            gaps.append(f"**Forge ({ready_forge} ready):** Claim finished item(s) in Dwarven Mines Forge.")
        else:
            gaps.append(
                f"**Forge ({active_forge}/{unlocked_forge} active):** "
                f"{unlocked_forge - active_forge} idle slot(s) available."
            )
    if daily_summary is not None and int(daily_summary.get("experiments_superpairs", 0) or 0) == 0 and ench_ok_for_exp:
        gaps.append("**Experimentation Table (0/1 today):** Claim daily Superpairs for Enchanting XP & T7 books.")
    if local_mods is not None:
        _, kings_met = _local_mods_counts(local_mods)
        has_king_talisman = any(
            str(it.get("id") or "").upper() == "KING_TALISMAN"
            for it in _all_owned_items(gear)
        )
        if kings_met < 7 and not has_king_talisman:
            gaps.append(f"**King Talisman ({kings_met}/7 Kings met):** Talk to remaining Kings in Dwarven Mines Royal Palace.")
        croesus_unopened = local_mods.get("croesus_unopened") or []
        if croesus_unopened:
            has_kuudra = any(str(r.get("floor") or "").strip().upper().startswith("T") for r in croesus_unopened)
            has_dungeon = any(not str(r.get("floor") or "").strip().upper().startswith("T") for r in croesus_unopened)
            if has_kuudra and has_dungeon:
                chest_kind = "dungeon/Kuudra"
            elif has_kuudra:
                chest_kind = "Kuudra"
            else:
                chest_kind = "dungeon"
            claim_loc = "Croesus (Dungeon Hub / Forgotten Skull)" if has_kuudra else "Dungeon Hub"
            floors = ", ".join(str(r.get("floor") or "?") for r in croesus_unopened[:5])
            gaps.append(
                f"**Croesus ({len(croesus_unopened)} unopened {chest_kind} chest(s): {floors}):** "
                f"Claim in {claim_loc} before {CROESUS_WINDOW_HOURS}h expiry!"
            )

    delta_block = "\n".join(deltas) if deltas else "_None_"
    mus_str = f"ON ({mus['items_count']} items, {fmt_num(mus['value'])} val)" if mus["enabled"] else "OFF"
    gdn_brass = gdn.get("brass", gdn.get("copper", 0))
    gdn_str = f"Lv {gdn['level']} (Brass {fmt_num(gdn_brass)}, Visitors {gdn.get('visitors_served', 0)}, Plots {gdn.get('unlocked_plots', 0)})" if gdn["enabled"] else "Locked/Empty"
    forge_suffix = (
        f" | Forge: {active_forge}/{unlocked_forge} active ({ready_forge} ready)"
        if unlocked_forge > 0
        else ""
    )

    pet_score_val = int(pets.get("pet_score", 0) or 0)
    pet_score_mf = int(pets.get("pet_score_mf", 0) or 0)
    pet_score_suffix = (
        f" | Pet Score {pet_score_val} (+{pet_score_mf} MF)"
        if pet_score_val > 0
        else ""
    )

    bestiary = detail.get("bestiary") or {}
    essence = detail.get("essence") or {}
    best_kills = int(bestiary.get("total_kills", 0) or 0)
    best_fams = int(bestiary.get("families_count", 0) or 0)
    ess_balances = {
        k: int(v)
        for k, v in (essence.get("balances") or {}).items()
        if isinstance(v, (int, float)) and not isinstance(v, bool) and int(v) > 0
    }
    best_ess_parts = []
    if best_kills > 0:
        best_ess_parts.append(f"Bestiary {fmt_num(best_kills)} kills ({best_fams} mobs)")
    if ess_balances:
        top_ess = sorted(ess_balances.items(), key=lambda kv: (-kv[1], kv[0]))[:4]
        ess_str = ", ".join(f"{k.title()} {fmt_num(v)}" for k, v in top_ess)
        best_ess_parts.append(f"Essence: {ess_str}")

    extra_lines = []
    if best_ess_parts:
        extra_lines.append(f"- **Bestiary & Essence:** {' | '.join(best_ess_parts)}")
    if daily_summary is not None:
        extra_lines.append(_format_dailies_line(daily_summary, now))
    if local_mods is not None:
        extra_lines.append(_format_local_mods_line(local_mods, now))
    extra_block = ("\n" + "\n".join(extra_lines)) if extra_lines else ""

    return f"""# Player State: {meta['ign']} ({meta['mode']} / {meta['profile_name']})

- **Source:** Official Hypixel API v2 | **Synced:** {synced_str}
- **API Visibility:** {vis_str}
- **SB Level:** {lvl['sb_level']} | **Skill Avg:** {lvl['skill_avg']} | **Cookie:** {misc['cookie_buff']}
- **Economy (Cash):** Purse {fmt_num(eco['purse'])} | Bank {fmt_num(eco['total_bank'])} | **Total Cash {fmt_num(eco['total_cash'])}**
- **Skills:** {skills_str}
- **Combat:** MP {cbt['mp']} ({cbt['selected_power']}, tuning {cbt['tuning_spent']}/{cbt['tuning_max']}) | Cata {cbt['catacombs_level']} | Slayers: {slayer_str}
- **HOTM:** Tier {hotm['tier']} ({fmt_num(hotm['xp'])} XP, Ability: {hotm['selected_ability']}, {len(hotm['nodes'])} perks) | Powder (avail/tot): Mithril {fmt_num(hotm['mithril_powder']['available'])}/{fmt_num(hotm['mithril_powder']['total'])}, Gemstone {fmt_num(hotm['gemstone_powder']['available'])}/{fmt_num(hotm['gemstone_powder']['total'])}, Glacite {fmt_num(hotm['glacite_powder']['available'])}/{fmt_num(hotm['glacite_powder']['total'])}{forge_suffix}
- **HOTF:** Tier {hotf['tier']} ({fmt_num(hotf['xp'])} XP, {len(hotf['nodes'])} perks) | Whispers (avail/tot): Forest {fmt_num(hotf['forest_whispers']['available'])}/{fmt_num(hotf['forest_whispers']['total'])}, Desert {fmt_num(hotf['desert_whispers']['available'])}/{fmt_num(hotf['desert_whispers']['total'])}
- **World:** Garden {gdn_str} | Rift {rft['timecharms']} Timecharms / {rft['enigma_souls']} Enigma / {fmt_num(rft['motes'])} Motes | Crimson {crm['faction']} (M:{crm['mage_rep']}/B:{crm['barbarian_rep']}, TF:{crm['trophy_fish_unique']})
- **Museum:** {mus_str} | **Pets:** Active {pets['active']} ({pets['count']} total){pet_score_suffix}
- **Misc:** Minions {mns['unique_crafted']} | Fairy Souls {misc['fairy_souls']} | Colls {len(detail['collections'])} | CF P{misc['chocolate_prestige']} ({misc['chocolate_rabbits']} rabbits) | Attrs {misc['attributes_count']} / Shards {misc['shards_count']}{extra_block}

## Active Gear Summary _(run `python tools/sb_inspect.py <section>` for full enchants/perks/chests/museum)_
- **Armor:** {armor_str}
- **Equipment:** {equip_str}
- **Hotbar/Inv:** {inv_top}
- **Storage Counts:** Accessories {len(gear['talisman_bag'])} | Wardrobe {len(gear['wardrobe'])} | Enderchest {len(gear['ender_chest'])} | Vault {len(gear['personal_vault'])} | Backpacks {len(gear['backpacks'])}

## Auto Gap Flags
""" + ("\n".join(f"- {g}" for g in gaps) if gaps else "- None") + f"""

## Session Delta (Overrides older API Snapshot)
{delta_block}
"""


def _sync_local_telemetry(
    cfg: dict,
    uuid: str,
    profile_name: str,
    detail: dict | None = None,
) -> tuple[dict, dict, dict | None]:
    instance_dir = mc_local.get_mc_instance_dir(cfg)
    conn = sb_ledger.init_db(DB_PATH)
    try:
        if instance_dir is not None:
            bf = mc_local.backfill_logs(conn, instance_dir, default_profile=profile_name)
            profile_id = str(
                ((detail or {}).get("meta") or {}).get("profile_id")
                or cfg.get("profile_id")
                or ""
            )
            local_mods = mc_local.read_all_local_snapshots(
                instance_dir, uuid, profile_name, conn=conn, profile_id=profile_id
            )
        else:
            bf = {"files_scanned": 0, "events_added": 0, "errors": ["mc_instance_dir not configured"]}
            local_mods = None
        if detail is not None:
            sb_ledger.record_snapshot(conn, profile_name, detail)
        daily_summary = sb_ledger.get_daily_summary(conn, profile_name)
    finally:
        conn.close()
    return bf, daily_summary, local_mods


def fetch_target_profile(
    ign: str,
    uuid: str,
    cfg: dict,
    *,
    profile_override: str | None = None,
    ign_override: str | None = None,
    headers: dict | None = None,
    fetcher=None,
) -> dict:
    """Fetch the active SkyBlock profile, preferring lightweight single-profile endpoint when pinned."""
    fetch = fetcher or fetch_json
    pinned_pid = str(cfg.get("profile_id") or "").strip()
    pinned_pname = str(cfg.get("profile_name") or "").strip()
    cfg_ign = str(cfg.get("ign") or "").strip()
    cfg_uuid = str(cfg.get("uuid") or "").strip()
    ign_matches = (not ign_override) or (bool(cfg_ign) and ign_override.lower() == cfg_ign.lower())
    uuid_matches = (not cfg_uuid) or (cfg_uuid.lower().replace("-", "") == uuid.lower().replace("-", ""))

    if pinned_pid and not profile_override and ign_matches and uuid_matches:
        try:
            quoted_pid = urllib.parse.quote(pinned_pid, safe="")
            single_resp = fetch(
                f"https://api.hypixel.net/v2/skyblock/profile?profile={quoted_pid}",
                headers=headers,
            )
        except urllib.error.HTTPError as e:
            if e.code in (401, 403, 429):
                raise
            single_resp = None
        except Exception:
            single_resp = None

        if isinstance(single_resp, dict) and single_resp.get("success") and isinstance(single_resp.get("profile"), dict):
            prof = single_resp["profile"]
            members = prof.get("members") or {}
            if uuid in members:
                cute_name = str(prof.get("cute_name") or "").strip()
                prof_id = str(prof.get("profile_id") or "").strip()
                if not cute_name and pinned_pname and pinned_pname.lower() != "unknown":
                    prof = dict(prof)
                    prof["cute_name"] = pinned_pname
                    cute_name = pinned_pname
                if not prof_id:
                    prof = dict(prof)
                    prof["profile_id"] = pinned_pid
                if cute_name:
                    return prof

    prof_resp = fetch(f"https://api.hypixel.net/v2/skyblock/profiles?uuid={uuid}", headers=headers)
    if not prof_resp.get("success"):
        raise RuntimeError(f"Hypixel API trả về lỗi: {prof_resp.get('cause')}")

    profiles = prof_resp.get("profiles") or []
    if not profiles:
        raise RuntimeError(f"Không tìm thấy SkyBlock profile nào cho {ign}.")

    target_pname = profile_override or (cfg.get("profile_name") if ign_matches else None)
    chosen = None
    if target_pname:
        chosen = next((p for p in profiles if str(p.get("cute_name", "")).lower() == str(target_pname).lower()), None)
    if not chosen:
        chosen = next((p for p in profiles if p.get("selected")), profiles[0])
    return chosen


def _norm_id(val: object) -> str:
    return str(val or "").strip().lower().replace("-", "")


def _finite_num(val: object) -> float | None:
    if isinstance(val, bool) or val is None:
        return None
    try:
        num = float(val)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(num):
        return None
    return num


def _num_delta(old_val: object, new_val: object, *, tol: float = 1e-6) -> dict | None:
    old_f = _finite_num(old_val)
    new_f = _finite_num(new_val)
    if old_f is None or new_f is None:
        return None
    delta = new_f - old_f
    if abs(delta) <= tol:
        return None
    if isinstance(old_val, int) and isinstance(new_val, int) and not isinstance(old_val, bool) and not isinstance(new_val, bool):
        return {"old": old_val, "new": new_val, "delta": new_val - old_val}
    return {"old": round(old_f, 4), "new": round(new_f, 4), "delta": round(delta, 4)}


def _backup_prev_detail(
    detail_path: Path = DETAIL_PATH,
    prev_path: Path = PREV_DETAIL_PATH,
) -> dict | None:
    """Persist old valid DETAIL_PATH to PREV_DETAIL_PATH before overwriting; never clobber with corrupt data."""
    if detail_path.is_file():
        tmp_path: Path | None = None
        try:
            loaded = json.loads(detail_path.read_text(encoding="utf-8", errors="replace"))
            if isinstance(loaded, dict):
                prev_path.parent.mkdir(parents=True, exist_ok=True)
                with tempfile.NamedTemporaryFile(
                    mode="w",
                    encoding="utf-8",
                    dir=prev_path.parent,
                    prefix=prev_path.name + ".",
                    suffix=".tmp",
                    delete=False,
                ) as tf:
                    tmp_path = Path(tf.name)
                    tf.write(json.dumps(loaded, indent=2, ensure_ascii=False))
                os.replace(tmp_path, prev_path)
                tmp_path = None
                return loaded
        except (OSError, json.JSONDecodeError, ValueError):
            pass
        finally:
            if tmp_path is not None:
                try:
                    tmp_path.unlink()
                except OSError:
                    pass
    if prev_path.is_file():
        try:
            loaded_prev = json.loads(prev_path.read_text(encoding="utf-8", errors="replace"))
            if isinstance(loaded_prev, dict):
                return loaded_prev
        except (OSError, json.JSONDecodeError, ValueError):
            pass
    return None


def _garden_brass_val(garden_obj: dict) -> object:
    if not garden_obj:
        return None
    if "brass" in garden_obj and garden_obj.get("brass") is not None:
        return garden_obj.get("brass")
    return garden_obj.get("copper")


def _count_unique_str_list(val: object) -> int | None:
    if not isinstance(val, list):
        return None
    return len({s.strip() for s in val if isinstance(s, str) and s.strip()})


def _sum_nonneg_int_dict(val: object) -> int | None:
    if not isinstance(val, dict):
        return None
    total = 0
    for v in val.values():
        if isinstance(v, bool) or v is None:
            continue
        if isinstance(v, (int, float)) and math.isfinite(v):
            total += max(0, int(v))
    return total


_TROPHY_FROG_TASK_IDS: frozenset[str] = frozenset({
    "COMMON_FROG",
    "LEAP_FROG",
    "WETLANDS_FROG",
    "REALITY_HOPPER",
    "EXPLODING_FROG",
    "BLESSED_FROG",
    "BULLFROG",
    "SEA_FROG",
    "CAVE_FROG",
    "HIGHLANDS_FROG",
    "TREE_FROG",
    "PUDDLE_JUMPER",
})
_TROPHY_FROG_TASK_TIERS: tuple[str, ...] = ("BRONZE", "SILVER", "GOLD", "DIAMOND")


def _count_unlocked_trophy_frogs(leveling_obj: dict) -> int | None:
    if not leveling_obj or "completed_tasks" not in leveling_obj:
        return None
    raw_tasks = leveling_obj.get("completed_tasks")
    if not isinstance(raw_tasks, list):
        return None
    unlocked: set[str] = set()
    for entry in raw_tasks:
        if not isinstance(entry, str):
            continue
        up = entry.strip().upper()
        if not up.startswith("TROPHY_"):
            continue
        for tier in _TROPHY_FROG_TASK_TIERS:
            suffix = f"_{tier}"
            if up.endswith(suffix):
                fid = up[len("TROPHY_") : -len(suffix)]
                if fid in _TROPHY_FROG_TASK_IDS:
                    unlocked.add(fid)
                break
    return len(unlocked)


def compute_sync_diff(prev_detail: dict | None, new_detail: dict | None) -> dict:
    """Compute a structured progression delta between two profile_detail snapshots."""
    if not isinstance(prev_detail, dict) or not isinstance(new_detail, dict):
        return {"ok": False, "reason": "no_previous_snapshot"}

    prev_meta = _as_dict(prev_detail.get("meta"))
    new_meta = _as_dict(new_detail.get("meta"))
    prev_uuid = _norm_id(prev_meta.get("uuid"))
    new_uuid = _norm_id(new_meta.get("uuid"))
    prev_pid = _norm_id(prev_meta.get("profile_id"))
    new_pid = _norm_id(new_meta.get("profile_id"))
    if not prev_uuid or not new_uuid or not prev_pid or not new_pid or prev_uuid != new_uuid or prev_pid != new_pid:
        return {
            "ok": False,
            "reason": "profile_mismatch",
            "prev_profile": prev_meta.get("profile_name"),
            "new_profile": new_meta.get("profile_name"),
        }

    prev_vis = _as_dict(prev_meta.get("api_visibility"))
    new_vis = _as_dict(new_meta.get("api_visibility"))
    has_vis_meta = bool(prev_vis or new_vis)
    skipped_sections: list[str] = []

    def _vis_both(key: str) -> bool:
        if not has_vis_meta:
            return True
        if prev_vis.get(key) is True and new_vis.get(key) is True:
            return True
        skipped_sections.append(key)
        return False

    changes: dict = {}

    prev_lvl = _as_dict(prev_detail.get("leveling"))
    new_lvl = _as_dict(new_detail.get("leveling"))
    prev_eco = _as_dict(prev_detail.get("economy"))
    new_eco = _as_dict(new_detail.get("economy"))
    prev_cbt = _as_dict(prev_detail.get("combat"))
    new_cbt = _as_dict(new_detail.get("combat"))
    prev_hotm = _as_dict(prev_detail.get("hotm"))
    new_hotm = _as_dict(new_detail.get("hotm"))
    prev_hotf = _as_dict(prev_detail.get("hotf"))
    new_hotf = _as_dict(new_detail.get("hotf"))
    prev_mns = _as_dict(prev_detail.get("minions"))
    new_mns = _as_dict(new_detail.get("minions"))
    prev_pets = _as_dict(prev_detail.get("pets"))
    new_pets = _as_dict(new_detail.get("pets"))
    prev_best = _as_dict(prev_detail.get("bestiary"))
    new_best = _as_dict(new_detail.get("bestiary"))
    prev_misc = _as_dict(prev_detail.get("misc"))
    new_misc = _as_dict(new_detail.get("misc"))
    prev_garden = _as_dict(prev_detail.get("garden"))
    new_garden = _as_dict(new_detail.get("garden"))
    prev_glacite = _as_dict(prev_detail.get("glacite"))
    new_glacite = _as_dict(new_detail.get("glacite"))
    prev_safari = _as_dict(prev_detail.get("safari"))
    new_safari = _as_dict(new_detail.get("safari"))
    prev_fishing = _as_dict(prev_detail.get("fishing"))
    new_fishing = _as_dict(new_detail.get("fishing"))
    prev_crimson = _as_dict(prev_detail.get("crimson"))
    new_crimson = _as_dict(new_detail.get("crimson"))
    prev_tf_block = _as_dict(prev_fishing.get("trophy_fish"))
    new_tf_block = _as_dict(new_fishing.get("trophy_fish"))
    prev_tf_total = (
        prev_tf_block.get("total_caught")
        if prev_tf_block.get("total_caught") is not None
        else prev_crimson.get("trophy_fish_total")
    )
    new_tf_total = (
        new_tf_block.get("total_caught")
        if new_tf_block.get("total_caught") is not None
        else new_crimson.get("trophy_fish_total")
    )
    prev_matriarch = _as_dict(prev_crimson.get("matriarch"))
    new_matriarch = _as_dict(new_crimson.get("matriarch"))

    skills_ok = _vis_both("skills")
    banking_ok = _vis_both("banking")
    colls_ok = _vis_both("collections")
    museum_ok = _vis_both("museum")

    scalar_specs: list[tuple[str, object, object]] = [
        ("sb_level", prev_lvl.get("sb_level"), new_lvl.get("sb_level")),
        ("sb_xp", prev_lvl.get("sb_xp"), new_lvl.get("sb_xp")),
        ("purse", prev_eco.get("purse"), new_eco.get("purse")),
        ("mp", prev_cbt.get("mp"), new_cbt.get("mp")),
        ("catacombs_level", prev_cbt.get("catacombs_level"), new_cbt.get("catacombs_level")),
        ("catacombs_xp", prev_cbt.get("catacombs_xp"), new_cbt.get("catacombs_xp")),
        ("dungeon_secrets", prev_cbt.get("dungeon_secrets"), new_cbt.get("dungeon_secrets")),
        ("hotm_tier", prev_hotm.get("tier"), new_hotm.get("tier")),
        ("hotm_xp", prev_hotm.get("xp"), new_hotm.get("xp")),
        ("hotf_tier", prev_hotf.get("tier"), new_hotf.get("tier")),
        ("hotf_xp", prev_hotf.get("xp"), new_hotf.get("xp")),
        ("minions_unique_crafted", prev_mns.get("unique_crafted"), new_mns.get("unique_crafted")),
        ("fairy_souls", prev_misc.get("fairy_souls"), new_misc.get("fairy_souls")),
        ("pets_count", prev_pets.get("count"), new_pets.get("count")),
        ("pet_score", prev_pets.get("pet_score"), new_pets.get("pet_score")),
        ("bestiary_kills", prev_best.get("total_kills"), new_best.get("total_kills")),
        ("bestiary_families", prev_best.get("families_count"), new_best.get("families_count")),
        ("garden_level", prev_garden.get("level"), new_garden.get("level")),
        ("garden_brass", _garden_brass_val(prev_garden), _garden_brass_val(new_garden)),
        ("garden_visitors_unique", prev_garden.get("unique_visitors"), new_garden.get("unique_visitors")),
        ("glacite_fossils_donated", _count_unique_str_list(prev_glacite.get("fossils_donated")), _count_unique_str_list(new_glacite.get("fossils_donated"))),
        ("glacite_corpses_total", _sum_nonneg_int_dict(prev_glacite.get("corpses_looted")), _sum_nonneg_int_dict(new_glacite.get("corpses_looted"))),
        ("safari_discovered", _count_unique_str_list(prev_safari.get("discovered_critters")), _count_unique_str_list(new_safari.get("discovered_critters"))),
        ("trophy_fish_total", prev_tf_total, new_tf_total),
        ("trophy_frogs_unlocked", _count_unlocked_trophy_frogs(prev_lvl), _count_unlocked_trophy_frogs(new_lvl)),
        ("crimson_dojo_score", prev_crimson.get("dojo_score"), new_crimson.get("dojo_score")),
        ("crimson_matriarch_pearls", prev_matriarch.get("pearls_collected"), new_matriarch.get("pearls_collected")),
    ]
    if skills_ok:
        scalar_specs.append(("skill_avg", prev_lvl.get("skill_avg"), new_lvl.get("skill_avg")))
    if banking_ok:
        scalar_specs.extend([
            ("total_bank", prev_eco.get("total_bank"), new_eco.get("total_bank")),
            ("total_cash", prev_eco.get("total_cash"), new_eco.get("total_cash")),
        ])
    prev_mus = _as_dict(prev_detail.get("museum"))
    new_mus = _as_dict(new_detail.get("museum"))
    if museum_ok and prev_mus.get("enabled") is True and new_mus.get("enabled") is True:
        scalar_specs.extend([
            ("museum_items", prev_mus.get("items_count"), new_mus.get("items_count")),
            ("museum_value", prev_mus.get("value"), new_mus.get("value")),
        ])

    for key, old_v, new_v in scalar_specs:
        d = _num_delta(old_v, new_v)
        if d is not None:
            changes[key] = d

    if skills_ok:
        prev_skills = _as_dict(prev_lvl.get("skills"))
        new_skills = _as_dict(new_lvl.get("skills"))
        skill_deltas: dict[str, dict] = {}
        for sk in sorted(set(prev_skills) | set(new_skills)):
            old_info = prev_skills.get(sk)
            new_info = new_skills.get(sk)
            old_l = old_info.get("level") if isinstance(old_info, dict) else old_info
            new_l = new_info.get("level") if isinstance(new_info, dict) else new_info
            d = _num_delta(old_l, new_l)
            if d is not None:
                skill_deltas[sk] = d
        if skill_deltas:
            changes["skills"] = skill_deltas

    prev_slayers = _as_dict(prev_cbt.get("slayers"))
    new_slayers = _as_dict(new_cbt.get("slayers"))
    slayer_deltas: dict[str, dict] = {}
    for sname in sorted(set(prev_slayers) | set(new_slayers)):
        old_s = _as_dict(prev_slayers.get(sname))
        new_s = _as_dict(new_slayers.get(sname))
        lvl_d = _num_delta(old_s.get("level"), new_s.get("level"))
        xp_d = _num_delta(old_s.get("xp"), new_s.get("xp"))
        if lvl_d is not None:
            entry = dict(lvl_d)
            if xp_d is not None:
                entry["xp_delta"] = xp_d["delta"]
            slayer_deltas[sname] = entry
        elif xp_d is not None:
            slayer_deltas[sname] = {"old": _safe_int(old_s.get("level"), 0), "new": _safe_int(new_s.get("level"), 0), "delta": 0, "xp_delta": xp_d["delta"]}
    if slayer_deltas:
        changes["slayers"] = slayer_deltas

    if colls_ok:
        prev_colls = _as_dict(prev_detail.get("collections"))
        new_colls = _as_dict(new_detail.get("collections"))
        coll_deltas: dict[str, dict] = {}
        for cid in sorted(set(prev_colls) | set(new_colls)):
            old_c = _as_dict(prev_colls.get(cid))
            new_c = _as_dict(new_colls.get(cid))
            if not old_c or not new_c:
                continue
            d = _num_delta(old_c.get("tier"), new_c.get("tier"))
            if d is not None:
                coll_deltas[cid] = {
                    "name": new_c.get("name") or old_c.get("name") or cid,
                    **d,
                }
        if coll_deltas:
            changes["collections"] = coll_deltas

    prev_ess = _as_dict(_as_dict(prev_detail.get("essence")).get("balances"))
    new_ess = _as_dict(_as_dict(new_detail.get("essence")).get("balances"))
    ess_deltas: dict[str, dict] = {}
    for ek in sorted(set(prev_ess) | set(new_ess)):
        d = _num_delta(prev_ess.get(ek, 0), new_ess.get(ek, 0))
        if d is not None:
            ess_deltas[ek] = d
    if ess_deltas:
        changes["essence"] = ess_deltas

    return {
        "ok": True,
        "profile_name": new_meta.get("profile_name") or prev_meta.get("profile_name") or "",
        "has_changes": bool(changes),
        "changes": changes,
        "skipped_sections": skipped_sections,
    }


def _fmt_signed(val: float) -> str:
    if isinstance(val, int) and not isinstance(val, bool):
        return f"+{val:,}" if val >= 0 else f"-{abs(val):,}"
    if float(val).is_integer():
        iv = int(val)
        return f"+{iv:,}" if iv >= 0 else f"-{abs(iv):,}"
    return f"{val:+.2f}"


def format_sync_diff(diff_res: dict) -> str:
    """Format compute_sync_diff output into compact human-readable progression lines."""
    if not isinstance(diff_res, dict) or not diff_res.get("ok"):
        reason = (diff_res or {}).get("reason", "unavailable")
        if reason == "profile_mismatch":
            return (
                f"Sync Diff: unavailable (profile mismatch: "
                f"{diff_res.get('prev_profile') or '?'} -> {diff_res.get('new_profile') or '?'})"
            )
        return f"Sync Diff: unavailable ({reason})"

    skipped = diff_res.get("skipped_sections") or []
    if not diff_res.get("has_changes"):
        base = "Sync Diff: No progression changes since previous snapshot."
        if skipped:
            base += f" (Skipped API OFF: {', '.join(skipped)})"
        return base

    ch = diff_res.get("changes") or {}
    pname = diff_res.get("profile_name") or "Unknown"
    lines = [f"=== Sync Diff ({pname}) ==="]

    scalar_labels = (
        ("sb_level", "SB Level", False),
        ("sb_xp", "SB XP", True),
        ("skill_avg", "Skill Avg", False),
        ("total_cash", "Total Cash", True),
        ("purse", "Purse", True),
        ("total_bank", "Bank", True),
        ("mp", "MP", False),
        ("catacombs_level", "Catacombs Lv", False),
        ("catacombs_xp", "Catacombs XP", True),
        ("dungeon_secrets", "Dungeon Secrets", False),
        ("hotm_tier", "HOTM Tier", False),
        ("hotm_xp", "HOTM XP", True),
        ("hotf_tier", "HOTF Tier", False),
        ("hotf_xp", "HOTF XP", True),
        ("minions_unique_crafted", "Minions Crafted", False),
        ("fairy_souls", "Fairy Souls", False),
        ("pets_count", "Pets Count", False),
        ("pet_score", "Pet Score", False),
        ("museum_items", "Museum Items", False),
        ("museum_value", "Museum Value", True),
        ("bestiary_kills", "Bestiary Kills", True),
        ("bestiary_families", "Bestiary Families", False),
        ("garden_level", "Garden Lv", False),
        ("garden_brass", "Garden Brass", False),
        ("garden_visitors_unique", "Garden Unique Visitors", False),
        ("glacite_fossils_donated", "Glacite Fossils", False),
        ("glacite_corpses_total", "Frozen Corpses Looted", False),
        ("safari_discovered", "Safari Critters", False),
        ("trophy_fish_total", "Trophy Fish Caught", False),
        ("trophy_frogs_unlocked", "Trophy Frogs Unlocked", False),
        ("crimson_dojo_score", "Crimson Dojo Score", False),
        ("crimson_matriarch_pearls", "Matriarch Pearls", False),
    )
    for key, label, compact in scalar_labels:
        if key not in ch:
            continue
        item = ch[key]
        old_v, new_v, d_v = item["old"], item["new"], item["delta"]
        if compact:
            sign = "+" if d_v >= 0 else "-"
            lines.append(f"- {label}: {fmt_num(old_v)} -> {fmt_num(new_v)} ({sign}{fmt_num(abs(d_v))})")
        else:
            lines.append(f"- {label}: {old_v} -> {new_v} ({_fmt_signed(d_v)})")

    if "skills" in ch:
        parts = [f"{sk.title()} {_fmt_signed(info['delta'])}" for sk, info in sorted(ch["skills"].items())]
        lines.append(f"- Skills: {', '.join(parts)}")
    if "slayers" in ch:
        parts = []
        for sname, info in sorted(ch["slayers"].items()):
            if info.get("delta"):
                parts.append(f"{sname.title()} {_fmt_signed(info['delta'])}")
            elif info.get("xp_delta"):
                parts.append(f"{sname.title()} {_fmt_signed(info['xp_delta'])} XP")
        if parts:
            lines.append(f"- Slayers: {', '.join(parts)}")
    if "collections" in ch:
        parts = [f"{info['name']} {_fmt_signed(info['delta'])}" for info in ch["collections"].values()]
        lines.append(f"- Collections: {', '.join(parts)}")
    if "essence" in ch:
        parts = [f"{ek.title()} {_fmt_signed(info['delta'])}" for ek, info in sorted(ch["essence"].items())]
        lines.append(f"- Essence: {', '.join(parts)}")

    if skipped:
        lines.append(f"- Skipped (API OFF): {', '.join(skipped)}")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="Official Hypixel API v2 SkyBlock Sync")
    parser.add_argument("--set-key", help="Save HYPIXEL_API_KEY into local .env (git-ignored) and exit")
    parser.add_argument("--local-only", action="store_true", help="Backfill local logs and print local daily/mod summary without calling Hypixel API or modifying state.md")
    parser.add_argument("--diff", action="store_true", help="Print progression delta vs previous cached snapshot")
    parser.add_argument("--ign", help="Override IGN")
    parser.add_argument("--profile", help="Override profile cute name (e.g. Banana)")
    args = parser.parse_args()

    if args.set_key:
        save_api_key(args.set_key)
        print("Saved HYPIXEL_API_KEY to .env (hidden from git). Run `python tools/sb_sync.py` to sync.")
        return

    if args.local_only:
        cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8")) if CONFIG_PATH.exists() else {}
        pname = args.profile or cfg.get("profile_name") or "Banana"
        uuid = str(cfg.get("uuid") or "")
        now = datetime.datetime.now()
        bf, daily_summary, local_mods = _sync_local_telemetry(cfg, uuid, pname)
        print(f"=== Local Telemetry ({pname}) ===")
        print(_format_dailies_line(daily_summary, now))
        if daily_summary.get("last_rift_ago_str"):
            print(f"- **Last Rift Infusion:** {daily_summary['last_rift_ago_str']} ({daily_summary['last_rift_utc']})")
        if local_mods is not None:
            print(_format_local_mods_line(local_mods, now))
        else:
            print("- **Local Mods:** unavailable (mc_instance_dir not configured)")
        print(f"- **Backfill:** {bf['files_scanned']} file(s) scanned, +{bf['events_added']} new event(s)")
        all_errs = list(bf.get("errors") or []) + list((local_mods or {}).get("errors") or [])
        if all_errs:
            print(f"- **Warnings:** {'; '.join(all_errs)}")
        return

    api_key = read_api_key()
    if not api_key:
        print(
            "[ERROR] Chưa có HYPIXEL_API_KEY.\n"
            "Hãy tạo Development Key tại https://developer.hypixel.net/dashboard rồi chạy:\n"
            "  python tools/sb_sync.py --set-key <YOUR_KEY>\n"
            "(Hoặc đặt biến môi trường HYPIXEL_API_KEY / điền vào file .env)",
            file=sys.stderr,
        )
        sys.exit(2)

    cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8")) if CONFIG_PATH.exists() else {}
    ign = args.ign or cfg.get("ign")
    if not ign:
        print("[ERROR] Thiếu IGN trong profile/config.json. Truyền --ign <ten>.", file=sys.stderr)
        sys.exit(1)

    uuid = cfg.get("uuid") if ign.lower() == str(cfg.get("ign", "")).lower() else None
    if not uuid:
        mojang = fetch_json(f"https://api.mojang.com/users/profiles/minecraft/{ign}")
        uuid = mojang["id"]
        ign = mojang["name"]

    headers = {"API-Key": api_key}
    try:
        chosen = fetch_target_profile(
            ign,
            uuid,
            cfg,
            profile_override=args.profile,
            ign_override=args.ign,
            headers=headers,
        )
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            print(
                f"[ERROR] Hypixel API Key không hợp lệ hoặc đã hết hạn (HTTP {e.code}).\n"
                "Nếu bạn dùng Development Key (hết hạn sau 72h (3 days)), hãy tạo key mới tại:\n"
                "  https://developer.hypixel.net/dashboard\n"
                "Sau đó cập nhật bằng lệnh:\n"
                "  python tools/sb_sync.py --set-key <NEW_KEY>",
                file=sys.stderr,
            )
            sys.exit(3)
        raise
    except RuntimeError as e:
        print(f"[ERROR] {e}", file=sys.stderr)
        sys.exit(1)

    pid = chosen["profile_id"]
    pname = chosen.get("cute_name", "Unknown")

    # Fetch Museum & Garden officially (optional endpoints — handle 404/empty gracefully)
    museum_resp = None
    try:
        museum_resp = fetch_json(f"https://api.hypixel.net/v2/skyblock/museum?profile={pid}", headers=headers)
    except Exception:
        museum_resp = None

    garden_resp = None
    try:
        garden_resp = fetch_json(f"https://api.hypixel.net/v2/skyblock/garden?profile={pid}", headers=headers)
    except Exception:
        garden_resp = None

    skills_res = load_cached_resource("hypixel_skills.json", "https://api.hypixel.net/v2/resources/skyblock/skills")
    colls_res = load_cached_resource("hypixel_collections.json", "https://api.hypixel.net/v2/resources/skyblock/collections")

    pets_const, _ = sb_pets.load_pet_leveling_constants(
        mc_local.get_mc_instance_dir(cfg), cache_dir=CACHE_DIR
    )
    detail = build_profile_detail(
        ign, uuid, chosen, museum_resp, garden_resp, skills_res, colls_res, pets_const=pets_const
    )
    _, daily_summary, local_mods = _sync_local_telemetry(cfg, uuid, pname, detail=detail)
    if local_mods is not None:
        detail["local_mods"] = local_mods
    deltas = extract_existing_deltas(
        STATE_PATH, detail["meta"].get("last_save_ts"), detail["meta"].get("synced_at_ts")
    )
    md = render_state_md(detail, deltas=deltas, daily_summary=daily_summary, local_mods=local_mods)

    # Persist config, Tier-2 detail cache, and Tier-1 state.md
    cfg.update({
        "ign": ign,
        "uuid": uuid,
        "mode": detail["meta"]["mode"],
        "profile_id": pid,
        "profile_name": pname,
    })
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    CONFIG_PATH.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")

    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    prev_detail = _backup_prev_detail(DETAIL_PATH, PREV_DETAIL_PATH)
    DETAIL_PATH.write_text(json.dumps(detail, indent=2, ensure_ascii=False), encoding="utf-8")
    STATE_PATH.write_text(md, encoding="utf-8")
    print(md)
    if args.diff:
        diff_res = compute_sync_diff(prev_detail, detail)
        print("\n" + format_sync_diff(diff_res))


if __name__ == "__main__":
    main()
