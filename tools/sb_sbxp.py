#!/usr/bin/env python3
"""Cross-system SkyBlock XP optimizer combining free and coin-buyable upgrades."""

import heapq
import math
from pathlib import Path
import sys

if sys.stdout is not None and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from sb_constants import MINION_TIER_SB_XP  # noqa: E402
import sb_fishing  # noqa: E402
import sb_garden  # noqa: E402
import sb_mining  # noqa: E402
import sb_prices  # noqa: E402

FAIRY_SOULS_MAX: int = 295
FAIRY_SOUL_EXCHANGE_SIZE: int = 5
FAIRY_SOUL_EXCHANGE_XP: int = 10

TROPHY_TIERS_ORDER: tuple[str, ...] = ("bronze", "silver", "gold", "diamond")
TROPHY_FISH_TIER_XP: dict[str, int] = {
    "bronze": 4,
    "silver": 8,
    "gold": 16,
    "diamond": 32,
}
TROPHY_FROG_TIER_XP: dict[str, int] = {
    "bronze": 3,
    "silver": 6,
    "gold": 12,
    "diamond": 24,
}

SYSTEM_LABELS: dict[str, str] = {
    "accessories": "Accessories",
    "minions": "Minions",
    "attributes": "Attributes",
    "pets": "Pets",
    "essence": "Essence",
    "fossils": "Fossils",
    "composter": "Composter",
}


def _safe_nonneg_int(val: object, default: int = 0) -> int:
    if val is None or isinstance(val, bool):
        return default
    if isinstance(val, int):
        return max(0, val)
    if isinstance(val, float):
        if not math.isfinite(val):
            return default
        return max(0, int(val))
    try:
        return max(0, int(str(val).strip()))
    except (TypeError, ValueError):
        return default


def _safe_optional_int(val: object) -> int | None:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, int):
        return val
    if isinstance(val, float):
        if not math.isfinite(val):
            return None
        return int(val)
    try:
        return int(str(val).strip())
    except (TypeError, ValueError):
        return None


def _safe_positive_float(val: object) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        num = float(val)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(num) or num <= 0.0:
        return None
    return num


def _safe_nonneg_float(val: object) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        num = float(val)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(num) or num < 0.0:
        return None
    return num


def _extract_free_museum(museum_res: dict | None) -> tuple[list[dict], bool]:
    if not isinstance(museum_res, dict):
        return [], False
    enabled = bool(museum_res.get("museum_enabled", False))
    entries: list[dict] = []

    for s in museum_res.get("armor_sets") or []:
        if not isinstance(s, dict):
            continue
        xp = _safe_nonneg_int(s.get("xp"))
        if xp <= 0:
            continue
        val = _safe_nonneg_float(s.get("value"))
        set_id = str(s.get("set_id") or "")
        entries.append(
            {
                "kind": "armor_set",
                "id": set_id,
                "name": str(s.get("name") or set_id),
                "category": str(s.get("category") or "ARMOR"),
                "sb_xp": xp,
                "value": val,
                "value_is_estimated": bool(s.get("value_is_estimated")),
                "high_value": bool(s.get("high_value")),
                "locations": [str(loc) for loc in (s.get("locations") or [])],
            }
        )

    for item in museum_res.get("items") or []:
        if not isinstance(item, dict):
            continue
        xp = _safe_nonneg_int(item.get("xp"))
        if xp <= 0:
            continue
        val = _safe_nonneg_float(item.get("value"))
        item_id = str(item.get("id") or "")
        entries.append(
            {
                "kind": "item",
                "id": item_id,
                "name": str(item.get("name") or item_id),
                "category": str(item.get("category") or ""),
                "sb_xp": xp,
                "value": val,
                "value_is_estimated": bool(item.get("value_is_estimated")),
                "high_value": bool(item.get("high_value")),
                "locations": [str(loc) for loc in (item.get("locations") or [])],
            }
        )

    entries.sort(
        key=lambda e: (-e["sb_xp"], 1 if e["high_value"] else 0, e["name"].lower(), e["id"])
    )
    return entries, enabled


def _extract_free_fairy_souls(detail: dict) -> tuple[dict | None, int]:
    misc = detail.get("misc") if isinstance(detail.get("misc"), dict) else {}
    current_souls = _safe_nonneg_int(misc.get("fairy_souls"), default=0)
    if current_souls >= FAIRY_SOULS_MAX:
        return None, current_souls
    souls_needed = FAIRY_SOUL_EXCHANGE_SIZE - (current_souls % FAIRY_SOUL_EXCHANGE_SIZE)
    return (
        {
            "current_souls": current_souls,
            "max_souls": FAIRY_SOULS_MAX,
            "souls_needed": souls_needed,
            "sb_xp": FAIRY_SOUL_EXCHANGE_XP,
            "label": (
                f"Tia Fairy Soul Exchange ({current_souls}/{FAIRY_SOULS_MAX}, "
                f"need {souls_needed} for +{FAIRY_SOUL_EXCHANGE_XP} SB XP)"
            ),
        },
        current_souls,
    )


def _extract_free_bestiary(bestiary_res: dict | None) -> tuple[list[dict], dict]:
    if not isinstance(bestiary_res, dict):
        return [], {}
    candidates: list[dict] = []
    for fam in bestiary_res.get("families") or []:
        if not isinstance(fam, dict) or fam.get("is_maxed"):
            continue
        kills_needed = _safe_optional_int(fam.get("kills_to_next_tier"))
        if kills_needed is None or kills_needed < 0:
            continue
        cur_tier = _safe_nonneg_int(fam.get("current_tier"))
        max_tier = _safe_nonneg_int(fam.get("max_tier"))
        candidates.append(
            {
                "name": str(fam.get("name") or ""),
                "island_name": str(fam.get("island_name") or fam.get("island_key") or ""),
                "subcategory_name": fam.get("subcategory_name"),
                "current_tier": cur_tier,
                "max_tier": max_tier,
                "kills": _safe_nonneg_int(fam.get("kills")),
                "next_tier_threshold": _safe_optional_int(fam.get("next_tier_threshold")),
                "kills_to_next_tier": kills_needed,
                "tier_xp": 1,
                "note": "+1 tier (+10 SB XP every 10 milestones)",
            }
        )
    candidates.sort(
        key=lambda r: (r["kills_to_next_tier"], -r["current_tier"], r["name"].lower())
    )
    summary = {
        "current_milestone": _safe_nonneg_int(bestiary_res.get("current_milestone")),
        "tiers_to_next_milestone": _safe_nonneg_int(bestiary_res.get("tiers_to_next_milestone")),
        "milestones_to_next_sb_xp": _safe_nonneg_int(bestiary_res.get("milestones_to_next_sb_xp")),
    }
    return candidates[:5], summary


def _is_attribute_step_free(step: dict) -> bool:
    if bool(step.get("free")) or bool(step.get("free_in_box")):
        return True
    cost_raw = step.get("step_cost") if "step_cost" in step else step.get("cost")
    cost_val = _safe_nonneg_float(cost_raw)
    if cost_val is not None and cost_val == 0.0:
        return True
    buy_raw = step.get("buy_shards") if "buy_shards" in step else step.get("buy_count")
    buy_val = _safe_optional_int(buy_raw)
    if buy_val is not None and buy_val == 0:
        return True
    return False


def _extract_free_attributes(attributes_res: dict | None) -> list[dict]:
    if not isinstance(attributes_res, dict):
        return []
    out: list[dict] = []
    for step in attributes_res.get("steps") or []:
        if not isinstance(step, dict) or not _is_attribute_step_free(step):
            continue
        sb_xp = _safe_nonneg_int(step.get("xp"), default=1)
        if sb_xp <= 0:
            sb_xp = 1
        out.append(
            {
                "shard_id": str(step.get("shard_id") or ""),
                "name": str(step.get("name") or step.get("shard_id") or ""),
                "rarity": str(step.get("rarity") or ""),
                "from_level": _safe_nonneg_int(step.get("from_level")),
                "to_level": _safe_nonneg_int(step.get("to_level")),
                "sb_xp": sb_xp,
                "owned_used": _safe_nonneg_int(step.get("owned_used")),
            }
        )
    return out


def _is_essence_step_free(step: dict) -> bool:
    net_raw = step.get("net_buy_cost")
    net_val = _safe_nonneg_float(net_raw)
    if net_val is not None and net_val == 0.0:
        return True
    missing = _safe_optional_int(step.get("missing_essence"))
    owned_used = _safe_nonneg_int(step.get("owned_essence_used"))
    if missing == 0 and owned_used > 0:
        return True
    return False


def _extract_free_essence(essence_res: dict | None) -> list[dict]:
    if not isinstance(essence_res, dict):
        return []
    out: list[dict] = []
    for step in essence_res.get("steps") or []:
        if not isinstance(step, dict) or not _is_essence_step_free(step):
            continue
        sb_xp = _safe_nonneg_int(step.get("sb_xp"))
        if sb_xp <= 0:
            continue
        out.append(
            {
                "shop_id": str(step.get("shop_id") or ""),
                "shop_name": str(step.get("shop_name") or ""),
                "perk_id": str(step.get("perk_id") or ""),
                "perk_name": str(step.get("perk_name") or step.get("perk_id") or ""),
                "from_level": _safe_nonneg_int(step.get("from_level")),
                "to_level": _safe_nonneg_int(step.get("to_level")),
                "essence_cost": _safe_nonneg_int(step.get("essence_cost")),
                "owned_essence_used": _safe_nonneg_int(step.get("owned_essence_used")),
                "sb_xp": sb_xp,
            }
        )
    return out


def _extract_accessory_coin_opps(missing_mp_res: dict | None) -> list[dict]:
    if not isinstance(missing_mp_res, dict):
        return []
    out: list[dict] = []
    for row in missing_mp_res.get("buyable") or []:
        if not isinstance(row, dict):
            continue
        cost = _safe_positive_float(
            row.get("cost") if row.get("cost") is not None else row.get("step_cost")
        )
        mp_gain = _safe_nonneg_int(
            row.get("delta_mp") if row.get("delta_mp") is not None else row.get("mp_gain")
        )
        if cost is None or mp_gain <= 0:
            continue
        item_id = str(row.get("id") or "")
        name = str(row.get("name") or item_id)
        tier = str(row.get("tier") or "")
        notes: list[str] = []
        if row.get("low_liquidity"):
            notes.append("[LOW-LIQ]")
        src = str(row.get("price_source") or "")
        if src == "craft":
            notes.append("[CRAFT]")
        label = f"{name} ({tier})" if tier else name
        out.append(
            {
                "system": "accessories",
                "id": item_id,
                "label": label,
                "cost": cost,
                "sb_xp": mp_gain,
                "effective_sb_xp": mp_gain,
                "raw_sb_xp": mp_gain,
                "coins_per_sb_xp": cost / mp_gain,
                "notes": notes,
                "meta": {
                    "tier": tier,
                    "delta_mp": mp_gain,
                    "price_source": src,
                    "upgrade_from": row.get("upgrade_from"),
                },
            }
        )
    return out


def _extract_minion_coin_opps(minions_res: dict | None) -> list[dict]:
    if not isinstance(minions_res, dict):
        return []
    out: list[dict] = []
    for cand in minions_res.get("candidates") or []:
        if not isinstance(cand, dict):
            continue
        cost = _safe_positive_float(cand.get("step_cost"))
        tier = _safe_nonneg_int(cand.get("tier"))
        raw_xp = _safe_optional_int(cand.get("sb_xp"))
        sb_xp = raw_xp if (raw_xp is not None and raw_xp > 0) else int(MINION_TIER_SB_XP.get(tier, 0))
        if cost is None or sb_xp <= 0:
            continue
        cand_id = str(cand.get("id") or f"{cand.get('minion_type', 'MINION')}_{tier}")
        name = str(cand.get("name") or cand_id)
        notes: list[str] = []
        if cand.get("unlocked") is False:
            unlock_s = str(cand.get("unlock_status") or "Locked")
            notes.append(f"[LOCKED: {unlock_s}]")
        if cand.get("in_next_slot"):
            notes.append("[NEXT-SLOT]")
        net_cost = _safe_nonneg_float(cand.get("net_buy_cost"))
        if net_cost is not None and net_cost < cost:
            notes.append(f"[Net {sb_prices.fmt_coins(net_cost)}]")
        out.append(
            {
                "system": "minions",
                "id": cand_id,
                "label": name,
                "cost": cost,
                "sb_xp": sb_xp,
                "effective_sb_xp": sb_xp,
                "raw_sb_xp": sb_xp,
                "coins_per_sb_xp": cost / sb_xp,
                "notes": notes,
                "meta": {
                    "minion_type": cand.get("minion_type"),
                    "tier": tier,
                    "current_tier": cand.get("current_tier"),
                    "unlocked": cand.get("unlocked", True),
                    "net_buy_cost": net_cost,
                },
            }
        )
    return out


def _extract_attribute_coin_opps(attributes_res: dict | None) -> list[dict]:
    if not isinstance(attributes_res, dict):
        return []
    out: list[dict] = []
    for step in attributes_res.get("steps") or []:
        if not isinstance(step, dict) or _is_attribute_step_free(step):
            continue
        cost_raw = step.get("step_cost") if "step_cost" in step else step.get("cost")
        cost = _safe_positive_float(cost_raw)
        sb_xp = _safe_nonneg_int(step.get("xp"), default=1)
        if cost is None or sb_xp <= 0:
            continue
        shard_id = str(step.get("shard_id") or "")
        name = str(step.get("name") or shard_id)
        from_lv = _safe_nonneg_int(step.get("from_level"))
        to_lv = _safe_nonneg_int(step.get("to_level"))
        notes: list[str] = []
        owned_used = _safe_nonneg_int(step.get("owned_used"))
        if owned_used > 0:
            notes.append(f"[{owned_used} in box]")
        out.append(
            {
                "system": "attributes",
                "id": shard_id,
                "label": f"{name} Lv {from_lv}->{to_lv}",
                "cost": cost,
                "sb_xp": sb_xp,
                "effective_sb_xp": sb_xp,
                "raw_sb_xp": sb_xp,
                "coins_per_sb_xp": cost / sb_xp,
                "notes": notes,
                "meta": {
                    "shard_id": shard_id,
                    "rarity": step.get("rarity"),
                    "from_level": from_lv,
                    "to_level": to_lv,
                    "buy_shards": _safe_nonneg_int(step.get("buy_shards")),
                    "owned_used": owned_used,
                },
            }
        )
    return out


def _extract_pet_coin_opps(
    detail: dict,
    pets_res: dict | None,
) -> tuple[list[dict], int, int | None, int, str | None, list[dict]]:
    pets_block = detail.get("pets") if isinstance(detail.get("pets"), dict) else {}
    current_from_res = (
        _safe_optional_int(pets_res.get("current_pet_score"))
        if isinstance(pets_res, dict)
        else None
    )
    current_from_detail = _safe_optional_int(pets_block.get("pet_score"))
    current_score = (
        max(0, current_from_res)
        if current_from_res is not None
        else (max(0, current_from_detail) if current_from_detail is not None else 0)
    )

    leveling_block = detail.get("leveling") if isinstance(detail.get("leveling"), dict) else {}
    highest_score = _safe_optional_int(leveling_block.get("highest_pet_score"))
    if highest_score is None and isinstance(pets_res, dict):
        highest_score = _safe_optional_int(pets_res.get("highest_pet_score"))

    score_deficit = (
        max(0, highest_score - current_score) if highest_score is not None else 0
    )
    pet_score_warning: str | None = None
    if score_deficit > 0:
        pet_score_warning = (
            f"Current Pet Score ({current_score}) is {score_deficit} below highest recorded "
            f"({highest_score}); the first {score_deficit} Pet Score point(s) yield 0 new SkyBlock XP."
        )

    if not isinstance(pets_res, dict):
        return [], current_score, highest_score, score_deficit, pet_score_warning, []

    candidates: list[dict] = []
    for row in pets_res.get("rows") or []:
        if not isinstance(row, dict):
            continue
        price = _safe_positive_float(row.get("price"))
        delta_score = _safe_nonneg_int(row.get("delta_score"))
        if price is None or delta_score <= 0:
            continue
        cps_raw = _safe_positive_float(row.get("coins_per_score"))
        cps = cps_raw if cps_raw is not None else (price / delta_score)
        candidates.append(
            {
                "row": row,
                "pet_id": str(row.get("pet_id") or "").strip().upper(),
                "family": str(row.get("family") or row.get("pet_id") or "").strip().upper(),
                "rarity": str(row.get("rarity") or "").strip().upper(),
                "display_name": str(row.get("display_name") or row.get("pet_id") or ""),
                "price": price,
                "delta_score": delta_score,
                "coins_per_score": cps,
            }
        )

    candidates.sort(
        key=lambda c: (c["coins_per_score"], c["price"], c["pet_id"], c["rarity"])
    )

    seen_families: set[str] = set()
    remaining_deficit = score_deficit
    absorbed_prefix_cost = 0.0
    absorbed_prefix_pets: list[str] = []
    out: list[dict] = []
    deficit_excluded: list[dict] = []

    for cand in candidates:
        fam = cand["family"] or cand["pet_id"]
        if fam in seen_families:
            continue
        seen_families.add(fam)

        delta_score = cand["delta_score"]
        absorbed = min(remaining_deficit, delta_score)
        remaining_deficit -= absorbed
        eff_score = delta_score - absorbed
        raw_sb_xp = delta_score * 3
        eff_sb_xp = eff_score * 3

        if eff_sb_xp <= 0:
            absorbed_prefix_cost += cand["price"]
            absorbed_prefix_pets.append(cand["pet_id"])
            deficit_excluded.append(
                {
                    "pet_id": cand["pet_id"],
                    "display_name": cand["display_name"],
                    "rarity": cand["rarity"],
                    "delta_score": delta_score,
                    "absorbed_score": absorbed,
                    "price": cand["price"],
                    "effective_sb_xp": 0,
                }
            )
            continue

        row = cand["row"]
        notes: list[str] = []
        src = str(row.get("source") or "")
        if src == "npc":
            notes.append("[NPC]")
        if row.get("low_liq"):
            notes.append("[LOW-LIQ]")
        if row.get("is_max_upgrade"):
            notes.append("[MAX-LVL]")
        if absorbed > 0:
            notes.append(f"[DEFICIT -{absorbed} score]")

        raw_price = cand["price"]
        prereq_cost = absorbed_prefix_cost
        prereq_pets = list(absorbed_prefix_pets)
        if prereq_cost > 0.0:
            notes.append(f"[+{sb_prices.fmt_coins(prereq_cost)} deficit prereq]")
            absorbed_prefix_cost = 0.0
            absorbed_prefix_pets = []

        total_cost = raw_price + prereq_cost
        out.append(
            {
                "system": "pets",
                "id": f"{cand['pet_id']}:{cand['rarity']}",
                "label": f"{cand['display_name']} ({cand['rarity']})",
                "cost": total_cost,
                "sb_xp": eff_sb_xp,
                "effective_sb_xp": eff_sb_xp,
                "raw_sb_xp": raw_sb_xp,
                "coins_per_sb_xp": total_cost / eff_sb_xp,
                "notes": notes,
                "meta": {
                    "pet_id": cand["pet_id"],
                    "family": fam,
                    "rarity": cand["rarity"],
                    "delta_score": delta_score,
                    "effective_score": eff_score,
                    "absorbed_score": absorbed,
                    "raw_price": raw_price,
                    "deficit_prereq_cost": prereq_cost,
                    "deficit_prereq_pets": prereq_pets,
                    "source": src,
                },
            }
        )

    return out, current_score, highest_score, score_deficit, pet_score_warning, deficit_excluded


def _extract_essence_coin_opps(essence_res: dict | None) -> list[dict]:
    if not isinstance(essence_res, dict):
        return []
    out: list[dict] = []
    for step in essence_res.get("steps") or []:
        if not isinstance(step, dict):
            continue
        bz_cost = _safe_positive_float(step.get("bz_cost"))
        net_cost = _safe_positive_float(step.get("net_buy_cost"))
        sb_xp = _safe_nonneg_int(step.get("sb_xp"))
        if bz_cost is None or net_cost is None or sb_xp <= 0:
            continue
        shop_id = str(step.get("shop_id") or "")
        shop_name = str(step.get("shop_name") or shop_id)
        perk_id = str(step.get("perk_id") or "")
        perk_name = str(step.get("perk_name") or perk_id)
        from_lv = _safe_nonneg_int(step.get("from_level"))
        to_lv = _safe_nonneg_int(step.get("to_level"))
        owned_used = _safe_nonneg_int(step.get("owned_essence_used"))
        notes: list[str] = []
        if owned_used > 0:
            notes.append(f"[Net {sb_prices.fmt_coins(net_cost)}]")
        out.append(
            {
                "system": "essence",
                "id": f"{shop_id}:{perk_id}:{to_lv}",
                "label": f"{shop_name}: {perk_name} Lv {from_lv}->{to_lv}",
                "cost": bz_cost,
                "sb_xp": sb_xp,
                "effective_sb_xp": sb_xp,
                "raw_sb_xp": sb_xp,
                "coins_per_sb_xp": bz_cost / sb_xp,
                "notes": notes,
                "meta": {
                    "shop_id": shop_id,
                    "shop_name": shop_name,
                    "perk_id": perk_id,
                    "from_level": from_lv,
                    "to_level": to_lv,
                    "net_buy_cost": net_cost,
                    "owned_essence_used": owned_used,
                },
            }
        )
    return out


def _collect_owned_item_counts(
    detail: dict,
    island_chests: list[dict] | None = None,
) -> dict[str, int]:
    pool: dict[str, int] = {}

    def _add(item_id: object, qty_raw: object) -> None:
        if not item_id:
            return
        nid = str(item_id).strip().upper()
        if not nid:
            return
        qty = _safe_nonneg_int(qty_raw, 1 if qty_raw is None else 0)
        if qty > 0:
            pool[nid] = pool.get(nid, 0) + qty

    gear = detail.get("gear") if isinstance(detail.get("gear"), dict) else {}
    for container in ("inventory", "ender_chest", "personal_vault"):
        items = gear.get(container)
        if isinstance(items, list):
            for item in items:
                if isinstance(item, dict):
                    _add(item.get("id"), item.get("count"))
    backpacks = gear.get("backpacks")
    if isinstance(backpacks, dict):
        for bp_items in backpacks.values():
            if isinstance(bp_items, list):
                for item in bp_items:
                    if isinstance(item, dict):
                        _add(item.get("id"), item.get("count"))
    elif isinstance(backpacks, list):
        for item in backpacks:
            if isinstance(item, dict):
                _add(item.get("id"), item.get("count"))
    sacks = gear.get("sacks")
    if isinstance(sacks, dict):
        for iid, qty in sacks.items():
            _add(iid, qty)
    elif isinstance(sacks, list):
        for item in sacks:
            if isinstance(item, dict):
                _add(item.get("id"), item.get("count"))
    if isinstance(island_chests, list):
        for item in island_chests:
            if isinstance(item, dict):
                _add(item.get("id"), item.get("count"))
    return pool


def _price_buy_unit(prices: object, item_id: str, buy_mode: str) -> float | None:
    if prices is None or not hasattr(prices, "buy_price"):
        return None
    try:
        raw = prices.buy_price(item_id, mode=buy_mode)  # type: ignore[attr-defined]
    except Exception:
        return None
    if isinstance(raw, tuple):
        raw = raw[0] if raw else None
    return _safe_positive_float(raw)


def _extract_fossils_opps(
    glacite_res: dict | None,
    owned_pool: dict[str, int],
    prices: object,
    buy_mode: str,
    ironman: bool,
) -> tuple[list[dict], list[dict], list[dict], dict]:
    if not isinstance(glacite_res, dict):
        return [], [], [], {}
    f_block = glacite_res.get("fossils")
    if not isinstance(f_block, dict):
        return [], [], [], {}

    donated_count = _safe_nonneg_int(f_block.get("donated_count"))
    total_count = _safe_nonneg_int(f_block.get("total_count"), 8)
    sb_xp_earned = _safe_nonneg_int(f_block.get("sb_xp_earned"), donated_count * 10)
    sb_xp_total = _safe_nonneg_int(f_block.get("sb_xp_total"), 80)
    sb_xp_remaining = _safe_nonneg_int(
        f_block.get("sb_xp_remaining"), max(0, sb_xp_total - sb_xp_earned)
    )
    summary = {
        "donated_count": donated_count,
        "total_count": total_count,
        "sb_xp_earned": sb_xp_earned,
        "sb_xp_remaining": sb_xp_remaining,
        "sb_xp_total": sb_xp_total,
    }

    free_owned: list[dict] = []
    progression: list[dict] = []
    coin_opps: list[dict] = []
    seen_ids: set[str] = set()

    for entry in f_block.get("missing") or []:
        if not isinstance(entry, dict):
            continue
        fid = str(entry.get("id") or "").strip().upper()
        if not fid or fid in seen_ids:
            continue
        seen_ids.add(fid)
        name = str(entry.get("name") or fid)
        pet = str(entry.get("pet") or "")
        xp = _safe_nonneg_int(entry.get("sb_xp"), 10)
        if xp <= 0:
            continue
        powder = _safe_nonneg_int(entry.get("glacite_powder"), 30_000)

        is_owned = owned_pool.get(fid, 0) > 0 or (
            fid == "HELIX" and owned_pool.get("HELIX_FOSSIL", 0) > 0
        )
        if is_owned:
            free_owned.append(
                {
                    "id": fid,
                    "name": name,
                    "pet": pet,
                    "sb_xp": xp,
                    "glacite_powder": powder,
                    "source": "owned",
                }
            )
            continue

        cost = None
        if not ironman:
            cost = _price_buy_unit(prices, fid, buy_mode)
            if cost is None and fid == "HELIX":
                cost = _price_buy_unit(prices, "HELIX_FOSSIL", buy_mode)

        if not ironman and cost is not None:
            coin_opps.append(
                {
                    "system": "fossils",
                    "id": fid,
                    "label": f"{name} Donation",
                    "cost": cost,
                    "sb_xp": xp,
                    "effective_sb_xp": xp,
                    "raw_sb_xp": xp,
                    "coins_per_sb_xp": cost / xp,
                    "notes": ["+30k Glacite Powder"],
                    "meta": {"fossil_id": fid, "pet": pet, "glacite_powder": powder},
                }
            )
        else:
            progression.append(
                {
                    "id": fid,
                    "name": name,
                    "pet": pet,
                    "sb_xp": xp,
                    "glacite_powder": powder,
                    "source": "excavate",
                }
            )

    return free_owned, progression, coin_opps, summary


def _extract_composter_opps(
    garden_res: dict | None,
    garden_catalog: dict | None,
    prices: object,
    buy_mode: str,
    ironman: bool,
) -> tuple[list[dict], list[dict], dict]:
    if not isinstance(garden_res, dict):
        return [], [], {}
    enabled = bool(garden_res.get("enabled") is True)
    comp = garden_res.get("composter") if isinstance(garden_res.get("composter"), dict) else {}
    if not enabled:
        return (
            [],
            [],
            {
                "enabled": False,
                "sb_xp_earned": 0,
                "sb_xp_max": sb_garden.COMPOSTER_MAX_SB_XP,
                "sb_xp_remaining": 0,
            },
        )

    sb_xp_earned = _safe_nonneg_int(comp.get("sb_xp_earned"))
    sb_xp_max = _safe_nonneg_int(comp.get("sb_xp_max"), sb_garden.COMPOSTER_MAX_SB_XP)
    sb_xp_remaining = _safe_nonneg_int(
        comp.get("sb_xp_remaining"), max(0, sb_xp_max - sb_xp_earned)
    )
    summary = {
        "enabled": True,
        "sb_xp_earned": sb_xp_earned,
        "sb_xp_max": sb_xp_max,
        "sb_xp_remaining": sb_xp_remaining,
    }
    if not isinstance(garden_catalog, dict):
        return [], [], summary

    comp_cat = garden_catalog.get("composter") if isinstance(garden_catalog.get("composter"), dict) else {}
    upgrades_map = comp_cat.get("upgrades") if isinstance(comp_cat.get("upgrades"), dict) else {}
    tier_xp_map = comp_cat.get("tier_sb_xp") if isinstance(comp_cat.get("tier_sb_xp"), dict) else {}
    cur_upgrades = comp.get("upgrades") if isinstance(comp.get("upgrades"), dict) else {}

    progression: list[dict] = []
    coin_opps: list[dict] = []
    for track in sb_garden.COMPOSTER_TRACKS:
        cur_lvl = _safe_nonneg_int(cur_upgrades.get(track), 0)
        track_list = upgrades_map.get(track) or []
        xp_curve = tier_xp_map.get(track) or ()
        track_label = track.replace("_", " ").title()
        chain_broken = False
        for tier_idx in range(cur_lvl, min(sb_garden.COMPOSTER_MAX_TIER, len(track_list))):
            t_obj = track_list[tier_idx]
            if not isinstance(t_obj, dict):
                break
            to_level = tier_idx + 1
            xp = _safe_nonneg_int(xp_curve[tier_idx] if tier_idx < len(xp_curve) else 0)
            if xp <= 0:
                continue
            brass = _safe_nonneg_int(t_obj.get("brass"), 0)
            items = dict(t_obj.get("items") or {})

            if tier_idx == cur_lvl:
                progression.append(
                    {
                        "track": track,
                        "label": f"{track_label} Lv {to_level - 1}->{to_level}",
                        "from_level": to_level - 1,
                        "to_level": to_level,
                        "sb_xp": xp,
                        "brass": brass,
                        "items": items,
                    }
                )

            if ironman or prices is None or chain_broken:
                continue

            total_cost = 0.0
            missing_price = False
            for iid, qty_raw in items.items():
                qty = _safe_nonneg_int(qty_raw, 0)
                if qty <= 0:
                    continue
                unit = _price_buy_unit(prices, str(iid), buy_mode)
                if unit is None:
                    missing_price = True
                    break
                total_cost += unit * qty
            if missing_price or total_cost <= 0.0 or not math.isfinite(total_cost):
                chain_broken = True
                continue

            coin_opps.append(
                {
                    "system": "composter",
                    "id": f"composter:{track}:{to_level}",
                    "label": f"Composter {track_label} Lv {to_level - 1}->{to_level}",
                    "cost": total_cost,
                    "sb_xp": xp,
                    "effective_sb_xp": xp,
                    "raw_sb_xp": xp,
                    "coins_per_sb_xp": total_cost / xp,
                    "notes": [f"[{brass:,} Brass (non-buyable, time-gated)]"],
                    "meta": {
                        "track": track,
                        "from_level": to_level - 1,
                        "to_level": to_level,
                        "brass": brass,
                        "items": items,
                    },
                }
            )

    return progression, coin_opps, summary


def _trophy_species_progress(
    highest_tier: str | None,
    tier_xp_map: dict[str, int],
) -> tuple[int, int, str | None, int]:
    norm = str(highest_tier or "").strip().lower()
    rank = (TROPHY_TIERS_ORDER.index(norm) + 1) if norm in TROPHY_TIERS_ORDER else 0
    earned = sum(tier_xp_map[t] for t in TROPHY_TIERS_ORDER[:rank])
    total = sum(tier_xp_map.values())
    remaining = max(0, total - earned)
    if rank >= len(TROPHY_TIERS_ORDER):
        return earned, 0, None, 0
    nxt = TROPHY_TIERS_ORDER[rank]
    return earned, remaining, nxt, tier_xp_map[nxt]


def _extract_trophy_fishing_opps(
    fishing_res: dict | None,
) -> tuple[list[dict], dict]:
    if not isinstance(fishing_res, dict):
        return [], {}
    ci_block = fishing_res.get("ci_trophy_fish")
    frogs_block = fishing_res.get("lotus_trophy_frogs")
    if not isinstance(ci_block, dict) and not isinstance(frogs_block, dict):
        return [], {}

    ci_by_id = ci_block.get("by_id") if isinstance(ci_block, dict) and isinstance(ci_block.get("by_id"), dict) else {}
    frogs_by_id = frogs_block.get("by_id") if isinstance(frogs_block, dict) and isinstance(frogs_block.get("by_id"), dict) else {}

    ci_earned_xp = 0
    ci_max_xp = max(len(ci_by_id), 18) * sum(TROPHY_FISH_TIER_XP.values())
    frogs_earned_xp = 0
    frogs_max_xp = max(len(frogs_by_id), 12) * sum(TROPHY_FROG_TIER_XP.values())
    candidates: list[tuple[tuple, dict]] = []

    for fid, info in ci_by_id.items():
        if not isinstance(info, dict):
            continue
        earned, rem_xp, nxt, nxt_xp = _trophy_species_progress(
            info.get("highest_tier"), TROPHY_FISH_TIER_XP
        )
        ci_earned_xp += earned
        if nxt is None:
            continue
        nxt_rank = TROPHY_TIERS_ORDER.index(nxt)
        name = str(info.get("name") or fid)
        rate = _safe_nonneg_int(info.get("rate"), 0)
        caught = _safe_nonneg_int(info.get("total_caught"), 0)
        entry = {
            "domain": "crimson_isle",
            "id": str(fid),
            "name": name,
            "current_tier": info.get("highest_tier"),
            "next_tier": nxt,
            "sb_xp": nxt_xp,
            "remaining_species_sb_xp": rem_xp,
            "note": str(info.get("condition") or ""),
        }
        candidates.append(((nxt_rank, -rate, -caught, "crimson_isle", name.lower(), str(fid)), entry))

    for fid, info in frogs_by_id.items():
        if not isinstance(info, dict):
            continue
        earned, rem_xp, nxt, nxt_xp = _trophy_species_progress(
            info.get("highest_tier"), TROPHY_FROG_TIER_XP
        )
        frogs_earned_xp += earned
        if nxt is None:
            continue
        nxt_rank = TROPHY_TIERS_ORDER.index(nxt)
        name = str(info.get("name") or fid)
        pity_target = 1
        if nxt == "gold":
            pity_target = _safe_nonneg_int(info.get("gold_pity"), 50)
        elif nxt == "diamond":
            pity_target = _safe_nonneg_int(info.get("diamond_pity"), 300)
        local_total = _safe_nonneg_int(info.get("local_total"), 0)
        entry = {
            "domain": "lotus_atoll",
            "id": str(fid),
            "name": name,
            "current_tier": info.get("highest_tier"),
            "next_tier": nxt,
            "sb_xp": nxt_xp,
            "remaining_species_sb_xp": rem_xp,
            "note": str(info.get("condition") or ""),
        }
        candidates.append(((nxt_rank, pity_target, -local_total, "lotus_atoll", name.lower(), str(fid)), entry))

    candidates.sort(key=lambda pair: pair[0])
    ci_rem_xp = max(0, ci_max_xp - ci_earned_xp)
    frogs_rem_xp = max(0, frogs_max_xp - frogs_earned_xp)
    summary = {
        "ci_earned_xp": ci_earned_xp,
        "ci_max_xp": ci_max_xp,
        "ci_remaining_xp": ci_rem_xp,
        "frogs_earned_xp": frogs_earned_xp,
        "frogs_max_xp": frogs_max_xp,
        "frogs_remaining_xp": frogs_rem_xp,
        "total_remaining_xp": ci_rem_xp + frogs_rem_xp,
    }
    return [entry for _, entry in candidates], summary


def _item_budget_cost(item: dict) -> float:
    if item.get("system") in ("minions", "essence"):
        net = _safe_nonneg_float((item.get("meta") or {}).get("net_buy_cost"))
        if net is not None:
            return net
    return float(item["cost"])


def _best_chain_prefix(
    chain: list[dict],
    head: int,
    rem_budget: float,
) -> tuple[float, float, float, str, str, int] | None:
    best: tuple[float, float, float, str, str, int] | None = None
    opp_sum = 0.0
    bud_sum = 0.0
    xp_sum = 0
    first = chain[head]
    for j in range(head, len(chain)):
        step = chain[j]
        bud_sum += _item_budget_cost(step)
        if bud_sum > rem_budget:
            break
        opp_sum += float(step["cost"])
        xp_sum += int(step["effective_sb_xp"])
        if xp_sum <= 0:
            continue
        ratio = opp_sum / xp_sum
        cand = (ratio, opp_sum, bud_sum, first["system"], first["label"], j)
        if best is None or (ratio, opp_sum, j) < (best[0], best[1], best[5]):
            best = cand
    return best


def _best_pet_gate_candidate(
    pet_opps: list[dict],
    rem_budget: float,
) -> tuple[float, float, float, str, str, int | None] | None:
    gate = pet_opps[0]
    gate_bud = _item_budget_cost(gate)
    if gate_bud > rem_budget:
        return None
    gate_opp = float(gate["cost"])
    gate_xp = int(gate["effective_sb_xp"])
    best: tuple[float, float, float, str, str, int | None] = (
        gate_opp / gate_xp,
        gate_opp,
        gate_bud,
        gate["system"],
        gate["label"],
        None,
    )
    for k in range(1, len(pet_opps)):
        p = pet_opps[k]
        bud_sum = gate_bud + _item_budget_cost(p)
        if bud_sum > rem_budget:
            continue
        opp_sum = gate_opp + float(p["cost"])
        xp_sum = gate_xp + int(p["effective_sb_xp"])
        ratio = opp_sum / xp_sum
        cand = (ratio, opp_sum, bud_sum, gate["system"], gate["label"], k)
        if (ratio, opp_sum, k) < (best[0], best[1], -1 if best[5] is None else best[5]):
            best = cand
    return best


def _select_budget_with_prerequisites(
    all_coin: list[dict],
    budget_val: float,
    pet_opps: list[dict],
    score_deficit: int,
) -> tuple[list[dict], float]:
    minion_chains: dict[str, list[dict]] = {}
    essence_chains: dict[tuple[str, str], list[dict]] = {}
    composter_chains: dict[str, list[dict]] = {}
    independents: list[dict] = []
    use_pet_gate = score_deficit > 0 and len(pet_opps) > 1

    for item in all_coin:
        sys_key = item["system"]
        meta = item.get("meta") or {}
        if sys_key == "minions" and meta.get("minion_type"):
            minion_chains.setdefault(str(meta["minion_type"]), []).append(item)
        elif sys_key == "essence" and meta.get("shop_id") and meta.get("perk_id"):
            essence_chains.setdefault((str(meta["shop_id"]), str(meta["perk_id"])), []).append(item)
        elif sys_key == "composter" and meta.get("track"):
            composter_chains.setdefault(str(meta["track"]), []).append(item)
        elif sys_key == "pets" and use_pet_gate:
            continue
        else:
            independents.append(item)

    chains: list[list[dict]] = []
    for m_list in minion_chains.values():
        m_list.sort(key=lambda r: (_safe_nonneg_int((r.get("meta") or {}).get("tier")), r["cost"], r["label"]))
        chains.append(m_list)
    for e_list in essence_chains.values():
        e_list.sort(key=lambda r: (_safe_nonneg_int((r.get("meta") or {}).get("to_level")), r["cost"], r["label"]))
        chains.append(e_list)
    for c_list in composter_chains.values():
        c_list.sort(key=lambda r: (_safe_nonneg_int((r.get("meta") or {}).get("to_level")), r["cost"], r["label"]))
        chains.append(c_list)

    chain_heads = [0] * len(chains)
    heap: list[tuple] = []
    seq = 0

    for item in independents:
        seq += 1
        heapq.heappush(
            heap,
            (item["coins_per_sb_xp"], item["cost"], item["system"], item["label"], seq, "indep", item),
        )

    for c_idx, chain in enumerate(chains):
        best = _best_chain_prefix(chain, 0, budget_val)
        if best is not None:
            ratio, opp_sum, bud_sum, sys_lbl, lbl, end_idx = best
            seq += 1
            heapq.heappush(
                heap,
                (ratio, opp_sum, sys_lbl, lbl, seq, "chain", (c_idx, 0, end_idx, bud_sum)),
            )

    pet_gate_done = not use_pet_gate
    if use_pet_gate:
        best_pg = _best_pet_gate_candidate(pet_opps, budget_val)
        if best_pg is not None:
            ratio, opp_sum, bud_sum, sys_lbl, lbl, pair_k = best_pg
            seq += 1
            heapq.heappush(
                heap,
                (ratio, opp_sum, sys_lbl, lbl, seq, "pet_gate", (pair_k, bud_sum)),
            )

    selected: list[dict] = []
    spent = 0.0
    rem_budget = budget_val

    while heap:
        ratio, opp_sum, sys_lbl, lbl, _seq, kind, payload = heapq.heappop(heap)
        if kind == "indep":
            bud_cost = _item_budget_cost(payload)
            if bud_cost <= rem_budget:
                selected.append(payload)
                spent += bud_cost
                rem_budget = budget_val - spent
        elif kind == "chain":
            c_idx, head, end_idx, bud_sum = payload
            if head != chain_heads[c_idx]:
                continue
            if bud_sum <= rem_budget:
                for step in chains[c_idx][head : end_idx + 1]:
                    selected.append(step)
                spent += bud_sum
                rem_budget = budget_val - spent
                new_head = end_idx + 1
                chain_heads[c_idx] = new_head
                if new_head < len(chains[c_idx]):
                    nxt = _best_chain_prefix(chains[c_idx], new_head, rem_budget)
                    if nxt is not None:
                        n_ratio, n_opp, n_bud, n_sys, n_lbl, n_end = nxt
                        seq += 1
                        heapq.heappush(
                            heap,
                            (n_ratio, n_opp, n_sys, n_lbl, seq, "chain", (c_idx, new_head, n_end, n_bud)),
                        )
            else:
                nxt = _best_chain_prefix(chains[c_idx], head, rem_budget)
                if nxt is not None:
                    n_ratio, n_opp, n_bud, n_sys, n_lbl, n_end = nxt
                    seq += 1
                    heapq.heappush(
                        heap,
                        (n_ratio, n_opp, n_sys, n_lbl, seq, "chain", (c_idx, head, n_end, n_bud)),
                    )
        elif kind == "pet_gate":
            if pet_gate_done:
                continue
            pair_k, bud_sum = payload
            if bud_sum <= rem_budget:
                selected.append(pet_opps[0])
                if pair_k is not None:
                    selected.append(pet_opps[pair_k])
                spent += bud_sum
                rem_budget = budget_val - spent
                pet_gate_done = True
                for idx_p in range(1, len(pet_opps)):
                    if idx_p == pair_k:
                        continue
                    p_item = pet_opps[idx_p]
                    seq += 1
                    heapq.heappush(
                        heap,
                        (p_item["coins_per_sb_xp"], p_item["cost"], p_item["system"], p_item["label"], seq, "indep", p_item),
                    )
            else:
                nxt_pg = _best_pet_gate_candidate(pet_opps, rem_budget)
                if nxt_pg is not None:
                    n_ratio, n_opp, n_bud, n_sys, n_lbl, n_pk = nxt_pg
                    seq += 1
                    heapq.heappush(
                        heap,
                        (n_ratio, n_opp, n_sys, n_lbl, seq, "pet_gate", (n_pk, n_bud)),
                    )

    return selected, spent


def compute_cheapest_sbxp(
    *,
    detail: dict | None,
    missing_mp_res: dict | None = None,
    museum_res: dict | None = None,
    minions_res: dict | None = None,
    attributes_res: dict | None = None,
    pets_res: dict | None = None,
    essence_res: dict | None = None,
    bestiary_res: dict | None = None,
    glacite_res: dict | None = None,
    garden_res: dict | None = None,
    fishing_res: dict | None = None,
    prices: object = None,
    buy_mode: str = "instant",
    island_chests: list[dict] | None = None,
    instance_dir: Path | None = None,
    budget: float | None = None,
    top: int | None = 20,
    ironman: bool = False,
) -> dict:
    """Combine Free/Already-Owned SB XP and Coin-Buyable SB XP across all systems."""
    if top is not None and (isinstance(top, bool) or top < 0):
        raise ValueError("--top must be >= 0 (use 0 to show all rows).")
    if buy_mode not in ("instant", "order"):
        raise ValueError(f"Unsupported buy_mode: {buy_mode!r}")

    budget_val: float | None = None
    if budget is not None:
        if isinstance(budget, bool):
            raise ValueError("--budget must be a non-negative finite number.")
        try:
            b = float(budget)
        except (TypeError, ValueError) as exc:
            raise ValueError("--budget must be a non-negative finite number.") from exc
        if not math.isfinite(b) or b < 0.0:
            raise ValueError("--budget must be a non-negative finite number.")
        budget_val = b

    safe_detail = detail if isinstance(detail, dict) else {}

    if glacite_res is None and isinstance(safe_detail.get("glacite"), dict):
        glacite_res = sb_mining.build_glacite_inspect(
            safe_detail,
            instance_dir=instance_dir,
            prices=None if ironman else prices,
            ironman=ironman,
            buy_mode=buy_mode,
        )
    if garden_res is None and isinstance(safe_detail.get("garden"), dict):
        garden_res = sb_garden.build_garden_inspect(safe_detail, instance_dir=instance_dir)
    if fishing_res is None and (
        isinstance(safe_detail.get("fishing"), dict)
        or isinstance(safe_detail.get("leveling"), dict)
    ):
        fishing_res = sb_fishing.build_fishing_inspect(safe_detail, instance_dir=instance_dir)

    owned_pool = _collect_owned_item_counts(safe_detail, island_chests=island_chests)
    garden_catalog = (
        sb_garden.load_garden_catalog(instance_dir)
        if isinstance(garden_res, dict) and garden_res.get("enabled") is True
        else None
    )

    museum_free, museum_enabled = _extract_free_museum(museum_res)
    fairy_souls_free, current_fairy_souls = _extract_free_fairy_souls(safe_detail)
    bestiary_free, bestiary_summary = _extract_free_bestiary(bestiary_res)
    attributes_free = _extract_free_attributes(attributes_res)
    essence_free = _extract_free_essence(essence_res)
    fossils_free, fossils_progression, fossils_coin, fossils_summary = _extract_fossils_opps(
        glacite_res, owned_pool, prices, buy_mode, ironman
    )
    composter_progression, composter_coin, composter_summary = _extract_composter_opps(
        garden_res, garden_catalog, prices, buy_mode, ironman
    )
    trophy_fishing_list, trophy_fishing_summary = _extract_trophy_fishing_opps(fishing_res)

    free_opportunities = {
        "museum": museum_free,
        "fairy_souls": fairy_souls_free,
        "bestiary": bestiary_free,
        "attributes": attributes_free,
        "essence": essence_free,
        "fossils": fossils_free,
        "fossils_progression": fossils_progression,
        "composter_progression": composter_progression,
        "trophy_fishing": trophy_fishing_list,
    }

    museum_xp = sum(e["sb_xp"] for e in museum_free)
    guaranteed_museum_xp = museum_xp if museum_enabled else 0
    fairy_xp = FAIRY_SOUL_EXCHANGE_XP if fairy_souls_free is not None else 0
    attributes_xp = sum(e["sb_xp"] for e in attributes_free)
    essence_xp = sum(e["sb_xp"] for e in essence_free)
    fossils_xp = sum(e["sb_xp"] for e in fossils_free)
    free_summary = {
        "museum_enabled": museum_enabled,
        "museum_xp": museum_xp,
        "museum_unverified_xp": 0 if museum_enabled else museum_xp,
        "current_fairy_souls": current_fairy_souls,
        "fairy_souls_xp": fairy_xp,
        "attributes_xp": attributes_xp,
        "essence_xp": essence_xp,
        "fossils_xp": fossils_xp,
        "fossils_summary": fossils_summary,
        "composter_summary": composter_summary,
        "trophy_fishing_summary": trophy_fishing_summary,
        "bestiary_count": len(bestiary_free),
        "bestiary_summary": bestiary_summary,
        "total_guaranteed_free_sb_xp": (
            guaranteed_museum_xp + fairy_xp + attributes_xp + essence_xp + fossils_xp
        ),
    }

    pet_opps, cur_pet_score, high_pet_score, pet_deficit, pet_warn, deficit_excluded_pets = (
        _extract_pet_coin_opps(safe_detail, None if ironman else pets_res)
    )
    all_coin: list[dict] = []
    if not ironman:
        all_coin.extend(_extract_accessory_coin_opps(missing_mp_res))
        all_coin.extend(_extract_minion_coin_opps(minions_res))
        all_coin.extend(_extract_attribute_coin_opps(attributes_res))
        all_coin.extend(pet_opps)
        all_coin.extend(_extract_essence_coin_opps(essence_res))
        all_coin.extend(fossils_coin)
        all_coin.extend(composter_coin)

        all_coin.sort(
            key=lambda r: (
                r["coins_per_sb_xp"],
                r["cost"],
                r["system"],
                r["label"],
            )
        )

    if ironman:
        selected = []
        budget_used = None
        budget_remaining = None
        budget_sb_xp_gained = None
    elif budget_val is not None:
        selected, spent = _select_budget_with_prerequisites(
            all_coin, budget_val, pet_opps, pet_deficit
        )
        budget_used = spent
        budget_remaining = budget_val - spent
        budget_sb_xp_gained = sum(item["effective_sb_xp"] for item in selected)
    else:
        selected = all_coin
        budget_used = None
        budget_remaining = None
        budget_sb_xp_gained = None

    by_system: dict[str, dict] = {}
    for item in selected:
        sys_key = item["system"]
        bucket = by_system.setdefault(
            sys_key,
            {"count": 0, "cost": 0.0, "sb_xp": 0, "avg_coins_per_sb_xp": 0.0},
        )
        bucket["count"] += 1
        bucket["cost"] += item["cost"]
        bucket["sb_xp"] += item["effective_sb_xp"]
    for bucket in by_system.values():
        if bucket["sb_xp"] > 0:
            bucket["avg_coins_per_sb_xp"] = bucket["cost"] / bucket["sb_xp"]

    displayed = selected[:top] if (top is not None and top > 0) else selected

    stale_set: set[str] = set()
    if not ironman:
        for res_obj in (missing_mp_res, museum_res, minions_res, attributes_res, pets_res, essence_res):
            if isinstance(res_obj, dict):
                for src in res_obj.get("stale_sources") or []:
                    if src:
                        stale_set.add(str(src))

    caller_buy_mode = buy_mode
    if ironman:
        buy_mode = "ironman"
    else:
        resolved_buy_mode = None
        for res_obj in (missing_mp_res, minions_res, attributes_res, essence_res):
            if isinstance(res_obj, dict) and res_obj.get("buy_mode"):
                resolved_buy_mode = str(res_obj["buy_mode"])
                break
        buy_mode = resolved_buy_mode or caller_buy_mode

    include_locked = bool(
        (isinstance(missing_mp_res, dict) and missing_mp_res.get("include_locked"))
        or (isinstance(attributes_res, dict) and attributes_res.get("include_locked"))
    )
    locked_accessories = (
        list(missing_mp_res.get("locked") or [])
        if (include_locked and isinstance(missing_mp_res, dict))
        else []
    )
    locked_attributes = (
        list(attributes_res.get("locked") or [])
        if (include_locked and isinstance(attributes_res, dict))
        else []
    )
    locked_omitted_count = (
        0
        if include_locked
        else (
            (int(missing_mp_res.get("locked_omitted_count") or 0) if isinstance(missing_mp_res, dict) else 0)
            + (int(attributes_res.get("locked_omitted_count") or 0) if isinstance(attributes_res, dict) else 0)
        )
    )

    return {
        "ironman": ironman,
        "free_opportunities": free_opportunities,
        "free_summary": free_summary,
        "coin_opportunities": displayed,
        "total_coin_opportunities": len(selected),
        "total_available_coin_opportunities": len(all_coin),
        "by_system": by_system,
        "budget": budget_val,
        "budget_used": budget_used,
        "budget_remaining": budget_remaining,
        "budget_sb_xp_gained": budget_sb_xp_gained,
        "top": top,
        "buy_mode": buy_mode,
        "current_pet_score": cur_pet_score,
        "highest_pet_score": high_pet_score,
        "pet_score_deficit": pet_deficit,
        "pet_score_warning": None if ironman else pet_warn,
        "deficit_excluded_pets": [] if ironman else deficit_excluded_pets,
        "include_locked": include_locked,
        "locked_count": len(locked_accessories) + len(locked_attributes),
        "locked_omitted_count": locked_omitted_count,
        "locked_opportunities": {
            "accessories": locked_accessories,
            "attributes": locked_attributes,
        },
        "stale_sources": sorted(stale_set),
    }


def format_cheapest_sbxp(res: dict) -> str:
    """Format cross-system SkyBlock XP opportunities as a 2-section CLI report."""
    is_ironman = bool(res.get("ironman"))
    mode_tag = " [IRONMAN]" if is_ironman else ""
    lines: list[str] = [f"=== Cross-System Cheapest SkyBlock XP Optimizer{mode_tag} ==="]
    meta_parts: list[str] = []
    if is_ironman:
        meta_parts.append("Mode: IRONMAN")
    elif res.get("buy_mode"):
        meta_parts.append(f"Buy mode: {res['buy_mode']}")
    if res.get("budget") is not None:
        meta_parts.append(f"Budget: {sb_prices.fmt_coins(res['budget'])}")
    if meta_parts:
        lines.append(" | ".join(meta_parts))

    if res.get("mode_warning"):
        lines.append(f"[!] {res['mode_warning']}")
    if res.get("stale_sources"):
        lines.append(
            f"[!] Stale price cache fallback used for: {', '.join(res['stale_sources'])}"
        )

    free = res.get("free_opportunities") or {}
    free_sum = res.get("free_summary") or {}

    lines.append("")
    lines.append(
        f"--- Immediate Free / Already-Owned SB XP (+{free_sum.get('total_guaranteed_free_sb_xp', 0)} guaranteed SB XP) ---"
    )

    museum_list = free.get("museum") or []
    museum_xp_val = free_sum.get("museum_xp", 0)
    if not free_sum.get("museum_enabled", True) and museum_list:
        lines.append(
            "  [!] Museum API is OFF — some listed items may already be donated."
        )
        lines.append(
            f"  Museum Donations ({len(museum_list)}, +{museum_xp_val} unverified SB XP — excluded from guaranteed total):"
        )
    else:
        lines.append(
            f"  Museum Donations ({len(museum_list)}, +{museum_xp_val} SB XP):"
        )
    if not museum_list:
        lines.append("    (none)")
    else:
        for entry in museum_list[:10]:
            hv = " [HIGH VALUE]" if entry.get("high_value") else ""
            val_str = sb_prices.fmt_coins(entry.get("value")) if entry.get("value") is not None else "N/A"
            est = " [est]" if entry.get("value_is_estimated") and entry.get("value") is not None else ""
            locs = ", ".join(entry.get("locations") or [])
            kind_tag = "[SET] " if entry.get("kind") == "armor_set" else ""
            lines.append(
                f"    {kind_tag}{entry['name']} (+{entry['sb_xp']} SB XP, {val_str}{est}){hv}"
                + (f" @ {locs}" if locs else "")
            )
        if len(museum_list) > 10:
            lines.append(f"    ... ({len(museum_list) - 10} more museum donations)")

    fairy = free.get("fairy_souls")
    if fairy:
        lines.append(f"  Fairy Souls: {fairy['label']}")
    else:
        cur_fs = free_sum.get("current_fairy_souls", 0)
        lines.append(f"  Fairy Souls: {cur_fs}/{FAIRY_SOULS_MAX} (maxed)")

    best_list = free.get("bestiary") or []
    best_sum = free_sum.get("bestiary_summary") or {}
    ms_note = ""
    if best_sum:
        ms_note = (
            f" | Milestone {best_sum.get('current_milestone', 0)}, "
            f"{best_sum.get('tiers_to_next_milestone', 0)} tiers to next milestone "
            f"(+10 SB XP every 10 milestones)"
        )
    lines.append(f"  Bestiary Quickest Tier-Ups (+1 tier XP each{ms_note}):")
    if not best_list:
        lines.append("    (none)")
    else:
        for fam in best_list:
            isl = fam.get("island_name") or ""
            lines.append(
                f"    {fam['name']} ({isl}) T{fam['current_tier']}/{fam['max_tier']} "
                f"— {fam['kills_to_next_tier']:,} kills to next tier (+1 tier XP)"
            )

    attr_free = free.get("attributes") or []
    lines.append(
        f"  Attribute Shards FREE IN BOX ({len(attr_free)}, +{free_sum.get('attributes_xp', 0)} SB XP):"
    )
    if not attr_free:
        lines.append("    (none)")
    else:
        for st in attr_free[:10]:
            lines.append(
                f"    {st['name']} ({st['rarity']}) Lv {st['from_level']}->{st['to_level']} (+{st['sb_xp']} SB XP)"
            )
        if len(attr_free) > 10:
            lines.append(f"    ... ({len(attr_free) - 10} more free shard steps)")

    ess_free = free.get("essence") or []
    lines.append(
        f"  Essence Perks via Owned Essence ({len(ess_free)}, +{free_sum.get('essence_xp', 0)} SB XP):"
    )
    if not ess_free:
        lines.append("    (none)")
    else:
        for st in ess_free[:10]:
            lines.append(
                f"    {st['shop_name']}: {st['perk_name']} Lv {st['from_level']}->{st['to_level']} "
                f"({st['owned_essence_used']:,} owned essence, +{st['sb_xp']} SB XP)"
            )
        if len(ess_free) > 10:
            lines.append(f"    ... ({len(ess_free) - 10} more free essence perks)")

    fossils_free = free.get("fossils") or []
    f_sum = free_sum.get("fossils_summary") or {}
    if fossils_free or f_sum:
        f_hdr = (
            f"{f_sum.get('donated_count', 0)}/{f_sum.get('total_count', 8)} donated, "
            f"+{f_sum.get('sb_xp_remaining', 0)}/{f_sum.get('sb_xp_total', 80)} SB XP remaining"
            if f_sum
            else ""
        )
        lines.append(
            f"  Glacite Fossils Ready in Storage ({len(fossils_free)}, +{free_sum.get('fossils_xp', 0)} SB XP"
            + (f" | {f_hdr}" if f_hdr else "")
            + "):"
        )
        if not fossils_free:
            lines.append("    (none owned in storage)")
        else:
            for fos in fossils_free:
                lines.append(
                    f"    {fos['name']} ({fos['pet']} pet, +{fos['sb_xp']} SB XP, +{fos['glacite_powder']:,} Glacite Powder)"
                )
        fos_prog = free.get("fossils_progression") or []
        if fos_prog:
            lines.append(
                f"    Missing Fossils to Excavate ({len(fos_prog)}): "
                + ", ".join(f"{fp['name']} (+{fp['sb_xp']} XP)" for fp in fos_prog[:8])
            )

    c_sum = free_sum.get("composter_summary") or {}
    c_prog = free.get("composter_progression") or []
    if c_sum:
        if c_sum.get("enabled"):
            lines.append(
                f"  Composter Upgrades: {c_sum.get('sb_xp_earned', 0)}/{c_sum.get('sb_xp_max', 305)} SB XP "
                f"({c_sum.get('sb_xp_remaining', 0)} SB XP remaining)"
            )
            if is_ironman and c_prog:
                for cp in c_prog:
                    items_txt = ", ".join(f"{k} x{v}" for k, v in (cp.get("items") or {}).items())
                    lines.append(
                        f"    {cp['label']}: +{cp['sb_xp']} SB XP ({cp['brass']:,} Brass"
                        + (f" + {items_txt}" if items_txt else "")
                        + ")"
                    )
        else:
            lines.append("  Composter Upgrades: Garden locked (unlock Garden for up to 305 SB XP)")

    tf_sum = free_sum.get("trophy_fishing_summary") or {}
    tf_list = free.get("trophy_fishing") or []
    if tf_sum or tf_list:
        lines.append(
            f"  Trophy Fishing & Frogs (+{tf_sum.get('total_remaining_xp', 0)} SB XP remaining | "
            f"CI Fish {tf_sum.get('ci_earned_xp', 0)}/{tf_sum.get('ci_max_xp', 1080)}, "
            f"Lotus Frogs {tf_sum.get('frogs_earned_xp', 0)}/{tf_sum.get('frogs_max_xp', 540)}):"
        )
        if not tf_list:
            lines.append("    (all Trophy Fish & Frogs at Diamond)")
        else:
            for tf_row in tf_list[:8]:
                cur_t = str(tf_row.get("current_tier") or "none").upper()
                nxt_t = str(tf_row.get("next_tier") or "").upper()
                dom = "CI" if tf_row.get("domain") == "crimson_isle" else "Frog"
                lines.append(
                    f"    [{dom}] {tf_row['name']}: {cur_t} -> {nxt_t} (+{tf_row['sb_xp']} SB XP)"
                )
            if len(tf_list) > 8:
                lines.append(f"    ... ({len(tf_list) - 8} more Trophy tiers remaining)")

    lines.append("")
    if is_ironman:
        lines.append("--- Coin-Buyable SB XP [IRONMAN: Suppressed] ---")
        lines.append(
            "  [IRONMAN] AH/BZ coin rankings suppressed — showing Free / Already-Owned SB XP only."
        )
    else:
        lines.append("--- Coin-Buyable SB XP ---")
        if res.get("pet_score_warning"):
            lines.append(f"  [!] {res['pet_score_warning']}")
            excl = res.get("deficit_excluded_pets") or []
            if excl:
                lines.append(
                    f"  [!] {len(excl)} pet upgrade(s) yield 0 new SB XP under this deficit and were excluded."
                )

        if res.get("budget") is not None:
            lines.append(
                f"  Budget Plan: {res.get('total_coin_opportunities', 0)} upgrades | "
                f"Used: {sb_prices.fmt_coins(res.get('budget_used'))} | "
                f"Remaining: {sb_prices.fmt_coins(res.get('budget_remaining'))} | "
                f"Gained: +{res.get('budget_sb_xp_gained', 0)} SB XP"
            )

        by_system = res.get("by_system") or {}
        if by_system:
            lines.append("  Summary by System:")
            for sys_key in ("accessories", "minions", "attributes", "pets", "essence", "fossils", "composter"):
                if sys_key not in by_system:
                    continue
                b = by_system[sys_key]
                lines.append(
                    f"    {SYSTEM_LABELS.get(sys_key, sys_key):<12} {b['count']:>4} items | "
                    f"Cost: {sb_prices.fmt_coins(b['cost']):>10} | "
                    f"+{b['sb_xp']:>4} SB XP | "
                    f"Avg: {sb_prices.fmt_coins(b['avg_coins_per_sb_xp']):>10}/XP"
                )

        opps = res.get("coin_opportunities") or []
        lines.append("")
        if not opps:
            lines.append("  (no coin-buyable SB XP opportunities matching criteria)")
        else:
            lines.append(
                f"  {'#':>3} {'System':<11} {'Opportunity':<34} {'Cost':>10} {'+XP':>5} {'Coins/XP':>10}  Notes"
            )
            for idx, item in enumerate(opps, start=1):
                sys_lbl = SYSTEM_LABELS.get(item["system"], item["system"])
                lbl = str(item["label"])
                if len(lbl) > 34:
                    lbl = lbl[:31] + "..."
                notes_str = " ".join(item.get("notes") or [])
                lines.append(
                    f"  {idx:>3} {sys_lbl:<11} {lbl:<34} "
                    f"{sb_prices.fmt_coins(item['cost']):>10} "
                    f"{('+' + str(item['effective_sb_xp'])):>5} "
                    f"{sb_prices.fmt_coins(item['coins_per_sb_xp']):>10}  {notes_str}"
                )

        shown = len(opps)
        total_opps = int(res.get("total_coin_opportunities") or 0)
        if shown < total_opps:
            lines.append(
                f"  (showing {shown} of {total_opps} opportunities; pass --top 0 for all)"
            )

    if res.get("include_locked"):
        locked_opps = res.get("locked_opportunities") or {}
        l_acc = locked_opps.get("accessories") or []
        l_attr = locked_opps.get("attributes") or []
        lines.append("")
        lines.append(
            f"--- Requirement-Locked Upgrades (--include-locked: {len(l_acc) + len(l_attr)}) ---"
        )
        if not l_acc and not l_attr:
            lines.append("  (none)")
        for acc in l_acc[:5]:
            raw_reasons = acc.get("reasons")
            if isinstance(raw_reasons, list) and raw_reasons:
                reason_text = ", ".join(str(r) for r in raw_reasons if r)
            else:
                reason_text = str(acc.get("reason") or "")
            lines.append(
                f"  [LOCKED Acc] {acc.get('name') or acc.get('id')} (+{acc.get('delta_mp', 0)} MP)"
                + (f" — {reason_text}" if reason_text else "")
            )
        if len(l_acc) > 5:
            lines.append(f"  ... ({len(l_acc) - 5} more locked accessories)")
        for attr in l_attr[:5]:
            lines.append(
                f"  [LOCKED Attr] {attr.get('name') or attr.get('shard_id')} "
                f"(Hunting {attr.get('hunting_req', 0)}, +{attr.get('xp', 1)} SB XP)"
            )
        if len(l_attr) > 5:
            lines.append(f"  ... ({len(l_attr) - 5} more locked attributes)")
    elif res.get("locked_omitted_count", 0) > 0:
        lines.append(
            f"  ({res['locked_omitted_count']} requirement-locked accessories/attributes omitted; pass --include-locked to inspect)"
        )
    return "\n".join(lines)
