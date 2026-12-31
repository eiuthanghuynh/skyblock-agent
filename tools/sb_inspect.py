#!/usr/bin/env python3
"""Tier-2 deep profile inspector reading profile_detail.json and live local telemetry/mods."""

import argparse
from collections import Counter
import datetime
import json
import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

TOOLS_DIR = Path(__file__).resolve().parent
ROOT = TOOLS_DIR.parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import mc_local  # noqa: E402
import sb_calendar  # noqa: E402
import sb_combat  # noqa: E402
from sb_constants import CROESUS_WINDOW_HOURS  # noqa: E402
import sb_fishing  # noqa: E402
import sb_foraging  # noqa: E402
import sb_garden  # noqa: E402
import sb_ironman  # noqa: E402
import sb_ledger  # noqa: E402
import sb_mining  # noqa: E402
import sb_opt  # noqa: E402
import sb_pets  # noqa: E402
import sb_prices  # noqa: E402
import sb_rift_state  # noqa: E402
import sb_shards  # noqa: E402
import sb_tip  # noqa: E402
import sb_watch  # noqa: E402

DETAIL_PATH = TOOLS_DIR / ".cache" / "profile_detail.json"
CONFIG_PATH = ROOT / "profile" / "config.json"
DB_PATH = sb_ledger.DEFAULT_DB_PATH
PID_PATH = sb_watch.PID_PATH
LOCAL_HANDLERS = {"dailies", "history", "local", "island-chests", "briefing", "attributes", "fairy-souls"}

TOTAL_FAIRY_SOULS = 295
BUILTIN_FAIRY_SOUL_ISLANDS: dict[str, int] = {
    "HUB": 81,
    "CRIMSON_ISLE": 29,
    "DEEP_CAVERNS": 22,
    "THE_FARMING_ISLANDS": 20,
    "SPIDER_DEN": 19,
    "GOLEMFORGE": 15,
    "GALATEA": 13,
    "DWARVEN_MINES": 12,
    "THE_END": 12,
    "THE_PARK": 12,
    "TORRHUS_CANYON": 12,
    "DUNGEON_HUB": 7,
    "LOTUS_ATOLL": 6,
    "BACKWATER_BAYOU": 5,
    "WINTER": 5,
    "SAFARI": 4,
    "GLACITE_TUNNELS": 3,
}

_NON_COORD_FAIRY_SOULS: list[tuple[str, str]] = [
    ("Dungeons (8 souls)", "8 different Dungeon rooms — use Skyblocker Enable Fairy Soul Waypoints inside Catacombs."),
    ("Fishing (5 souls)", "3 guaranteed from treasure catches #2, #9, and #24 anywhere; 2 from fishing in a Fairy Grotto (Crystal Hollows, 0.5% chance)."),
    ("The Garden (2 souls)", "first accepted visitor order from Tia the Fairy (1) and Bruuh (1)."),
    ("Glacite Mineshafts (1 soul)", "near the Vanguard Corpse in a Fairy Mineshaft."),
    ("The Rift (1 soul)", "Fairylosophy Tower (253, 123, 90) — defeat the Fairylosopher."),
    ("Placeable Fairy Soul (1 soul)", "click a Placeable Fairy Soul on your or another player's Private Island."),
]

_SLAYER_MOD_KEYS: dict[str, tuple[str, str]] = {
    "zombie": ("REVENANT_HORROR", "Revenant Horror"),
    "spider": ("TARANTULA_BROODFATHER", "Tarantula Broodfather"),
    "wolf": ("SVEN_PACKMASTER", "Sven Packmaster"),
    "enderman": ("VOIDGLOOM_SERAPH", "Voidgloom Seraph"),
    "blaze": ("INFERNO_DEMONLORD", "Inferno Demonlord"),
    "vampire": ("RIFTSTALKER_BLOODFIEND", "Riftstalker Bloodfiend"),
}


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


def fmt_item_full(it: dict) -> str:
    head = it["name"]
    if it.get("count", 1) > 1:
        head += f" x{it['count']}"
    meta = []
    if it.get("id"):
        meta.append(it["id"])
    if it.get("reforge"):
        meta.append(f"Reforge:{it['reforge']}")
    if it.get("stars"):
        meta.append(f"{it['stars']}*")
    if it.get("recomb"):
        meta.append("Recomb")
    if it.get("hpb"):
        meta.append(f"HPB:{it['hpb']}")
    if it.get("ethermerge"):
        meta.append("Etherwarp")
    if it.get("wardrobe_slot") is not None:
        meta.append(f"Slot {it['wardrobe_slot']}")
    if it.get("soulbound"):
        meta.append("Soulbound")
    line = f"- {head}" + (f" ({', '.join(meta)})" if meta else "")
    ench = it.get("enchants") or {}
    if ench:
        e_str = ", ".join(f"{k}:{v}" for k, v in sorted(ench.items()))
        line += f"\n    Enchants: {e_str}"
    gems = it.get("gems") or {}
    if gems:
        g_str = ", ".join(f"{k}:{v}" for k, v in sorted(gems.items()))
        line += f"\n    Gems: {g_str}"
    scrolls = it.get("ability_scroll")
    if isinstance(scrolls, list) and scrolls:
        line += f"\n    Scrolls: {', '.join(str(s) for s in scrolls)}"
    drill_parts = it.get("drill_parts")
    if isinstance(drill_parts, dict) and drill_parts:
        dp_str = ", ".join(f"{k}:{v}" for k, v in sorted(drill_parts.items()))
        line += f"\n    Drill Parts: {dp_str}"
    attrs = it.get("attributes")
    if isinstance(attrs, dict) and attrs:
        a_str = ", ".join(f"{k}:{v}" for k, v in sorted(attrs.items()))
        line += f"\n    Attributes: {a_str}"
    return line


def load_detail() -> dict:
    if not DETAIL_PATH.exists():
        print("[ERROR] Chưa có dữ liệu cache. Hãy chạy `python tools/sb_sync.py` trước.", file=sys.stderr)
        sys.exit(1)
    return json.loads(DETAIL_PATH.read_text(encoding="utf-8"))


def match_filter(text: str, flt: str | None) -> bool:
    if not flt:
        return True
    return flt.lower() in text.lower()


def _fmt_commissions_milestones(milestones: list) -> str:
    if not milestones:
        return "None"
    tiers = []
    for entry in milestones:
        m = re.search(r"tier_(\d+)", str(entry))
        if m:
            tiers.append(int(m.group(1)))
    if tiers:
        return f"Tier {max(tiers)} ({len(milestones)} rewards)"
    return f"{len(milestones)} claimed"


def show_hotm(d: dict, _flt):
    h = d["hotm"]
    print(f"=== HOTM (Tier {h['tier']} | {fmt_num(h['xp'])} XP) ===")
    tokens_spent = int(h.get("tokens_spent", 0) or 0)
    print(
        f"Pickaxe Ability: {h['selected_ability']} | Tokens Spent: {tokens_spent} | "
        f"Greater Mines visited: {h['greater_mines_visited']}"
    )
    milestones = h.get("commissions_milestones") or []
    if milestones:
        print(f"Commissions Milestones: {_fmt_commissions_milestones(milestones)}")
    for pkey, label in [("mithril_powder", "Mithril"), ("gemstone_powder", "Gemstone"), ("glacite_powder", "Glacite")]:
        p = h[pkey]
        print(f"  {label} Powder: {fmt_num(p['available'])} avail + {fmt_num(p['spent'])} spent = {fmt_num(p['total'])} total")
    forge = d.get("forge") or {}
    unlocked = int(forge.get("unlocked_slots", 0) or 0)
    active = int(forge.get("active_count", 0) or 0)
    ready = int(forge.get("ready_count", 0) or 0)
    print(f"Forge: {active}/{unlocked} active ({ready} ready)")
    for slot in forge.get("slots") or []:
        sid = slot.get("id", "?")
        slot_num = slot.get("slot", "?")
        start_ms = int(slot.get("start_time_ms") or 0)
        if start_ms > 0:
            started = datetime.datetime.fromtimestamp(start_ms / 1000, tz=datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        else:
            started = "unknown"
        status = "READY" if slot.get("notified") else "Forging"
        print(f"  - Slot {slot_num}: {sid} | started {started} | {status}")
    toggles = h.get("toggles") or {}
    nodes = h.get("nodes") or {}
    disabled_extra = sorted(
        k.removeprefix("toggle_")
        for k, v in toggles.items()
        if v is False and k.removeprefix("toggle_") not in nodes and k not in nodes
    )
    print(f"Unlocked Perks ({len(nodes)}):")
    for k, v in sorted(nodes.items()):
        is_disabled = toggles.get(f"toggle_{k}") is False or toggles.get(k) is False
        suffix = " [DISABLED]" if is_disabled else ""
        print(f"  - {k}: Lv {v}{suffix}")
    if disabled_extra:
        print(f"Disabled Toggles (unlisted perks): {', '.join(disabled_extra)}")


def show_hotf(d: dict, _flt):
    h = d["hotf"]
    print(f"=== HOTF (Tier {h['tier']} | {fmt_num(h['xp'])} XP) ===")
    tokens_spent = int(h.get("tokens_spent", 0) or 0)
    print(f"Axe Ability: {h['selected_ability']} | Tokens Spent: {tokens_spent}")
    for wkey, label in [("forest_whispers", "Forest"), ("desert_whispers", "Desert")]:
        w = h[wkey]
        print(f"  {label} Whispers: {fmt_num(w['available'])} avail + {fmt_num(w['spent'])} spent = {fmt_num(w['total'])} total")
    toggles = h.get("toggles") or {}
    nodes = h.get("nodes") or {}
    print(f"Unlocked Perks ({len(nodes)}):")
    for k, v in sorted(nodes.items()):
        is_disabled = toggles.get(f"toggle_{k}") is False or toggles.get(k) is False
        suffix = " [DISABLED]" if is_disabled else ""
        print(f"  - {k}: Lv {v}{suffix}")


def show_gear(d: dict, flt):
    g = d["gear"]
    for key, title in [
        ("armor", "Armor"),
        ("equipment", "Equipment"),
        ("inventory", "Inventory"),
        ("wardrobe", "Wardrobe"),
        ("equipment_wardrobe", "Equipment Wardrobe"),
    ]:
        items = [it for it in g.get(key) or [] if match_filter(it["name"] + " " + it.get("id", ""), flt)]
        print(f"=== {title} ({len(items)}) ===")
        for it in items:
            print(fmt_item_full(it))


def _find_redundant_lower_tiers(all_accs: list[dict]) -> tuple[list[dict], dict[str, str]]:
    """Detect lower-tier accessories in talisman_bag superseded by a higher tier in the same bag."""
    bag_accs: dict[str, dict] = {}
    id_to_name: dict[str, str] = {}
    for it in all_accs:
        if not isinstance(it, dict):
            continue
        iid = str(it.get("id") or "").strip()
        if not iid:
            continue
        bag_accs.setdefault(iid, it)
        if iid not in id_to_name and it.get("name"):
            id_to_name[iid] = str(it["name"])

    if not bag_accs:
        return [], {}

    _, _, _, instance_dir = _load_config()
    neu_misc = sb_prices.load_neu_misc(
        instance_dir, cache_dir=sb_prices.CACHE_DIR, allow_network=False
    )
    _, lower_than = sb_opt._build_accessory_family_graph(
        bag_accs, neu_misc.get("talisman_upgrades") or {}
    )

    higher_candidates: dict[str, set[str]] = {}
    for high_id in bag_accs:
        for low_id in lower_than.get(high_id, ()):
            if low_id in bag_accs and low_id != high_id:
                higher_candidates.setdefault(low_id, set()).add(high_id)

    redundant_list: list[dict] = []
    redundant_by_id: dict[str, str] = {}
    for low_id in sorted(higher_candidates):
        high_set = higher_candidates[low_id]
        # Prefer the maximal higher tier present in the bag (not superseded by another in high_set)
        maximal = [
            h for h in high_set
            if not any(h in lower_than.get(other, ()) for other in high_set if other != h)
        ]
        chosen_high = sorted(maximal or high_set)[-1]
        redundant_by_id[low_id] = chosen_high
        redundant_list.append(
            {
                "id": low_id,
                "name": id_to_name.get(low_id, low_id),
                "higher_tier_id": chosen_high,
                "higher_tier_name": id_to_name.get(chosen_high, chosen_high),
            }
        )
    return redundant_list, redundant_by_id


def show_accessories(d: dict, flt):
    c = d["combat"]
    all_accs = d["gear"].get("talisman_bag") or []
    id_counts = Counter(str(it.get("id") or "") for it in all_accs if it.get("id"))
    dup_ids = sorted((iid, cnt) for iid, cnt in id_counts.items() if cnt > 1)
    redundant_list, redundant_by_id = _find_redundant_lower_tiers(all_accs)
    accs = [it for it in all_accs if match_filter(it["name"] + " " + it.get("id", ""), flt)]
    print(f"=== Accessories ({len(accs)} shown) | MP: {c['mp']} | Power: {c['selected_power']} ===")
    print(f"Unlocked Powers: {', '.join(c.get('unlocked_powers') or []) or 'None'}")
    tuning = {k: v for k, v in (c.get("tuning_slot0") or {}).items() if v}
    print(f"Tuning ({c['tuning_spent']}/{c['tuning_max']}): {tuning or 'None'}")
    if dup_ids:
        dup_str = ", ".join(f"{iid} x{cnt}" for iid, cnt in dup_ids)
        print(f"Warning: Duplicate accessory IDs in bag (no extra MP): {dup_str}")
    if redundant_list:
        red_str = ", ".join(
            f"{entry['id']} (lower tier of {entry['higher_tier_id']})"
            for entry in redundant_list
        )
        print(f"Warning: Redundant lower-tier accessories in bag (no extra MP): {red_str}")
    for it in accs:
        tags = []
        if it.get("recomb"):
            tags.append("Recomb")
        if it.get("enrichment"):
            tags.append(f"Enrich:{it['enrichment']}")
        if it.get("soulbound"):
            tags.append("SB")
        iid = str(it.get("id") or "")
        if iid and id_counts.get(iid, 0) > 1:
            tags.append("DUP")
        suffix = f" [{' '.join(tags)}]" if tags else ""
        lower_tag = (
            f" [LOWER-TIER OF {redundant_by_id[iid]}]"
            if iid and iid in redundant_by_id
            else ""
        )
        print(f"- {it['name']} ({iid}){suffix}{lower_tag}")


def show_museum(d: dict, flt):
    m = d["museum"]
    print(f"=== Museum | Enabled: {m['enabled']} | Items: {m['items_count']} | Special: {m['special_count']} | Value: {fmt_num(m['value'])} ===")
    if not m["enabled"]:
        print("Museum API đang OFF (hoặc chưa donate món nào). Bật trong SkyBlock Settings -> API Settings -> Museum API.")
        return
    for iid, info in sorted((m.get("items") or {}).items()):
        names = ", ".join(info.get("names") or [])
        line = f"- {iid}" + (f" ({names})" if names else "") + (" [BORROWING]" if info.get("borrowing") else "")
        if match_filter(line, flt):
            print(line)


def show_chests(d: dict, flt, *, show_all: bool = False):
    g = d["gear"]
    for key, title in [
        ("ender_chest", "Enderchest"),
        ("personal_vault", "Personal Vault"),
        ("potion_bag", "Potion Bag"),
        ("quiver", "Quiver"),
    ]:
        items = [it for it in g.get(key) or [] if match_filter(it["name"] + " " + it.get("id", ""), flt)]
        print(f"=== {title} ({len(items)}) ===")
        for it in items:
            print(fmt_item_full(it))
    bps = g.get("backpacks") or {}
    for slot, b_items in bps.items():
        filtered = [it for it in b_items if match_filter(it["name"] + " " + it.get("id", ""), flt)]
        if filtered:
            print(f"=== Backpack #{slot} ({len(filtered)}) ===")
            for it in filtered:
                print(fmt_item_full(it))
    sacks = {k: v for k, v in (g.get("sacks") or {}).items() if match_filter(k, flt)}
    if sacks:
        sorted_sacks = sorted(sacks.items(), key=lambda kv: kv[1], reverse=True)
        shown_sacks = sorted_sacks if show_all else sorted_sacks[:25]
        heading = "All Sacks" if show_all else "Top Sacks"
        print(f"=== {heading} ({len(sacks)} total matching) ===")
        for k, v in shown_sacks:
            print(f"- {k}: {v:,}")
        if not show_all and len(sorted_sacks) > 25:
            print(f"... ({len(sorted_sacks) - 25} more hidden; pass --all to show all)")


def show_garden(d: dict, _flt):
    _, _, _, instance_dir = _load_config()
    insp = sb_garden.build_garden_inspect(d, instance_dir=instance_dir)
    print(sb_garden.format_garden_inspect(insp, flt=_flt))


def show_glacite(d: dict, _flt):
    _, _, _, instance_dir = _load_config()
    effective_mode, _ = sb_ironman.resolve_profile_mode(d, "auto")
    insp = sb_mining.build_glacite_inspect(
        d,
        instance_dir=instance_dir,
        ironman=(effective_mode == "ironman"),
    )
    print(sb_mining.format_glacite_inspect(insp, flt=_flt))


def show_foraging(d: dict, flt):
    _, _, _, instance_dir = _load_config()
    insp = sb_foraging.build_foraging_inspect(d, instance_dir=instance_dir)
    print(sb_foraging.format_foraging_inspect(insp, flt=flt))


def show_safari(d: dict, flt):
    _, _, _, instance_dir = _load_config()
    insp = sb_foraging.build_safari_inspect(d, instance_dir=instance_dir)
    print(sb_foraging.format_safari_inspect(insp, flt=flt))


def show_fishing(d: dict, flt):
    _, _, _, instance_dir = _load_config()
    insp = sb_fishing.build_fishing_inspect(d, instance_dir=instance_dir)
    print(sb_fishing.format_fishing_inspect(insp, flt=flt))


def show_rift(d: dict, flt=None):
    r = d.get("rift") or {}
    vamp = ((d.get("combat") or {}).get("slayers") or {}).get("vampire") or {"level": 0, "xp": 0}
    print("=== Rift ===")
    print(f"Timecharms: {r.get('timecharms', 0)} | Enigma Souls: {r.get('enigma_souls', 0)} | Motes: {fmt_num(r.get('motes', 0))} (Lifetime: {fmt_num(r.get('lifetime_motes', 0))}) | Visits: {r.get('visits', 0)}")
    secured = r.get("secured_trophies") or []
    if secured:
        trophy_names = [t.get("type", str(t)) if isinstance(t, dict) else str(t) for t in secured]
        print(f"Secured Timecharms ({len(trophy_names)}): {', '.join(trophy_names)}")
    print(f"Enigma Cloak: {r.get('bought_cloak', False)} | Montezuma Unlocked: {r.get('montezuma_unlocked', False)} ({r.get('montezuma_cats', 0)} cats)")
    found_cats = r.get("found_cats") or []
    if found_cats:
        print(f"Montezuma Cats ({len(found_cats)}): {', '.join(str(c) for c in found_cats)}")
    zp = r.get("zone_progress")
    if zp is None and r.get("wyld_woods"):
        zp = {"wyld_woods": r["wyld_woods"]}
    zone_lines = []
    for zone, val in sorted((zp or {}).items()):
        val_str = json.dumps(val, ensure_ascii=False) if isinstance(val, (dict, list)) else str(val)
        if len(val_str) > 400:
            val_str = val_str[:397] + "..."
        if match_filter(f"{zone} {val_str}", flt):
            zone_lines.append(f"  - {zone}: {val_str}")
    if zone_lines:
        print(f"Zone Progress ({len(zone_lines)}):")
        for line in zone_lines:
            print(line)
    if r.get("found_souls"):
        print(f"Found Souls: {', '.join(r['found_souls'])}")

    cfg, _, cfg_uuid, instance_dir = _load_config()
    meta = d.get("meta") if isinstance(d.get("meta"), dict) else {}
    uuid = str(meta.get("uuid") or cfg_uuid or "").strip()
    profile_id = str(meta.get("profile_id") or cfg.get("profile_id") or "").strip()
    skyblocker_accessories = (
        mc_local.read_skyblocker_accessories(instance_dir, uuid, profile_id)
        if instance_dir is not None and uuid and profile_id
        else {}
    )
    hypixel_items = sb_rift_state.load_cached_hypixel_items_readonly(
        cache_dir=sb_prices.CACHE_DIR
    )
    extra_rift_accessories = sb_rift_state.extract_rift_accessories(
        d, skyblocker_accessories, hypixel_items
    )

    inv_items = list(r.get("inventory") or [])
    seen_inv_ids = {
        str(it.get("id") or "").strip().upper()
        for it in inv_items
        if isinstance(it, dict) and str(it.get("id") or "").strip()
    }
    ec_ids = {
        str(it.get("id") or "").strip().upper()
        for it in (r.get("ender_chest") or [])
        if isinstance(it, dict) and str(it.get("id") or "").strip()
    }
    for acc in extra_rift_accessories:
        acc_id = str(acc.get("id") or "").strip().upper()
        src = str(acc.get("source") or "")
        if not acc_id or acc_id in seen_inv_ids:
            continue
        if src == "api_ender_chest" or acc_id in ec_ids:
            continue
        inv_items.append(acc)
        seen_inv_ids.add(acc_id)

    for key, title in [("equipment", "Rift Equipment"), ("armor", "Rift Armor"), ("inventory", "Rift Inventory"), ("ender_chest", "Rift Enderchest")]:
        source_items = inv_items if key == "inventory" else (r.get(key) or [])
        items = [it for it in source_items if match_filter(it.get("name", "") + " " + it.get("id", ""), flt)]
        if items or not flt:
            print(f"=== {title} ({len(items)}) ===")
            for it in items:
                print(fmt_item_full(it))
    print(f"Vampire Slayer: Lv {vamp.get('level', 0)} ({vamp.get('xp', 0)} XP)")


def show_crimson(d: dict, flt):
    _, _, _, instance_dir = _load_config()
    effective_mode, _ = sb_ironman.resolve_profile_mode(d, "auto")
    insp = sb_combat.build_crimson_inspect(
        d,
        instance_dir=instance_dir,
        ironman=(effective_mode == "ironman"),
    )
    print(sb_combat.format_crimson_inspect(insp, flt=flt))


def show_minions(d: dict, flt):
    m = d["minions"]
    print(f"=== Minions | Unique Crafted: {m['unique_crafted']} | Next Slot: {m['next_slot_at']} (need {m['to_next_slot']}) ===")
    for k, v in (m.get("by_type") or {}).items():
        if match_filter(k, flt):
            print(f"- {k}: max Tier {v}")


def show_collections(d: dict, flt):
    colls = d.get("collections") or {}
    rows = [(cid, info) for cid, info in sorted(colls.items()) if match_filter(cid + " " + info.get("name", ""), flt)]
    print(f"=== Collections ({len(rows)} matching) ===")
    for cid, info in rows[:60]:
        print(f"- {info['name']} ({cid}): Tier {info['tier']}/{info['max_tier']} ({info['amount']:,})")
    if len(rows) > 60:
        print(f"... ({len(rows) - 60} more; pass --filter <keyword> to narrow)")


def _safe_int(val, default: int = 0) -> int:
    """Coerce numeric value to int, rejecting bools and returning default on malformed input."""
    if val is None or isinstance(val, bool):
        return default
    if isinstance(val, dict):
        if "current" in val:
            return _safe_int(val.get("current"), default)
        return default
    try:
        return int(val)
    except (TypeError, ValueError, OverflowError):
        try:
            return int(float(val))
        except (TypeError, ValueError, OverflowError):
            return default


def show_pets(d: dict, flt):
    raw_p = d.get("pets") if isinstance(d, dict) else None
    p = raw_p if isinstance(raw_p, dict) else {}
    raw_list = p.get("list")
    pets_list = raw_list if isinstance(raw_list, list) else []
    summary_missing = any(
        p.get(k) is None
        for k in ("pet_score", "pet_score_mf", "pet_score_sb_xp", "unique_pets", "max_level_pets")
    )
    needs_calc = summary_missing or any(
        isinstance(pet, dict) and (pet.get("level") is None or pet.get("max_level") is None)
        for pet in pets_list
    )
    pets_const = None
    if needs_calc:
        _, _, _, instance_dir = _load_config()
        pets_const, _ = sb_pets.load_pet_leveling_constants(
            instance_dir, cache_dir=sb_prices.CACHE_DIR, allow_network=False
        )
    score_info = sb_pets.compute_pet_score(pets_list, pets_const) if summary_missing else {}

    pet_score = _safe_int(p.get("pet_score"), score_info.get("pet_score", 0)) if p.get("pet_score") is not None else score_info["pet_score"]
    pet_mf = _safe_int(p.get("pet_score_mf"), score_info.get("magic_find", 0)) if p.get("pet_score_mf") is not None else score_info["magic_find"]
    pet_sb_xp = _safe_int(p.get("pet_score_sb_xp"), score_info.get("sb_xp", 0)) if p.get("pet_score_sb_xp") is not None else score_info["sb_xp"]
    unique_pets = _safe_int(p.get("unique_pets"), score_info.get("unique_pets", 0)) if p.get("unique_pets") is not None else score_info["unique_pets"]
    max_level_pets = _safe_int(p.get("max_level_pets"), score_info.get("max_level_pets", 0)) if p.get("max_level_pets") is not None else score_info["max_level_pets"]
    sacrificed = list(p.get("sacrificed_pets")) if isinstance(p.get("sacrificed_pets"), list) else []
    milestones = p.get("pet_milestones") if isinstance(p.get("pet_milestones"), dict) else {}

    pet_count = _safe_int(p.get("count"), len(pets_list)) if p.get("count") is not None else len(pets_list)
    print(f"=== Pets ({pet_count} total) | Active: {p.get('active', 'None')} ===")
    sac_suffix = f" ({', '.join(str(x) for x in sacrificed)})" if sacrificed else ""
    print(
        f"Pet Score: {pet_score} (+{pet_mf} MF | {pet_sb_xp} SB XP) | "
        f"Unique Pets: {unique_pets} | Max Level Pets: {max_level_pets} | "
        f"Sacrificed (George): {len(sacrificed)}{sac_suffix}"
    )
    if milestones:
        ms_parts = ", ".join(f"{k}: {fmt_num(v)}" for k, v in sorted(milestones.items()))
        print(f"Pet Milestones: {ms_parts}")

    for pet in pets_list:
        if not isinstance(pet, dict):
            continue
        lvl = pet.get("level")
        max_lvl = pet.get("max_level")
        if lvl is None or max_lvl is None:
            lvl, max_lvl = sb_pets.compute_pet_level(
                pet.get("type"), pet.get("tier"), pet.get("exp"), pets_const
            )
        extras = [f"XP: {fmt_num(pet.get('exp'))}", f"Item: {pet.get('heldItem') or 'None'}"]
        candy = _safe_int(pet.get("candyUsed"), 0)
        if candy > 0:
            extras.append(f"Candy: {candy}")
        if pet.get("skin"):
            extras.append(f"Skin: {pet['skin']}")
        tier_str = str(pet.get("tier") or "").title()
        line = (
            f"- [Lvl {lvl}/{max_lvl}] {tier_str} {pet.get('type')} ({', '.join(extras)})"
            + (" [ACTIVE]" if pet.get("active") else "")
        )
        if match_filter(line, flt):
            print(line)


def _load_config() -> tuple[dict, str, str, Path | None]:
    cfg = {}
    if CONFIG_PATH.is_file():
        try:
            loaded = json.loads(CONFIG_PATH.read_text(encoding="utf-8", errors="replace"))
            if isinstance(loaded, dict):
                cfg = loaded
        except (OSError, json.JSONDecodeError, ValueError):
            cfg = {}
    profile_name = str(cfg.get("profile_name") or "Banana").strip() or "Banana"
    uuid = str(cfg.get("uuid") or "").strip()
    instance_dir = mc_local.get_mc_instance_dir(cfg)
    return cfg, profile_name, uuid, instance_dir


def _fmt_duration(seconds: float) -> str:
    secs = max(0, int(seconds))
    if secs >= 86400:
        return f"{secs // 86400}d {(secs % 86400) // 3600}h"
    if secs >= 3600:
        return f"{secs // 3600}h {(secs % 3600) // 60}m"
    if secs >= 60:
        return f"{secs // 60}m"
    return f"{secs}s"


def _fmt_signed_num(val: float) -> str:
    sign = "+" if val >= 0 else "-"
    return f"{sign}{fmt_num(abs(val))}"


def show_dailies(_d, flt):
    _, profile_name, _, instance_dir = _load_config()
    conn = sb_ledger.init_db(DB_PATH)
    try:
        if instance_dir is not None and instance_dir.is_dir():
            bf = mc_local.backfill_logs(conn, instance_dir, default_profile=profile_name)
        else:
            bf = {"files_scanned": 0, "events_added": 0, "errors": []}
        summary = sb_ledger.get_daily_summary(conn, profile_name)
    finally:
        conn.close()

    et_day = summary.get("et_day")
    et_reset = summary.get("et_reset_in_str")
    et_part = f" | ET {et_day}, reset in {et_reset}" if (et_day and et_reset) else ""
    print(f"=== Dailies ({profile_name} | UTC {summary['utc_day']} | reset in {summary['reset_in_str']}{et_part}) ===")
    print(f"HOTM Comms: {summary['hotm_commissions']}/4 (ET)")
    print(f"HOTF Starlyn: {summary['hotf_starlyn_daily']}/3 (claims: {summary['hotf_starlyn_claims']})")
    print(f"Experiments (24h): Superpairs {summary['experiments_superpairs']}/1 | Addons: {summary['experiments_addon']}")
    free_rift = int(summary.get("rift_free_charges", 0) or 0)
    free_rift_part = f" ({free_rift} free)" if free_rift > 0 else ""
    rift_extra = (
        f" (last: {summary['last_rift_ago_str']} at {summary['last_rift_utc']})"
        if summary.get("last_rift_ago_str")
        else " (none recorded)"
    )
    print(f"Rift Infusions: {summary['rift_infusions']} used today{free_rift_part}{rift_extra}")
    fetchur = "DONE" if summary["fetchur_done"] else "Not done"
    puzzler = "DONE" if summary["puzzler_done"] else "Not done"
    print(f"Fetchur: {fetchur} (ET) | Puzzler: {puzzler} (24h)")
    if bf.get("errors"):
        print(f"Backfill warnings: {'; '.join(bf['errors'])}")

    events = [
        ev
        for ev in (summary.get("events_today") or [])
        if match_filter(f"{ev.get('utc_ts', '')} {ev.get('event_type', '')} {ev.get('detail', '')}", flt)
    ]
    print(f"Today's Events ({len(events)}):")
    if not events:
        print("  - None")
        return
    for ev in events:
        detail_part = f": {ev['detail']}" if ev.get("detail") else ""
        src_part = f" ({ev['source_file']})" if ev.get("source_file") else ""
        print(f"  - [{ev['utc_ts']}] {ev['event_type']}{detail_part}{src_part}")


def show_history(_d, flt, days: int = 7):
    _, profile_name, _, _ = _load_config()
    span = max(1, int(days))
    conn = sb_ledger.init_db(DB_PATH)
    try:
        rows = sb_ledger.get_history(conn, profile_name, days=span)
        vel = sb_ledger.get_velocity(conn, profile_name, days=span)
    finally:
        conn.close()

    filtered = [
        r
        for r in rows
        if match_filter(f"{r['utc_day']} {' '.join(r.get('milestones') or [])}", flt)
    ]
    print(f"=== History ({profile_name} | Last {span} day(s)) ===")
    if not filtered:
        print(f"No events recorded in the last {span} day(s).")
    else:
        print("UTC Date    | Comms | Starlyn | Exp   | Rift | NPCs | Milestones")
        for r in filtered:
            exp_str = f"{r['experiments_superpairs']}+{r['experiments_addon']}"
            npcs_str = ("F" if r["fetchur_done"] else "-") + "/" + ("P" if r["puzzler_done"] else "-")
            miles_str = ", ".join(r.get("milestones") or []) or "-"
            print(
                f"{r['utc_day']:<11} | {r['hotm_commissions']:>3}/4 | {r['hotf_starlyn_daily']:>5}/3 | "
                f"{exp_str:<5} | {r['rift_infusions']:>4} | {npcs_str:<4} | {miles_str}"
            )

    print(f"\nVelocity ({vel['sample_count']} snapshot(s), {vel['span_hours']:.1f}h span):")
    if vel["sample_count"] == 0:
        print("  No snapshots recorded yet (run `python tools/sb_sync.py` to start tracking velocity).")
        return
    print(
        f"  Δ SB Level: {vel['delta_sb_level']:+.2f} | "
        f"Δ Cash: {_fmt_signed_num(vel['delta_cash'])} | "
        f"Δ MP: {vel['delta_mp']:+d} | "
        f"Δ HOTM XP: {_fmt_signed_num(vel['delta_hotm_xp'])} ({fmt_num(vel['hotm_xp_per_day'])}/day)"
    )
    if vel["next_hotm_tier"] is not None:
        eta_str = f"{vel['eta_days_next_hotm']:.2f} days" if vel["eta_days_next_hotm"] is not None else "N/A (0 XP/day)"
        print(f"  ETA to HOTM {vel['next_hotm_tier']}: {eta_str}")
    else:
        print("  HOTM Tier: Max tier reached")


def show_local(_d, flt):
    cfg, profile_name, uuid, instance_dir = _load_config()
    profile_id = str(cfg.get("profile_id") or "").strip()
    pid = sb_watch.read_pid_file(PID_PATH)
    if pid is not None and sb_watch.is_pid_running(pid):
        watcher_status = f"RUNNING (PID {pid})"
    elif pid is not None:
        watcher_status = f"STOPPED (stale PID {pid})"
    else:
        watcher_status = "STOPPED"

    conn = sb_ledger.init_db(DB_PATH)
    try:
        heartbeat = sb_ledger.get_state(conn, "last_heartbeat_utc") or "never"
        if instance_dir is None or not instance_dir.is_dir():
            print(f"=== Local Telemetry ({profile_name}) ===")
            print(f"Watcher: {watcher_status} | Last heartbeat (UTC): {heartbeat}")
            print("Local mods unavailable: mc_instance_dir is not configured or missing.")
            return
        snap = mc_local.read_all_local_snapshots(
            instance_dir, uuid, profile_name, conn=conn, profile_id=profile_id
        )
    finally:
        conn.close()

    print(f"=== Local Telemetry ({profile_name}) ===")
    print(f"Watcher: {watcher_status} | Last heartbeat (UTC): {heartbeat}")

    # SkyHanni real computed stats (last-worn-gear caveat)
    stats = snap.get("stats") or {}
    stat_items = [
        (k, v)
        for k, v in stats.items()
        if match_filter(k, flt)
    ]
    print("\nSkyHanni Real Computed Stats (reflects gear/pet last worn in-game):")
    if not stat_items:
        print("  - None")
    else:
        formatted_stats = [
            f"{k}: {int(v) if isinstance(v, (int, float)) and float(v).is_integer() else v}"
            for k, v in stat_items
        ]
        for i in range(0, len(formatted_stats), 5):
            print("  " + " | ".join(formatted_stats[i : i + 5]))

    # Placed Minions
    minions = [
        m for m in (snap.get("placed_minions") or [])
        if match_filter(f"{m.get('name', '')} {m.get('pos', '')}", flt)
    ]
    print(f"\nPlaced Minions ({len(minions)}):")
    if not minions:
        print("  - None")
    else:
        for m in minions:
            print(f"  - {m.get('name') or 'Unknown'} @ {m.get('pos')}")

    # 7 Kings
    kings_talked = snap.get("kings_talked_to") or []
    kings_suffix = f" ({', '.join(kings_talked)})" if kings_talked else ""
    print(f"\n7 Kings: {snap.get('kings_met', 0)}/7 met{kings_suffix}")

    # Bazaar Orders
    bz = snap.get("bazaar_orders") or {}
    buy_orders = bz.get("buy_orders") or {}
    sell_offers = bz.get("sell_offers") or {}
    print(f"Bazaar Orders: {bz.get('buy_count', 0)} buy | {bz.get('sell_count', 0)} sell")
    for label, orders in [("Buy", buy_orders), ("Sell", sell_offers)]:
        for item_key, order_info in orders.items():
            if match_filter(f"{label} {item_key}", flt):
                print(f"  - [{label}] {item_key}: {order_info}")

    # Crystal Nucleus
    crystals = snap.get("crystals") or {}
    crystal_items = [(k, v) for k, v in crystals.items() if match_filter(f"{k} {v}", flt)]
    if crystal_items:
        c_str = ", ".join(f"{k}={v}" for k, v in crystal_items)
        print(f"Crystal Nucleus: {c_str}")
    else:
        print("Crystal Nucleus: None")

    # Personal Compactor
    pc = snap.get("personal_compactor") or {}
    pc_thresh = pc.get("sack_threshold") or {}
    pc_items = pc.get("items") or {}
    print("Personal Compactor:")
    if not pc_items and not pc_thresh:
        print("  - None")
    else:
        for cat in sorted(set(pc_thresh.keys()) | set(pc_items.keys())):
            raw_cat = pc_items.get(cat)
            if isinstance(raw_cat, dict):
                enabled = sorted(k.removeprefix("item:") for k, on in raw_cat.items() if on)
            elif isinstance(raw_cat, list):
                enabled = [str(x).removeprefix("item:") for x in raw_cat]
            else:
                enabled = []
            enabled = [x for x in enabled if match_filter(f"{cat} {x}", flt)]
            thresh_str = f"sack_threshold={pc_thresh[cat]}" if cat in pc_thresh else ""
            items_str = ", ".join(enabled) if enabled else "none"
            meta_str = f" ({thresh_str})" if thresh_str else ""
            print(f"  - {cat}{meta_str}: {items_str}")

    # Cookie / GodPot timers
    effects = snap.get("effects") or {}
    now_ms = int(datetime.datetime.now(datetime.timezone.utc).timestamp() * 1000)
    cookie_exp = effects.get("boosterCookieExpireTime") or 0
    if isinstance(cookie_exp, (int, float)) and cookie_exp > now_ms:
        cookie_str = f"{_fmt_duration((cookie_exp - now_ms) / 1000)} remaining"
    else:
        cookie_str = "OFF"
    god_dur = effects.get("godPotionDuration") or 0
    if isinstance(god_dur, (int, float)) and god_dur > 0:
        god_str = f"{_fmt_duration(god_dur / 1000)} remaining"
    else:
        god_str = "OFF"
    print(f"Effects: Cookie {cookie_str} | GodPot {god_str}")

    # Community Center & Local Currency/Chests summary
    cc = snap.get("community_center") or {}
    if cc:
        bits_avail = cc.get("bitsAvailable")
        if isinstance(bits_avail, dict):
            bits_val = bits_avail.get(profile_name, 0)
            bits_str = int(bits_val) if isinstance(bits_val, (int, float)) else 0
        else:
            bits_str = bits_avail if bits_avail else 0
        print(f"Community Center: Rank={cc.get('rank', 'N/A')} | Gems={cc.get('gems', 0)} | BitsAvail={bits_str}")

    # Local Forge (SkyBlockAPI offline-live)
    local_forge = snap.get("local_forge") or []
    if local_forge:
        ready_cnt = sum(1 for s in local_forge if s.get("ready"))
        print(f"Local Forge (SkyBlockAPI): {len(local_forge)} active ({ready_cnt} ready)")
        for s in local_forge:
            st = "READY" if s.get("ready") else f"{_fmt_duration(s.get('remaining_sec', 0))} left"
            print(f"  - Slot {s.get('slot')}: {s.get('item_id')} ({st})")

    # Croesus Unopened (<72h)
    croesus = snap.get("croesus_unopened") or []
    if croesus:
        print(f"Croesus Unopened (<{CROESUS_WINDOW_HOURS}h): {len(croesus)} chest(s) waiting!")
        for r in croesus:
            print(f"  - {r.get('floor')}: expires in ~{_fmt_duration(r.get('expires_in_sec', 0))}")

    # MarketGuard pending orders & profit
    mg = snap.get("marketguard") or {}
    mg_bz = mg.get("pending_bazaar_orders") or []
    mg_ah = mg.get("pending_auction_listings") or []
    mg_bz_prof = float(mg.get("bazaar_all_time_profit") or 0.0)
    mg_ah_prof = float(mg.get("ah_all_time_profit") or 0.0)
    if mg_bz or mg_ah or mg_bz_prof or mg_ah_prof:
        print(
            f"MarketGuard: Pending BZ={len(mg_bz)} | Pending AH={len(mg_ah)} | "
            f"All-Time Profit BZ={_fmt_signed_num(mg_bz_prof)} / AH={_fmt_signed_num(mg_ah_prof)}"
        )
        for o in mg_bz[:10]:
            if match_filter(f"{o.get('kind', '')} {o.get('itemName', '')}", flt):
                print(
                    f"  - [{o.get('kind')}] {o.get('itemName')} x{o.get('quantity', 0)} "
                    f"(~{fmt_num(o.get('quotedTotalCoins'))})"
                )
    curr = snap.get("local_currency") or {}
    if curr:
        print(
            f"Local Currency (client snapshot): Purse={fmt_num(curr.get('purse'))} | "
            f"CoopBank={fmt_num(curr.get('coopBank'))} | Motes={fmt_num(curr.get('motes'))} | "
            f"Bits={fmt_num(curr.get('bits'))}"
        )
    print(
        f"SkyOcean Island Chests: {snap.get('island_chests_total_items', 0):,} item(s) "
        f"across {snap.get('island_chests_count', 0):,} stack(s)"
    )

    if snap.get("errors"):
        print(f"Warnings: {'; '.join(snap['errors'])}")


def show_island_chests(_d, flt):
    cfg, profile_name, uuid, instance_dir = _load_config()
    profile_id = str(cfg.get("profile_id") or "").strip()
    if instance_dir is None or not instance_dir.is_dir():
        print(f"=== Island Chests ({profile_name}) ===")
        print("SkyOcean chests unavailable: mc_instance_dir is not configured or missing.")
        return

    items = mc_local.read_skyocean_chests(instance_dir, uuid, profile_name)
    grouped: dict[tuple[str, str], dict] = {}
    matched_stacks = 0
    for it in items:
        name = str(it.get("name") or "Unknown")
        sb_id = str(it.get("id") or "")
        if not match_filter(f"{name} {sb_id}", flt):
            continue
        matched_stacks += 1
        key = (name, sb_id)
        entry = grouped.get(key)
        if entry is None:
            entry = {"name": name, "id": sb_id, "total": 0, "coords": []}
            grouped[key] = entry
        entry["total"] += int(it.get("count", 1) or 1)
        pos = it.get("pos")
        if pos is not None and pos not in entry["coords"]:
            entry["coords"].append(pos)

    total_qty = sum(e["total"] for e in grouped.values())
    print(
        f"=== Island Chests ({profile_name} | {len(grouped)} unique item(s), "
        f"{total_qty:,} total across {matched_stacks} stack(s)) ==="
    )
    if not grouped:
        print("  - None")
        return
    for e in sorted(grouped.values(), key=lambda x: (-x["total"], x["name"].lower())):
        coords_shown = ", ".join(str(c) for c in e["coords"][:3]) or "unknown"
        extra = f" (+{len(e['coords']) - 3} more chest(s))" if len(e["coords"]) > 3 else ""
        id_part = f" ({e['id']})" if e["id"] else ""
        print(f"- {e['name']}{id_part} x{e['total']:,} @ {coords_shown}{extra}")


def _parse_exclude_topics(raw: str | None) -> set[str]:
    if not raw:
        return set()
    return {part.strip().lower() for part in str(raw).split(",") if part.strip()}


def _read_json_optional(path: Path) -> dict | None:
    if not path.is_file():
        return None
    try:
        loaded = json.loads(path.read_text(encoding="utf-8", errors="replace"))
        return loaded if isinstance(loaded, dict) else None
    except (OSError, json.JSONDecodeError, ValueError):
        return None


def _load_local_shards_optional(instance_dir: Path | None) -> dict:
    if instance_dir is not None:
        local_path = instance_dir / "skyhanni" / "neurepo" / "constants" / "attribute_shards.json"
        data = _read_json_optional(local_path)
        if data is not None:
            return data
    cached = _read_json_optional(sb_prices.CACHE_DIR / "neu_attribute_shards.json")
    return cached if cached is not None else {}


def _fmt_election_candidate(cand: dict | None) -> str:
    if not isinstance(cand, dict):
        return "N/A"
    cid = str(cand.get("id") or "").strip()
    if not cid:
        return "N/A"
    name = cid.replace("_", " ").title()
    perks = [str(p).strip() for p in (cand.get("perks") or []) if str(p).strip()]
    return f"{name} ({', '.join(perks)})" if perks else name


def _watcher_status_text() -> str:
    pid = sb_watch.read_pid_file(PID_PATH)
    if pid is not None and sb_watch.is_pid_running(pid):
        return f"RUNNING (PID {pid})"
    if pid is not None:
        return f"STOPPED (stale PID {pid})"
    return "STOPPED"


def show_briefing(_d, flt, *, exclude_topic: str | None = None, no_tip: bool = False):
    """Print a compact offline-live session briefing and optionally 1 off-topic tip."""
    cfg, profile_name, uuid, instance_dir = _load_config()
    profile_id = str(cfg.get("profile_id") or "").strip()
    watcher_status = _watcher_status_text()
    has_instance = instance_dir is not None and instance_dir.is_dir()
    now_utc = datetime.datetime.now(datetime.timezone.utc)

    tip: dict | None = None
    conn = sb_ledger.init_db(DB_PATH)
    try:
        if has_instance:
            bf = mc_local.backfill_logs(conn, instance_dir, default_profile=profile_name)
            snap = mc_local.read_all_local_snapshots(
                instance_dir, uuid, profile_name, conn=conn, profile_id=profile_id
            )
            attributes = mc_local.read_skyblockapi_attributes(instance_dir, uuid, profile_name)
        else:
            bf = {"files_scanned": 0, "events_added": 0, "errors": []}
            snap = {}
            attributes = {}

        summary = sb_ledger.get_daily_summary(conn, profile_name)
        heartbeat = sb_ledger.get_state(conn, "last_heartbeat_utc") or "never"

        if not no_tip:
            ctx = {
                "detail": _read_json_optional(DETAIL_PATH),
                "local_mods": snap or None,
                "daily_summary": summary,
                "attributes": attributes,
                "shards_catalog": _load_local_shards_optional(instance_dir if has_instance else None),
                "now_utc": now_utc,
            }
            tip = sb_tip.get_briefing_tip(
                conn,
                profile_name,
                ctx,
                exclude_topics=_parse_exclude_topics(exclude_topic),
                dry_run=False,
            )
    finally:
        conn.close()

    et_day = summary.get("et_day")
    et_reset = summary.get("et_reset_in_str")
    et_part = f" | ET {et_day}, reset in {et_reset}" if (et_day and et_reset) else ""
    print(f"=== Session Briefing ({profile_name} | UTC {summary['utc_day']} | reset in {summary['reset_in_str']}{et_part}) ===")
    print(f"Watcher: {watcher_status} | Heartbeat: {heartbeat} | Backfill: +{bf.get('events_added', 0)} event(s)")
    print(
        f"Dailies: HOTM Comms {summary['hotm_commissions']}/4 (ET) | "
        f"HOTF Starlyn {summary['hotf_starlyn_daily']}/3 | "
        f"Exp (24h) {summary['experiments_superpairs']}/1 (+{summary['experiments_addon']} addon)"
    )
    free_rift = int(summary.get("rift_free_charges", 0) or 0)
    rift_note = f"last {summary['last_rift_ago_str']}" if summary.get("last_rift_ago_str") else "none recorded"
    if free_rift > 0:
        rift_note = f"{free_rift} free, {rift_note}"
    print(
        f"NPCs & Rift: Fetchur {'DONE' if summary['fetchur_done'] else 'Todo'} (ET) | "
        f"Puzzler {'DONE' if summary['puzzler_done'] else 'Todo'} (24h) | "
        f"Rift Infusions {summary['rift_infusions']} ({rift_note})"
    )

    election = snap.get("local_election") or {}
    mayor_str = _fmt_election_candidate(election.get("mayor"))
    minister_str = _fmt_election_candidate(election.get("minister"))
    now_ms = int(now_utc.timestamp() * 1000)
    next_mayor_ms = int(election.get("next_mayor_time") or 0)
    next_str = f" | next in {_fmt_duration((next_mayor_ms - now_ms) / 1000)}" if next_mayor_ms > now_ms else ""
    print(f"Election: Mayor {mayor_str} | Minister {minister_str}{next_str}")
    cal_res = sb_calendar.compute_calendar_events(
        now_utc, election=election or None, window_hours=2.0
    )
    print(sb_calendar.format_briefing_calendar_line(cal_res, horizon_hours=2.0))

    effects = snap.get("effects") or {}
    cookie_exp = effects.get("boosterCookieExpireTime") or 0
    cookie_str = (
        _fmt_duration((cookie_exp - now_ms) / 1000)
        if isinstance(cookie_exp, (int, float)) and cookie_exp > now_ms
        else "OFF"
    )
    god_dur = effects.get("godPotionDuration") or 0
    god_str = _fmt_duration(god_dur / 1000) if isinstance(god_dur, (int, float)) and god_dur > 0 else "OFF"
    curr = snap.get("local_currency") or {}
    curr_str = (
        f" | Purse {fmt_num(curr.get('purse'))} | Bank {fmt_num(curr.get('coopBank'))}"
        if curr
        else ""
    )
    print(f"Effects: Cookie {cookie_str} | GodPot {god_str}{curr_str}")

    local_forge = snap.get("local_forge") or []
    if local_forge:
        ready_cnt = sum(1 for s in local_forge if s.get("ready"))
        slots_preview = ", ".join(
            f"#{s.get('slot')} {s.get('item_id')} ({'READY' if s.get('ready') else _fmt_duration(s.get('remaining_sec', 0))})"
            for s in local_forge[:4]
        )
        more_forge = f" (+{len(local_forge) - 4} more)" if len(local_forge) > 4 else ""
        print(f"Local Forge: {len(local_forge)} active ({ready_cnt} ready) — {slots_preview}{more_forge}")
    else:
        print("Local Forge: 0 active")

    croesus = snap.get("croesus_unopened") or []
    if croesus:
        floors_preview = ", ".join(
            f"{r.get('floor')} (~{_fmt_duration(r.get('expires_in_sec', 0))})"
            for r in croesus[:4]
        )
        print(f"Croesus (<{CROESUS_WINDOW_HOURS}h): {len(croesus)} unopened — {floors_preview}")
    else:
        print(f"Croesus (<{CROESUS_WINDOW_HOURS}h): 0 unopened")

    mg = snap.get("marketguard") or {}
    mg_bz = mg.get("pending_bazaar_orders") or []
    mg_ah = mg.get("pending_auction_listings") or []
    mg_bz_prof = float(mg.get("bazaar_all_time_profit") or 0.0)
    mg_ah_prof = float(mg.get("ah_all_time_profit") or 0.0)
    if mg_bz or mg_ah or mg_bz_prof != 0.0 or mg_ah_prof != 0.0:
        print(
            f"MarketGuard: Pending BZ={len(mg_bz)} | AH={len(mg_ah)} | "
            f"Profit BZ={_fmt_signed_num(mg_bz_prof)} / AH={_fmt_signed_num(mg_ah_prof)}"
        )

    if has_instance:
        print(
            f"Local Mods: Placed Minions {len(snap.get('placed_minions') or [])} | "
            f"7 Kings {snap.get('kings_met', 0)}/7 | "
            f"Island Chests {snap.get('island_chests_total_items', 0):,} item(s)"
        )
    else:
        print("Local Mods: unavailable (mc_instance_dir missing)")

    warnings = [*(bf.get("errors") or []), *(snap.get("errors") or [])]
    if warnings:
        print(f"Warnings: {'; '.join(warnings)}")

    if tip is not None:
        print(sb_tip.format_tip(tip))


def show_attributes(_d, flt, *, owned_only: bool = False):
    """Display Hunting Box (owned) and syphoned Attribute Shards from local mods + NEU catalog."""
    _, profile_name, uuid, instance_dir = _load_config()
    skyblockapi_loaded = (
        instance_dir is not None
        and (Path(instance_dir) / "config" / "skyblockapi" / "attribute_data.json").is_file()
    )
    user_attributes = (
        mc_local.read_skyblockapi_attributes(instance_dir, uuid, profile_name)
        if instance_dir is not None and uuid and profile_name
        else {}
    )
    try:
        shards_catalog = sb_prices.load_attribute_shards(instance_dir)
    except Exception:
        shards_catalog = {}
    if not isinstance(shards_catalog, dict):
        shards_catalog = {}
    try:
        lore_map, lore_loaded = sb_shards.load_shard_lore_map(
            shards_catalog, instance_dir=instance_dir
        )
    except Exception:
        lore_map, lore_loaded = {}, False
    res = sb_shards.compute_attributes_overview(
        shards_catalog,
        user_attributes,
        lore_map=lore_map,
        flt=flt,
        owned_only=owned_only,
        skyblockapi_loaded=skyblockapi_loaded,
        lore_loaded=lore_loaded,
    )
    print(sb_shards.format_attributes_overview(res))


def show_skills(d: dict, flt):
    lv = d.get("leveling") or {}
    vis = ((d.get("meta") or {}).get("api_visibility") or {})
    sb_lvl = lv.get("sb_level") if lv.get("sb_level") is not None else 0
    sb_xp = lv.get("sb_xp") if lv.get("sb_xp") is not None else 0
    skill_avg = lv.get("skill_avg") if lv.get("skill_avg") is not None else 0
    print(f"=== Skills | SB Level: {sb_lvl} ({fmt_num(sb_xp)} XP) | Skill Avg: {skill_avg} ===")
    if vis.get("skills") is False:
        print("Skills API is OFF — enable in SkyBlock Settings -> API Settings.")
    skills = lv.get("skills") or {}
    matched = [(k, v) for k, v in sorted(skills.items()) if match_filter(str(k), flt)]
    if not matched:
        print("  - None")
        return
    for name, info in matched:
        if isinstance(info, dict):
            lvl = info.get("level", 0)
            xp = info.get("xp", 0)
            print(f"  - {name}: Lv {lvl} ({fmt_num(xp)} XP)")
        else:
            print(f"  - {name}: Lv {info}")


def _fmt_floor_key(floor_key: str) -> str:
    s = str(floor_key).strip()
    if s == "0":
        return "Entrance"
    if s.isdigit():
        return f"F{s}"
    if s.lower() == "total":
        return "Total"
    return s


def _floor_sort_key(floor_key: str) -> tuple[int, int, str]:
    s = str(floor_key).strip()
    if s.isdigit():
        return (0, int(s), s)
    if s.lower() == "total":
        return (2, 0, s)
    return (1, 0, s)


def _fmt_ms(ms: int | float | None) -> str:
    """Format milliseconds into compact human duration (e.g. 03m 01s or 4.41s)."""
    total_ms = _safe_int(ms, -1)
    if total_ms < 0:
        return "N/A"
    if total_ms < 60_000:
        return f"{total_ms / 1000:.2f}s"
    total_secs = total_ms // 1000
    hrs, rem = divmod(total_secs, 3600)
    mins, secs = divmod(rem, 60)
    if hrs > 0:
        return f"{hrs}h {mins:02d}m {secs:02d}s"
    return f"{mins:02d}m {secs:02d}s"


def _load_fairy_soul_island_totals(instance_dir: Path | None) -> tuple[dict[str, int], str]:
    """Load coordinate Fairy Soul island counts from SkyHanni island_graphs or built-in fallback."""
    if instance_dir is not None:
        graphs_dir = Path(instance_dir) / "skyhanni" / "shrepo" / "constants" / "island_graphs"
        if graphs_dir.is_dir():
            counts: dict[str, int] = {}
            for p in sorted(graphs_dir.glob("*.json")):
                try:
                    data = json.loads(p.read_text(encoding="utf-8", errors="replace"))
                except (OSError, json.JSONDecodeError, ValueError):
                    continue
                if isinstance(data, list):
                    nodes = data
                elif isinstance(data, dict):
                    raw_nodes = data.get("nodes")
                    if isinstance(raw_nodes, list):
                        nodes = raw_nodes
                    elif isinstance(raw_nodes, dict):
                        nodes = raw_nodes.values()
                    else:
                        nodes = data.values()
                else:
                    continue
                cnt = sum(
                    1
                    for n in nodes
                    if isinstance(n, dict)
                    and isinstance(n.get("Tags"), (list, tuple, set))
                    and "fairy_soul" in n["Tags"]
                )
                if cnt > 0:
                    counts[p.stem.upper()] = cnt
            if counts:
                return counts, "SkyHanni island_graphs"
    return dict(BUILTIN_FAIRY_SOUL_ISLANDS), "built-in"


def _fairy_soul_island_found(sh_total_found: dict[str, int], isl: str) -> int:
    if isl in sh_total_found:
        return sh_total_found[isl]
    if isl == "GOLEMFORGE" and "GOLD_MINES" in sh_total_found:
        return sh_total_found["GOLD_MINES"]
    return 0


def show_fairy_souls(d: dict | None, flt):
    """Display Fairy Soul progress (offline-capable), auto-pathfind setup, and 18 non-coord souls."""
    _, profile_name, uuid, instance_dir = _load_config()
    island_totals, totals_src = _load_fairy_soul_island_totals(instance_dir)
    sh_data = (
        mc_local.read_skyhanni_fairy_souls(instance_dir, uuid, profile_name)
        if instance_dir is not None
        else {}
    )
    if not sh_data:
        fast_status = "UNKNOWN"
    elif sh_data.get("fast_fairy_souls_enabled"):
        fast_status = "ON"
    else:
        fast_status = "OFF"

    raw_tf = sh_data.get("total_found") if isinstance(sh_data, dict) else None
    sh_total_found = {
        str(k).strip().upper(): _safe_int(v, 0)
        for k, v in (raw_tf if isinstance(raw_tf, dict) else {}).items()
    }

    detail = d if isinstance(d, dict) else _read_json_optional(DETAIL_PATH)
    misc = (detail.get("misc") or {}) if isinstance(detail, dict) and isinstance(detail.get("misc"), dict) else {}
    api_val = misc.get("fairy_souls")
    if api_val is not None and not isinstance(api_val, bool):
        collected = _safe_int(api_val, 0)
        source_note = "API cached"
    else:
        collected = sum(sh_total_found.values())
        source_note = "SkyHanni sum" if sh_total_found else "no cache/mod data"

    coord_total = sum(island_totals.values())
    coord_found = sum(_fairy_soul_island_found(sh_total_found, isl) for isl in island_totals)
    print(
        f"=== Fairy Souls | Collected: {collected} / {TOTAL_FAIRY_SOULS} ({source_note}) | "
        f"Coord Islands ({totals_src}): {coord_found}/{coord_total} ==="
    )

    rows = []
    for isl, total in island_totals.items():
        if not match_filter(f"{isl} {isl.replace('_', ' ')}", flt):
            continue
        found = _fairy_soul_island_found(sh_total_found, isl)
        missing = max(0, total - found)
        rows.append((isl, found, total, missing))
    rows.sort(key=lambda r: (-r[3], -r[2], r[0]))

    print(f"Per-Island Breakdown ({len(rows)}):")
    if not rows:
        print("  - None matching filter")
    else:
        for isl, found, total, missing in rows:
            print(f"  - {isl}: {found}/{total} ({missing} missing)")

    print("\nMod Auto-Pathfind Setup:")
    print(f"  SkyHanni Fast Fairy Souls: {fast_status}")
    print("  - /sh -> Misc -> Fast Fairy Souls (or /shnavall Fairy Soul)")
    print("  - /sbmenu -> Quest Log -> Fairy Souls Guide (syncs per-island found counts)")
    print("  - /shsoulsreloadpath | /shsoulsfoundall | /shsoulsreset")
    print(
        "  - Skyblocker: /skyblocker config -> Helpers -> Fairy Souls Helper -> Enable Fairy Souls Helper "
        "& Dungeons -> Secret Waypoints -> Enable Fairy Soul Waypoints"
    )

    print("\n18 Non-Coordinate / Special Fairy Souls Guide:")
    for label, desc in _NON_COORD_FAIRY_SOULS:
        print(f"  - {label}: {desc}")


def show_bestiary(d: dict, flt, *, show_all: bool = False):
    """Display Bestiary kills, families, milestone, and top/filtered mob families."""
    raw_b = d.get("bestiary") if isinstance(d, dict) else None
    b = raw_b if isinstance(raw_b, dict) else {}
    kills_raw = b.get("kills")
    kills = kills_raw if isinstance(kills_raw, dict) else {}
    deaths_raw = b.get("deaths")
    deaths = deaths_raw if isinstance(deaths_raw, dict) else {}
    norm_kills = {str(mob): _safe_int(cnt, 0) for mob, cnt in kills.items()}
    total_kills = (
        _safe_int(b.get("total_kills"), 0)
        if b.get("total_kills") is not None
        else sum(norm_kills.values())
    )
    families_count = (
        _safe_int(b.get("families_count"), 0)
        if b.get("families_count") is not None
        else sum(1 for v in norm_kills.values() if v > 0)
    )
    milestone = b.get("milestone")
    ms_str = ""
    if isinstance(milestone, dict) and milestone:
        if "last_claimed_milestone" in milestone:
            ms_str = f" | Milestone: {milestone['last_claimed_milestone']}"
        else:
            ms_str = f" | Milestone: {json.dumps(milestone, ensure_ascii=False)}"
    print(f"=== Bestiary | Total Kills: {total_kills:,} | Families: {families_count}{ms_str} ===")

    if not norm_kills and not flt:
        print("Bestiary data is empty in API (none recorded or unavailable).")
        return

    rows = [
        (mob, cnt)
        for mob, cnt in norm_kills.items()
        if match_filter(mob, flt) and (flt or show_all or cnt > 0)
    ]
    rows.sort(key=lambda kv: (-kv[1], kv[0].lower()))
    shown = rows if (flt or show_all) else rows[:30]
    if not shown:
        print("  - None")
        return
    for mob, cnt in shown:
        d_cnt = _safe_int(deaths.get(mob), 0)
        d_str = f" ({d_cnt:,} deaths)" if d_cnt > 0 else ""
        print(f"  - {mob}: {cnt:,} kills{d_str}")
    if len(rows) > len(shown):
        print(f"... ({len(rows) - len(shown)} more hidden; pass --filter <keyword> or --all to show all)")


def show_essence(d: dict, flt, *, show_all: bool = False):
    """Display Essence balances (sorted desc) and unlocked Essence Shop perks."""
    raw_e = d.get("essence") if isinstance(d, dict) else None
    e = raw_e if isinstance(raw_e, dict) else {}
    raw_bal = e.get("balances")
    raw_perks = e.get("perks")
    balances = {
        str(k): _safe_int(v, 0)
        for k, v in (raw_bal if isinstance(raw_bal, dict) else {}).items()
    }
    perks = {
        str(k): _safe_int(v, 0)
        for k, v in (raw_perks if isinstance(raw_perks, dict) else {}).items()
    }
    total_ess = sum(balances.values())
    print(f"=== Essence ({len(balances)} types, {total_ess:,} total | {len(perks)} perks) ===")
    if not balances:
        print("Essence balances are empty in API (none recorded or Essence API unavailable).")
    else:
        bal_rows = [
            (k, v)
            for k, v in balances.items()
            if match_filter(k, flt) and (flt or show_all or v > 0)
        ]
        bal_rows.sort(key=lambda kv: (-kv[1], kv[0].lower()))
        print(f"Balances ({len(bal_rows)}):")
        if not bal_rows:
            msg = "None (pass --all to show zero balances)" if not flt and not show_all else "None"
            print(f"  - {msg}")
        else:
            for k, v in bal_rows:
                print(f"  - {k}: {v:,}")

    perk_rows = [(k, v) for k, v in sorted(perks.items()) if match_filter(k, flt)]
    print(f"Unlocked Perks ({len(perk_rows)}):")
    if not perk_rows:
        print("  - None")
    else:
        for k, v in perk_rows:
            print(f"  - {k}: Lv {v}")


def _format_floor_stat_suffix(floor_key: str, best_scores: dict, fastest_s_plus: dict) -> str:
    parts = []
    if isinstance(best_scores, dict):
        bs = best_scores.get(floor_key)
        if bs is not None and not isinstance(bs, bool):
            bs_val = _safe_int(bs, -1)
            if bs_val >= 0:
                parts.append(f"Best: {bs_val}")
    if isinstance(fastest_s_plus, dict):
        ft = fastest_s_plus.get(floor_key)
        if ft is not None:
            ft_str = _fmt_ms(ft)
            if ft_str != "N/A":
                parts.append(f"S+: {ft_str}")
    return f" ({', '.join(parts)})" if parts else ""


def show_dungeons(d: dict, flt):
    raw_c = d.get("combat") if isinstance(d, dict) else None
    c = raw_c if isinstance(raw_c, dict) else {}
    cata_lvl = c.get("catacombs_level") if c.get("catacombs_level") is not None else 0
    cata_xp = c.get("catacombs_xp") if c.get("catacombs_xp") is not None else 0
    print(f"=== Dungeons | Catacombs Lv {cata_lvl} ({fmt_num(cata_xp)} XP) ===")
    sel_class = c.get("selected_dungeon_class") or "None"
    secrets = _safe_int(c.get("dungeon_secrets"), 0)
    print(f"Selected Class: {sel_class} | Secrets: {secrets:,}")

    classes = c.get("classes") if isinstance(c.get("classes"), dict) else {}
    matched_classes = [(k, v) for k, v in sorted(classes.items()) if match_filter(str(k), flt)]
    print(f"Classes ({len(matched_classes)}):")
    if not matched_classes:
        print("  - None")
    else:
        for cname, info in matched_classes:
            if isinstance(info, dict):
                print(f"  - {cname}: Lv {info.get('level', 0)} ({fmt_num(info.get('xp', 0))} XP)")
            else:
                print(f"  - {cname}: Lv {info}")

    floors = c.get("floor_completions") if isinstance(c.get("floor_completions"), dict) else {}
    best_scores = c.get("best_score") if isinstance(c.get("best_score"), dict) else {}
    fastest_s_plus = c.get("fastest_time_s_plus") if isinstance(c.get("fastest_time_s_plus"), dict) else {}
    matched_floors = [
        (k, v)
        for k, v in sorted(floors.items(), key=lambda kv: _floor_sort_key(kv[0]))
        if match_filter(f"{k} {_fmt_floor_key(k)}", flt)
    ]
    print(f"Floor Completions ({len(matched_floors)}):")
    if not matched_floors:
        print("  - None")
    else:
        for fk, cnt in matched_floors:
            cnt_str = f"{_safe_int(cnt, 0):,}"
            suffix = _format_floor_stat_suffix(fk, best_scores, fastest_s_plus)
            print(f"  - {_fmt_floor_key(fk)}: {cnt_str}{suffix}")

    master = c.get("master_catacombs") if isinstance(c.get("master_catacombs"), dict) else {}
    m_floors = master.get("floor_completions") if isinstance(master.get("floor_completions"), dict) else {}
    if m_floors:
        m_best = master.get("best_score") if isinstance(master.get("best_score"), dict) else {}
        m_fast = master.get("fastest_time_s_plus") if isinstance(master.get("fastest_time_s_plus"), dict) else {}
        matched_master = [
            (k, v)
            for k, v in sorted(m_floors.items(), key=lambda kv: _floor_sort_key(kv[0]))
            if match_filter(f"{k} M{k}", flt)
        ]
        print(f"Master Mode Completions ({len(matched_master)}):")
        if not matched_master:
            print("  - None")
        else:
            for fk, cnt in matched_master:
                label = "Total" if str(fk).lower() == "total" else f"M{fk}"
                suffix = _format_floor_stat_suffix(fk, m_best, m_fast)
                print(f"  - {label}: {_safe_int(cnt, 0):,}{suffix}")

    cfg, _, cfg_uuid, instance_dir = _load_config()
    meta = d.get("meta") if isinstance(d, dict) and isinstance(d.get("meta"), dict) else {}
    uuid = str(meta.get("uuid") or cfg_uuid or "").strip()
    profile_id = str(meta.get("profile_id") or cfg.get("profile_id") or "").strip()
    splits: dict = {}
    if instance_dir is not None and instance_dir.is_dir() and uuid and profile_id:
        try:
            raw_splits = mc_local.read_skyblocker_dungeon_splits(instance_dir, uuid, profile_id)
            splits = raw_splits if isinstance(raw_splits, dict) else {}
        except Exception:
            splits = {}
    if splits:
        split_lines = []
        for floor_name, floor_splits in sorted(
            splits.items(),
            key=lambda kv: _floor_sort_key(kv[0].lstrip("FMfm")),
        ):
            if not isinstance(floor_splits, dict) or not floor_splits:
                continue
            formatted = [
                f"{sk.removeprefix('skyblocker.dungeons.splits.')}: {_fmt_ms(ms)}"
                for sk, ms in sorted(floor_splits.items())
            ]
            line_text = f"{floor_name}: {', '.join(formatted)}"
            if match_filter(line_text, flt):
                split_lines.append(line_text)
        if split_lines:
            print(f"Skyblocker Split PBs ({len(split_lines)}):")
            for line_text in split_lines:
                print(f"  - {line_text}")


def _collect_local_slayer_meters(d: dict | None) -> dict[str, dict]:
    """Read SkyBlockAPI and SkyHanni slayer RNG meter info for known slayer types."""
    _, cfg_profile, cfg_uuid, instance_dir = _load_config()
    meta = d.get("meta") if isinstance(d, dict) and isinstance(d.get("meta"), dict) else {}
    uuid = str(meta.get("uuid") or cfg_uuid or "").strip()
    profile_name = str(meta.get("profile_name") or cfg_profile or "").strip()
    if instance_dir is None or not instance_dir.is_dir() or not uuid or not profile_name:
        return {}

    sbapi_slayer: dict = {}
    sh_rng_meter: dict = {}
    try:
        raw_sbapi = mc_local.read_skyblockapi_slayer(instance_dir, uuid, profile_name)
        sbapi_slayer = raw_sbapi if isinstance(raw_sbapi, dict) else {}
    except Exception:
        sbapi_slayer = {}
    try:
        sh_slayer = mc_local.read_skyhanni_slayer_data(instance_dir, uuid, profile_name)
        raw_rng = sh_slayer.get("rng_meter") if isinstance(sh_slayer, dict) else None
        sh_rng_meter = raw_rng if isinstance(raw_rng, dict) else {}
    except Exception:
        sh_rng_meter = {}

    out: dict[str, dict] = {}
    for sname, (sbapi_key, sh_key) in _SLAYER_MOD_KEYS.items():
        sb_entry = sbapi_slayer.get(sbapi_key) if sbapi_key else None
        sh_entry = sh_rng_meter.get(sh_key) if sh_key else None
        meter_xp = None
        if isinstance(sb_entry, dict) and sb_entry.get("meter_xp") is not None and not isinstance(sb_entry.get("meter_xp"), bool):
            val = _safe_int(sb_entry.get("meter_xp"), -1)
            if val >= 0:
                meter_xp = val
        elif (
            isinstance(sh_entry, dict)
            and isinstance(sh_entry.get("currentMeter"), (int, float))
            and not isinstance(sh_entry.get("currentMeter"), bool)
        ):
            cur_m = _safe_int(sh_entry.get("currentMeter"), -1)
            if cur_m >= 0:
                meter_xp = cur_m
        if meter_xp is None:
            continue
        raw_goal_needed = sh_entry.get("goalNeeded") if isinstance(sh_entry, dict) else None
        goal_needed = (
            _safe_int(raw_goal_needed, -1)
            if raw_goal_needed is not None and not isinstance(raw_goal_needed, bool)
            else -1
        )
        item_goal = str(sh_entry.get("itemGoal") or "").strip() if isinstance(sh_entry, dict) else ""
        out[sname] = {
            "meter_xp": meter_xp,
            "goal_needed": goal_needed if goal_needed > 0 else None,
            "item_goal": item_goal if (item_goal and item_goal != "?") else None,
        }
    return out


def show_slayers(d: dict, flt):
    raw_c = d.get("combat") if isinstance(d, dict) else None
    combat = raw_c if isinstance(raw_c, dict) else {}
    slayers = combat.get("slayers") if isinstance(combat.get("slayers"), dict) else {}
    order = ("zombie", "spider", "wolf", "enderman", "blaze", "vampire")
    ordered_keys = [k for k in order if k in slayers] + [k for k in sorted(slayers.keys()) if k not in order]
    matched = [(k, slayers[k]) for k in ordered_keys if match_filter(str(k), flt)]
    print(f"=== Slayers ({len(matched)}) ===")
    quest = combat.get("active_slayer_quest")
    if isinstance(quest, dict) and quest.get("type"):
        qtype = str(quest.get("type"))
        qtier = quest.get("tier") or "?"
        if match_filter(qtype, flt):
            print(f"Active Quest: {qtype} T{qtier}")
    if not matched:
        print("  - None")
        return

    meters = _collect_local_slayer_meters(d)

    for sname, info in matched:
        if not isinstance(info, dict):
            print(f"  - {sname}: Lv {info}")
            continue
        lvl = _safe_int(info.get("level"), 0)
        xp = _safe_int(info.get("xp"), 0)
        line = f"  - {sname}: Lv {lvl} ({xp:,} XP)"
        kills_by_tier = info.get("kills_by_tier")
        if isinstance(kills_by_tier, dict) and kills_by_tier:
            tier_parts = " ".join(
                f"{tk}:{_safe_int(tv, 0):,}"
                for tk, tv in sorted(
                    kills_by_tier.items(),
                    key=lambda kv: (int(re.sub(r"\D", "", str(kv[0])) or 0), str(kv[0])),
                )
            )
            line += f" | {tier_parts}"

        m_info = meters.get(str(sname).lower())
        if m_info is not None:
            rng_str = f"RNG Meter: {m_info['meter_xp']:,}"
            if m_info.get("goal_needed"):
                rng_str += f"/{m_info['goal_needed']:,}"
            if m_info.get("item_goal"):
                rng_str += f" ({m_info['item_goal']})"
            line += f" | {rng_str}"
        print(line)


HANDLERS = {
    "hotm": show_hotm,
    "hotf": show_hotf,
    "gear": show_gear,
    "accessories": show_accessories,
    "museum": show_museum,
    "chests": show_chests,
    "garden": show_garden,
    "glacite": show_glacite,
    "foraging": show_foraging,
    "safari": show_safari,
    "fishing": show_fishing,
    "rift": show_rift,
    "crimson": show_crimson,
    "minions": show_minions,
    "collections": show_collections,
    "pets": show_pets,
    "skills": show_skills,
    "dungeons": show_dungeons,
    "slayers": show_slayers,
    "bestiary": show_bestiary,
    "essence": show_essence,
    "fairy-souls": show_fairy_souls,
    "dailies": show_dailies,
    "history": show_history,
    "local": show_local,
    "island-chests": show_island_chests,
    "briefing": show_briefing,
    "attributes": show_attributes,
}


def inspect_section_json(
    section: str,
    detail: dict | None,
    *,
    flt: str | None = None,
    days: int = 7,
    exclude_topic: str | None = None,
    no_tip: bool = False,
    owned_only: bool = False,
    show_all: bool = False,
) -> dict:
    """Return a clean JSON-serializable dict for any sb_inspect section."""
    if section not in HANDLERS:
        raise ValueError(f"Unknown section: {section}")

    d = detail if isinstance(detail, dict) else {}

    def _item_match(it: dict) -> bool:
        return isinstance(it, dict) and match_filter(
            f"{it.get('name', '')} {it.get('id', '')}", flt
        )

    if section == "hotm":
        return {"section": "hotm", "hotm": d.get("hotm") or {}, "forge": d.get("forge") or {}}
    if section == "hotf":
        return {"section": "hotf", "hotf": d.get("hotf") or {}}
    if section == "gear":
        g = d.get("gear") or {}
        return {
            "section": "gear",
            **{
                k: [it for it in (g.get(k) or []) if _item_match(it)]
                for k in ("armor", "equipment", "inventory", "wardrobe", "equipment_wardrobe")
            },
        }
    if section == "accessories":
        c = d.get("combat") or {}
        g = d.get("gear") or {}
        all_accs = g.get("talisman_bag") or []
        redundant_list, _ = _find_redundant_lower_tiers(all_accs)
        return {
            "section": "accessories",
            "mp": c.get("mp", 0),
            "selected_power": c.get("selected_power"),
            "unlocked_powers": c.get("unlocked_powers") or [],
            "tuning_slot0": c.get("tuning_slot0") or {},
            "tuning_spent": c.get("tuning_spent", 0),
            "tuning_max": c.get("tuning_max", 0),
            "accessories": [it for it in all_accs if _item_match(it)],
            "redundant_lower_tiers": redundant_list,
        }
    if section == "museum":
        m = d.get("museum") or {}
        items = {
            iid: info
            for iid, info in sorted((m.get("items") or {}).items())
            if match_filter(f"{iid} {' '.join((info or {}).get('names') or [])}", flt)
        }
        return {
            "section": "museum",
            "enabled": bool(m.get("enabled")),
            "value": m.get("value", 0),
            "items_count": m.get("items_count", 0),
            "special_count": m.get("special_count", 0),
            "items": items,
        }
    if section == "chests":
        g = d.get("gear") or {}
        bps = {
            str(slot): [it for it in (b_items or []) if _item_match(it)]
            for slot, b_items in (g.get("backpacks") or {}).items()
        }
        bps = {k: v for k, v in bps.items() if v}
        sacks_all = sorted(
            ((k, v) for k, v in (g.get("sacks") or {}).items() if match_filter(k, flt)),
            key=lambda kv: kv[1],
            reverse=True,
        )
        sacks_shown = sacks_all if show_all else sacks_all[:25]
        return {
            "section": "chests",
            **{
                k: [it for it in (g.get(k) or []) if _item_match(it)]
                for k in ("ender_chest", "personal_vault", "potion_bag", "quiver")
            },
            "backpacks": bps,
            "sacks_total_count": len(sacks_all),
            "sacks": dict(sacks_shown),
        }
    if section == "garden":
        _, _, _, instance_dir = _load_config()
        insp = sb_garden.build_garden_inspect(d, instance_dir=instance_dir)
        return {"section": "garden", "garden": d.get("garden") or {}, **insp}
    if section == "glacite":
        _, _, _, instance_dir = _load_config()
        effective_mode, _ = sb_ironman.resolve_profile_mode(d, "auto")
        insp = sb_mining.build_glacite_inspect(
            d,
            instance_dir=instance_dir,
            ironman=(effective_mode == "ironman"),
        )
        return {"section": "glacite", "glacite": d.get("glacite") or {}, **insp}
    if section == "foraging":
        _, _, _, instance_dir = _load_config()
        insp = sb_foraging.build_foraging_inspect(d, instance_dir=instance_dir)
        return {"section": "foraging", "foraging": d.get("foraging") or {}, **insp}
    if section == "safari":
        _, _, _, instance_dir = _load_config()
        insp = sb_foraging.build_safari_inspect(d, instance_dir=instance_dir)
        return {"section": "safari", "safari": d.get("safari") or {}, **insp}
    if section == "fishing":
        _, _, _, instance_dir = _load_config()
        insp = sb_fishing.build_fishing_inspect(d, instance_dir=instance_dir)
        return {"section": "fishing", "fishing": d.get("fishing") or {}, **insp}
    if section == "rift":
        r = d.get("rift") or {}
        vamp = ((d.get("combat") or {}).get("slayers") or {}).get("vampire") or {"level": 0, "xp": 0}
        return {"section": "rift", "rift": r, "vampire_slayer": vamp}
    if section == "crimson":
        _, _, _, instance_dir = _load_config()
        effective_mode, _ = sb_ironman.resolve_profile_mode(d, "auto")
        insp = sb_combat.build_crimson_inspect(
            d,
            instance_dir=instance_dir,
            ironman=(effective_mode == "ironman"),
        )
        return {"section": "crimson", "crimson": d.get("crimson") or {}, **insp}
    if section == "minions":
        m = d.get("minions") or {}
        by_type = {k: v for k, v in (m.get("by_type") or {}).items() if match_filter(k, flt)}
        return {
            "section": "minions",
            "unique_crafted": m.get("unique_crafted", 0),
            "next_slot_at": m.get("next_slot_at"),
            "to_next_slot": m.get("to_next_slot", 0),
            "by_type": by_type,
        }
    if section == "collections":
        colls = d.get("collections") or {}
        rows = {
            cid: info
            for cid, info in sorted(colls.items())
            if match_filter(f"{cid} {(info or {}).get('name', '')}", flt)
        }
        return {"section": "collections", "count": len(rows), "collections": rows}
    if section == "pets":
        p = d.get("pets") or {}
        plist = [
            pet
            for pet in (p.get("list") or [])
            if isinstance(pet, dict) and match_filter(f"{pet.get('tier', '')} {pet.get('type', '')} {pet.get('heldItem', '')}", flt)
        ]
        return {
            "section": "pets",
            "active": p.get("active", "None"),
            "count": p.get("count", len(plist)),
            "pet_score": p.get("pet_score", 0),
            "pet_score_mf": p.get("pet_score_mf", 0),
            "pet_score_sb_xp": p.get("pet_score_sb_xp", 0),
            "unique_pets": p.get("unique_pets", 0),
            "max_level_pets": p.get("max_level_pets", 0),
            "sacrificed_pets": p.get("sacrificed_pets") or [],
            "pet_milestones": p.get("pet_milestones") or {},
            "list": plist,
        }
    if section == "skills":
        lv = d.get("leveling") or {}
        vis = (d.get("meta") or {}).get("api_visibility") or {}
        skills = {
            k: v for k, v in sorted((lv.get("skills") or {}).items()) if match_filter(str(k), flt)
        }
        return {
            "section": "skills",
            "sb_level": lv.get("sb_level") or 0,
            "sb_xp": lv.get("sb_xp") or 0,
            "skill_avg": lv.get("skill_avg") or 0,
            "skills_api_visible": vis.get("skills", True),
            "skills": skills,
        }
    if section == "dungeons":
        c = d.get("combat") or {}
        return {
            "section": "dungeons",
            "catacombs_level": c.get("catacombs_level") or 0,
            "catacombs_xp": c.get("catacombs_xp") or 0,
            "selected_dungeon_class": c.get("selected_dungeon_class"),
            "dungeon_secrets": _safe_int(c.get("dungeon_secrets"), 0),
            "classes": c.get("classes") or {},
            "floor_completions": c.get("floor_completions") or {},
            "best_score": c.get("best_score") or {},
            "fastest_time_s_plus": c.get("fastest_time_s_plus") or {},
            "master_catacombs": c.get("master_catacombs") or {},
        }
    if section == "slayers":
        c = d.get("combat") or {}
        meters = _collect_local_slayer_meters(d)
        slayers: dict = {}
        rng_meter_out: dict = {}
        for k, v in (c.get("slayers") or {}).items():
            if not match_filter(str(k), flt):
                continue
            m_info = meters.get(str(k).lower())
            if isinstance(v, dict):
                entry = dict(v)
                if m_info is not None:
                    entry["meter_xp"] = m_info["meter_xp"]
                    entry["rng_meter"] = dict(m_info)
                slayers[k] = entry
            else:
                slayers[k] = v
            if m_info is not None:
                rng_meter_out[k] = dict(m_info)
        return {
            "section": "slayers",
            "active_slayer_quest": c.get("active_slayer_quest"),
            "slayers": slayers,
            "rng_meter": rng_meter_out,
        }
    if section == "bestiary":
        b = d.get("bestiary") or {}
        kills_raw = b.get("kills") if isinstance(b.get("kills"), dict) else {}
        norm_kills = {str(mob): _safe_int(cnt, 0) for mob, cnt in kills_raw.items()}
        rows = [
            (mob, cnt)
            for mob, cnt in norm_kills.items()
            if match_filter(mob, flt) and (flt or show_all or cnt > 0)
        ]
        rows.sort(key=lambda kv: (-kv[1], kv[0].lower()))
        shown = rows if (flt or show_all) else rows[:30]
        return {
            "section": "bestiary",
            "total_kills": _safe_int(b.get("total_kills"), sum(norm_kills.values())),
            "families_count": _safe_int(b.get("families_count"), sum(1 for v in norm_kills.values() if v > 0)),
            "milestone": b.get("milestone") or {},
            "kills": dict(shown),
        }
    if section == "essence":
        e = d.get("essence") or {}
        balances = {
            str(k): _safe_int(v, 0)
            for k, v in (e.get("balances") if isinstance(e.get("balances"), dict) else {}).items()
            if match_filter(str(k), flt) and (flt or show_all or _safe_int(v, 0) > 0)
        }
        perks = {
            str(k): _safe_int(v, 0)
            for k, v in sorted((e.get("perks") if isinstance(e.get("perks"), dict) else {}).items())
            if match_filter(str(k), flt)
        }
        return {
            "section": "essence",
            "total_essence": sum(balances.values()),
            "balances": balances,
            "perks": perks,
        }
    if section == "fairy-souls":
        _, profile_name, uuid, instance_dir = _load_config()
        island_totals, totals_src = _load_fairy_soul_island_totals(instance_dir)
        sh_data = mc_local.read_skyhanni_fairy_souls(instance_dir, uuid, profile_name) if instance_dir is not None else {}
        fast_status = "UNKNOWN" if not sh_data else ("ON" if sh_data.get("fast_fairy_souls_enabled") else "OFF")
        raw_tf = sh_data.get("total_found") if isinstance(sh_data, dict) else {}
        sh_total_found = {str(k).strip().upper(): _safe_int(v, 0) for k, v in (raw_tf if isinstance(raw_tf, dict) else {}).items()}
        src_detail = d or _read_json_optional(DETAIL_PATH) or {}
        misc = src_detail.get("misc") if isinstance(src_detail.get("misc"), dict) else {}
        api_val = misc.get("fairy_souls")
        if api_val is not None and not isinstance(api_val, bool):
            collected = _safe_int(api_val, 0)
            source_note = "API cached"
        else:
            collected = sum(sh_total_found.values())
            source_note = "SkyHanni sum" if sh_total_found else "no cache/mod data"
        islands = [
            {
                "island": isl,
                "found": _fairy_soul_island_found(sh_total_found, isl),
                "total": total,
                "missing": max(0, total - _fairy_soul_island_found(sh_total_found, isl)),
            }
            for isl, total in island_totals.items()
            if match_filter(f"{isl} {isl.replace('_', ' ')}", flt)
        ]
        islands.sort(key=lambda r: (-r["missing"], -r["total"], r["island"]))
        return {
            "section": "fairy-souls",
            "total_souls": TOTAL_FAIRY_SOULS,
            "collected": collected,
            "source": source_note,
            "fast_fairy_souls": fast_status,
            "coord_totals_source": totals_src,
            "islands": islands,
        }
    if section == "dailies":
        _, profile_name, _, instance_dir = _load_config()
        conn = sb_ledger.init_db(DB_PATH)
        try:
            if instance_dir is not None and instance_dir.is_dir():
                bf = mc_local.backfill_logs(conn, instance_dir, default_profile=profile_name)
            else:
                bf = {"files_scanned": 0, "events_added": 0, "errors": []}
            summary = sb_ledger.get_daily_summary(conn, profile_name)
        finally:
            conn.close()
        return {"section": "dailies", "profile": profile_name, "summary": summary, "backfill": bf}
    if section == "history":
        _, profile_name, _, _ = _load_config()
        span = max(1, int(days))
        conn = sb_ledger.init_db(DB_PATH)
        try:
            rows = sb_ledger.get_history(conn, profile_name, days=span)
            vel = sb_ledger.get_velocity(conn, profile_name, days=span)
        finally:
            conn.close()
        filtered = [r for r in rows if match_filter(f"{r['utc_day']} {' '.join(r.get('milestones') or [])}", flt)]
        return {"section": "history", "profile": profile_name, "days": span, "rows": filtered, "velocity": vel}
    if section == "local":
        cfg, profile_name, uuid, instance_dir = _load_config()
        profile_id = str(cfg.get("profile_id") or "").strip()
        watcher_status = _watcher_status_text()
        conn = sb_ledger.init_db(DB_PATH)
        try:
            heartbeat = sb_ledger.get_state(conn, "last_heartbeat_utc") or "never"
            snap = (
                mc_local.read_all_local_snapshots(instance_dir, uuid, profile_name, conn=conn, profile_id=profile_id)
                if instance_dir is not None and instance_dir.is_dir()
                else None
            )
        finally:
            conn.close()
        return {
            "section": "local",
            "profile": profile_name,
            "watcher_status": watcher_status,
            "last_heartbeat_utc": heartbeat,
            "snapshot": snap,
        }
    if section == "island-chests":
        _, profile_name, uuid, instance_dir = _load_config()
        items = (
            mc_local.read_skyocean_chests(instance_dir, uuid, profile_name)
            if instance_dir is not None and instance_dir.is_dir()
            else []
        )
        filtered = [
            it for it in items if match_filter(f"{it.get('name', '')} {it.get('id', '')}", flt)
        ]
        return {"section": "island-chests", "profile": profile_name, "items": filtered}
    if section == "briefing":
        cfg, profile_name, uuid, instance_dir = _load_config()
        profile_id = str(cfg.get("profile_id") or "").strip()
        watcher_status = _watcher_status_text()
        has_instance = instance_dir is not None and instance_dir.is_dir()
        now_utc = datetime.datetime.now(datetime.timezone.utc)
        tip = None
        conn = sb_ledger.init_db(DB_PATH)
        try:
            if has_instance:
                bf = mc_local.backfill_logs(conn, instance_dir, default_profile=profile_name)
                snap = mc_local.read_all_local_snapshots(instance_dir, uuid, profile_name, conn=conn, profile_id=profile_id)
                attributes = mc_local.read_skyblockapi_attributes(instance_dir, uuid, profile_name)
            else:
                bf = {"files_scanned": 0, "events_added": 0, "errors": []}
                snap = {}
                attributes = {}
            summary = sb_ledger.get_daily_summary(conn, profile_name)
            heartbeat = sb_ledger.get_state(conn, "last_heartbeat_utc") or "never"
            if not no_tip:
                ctx = {
                    "detail": _read_json_optional(DETAIL_PATH),
                    "local_mods": snap or None,
                    "daily_summary": summary,
                    "attributes": attributes,
                    "shards_catalog": _load_local_shards_optional(instance_dir if has_instance else None),
                    "now_utc": now_utc,
                }
                tip = sb_tip.get_briefing_tip(conn, profile_name, ctx, exclude_topics=_parse_exclude_topics(exclude_topic), dry_run=False)
        finally:
            conn.close()
        election = snap.get("local_election") or {}
        cal_res = sb_calendar.compute_calendar_events(now_utc, election=election or None, window_hours=2.0)
        return {
            "section": "briefing",
            "profile": profile_name,
            "watcher_status": watcher_status,
            "heartbeat": heartbeat,
            "backfill": bf,
            "summary": summary,
            "snapshot": snap,
            "calendar": cal_res,
            "tip": tip,
        }
    if section == "attributes":
        _, profile_name, uuid, instance_dir = _load_config()
        skyblockapi_loaded = (
            instance_dir is not None
            and (Path(instance_dir) / "config" / "skyblockapi" / "attribute_data.json").is_file()
        )
        user_attributes = (
            mc_local.read_skyblockapi_attributes(instance_dir, uuid, profile_name)
            if instance_dir is not None and uuid and profile_name
            else {}
        )
        try:
            shards_catalog = sb_prices.load_attribute_shards(instance_dir)
        except Exception:
            shards_catalog = {}
        if not isinstance(shards_catalog, dict):
            shards_catalog = {}
        try:
            lore_map, lore_loaded = sb_shards.load_shard_lore_map(shards_catalog, instance_dir=instance_dir)
        except Exception:
            lore_map, lore_loaded = {}, False
        res = sb_shards.compute_attributes_overview(
            shards_catalog,
            user_attributes,
            lore_map=lore_map,
            flt=flt,
            owned_only=owned_only,
            skyblockapi_loaded=skyblockapi_loaded,
            lore_loaded=lore_loaded,
        )
        return {"section": "attributes", **res}

    return {"section": section}


def main(argv: list[str] | None = None):
    parser = argparse.ArgumentParser(description="Inspect cached Tier-2 SkyBlock profile details and live local telemetry")
    parser.add_argument("section", choices=sorted(HANDLERS.keys()))
    parser.add_argument("--filter", help="Optional case-insensitive substring filter")
    parser.add_argument("--days", type=int, default=7, help="Number of UTC days for history (default: 7)")
    parser.add_argument("--exclude-topic", help="Comma-separated tip topic(s) to exclude in briefing")
    parser.add_argument("--no-tip", action="store_true", help="Omit off-topic tip in briefing")
    parser.add_argument("--owned-only", action="store_true", help="Show only owned or syphoned attribute shards (for attributes)")
    parser.add_argument("--all", dest="show_all", action="store_true", help="Show all items without truncation (e.g. all sacks in chests)")
    parser.add_argument("--format", dest="output_format", choices=("text", "json"), default="text", help="Output format (text or json; default text)")
    args = parser.parse_args(argv)
    if args.output_format == "json":
        detail = None if args.section in LOCAL_HANDLERS else load_detail()
        payload = inspect_section_json(
            args.section,
            detail,
            flt=args.filter,
            days=args.days,
            exclude_topic=args.exclude_topic,
            no_tip=args.no_tip,
            owned_only=args.owned_only,
            show_all=args.show_all,
        )
        print(json.dumps(payload, indent=2, ensure_ascii=False, default=str))
        return
    if args.section in LOCAL_HANDLERS:
        if args.section == "history":
            show_history(None, args.filter, days=args.days)
        elif args.section == "briefing":
            show_briefing(None, args.filter, exclude_topic=args.exclude_topic, no_tip=args.no_tip)
        elif args.section == "attributes":
            show_attributes(None, args.filter, owned_only=args.owned_only)
        else:
            HANDLERS[args.section](None, args.filter)
        return
    detail = load_detail()
    if args.section in ("chests", "bestiary", "essence"):
        HANDLERS[args.section](detail, args.filter, show_all=args.show_all)
        return
    HANDLERS[args.section](detail, args.filter)


if __name__ == "__main__":
    main()
