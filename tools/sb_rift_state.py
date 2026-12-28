#!/usr/bin/env python3
"""Internal Rift State Engine: Rift accessories, 73-task guide evaluator, and Wiki Enigma guides."""

import json
from pathlib import Path
import re
import sys
import time
import unicodedata
import urllib.error

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import sb_lookup  # noqa: E402
import sb_prices  # noqa: E402

_PUA_RE = re.compile(r"[\ue000-\uf8ff]")
_TIER_ID_RE = re.compile(r"^(.+)_(\d+)$")
_CRUX_TIER_RE = re.compile(r"^CRUX_TALISMAN_(\d+)$")
_COORD_NUM_RE = re.compile(r"^-?\d+(?:\.\d+)?$")

_OVERWORLD_GEAR_KEYS = (
    "accessories",
    "talisman_bag",
    "inventory",
    "ender_chest",
    "backpacks",
    "armor",
    "equipment",
    "wardrobe",
    "equipment_wardrobe",
    "personal_vault",
    "potion_bag",
    "quiver",
)

_CAT_INDEX_TO_API_KEY: dict[int, set[str]] = {
    1: {"first", "1", "cat_1"},
    2: {"second", "2", "cat_2"},
    3: {"third", "3", "cat_3"},
    4: {"fourth", "4", "cat_4"},
    5: {"fifth", "5", "cat_5"},
    6: {"sixth", "6", "cat_6"},
    7: {"seventh", "7", "cat_7"},
    8: {"eighth", "8", "cat_8"},
    9: {"ninth", "9", "cat_9"},
}

_EYE_INDEX_TO_API_SLUGS: dict[int, set[str]] = {
    1: {"wizard_tower", "intruder", "the_intruder"},
    2: {"fisherman_hut", "lagoon_hut", "gillman", "the_gillman", "the_gill_man"},
    3: {"dreadfarm", "baba_yaga", "the_baba_yaga"},
    4: {"village_plaza", "plaza", "bankster", "the_bankster"},
    5: {"colosseum", "gooey", "the_gooey"},
    6: {"castle", "stillgore_chateau", "stillgore", "prince", "the_prince"},
    7: {"mountaintop", "the_7th_sin", "7th_sin", "seventh_sin"},
}

_WYLD_ARMOR_SLOTS: dict[str, frozenset[str]] = {
    "helmet": frozenset(
        {
            "WYLD_HELMET",
            "NOT_DEADGEHOG_MASK",
            "AGARICUS_CAP_CAP",
            "ANTI_BITE_SCARF",
            "DETRANSFIGURED_MASK",
        }
    ),
    "chestplate": frozenset(
        {
            "WYLD_CHESTPLATE",
            "ETALPTSEHC_NORI",
            "LIVELY_SEPULTURE_CHESTPLATE",
            "ORANGE_CHESTPLATE",
        }
    ),
    "leggings": frozenset(
        {
            "WYLD_LEGGINGS",
            "CHICKEN_LEGGS",
            "FEMURGROWTH_LEGGINGS",
        }
    ),
    "boots": frozenset(
        {
            "WYLD_BOOTS",
            "GUNTHER_SNEAKERS",
            "EXCEEDINGLY_COMFY_SNEAKERS",
        }
    ),
}
_ALL_WYLD_ARMOR_IDS: frozenset[str] = frozenset().union(*_WYLD_ARMOR_SLOTS.values())

_LEECH_SUPREME_PROOF_ITEMS: frozenset[str] = frozenset(
    {
        "LEECH_SWORD",
        "SELF_RECURSIVE_PICKAXE",
        "ANTI_SENTIENT_PICKAXE",
        "EON_PICKAXE",
        "CHRONO_PICKAXE",
        "LEECH_SUPREME_FRAGMENT",
    }
)

_ITEM_GATED_TASKS: dict[str, set[str]] = {
    "rift_deadgehog_helmet": {
        "NOT_DEADGEHOG_MASK",
        "AGARICUS_CAP_CAP",
        "ANTI_BITE_SCARF",
        "DETRANSFIGURED_MASK",
    },
    "rift_complete_okron": {"WARDING_TRINKET"},
    "rift_disinfestor": {"DISINFESTOR_GLOVES", "SHENS_RINGALIA"},
    "rift_cave_1_craft_pickaxe": {
        "SELF_RECURSIVE_PICKAXE",
        "ANTI_SENTIENT_PICKAXE",
        "EON_PICKAXE",
        "CHRONO_PICKAXE",
    },
    "rift_unhinged_kloon": {"DEFECTIVE_MONITOR"},
    "rift_obtain_healing_melon": {"HEALING_MELON", "JUICY_HEALING_MELON"},
}

_RIFT_ACCESSORY_PREDECESSORS: dict[str, tuple[str, ...]] = {
    "BLOOD_DONOR_RING": ("BLOOD_DONOR_TALISMAN",),
    "BLOOD_DONOR_ARTIFACT": ("BLOOD_DONOR_TALISMAN", "BLOOD_DONOR_RING"),
    "TWO_IQ_POINT": ("IQ_POINT",),
    "RING_OF_ETERNAL_LOVE": ("RING_OF_BROKEN_LOVE",),
}

_TROPHY_TASKS: dict[str, tuple[str, str]] = {
    "rift_defeat_leech_supreme": ("wyldly_supreme", "RIFT_TROPHY_WYLDLY_SUPREME"),
    "rift_complete_mirrorverse": ("mirrored", "RIFT_TROPHY_MIRRORED"),
    "rift_cave_4_craft_timecharm": ("lazy_living", "RIFT_TROPHY_LAZY_LIVING"),
    "rift_defeat_bacte": ("slime", "RIFT_TROPHY_SLIME"),
}

_PLAZA_PROGRESS_KEYS: dict[str, str] = {
    "rift_barry": "barry_center",
    "rift_seraphine": "seraphine",
    "rift_carrots": "cowboy",
    "rift_detective": "murder",
}


def _strip_glyphs_and_colors(text: str) -> str:
    cleaned = sb_lookup.strip_mc_colors(str(text or ""))
    cleaned = _PUA_RE.sub("", cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


def _strip_accents(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")


def _slugify(text: str) -> str:
    cleaned = _strip_accents(_strip_glyphs_and_colors(text))
    cleaned = cleaned.replace("'", "").replace("\u2019", "")
    return re.sub(r"[^a-z0-9]+", "_", cleaned.lower()).strip("_")


def normalize_soul_key(name: str) -> str:
    """Normalize an Enigma Soul name into an accent-free lowercase slug key."""
    return _slugify(name)


def canonical_guide_task_id(zone: str, task: dict) -> str:
    """Return explicit task ID or deterministic synthetic ID for null-ID guide entries."""
    task_id = str((task or {}).get("id") or "").strip()
    if task_id:
        return task_id
    zone_slug = _slugify(zone)
    name = _strip_glyphs_and_colors(str((task or {}).get("name") or ""))
    if name.lower() == "enigma souls":
        return f"rift_enigma_souls_{zone_slug}"
    name_slug = _slugify(name) or "task"
    return f"rift_{zone_slug}_{name_slug}"


def load_cached_hypixel_items_readonly(cache_dir: Path = sb_prices.CACHE_DIR) -> list[dict]:
    """Read hypixel_items.json strictly from local cache without making network calls."""
    data = sb_prices._read_json_safe(Path(cache_dir) / "hypixel_items.json")
    if isinstance(data, dict):
        items = data.get("items")
        return items if isinstance(items, list) else []
    if isinstance(data, list):
        return data
    return []


def _index_hypixel_items(hypixel_items: list[dict] | dict | None) -> tuple[dict[str, dict], dict[str, dict]]:
    items_list: list[dict] = []
    if isinstance(hypixel_items, list):
        items_list = [it for it in hypixel_items if isinstance(it, dict)]
    elif isinstance(hypixel_items, dict):
        if isinstance(hypixel_items.get("items"), list):
            items_list = [it for it in hypixel_items["items"] if isinstance(it, dict)]
        else:
            for iid, meta in hypixel_items.items():
                if isinstance(meta, dict):
                    entry = dict(meta)
                    entry.setdefault("id", iid)
                    items_list.append(entry)

    all_by_id: dict[str, dict] = {}
    rift_acc_by_id: dict[str, dict] = {}
    for item in items_list:
        iid = str(item.get("id") or "").strip().upper()
        if not iid:
            continue
        all_by_id[iid] = item
        if str(item.get("origin") or "").upper() == "RIFT" and str(item.get("category") or "").upper() == "ACCESSORY":
            rift_acc_by_id[iid] = item
    return all_by_id, rift_acc_by_id


def _collect_item_ids_from_value(container: object, out: set[str]) -> None:
    if isinstance(container, list):
        for entry in container:
            if isinstance(entry, dict):
                iid = str(entry.get("id") or "").strip().upper()
                if iid:
                    out.add(iid)
            elif isinstance(entry, str) and entry.strip():
                out.add(entry.strip().upper())
    elif isinstance(container, dict):
        for val in container.values():
            _collect_item_ids_from_value(val, out)


def _collect_overworld_gear_ids(detail: dict | None) -> set[str]:
    gear = (detail or {}).get("gear") if isinstance(detail, dict) else None
    if not isinstance(gear, dict):
        return set()
    overworld_ids: set[str] = set()
    for key in _OVERWORLD_GEAR_KEYS:
        _collect_item_ids_from_value(gear.get(key), overworld_ids)
    return overworld_ids


def _normalize_item_dict(entry: object, meta: dict | None, default_source: str) -> dict | None:
    if isinstance(entry, dict):
        iid = str(entry.get("id") or "").strip().upper()
        if not iid:
            return None
        out = dict(entry)
        out["id"] = iid
        raw_name = out.get("name") or (meta or {}).get("name") or iid
        out["name"] = _strip_glyphs_and_colors(str(raw_name)) or iid
        out["count"] = int(out.get("count") or 1)
        out.setdefault("source", default_source)
        return out
    if isinstance(entry, str) and entry.strip():
        iid = entry.strip().upper()
        raw_name = (meta or {}).get("name") or iid
        return {
            "id": iid,
            "name": _strip_glyphs_and_colors(str(raw_name)) or iid,
            "count": 1,
            "source": default_source,
        }
    return None


def extract_rift_accessories(
    detail: dict | None,
    skyblocker_accessories: dict | None,
    hypixel_items: list[dict] | dict | None,
) -> list[dict]:
    """Identify owned Rift accessories dynamically from API bags and Skyblocker history."""
    all_by_id, rift_acc_meta = _index_hypixel_items(hypixel_items)
    overworld_ids = _collect_overworld_gear_ids(detail)
    candidates: dict[str, dict] = {}

    rift = (detail or {}).get("rift") if isinstance(detail, dict) else None
    if isinstance(rift, dict):
        # Future-proof API rift.accessories: include all decoded items unconditionally.
        for entry in rift.get("accessories") or []:
            iid = str(entry.get("id") if isinstance(entry, dict) else entry or "").strip().upper()
            item = _normalize_item_dict(entry, all_by_id.get(iid), "api_bag")
            if item is not None:
                candidates[item["id"]] = item

        # Items inside Rift inventory or ender_chest: include if dynamic metadata marks as Rift accessory.
        for slot_key, src_name in (("inventory", "api_inventory"), ("ender_chest", "api_ender_chest")):
            for entry in rift.get(slot_key) or []:
                iid = str(entry.get("id") if isinstance(entry, dict) else entry or "").strip().upper()
                if iid and iid in rift_acc_meta:
                    item = _normalize_item_dict(entry, rift_acc_meta.get(iid), src_name)
                    if item is not None and item["id"] not in candidates:
                        candidates[item["id"]] = item

    if isinstance(skyblocker_accessories, dict):
        for raw_id in skyblocker_accessories.get("accessories") or []:
            iid = str(raw_id or "").strip().upper()
            if not iid or iid in candidates or iid in overworld_ids:
                continue
            meta = rift_acc_meta.get(iid)
            if not meta or bool(meta.get("rift_transferrable")):
                continue
            item = _normalize_item_dict(iid, meta, "skyblocker_bag")
            if item is not None:
                candidates[iid] = item

    # Drop explicit upgrade_from predecessors and known unnumbered Rift upgrade chains.
    superseded_ids: set[str] = set()
    for iid in candidates:
        meta = all_by_id.get(iid) or {}
        upg = meta.get("upgrade_from")
        if isinstance(upg, str) and upg.strip():
            superseded_ids.add(upg.strip().upper())
        elif isinstance(upg, list):
            for prev_id in upg:
                if str(prev_id or "").strip():
                    superseded_ids.add(str(prev_id).strip().upper())
        for prev_id in _RIFT_ACCESSORY_PREDECESSORS.get(iid, ()):
            superseded_ids.add(prev_id)

    # Deduplicate tiered families (<PREFIX>_<INT>), keeping highest tier per prefix.
    highest_tier_by_prefix: dict[str, tuple[int, str]] = {}
    for iid in candidates:
        if iid in superseded_ids:
            continue
        m = _TIER_ID_RE.match(iid)
        if m:
            prefix, tier = m.group(1), int(m.group(2))
            prev = highest_tier_by_prefix.get(prefix)
            if prev is None or tier > prev[0]:
                highest_tier_by_prefix[prefix] = (tier, iid)

    deduped: list[dict] = []
    for iid, item in candidates.items():
        if iid in superseded_ids:
            continue
        m = _TIER_ID_RE.match(iid)
        if m and highest_tier_by_prefix.get(m.group(1), (0, ""))[1] != iid:
            continue
        deduped.append(item)

    deduped.sort(key=lambda it: it["id"])
    return deduped


def parse_enigma_souls_wiki_table(
    wiki_html: str, page_title: str = "Enigma Souls"
) -> dict[str, dict]:
    """Parse Official Wiki Enigma Souls Locations table (6-col or 7-col rows)."""
    sections, _ = sb_lookup.parse_wiki_sections(wiki_html or "", page_title=page_title)
    loc_secs = [s for s in sections if s["title"].strip().lower() == "locations"]
    if not loc_secs:
        loc_secs = [s for s in sections if "location" in s["title"].strip().lower()]
    if not loc_secs:
        loc_secs = sections

    guides: dict[str, dict] = {}
    for sec in loc_secs:
        for line in (sec.get("text") or "").splitlines():
            if " | " not in line:
                continue
            parts = [_strip_glyphs_and_colors(p) for p in line.split(" | ")]
            if len(parts) < 6:
                continue
            name = parts[0].strip()
            if not name or name.lower() == "name":
                continue

            if (
                _COORD_NUM_RE.match(parts[1])
                and _COORD_NUM_RE.match(parts[2])
                and _COORD_NUM_RE.match(parts[3])
            ):
                x, y, z = parts[1], parts[2], parts[3]
                location = parts[4]
                guide_text = " | ".join(parts[5:]).strip()
            elif (
                len(parts) >= 7
                and _COORD_NUM_RE.match(parts[2])
                and _COORD_NUM_RE.match(parts[3])
                and _COORD_NUM_RE.match(parts[4])
            ):
                x, y, z = parts[2], parts[3], parts[4]
                location = parts[5]
                guide_text = " | ".join(parts[6:]).strip()
            else:
                continue

            key = normalize_soul_key(name)
            if not key:
                continue
            rec = {
                "name": name,
                "position": f"{x}:{y}:{z}",
                "location": location,
                "guide": guide_text,
            }
            if key not in guides:
                guides[key] = rec
            else:
                if "variants" not in guides[key]:
                    first = {
                        k: guides[key][k]
                        for k in ("name", "position", "location", "guide")
                    }
                    guides[key]["variants"] = [first]
                guides[key]["variants"].append(rec)
    return guides


def _parse_xyz(raw: object) -> tuple[float, float, float] | None:
    parts = [p.strip() for p in re.split(r"[,:]", str(raw or "")) if p.strip()]
    if len(parts) != 3:
        return None
    try:
        return float(parts[0]), float(parts[1]), float(parts[2])
    except ValueError:
        return None


def lookup_enigma_soul_guide(
    soul_guides: dict | None, name: str, position: str | None = None
) -> str:
    """Look up Wiki Enigma Soul guide text, disambiguating duplicate names by coords."""
    if not isinstance(soul_guides, dict):
        return ""
    key = normalize_soul_key(name)
    entry = soul_guides.get(key)
    if not isinstance(entry, dict):
        return ""
    variants = entry.get("variants")
    candidates = (
        [v for v in variants if isinstance(v, dict)]
        if isinstance(variants, list) and variants
        else [entry]
    )
    if not candidates:
        return ""
    target_xyz = _parse_xyz(position)
    if target_xyz is not None and len(candidates) > 1:
        tx, ty, tz = target_xyz
        best_cand: dict | None = None
        best_dist = float("inf")
        for cand in candidates:
            c_xyz = _parse_xyz(cand.get("position"))
            if c_xyz is None:
                continue
            dist = (
                (c_xyz[0] - tx) ** 2
                + (c_xyz[1] - ty) ** 2
                + (c_xyz[2] - tz) ** 2
            ) ** 0.5
            if dist <= 5.0 and dist < best_dist:
                best_dist = dist
                best_cand = cand
        if best_cand is not None:
            return str(best_cand.get("guide") or "").strip()
    return str(candidates[0].get("guide") or entry.get("guide") or "").strip()


def _load_cached_wiki_page_offline(cache_dir: Path, title: str) -> dict | None:
    cache_root = Path(cache_dir)
    index_data = sb_prices._read_json_safe(cache_root / "index.json")
    candidates: list[str] = []
    if isinstance(index_data, dict):
        mapped = index_data.get(" ".join(title.lower().split()))
        if isinstance(mapped, str) and mapped.strip():
            candidates.append(mapped.strip())
    candidates.extend([title, title.replace(" ", "_")])

    now = time.time()
    ttl = sb_lookup.WIKI_CACHE_TTL_SECONDS
    for cand in candidates:
        page_path = sb_lookup._wiki_cache_path(cache_root, cand)
        payload = sb_prices._read_json_safe(page_path)
        if not sb_lookup._is_valid_wiki_payload(payload):
            continue
        try:
            file_age = now - page_path.stat().st_mtime
        except OSError:
            file_age = ttl + 1
        payload_age = now - float(payload["fetched_at"])
        if file_age < ttl and payload_age < ttl:
            return payload
    return None


def load_enigma_soul_guides(
    *,
    cache_dir: Path = sb_lookup.WIKI_CACHE_DIR,
    refresh: bool = False,
    fetcher=None,
    allow_network: bool = True,
) -> dict[str, dict]:
    """Load Official Wiki 52 Enigma Soul guides via 3-day cache (safe offline fallback)."""
    if not allow_network:
        if refresh:
            return {}
        payload = _load_cached_wiki_page_offline(Path(cache_dir), "Enigma Souls")
        if payload is None:
            return {}
        return parse_enigma_souls_wiki_table(
            payload["html"], page_title=payload.get("resolved_title") or "Enigma Souls"
        )

    try:
        payload, _hit = sb_lookup.resolve_and_load_wiki_page(
            "Enigma Souls",
            cache_dir=cache_dir,
            refresh=refresh,
            fetcher=fetcher,
        )
    except (urllib.error.URLError, TimeoutError, OSError, ValueError, json.JSONDecodeError):
        return {}

    if not isinstance(payload, dict) or not isinstance(payload.get("html"), str):
        return {}
    return parse_enigma_souls_wiki_table(
        payload["html"], page_title=payload.get("resolved_title") or "Enigma Souls"
    )


def _is_manual_done(overrides: dict | None, task_id: str) -> bool:
    if not isinstance(overrides, dict) or not task_id:
        return False
    entry = overrides.get(("guide", task_id))
    if entry is None:
        entry = overrides.get(task_id)
    if isinstance(entry, dict):
        return str(entry.get("status") or "").strip().lower() == "done"
    if isinstance(entry, str):
        return entry.strip().lower() == "done"
    return False


def _collect_owned_rift_items(
    rift: dict, rift_accessories: list[dict] | None
) -> tuple[set[str], set[str], int, int]:
    api_ids: set[str] = set()
    mod_ids: set[str] = set()
    api_max_crux = 0
    mod_max_crux = 0

    for slot in ("inventory", "armor", "equipment", "ender_chest", "accessories"):
        for entry in rift.get(slot) or []:
            iid = str(entry.get("id") if isinstance(entry, dict) else entry or "").strip().upper()
            if not iid:
                continue
            api_ids.add(iid)
            m = _CRUX_TIER_RE.match(iid)
            if m:
                api_max_crux = max(api_max_crux, int(m.group(1)))

    for entry in rift_accessories or []:
        iid = str(entry.get("id") if isinstance(entry, dict) else entry or "").strip().upper()
        if not iid:
            continue
        src = str(entry.get("source") or "") if isinstance(entry, dict) else ""
        is_mod = src == "skyblocker_bag"
        if is_mod:
            mod_ids.add(iid)
        else:
            api_ids.add(iid)
        m = _CRUX_TIER_RE.match(iid)
        if m:
            tier = int(m.group(1))
            if is_mod:
                mod_max_crux = max(mod_max_crux, tier)
            else:
                api_max_crux = max(api_max_crux, tier)

    return api_ids, mod_ids, api_max_crux, mod_max_crux


def _item_evidence(target_ids: set[str], api_ids: set[str], mod_ids: set[str]) -> str:
    if target_ids & api_ids:
        return "api"
    if target_ids & mod_ids:
        return "mod"
    return ""


def _has_collection(collections: dict, coll_id: str) -> bool:
    entry = collections.get(coll_id)
    if isinstance(entry, dict):
        return int(entry.get("amount") or 0) > 0 or int(entry.get("tier") or 0) > 0
    if isinstance(entry, (int, float)):
        return entry > 0
    return False


def _is_progress_flag_done(val: object) -> bool:
    """Return True if a zone_progress entry indicates completion (bool, positive number, or completed/done dict)."""
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        return val > 0
    if isinstance(val, dict):
        return bool(val.get("completed") or val.get("done"))
    return False


def _evaluate_single_task(
    task_id: str,
    zone_key: str,
    *,
    api_loaded: bool,
    rift: dict,
    collections: dict,
    secured_trophies: set[str],
    found_cats: set[str],
    killed_eyes: set[str],
    wyld_woods: dict,
    zone_progress: dict,
    api_ids: set[str],
    mod_ids: set[str],
    all_owned_ids: set[str],
    api_max_crux: int,
    mod_max_crux: int,
    enigma_by_zone: dict[str, dict],
) -> tuple[str, str, str]:
    # 1. Crux Talisman tiers (rift_accessory_1..7)
    if task_id.startswith("rift_accessory_"):
        try:
            req_tier = int(task_id.rsplit("_", 1)[1])
        except ValueError:
            req_tier = 0
        if req_tier > 0:
            if api_max_crux >= req_tier:
                return "done", "api", ""
            if mod_max_crux >= req_tier:
                return "done", "mod", ""
        return "unknown", "", ""

    # 2. Per-zone Enigma Souls
    if task_id.startswith("rift_enigma_souls_"):
        area_entry = enigma_by_zone.get(_slugify(zone_key))
        if not isinstance(area_entry, dict) or int(area_entry.get("total") or 0) <= 0:
            return "unknown", "", ""
        found = int(area_entry.get("found_count") or 0)
        total = int(area_entry.get("total") or 0)
        note = f"{found}/{total} souls"
        found_souls = [
            s for s in (area_entry.get("found_souls") or []) if isinstance(s, dict)
        ]
        if found > 0:
            if found_souls and all(bool(s.get("matched_api")) for s in found_souls):
                ev = "api"
            elif (
                found_souls
                and all(bool(s.get("matched_manual")) for s in found_souls)
                and not any(
                    s.get("matched_api") or s.get("matched_skyblocker")
                    for s in found_souls
                )
            ):
                ev = "manual"
            else:
                ev = "mod"
        else:
            ev = ""
        if found >= total:
            return "done", ev or "mod", note
        if found > 0:
            return "in_progress", ev or "mod", note
        return ("todo", "api", note) if api_loaded else ("unknown", "", note)

    # 3. Item-gated tasks (absent -> unknown, never todo)
    if task_id in _ITEM_GATED_TASKS:
        ev = _item_evidence(_ITEM_GATED_TASKS[task_id], api_ids, mod_ids)
        return ("done", ev, "") if ev else ("unknown", "", "")

    # Item-verified quest completions (also checked against zone_progress below if API loaded)
    if task_id == "rift_seraphine":
        ev = _item_evidence({"DETRANSFIGURED_MASK"}, api_ids, mod_ids)
        if ev:
            return "done", ev, ""
    elif task_id == "rift_shania":
        ev = _item_evidence({"CHICKEN_LEGGS", "FEMURGROWTH_LEGGINGS"}, api_ids, mod_ids)
        if ev:
            return "done", ev, ""
    elif task_id == "rift_seymour":
        ev = _item_evidence({"EXCEEDINGLY_COMFY_SNEAKERS", "GUNTHER_SNEAKERS"}, api_ids, mod_ids)
        if ev:
            return "done", ev, ""
    elif task_id == "rift_west_parkour":
        ev = _item_evidence({"GUNTHER_SNEAKERS"}, api_ids, mod_ids)
        if ev:
            return "done", ev, ""
    elif task_id == "rift_find_shen":
        ev = _item_evidence({"SHENS_RINGALIA"}, api_ids, mod_ids)
        if ev:
            return "done", ev, ""
    elif task_id == "rift_cave_5_unlock_collection":
        if _has_collection(collections, "METAL_HEART"):
            return "done", "api", ""
        ev = _item_evidence({"METAL_HEART"}, api_ids, mod_ids)
        if ev:
            return "done", ev, ""
        return "unknown", "", ""
    elif task_id == "rift_mountain_unlock_timite":
        if _has_collection(collections, "TIMITE"):
            return "done", "api", ""
        ev = _item_evidence({"TIMITE"}, api_ids, mod_ids)
        if ev:
            return "done", ev, ""
        return "unknown", "", ""

    # 4. Wyld Armor Set (rift_trafficker) — 4-slot equivalence across Rift upgrade chains
    if task_id == "rift_trafficker":
        satisfied_slots = sum(
            1 for slot_ids in _WYLD_ARMOR_SLOTS.values() if slot_ids & all_owned_ids
        )
        if satisfied_slots >= 4:
            ev = "api" if (_ALL_WYLD_ARMOR_IDS & api_ids) else "mod"
            return "done", ev, "4/4 pieces"
        if satisfied_slots > 0:
            ev = "api" if (_ALL_WYLD_ARMOR_IDS & api_ids) else "mod"
            return "in_progress", ev, f"{satisfied_slots}/4 pieces"
        return "unknown", "", ""

    # Everything below relies on authoritative Hypixel API Rift state.
    if not api_loaded:
        return "unknown", "", ""

    # 5. Montezuma Cats (rift_dead_cat_1..9)
    if task_id.startswith("rift_dead_cat_"):
        try:
            idx = int(task_id.rsplit("_", 1)[1])
        except ValueError:
            idx = 0
        keys = _CAT_INDEX_TO_API_KEY.get(idx, set())
        if (keys & found_cats) or (bool(rift.get("montezuma_unlocked")) and len(found_cats) >= 9):
            return "done", "api", ""
        return "todo", "api", ""

    # 6. Porhtal Eyes (rift_eye_1..7)
    if task_id.startswith("rift_eye_"):
        try:
            idx = int(task_id.rsplit("_", 1)[1])
        except ValueError:
            idx = 0
        slugs = _EYE_INDEX_TO_API_SLUGS.get(idx, set())
        if slugs & killed_eyes:
            return "done", "api", ""
        return "todo", "api", ""

    # 7. Wyld Woods quests
    if task_id == "rift_talk_to_enigma":
        if bool(rift.get("bought_cloak")) or ("ENIGMA_CLOAK" in all_owned_ids):
            return "done", "api", ""
        return "todo", "api", ""

    if task_id == "rift_inverted_sirius":
        if (
            wyld_woods.get("sirius_completed_q_a")
            or wyld_woods.get("sirius_claimed_doubloon")
            or wyld_woods.get("sirius_q_a_chain_done")
        ):
            return "done", "api", ""
        if wyld_woods.get("sirius_started_q_a"):
            return "in_progress", "api", ""
        return "todo", "api", ""

    if task_id == "rift_bughunter":
        step = int(wyld_woods.get("bughunter_step") or 0)
        if step >= 6:
            return "done", "api", f"step {step}/6"
        if step > 0:
            return "in_progress", "api", f"step {step}/6"
        return "todo", "api", ""

    if task_id == "rift_threebrothers":
        tb = wyld_woods.get("talked_threebrothers") or []
        cnt = len(tb) if isinstance(tb, (list, tuple, set)) else int(tb or 0)
        if cnt >= 3:
            return "done", "api", f"{cnt}/3"
        if cnt > 0:
            return "in_progress", "api", f"{cnt}/3"
        return "todo", "api", ""

    if task_id == "rift_porhtal":
        wt = zone_progress.get("wizard_tower") if isinstance(zone_progress.get("wizard_tower"), dict) else {}
        if killed_eyes or zone_progress.get("porhtal") or wyld_woods.get("talked_porhtal") or wt.get("porhtal"):
            return "done", "api", ""
        return "unknown", "", ""

    # 8. Trophy-verified tasks (Leech Supreme, Mirrorverse, Living Timecharm, Bacte)
    if task_id in _TROPHY_TASKS:
        trophy_slug, trophy_item = _TROPHY_TASKS[task_id]
        if trophy_slug in secured_trophies or trophy_item in all_owned_ids:
            return "done", "api", ""
        if task_id == "rift_defeat_leech_supreme":
            bl = zone_progress.get("black_lagoon") if isinstance(zone_progress.get("black_lagoon"), dict) else {}
            if bl.get("defeated_leech_supreme") or (_LEECH_SUPREME_PROOF_ITEMS & all_owned_ids):
                return "done", "api", ""
        elif task_id == "rift_defeat_bacte":
            col = zone_progress.get("colosseum") if isinstance(zone_progress.get("colosseum"), dict) else {}
            if col.get("defeated_bacte"):
                return "done", "api", ""
        elif task_id == "rift_complete_mirrorverse":
            mv = zone_progress.get("mirrorverse") if isinstance(zone_progress.get("mirrorverse"), dict) else {}
            if mv.get("completed") or mv.get("claimed_chest_reward"):
                return "done", "api", ""
            if mv:
                return "in_progress", "api", ""
        return "todo", "api", ""

    if task_id == "rift_jacquelle":
        if bool(rift.get("montezuma_unlocked")) or bool(found_cats):
            return "done", "api", ""
        return "unknown", "", ""

    # 9. Village Plaza, Dreadfarm, West Village & Mountaintop progress telemetry
    vp = zone_progress.get("village_plaza") if isinstance(zone_progress.get("village_plaza"), dict) else {}
    mt = zone_progress.get("mountaintop") if isinstance(zone_progress.get("mountaintop"), dict) else {}

    if task_id == "rift_barry":
        if "citizen" in secured_trophies or "RIFT_TROPHY_CITIZEN" in all_owned_ids:
            return "done", "api", ""
    if task_id == "rift_shania":
        df = zone_progress.get("dreadfarm") if isinstance(zone_progress.get("dreadfarm"), dict) else {}
        if _is_progress_flag_done(df.get("shania")) or _is_progress_flag_done(df.get("completed_shania")):
            return "done", "api", ""
        return "unknown", "", ""
    if task_id == "rift_seymour":
        if _is_progress_flag_done(vp.get("seymour")) or _is_progress_flag_done(vp.get("fancy_sneakers")):
            return "done", "api", ""
        return "unknown", "", ""
    if task_id == "rift_west_parkour":
        wv = zone_progress.get("west_village") if isinstance(zone_progress.get("west_village"), dict) else {}
        if (
            _is_progress_flag_done(wv.get("gunther_race"))
            or _is_progress_flag_done(wv.get("west_parkour"))
            or _is_progress_flag_done(wv.get("race_completed"))
        ):
            return "done", "api", ""
        return "unknown", "", ""
    if task_id == "rift_find_shen":
        shen_zp = zone_progress.get("shen") if isinstance(zone_progress.get("shen"), dict) else {}
        mt_shen = mt.get("shen")
        if (
            _is_progress_flag_done(mt.get("found_shen"))
            or _is_progress_flag_done(mt.get("shen_completed"))
            or _is_progress_flag_done(mt_shen)
            or _is_progress_flag_done(shen_zp)
        ):
            return "done", "api", ""
        if (isinstance(mt_shen, dict) and mt_shen) or shen_zp:
            return "in_progress", "api", ""
        return "unknown", "", ""
    if task_id == "rift_reverse_murder_part_three":
        if "mountain" in secured_trophies or "RIFT_TROPHY_MOUNTAIN" in all_owned_ids:
            return "done", "api", ""
        vp_murder = vp.get("murder") if isinstance(vp.get("murder"), dict) else {}
        mt_murder = mt.get("murder") if isinstance(mt.get("murder"), dict) else {}
        if (
            vp_murder.get("completed")
            or vp_murder.get("part_three")
            or vp_murder.get("wallet")
            or mt_murder.get("completed")
            or mt_murder.get("wallet")
        ):
            return "done", "api", ""
        if mt_murder:
            return "in_progress", "api", ""
        return "unknown", "", ""
    if task_id in _PLAZA_PROGRESS_KEYS:
        sub = vp.get(_PLAZA_PROGRESS_KEYS[task_id])
        if isinstance(sub, dict) and sub:
            if task_id == "rift_seraphine" and sub.get("completed"):
                return "done", "api", ""
            return "in_progress", "api", ""
        return "unknown", "", ""

    return "unknown", "", ""


def evaluate_rift_guide(
    detail: dict | None,
    rift_guide: dict | None,
    *,
    enigma_areas: list[dict] | None = None,
    rift_accessories: list[dict] | None = None,
    overrides: dict | None = None,
) -> list[dict]:
    """Deterministically evaluate all 9 Rift Guide zones and 73 tasks."""
    if not isinstance(rift_guide, dict) or not rift_guide:
        return []

    api_loaded = isinstance(detail, dict) and isinstance(detail.get("rift"), dict)
    rift = (detail.get("rift") if api_loaded else {}) or {}
    collections = (
        detail.get("collections")
        if isinstance(detail, dict) and isinstance(detail.get("collections"), dict)
        else {}
    )

    secured_trophies = {
        str(entry.get("type") if isinstance(entry, dict) else entry or "").strip().lower()
        for entry in (rift.get("secured_trophies") or [])
        if (entry.get("type") if isinstance(entry, dict) else entry)
    }
    found_cats = {
        str(c).strip().lower() for c in (rift.get("found_cats") or []) if c
    }
    zone_progress = rift.get("zone_progress") if isinstance(rift.get("zone_progress"), dict) else {}
    wyld_woods = (
        rift.get("wyld_woods")
        if isinstance(rift.get("wyld_woods"), dict) and rift.get("wyld_woods")
        else (zone_progress.get("wyld_woods") if isinstance(zone_progress.get("wyld_woods"), dict) else {})
    )
    wither_cage = zone_progress.get("wither_cage") if isinstance(zone_progress.get("wither_cage"), dict) else {}
    killed_eyes = {
        str(e).strip().lower() for e in (wither_cage.get("killed_eyes") or []) if e
    }

    api_ids, mod_ids, api_max_crux, mod_max_crux = _collect_owned_rift_items(
        rift, rift_accessories
    )
    all_owned_ids = api_ids | mod_ids

    enigma_by_zone: dict[str, dict] = {}
    for area_entry in enigma_areas or []:
        if isinstance(area_entry, dict) and area_entry.get("area"):
            enigma_by_zone[_slugify(str(area_entry["area"]))] = area_entry

    zones_out: list[dict] = []
    for raw_zone, raw_tasks in rift_guide.items():
        zone_key = str(raw_zone or "").strip()
        if not zone_key or not isinstance(raw_tasks, list):
            continue
        display_zone = zone_key.replace("_", " ").strip().title()
        tasks_out: list[dict] = []

        for task in raw_tasks:
            if not isinstance(task, dict):
                continue
            task_id = canonical_guide_task_id(zone_key, task)
            task_name = _strip_glyphs_and_colors(str(task.get("name") or task_id))
            if not task_id and not task_name:
                continue

            status, evidence, note = _evaluate_single_task(
                task_id,
                zone_key,
                api_loaded=api_loaded,
                rift=rift,
                collections=collections,
                secured_trophies=secured_trophies,
                found_cats=found_cats,
                killed_eyes=killed_eyes,
                wyld_woods=wyld_woods,
                zone_progress=zone_progress,
                api_ids=api_ids,
                mod_ids=mod_ids,
                all_owned_ids=all_owned_ids,
                api_max_crux=api_max_crux,
                mod_max_crux=mod_max_crux,
                enigma_by_zone=enigma_by_zone,
            )

            # Proven API/Mod 'done' always wins; otherwise manual override promotes to 'done'.
            if status != "done" and _is_manual_done(overrides, task_id):
                status = "done"
                evidence = "manual"

            tasks_out.append(
                {
                    "id": task_id,
                    "name": task_name,
                    "description": _strip_glyphs_and_colors(str(task.get("description") or "")),
                    "wiki": str(task.get("wiki") or "").strip(),
                    "status": status,
                    "evidence": evidence,
                    "note": note,
                }
            )

        if tasks_out:
            done_count = sum(1 for t in tasks_out if t["status"] == "done")
            zones_out.append(
                {
                    "zone": zone_key,
                    "display_zone": display_zone,
                    "done_count": done_count,
                    "total": len(tasks_out),
                    "tasks": tasks_out,
                }
            )

    return zones_out
