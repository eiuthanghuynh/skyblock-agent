#!/usr/bin/env python3
"""Official Hypixel API v2 SkyBlock profile sync (2-tier: compact profile/state.md + tools/.cache/profile_detail.json)."""

import argparse
import datetime
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parent.parent
TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from nbt_parser import decode_inventory_b64, format_item_brief, strip_mc  # noqa: E402
import mc_local  # noqa: E402
import sb_ledger  # noqa: E402

CONFIG_PATH = ROOT / "profile" / "config.json"
STATE_PATH = ROOT / "profile" / "state.md"
ENV_PATH = ROOT / ".env"
CACHE_DIR = TOOLS_DIR / ".cache"
DETAIL_PATH = CACHE_DIR / "profile_detail.json"
DB_PATH = sb_ledger.DEFAULT_DB_PATH
UA = "SkyblockAgent/2.0 (official Hypixel API v2 CLI)"

FORGE_SLOTS_BY_HOTM: dict[int, int] = {0: 0, 1: 0, 2: 2, 3: 3, 4: 4, 5: 5, 6: 6, 7: 7, 8: 7, 9: 7, 10: 7}

# Official verified cumulative XP tables
HOTM_XP = [0, 3_000, 12_000, 37_000, 97_000, 197_000, 347_000, 557_000, 847_000, 1_247_000]
HOTF_XP = [0, 3_000, 12_000, 37_000, 97_000, 197_000, 347_000, 547_000]
SLAYER_XP_DEFAULT = [5, 15, 200, 1_000, 5_000, 20_000, 100_000, 400_000, 1_000_000]
SLAYER_XP_MAP = {
    "zombie": [5, 15, 200, 1_000, 5_000, 20_000, 100_000, 400_000, 1_000_000],
    "spider": [5, 25, 200, 1_000, 5_000, 20_000, 100_000, 400_000, 1_000_000],
    "wolf": [10, 30, 250, 1_500, 5_000, 20_000, 100_000, 400_000, 1_000_000],
    "enderman": [10, 30, 250, 1_500, 5_000, 20_000, 100_000, 400_000, 1_000_000],
    "blaze": [10, 30, 250, 1_500, 5_000, 20_000, 100_000, 400_000, 1_000_000],
    "vampire": [20, 75, 240, 840, 2_400],
}
CATA_XP = [
    50, 125, 235, 395, 625, 955, 1_425, 2_095, 3_045, 4_385,
    6_275, 8_940, 12_700, 17_960, 25_340, 35_640, 50_040, 70_040, 97_640, 135_640,
    188_140, 259_640, 356_640, 488_640, 668_640, 911_640, 1_239_640, 1_684_640, 2_284_640, 3_084_640,
    4_149_640, 5_559_640, 7_459_640, 9_959_640, 13_259_640, 17_559_640, 23_159_640, 30_359_640, 39_559_640, 51_559_640,
    66_559_640, 85_559_640, 109_559_640, 139_559_640, 177_559_640, 225_559_640, 285_559_640, 360_559_640, 453_559_640, 569_809_640,
]
GARDEN_XP = [
    70, 170, 320, 570, 1_070, 2_070, 4_070, 8_070, 15_070, 25_070,
    35_070, 45_070, 55_070, 65_070, 75_070,
]
MINION_SLOT_THRESHOLDS = [5, 15, 30, 50, 75, 100, 125, 150, 175, 200, 225, 250, 275, 300, 350, 400, 450, 500, 550, 600, 650]
COSMETIC_SKILLS = {"runecrafting", "social"}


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
        "commissions_milestones": (member.get("objectives") or {}).get("tutorial"),
    }

    # HOTF (Heart of the Forest)
    hotf_xp = float(st_exp.get("foraging") if st_exp.get("foraging") is not None else (fc.get("experience") or 0))
    hotf_nodes_raw = st_nodes.get("foraging") if isinstance(st_nodes.get("foraging"), dict) else (fc.get("nodes") or {})
    hotf_nodes = {k: int(v) for k, v in hotf_nodes_raw.items() if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0}
    hotf_ability = st_abil.get("foraging") or fc.get("selected_axe_ability") or "None"
    hotf_tier = hot_tier_from_xp(hotf_xp, HOTF_XP)
    if hotf_tier == 0 and hotf_nodes:
        hotf_tier = 1

    # Hypixel 2026 whispers schema: foraging_core.whispers.{forest,desert}.{total, "1": {spent}}
    wh = fc.get("whispers") or {}
    fw_obj = wh.get("forest") or {}
    if isinstance(fw_obj, dict) and ("total" in fw_obj or "1" in fw_obj):
        fw_total = int(fw_obj.get("total", 0) or 0)
        fw_spent = int((fw_obj.get("1") or {}).get("spent", 0) or 0)
        fw_avail = max(0, fw_total - fw_spent)
    else:
        fw_avail = int(fc.get("forests_whispers", fc.get("forest_whispers", 0)) or 0)
        fw_spent = int(fc.get("forests_whispers_spent", fc.get("forest_whispers_spent", 0)) or 0)
        fw_total = fw_avail + fw_spent

    dw_obj = wh.get("desert") or {}
    if isinstance(dw_obj, dict) and ("total" in dw_obj or "1" in dw_obj):
        dw_total = int(dw_obj.get("total", 0) or 0)
        dw_spent = int((dw_obj.get("1") or {}).get("spent", 0) or 0)
        dw_avail = max(0, dw_total - dw_spent)
    else:
        dw_avail = int(fc.get("deserts_whispers", fc.get("desert_whispers", 0)) or 0)
        dw_spent = int(fc.get("deserts_whispers_spent", fc.get("desert_whispers_spent", 0)) or 0)
        dw_total = dw_avail + dw_spent

    hotf = {
        "tier": hotf_tier,
        "xp": round(hotf_xp, 1),
        "selected_ability": hotf_ability,
        "tokens_spent": int((st.get("tokens_spent") or {}).get("forest", 0) or 0),
        "forest_whispers": {"available": fw_avail, "spent": fw_spent, "total": fw_total},
        "desert_whispers": {"available": dw_avail, "spent": dw_spent, "total": dw_total},
        "nodes": hotf_nodes,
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

    wardrobe_items = dec(inv_root.get("wardrobe_contents"))
    loadout = member.get("loadout") or {}
    if not wardrobe_items and isinstance(loadout.get("armor"), dict):
        for slot_key, slot_obj in sorted(loadout["armor"].items(), key=lambda kv: int(kv[0]) if str(kv[0]).isdigit() else 999):
            if not isinstance(slot_obj, dict):
                continue
            for piece_key in ("HELMET", "CHESTPLATE", "LEGGINGS", "BOOTS"):
                wardrobe_items.extend(dec(slot_obj.get(piece_key)))
    if isinstance(loadout.get("equipment"), dict):
        for slot_key, slot_obj in sorted(loadout["equipment"].items(), key=lambda kv: int(kv[0]) if str(kv[0]).isdigit() else 999):
            if not isinstance(slot_obj, dict):
                continue
            for ek in ("EQUIPMENT_SLOT_1", "EQUIPMENT_SLOT_2", "EQUIPMENT_SLOT_3", "EQUIPMENT_SLOT_4"):
                wardrobe_items.extend(dec(slot_obj.get(ek)))

    gear = {
        "armor": dec(inv_root.get("inv_armor")),
        "equipment": dec(inv_root.get("equipment_contents")),
        "inventory": dec(inv_root.get("inv_contents")),
        "wardrobe": wardrobe_items,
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
        "vault": bool(inv_root.get("personal_vault_contents")),
    }
    return gear, vis


def parse_museum(museum_resp: dict | None, uuid: str) -> dict:
    if not museum_resp or not museum_resp.get("success"):
        return {"enabled": False, "value": 0, "appraisal": False, "items_count": 0, "special_count": 0, "items": {}}
    members = museum_resp.get("members") or {}
    m = members.get(uuid) or members.get(uuid.replace("-", ""))
    if not m:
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


def parse_garden(garden_resp: dict | None, member: dict) -> dict:
    g = (garden_resp or {}).get("garden") if isinstance(garden_resp, dict) else None
    g_mem = (member.get("garden_player_data") or {})
    if not g:
        return {"enabled": False, "level": 0, "xp": 0, "copper": int(g_mem.get("copper", 0) or 0)}
    xp = float(g.get("garden_experience", 0) or 0)
    lvl = xp_to_level(xp, GARDEN_XP, base_level=0)
    comp_data = g.get("commission_data") or {}
    return {
        "enabled": True,
        "level": lvl,
        "xp": round(xp, 1),
        "copper": int(g_mem.get("copper", 0) or 0),
        "visitors_served": int(comp_data.get("total_completed", 0) or 0),
        "unique_visitors": int(comp_data.get("unique_npcs_served", 0) or 0),
        "unlocked_plots": len(g.get("unlocked_plots_ids") or []),
        "crop_milestones": g.get("resources_collected") or {},
        "greenhouse": g.get("greenhouse") or g.get("composter_data") or {},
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

    n = member.get("nether_island_player_data") or {}
    tf = member.get("trophy_fish") or {}
    tf_unique = sum(1 for k, v in tf.items() if isinstance(v, (int, float)) and v > 0 and k != "total_caught")
    kuudra = n.get("kuudra_completed_tiers") or {}
    kuudra_clean = {k: v for k, v in kuudra.items() if not str(k).startswith("highest_wave")}
    dojo = n.get("dojo") or {}
    dojo_total = sum(v for k, v in dojo.items() if str(k).startswith("dojo_points_") and isinstance(v, (int, float)))
    crimson = {
        "faction": n.get("selected_faction") or "None",
        "mage_rep": int(n.get("mages_reputation", 0) or 0),
        "barbarian_rep": int(n.get("barbarians_reputation", 0) or 0),
        "kuudra_tiers": kuudra_clean,
        "trophy_fish_total": int(tf.get("total_caught", 0) or 0),
        "trophy_fish_unique": tf_unique,
        "dojo_score": int(dojo_total),
    }
    return rift, crimson


def build_profile_detail(
    ign: str,
    uuid: str,
    profile_obj: dict,
    museum_resp: dict | None,
    garden_resp: dict | None,
    skills_res: dict,
    colls_res: dict,
    now_dt: datetime.datetime | None = None,
) -> dict:
    now = now_dt or datetime.datetime.now()
    pid = profile_obj.get("profile_id", "")
    pname = profile_obj.get("cute_name", "Unknown")
    mode = (profile_obj.get("game_mode") or "Normal").title()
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
    sb_xp = int((member.get("leveling") or {}).get("experience", 0) or 0)
    sb_level = round(sb_xp / 100.0, 2)

    # Accessories / MP / Tuning
    acc = member.get("accessory_bag_storage") or {}
    mp = int(acc.get("highest_magical_power", 0) or 0)
    power = acc.get("selected_power") or "none"
    tuning_slot0 = (acc.get("tuning") or {}).get("slot_0") or {}
    tuning_spent = int(sum(v for v in tuning_slot0.values() if isinstance(v, (int, float))))

    # Dungeons
    dng = member.get("dungeons") or {}
    cata_obj = (dng.get("dungeon_types") or {}).get("catacombs") or {}
    cata_xp = float(cata_obj.get("experience", 0) or 0)
    cata_lvl = xp_to_level(cata_xp, CATA_XP, base_level=0)
    classes = {}
    for cname, cdata in (dng.get("player_classes") or {}).items():
        cxp = float((cdata or {}).get("experience", 0) or 0)
        classes[cname] = {"level": xp_to_level(cxp, CATA_XP, base_level=0), "xp": round(cxp, 1)}

    # Slayers
    slayer_bosses = (member.get("slayer") or {}).get("slayer_bosses") or {}
    slayers = {}
    for sname in ("zombie", "spider", "wolf", "enderman", "blaze", "vampire"):
        sxp = float((slayer_bosses.get(sname) or {}).get("xp", 0) or 0)
        slayers[sname] = {"level": xp_to_level(sxp, SLAYER_XP_MAP.get(sname, SLAYER_XP_DEFAULT), base_level=0), "xp": int(sxp)}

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

    # Pets
    pets_raw = (member.get("pets_data") or {}).get("pets") or member.get("pets") or []
    active_pet_obj = next((p for p in pets_raw if p.get("active")), None)
    active_pet = (
        f"{str(active_pet_obj.get('tier', '')).title()} {str(active_pet_obj.get('type', '?')).replace('_', ' ').title()}"
        + (f" ({active_pet_obj.get('heldItem')})" if active_pet_obj.get("heldItem") else "")
        if active_pet_obj
        else "None"
    )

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
            "classes": classes,
            "floor_completions": cata_obj.get("tier_completions") or {},
            "slayers": slayers,
        },
        "hotm": hotm,
        "hotf": hotf,
        "forge": forge,
        "gear": gear,
        "museum": museum,
        "garden": garden,
        "rift": rift,
        "crimson": crimson,
        "pets": {
            "active": active_pet,
            "count": len(pets_raw),
            "list": [
                {
                    "type": p.get("type"),
                    "tier": p.get("tier"),
                    "exp": round(float(p.get("exp", 0) or 0), 1),
                    "heldItem": p.get("heldItem"),
                    "active": bool(p.get("active")),
                }
                for p in pets_raw
            ],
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
        },
    }


def extract_existing_deltas(state_path: Path, api_ts_sec: int | None) -> list[str]:
    if not state_path.exists():
        return []
    text = state_path.read_text(encoding="utf-8", errors="replace")
    m = re.search(r"## Session Delta[^\n]*\n(.*?)(?=\n## |\Z)", text, re.S)
    if not m:
        return []
    kept = []
    for raw in m.group(1).splitlines():
        line = raw.strip()
        if not line.startswith("- "):
            continue
        ts_m = re.match(r"-\s*\[(\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2})\]", line)
        if ts_m and api_ts_sec:
            try:
                dt = datetime.datetime.strptime(ts_m.group(1), "%Y-%m-%d %H:%M")
                if dt.timestamp() <= api_ts_sec:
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
    return (
        f"- **Dailies (UTC {utc_day}, reset in {reset_in_str}):** "
        f"HOTM Comms {comms}/4 | HOTF Starlyn {starlyn}/3 | Experiments {exps}/1 | Rift Infusions {rift} used"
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
        api_updated_str = f"{api_dt.strftime('%Y-%m-%d %H:%M')} (~{age_min}m ago)"
    else:
        api_updated_str = "live (direct Hypixel v2)"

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
    if misc["fairy_souls"] < 100:
        gaps.append(f"**Low Fairy Souls ({misc['fairy_souls']}):** Free SkyBlock XP + Backpack slots.")
    if cbt["catacombs_level"] == 0:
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
    if daily_summary is not None and int(daily_summary.get("experiments_superpairs", 0) or 0) == 0:
        gaps.append("**Experimentation Table (0/1 today):** Claim daily Superpairs for Enchanting XP & T7 books.")
    if local_mods is not None:
        _, kings_met = _local_mods_counts(local_mods)
        has_king_talisman = any(
            str(it.get("id") or "").upper() == "KING_TALISMAN"
            for it in (gear.get("talisman_bag") or [])
            if isinstance(it, dict)
        )
        if kings_met < 7 and not has_king_talisman:
            gaps.append(f"**King Talisman ({kings_met}/7 Kings met):** Talk to remaining Kings in Dwarven Mines Royal Palace.")
        croesus_unopened = local_mods.get("croesus_unopened") or []
        if croesus_unopened:
            floors = ", ".join(str(r.get("floor") or "?") for r in croesus_unopened[:5])
            gaps.append(
                f"**Croesus ({len(croesus_unopened)} unopened dungeon chest(s): {floors}):** "
                f"Claim in Dungeon Hub before 48h expiry!"
            )

    delta_block = "\n".join(deltas) if deltas else "_None_"
    mus_str = f"ON ({mus['items_count']} items, {fmt_num(mus['value'])} val)" if mus["enabled"] else "OFF"
    gdn_str = f"Lv {gdn['level']} (Copper {fmt_num(gdn['copper'])}, Visitors {gdn.get('visitors_served', 0)}, Plots {gdn.get('unlocked_plots', 0)})" if gdn["enabled"] else "Locked/Empty"
    forge_suffix = (
        f" | Forge: {active_forge}/{unlocked_forge} active ({ready_forge} ready)"
        if unlocked_forge > 0
        else ""
    )

    extra_lines = []
    if daily_summary is not None:
        extra_lines.append(_format_dailies_line(daily_summary, now))
    if local_mods is not None:
        extra_lines.append(_format_local_mods_line(local_mods, now))
    extra_block = ("\n" + "\n".join(extra_lines)) if extra_lines else ""

    return f"""# Player State: {meta['ign']} ({meta['mode']} / {meta['profile_name']})

- **Source:** Official Hypixel API v2 | **Synced:** {meta['synced_at']} | **API Saved:** {api_updated_str}
- **API Visibility:** {vis_str}
- **SB Level:** {lvl['sb_level']} | **Skill Avg:** {lvl['skill_avg']} | **Cookie:** {misc['cookie_buff']}
- **Economy (Cash):** Purse {fmt_num(eco['purse'])} | Bank {fmt_num(eco['total_bank'])} | **Total Cash {fmt_num(eco['total_cash'])}**
- **Skills:** {skills_str}
- **Combat:** MP {cbt['mp']} ({cbt['selected_power']}, tuning {cbt['tuning_spent']}/{cbt['tuning_max']}) | Cata {cbt['catacombs_level']} | Slayers: {slayer_str}
- **HOTM:** Tier {hotm['tier']} ({fmt_num(hotm['xp'])} XP, Ability: {hotm['selected_ability']}, {len(hotm['nodes'])} perks) | Powder (avail/tot): Mithril {fmt_num(hotm['mithril_powder']['available'])}/{fmt_num(hotm['mithril_powder']['total'])}, Gemstone {fmt_num(hotm['gemstone_powder']['available'])}/{fmt_num(hotm['gemstone_powder']['total'])}, Glacite {fmt_num(hotm['glacite_powder']['available'])}/{fmt_num(hotm['glacite_powder']['total'])}{forge_suffix}
- **HOTF:** Tier {hotf['tier']} ({fmt_num(hotf['xp'])} XP, {len(hotf['nodes'])} perks) | Whispers (avail/tot): Forest {fmt_num(hotf['forest_whispers']['available'])}/{fmt_num(hotf['forest_whispers']['total'])}, Desert {fmt_num(hotf['desert_whispers']['available'])}/{fmt_num(hotf['desert_whispers']['total'])}
- **World:** Garden {gdn_str} | Rift {rft['timecharms']} Timecharms / {rft['enigma_souls']} Enigma / {fmt_num(rft['motes'])} Motes | Crimson {crm['faction']} (M:{crm['mage_rep']}/B:{crm['barbarian_rep']}, TF:{crm['trophy_fish_unique']})
- **Museum:** {mus_str} | **Pets:** Active {pets['active']} ({pets['count']} total)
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


def main():
    parser = argparse.ArgumentParser(description="Official Hypixel API v2 SkyBlock Sync")
    parser.add_argument("--set-key", help="Save HYPIXEL_API_KEY into local .env (git-ignored) and exit")
    parser.add_argument("--local-only", action="store_true", help="Backfill local logs and print local daily/mod summary without calling Hypixel API or modifying state.md")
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
        prof_resp = fetch_json(f"https://api.hypixel.net/v2/skyblock/profiles?uuid={uuid}", headers=headers)
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            print(
                f"[ERROR] Hypixel API Key không hợp lệ hoặc đã hết hạn (HTTP {e.code}).\n"
                "Nếu bạn dùng Development Key (hết hạn sau 24h), hãy tạo key mới tại:\n"
                "  https://developer.hypixel.net/dashboard\n"
                "Sau đó cập nhật bằng lệnh:\n"
                "  python tools/sb_sync.py --set-key <NEW_KEY>",
                file=sys.stderr,
            )
            sys.exit(3)
        raise

    if not prof_resp.get("success"):
        print(f"[ERROR] Hypixel API trả về lỗi: {prof_resp.get('cause')}", file=sys.stderr)
        sys.exit(1)

    profiles = prof_resp.get("profiles") or []
    if not profiles:
        print(f"[ERROR] Không tìm thấy SkyBlock profile nào cho {ign}.", file=sys.stderr)
        sys.exit(1)

    target_pname = args.profile or cfg.get("profile_name")
    chosen = None
    if target_pname:
        chosen = next((p for p in profiles if str(p.get("cute_name", "")).lower() == target_pname.lower()), None)
    if not chosen:
        chosen = next((p for p in profiles if p.get("selected")), profiles[0])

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

    detail = build_profile_detail(ign, uuid, chosen, museum_resp, garden_resp, skills_res, colls_res)
    _, daily_summary, local_mods = _sync_local_telemetry(cfg, uuid, pname, detail=detail)
    if local_mods is not None:
        detail["local_mods"] = local_mods
    deltas = extract_existing_deltas(STATE_PATH, detail["meta"].get("last_save_ts"))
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
    DETAIL_PATH.write_text(json.dumps(detail, indent=2, ensure_ascii=False), encoding="utf-8")
    STATE_PATH.write_text(md, encoding="utf-8")
    print(md)


if __name__ == "__main__":
    main()
