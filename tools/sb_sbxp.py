#!/usr/bin/env python3
"""Cross-system SkyBlock XP optimizer combining free and coin-buyable upgrades."""

import math
from pathlib import Path
import sys

if sys.stdout is not None and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from sb_constants import MINION_TIER_SB_XP  # noqa: E402
import sb_prices  # noqa: E402

FAIRY_SOULS_MAX: int = 295
FAIRY_SOUL_EXCHANGE_SIZE: int = 5
FAIRY_SOUL_EXCHANGE_XP: int = 10

SYSTEM_LABELS: dict[str, str] = {
    "accessories": "Accessories",
    "minions": "Minions",
    "attributes": "Attributes",
    "pets": "Pets",
    "essence": "Essence",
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

        price = cand["price"]
        out.append(
            {
                "system": "pets",
                "id": f"{cand['pet_id']}:{cand['rarity']}",
                "label": f"{cand['display_name']} ({cand['rarity']})",
                "cost": price,
                "sb_xp": eff_sb_xp,
                "effective_sb_xp": eff_sb_xp,
                "raw_sb_xp": raw_sb_xp,
                "coins_per_sb_xp": price / eff_sb_xp,
                "notes": notes,
                "meta": {
                    "pet_id": cand["pet_id"],
                    "family": fam,
                    "rarity": cand["rarity"],
                    "delta_score": delta_score,
                    "effective_score": eff_score,
                    "absorbed_score": absorbed,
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
    budget: float | None = None,
    top: int | None = 20,
) -> dict:
    """Combine Free/Already-Owned SB XP and Coin-Buyable SB XP across all systems."""
    if top is not None and (isinstance(top, bool) or top < 0):
        raise ValueError("--top must be >= 0 (use 0 to show all rows).")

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

    museum_free, museum_enabled = _extract_free_museum(museum_res)
    fairy_souls_free, current_fairy_souls = _extract_free_fairy_souls(safe_detail)
    bestiary_free, bestiary_summary = _extract_free_bestiary(bestiary_res)
    attributes_free = _extract_free_attributes(attributes_res)
    essence_free = _extract_free_essence(essence_res)

    free_opportunities = {
        "museum": museum_free,
        "fairy_souls": fairy_souls_free,
        "bestiary": bestiary_free,
        "attributes": attributes_free,
        "essence": essence_free,
    }

    museum_xp = sum(e["sb_xp"] for e in museum_free)
    fairy_xp = FAIRY_SOUL_EXCHANGE_XP if fairy_souls_free is not None else 0
    attributes_xp = sum(e["sb_xp"] for e in attributes_free)
    essence_xp = sum(e["sb_xp"] for e in essence_free)
    free_summary = {
        "museum_enabled": museum_enabled,
        "museum_xp": museum_xp,
        "current_fairy_souls": current_fairy_souls,
        "fairy_souls_xp": fairy_xp,
        "attributes_xp": attributes_xp,
        "essence_xp": essence_xp,
        "bestiary_count": len(bestiary_free),
        "bestiary_summary": bestiary_summary,
        "total_guaranteed_free_sb_xp": museum_xp + fairy_xp + attributes_xp + essence_xp,
    }

    pet_opps, cur_pet_score, high_pet_score, pet_deficit, pet_warn, deficit_excluded_pets = (
        _extract_pet_coin_opps(safe_detail, pets_res)
    )
    all_coin: list[dict] = []
    all_coin.extend(_extract_accessory_coin_opps(missing_mp_res))
    all_coin.extend(_extract_minion_coin_opps(minions_res))
    all_coin.extend(_extract_attribute_coin_opps(attributes_res))
    all_coin.extend(pet_opps)
    all_coin.extend(_extract_essence_coin_opps(essence_res))

    all_coin.sort(
        key=lambda r: (
            r["coins_per_sb_xp"],
            r["cost"],
            r["system"],
            r["label"],
        )
    )

    if budget_val is not None:
        selected: list[dict] = []
        spent = 0.0
        for item in all_coin:
            if spent + item["cost"] <= budget_val:
                selected.append(item)
                spent += item["cost"]
        budget_used: float | None = spent
        budget_remaining: float | None = budget_val - spent
        budget_sb_xp_gained: int | None = sum(item["effective_sb_xp"] for item in selected)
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
    for res_obj in (missing_mp_res, museum_res, minions_res, attributes_res, pets_res, essence_res):
        if isinstance(res_obj, dict):
            for src in res_obj.get("stale_sources") or []:
                if src:
                    stale_set.add(str(src))

    buy_mode = None
    for res_obj in (missing_mp_res, minions_res, attributes_res, essence_res):
        if isinstance(res_obj, dict) and res_obj.get("buy_mode"):
            buy_mode = str(res_obj["buy_mode"])
            break

    return {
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
        "pet_score_warning": pet_warn,
        "deficit_excluded_pets": deficit_excluded_pets,
        "stale_sources": sorted(stale_set),
    }


def format_cheapest_sbxp(res: dict) -> str:
    """Format cross-system SkyBlock XP opportunities as a 2-section CLI report."""
    lines: list[str] = ["=== Cross-System Cheapest SkyBlock XP Optimizer ==="]
    meta_parts: list[str] = []
    if res.get("buy_mode"):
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
    if not free_sum.get("museum_enabled", True) and museum_list:
        lines.append(
            "  [!] Museum API is OFF — some listed items may already be donated."
        )
    lines.append(
        f"  Museum Donations ({len(museum_list)}, +{free_sum.get('museum_xp', 0)} SB XP):"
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

    lines.append("")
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
        for sys_key in ("accessories", "minions", "attributes", "pets", "essence"):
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
    return "\n".join(lines)
