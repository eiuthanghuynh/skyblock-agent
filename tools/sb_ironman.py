#!/usr/bin/env python3
"""Ironman (and Stranded EOL) mode detection, storage pooling, recipe flattening, and utility priorities."""

import math
from typing import Iterable

STRANDED_EOL_WARNING: str = (
    "Stranded was declared End-of-Life on Aug 13, 2025; "
    "applying Ironman material rules with public-island caveat."
)

BINGO_MODE_WARNING: str = (
    "Bingo profile detected; applying Ironman material rules (AH/BZ disabled)."
)

IRONMAN_UTILITY_BITS_PRIORITY: tuple[str, ...] = (
    "GOD_POTION_2",
    "BITS_TALISMAN",
    "AUTOPET_RULES_2",
    "JUMBO_BACKPACK_UPGRADE",
    "POCKET_SACK_IN_A_SACK",
    "KISMET_FEATHER",
    "KAT_FLOWER",
    "KAT_BOUQUET",
    "ACCESSORY_ENRICHMENT",
    "EXPERTISE;1",
    "COMPACT;1",
    "CULTIVATING;1",
    "CHAMPION;1",
    "HECATOMB;1",
    "TOXOPHILITE;1",
    "MINION_STORAGE_EXPANDER",
    "LARGE_DUNGEON_SACK",
    "DWARVEN_MINES_SACK",
    "CRYSTAL_HOLLOWS_SACK",
    "FLOWER_SACK",
    "RUNE_SACK",
    "ATTRIBUTE_SHARD_COOKIE_EATER;1",
    "BUILDERS_WAND",
    "BLOCK_ZAPPER",
    "PORTALIZER",
    "TRIO_CONTACTS_ADDON",
)

_VALID_MODES = ("auto", "normal", "ironman")


def resolve_profile_mode(
    detail: dict | None, mode_arg: str = "auto"
) -> tuple[str, str | None]:
    """Resolve effective mode ('normal' or 'ironman') and optional warning banner."""
    if not isinstance(mode_arg, str):
        raise ValueError(f"Unsupported mode {mode_arg!r}; expected one of {_VALID_MODES}")
    norm_arg = mode_arg.strip().lower()
    if norm_arg not in _VALID_MODES:
        raise ValueError(f"Unsupported mode {mode_arg!r}; expected one of {_VALID_MODES}")

    if norm_arg == "normal":
        return ("normal", None)
    if norm_arg == "ironman":
        return ("ironman", None)

    meta = detail.get("meta") if isinstance(detail, dict) else None
    raw_mode = meta.get("mode") if isinstance(meta, dict) else None
    profile_mode = str(raw_mode or "").strip().lower()
    if profile_mode == "ironman":
        return ("ironman", None)
    if profile_mode in ("stranded", "island"):
        return ("ironman", STRANDED_EOL_WARNING)
    if profile_mode == "bingo":
        return ("ironman", BINGO_MODE_WARNING)
    return ("normal", None)


def _positive_int(raw: object, *, default_if_none: int = 0) -> int:
    if raw is None:
        return default_if_none
    if isinstance(raw, bool):
        return 0
    if isinstance(raw, (int, float)):
        if not math.isfinite(raw) or raw <= 0:
            return 0
        return int(raw)
    try:
        val = float(str(raw).strip())
    except (TypeError, ValueError):
        return 0
    if not math.isfinite(val) or val <= 0:
        return 0
    return int(val)


def _extract_item_qty(item: dict) -> object:
    for key in ("count", "qty", "amount"):
        if key in item and item[key] is not None:
            return item[key]
    return None


def build_owned_pool(
    detail: dict | None,
    island_chests: list[dict] | None = None,
    *,
    include_talisman_bag: bool = False,
) -> dict[str, int]:
    """Sum owned item counts across inventory, ender chest, backpacks, vault, sacks, and island chests."""
    pool: dict[str, int] = {}

    def _add(item_id: object, qty_raw: object, *, default_if_none: int = 1) -> None:
        if not isinstance(item_id, str) and item_id is not None:
            return
        norm_id = str(item_id or "").strip().upper()
        if not norm_id:
            return
        qty = _positive_int(qty_raw, default_if_none=default_if_none)
        if qty > 0:
            pool[norm_id] = pool.get(norm_id, 0) + qty

    def _scan_item_list(entries: object) -> None:
        if not isinstance(entries, list):
            return
        for item in entries:
            if isinstance(item, dict):
                _add(item.get("id"), _extract_item_qty(item), default_if_none=1)

    if isinstance(detail, dict):
        gear = detail.get("gear")
        if isinstance(gear, dict):
            containers = ("inventory", "ender_chest", "personal_vault")
            if include_talisman_bag:
                containers = containers + ("talisman_bag",)
            for key in containers:
                _scan_item_list(gear.get(key))

            backpacks = gear.get("backpacks")
            if isinstance(backpacks, dict):
                for bp_items in backpacks.values():
                    _scan_item_list(bp_items)
            elif isinstance(backpacks, list):
                _scan_item_list(backpacks)

            sacks = gear.get("sacks")
            _scan_sacks(sacks, _add, _scan_item_list)
        if not isinstance(gear, dict) or gear.get("sacks") is None:
            _scan_sacks(detail.get("sacks"), _add, _scan_item_list)

    _scan_item_list(island_chests)
    return pool


def _scan_sacks(sacks: object, add_fn, scan_list_fn) -> None:
    if isinstance(sacks, dict):
        for item_id, qty in sacks.items():
            add_fn(item_id, qty, default_if_none=0)
    elif isinstance(sacks, list):
        scan_list_fn(sacks)


def _parse_inputs(raw_inputs: object) -> list[tuple[str, int]]:
    if not isinstance(raw_inputs, (list, tuple)):
        return []
    parsed: list[tuple[str, int]] = []
    for entry in raw_inputs:
        if not isinstance(entry, (list, tuple)) or len(entry) != 2:
            continue
        ing_id = str(entry[0] or "").strip().upper()
        if not ing_id:
            continue
        qty = _positive_int(entry[1], default_if_none=0)
        if qty > 0:
            parsed.append((ing_id, qty))
    return parsed


def _extract_recipe_entry(raw_entry: object) -> tuple[list[tuple[str, int]], int] | None:
    if isinstance(raw_entry, (list, tuple)):
        inputs = _parse_inputs(raw_entry)
        return (inputs, 1) if inputs else None
    if isinstance(raw_entry, dict):
        inputs = _parse_inputs(raw_entry.get("inputs"))
        if not inputs:
            return None
        out_count = max(1, _positive_int(raw_entry.get("count"), default_if_none=1))
        return (inputs, out_count)
    return None


def index_catalog_recipes(catalog: dict | None) -> dict[str, tuple[list[tuple[str, int]], int]]:
    """Build a normalized lookup index over catalog crafting and forge recipes."""
    recipes: dict[str, tuple[list[tuple[str, int]], int]] = {}
    if not isinstance(catalog, dict):
        return recipes

    crafting = catalog.get("crafting")
    if isinstance(crafting, dict):
        for raw_id, raw_rec in crafting.items():
            norm_id = str(raw_id or "").strip().upper()
            if not norm_id:
                continue
            parsed = _extract_recipe_entry(raw_rec)
            if parsed is not None:
                recipes.setdefault(norm_id, parsed)

    forge = catalog.get("forge")
    if isinstance(forge, list):
        for raw_rec in forge:
            if not isinstance(raw_rec, dict):
                continue
            norm_id = str(raw_rec.get("output_id") or "").strip().upper()
            if not norm_id:
                continue
            parsed = _extract_recipe_entry(raw_rec)
            if parsed is not None:
                recipes.setdefault(norm_id, parsed)
    elif isinstance(forge, dict):
        for raw_id, raw_rec in forge.items():
            norm_id = str(raw_id or "").strip().upper()
            if not norm_id:
                continue
            parsed = _extract_recipe_entry(raw_rec)
            if parsed is not None:
                recipes.setdefault(norm_id, parsed)

    return recipes


_index_catalog_recipes = index_catalog_recipes


def _copy_pool(owned_pool: dict[str, int] | None) -> dict[str, int]:
    if not isinstance(owned_pool, dict):
        return {}
    copied: dict[str, int] = {}
    for k, v in owned_pool.items():
        norm_id = str(k or "").strip().upper()
        if not norm_id:
            continue
        qty = _positive_int(v, default_if_none=0)
        if qty > 0:
            copied[norm_id] = copied.get(norm_id, 0) + qty
    return copied


def _expand_raw(
    norm_id: str,
    qty: int,
    recipes: dict[str, tuple[list[tuple[str, int]], int]],
    *,
    depth: int,
    max_depth: int,
    visiting: frozenset[str],
    raw_out: dict[str, int],
    state: dict,
) -> None:
    if qty <= 0:
        return
    if norm_id == "SKYBLOCK_COIN":
        state["npc_coins"] += float(qty)
        return
    if norm_id in visiting:
        state["cycle_detected"] = True
        raw_out[norm_id] = raw_out.get(norm_id, 0) + qty
        return
    rec = recipes.get(norm_id)
    if rec is not None:
        if depth >= max_depth:
            state["depth_truncated"] = True
            raw_out[norm_id] = raw_out.get(norm_id, 0) + qty
            return
        inputs, out_count = rec
        batches = math.ceil(qty / out_count) if out_count > 1 else qty
        next_visiting = visiting | {norm_id}
        for sub_id, sub_qty in inputs:
            _expand_raw(
                sub_id,
                sub_qty * batches,
                recipes,
                depth=depth + 1,
                max_depth=max_depth,
                visiting=next_visiting,
                raw_out=raw_out,
                state=state,
            )
        return
    raw_out[norm_id] = raw_out.get(norm_id, 0) + qty


def _expand_missing(
    norm_id: str,
    qty: int,
    recipes: dict[str, tuple[list[tuple[str, int]], int]],
    *,
    depth: int,
    max_depth: int,
    visiting: frozenset[str],
    working_pool: dict[str, int],
    missing_out: dict[str, int],
    owned_used: dict[str, int],
    state: dict,
    consumed_delta: dict[str, int] | None = None,
) -> None:
    if qty <= 0:
        return
    if norm_id == "SKYBLOCK_COIN":
        state["missing_npc_coins"] += float(qty)
        return

    if depth >= 1:
        if consumed_delta is None:
            have = working_pool.get(norm_id, 0)
            if have > 0:
                take = min(have, qty)
                working_pool[norm_id] = have - take
                owned_used[norm_id] = owned_used.get(norm_id, 0) + take
                qty -= take
        else:
            have = max(0, working_pool.get(norm_id, 0) - consumed_delta.get(norm_id, 0))
            if have > 0:
                take = min(have, qty)
                consumed_delta[norm_id] = consumed_delta.get(norm_id, 0) + take
                owned_used[norm_id] = owned_used.get(norm_id, 0) + take
                qty -= take
        if qty <= 0:
            return

    if norm_id in visiting:
        state["cycle_detected"] = True
        missing_out[norm_id] = missing_out.get(norm_id, 0) + qty
        return

    rec = recipes.get(norm_id)
    if rec is not None:
        if depth >= max_depth:
            state["depth_truncated"] = True
            missing_out[norm_id] = missing_out.get(norm_id, 0) + qty
            return
        inputs, out_count = rec
        batches = math.ceil(qty / out_count) if out_count > 1 else qty
        next_visiting = visiting | {norm_id}
        for sub_id, sub_qty in inputs:
            _expand_missing(
                sub_id,
                sub_qty * batches,
                recipes,
                depth=depth + 1,
                max_depth=max_depth,
                visiting=next_visiting,
                working_pool=working_pool,
                missing_out=missing_out,
                owned_used=owned_used,
                state=state,
                consumed_delta=consumed_delta,
            )
        return

    missing_out[norm_id] = missing_out.get(norm_id, 0) + qty


def flatten_inputs_to_raw_materials(
    inputs: Iterable[tuple[str, int]],
    catalog: dict | None,
    *,
    owned_pool: dict[str, int] | None = None,
    max_depth: int = 8,
    mutate_pool: bool = False,
    recipes_index: dict[str, tuple[list[tuple[str, int]], int]] | None = None,
    compute_raw: bool = True,
    pool_is_normalized: bool = False,
) -> dict:
    """Flatten a list of (item_id, qty) recipe inputs into raw farmable materials and NPC coins."""
    recipes = recipes_index if recipes_index is not None else index_catalog_recipes(catalog)
    parsed_inputs = _parse_inputs(list(inputs or []))
    eff_depth = max(0, int(max_depth))

    raw_materials: dict[str, int] = {}
    raw_state = {"npc_coins": 0.0, "cycle_detected": False, "depth_truncated": False}
    if compute_raw or owned_pool is None:
        for ing_id, qty in parsed_inputs:
            _expand_raw(
                ing_id,
                qty,
                recipes,
                depth=1,
                max_depth=eff_depth + 1,
                visiting=frozenset(),
                raw_out=raw_materials,
                state=raw_state,
            )

    owned_used: dict[str, int] = {}
    if owned_pool is not None:
        if mutate_pool:
            working_pool = owned_pool
            consumed_delta = None
        elif pool_is_normalized:
            working_pool = owned_pool
            consumed_delta = {}
        else:
            working_pool = _copy_pool(owned_pool)
            consumed_delta = None
        missing_materials: dict[str, int] = {}
        miss_state = {
            "missing_npc_coins": 0.0,
            "cycle_detected": False,
            "depth_truncated": False,
        }
        for ing_id, qty in parsed_inputs:
            _expand_missing(
                ing_id,
                qty,
                recipes,
                depth=1,
                max_depth=eff_depth + 1,
                visiting=frozenset(),
                working_pool=working_pool,
                missing_out=missing_materials,
                owned_used=owned_used,
                state=miss_state,
                consumed_delta=consumed_delta,
            )
        missing_npc_coins = miss_state["missing_npc_coins"]
        cycle_detected = raw_state["cycle_detected"] or miss_state["cycle_detected"]
        depth_truncated = raw_state["depth_truncated"] or miss_state["depth_truncated"]
    else:
        missing_materials = dict(raw_materials)
        missing_npc_coins = raw_state["npc_coins"]
        cycle_detected = raw_state["cycle_detected"]
        depth_truncated = raw_state["depth_truncated"]

    total_missing_count = sum(missing_materials.values())
    return {
        "raw_materials": raw_materials,
        "npc_coins": raw_state["npc_coins"],
        "missing_materials": missing_materials,
        "missing_npc_coins": missing_npc_coins,
        "owned_used": owned_used,
        "ready_to_craft": not missing_materials,
        "total_missing_count": total_missing_count,
        "cycle_detected": cycle_detected,
        "depth_truncated": depth_truncated,
    }


def flatten_recipe_to_raw_materials(
    item_id: str,
    catalog: dict | None,
    *,
    owned_pool: dict[str, int] | None = None,
    max_depth: int = 8,
    mutate_pool: bool = False,
    recipes_index: dict[str, tuple[list[tuple[str, int]], int]] | None = None,
    compute_raw: bool = True,
    pool_is_normalized: bool = False,
) -> dict:
    """Recursively flatten a crafting or forge item recipe to raw farmable items and NPC coins."""
    norm_id = str(item_id or "").strip().upper()
    recipes = recipes_index if recipes_index is not None else index_catalog_recipes(catalog)
    eff_depth = max(0, int(max_depth))

    raw_materials: dict[str, int] = {}
    raw_state = {"npc_coins": 0.0, "cycle_detected": False, "depth_truncated": False}
    if norm_id and (compute_raw or owned_pool is None):
        _expand_raw(
            norm_id,
            1,
            recipes,
            depth=0,
            max_depth=eff_depth,
            visiting=frozenset(),
            raw_out=raw_materials,
            state=raw_state,
        )

    owned_used: dict[str, int] = {}
    if owned_pool is not None:
        if mutate_pool:
            working_pool = owned_pool
            consumed_delta = None
        elif pool_is_normalized:
            working_pool = owned_pool
            consumed_delta = {}
        else:
            working_pool = _copy_pool(owned_pool)
            consumed_delta = None
        missing_materials: dict[str, int] = {}
        miss_state = {
            "missing_npc_coins": 0.0,
            "cycle_detected": False,
            "depth_truncated": False,
        }
        if norm_id:
            _expand_missing(
                norm_id,
                1,
                recipes,
                depth=0,
                max_depth=eff_depth,
                visiting=frozenset(),
                working_pool=working_pool,
                missing_out=missing_materials,
                owned_used=owned_used,
                state=miss_state,
                consumed_delta=consumed_delta,
            )
        missing_npc_coins = miss_state["missing_npc_coins"]
        cycle_detected = raw_state["cycle_detected"] or miss_state["cycle_detected"]
        depth_truncated = raw_state["depth_truncated"] or miss_state["depth_truncated"]
    else:
        missing_materials = dict(raw_materials)
        missing_npc_coins = raw_state["npc_coins"]
        cycle_detected = raw_state["cycle_detected"]
        depth_truncated = raw_state["depth_truncated"]

    total_missing_count = sum(missing_materials.values())
    return {
        "item_id": norm_id,
        "craftable": norm_id in recipes,
        "raw_materials": raw_materials,
        "npc_coins": raw_state["npc_coins"],
        "missing_materials": missing_materials,
        "missing_npc_coins": missing_npc_coins,
        "owned_used": owned_used,
        "ready_to_craft": not missing_materials,
        "total_missing_count": total_missing_count,
        "cycle_detected": cycle_detected,
        "depth_truncated": depth_truncated,
    }


def format_material_summary(
    materials: dict[str, int], *, max_items: int = 4, npc_coins: float = 0.0
) -> str:
    """Format a compact sorted material list for CLI tables."""
    parts: list[str] = []
    sorted_items = sorted(materials.items(), key=lambda kv: (-kv[1], kv[0]))
    for mat_id, qty in sorted_items[:max_items]:
        parts.append(f"{qty:,}x {mat_id}")
    if len(sorted_items) > max_items:
        parts.append(f"+{len(sorted_items) - max_items} more")
    if npc_coins > 0:
        parts.append(f"{int(round(npc_coins)):,} NPC coins")
    return ", ".join(parts) if parts else "none"
