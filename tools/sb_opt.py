#!/usr/bin/env python3
"""SkyBlock Phase 2 optimizers: missing-mp, donatable-museum, cheapest-minions, forge-profit, rift-checklist, cheapest-attributes, and shard-plan."""

import argparse
from collections import deque
import heapq
import json
from pathlib import Path
import re
import sys
import unicodedata

if sys.stdout is not None and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import mc_local  # noqa: E402
import sb_bestiary  # noqa: E402
import sb_bits  # noqa: E402
import sb_combat  # noqa: E402
import sb_essence  # noqa: E402
import sb_fishing  # noqa: E402
import sb_foraging  # noqa: E402
import sb_garden  # noqa: E402
import sb_garden_render  # noqa: E402
import sb_greenhouse  # noqa: E402
import sb_greenhouse_render  # noqa: E402
from sb_constants import (  # noqa: E402
    HUNTING_REQ_BY_RARITY,
    IGNORED_ADMIN_ACCESSORIES,
    LEGACY_GENERATOR_TYPES,
    MINION_TIER_SB_XP,
    MINION_UNLOCK_INFO,
    MP_BY_RARITY,
)
import sb_ledger  # noqa: E402
import sb_ironman  # noqa: E402
import sb_lookup  # noqa: E402
import sb_mining  # noqa: E402
import sb_pets  # noqa: E402
import sb_prices  # noqa: E402
from sb_prices import attribute_level_from_syphoned  # noqa: E402
import sb_rift_state  # noqa: E402
import sb_sbxp  # noqa: E402
import sb_shards  # noqa: E402
import sb_sync  # noqa: E402
import sb_volume  # noqa: E402

DB_PATH = sb_ledger.DEFAULT_DB_PATH

RARITY_UPGRADE: dict[str, str] = {
    "COMMON": "UNCOMMON",
    "UNCOMMON": "RARE",
    "RARE": "EPIC",
    "EPIC": "LEGENDARY",
    "LEGENDARY": "MYTHIC",
    "SPECIAL": "VERY_SPECIAL",
}

_COIN_SUFFIX_RE = re.compile(r"^\s*([0-9]+(?:\.[0-9]+)?)\s*([kmbKMB]?)\s*$")


def _parse_coins(raw: str) -> float:
    cleaned = str(raw).replace(",", "").replace("_", "")
    match = _COIN_SUFFIX_RE.match(cleaned)
    if not match:
        raise argparse.ArgumentTypeError(f"Invalid coin amount: {raw!r}")
    val = float(match.group(1))
    mult = {"": 1.0, "k": 1_000.0, "m": 1_000_000.0, "b": 1_000_000_000.0}[
        match.group(2).lower()
    ]
    return val * mult


def accessory_mp(
    item_id: str, rarity: str, recomb: int = 0, *, abiphone_contacts: int = 0
) -> int:
    """Return official Accessory Power (MP) for an accessory given rarity, recomb, Hegemony, and Abicase."""
    tier = (rarity or "COMMON").upper()
    if recomb >= 1:
        tier = RARITY_UPGRADE.get(tier, tier)
    mp = MP_BY_RARITY.get(tier, 0)
    if item_id == "HEGEMONY_ARTIFACT":
        mp *= 2
    elif item_id == "ABICASE":
        mp += min(max(0, int(abiphone_contacts or 0)), 85) // 2
    return mp


def _format_chest_loc(pos: object) -> str:
    if isinstance(pos, (list, tuple)) and len(pos) == 3:
        return f"chest[{pos[0]}, {pos[1]}, {pos[2]}]"
    return "island_chest"


def _iter_gear_items(
    detail: dict,
    containers: tuple[str, ...],
    *,
    include_backpacks: bool = True,
    island_chests: list[dict] | None = None,
):
    gear = detail.get("gear") or {}
    for key in containers:
        for item in gear.get(key) or []:
            if isinstance(item, dict) and item.get("id"):
                yield item, key
    if include_backpacks:
        backpacks = gear.get("backpacks") or {}
        if isinstance(backpacks, dict):
            for bp_slot, bp_items in sorted(
                backpacks.items(),
                key=lambda kv: (0, int(kv[0])) if str(kv[0]).isdigit() else (1, str(kv[0])),
            ):
                for item in bp_items or []:
                    if isinstance(item, dict) and item.get("id"):
                        yield item, f"backpack:{bp_slot}"
    if island_chests:
        for item in island_chests:
            if isinstance(item, dict) and item.get("id"):
                yield item, _format_chest_loc(item.get("pos"))


def _linear_upgrade_chain(ids: tuple[str, ...] | list[str]) -> dict[str, list[str]]:
    return {ids[i]: list(ids[i + 1 :]) for i in range(len(ids) - 1)}


def _build_builtin_accessory_upgrades() -> dict[str, list[str]]:
    """Curated fallback upgrade chains for NPC, quest, and unlinked accessory families."""
    chains: tuple[tuple[str, ...], ...] = (
        ("PESTHUNTER_BADGE", "PESTHUNTER_RING", "PESTHUNTER_ARTIFACT", "PESTHUNTER_RELIC"),
        ("TALISMAN_OF_SPACE", "RING_OF_SPACE", "ARTIFACT_OF_SPACE"),
        ("BINGO_TALISMAN", "BINGO_RING", "BINGO_ARTIFACT", "BINGO_RELIC", "BINGO_HEIRLOOM"),
        tuple(f"MASTER_SKULL_TIER_{i}" for i in range(1, 11)),
        tuple(f"CAMPFIRE_TALISMAN_{i}" for i in range(1, 30)),
        tuple(f"SOUL_CAMPFIRE_TALISMAN_{i}" for i in range(1, 30)),
        tuple(f"WEDDING_RING_{i}" for i in range(0, 10)),
        ("RING_OF_BROKEN_LOVE", "RING_OF_ETERNAL_LOVE"),
        ("CROPIE_TALISMAN", "SQUASH_RING", "FERMENTO_ARTIFACT", "HELIANTHUS_RELIC"),
        ("ODGERS_BRONZE_TOOTH", "ODGERS_SILVER_TOOTH", "ODGERS_GOLD_TOOTH", "ODGERS_DIAMOND_TOOTH"),
        (
            "RAGGEDY_SHARK_TOOTH_NECKLACE",
            "DULL_SHARK_TOOTH_NECKLACE",
            "HONED_SHARK_TOOTH_NECKLACE",
            "SHARP_SHARK_TOOTH_NECKLACE",
            "RAZOR_SHARP_SHARK_TOOTH_NECKLACE",
        ),
        ("CANDY_TALISMAN", "CANDY_RING", "CANDY_ARTIFACT", "CANDY_RELIC"),
        (
            "BEASTMASTER_CREST_COMMON",
            "BEASTMASTER_CREST_UNCOMMON",
            "BEASTMASTER_CREST_RARE",
            "BEASTMASTER_CREST_EPIC",
            "BEASTMASTER_CREST_LEGENDARY",
        ),
        ("BURNING_KUUDRA_CORE", "FIERY_KUUDRA_CORE", "INFERNAL_KUUDRA_CORE"),
        ("KUUDRAS_KIDNEY", "KUUDRAS_LUNG", "KUUDRAS_HEART"),
        ("KUUDRA_FOLLOWER_ARTIFACT", "KUUDRA_FOLLOWER_RELIC"),
        tuple(f"CRUX_TALISMAN_{i}" for i in range(1, 8)),
        (
            "FISH_AFFINITY_TALISMAN",
            "FISH_AFFINITY_RING",
            "FISH_AFFINITY_ARTIFACT",
            "FISH_AFFINITY_RELIC",
            "FISH_AFFINITY_HEIRLOOM",
        ),
        ("WOLF_TALISMAN", "WOLF_RING", "WOLF_ARTIFACT"),
        ("BLOOD_DONOR_TALISMAN", "BLOOD_DONOR_RING", "BLOOD_DONOR_ARTIFACT"),
        ("IQ_POINT", "TWO_IQ_POINT"),
    )
    out: dict[str, list[str]] = {}
    for chain in chains:
        out.update(_linear_upgrade_chain(chain))
    return out


BUILTIN_ACCESSORY_UPGRADES: dict[str, list[str]] = _build_builtin_accessory_upgrades()

_ACC_TIER_SUFFIX_RE = re.compile(r"^([A-Z0-9_]+)_(TALISMAN|RING|ARTIFACT|RELIC|HEIRLOOM)$")
_ACC_TIER_PREFIX_RE = re.compile(r"^(TALISMAN|RING|ARTIFACT|RELIC|HEIRLOOM)_OF_([A-Z0-9_]+)$")
_ACC_TIER_LADDER: dict[str, int] = {
    "TALISMAN": 0,
    "RING": 1,
    "ARTIFACT": 2,
    "RELIC": 3,
    "HEIRLOOM": 4,
}


def _build_accessory_family_graph(
    accessories: dict[str, dict],
    talisman_upgrades: dict,
    crafting_map: dict[str, dict] | None = None,
) -> tuple[dict[str, str], dict[str, set[str]]]:
    """Return (union_find_parent_map, lower_than_map) across upgrade chains."""
    parent: dict[str, str] = {}

    def find(x: str) -> str:
        root = parent.setdefault(x, x)
        while root != parent[root]:
            parent[root] = parent[parent[root]]
            root = parent[root]
        while x != root:
            nxt = parent[x]
            parent[x] = root
            x = nxt
        return root

    def union(a: str, b: str) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            if ra < rb:
                parent[rb] = ra
            else:
                parent[ra] = rb

    for acc_id in accessories:
        find(acc_id)

    upgrades_to: dict[str, set[str]] = {}

    def _add_upgrade_map(mapping: dict | None) -> None:
        for low_id, highs in (mapping or {}).items():
            low_str = str(low_id)
            find(low_str)
            if not isinstance(highs, (list, tuple, set)):
                continue
            for high_id in highs:
                high_str = str(high_id)
                upgrades_to.setdefault(low_str, set()).add(high_str)
                union(low_str, high_str)

    _add_upgrade_map(BUILTIN_ACCESSORY_UPGRADES)
    _add_upgrade_map(talisman_upgrades)

    # Infer newer upgrade chains directly from crafting recipes (e.g. Fish Affinity Ring -> Artifact -> Relic)
    if isinstance(crafting_map, dict):
        for high_id, rec in crafting_map.items():
            if high_id not in accessories or not isinstance(rec, dict):
                continue
            for ing_id, _qty in rec.get("inputs") or []:
                if ing_id in accessories and ing_id != high_id:
                    upgrades_to.setdefault(ing_id, set()).add(high_id)
                    union(ing_id, high_id)

    # Conservative safe-prefix/suffix tier heuristic only for accessories not already linked
    explicit_linked: set[str] = set(upgrades_to.keys())
    for highs in upgrades_to.values():
        explicit_linked.update(highs)

    stem_groups: dict[tuple[str, str], list[tuple[int, str]]] = {}
    for acc_id in sorted(accessories):
        if acc_id in explicit_linked:
            continue
        m_suf = _ACC_TIER_SUFFIX_RE.match(acc_id)
        if m_suf:
            stem_groups.setdefault(("suf", m_suf.group(1)), []).append(
                (_ACC_TIER_LADDER[m_suf.group(2)], acc_id)
            )
            continue
        m_pre = _ACC_TIER_PREFIX_RE.match(acc_id)
        if m_pre:
            stem_groups.setdefault(("pre", m_pre.group(2)), []).append(
                (_ACC_TIER_LADDER[m_pre.group(1)], acc_id)
            )

    for entries in stem_groups.values():
        if len(entries) < 2:
            continue
        entries.sort()
        for idx in range(len(entries) - 1):
            rank_low, low_id = entries[idx]
            rank_high, high_id = entries[idx + 1]
            if rank_low < rank_high:
                upgrades_to.setdefault(low_id, set()).add(high_id)
                union(low_id, high_id)

    # Transitive closure: lower_than[high] = all strict predecessors of high
    lower_than: dict[str, set[str]] = {}
    for start in list(upgrades_to):
        seen: set[str] = set()
        queue = deque(upgrades_to.get(start, ()))
        while queue:
            cur = queue.popleft()
            if cur in seen or cur == start:
                continue
            seen.add(cur)
            lower_than.setdefault(cur, set()).add(start)
            queue.extend(upgrades_to.get(cur, ()))

    family_of = {node: find(node) for node in parent}
    return family_of, lower_than


_ROMAN_PAIRS = (
    (100, "C"),
    (90, "XC"),
    (50, "L"),
    (40, "XL"),
    (10, "X"),
    (9, "IX"),
    (5, "V"),
    (4, "IV"),
    (1, "I"),
)

_COLL_NAME_ALIASES: dict[str, str] = {
    "clay": "clay ball",
    "redstone": "redstone dust",
    "lapis": "lapis lazuli",
    "ink sac": "ink sack",
    "cocoa bean": "cocoa beans",
    "oak wood": "oak log",
    "spruce wood": "spruce log",
    "birch wood": "birch log",
    "dark oak wood": "dark oak log",
    "acacia wood": "acacia log",
    "jungle wood": "jungle log",
    "raw fish": "raw cod",
    "nether quartz": "nether quartz",
    "quartz": "nether quartz",
    "glowstone": "glowstone dust",
    "sugar cane": "sugar cane",
    "mutton": "raw mutton",
    "porkchop": "raw porkchop",
    "chicken": "raw chicken",
    "rabbit": "raw rabbit",
    "beef": "raw beef",
}


def _int_to_roman(num: int) -> str:
    n = int(num)
    if n <= 0:
        return str(n)
    out: list[str] = []
    for val, sym in _ROMAN_PAIRS:
        while n >= val:
            out.append(sym)
            n -= val
    return "".join(out)


def _norm_coll_name(name: str) -> str:
    cleaned = re.sub(r"\s+", " ", str(name or "").strip().lower())
    return _COLL_NAME_ALIASES.get(cleaned, cleaned)


def _extract_collection_state(detail: dict) -> tuple[bool, dict[str, int]]:
    meta = detail.get("meta") if isinstance(detail, dict) else {}
    vis = meta.get("api_visibility") if isinstance(meta, dict) else {}
    collections_enabled = not (isinstance(vis, dict) and vis.get("collections") is False)
    tiers: dict[str, int] = {}
    raw_colls = detail.get("collections") if isinstance(detail, dict) else {}
    if isinstance(raw_colls, dict):
        for cid, entry in raw_colls.items():
            if not isinstance(entry, dict):
                continue
            tier = int(entry.get("tier") or 0)
            cname = _norm_coll_name(entry.get("name") or cid)
            if cname and tier > tiers.get(cname, -1):
                tiers[cname] = tier
            cid_norm = _norm_coll_name(str(cid).replace("_", " "))
            if cid_norm and tier > tiers.get(cid_norm, -1):
                tiers[cid_norm] = tier
    return collections_enabled, tiers


def _player_slayer_level(detail: dict, slayer_type: str) -> int:
    combat = detail.get("combat") if isinstance(detail, dict) else {}
    slayers = combat.get("slayers") if isinstance(combat, dict) else {}
    entry = slayers.get(str(slayer_type or "").lower()) if isinstance(slayers, dict) else None
    if isinstance(entry, dict):
        return int(entry.get("level") or 0)
    if isinstance(entry, (int, float)):
        return int(entry)
    return 0


def _check_item_requirements(item: dict, detail: dict) -> tuple[bool, list[str]]:
    """Verify Hypixel Items API usage requirements against profile detail."""
    reqs = item.get("requirements") or []
    if not reqs:
        return (True, [])

    combat = detail.get("combat") if isinstance(detail, dict) else {}
    hotm = detail.get("hotm") if isinstance(detail, dict) else {}
    leveling = detail.get("leveling") if isinstance(detail, dict) else {}
    skills = leveling.get("skills") if isinstance(leveling, dict) else {}

    unmet: list[str] = []
    for req in reqs:
        if not isinstance(req, dict):
            continue
        rtype = str(req.get("type") or "").upper()
        if not rtype:
            continue
        if rtype == "SLAYER":
            stype = str(req.get("slayer_boss_type") or "").lower()
            need = int(req.get("level") or 0)
            have = _player_slayer_level(detail, stype)
            if have < need:
                unmet.append(f"{stype.title()} Slayer {need}")
        elif rtype == "HEART_OF_THE_MOUNTAIN":
            need = int(req.get("tier") or 0)
            have = int(hotm.get("tier") or 0) if isinstance(hotm, dict) else 0
            if have < need:
                unmet.append(f"HOTM {need}")
        elif rtype == "SKILL":
            sname = str(req.get("skill") or "").lower()
            need = int(req.get("level") or 0)
            s_entry = skills.get(sname) if isinstance(skills, dict) else None
            have = int(s_entry.get("level") or 0) if isinstance(s_entry, dict) else 0
            if have < need:
                unmet.append(f"{sname.title()} {need}")
        elif rtype == "DUNGEON_SKILL":
            need = int(req.get("level") or 0)
            have = int(combat.get("catacombs_level") or 0) if isinstance(combat, dict) else 0
            if have < need:
                unmet.append(f"Catacombs {need}")
        elif rtype == "DUNGEON_TIER":
            tier = int(req.get("tier") or 0)
            comps = combat.get("floor_completions") if isinstance(combat, dict) else {}
            cleared = float(comps.get(str(tier), 0) or 0) > 0 if isinstance(comps, dict) else False
            if not cleared:
                unmet.append(f"Catacombs F{tier} Completion")
        elif rtype == "MELODY_HAIR":
            unmet.append("Melody's Harp")
        elif rtype == "TROPHY_FISHING":
            reward = str(req.get("reward") or "Trophy Fishing")
            unmet.append(f"Trophy Fishing ({reward})")
        else:
            unmet.append(rtype)

    return (len(unmet) == 0, unmet)


def _check_craft_requirement(
    craft_req: dict | None,
    detail: dict,
    collections_enabled: bool,
    coll_tiers: dict[str, int],
) -> tuple[bool, str | None]:
    if not craft_req:
        return (True, None)
    rtype = str(craft_req.get("type") or "")
    if rtype == "collection":
        if not collections_enabled:
            return (False, "Collections API is OFF")
        name = str(craft_req.get("name") or "")
        need = int(craft_req.get("tier") or 0)
        have = coll_tiers.get(_norm_coll_name(name), 0)
        if have < need:
            return (False, f"Requires {name} {_int_to_roman(need)} (have {have})")
        return (True, None)
    if rtype == "slayer":
        stype = str(craft_req.get("slayer") or "").lower()
        need = int(craft_req.get("level") or 0)
        have = _player_slayer_level(detail, stype)
        if have < need:
            return (False, f"Requires {stype.title()} Slayer {need} (have {have})")
        return (True, None)
    raw = str(craft_req.get("raw") or "Unverified craft requirement")
    return (False, raw)


def _solve_unit_craft_cost(
    item_id: str,
    crafting_map: dict[str, dict],
    prices: sb_prices.MarketPrices,
    buy_mode: str,
    detail: dict,
    collections_enabled: bool,
    coll_tiers: dict[str, int],
    memo: dict[str, tuple[float | None, str | None]],
    visiting: set[str],
) -> tuple[float | None, str | None]:
    """Compute from-scratch unlocked craft cost for 1 unit (no owned-item deductions)."""
    if item_id in memo:
        return memo[item_id]
    if item_id in visiting:
        return (None, "cyclic recipe")

    rec = crafting_map.get(item_id)
    if not isinstance(rec, dict):
        return (None, "no craft recipe")

    ok_req, req_err = _check_craft_requirement(
        rec.get("craft_req"), detail, collections_enabled, coll_tiers
    )
    if not ok_req:
        res = (None, req_err)
        memo[item_id] = res
        return res

    inputs = rec.get("inputs") or []
    if not inputs:
        res = (None, "empty recipe")
        memo[item_id] = res
        return res

    visiting.add(item_id)
    total = 0.0
    hit_cycle = False
    try:
        for ing_id, qty in inputs:
            market_cost, _src = prices.buy_price(ing_id, mode=buy_mode)
            sub_craft_cost: float | None = None
            if ing_id in crafting_map:
                if ing_id in visiting:
                    hit_cycle = True
                else:
                    sub_cost, _sub_err = _solve_unit_craft_cost(
                        ing_id,
                        crafting_map,
                        prices,
                        buy_mode,
                        detail,
                        collections_enabled,
                        coll_tiers,
                        memo,
                        visiting,
                    )
                    sub_craft_cost = sub_cost

            options = [c for c in (market_cost, sub_craft_cost) if c is not None]
            if not options:
                res = (None, f"unpriced ingredient {ing_id}")
                if not hit_cycle:
                    memo[item_id] = res
                return res
            total += min(options) * int(qty)
    finally:
        visiting.discard(item_id)

    res = (total, None)
    if not hit_cycle:
        memo[item_id] = res
    return res


def _solve_marginal_craft_cost(
    item_id: str,
    crafting_map: dict[str, dict],
    prices: sb_prices.MarketPrices,
    buy_mode: str,
    detail: dict,
    collections_enabled: bool,
    coll_tiers: dict[str, int],
    avail_owned: dict[str, int],
    unit_memo: dict[str, tuple[float | None, str | None]],
    visiting: set[str],
) -> tuple[float | None, str | None]:
    """Compute marginal unlocked craft cost for 1 unit, consuming each owned predecessor at most once."""
    if item_id in visiting:
        return (None, "cyclic recipe")

    rec = crafting_map.get(item_id)
    if not isinstance(rec, dict):
        return (None, "no craft recipe")

    ok_req, req_err = _check_craft_requirement(
        rec.get("craft_req"), detail, collections_enabled, coll_tiers
    )
    if not ok_req:
        return (None, req_err)

    inputs = rec.get("inputs") or []
    if not inputs:
        return (None, "empty recipe")

    visiting.add(item_id)
    total = 0.0
    try:
        for ing_id, qty in inputs:
            need = int(qty)
            have = avail_owned.get(ing_id, 0)
            if have > 0:
                used = min(have, need)
                avail_owned[ing_id] = have - used
                need -= used
            if need <= 0:
                continue

            market_cost, _src = prices.buy_price(ing_id, mode=buy_mode)
            unit_craft_cost: float | None = None
            if ing_id in crafting_map and ing_id not in visiting:
                unit_craft_cost, _ = _solve_unit_craft_cost(
                    ing_id,
                    crafting_map,
                    prices,
                    buy_mode,
                    detail,
                    collections_enabled,
                    coll_tiers,
                    unit_memo,
                    set(visiting),
                )
            full_opts = [c for c in (market_cost, unit_craft_cost) if c is not None]
            full_unit = min(full_opts) if full_opts else None

            # While we still hold owned sub-predecessors, try crafting 1 copy marginally
            while (
                need > 0
                and ing_id in crafting_map
                and ing_id not in visiting
                and any(v > 0 for v in avail_owned.values())
            ):
                trial_owned = dict(avail_owned)
                marg_cost, _ = _solve_marginal_craft_cost(
                    ing_id,
                    crafting_map,
                    prices,
                    buy_mode,
                    detail,
                    collections_enabled,
                    coll_tiers,
                    trial_owned,
                    unit_memo,
                    visiting,
                )
                if marg_cost is not None and (full_unit is None or marg_cost < full_unit):
                    avail_owned.clear()
                    avail_owned.update(trial_owned)
                    total += marg_cost
                    need -= 1
                else:
                    break

            if need > 0:
                if full_unit is None:
                    return (None, f"unpriced ingredient {ing_id}")
                total += full_unit * need
    finally:
        visiting.discard(item_id)

    return (total, None)


def _extract_museum_stored_accessories(
    detail: dict,
    accessories: dict[str, dict],
    ignored: set[str],
    owned_ids: set[str],
    excluded_lower: set[str],
    family_of: dict[str, str],
    family_best: dict[str, tuple[int, str]],
    lower_than: dict[str, set[str]],
    abiphone_contacts: int,
) -> tuple[list[dict], set[str]]:
    """Find accessories stored in Museum (not borrowing) and exclude their lower tiers."""
    museum_info = detail.get("museum") if isinstance(detail, dict) else {}
    if not (
        isinstance(museum_info, dict)
        and museum_info.get("enabled") is True
        and isinstance(museum_info.get("items"), dict)
    ):
        return [], set()

    museum_ids: set[str] = set()
    for raw_id, entry in museum_info["items"].items():
        m_id = str(raw_id or "").strip()
        if (
            not m_id
            or not isinstance(entry, dict)
            or entry.get("borrowing")
            or m_id in ignored
            or m_id in owned_ids
            or m_id not in accessories
        ):
            continue
        museum_ids.add(m_id)
        excluded_lower.update(lower_than.get(m_id, ()))

    museum_stored: list[dict] = []
    for m_id in sorted(museum_ids):
        if m_id in excluded_lower:
            continue
        item = accessories[m_id]
        fam = family_of.get(m_id, m_id)
        owned_mp, _ = family_best.get(fam, (0, None))
        tier = str(item.get("tier") or "COMMON").upper()
        target_mp = accessory_mp(
            m_id, tier, recomb=0, abiphone_contacts=abiphone_contacts
        )
        delta_mp = target_mp - owned_mp
        if target_mp <= 0 or delta_mp <= 0:
            continue
        museum_stored.append(
            {
                "id": m_id,
                "name": str(item.get("name") or m_id),
                "delta_mp": delta_mp,
                "tier": tier,
                "note": "In Museum — withdraw free for MP",
            }
        )

    museum_stored.sort(key=lambda c: (-c["delta_mp"], c["id"]))
    return museum_stored, museum_ids


def compute_missing_mp(
    detail: dict,
    items_by_id: dict[str, dict],
    neu_misc: dict,
    prices: sb_prices.MarketPrices,
    *,
    buy_mode: str = "instant",
    budget: float | None = None,
    include_soulbound: bool = False,
    include_locked: bool = False,
    include_unavailable: bool = False,
    island_chests: list[dict] | None = None,
    catalog: dict | None = None,
    ironman: bool = False,
) -> dict:
    """Rank missing accessories by coins/MP (or Ironman raw materials) with requirement gating."""
    ignored = set(str(x) for x in (neu_misc.get("ignored_talisman") or [])) | set(
        IGNORED_ADMIN_ACCESSORIES
    )
    abiphone_contacts = int((detail.get("misc") or {}).get("abiphone_contacts") or 0)
    accessories = {
        item_id: item
        for item_id, item in items_by_id.items()
        if isinstance(item, dict) and item.get("category") == "ACCESSORY"
    }
    collections_enabled, coll_tiers = _extract_collection_state(detail)
    crafting_map = (catalog or {}).get("crafting") or {}
    family_of, lower_than = _build_accessory_family_graph(
        accessories, neu_misc.get("talisman_upgrades") or {}, crafting_map=crafting_map
    )

    owned_ids: set[str] = set()
    owned_counts: dict[str, int] = {}
    excluded_lower: set[str] = set()
    family_best: dict[str, tuple[int, str]] = {}

    for owned_item, _loc in _iter_gear_items(
        detail,
        ("talisman_bag", "inventory", "ender_chest", "personal_vault"),
        include_backpacks=True,
        island_chests=island_chests,
    ):
        item_id = str(owned_item.get("id") or "").strip()
        if item_id not in accessories and item_id not in family_of:
            continue
        owned_ids.add(item_id)
        cnt = max(1, int(owned_item.get("count") or 1))
        owned_counts[item_id] = owned_counts.get(item_id, 0) + cnt
        excluded_lower.update(lower_than.get(item_id, ()))
        if item_id in accessories:
            tier = str(accessories[item_id].get("tier") or "COMMON").upper()
            recomb = int(owned_item.get("recomb", 0) or 0)
            mp = accessory_mp(
                item_id, tier, recomb=recomb, abiphone_contacts=abiphone_contacts
            )
            fam = family_of.get(item_id, item_id)
            prev_mp, _ = family_best.get(fam, (-1, ""))
            if mp > prev_mp:
                family_best[fam] = (mp, item_id)

    museum_stored, museum_ids = _extract_museum_stored_accessories(
        detail,
        accessories,
        ignored,
        owned_ids,
        excluded_lower,
        family_of,
        family_best,
        lower_than,
        abiphone_contacts,
    )

    buyable_all: list[dict] = []
    locked_all: list[dict] = []
    unavailable_all: list[dict] = []
    soulbound_all: list[dict] = []
    craft_memo: dict[str, tuple[float | None, str | None]] = {}

    if ironman:
        return _compute_missing_mp_ironman(
            detail=detail,
            accessories=accessories,
            ignored=ignored,
            owned_ids=owned_ids,
            museum_ids=museum_ids,
            museum_stored=museum_stored,
            excluded_lower=excluded_lower,
            family_of=family_of,
            family_best=family_best,
            abiphone_contacts=abiphone_contacts,
            collections_enabled=collections_enabled,
            coll_tiers=coll_tiers,
            crafting_map=crafting_map,
            catalog=catalog,
            island_chests=island_chests,
            include_locked=include_locked,
            stale_sources=list(prices.stale_sources),
        )

    for item_id, item in accessories.items():
        if (
            item_id in ignored
            or item_id in owned_ids
            or item_id in museum_ids
            or item_id in excluded_lower
        ):
            continue
        fam = family_of.get(item_id, item_id)
        owned_mp, upgrade_from = family_best.get(fam, (0, None))
        tier = str(item.get("tier") or "COMMON").upper()
        target_mp = accessory_mp(
            item_id, tier, recomb=0, abiphone_contacts=abiphone_contacts
        )
        delta_mp = target_mp - owned_mp
        if target_mp <= 0 or delta_mp <= 0:
            continue

        sb_flag = item.get("soulbound")
        is_soulbound = bool(sb_flag) or (
            item.get("can_trade") is False and item.get("can_auction") is False
        )
        name = str(item.get("name") or item_id)

        if is_soulbound:
            soulbound_all.append(
                {
                    "id": item_id,
                    "family_id": fam,
                    "name": name,
                    "tier": tier,
                    "target_mp": target_mp,
                    "owned_mp": owned_mp,
                    "delta_mp": delta_mp,
                    "soulbound": sb_flag,
                    "reason": "soulbound",
                    "upgrade_from": upgrade_from,
                }
            )
            continue

        reqs_met, unmet_reasons = _check_item_requirements(item, detail)
        if not reqs_met:
            ref_cost, _ref_src = prices.buy_price(item_id, mode=buy_mode)
            locked_all.append(
                {
                    "id": item_id,
                    "family_id": fam,
                    "name": name,
                    "tier": tier,
                    "target_mp": target_mp,
                    "owned_mp": owned_mp,
                    "delta_mp": delta_mp,
                    "cost": float(ref_cost) if ref_cost is not None else None,
                    "reasons": unmet_reasons,
                    "upgrade_from": upgrade_from,
                }
            )
            continue

        # Path 1: Live market (Bazaar or active BIN on AH)
        mkt_cost, mkt_src = prices.buy_price(item_id, mode=buy_mode)
        ah_stats = prices.ah_stats(item_id) if mkt_src == "ah" else None
        ah_count = ah_stats["count"] if ah_stats else None
        low_liq = prices.is_low_liquidity_ah(item_id)[0] if mkt_src == "ah" else False

        # Path 2: Unlocked Bazaar craft
        craft_cost: float | None = None
        craft_err: str | None = None
        if item_id in crafting_map:
            craft_cost, craft_err = _solve_marginal_craft_cost(
                item_id,
                crafting_map,
                prices,
                buy_mode,
                detail,
                collections_enabled,
                coll_tiers,
                dict(owned_counts),
                craft_memo,
                set(),
            )

        chosen_cost: float | None = None
        chosen_src: str = "missing"
        chosen_ah_count: int | None = None
        chosen_low_liq = False

        if mkt_cost is not None and (craft_cost is None or mkt_cost <= craft_cost):
            chosen_cost = float(mkt_cost)
            chosen_src = mkt_src
            chosen_ah_count = ah_count
            chosen_low_liq = low_liq
        elif craft_cost is not None:
            chosen_cost = float(craft_cost)
            chosen_src = "craft"

        if chosen_cost is None:
            reason_parts = ["AH: 0 listings"]
            if craft_err:
                reason_parts.append(craft_err)
            else:
                reason_parts.append("no craft recipe")
            unavailable_all.append(
                {
                    "id": item_id,
                    "family_id": fam,
                    "name": name,
                    "tier": tier,
                    "target_mp": target_mp,
                    "owned_mp": owned_mp,
                    "delta_mp": delta_mp,
                    "reason": " | ".join(reason_parts),
                    "upgrade_from": upgrade_from,
                }
            )
            continue

        buyable_all.append(
            {
                "id": item_id,
                "family_id": fam,
                "name": name,
                "tier": tier,
                "target_mp": target_mp,
                "owned_mp": owned_mp,
                "delta_mp": delta_mp,
                "cost": chosen_cost,
                "price_source": chosen_src,
                "ah_count": chosen_ah_count,
                "low_liquidity": chosen_low_liq,
                "coins_per_mp": chosen_cost / delta_mp,
                "upgrade_from": upgrade_from,
            }
        )

    buyable_all.sort(key=lambda c: (c["coins_per_mp"], c["cost"], c["id"]))

    buyable: list[dict] = []
    seen_families: set[str] = set()
    spent = 0.0
    for cand in buyable_all:
        fam = cand["family_id"]
        if fam in seen_families:
            continue
        if budget is not None and spent + cand["cost"] > budget:
            continue
        buyable.append(cand)
        seen_families.add(fam)
        spent += cand["cost"]

    locked_all.sort(key=lambda c: (-c["delta_mp"], c["id"]))
    unavailable_all.sort(key=lambda c: (-c["delta_mp"], c["id"]))
    soulbound_all.sort(key=lambda c: (-c["delta_mp"], c["id"]))

    current_mp = sum(mp for mp, _ in family_best.values() if mp > 0)
    return {
        "owned_count": len(owned_ids),
        "current_mp": current_mp,
        "abiphone_contacts": abiphone_contacts,
        "collections_enabled": collections_enabled,
        "buyable": buyable,
        "locked": locked_all if include_locked else [],
        "locked_omitted_count": 0 if include_locked else len(locked_all),
        "unavailable": unavailable_all if include_unavailable else [],
        "unavailable_omitted_count": 0 if include_unavailable else len(unavailable_all),
        "soulbound": soulbound_all if include_soulbound else [],
        "soulbound_omitted_count": 0 if include_soulbound else len(soulbound_all),
        "buy_mode": buy_mode,
        "budget": budget,
        "include_soulbound": include_soulbound,
        "include_locked": include_locked,
        "include_unavailable": include_unavailable,
        "museum_stored": museum_stored,
        "total_buyable_count": len(buyable),
        "total_buyable_cost": sum(c["cost"] for c in buyable),
        "total_buyable_mp": sum(c["delta_mp"] for c in buyable),
        "stale_sources": list(prices.stale_sources),
        "ironman": False,
    }


def _compute_missing_mp_ironman(
    *,
    detail: dict,
    accessories: dict[str, dict],
    ignored: set[str],
    owned_ids: set[str],
    museum_ids: set[str] | None = None,
    museum_stored: list[dict] | None = None,
    excluded_lower: set[str],
    family_of: dict[str, str],
    family_best: dict[str, tuple[int, str]],
    abiphone_contacts: int,
    collections_enabled: bool,
    coll_tiers: dict[str, int],
    crafting_map: dict[str, dict],
    catalog: dict | None,
    island_chests: list[dict] | None,
    include_locked: bool,
    stale_sources: list[str],
) -> dict:
    owned_pool = sb_ironman.build_owned_pool(
        detail, island_chests=island_chests, include_talisman_bag=True
    )
    recipes_index = sb_ironman.index_catalog_recipes(catalog)
    craftable_all: list[dict] = []
    non_craftable_all: list[dict] = []
    locked_all: list[dict] = []
    skip_museum = museum_ids or set()

    for item_id, item in accessories.items():
        if (
            item_id in ignored
            or item_id in owned_ids
            or item_id in skip_museum
            or item_id in excluded_lower
        ):
            continue
        fam = family_of.get(item_id, item_id)
        owned_mp, upgrade_from = family_best.get(fam, (0, None))
        tier = str(item.get("tier") or "COMMON").upper()
        target_mp = accessory_mp(
            item_id, tier, recomb=0, abiphone_contacts=abiphone_contacts
        )
        delta_mp = target_mp - owned_mp
        if target_mp <= 0 or delta_mp <= 0:
            continue

        name = str(item.get("name") or item_id)
        reqs_met, unmet_reasons = _check_item_requirements(item, detail)
        if not reqs_met:
            locked_all.append(
                {
                    "id": item_id,
                    "family_id": fam,
                    "name": name,
                    "tier": tier,
                    "target_mp": target_mp,
                    "owned_mp": owned_mp,
                    "delta_mp": delta_mp,
                    "cost": None,
                    "reasons": unmet_reasons,
                    "upgrade_from": upgrade_from,
                }
            )
            continue

        norm_id = item_id.strip().upper()
        if norm_id in recipes_index:
            flat = sb_ironman.flatten_recipe_to_raw_materials(
                norm_id,
                catalog,
                owned_pool=owned_pool,
                recipes_index=recipes_index,
                pool_is_normalized=True,
            )
            craft_req_err: str | None = None
            rec = crafting_map.get(item_id)
            if isinstance(rec, dict):
                ok_req, req_err = _check_craft_requirement(
                    rec.get("craft_req"), detail, collections_enabled, coll_tiers
                )
                if not ok_req:
                    craft_req_err = req_err
            craftable_all.append(
                {
                    "id": item_id,
                    "family_id": fam,
                    "name": name,
                    "tier": tier,
                    "target_mp": target_mp,
                    "owned_mp": owned_mp,
                    "delta_mp": delta_mp,
                    "upgrade_from": upgrade_from,
                    "raw_materials": flat["raw_materials"],
                    "missing_materials": flat["missing_materials"],
                    "npc_coins": flat["missing_npc_coins"],
                    "ready_to_craft": flat["ready_to_craft"],
                    "total_missing_count": flat["total_missing_count"],
                    "craft_req_err": craft_req_err,
                }
            )
        else:
            sb_flag = item.get("soulbound")
            non_craftable_all.append(
                {
                    "id": item_id,
                    "family_id": fam,
                    "name": name,
                    "tier": tier,
                    "target_mp": target_mp,
                    "owned_mp": owned_mp,
                    "delta_mp": delta_mp,
                    "upgrade_from": upgrade_from,
                    "soulbound": sb_flag,
                    "tag": "[NON-CRAFTABLE / EVENT / NPC]",
                }
            )

    craftable_all.sort(
        key=lambda c: (
            not c["ready_to_craft"],
            c["total_missing_count"],
            c["npc_coins"],
            -c["delta_mp"],
            c["id"],
        )
    )
    craftable: list[dict] = []
    seen_families: set[str] = set()
    for cand in craftable_all:
        fam = cand["family_id"]
        if fam in seen_families:
            continue
        seen_families.add(fam)
        craftable.append(cand)

    non_craftable_all.sort(key=lambda c: (-c["delta_mp"], c["id"]))
    non_craftable: list[dict] = []
    for cand in non_craftable_all:
        fam = cand["family_id"]
        if fam in seen_families:
            continue
        seen_families.add(fam)
        non_craftable.append(cand)

    locked_all.sort(key=lambda c: (-c["delta_mp"], c["id"]))
    current_mp = sum(mp for mp, _ in family_best.values() if mp > 0)
    return {
        "owned_count": len(owned_ids),
        "current_mp": current_mp,
        "abiphone_contacts": abiphone_contacts,
        "collections_enabled": collections_enabled,
        "ironman": True,
        "craftable": craftable,
        "non_craftable": non_craftable,
        "buyable": [],
        "locked": locked_all if include_locked else [],
        "locked_omitted_count": 0 if include_locked else len(locked_all),
        "unavailable": [],
        "unavailable_omitted_count": 0,
        "soulbound": [],
        "soulbound_omitted_count": 0,
        "buy_mode": "ironman",
        "budget": None,
        "include_soulbound": True,
        "include_locked": include_locked,
        "include_unavailable": True,
        "museum_stored": list(museum_stored or []),
        "total_buyable_count": 0,
        "total_buyable_cost": 0.0,
        "total_buyable_mp": sum(c["delta_mp"] for c in craftable),
        "stale_sources": stale_sources,
    }


def _format_mp_source(cand: dict) -> str:
    src = cand.get("price_source") or ""
    if src == "ah":
        cnt = cand.get("ah_count")
        mark = "!" if cand.get("low_liquidity") else ""
        return f"ah({cnt}){mark}" if cnt is not None else "ah"
    if src == "bazaar":
        return "bz"
    return src or "-"


def _format_missing_mp_ironman(result: dict, top: int = 15) -> str:
    lines = [
        f"Missing Accessory Power (MP) [IRONMAN] (owned accessories: {result['owned_count']}, base MP from gear: {result['current_mp']})"
    ]
    if result.get("mode_warning"):
        lines.append(f"[!] {result['mode_warning']}")
    if result.get("collections_enabled") is False:
        lines.append(
            "[!] Collections API is OFF — collection-gated craft recipes cannot be verified."
        )

    craftable = result.get("craftable") or []
    shown_craft = craftable[:top] if top and top > 0 else craftable
    lines.append(f"Craftable Accessories ({len(craftable)} candidates):")
    if not shown_craft:
        lines.append("  (none)")
    else:
        lines.append(
            f"  {'Item':<30} {'ID':<26} {'+MP':>4} {'Status':<16}  Raw Materials"
        )
        for cand in shown_craft:
            up_note = f" <- {cand['upgrade_from']}" if cand.get("upgrade_from") else ""
            label = f"{cand['name']}{up_note}"
            if len(label) > 30:
                label = label[:27] + "..."
            status = "[READY]" if cand["ready_to_craft"] else f"need {cand['total_missing_count']:,}"
            mats = (
                sb_ironman.format_material_summary(
                    cand["raw_materials"], npc_coins=cand["npc_coins"]
                )
                if cand["ready_to_craft"]
                else sb_ironman.format_material_summary(
                    cand["missing_materials"], npc_coins=cand["npc_coins"]
                )
            )
            req_note = f" [LOCKED: {cand['craft_req_err']}]" if cand.get("craft_req_err") else ""
            lines.append(
                f"  {label:<30} {cand['id']:<26} {cand['delta_mp']:>4} {status:<16}  {mats}{req_note}"
            )
        if len(craftable) > len(shown_craft):
            lines.append(
                f"  ... ({len(craftable) - len(shown_craft)} more craftable; use --top {len(craftable)} to view all)"
            )

    non_craftable = result.get("non_craftable") or []
    shown_nc = non_craftable[:top] if top and top > 0 else non_craftable
    lines.append("")
    lines.append(
        f"Non-Craftable / Event / NPC / Mob Drop Accessories ({len(non_craftable)} candidates):"
    )
    if not shown_nc:
        lines.append("  (none)")
    else:
        for cand in shown_nc:
            up_note = f" <- {cand['upgrade_from']}" if cand.get("upgrade_from") else ""
            lines.append(
                f"  {cand['name']}{up_note} ({cand['id']}) +{cand['delta_mp']} MP {cand['tag']}"
            )
        if len(non_craftable) > len(shown_nc):
            lines.append(
                f"  ... ({len(non_craftable) - len(shown_nc)} more non-craftable; use --top {len(non_craftable)} to view all)"
            )
        lines.append(
            "  Tip: Check `python tools/sb_lookup.py wiki <item>` for exact event, NPC, or mob-drop acquisition."
        )

    locked = result.get("locked") or []
    if result.get("include_locked"):
        lines.append(f"Locked Accessories (unmet requirements: {len(locked)}):")
        if not locked:
            lines.append("  (none)")
        else:
            for cand in locked:
                reasons = ", ".join(cand.get("reasons") or [])
                lines.append(
                    f"  {cand['name']} ({cand['id']}) +{cand['delta_mp']} MP [LOCKED: {reasons}]"
                )
    elif result.get("locked_omitted_count"):
        lines.append(
            f"({result['locked_omitted_count']} requirement-locked accessories hidden; pass --include-locked to show)"
        )
    _append_museum_stored_lines(lines, result)
    return "\n".join(lines)


def _append_museum_stored_lines(lines: list[str], result: dict) -> None:
    museum_stored = result.get("museum_stored") or []
    if not museum_stored:
        return
    lines.append("")
    lines.append("Accessories Stored in Museum (withdraw free for MP):")
    for cand in museum_stored:
        lines.append(
            f"  {cand['name']} ({cand['id']}) +{cand['delta_mp']} MP [{cand['tier']}] — {cand['note']}"
        )


def format_missing_mp(result: dict, top: int = 15) -> str:
    """Format compute_missing_mp output as a concise CLI report."""
    if result.get("ironman"):
        return _format_missing_mp_ironman(result, top=top)
    lines = [
        f"Missing Accessory Power (MP) (owned accessories: {result['owned_count']}, base MP from gear: {result['current_mp']})"
    ]
    if result.get("collections_enabled") is False:
        lines.append(
            "[!] Collections API is OFF — collection-gated craft recipes cannot be verified."
        )
    if result.get("stale_sources"):
        lines.append(
            f"[!] Stale price cache fallback used for: {', '.join(result['stale_sources'])}"
        )

    buyable = result.get("buyable") or []
    shown = buyable[:top] if top and top > 0 else buyable
    budget_note = (
        f", budget {sb_prices.fmt_coins(result['budget'])}"
        if result.get("budget") is not None
        else ""
    )
    lines.append(
        f"Buyable / Craftable upgrades ({len(buyable)} candidates{budget_note}, buy_mode={result.get('buy_mode', 'instant')}):"
    )
    if not shown:
        lines.append("  (none)")
    else:
        lines.append(
            f"  {'Item':<32} {'ID':<28} {'+MP':>4} {'Cost':>10} {'Coins/MP':>10} {'Source':>9}"
        )
        for cand in shown:
            up_note = f" <- {cand['upgrade_from']}" if cand.get("upgrade_from") else ""
            label = f"{cand['name']}{up_note}"
            if len(label) > 32:
                label = label[:29] + "..."
            src_col = _format_mp_source(cand)
            lines.append(
                f"  {label:<32} {cand['id']:<28} {cand['delta_mp']:>4} "
                f"{sb_prices.fmt_coins(cand['cost']):>10} "
                f"{sb_prices.fmt_coins(cand['coins_per_mp']):>10} "
                f"{src_col:>9}"
            )
        if len(buyable) > len(shown):
            lines.append(f"  ... ({len(buyable) - len(shown)} more; use --top {len(buyable)} to view all)")

    locked = result.get("locked") or []
    if result.get("include_locked"):
        lines.append(f"Locked Accessories (unmet requirements: {len(locked)}):")
        if not locked:
            lines.append("  (none)")
        else:
            for cand in locked:
                cost_str = f", {sb_prices.fmt_coins(cand['cost'])}" if cand.get("cost") is not None else ""
                reasons = ", ".join(cand.get("reasons") or [])
                lines.append(
                    f"  {cand['name']} ({cand['id']}) +{cand['delta_mp']} MP{cost_str} [LOCKED: {reasons}]"
                )
    elif result.get("locked_omitted_count"):
        lines.append(
            f"({result['locked_omitted_count']} locked accessories hidden; pass --include-locked to show)"
        )

    unavailable = result.get("unavailable") or []
    if result.get("include_unavailable"):
        lines.append(f"Unavailable / 0-AH-Supply Accessories ({len(unavailable)}):")
        if not unavailable:
            lines.append("  (none)")
        else:
            for cand in unavailable:
                lines.append(
                    f"  {cand['name']} ({cand['id']}) +{cand['delta_mp']} MP [{cand['reason']}]"
                )
    elif result.get("unavailable_omitted_count"):
        lines.append(
            f"({result['unavailable_omitted_count']} unavailable/0-AH-supply accessories hidden; pass --include-unavailable to show)"
        )

    soulbound = result.get("soulbound") or []
    if result.get("include_soulbound"):
        lines.append(f"Soulbound Accessories ({len(soulbound)}):")
        if not soulbound:
            lines.append("  (none)")
        else:
            for cand in soulbound:
                tag = cand["soulbound"] or cand["reason"]
                lines.append(
                    f"  {cand['name']} ({cand['id']}) +{cand['delta_mp']} MP [{tag}]"
                )
    elif result.get("soulbound_omitted_count"):
        lines.append(
            f"({result['soulbound_omitted_count']} soulbound accessories hidden; pass --include-soulbound to show)"
        )
    _append_museum_stored_lines(lines, result)
    return "\n".join(lines)


def _build_museum_catalog(items_by_id: dict[str, dict]) -> dict:
    children_of: dict[str, set[str]] = {}
    set_pieces: dict[str, set[str]] = {}
    set_xp: dict[str, int] = {}
    set_category: dict[str, str] = {}
    piece_to_canonical: dict[str, str] = {}
    piece_to_sets: dict[str, set[str]] = {}
    item_meta: dict[str, dict] = {}
    item_aliases: dict[str, list[str]] = {}

    for item_id, item in items_by_id.items():
        if not isinstance(item, dict):
            continue
        md = item.get("museum_data")
        if not isinstance(md, dict):
            continue

        parent_map = md.get("parent") or {}
        if isinstance(parent_map, dict):
            for child_key, parent_key in parent_map.items():
                if child_key and parent_key:
                    children_of.setdefault(str(parent_key), set()).add(str(child_key))

        mapped = [str(x) for x in (md.get("mapped_item_ids") or []) if x]
        armor_sets = md.get("armor_set_donation_xp") or {}
        if isinstance(armor_sets, dict) and armor_sets:
            piece_to_canonical[item_id] = item_id
            for alias in mapped:
                piece_to_canonical[alias] = item_id
            for set_id, xp in armor_sets.items():
                set_key = str(set_id)
                set_pieces.setdefault(set_key, set()).add(item_id)
                set_xp[set_key] = int(xp or 0)
                set_category[set_key] = str(md.get("category") or "")
                piece_to_sets.setdefault(item_id, set()).add(set_key)
            continue

        if "donation_xp" in md:
            item_meta[item_id] = {
                "id": item_id,
                "name": str(item.get("name") or item_id),
                "category": str(md.get("category") or ""),
                "xp": int(md.get("donation_xp") or 0),
            }
            item_aliases.setdefault(item_id, []).append(item_id)
            for alias in mapped:
                item_aliases.setdefault(alias, []).append(item_id)

    return {
        "children_of": children_of,
        "set_pieces": set_pieces,
        "set_xp": set_xp,
        "set_category": set_category,
        "piece_to_canonical": piece_to_canonical,
        "piece_to_sets": piece_to_sets,
        "item_meta": item_meta,
        "item_aliases": item_aliases,
    }


def _compute_excluded_museum_keys(
    donated_keys: set[str], children_of: dict[str, set[str]]
) -> set[str]:
    excluded = set(donated_keys)
    queue = deque(donated_keys)
    while queue:
        cur = queue.popleft()
        for child in children_of.get(cur, ()):
            if child not in excluded:
                excluded.add(child)
                queue.append(child)
    return excluded


def _lookup_museum_value(
    prices: sb_prices.MarketPrices, primary_id: str, fallback_id: str
) -> tuple[float | None, str]:
    """Prefer live market prices across primary & held variant before historical ah_est."""
    val, src = prices.buy_price(primary_id, allow_est=False)
    if val is not None:
        return (val, src)
    if fallback_id and fallback_id != primary_id:
        val, src = prices.buy_price(fallback_id, allow_est=False)
        if val is not None:
            return (val, src)
    val, src = prices.buy_price(primary_id, allow_est=True)
    if val is not None:
        return (val, src)
    if fallback_id and fallback_id != primary_id:
        return prices.buy_price(fallback_id, allow_est=True)
    return (None, "missing")


def compute_donatable_museum(
    detail: dict,
    items_by_id: dict[str, dict],
    prices: sb_prices.MarketPrices,
    *,
    island_chests: list[dict] | None = None,
    max_value: float = 2_000_000.0,
    show_partial: bool = False,
    include_equipped: bool = False,
) -> dict:
    """Find un-donated Museum items and armor sets currently in storage."""
    catalog = _build_museum_catalog(items_by_id)
    museum_info = detail.get("museum") or {}
    donated_keys = set(str(k) for k in (museum_info.get("items") or {}).keys())
    excluded_keys = _compute_excluded_museum_keys(donated_keys, catalog["children_of"])

    containers: list[str] = ["inventory", "ender_chest", "wardrobe", "equipment_wardrobe", "personal_vault"]
    if include_equipped:
        containers.extend(["armor", "equipment"])

    found_single: dict[str, dict] = {}
    found_sets: dict[str, dict] = {}

    for owned_item, loc in _iter_gear_items(
        detail,
        tuple(containers),
        include_backpacks=True,
        island_chests=island_chests,
    ):
        raw_id = str(owned_item.get("id") or "").strip()
        if not raw_id:
            continue

        # Regular museum items (including mapped_item_ids)
        for museum_id in catalog["item_aliases"].get(raw_id, ()):
            if museum_id in excluded_keys:
                continue
            entry = found_single.get(museum_id)
            if entry is None:
                meta = catalog["item_meta"][museum_id]
                val, val_src = _lookup_museum_value(prices, museum_id, raw_id)
                entry = {
                    "id": museum_id,
                    "held_id": raw_id,
                    "name": meta["name"],
                    "category": meta["category"],
                    "xp": meta["xp"],
                    "value": float(val) if val is not None else None,
                    "value_is_estimated": val_src == "ah_est",
                    "high_value": bool(val is not None and float(val) > max_value),
                    "locations": [],
                }
                found_single[museum_id] = entry
            if loc not in entry["locations"]:
                entry["locations"].append(loc)

        # Armor set pieces
        canonical_piece = catalog["piece_to_canonical"].get(raw_id)
        if canonical_piece:
            for set_id in catalog["piece_to_sets"].get(canonical_piece, ()):
                if set_id in excluded_keys:
                    continue
                set_entry = found_sets.setdefault(
                    set_id, {"pieces": {}, "locations": []}
                )
                set_entry["pieces"].setdefault(canonical_piece, raw_id)
                if loc not in set_entry["locations"]:
                    set_entry["locations"].append(loc)

    single_items = sorted(
        found_single.values(),
        key=lambda e: (-e["xp"], e["value"] if e["value"] is not None else float("inf"), e["id"]),
    )

    armor_sets: list[dict] = []
    partial_sets_all: list[dict] = []
    for set_id, state in found_sets.items():
        all_pieces = catalog["set_pieces"].get(set_id, set())
        if not all_pieces:
            continue
        owned_pieces = sorted(state["pieces"].keys())
        missing_pieces = sorted(all_pieces - set(owned_pieces))
        piece_vals: list[float] = []
        any_est = False
        for canonical_p, held_p in state["pieces"].items():
            val, val_src = _lookup_museum_value(prices, canonical_p, held_p)
            if val is not None:
                piece_vals.append(float(val))
                if val_src == "ah_est":
                    any_est = True
        total_val = sum(piece_vals) if piece_vals else None
        set_obj = {
            "set_id": set_id,
            "category": catalog["set_category"].get(set_id, ""),
            "xp": catalog["set_xp"].get(set_id, 0),
            "owned_pieces": owned_pieces,
            "missing_pieces": missing_pieces,
            "total_pieces": len(all_pieces),
            "complete": len(missing_pieces) == 0,
            "value": total_val,
            "value_is_estimated": any_est,
            "high_value": bool(total_val is not None and total_val > max_value),
            "locations": state["locations"],
        }
        if not missing_pieces:
            armor_sets.append(set_obj)
        else:
            partial_sets_all.append(set_obj)

    armor_sets.sort(key=lambda s: (-s["xp"], s["set_id"]))
    partial_sets_all.sort(
        key=lambda s: (-len(s["owned_pieces"]) / s["total_pieces"], -s["xp"], s["set_id"])
    )
    partial_sets = partial_sets_all if show_partial else []

    total_ready_xp = sum(e["xp"] for e in single_items) + sum(s["xp"] for s in armor_sets)
    return {
        "museum_enabled": bool(museum_info.get("enabled", False)),
        "items": single_items,
        "armor_sets": armor_sets,
        "partial_sets": partial_sets,
        "partial_sets_omitted_count": 0 if show_partial else len(partial_sets_all),
        "max_value": float(max_value),
        "show_partial": show_partial,
        "include_equipped": include_equipped,
        "total_ready_xp": total_ready_xp,
        "stale_sources": list(prices.stale_sources),
    }


def format_donatable_museum(result: dict) -> str:
    """Format compute_donatable_museum output as a scannable CLI report."""
    lines = [
        f"Donatable Museum Items & Sets (ready XP: +{result['total_ready_xp']}, max_value={sb_prices.fmt_coins(result['max_value'])})"
    ]
    if not result.get("museum_enabled"):
        lines.append(
            "[!] Museum API is OFF — donated items cannot be verified; results may include items already in your Museum."
        )
    if result.get("stale_sources"):
        lines.append(
            f"[!] Stale price cache fallback used for: {', '.join(result['stale_sources'])}"
        )

    armor_sets = result.get("armor_sets") or []
    lines.append(f"Complete Armor Sets ({len(armor_sets)}):")
    if not armor_sets:
        lines.append("  (none)")
    else:
        for s in armor_sets:
            warn = " [HIGH VALUE]" if s["high_value"] else ""
            est = " [est]" if s.get("value_is_estimated") and s.get("value") is not None else ""
            locs = ", ".join(s["locations"])
            lines.append(
                f"  {s['set_id']} ({len(s['owned_pieces'])}/{s['total_pieces']}, +{s['xp']} XP, "
                f"{sb_prices.fmt_coins(s['value'])}{est}){warn} @ {locs}"
            )

    items = result.get("items") or []
    lines.append(f"Single Items ({len(items)}):")
    if not items:
        lines.append("  (none)")
    else:
        for item in items:
            warn = " [HIGH VALUE]" if item["high_value"] else ""
            est = " [est]" if item.get("value_is_estimated") and item.get("value") is not None else ""
            locs = ", ".join(item["locations"])
            lines.append(
                f"  {item['name']} ({item['id']}, +{item['xp']} XP, "
                f"{sb_prices.fmt_coins(item['value'])}{est}){warn} @ {locs}"
            )

    partial = result.get("partial_sets") or []
    if result.get("show_partial"):
        lines.append(f"Partial Armor Sets ({len(partial)}):")
        if not partial:
            lines.append("  (none)")
        else:
            for s in partial:
                locs = ", ".join(s["locations"])
                missing = ", ".join(s["missing_pieces"])
                lines.append(
                    f"  {s['set_id']} ({len(s['owned_pieces'])}/{s['total_pieces']}, +{s['xp']} XP) "
                    f"@ {locs} | missing: {missing}"
                )
    elif result.get("partial_sets_omitted_count"):
        lines.append(
            f"({result['partial_sets_omitted_count']} partial armor sets hidden; pass --show-partial to show)"
        )
    return "\n".join(lines)


def _price_inputs(
    inputs: list[tuple[str, int]],
    prices: sb_prices.MarketPrices,
    buy_mode: str,
) -> float | None:
    """Return total buy cost for an ingredient list, or None if any item is unpriced."""
    total = 0.0
    for item_id, qty in inputs:
        unit_cost, _src = prices.buy_price(item_id, mode=buy_mode)
        if unit_cost is None:
            return None
        total += float(unit_cost) * int(qty)
    return total


def _minion_base_type(minion_key: str) -> str:
    key = str(minion_key).upper()
    return key[:-10] if key.endswith("_GENERATOR") else key


_MINION_ID_RE = re.compile(r"^([A-Z0-9_]+)_GENERATOR_(\d+)$")
_MINION_NAME_TIER_RE = re.compile(
    r"^(.+?)(?:\s+Minion)?\s+(\d+|[IVXLCDM]+)$", re.IGNORECASE
)
_MINION_LABEL_SUFFIX_RE = re.compile(r"\s+[IVXLCDM]+$|\s+\d+$", re.IGNORECASE)
_ROMAN_VALS = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "D": 500, "M": 1000}
_MINION_NAME_ALIASES: dict[str, str] = {
    "cocoa beans": "COCOA",
    "cave spider": "CAVESPIDER",
    "nether wart": "NETHER_WARTS",
    "nether warts": "NETHER_WARTS",
}


def _roman_to_int(token: str) -> int:
    s = str(token or "").strip().upper()
    if not s or any(ch not in _ROMAN_VALS for ch in s):
        return 0
    total = 0
    prev = 0
    for ch in reversed(s):
        val = _ROMAN_VALS[ch]
        if val < prev:
            total -= val
        else:
            total += val
            prev = val
    return total


def _fmt_coord_num(val: object) -> str:
    try:
        num = float(val)
    except (TypeError, ValueError):
        return str(val)
    if num.is_integer():
        return str(int(num))
    return f"{num:g}"


def _format_xyz(pos: object) -> str | None:
    if isinstance(pos, (list, tuple)) and len(pos) == 3:
        return f"[{_fmt_coord_num(pos[0])}, {_fmt_coord_num(pos[1])}, {_fmt_coord_num(pos[2])}]"
    if isinstance(pos, str) and ":" in pos:
        parts = [p.strip() for p in pos.split(":")]
        if len(parts) == 3:
            return f"[{_fmt_coord_num(parts[0])}, {_fmt_coord_num(parts[1])}, {_fmt_coord_num(parts[2])}]"
    return None


def _fmt_coins_zero(val: float | None) -> str:
    if val is not None and abs(float(val)) < 1e-9:
        return "0"
    return sb_prices.fmt_coins(val)


def _strip_minion_tier_suffix(name: str) -> str:
    return _MINION_LABEL_SUFFIX_RE.sub("", str(name or "").strip()).strip()


def _build_owned_material_pool(
    detail: dict,
    island_chests: list[dict] | None = None,
) -> dict[str, int]:
    """Aggregate owned material counts across gear containers, sacks, and island chests."""
    pool: dict[str, int] = {}

    def _add(item_id: object, qty_raw: object) -> None:
        if not item_id:
            return
        norm_id = str(item_id).strip().upper()
        if not norm_id:
            return
        try:
            qty = 1 if qty_raw is None else int(qty_raw)
        except (TypeError, ValueError):
            qty = 0
        if qty > 0:
            pool[norm_id] = pool.get(norm_id, 0) + qty

    gear = (detail or {}).get("gear") if isinstance(detail, dict) else {}
    if isinstance(gear, dict):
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
            for item_id, qty in sacks.items():
                _add(item_id, qty)
        elif isinstance(sacks, list):
            for item in sacks:
                if isinstance(item, dict):
                    _add(item.get("id"), item.get("count"))

    if isinstance(island_chests, list):
        for item in island_chests:
            if isinstance(item, dict):
                _add(item.get("id"), item.get("count"))

    return pool


def _lookup_collection_tier(raw_colls: dict, coll_key: str) -> int:
    """Resolve collection tier from profile_detail['collections'] or nested by_id/items."""
    containers: list[dict] = [raw_colls]
    for sub_key in ("by_id", "items"):
        sub = raw_colls.get(sub_key)
        if isinstance(sub, dict):
            containers.append(sub)

    target_upper = str(coll_key).strip().upper()
    for container in containers:
        entry = container.get(coll_key)
        if entry is None:
            for k, v in container.items():
                if str(k).strip().upper() == target_upper:
                    entry = v
                    break
        if entry is None:
            continue
        if isinstance(entry, dict):
            return int(entry.get("tier") or 0)
        if isinstance(entry, (int, float)):
            return int(entry)
    return 0


def _minion_unlock_status(
    base_type: str,
    current_tier: int,
    detail: dict,
) -> tuple[bool, str]:
    """Return (unlocked, unlock_status) for a minion base type."""
    if current_tier > 0:
        return (True, "OK")

    info = MINION_UNLOCK_INFO.get(base_type)
    if not isinstance(info, dict):
        return (True, "OK")

    kind = str(info.get("kind") or "")
    label = str(info.get("label") or base_type)
    where = str(info.get("where") or "")
    need_tier = int(info.get("tier") or 1)
    key = str(info.get("key") or "")

    if kind == "collection":
        meta = (detail or {}).get("meta") if isinstance(detail, dict) else {}
        vis = meta.get("api_visibility") if isinstance(meta, dict) else {}
        raw_colls = (detail or {}).get("collections") if isinstance(detail, dict) else None
        if (isinstance(vis, dict) and vis.get("collections") is False) or not isinstance(
            raw_colls, dict
        ):
            return (True, "Unknown (API off)")
        have_tier = _lookup_collection_tier(raw_colls, key)
        if have_tier < need_tier:
            msg = f"Need {label} ({where})" if where else f"Need {label}"
            return (False, msg)
        crimson = (detail or {}).get("crimson") if isinstance(detail, dict) else None
        if isinstance(crimson, dict):
            if base_type == "MYCELIUM" and int(crimson.get("mage_rep") or 0) < 500:
                return (False, "Need 500 Mage Rep (Crimson Isle)")
            if base_type == "RED_SAND" and int(crimson.get("barbarian_rep") or 0) < 500:
                return (False, "Need 500 Barbarian Rep (Crimson Isle)")
        return (True, "OK")

    if kind == "slayer":
        have_lvl = _player_slayer_level(detail, key)
        if have_lvl < need_tier:
            return (False, f"Need {label}")
        return (True, "OK")

    msg = f"Need {label} ({where})" if (where and where != label) else f"Need {label}"
    return (False, msg)


def _locate_owned_minions(
    detail: dict,
    catalog: dict,
    island_chests: list[dict] | None = None,
    placed_minions: list[dict] | None = None,
) -> dict[str, str]:
    """Find highest-tier owned or placed minion location per base minion_type."""
    name_to_base: dict[str, str] = dict(_MINION_NAME_ALIASES)
    display_by_base: dict[str, str] = {}
    minions_cat = (catalog or {}).get("minions") or {}
    for cat_key, tiers_map in minions_cat.items():
        base = _minion_base_type(cat_key)
        if isinstance(tiers_map, dict) and tiers_map:
            sample = next(iter(tiers_map.values()))
            if isinstance(sample, dict) and sample.get("name"):
                stripped = _strip_minion_tier_suffix(str(sample["name"]))
                short = re.sub(r"\s+Minion$", "", stripped, flags=re.IGNORECASE).strip()
                if short:
                    name_to_base.setdefault(short.lower(), base)
                    display_by_base.setdefault(base, short)

    def _disp(base: str) -> str:
        return display_by_base.get(base) or base.replace("_", " ").title()

    best: dict[str, tuple[int, int, str]] = {}

    def _record(base: str, tier: int, priority: int, loc_str: str) -> None:
        if not base or tier <= 0:
            return
        cur = best.get(base)
        if cur is None or (tier, priority) > (cur[0], cur[1]):
            label = f"{_disp(base)} {_int_to_roman(tier)} @ {loc_str}"
            best[base] = (tier, priority, label)

    if isinstance(placed_minions, list):
        for entry in placed_minions:
            if not isinstance(entry, dict):
                continue
            raw_name = str(entry.get("name") or "").strip()
            m = _MINION_NAME_TIER_RE.match(raw_name)
            if not m:
                continue
            prefix = m.group(1).strip().lower()
            tier_tok = m.group(2).strip()
            tier = int(tier_tok) if tier_tok.isdigit() else _roman_to_int(tier_tok)
            base = name_to_base.get(prefix) or prefix.upper().replace(" ", "_")
            xyz = _format_xyz(entry.get("pos"))
            loc = f"Placed {xyz}" if xyz else "Placed"
            _record(base, tier, 2, loc)

    if isinstance(island_chests, list):
        for item in island_chests:
            if not isinstance(item, dict):
                continue
            m = _MINION_ID_RE.match(str(item.get("id") or "").strip().upper())
            if not m:
                continue
            base = _minion_base_type(m.group(1))
            tier = int(m.group(2))
            xyz = _format_xyz(item.get("pos"))
            loc = f"Island Chest {xyz}" if xyz else "Island Chest"
            _record(base, tier, 1, loc)

    gear = (detail or {}).get("gear") if isinstance(detail, dict) else {}
    if isinstance(gear, dict):
        container_labels = (
            ("inventory", "Inventory"),
            ("ender_chest", "Ender Chest"),
            ("personal_vault", "Personal Vault"),
        )
        for key, label in container_labels:
            items = gear.get(key)
            if isinstance(items, list):
                for item in items:
                    if not isinstance(item, dict):
                        continue
                    m = _MINION_ID_RE.match(str(item.get("id") or "").strip().upper())
                    if m:
                        _record(_minion_base_type(m.group(1)), int(m.group(2)), 0, label)

        backpacks = gear.get("backpacks")
        if isinstance(backpacks, dict):
            for bp_slot, bp_items in backpacks.items():
                if not isinstance(bp_items, list):
                    continue
                bp_label = (
                    f"Backpack {int(bp_slot) + 1}"
                    if str(bp_slot).isdigit()
                    else f"Backpack {bp_slot}"
                )
                for item in bp_items:
                    if not isinstance(item, dict):
                        continue
                    m = _MINION_ID_RE.match(str(item.get("id") or "").strip().upper())
                    if m:
                        _record(_minion_base_type(m.group(1)), int(m.group(2)), 0, bp_label)

    return {base: info[2] for base, info in best.items()}


def _build_grouped_minion_chains(displayed: list[dict]) -> list[dict]:
    """Group displayed minion steps by minion_type preserving earliest rank order."""
    order: list[str] = []
    groups: dict[str, list[dict]] = {}
    for cand in displayed:
        mtype = str(cand["minion_type"])
        if mtype not in groups:
            order.append(mtype)
            groups[mtype] = []
        groups[mtype].append(cand)

    chains: list[dict] = []
    for mtype in order:
        grp = groups[mtype]
        first = grp[0]
        cur_tier = int(first.get("current_tier") or 0)
        tiers = [int(c["tier"]) for c in grp]
        action = "Craft" if cur_tier == 0 else "Upgrade"
        from_tier = tiers[0] if cur_tier == 0 else cur_tier
        to_tier = tiers[-1]
        chains.append(
            {
                "minion_type": mtype,
                "label": _strip_minion_tier_suffix(str(first.get("name") or mtype)),
                "action": action,
                "current_tier": cur_tier,
                "from_tier": from_tier,
                "to_tier": to_tier,
                "steps_count": len(grp),
                "total_value": sum(float(c["step_cost"]) for c in grp),
                "total_net_buy": sum(float(c["net_buy_cost"]) for c in grp),
                "unlock_status": str(first.get("unlock_status") or "OK"),
                "unlocked": bool(first.get("unlocked", True)),
                "owned_location": first.get("owned_location"),
                "in_next_slot": any(bool(c.get("in_next_slot")) for c in grp),
                "tiers": tiers,
            }
        )
    return chains


def compute_cheapest_minions(
    detail: dict,
    catalog: dict,
    prices: sb_prices.MarketPrices,
    *,
    buy_mode: str = "instant",
    top: int | None = None,
    island_chests: list[dict] | None = None,
    placed_minions: list[dict] | None = None,
    ironman: bool = False,
) -> dict:
    """Rank next uncrafted minion tiers globally by marginal step cost (or Ironman raw materials)."""
    minions_info = detail.get("minions") or {}
    unique_crafted = int(minions_info.get("unique_crafted") or 0)
    next_slot_at = minions_info.get("next_slot_at")
    to_next_slot = int(minions_info.get("to_next_slot") or 0)

    by_type_norm: dict[str, int] = {}
    for raw_k, raw_v in (minions_info.get("by_type") or {}).items():
        base = _minion_base_type(raw_k)
        tier_val = int(raw_v or 0)
        if tier_val > by_type_norm.get(base, 0):
            by_type_norm[base] = tier_val

    owned_locations = _locate_owned_minions(
        detail, catalog, island_chests=island_chests, placed_minions=placed_minions
    )

    minions_catalog = (catalog or {}).get("minions") or {}
    if ironman:
        return _compute_cheapest_minions_ironman(
            detail=detail,
            catalog=catalog,
            minions_catalog=minions_catalog,
            by_type_norm=by_type_norm,
            owned_locations=owned_locations,
            unique_crafted=unique_crafted,
            next_slot_at=next_slot_at,
            to_next_slot=to_next_slot,
            top=top,
            island_chests=island_chests,
        )

    chains: list[list[dict]] = []
    for cat_key in sorted(minions_catalog):
        if cat_key in LEGACY_GENERATOR_TYPES:
            continue
        tiers_map = minions_catalog.get(cat_key)
        if not isinstance(tiers_map, dict) or not tiers_map:
            continue
        base_type = _minion_base_type(cat_key)
        current_max = by_type_norm.get(base_type, 0)
        unlocked, unlock_status = _minion_unlock_status(base_type, current_max, detail)
        owned_loc = owned_locations.get(base_type)
        prev_tier = current_max
        cum_cost = 0.0
        chain: list[dict] = []

        for tier in sorted(tiers_map):
            if tier <= current_max:
                continue
            entry = tiers_map[tier]
            if not isinstance(entry, dict):
                break
            if tier != prev_tier + 1 and entry.get("requires_prev") is not None:
                break
            inputs = list(entry.get("inputs") or [])
            if not inputs:
                break
            step_cost = _price_inputs(inputs, prices, buy_mode)
            if step_cost is None:
                break
            cum_cost += step_cost
            chain.append(
                {
                    "id": str(entry.get("id") or f"{cat_key}_{tier}"),
                    "name": str(entry.get("name") or f"{base_type} T{tier}"),
                    "minion_type": base_type,
                    "catalog_key": str(cat_key),
                    "tier": int(tier),
                    "current_tier": current_max,
                    "sb_xp": int(MINION_TIER_SB_XP.get(int(tier), 0)),
                    "step_cost": step_cost,
                    "cumulative_cost": cum_cost,
                    "inputs": inputs,
                    "in_next_slot": False,
                    "unlocked": unlocked,
                    "unlock_status": unlock_status,
                    "owned_location": owned_loc,
                }
            )
            prev_tier = tier

        if chain:
            chains.append(chain)

    heap: list[tuple[float, str, int, int, int]] = []
    for chain_idx, chain in enumerate(chains):
        first = chain[0]
        heapq.heappush(
            heap,
            (first["step_cost"], first["minion_type"], first["tier"], chain_idx, 0),
        )

    ranked: list[dict] = []
    while heap:
        _cost, _mtype, _tier, chain_idx, pos = heapq.heappop(heap)
        item = chains[chain_idx][pos]
        ranked.append(item)
        nxt_pos = pos + 1
        if nxt_pos < len(chains[chain_idx]):
            nxt = chains[chain_idx][nxt_pos]
            heapq.heappush(
                heap,
                (nxt["step_cost"], nxt["minion_type"], nxt["tier"], chain_idx, nxt_pos),
            )

    # Deduct shared owned materials sequentially in ranked opportunity-cost order
    working_pool = _build_owned_material_pool(detail, island_chests=island_chests)
    for cand in ranked:
        owned_used: dict[str, int] = {}
        missing_inputs: list[tuple[str, int]] = []
        for item_id, qty in cand["inputs"]:
            need = max(0, int(qty))
            norm_id = str(item_id).strip().upper()
            avail = working_pool.get(norm_id, 0)
            take = min(avail, need)
            if take > 0:
                working_pool[norm_id] = avail - take
                owned_used[norm_id] = owned_used.get(norm_id, 0) + take
            rem = need - take
            if rem > 0:
                missing_inputs.append((item_id, rem))

        if not missing_inputs:
            net_buy_cost: float = 0.0
        else:
            priced_missing = _price_inputs(missing_inputs, prices, buy_mode)
            net_buy_cost = float(priced_missing) if priced_missing is not None else float(cand["step_cost"])
        cand["owned_used"] = owned_used
        cand["missing_inputs"] = missing_inputs
        cand["net_buy_cost"] = net_buy_cost

    slot_craftable_count = min(to_next_slot, len(ranked)) if to_next_slot > 0 else 0
    for idx in range(slot_craftable_count):
        ranked[idx]["in_next_slot"] = True
    slot_picks = ranked[:slot_craftable_count]

    if to_next_slot <= 0:
        slot_total_cost: float | None = 0.0
        slot_net_buy_cost: float | None = 0.0
    elif slot_craftable_count == 0:
        slot_total_cost = None
        slot_net_buy_cost = None
    else:
        slot_total_cost = sum(c["step_cost"] for c in slot_picks)
        slot_net_buy_cost = sum(c["net_buy_cost"] for c in slot_picks)

    displayed = ranked[:top] if top is not None and top > 0 else ranked
    grouped_chains = _build_grouped_minion_chains(displayed)

    catalog_empty = not bool(minions_catalog)
    diagnostic: str | None = None
    if catalog_empty:
        diagnostic = (
            "No minion recipes found in catalog (configure local Minecraft mod repo or run with local item data)."
        )
    elif not ranked:
        diagnostic = "No uncrafted minion tiers with complete recipe pricing remain."

    return {
        "unique_crafted": unique_crafted,
        "next_slot_at": next_slot_at,
        "to_next_slot": to_next_slot,
        "slot_craftable_count": slot_craftable_count,
        "slot_total_cost": slot_total_cost,
        "slot_net_buy_cost": slot_net_buy_cost,
        "slot_picks": slot_picks,
        "candidates": displayed,
        "grouped_chains": grouped_chains,
        "total_candidates": len(ranked),
        "buy_mode": buy_mode,
        "top": top,
        "catalog_empty": catalog_empty,
        "diagnostic": diagnostic,
        "stale_sources": list(prices.stale_sources),
        "ironman": False,
    }


def _compute_cheapest_minions_ironman(
    *,
    detail: dict,
    catalog: dict,
    minions_catalog: dict,
    by_type_norm: dict[str, int],
    owned_locations: dict[str, str],
    unique_crafted: int,
    next_slot_at: int | None,
    to_next_slot: int,
    top: int | None,
    island_chests: list[dict] | None,
) -> dict:
    recipes_index = sb_ironman.index_catalog_recipes(catalog)
    chains: list[list[dict]] = []
    for cat_key in sorted(minions_catalog):
        if cat_key in LEGACY_GENERATOR_TYPES:
            continue
        tiers_map = minions_catalog.get(cat_key)
        if not isinstance(tiers_map, dict) or not tiers_map:
            continue
        base_type = _minion_base_type(cat_key)
        current_max = by_type_norm.get(base_type, 0)
        unlocked, unlock_status = _minion_unlock_status(base_type, current_max, detail)
        owned_loc = owned_locations.get(base_type)
        prev_tier = current_max
        chain: list[dict] = []

        for tier in sorted(tiers_map):
            if tier <= current_max:
                continue
            entry = tiers_map[tier]
            if not isinstance(entry, dict):
                break
            if tier != prev_tier + 1 and entry.get("requires_prev") is not None:
                break
            inputs = list(entry.get("inputs") or [])
            if not inputs:
                break
            static_flat = sb_ironman.flatten_inputs_to_raw_materials(
                inputs, catalog, recipes_index=recipes_index
            )
            raw_mats = static_flat["raw_materials"]
            raw_total = sum(raw_mats.values())
            chain.append(
                {
                    "id": str(entry.get("id") or f"{cat_key}_{tier}"),
                    "name": str(entry.get("name") or f"{base_type} T{tier}"),
                    "minion_type": base_type,
                    "catalog_key": str(cat_key),
                    "tier": int(tier),
                    "current_tier": current_max,
                    "sb_xp": int(MINION_TIER_SB_XP.get(int(tier), 0)),
                    "step_cost": None,
                    "cumulative_cost": None,
                    "net_buy_cost": None,
                    "inputs": inputs,
                    "raw_materials": raw_mats,
                    "raw_total_count": raw_total,
                    "npc_coins": static_flat["npc_coins"],
                    "in_next_slot": False,
                    "unlocked": unlocked,
                    "unlock_status": unlock_status,
                    "owned_location": owned_loc,
                }
            )
            prev_tier = tier

        if chain:
            chains.append(chain)

    working_pool = sb_ironman.build_owned_pool(detail, island_chests=island_chests)
    positions = [0] * len(chains)
    ranked: list[dict] = []

    while True:
        best_idx = -1
        best_key: tuple | None = None
        for idx, chain in enumerate(chains):
            pos = positions[idx]
            if pos >= len(chain):
                continue
            step = chain[pos]
            eval_flat = sb_ironman.flatten_inputs_to_raw_materials(
                step["inputs"],
                catalog,
                owned_pool=working_pool,
                mutate_pool=False,
                recipes_index=recipes_index,
                compute_raw=False,
                pool_is_normalized=True,
            )
            key = (
                eval_flat["total_missing_count"],
                eval_flat["missing_npc_coins"],
                step["raw_total_count"],
                step["minion_type"],
                step["tier"],
            )
            if best_key is None or key < best_key:
                best_key = key
                best_idx = idx
        if best_idx < 0:
            break

        chosen = chains[best_idx][positions[best_idx]]
        positions[best_idx] += 1
        consumed = sb_ironman.flatten_inputs_to_raw_materials(
            chosen["inputs"],
            catalog,
            owned_pool=working_pool,
            mutate_pool=True,
            recipes_index=recipes_index,
            compute_raw=False,
            pool_is_normalized=True,
        )
        chosen["missing_materials"] = consumed["missing_materials"]
        chosen["missing_raw_count"] = consumed["total_missing_count"]
        chosen["npc_coins"] = consumed["missing_npc_coins"]
        chosen["owned_used"] = consumed["owned_used"]
        chosen["ready_to_craft"] = consumed["ready_to_craft"]
        chosen["missing_inputs"] = list(consumed["missing_materials"].items())
        ranked.append(chosen)

    slot_craftable_count = min(to_next_slot, len(ranked)) if to_next_slot > 0 else 0
    for idx in range(slot_craftable_count):
        ranked[idx]["in_next_slot"] = True
    slot_picks = ranked[:slot_craftable_count]

    slot_missing_raw = sum(c["missing_raw_count"] for c in slot_picks)
    slot_total_raw = sum(c["raw_total_count"] for c in slot_picks)
    slot_npc_coins = sum(c["npc_coins"] for c in slot_picks)

    displayed = ranked[:top] if top is not None and top > 0 else ranked
    grouped_chains: list[dict] = []
    order: list[str] = []
    groups: dict[str, list[dict]] = {}
    for cand in displayed:
        mtype = str(cand["minion_type"])
        if mtype not in groups:
            order.append(mtype)
            groups[mtype] = []
        groups[mtype].append(cand)
    for mtype in order:
        grp = groups[mtype]
        first = grp[0]
        cur_tier = int(first.get("current_tier") or 0)
        tiers = [int(c["tier"]) for c in grp]
        action = "Craft" if cur_tier == 0 else "Upgrade"
        from_tier = tiers[0] if cur_tier == 0 else cur_tier
        to_tier = tiers[-1]
        total_missing = sum(int(c["missing_raw_count"]) for c in grp)
        total_raw = sum(int(c["raw_total_count"]) for c in grp)
        total_npc = sum(float(c["npc_coins"]) for c in grp)
        grouped_chains.append(
            {
                "minion_type": mtype,
                "label": _strip_minion_tier_suffix(str(first.get("name") or mtype)),
                "action": action,
                "current_tier": cur_tier,
                "from_tier": from_tier,
                "to_tier": to_tier,
                "steps_count": len(grp),
                "total_missing_raw": total_missing,
                "total_raw": total_raw,
                "total_npc_coins": total_npc,
                "ready_to_craft": total_missing == 0,
                "unlock_status": str(first.get("unlock_status") or "OK"),
                "unlocked": bool(first.get("unlocked", True)),
                "owned_location": first.get("owned_location"),
                "in_next_slot": any(bool(c.get("in_next_slot")) for c in grp),
                "tiers": tiers,
            }
        )

    catalog_empty = not bool(minions_catalog)
    diagnostic: str | None = None
    if catalog_empty:
        diagnostic = (
            "No minion recipes found in catalog (configure local Minecraft mod repo or run with local item data)."
        )
    elif not ranked:
        diagnostic = "No uncrafted minion tiers remain."

    return {
        "unique_crafted": unique_crafted,
        "next_slot_at": next_slot_at,
        "to_next_slot": to_next_slot,
        "slot_craftable_count": slot_craftable_count,
        "slot_total_cost": None,
        "slot_net_buy_cost": None,
        "slot_missing_raw": slot_missing_raw,
        "slot_total_raw": slot_total_raw,
        "slot_npc_coins": slot_npc_coins,
        "slot_picks": slot_picks,
        "candidates": displayed,
        "grouped_chains": grouped_chains,
        "total_candidates": len(ranked),
        "buy_mode": "ironman",
        "top": top,
        "catalog_empty": catalog_empty,
        "diagnostic": diagnostic,
        "stale_sources": [],
        "ironman": True,
    }


def _format_chain_range(chain: dict) -> str:
    action = chain["action"]
    from_r = _int_to_roman(int(chain["from_tier"]))
    to_r = _int_to_roman(int(chain["to_tier"]))
    steps = int(chain["steps_count"])
    if action == "Craft" and int(chain["from_tier"]) == int(chain["to_tier"]):
        return f"Craft {from_r} (+{steps})"
    return f"{action} {from_r} -> {to_r} (+{steps})"


def _format_cheapest_minions_ironman(result: dict, *, flat: bool = False) -> str:
    next_slot_at = result.get("next_slot_at")
    to_next = int(result.get("to_next_slot") or 0)
    slot_label = (
        f"next slot at {next_slot_at} ({to_next} crafts needed)"
        if next_slot_at is not None
        else "max slot threshold reached"
    )
    lines = [
        f"Cheapest Minion Crafts [IRONMAN] (unique crafted: {result.get('unique_crafted', 0)}, {slot_label}, raw mats after Sacks/Storage/Chests)"
    ]
    if result.get("mode_warning"):
        lines.append(f"[!] {result['mode_warning']}")

    if result.get("diagnostic"):
        lines.append(result["diagnostic"])
        return "\n".join(lines)

    if to_next > 0:
        covered = result.get("slot_craftable_count", 0)
        suffix = f" ({covered}/{to_next} craftable)" if covered < to_next else ""
        lines.append(
            f"Next {to_next} crafts{suffix}: Need {int(result.get('slot_missing_raw') or 0):,} raw mats "
            f"(of {int(result.get('slot_total_raw') or 0):,} total) | NPC Coins: {_fmt_coins_zero(result.get('slot_npc_coins'))}"
        )

    cands = result.get("candidates") or []
    total_cands = result.get("total_candidates", len(cands))
    if not flat:
        chains = result.get("grouped_chains") or []
        lines.append(
            f"Grouped Minion Chains ({len(chains)} chains across {len(cands)} of {total_cands} tiers, *=in next slot):"
        )
        label_w = max((len(str(c["label"])) for c in chains), default=15)
        action_strs = [_format_chain_range(c) for c in chains]
        act_w = max((len(s) for s in action_strs), default=16)
        for chain, act_s in zip(chains, action_strs):
            mark = "*" if chain.get("in_next_slot") else " "
            miss_n = int(chain.get("total_missing_raw") or 0)
            tot_n = int(chain.get("total_raw") or 0)
            need_s = "[READY]" if miss_n == 0 else f"Need {miss_n:,} raw"
            npc_s = _fmt_coins_zero(chain.get("total_npc_coins"))
            unlock_s = str(chain.get("unlock_status") or "OK")
            have_s = str(chain.get("owned_location") or "-")
            lines.append(
                f"  {mark} {chain['label']:<{label_w}} | {act_s:<{act_w}} | "
                f"{need_s:<15} (Total: {tot_n:,}) | NPC: {npc_s:<7} | Unlock: {unlock_s} | Have: {have_s}"
            )
        if total_cands > len(cands):
            lines.append(
                f"  ... ({total_cands - len(cands)} more tiers; use --top {total_cands} to view all)"
            )
        return "\n".join(lines)

    lines.append(f"Ranked Minion Tiers ({len(cands)} shown of {total_cands}):")
    lines.append(
        f"  {'Minion':<24} {'Tier':>4} {'Need Raw':>10} {'Total Raw':>10} {'NPC':>8} {'Slot':>4}  {'Unlock':<26}  Missing Raw Materials"
    )
    for cand in cands:
        mats = (
            "[READY]"
            if cand["ready_to_craft"]
            else sb_ironman.format_material_summary(cand["missing_materials"], max_items=3)
        )
        if len(mats) > 40:
            mats = mats[:37] + "..."
        slot_mark = "*" if cand.get("in_next_slot") else ""
        name = cand["name"]
        if len(name) > 24:
            name = name[:21] + "..."
        unlock_s = str(cand.get("unlock_status") or "OK")
        if len(unlock_s) > 26:
            unlock_s = unlock_s[:23] + "..."
        lines.append(
            f"  {name:<24} {cand['tier']:>4} "
            f"{cand['missing_raw_count']:>10,} "
            f"{cand['raw_total_count']:>10,} "
            f"{_fmt_coins_zero(cand.get('npc_coins')):>8} "
            f"{slot_mark:>4}  {unlock_s:<26}  {mats}"
        )
    if total_cands > len(cands):
        lines.append(
            f"  ... ({total_cands - len(cands)} more; use --top {total_cands} to view all)"
        )
    return "\n".join(lines)


def format_cheapest_minions(result: dict, *, flat: bool = False) -> str:
    """Format compute_cheapest_minions output as compact grouped chains (default) or flat per-tier table."""
    if result.get("ironman"):
        return _format_cheapest_minions_ironman(result, flat=flat)
    next_slot_at = result.get("next_slot_at")
    to_next = int(result.get("to_next_slot") or 0)
    slot_label = (
        f"next slot at {next_slot_at} ({to_next} crafts needed)"
        if next_slot_at is not None
        else "max slot threshold reached"
    )
    lines = [
        f"Cheapest Minion Crafts (unique crafted: {result.get('unique_crafted', 0)}, {slot_label}, buy_mode={result.get('buy_mode', 'instant')})"
    ]
    if result.get("stale_sources"):
        lines.append(
            f"[!] Stale price cache fallback used for: {', '.join(result['stale_sources'])}"
        )

    if result.get("diagnostic"):
        lines.append(result["diagnostic"])
        return "\n".join(lines)

    if to_next > 0:
        covered = result.get("slot_craftable_count", 0)
        total_cost = sb_prices.fmt_coins(result.get("slot_total_cost"))
        net_buy = _fmt_coins_zero(result.get("slot_net_buy_cost"))
        suffix = f" ({covered}/{to_next} craftable)" if covered < to_next else ""
        lines.append(
            f"Total cost for next {to_next} crafts{suffix}: Value {total_cost} | Need Buy {net_buy}"
        )

    cands = result.get("candidates") or []
    total_cands = result.get("total_candidates", len(cands))
    if not flat:
        chains = result.get("grouped_chains") or _build_grouped_minion_chains(cands)
        lines.append(
            f"Grouped Minion Chains ({len(chains)} chains across {len(cands)} of {total_cands} tiers, *=in next slot):"
        )
        label_w = max((len(str(c["label"])) for c in chains), default=15)
        action_strs = [_format_chain_range(c) for c in chains]
        act_w = max((len(s) for s in action_strs), default=16)
        for chain, act_s in zip(chains, action_strs):
            mark = "*" if chain.get("in_next_slot") else " "
            val_s = sb_prices.fmt_coins(chain.get("total_value"))
            buy_s = _fmt_coins_zero(chain.get("total_net_buy"))
            unlock_s = str(chain.get("unlock_status") or "OK")
            have_s = str(chain.get("owned_location") or "-")
            lines.append(
                f"  {mark} {chain['label']:<{label_w}} | {act_s:<{act_w}} | "
                f"Value: {val_s:<7} | Need Buy: {buy_s:<7} | Unlock: {unlock_s} | Have: {have_s}"
            )
        if total_cands > len(cands):
            lines.append(
                f"  ... ({total_cands - len(cands)} more tiers; use --top {total_cands} to view all)"
            )
        return "\n".join(lines)

    lines.append(f"Ranked Minion Tiers ({len(cands)} shown of {total_cands}):")
    lines.append(
        f"  {'Minion':<24} {'Tier':>4} {'Step Cost':>10} {'Need Buy':>10} {'Cum Cost':>10} {'Slot':>4}  {'Unlock':<30}  Materials"
    )
    for cand in cands:
        mats = ", ".join(f"{qty}x {item_id}" for item_id, qty in cand["inputs"])
        if len(mats) > 40:
            mats = mats[:37] + "..."
        slot_mark = "*" if cand.get("in_next_slot") else ""
        name = cand["name"]
        if len(name) > 24:
            name = name[:21] + "..."
        unlock_s = str(cand.get("unlock_status") or "OK")
        if len(unlock_s) > 30:
            unlock_s = unlock_s[:27] + "..."
        lines.append(
            f"  {name:<24} {cand['tier']:>4} "
            f"{sb_prices.fmt_coins(cand['step_cost']):>10} "
            f"{_fmt_coins_zero(cand.get('net_buy_cost')):>10} "
            f"{sb_prices.fmt_coins(cand['cumulative_cost']):>10} "
            f"{slot_mark:>4}  {unlock_s:<30}  {mats}"
        )
    if total_cands > len(cands):
        lines.append(
            f"  ... ({total_cands - len(cands)} more; use --top {total_cands} to view all)"
        )
    return "\n".join(lines)


def quick_forge_reduction(level: int) -> float:
    """Return official SkyBlock Quick Forge duration reduction fraction (0.0 to 0.30)."""
    lvl = int(level or 0)
    if lvl <= 0:
        return 0.0
    if lvl >= 20:
        return 0.30
    return (10.0 + 0.5 * lvl) / 100.0


def compute_forge_profit(
    detail: dict,
    catalog: dict,
    prices: sb_prices.MarketPrices,
    *,
    buy_mode: str = "instant",
    sell_mode: str = "offer",
    min_profit: float = 0.0,
    max_hours: float = 0.0,
    all_tiers: bool = False,
    min_listings: int = 1,
    ironman: bool = False,
    island_chests: list[dict] | None = None,
    volume_map: dict[str, dict] | None = None,
    allow_volume_network: bool = False,
    refresh_volume: bool = False,
    volume_cache_path: Path | None = None,
) -> dict:
    """Rank Forge recipes by after-tax coins/hour (or Ironman raw materials) adjusted for Quick Forge."""
    hotm = detail.get("hotm") or {}
    hotm_tier = int(hotm.get("tier") or 0)
    nodes = hotm.get("nodes") or {}
    qf_level = int(nodes.get("forge_time") or nodes.get("quick_forge") or 0)
    reduction = quick_forge_reduction(qf_level)
    unlocked_slots = sb_sync.FORGE_SLOTS_BY_HOTM.get(
        hotm_tier, 7 if hotm_tier >= 7 else 0
    )
    eff_min_listings = max(1, int(min_listings or 1))

    forge_catalog = (catalog or {}).get("forge") or []
    if ironman:
        return _compute_forge_ironman(
            detail=detail,
            catalog=catalog,
            forge_catalog=forge_catalog,
            hotm_tier=hotm_tier,
            qf_level=qf_level,
            reduction=reduction,
            unlocked_slots=unlocked_slots,
            max_hours=max_hours,
            all_tiers=all_tiers,
            island_chests=island_chests,
        )

    recipes: list[dict] = []
    excluded_no_ah_count = 0
    excluded_low_liq_count = 0

    for rec in forge_catalog:
        if not isinstance(rec, dict):
            continue
        hotm_req = rec.get("hotm_req")
        if not all_tiers and hotm_req is not None and int(hotm_req) > hotm_tier:
            continue
        duration = int(rec.get("duration") or 0)
        if duration <= 0:
            continue
        adj_seconds = duration * (1.0 - reduction)
        adj_hours = adj_seconds / 3600.0
        if max_hours and max_hours > 0 and adj_hours > max_hours:
            continue

        inputs = list(rec.get("inputs") or [])
        input_cost = _price_inputs(inputs, prices, buy_mode)
        if input_cost is None:
            continue

        output_id = str(rec.get("output_id") or "")
        count = int(rec.get("count") or 1)
        unit_sell, sell_source = prices.sell_price(
            output_id, mode=sell_mode, apply_tax=True, allow_est=False
        )
        if unit_sell is None:
            if output_id in prices.ah_est:
                excluded_no_ah_count += 1
            continue

        ah_count: int | None = None
        low_liq = False
        if sell_source == "ah":
            stats = prices.ah_stats(output_id)
            ah_count = stats["count"] if stats else 0
            if ah_count < eff_min_listings:
                excluded_low_liq_count += 1
                continue
            low_liq, _liq_reason = prices.is_low_liquidity_ah(output_id)

        sell_value = float(unit_sell) * count
        net_profit = sell_value - input_cost
        if net_profit < min_profit:
            continue

        profit_per_hour = net_profit / adj_hours
        recipes.append(
            {
                "output_id": output_id,
                "name": str(rec.get("name") or output_id),
                "count": count,
                "hotm_req": int(hotm_req) if hotm_req is not None else None,
                "base_duration": duration,
                "adj_duration": adj_seconds,
                "base_hours": duration / 3600.0,
                "adj_hours": adj_hours,
                "input_cost": input_cost,
                "sell_value": sell_value,
                "sell_source": sell_source,
                "ah_count": ah_count,
                "low_liquidity": low_liq,
                "net_profit": net_profit,
                "profit_per_hour": profit_per_hour,
                "all_slots_profit_per_hour": profit_per_hour * unlocked_slots,
                "inputs": inputs,
            }
        )

    recipes.sort(key=lambda r: (-r["profit_per_hour"], -r["net_profit"], r["output_id"]))

    vol_items = [
        (
            r["output_id"],
            r["sell_source"] == "bazaar",
            (prices.bazaar.get(r["output_id"]) or {}).get("quick_status")
            if r["sell_source"] == "bazaar"
            else None,
            r["ah_count"] if r["sell_source"] == "ah" else None,
        )
        for r in recipes
    ]
    resolved_vols = sb_volume.resolve_items_volume_map(
        vol_items,
        volume_map=volume_map,
        allow_network=allow_volume_network,
        refresh=refresh_volume,
        max_network_items=30,
        cache_path=volume_cache_path,
    )
    for rec in recipes:
        vol = resolved_vols.get(rec["output_id"]) or sb_volume.normalize_volume_entry(
            None,
            item_id=rec["output_id"],
            is_bazaar=(rec["sell_source"] == "bazaar"),
            active_listings=rec["ah_count"] if rec["sell_source"] == "ah" else None,
        )
        tier = str(vol.get("demand_tier") or "UNKNOWN")
        hts = bool(vol.get("hard_to_sell"))
        rec["volume"] = vol
        rec["demand_tier"] = tier
        rec["hard_to_sell"] = hts
        rec["days_of_supply"] = vol.get("days_of_supply")
        if tier != "UNKNOWN":
            rec["low_liquidity"] = (tier in ("LOW", "ILLIQUID")) or hts

    catalog_empty = not bool(forge_catalog)
    diagnostic: str | None = None
    if catalog_empty:
        diagnostic = (
            "No Forge recipes found in catalog (configure local Minecraft mod repo or run with local item data)."
        )
    elif not recipes:
        diagnostic = "No Forge recipes matched your current HOTM/profit/time filters."

    return {
        "hotm_tier": hotm_tier,
        "quick_forge_level": qf_level,
        "quick_forge_reduction": reduction,
        "unlocked_slots": unlocked_slots,
        "buy_mode": buy_mode,
        "sell_mode": sell_mode,
        "min_profit": float(min_profit),
        "max_hours": float(max_hours),
        "all_tiers": bool(all_tiers),
        "min_listings": eff_min_listings,
        "excluded_no_ah_count": excluded_no_ah_count,
        "excluded_low_liq_count": excluded_low_liq_count,
        "recipes": recipes,
        "catalog_empty": catalog_empty,
        "diagnostic": diagnostic,
        "stale_sources": list(prices.stale_sources),
        "ironman": False,
    }


def _compute_forge_ironman(
    *,
    detail: dict,
    catalog: dict,
    forge_catalog: list,
    hotm_tier: int,
    qf_level: int,
    reduction: float,
    unlocked_slots: int,
    max_hours: float,
    all_tiers: bool,
    island_chests: list[dict] | None,
) -> dict:
    owned_pool = sb_ironman.build_owned_pool(detail, island_chests=island_chests)
    recipes_index = sb_ironman.index_catalog_recipes(catalog)
    recipes: list[dict] = []

    for rec in forge_catalog:
        if not isinstance(rec, dict):
            continue
        hotm_req = rec.get("hotm_req")
        if not all_tiers and hotm_req is not None and int(hotm_req) > hotm_tier:
            continue
        duration = int(rec.get("duration") or 0)
        if duration <= 0:
            continue
        adj_seconds = duration * (1.0 - reduction)
        adj_hours = adj_seconds / 3600.0
        if max_hours and max_hours > 0 and adj_hours > max_hours:
            continue

        inputs = list(rec.get("inputs") or [])
        flat = sb_ironman.flatten_inputs_to_raw_materials(
            inputs,
            catalog,
            owned_pool=owned_pool,
            recipes_index=recipes_index,
            pool_is_normalized=True,
        )
        output_id = str(rec.get("output_id") or "")
        count = int(rec.get("count") or 1)
        recipes.append(
            {
                "output_id": output_id,
                "name": str(rec.get("name") or output_id),
                "count": count,
                "hotm_req": int(hotm_req) if hotm_req is not None else None,
                "base_duration": duration,
                "adj_duration": adj_seconds,
                "base_hours": duration / 3600.0,
                "adj_hours": adj_hours,
                "inputs": inputs,
                "raw_materials": flat["raw_materials"],
                "missing_materials": flat["missing_materials"],
                "npc_coins": flat["missing_npc_coins"],
                "ready_to_craft": flat["ready_to_craft"],
                "total_raw_count": sum(flat["raw_materials"].values()),
                "total_missing_count": flat["total_missing_count"],
                "input_cost": None,
                "sell_value": None,
                "net_profit": None,
                "profit_per_hour": None,
                "all_slots_profit_per_hour": None,
            }
        )

    recipes.sort(
        key=lambda r: (
            not r["ready_to_craft"],
            r["total_missing_count"],
            r["npc_coins"],
            r["adj_hours"],
            r["output_id"],
        )
    )
    catalog_empty = not bool(forge_catalog)
    diagnostic: str | None = None
    if catalog_empty:
        diagnostic = (
            "No Forge recipes found in catalog (configure local Minecraft mod repo or run with local item data)."
        )
    elif not recipes:
        diagnostic = "No Forge recipes matched your current HOTM/time filters."

    return {
        "hotm_tier": hotm_tier,
        "quick_forge_level": qf_level,
        "quick_forge_reduction": reduction,
        "unlocked_slots": unlocked_slots,
        "buy_mode": "ironman",
        "sell_mode": "ironman",
        "min_profit": 0.0,
        "max_hours": float(max_hours),
        "all_tiers": bool(all_tiers),
        "min_listings": 0,
        "excluded_no_ah_count": 0,
        "excluded_low_liq_count": 0,
        "recipes": recipes,
        "catalog_empty": catalog_empty,
        "diagnostic": diagnostic,
        "stale_sources": [],
        "ironman": True,
        "ironman_banner": "AH/BZ flipping disabled on Ironman",
    }


def _format_forge_market(rec: dict) -> str:
    src = rec.get("sell_source") or ""
    mark = "!" if rec.get("low_liquidity") else ""
    if src == "bazaar":
        return f"bz{mark}"
    if src == "ah":
        cnt = rec.get("ah_count")
        return f"ah({cnt}){mark}" if cnt is not None else f"ah{mark}"
    return src or "-"


def _format_forge_ironman(result: dict, top: int = 15) -> str:
    slots = int(result.get("unlocked_slots") or 0)
    qf_lvl = int(result.get("quick_forge_level") or 0)
    red_pct = float(result.get("quick_forge_reduction") or 0.0) * 100.0
    lines = [
        "=== Ironman Forge Recipe & Raw Materials Breakdown ===",
        f"[IRONMAN] {result.get('ironman_banner') or 'AH/BZ flipping disabled on Ironman'} — showing raw base mats & Quick Forge durations.",
    ]
    if result.get("mode_warning"):
        lines.append(f"[!] {result['mode_warning']}")
    lines.append(
        f"HOTM {result.get('hotm_tier', 0)} | Slots: {slots} | Quick Forge Lv {qf_lvl} (-{red_pct:.1f}%)"
    )

    if result.get("diagnostic"):
        lines.append(result["diagnostic"])
        return "\n".join(lines)

    recipes = result.get("recipes") or []
    shown = recipes[:top] if top and top > 0 else recipes
    lines.append(f"Forge Recipes ({len(shown)} shown of {len(recipes)}):")
    lines.append(
        f"  {'Item':<26} {'HOTM':>4} {'Time':>7} {'Status':<16}  Raw Base Materials (Missing / Total)"
    )
    for rec in shown:
        name = rec["name"]
        if len(name) > 26:
            name = name[:23] + "..."
        req_str = f"T{rec['hotm_req']}" if rec.get("hotm_req") is not None else "-"
        status = (
            "[READY]"
            if rec["ready_to_craft"]
            else f"need {rec['total_missing_count']:,}"
        )
        mats_s = (
            sb_ironman.format_material_summary(
                rec["raw_materials"], max_items=4, npc_coins=rec["npc_coins"]
            )
            if rec["ready_to_craft"]
            else sb_ironman.format_material_summary(
                rec["missing_materials"], max_items=4, npc_coins=rec["npc_coins"]
            )
            + f" (total raw: {rec['total_raw_count']:,})"
        )
        lines.append(
            f"  {name:<26} {req_str:>4} {rec['adj_hours']:>6.2f}h {status:<16}  {mats_s}"
        )
    if len(recipes) > len(shown):
        lines.append(
            f"  ... ({len(recipes) - len(shown)} more; use --top {len(recipes)} to view all)"
        )
    return "\n".join(lines)


def format_forge_profit(result: dict, top: int = 15) -> str:
    """Format compute_forge_profit output as a scannable CLI report."""
    if result.get("ironman"):
        return _format_forge_ironman(result, top=top)
    slots = int(result.get("unlocked_slots") or 0)
    qf_lvl = int(result.get("quick_forge_level") or 0)
    red_pct = float(result.get("quick_forge_reduction") or 0.0) * 100.0
    lines = [
        f"Forge Profit Rankings (HOTM {result.get('hotm_tier', 0)}, slots: {slots}, "
        f"Quick Forge Lv {qf_lvl} [-{red_pct:.1f}%], buy={result.get('buy_mode', 'instant')}, "
        f"sell={result.get('sell_mode', 'offer')}, min_listings={result.get('min_listings', 1)})"
    ]
    if result.get("stale_sources"):
        lines.append(
            f"[!] Stale price cache fallback used for: {', '.join(result['stale_sources'])}"
        )

    if result.get("diagnostic"):
        lines.append(result["diagnostic"])
        return "\n".join(lines)

    recipes = result.get("recipes") or []
    shown = recipes[:top] if top and top > 0 else recipes
    lines.append(f"Profitable Recipes ({len(shown)} shown of {len(recipes)}):")
    lines.append(
        f"  {'Item':<26} {'HOTM':>4} {'Time':>7} {'Cost':>10} {'Net':>10} {'Profit/hr':>10} {'All-Slots/hr':>12} {'Market':>9}  {'Sold(1d/7d/30d)'}"
    )
    any_low_liq = False
    for rec in shown:
        name = rec["name"]
        if len(name) > 26:
            name = name[:23] + "..."
        req_str = f"T{rec['hotm_req']}" if rec.get("hotm_req") is not None else "-"
        mkt_str = _format_forge_market(rec)
        vol_str = sb_volume.format_volume_compact(rec.get("volume") or {})
        if rec.get("low_liquidity"):
            any_low_liq = True
        lines.append(
            f"  {name:<26} {req_str:>4} {rec['adj_hours']:>6.2f}h "
            f"{sb_prices.fmt_coins(rec['input_cost']):>10} "
            f"{sb_prices.fmt_coins(rec['net_profit']):>10} "
            f"{sb_prices.fmt_coins(rec['profit_per_hour']):>10} "
            f"{sb_prices.fmt_coins(rec['all_slots_profit_per_hour']):>12} "
            f"{mkt_str:>9}  {vol_str}"
        )
    if len(recipes) > len(shown):
        lines.append(f"  ... ({len(recipes) - len(shown)} more; use --top {len(recipes)} to view all)")
    if any_low_liq:
        lines.append(
            "[!] Market ending with '!' = [LOW-DEMAND] / [ILLIQUID] / [HARD-TO-SELL] (or [LOW-LIQ] fallback when volume unavailable); pass --min-listings 2 to hide single-listing AH outputs (AH only)."
        )
    no_ah = int(result.get("excluded_no_ah_count") or 0)
    low_excl = int(result.get("excluded_low_liq_count") or 0)
    if no_ah > 0 or low_excl > 0:
        notes = []
        if no_ah > 0:
            notes.append(f"{no_ah} with 0 active AH listings")
        if low_excl > 0:
            notes.append(f"{low_excl} below min-listings={result.get('min_listings', 1)}")
        lines.append(f"(Excluded AH outputs: {', '.join(notes)})")
    return "\n".join(lines)


def _normalize_enigma_coord(raw: object) -> str | None:
    parts = [p.strip() for p in re.split(r"[,:]", str(raw or "")) if p.strip()]
    if len(parts) != 3:
        return None
    return ":".join(parts)


def _strip_accents(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")


def _normalize_zone_key(text: str) -> str:
    cleaned = _strip_accents(str(text or "").strip().lower())
    return re.sub(r"[^a-z0-9]+", " ", cleaned).strip()


def _zone_matches(area_needle: str | None, candidate: str) -> bool:
    if not area_needle:
        return True
    norm_needle = _normalize_zone_key(area_needle)
    if not norm_needle:
        return True
    norm_cand = _normalize_zone_key(candidate)
    if norm_needle in norm_cand:
        return True
    return norm_needle.replace(" ", "") in norm_cand.replace(" ", "")


def _normalize_soul_slug(text: str) -> str:
    cleaned = _strip_accents(str(text or "").strip()).replace("'", "")
    return re.sub(r"[^A-Za-z0-9]+", "_", cleaned).strip("_").upper()


def _soul_alnum_key(text: str) -> str:
    cleaned = _strip_accents(str(text or "").strip())
    return re.sub(r"[^A-Za-z0-9]+", "", cleaned).upper()


def read_skyblocker_enigma_souls(
    instance_dir: Path | None, profile_name: str
) -> set[str]:
    """Read Skyblocker found_enigma_souls.json read-only and normalize coords to x:y:z."""
    if instance_dir is None:
        return set()
    target = str(profile_name or "").strip()
    if not target:
        return set()

    path = Path(instance_dir) / "config" / "skyblocker" / "found_enigma_souls.json"
    data, err = mc_local._read_json_readonly(path)
    if err or not isinstance(data, dict):
        return set()

    candidate_keys = {target.lower(), target[::-1].lower()}
    coords: set[str] = set()
    for key, entries in data.items():
        if str(key).strip().lower() not in candidate_keys:
            continue
        if not isinstance(entries, list):
            continue
        for raw in entries:
            norm = _normalize_enigma_coord(raw)
            if norm is not None:
                coords.add(norm)
    return coords


_RIFT_STATUS_MARKERS: dict[str, str] = {
    "done": "[x]",
    "in_progress": "[~]",
    "todo": "[ ]",
    "unknown": "[?]",
}

_NUMERIC_COORD_PART_RE = re.compile(r"^-?\d+(?:\.\d+)?$")


def _parse_numeric_coord(raw: object) -> str | None:
    parts = [p.strip() for p in re.split(r"[,:]", str(raw or "")) if p.strip()]
    if len(parts) != 3:
        return None
    if not all(_NUMERIC_COORD_PART_RE.match(p) for p in parts):
        return None
    return ":".join(parts)


def _is_soul_override_done(overrides: dict | None, name: str, pos: str) -> bool:
    if not isinstance(overrides, dict):
        return False
    candidates: list[tuple[str, str]] = []
    norm_name = sb_rift_state.normalize_soul_key(name)
    if norm_name:
        candidates.append(("soul", norm_name))
    norm_pos = _normalize_enigma_coord(pos)
    if norm_pos:
        candidates.append(("soul", norm_pos))
    raw_name = str(name or "").strip()
    if raw_name:
        candidates.append(("soul", raw_name))
        candidates.append(("soul", raw_name.lower()))
    for key in candidates:
        entry = overrides.get(key)
        if isinstance(entry, dict):
            if str(entry.get("status") or "").strip().lower() == "done":
                return True
        elif isinstance(entry, str):
            if entry.strip().lower() == "done":
                return True
    return False


def compute_rift_checklist(
    detail: dict | None,
    enigma_catalog: dict,
    skyblocker_coords: set[str],
    *,
    area: str | None = None,
    rift_guide: dict | None = None,
    soul_guides: dict[str, dict] | None = None,
    rift_accessories: list[dict] | None = None,
    overrides: dict | None = None,
) -> dict:
    """Merge Hypixel API Rift state, Enigma Soul coords, Wiki guides, and Rift Guide tasks."""
    api_loaded = isinstance(detail, dict) and isinstance(detail.get("rift"), dict)
    rift = (detail.get("rift") if api_loaded else {}) or {}

    secured_trophies: list[str] = []
    for entry in rift.get("secured_trophies") or []:
        if isinstance(entry, dict):
            trophy_type = str(entry.get("type") or "").strip()
        elif isinstance(entry, str):
            trophy_type = entry.strip()
        else:
            trophy_type = str(entry or "").strip()
        if trophy_type:
            secured_trophies.append(trophy_type)

    found_souls_api = [str(s) for s in (rift.get("found_souls") or []) if s]
    api_slugs = {
        slug: raw
        for raw in found_souls_api
        if (slug := _normalize_soul_slug(raw))
    }
    api_alnums = {
        alnum: raw
        for raw in found_souls_api
        if (alnum := _soul_alnum_key(raw))
    }
    matched_api_raw: set[str] = set()

    norm_coords = {
        norm
        for raw in (skyblocker_coords or ())
        if (norm := _normalize_enigma_coord(raw)) is not None
    }

    areas_raw = (enigma_catalog or {}).get("areas") or {}
    area_needle = str(area).strip() if area and str(area).strip() else None

    total_souls = 0
    total_found = 0
    filtered_souls = 0
    filtered_found = 0
    all_areas_out: list[dict] = []
    areas_out: list[dict] = []

    for area_name, soul_entries in areas_raw.items():
        area_str = str(area_name)
        souls: list[dict] = []
        found_list: list[dict] = []
        missing_list: list[dict] = []

        for entry in soul_entries or []:
            if not isinstance(entry, dict):
                continue
            name = str(entry.get("name") or "").strip()
            raw_pos = entry.get("position")
            pos = _normalize_enigma_coord(raw_pos) or str(raw_pos or "").strip()

            api_raw = api_slugs.get(_normalize_soul_slug(name)) or api_alnums.get(
                _soul_alnum_key(name)
            )
            matched_api = api_raw is not None
            if api_raw is not None:
                matched_api_raw.add(api_raw)
            matched_skyblocker = pos in norm_coords
            matched_manual = _is_soul_override_done(overrides, name, pos)
            is_found = matched_api or matched_skyblocker or matched_manual
            sources = [
                src
                for src, ok in (("api", matched_api), ("skyblocker", matched_skyblocker))
                if ok
            ]
            if not sources and matched_manual:
                sources = ["manual"]

            guide_text = sb_rift_state.lookup_enigma_soul_guide(soul_guides, name, pos)

            soul_rec = {
                "name": name,
                "position": pos,
                "found": is_found,
                "matched_api": matched_api,
                "matched_skyblocker": matched_skyblocker,
                "matched_manual": bool(matched_manual and not (matched_api or matched_skyblocker)),
                "sources": sources,
                "guide": guide_text,
            }
            souls.append(soul_rec)
            total_souls += 1
            if is_found:
                total_found += 1
                found_list.append(soul_rec)
            else:
                missing_list.append(soul_rec)

        area_rec = {
            "area": area_str,
            "total": len(souls),
            "found_count": len(found_list),
            "missing_count": len(missing_list),
            "found_souls": found_list,
            "missing_souls": missing_list,
            "souls": souls,
        }
        all_areas_out.append(area_rec)

        if _zone_matches(area_needle, area_str):
            filtered_souls += len(souls)
            filtered_found += len(found_list)
            areas_out.append(area_rec)

    evaluated_zones = sb_rift_state.evaluate_rift_guide(
        detail,
        rift_guide,
        enigma_areas=all_areas_out,
        rift_accessories=rift_accessories,
        overrides=overrides,
    )
    guide_zones = [
        z
        for z in evaluated_zones
        if _zone_matches(area_needle, str(z.get("zone") or ""))
        or _zone_matches(area_needle, str(z.get("display_zone") or ""))
    ]

    api_enigma_souls = int(rift.get("enigma_souls") or len(found_souls_api))
    unresolved_api_souls = max(0, api_enigma_souls - total_found)
    unmatched_api_souls = [s for s in found_souls_api if s not in matched_api_raw]
    return {
        "api_loaded": api_loaded,
        "timecharms": int(rift.get("timecharms") or 0),
        "secured_trophies": secured_trophies,
        "api_enigma_souls": api_enigma_souls,
        "bought_cloak": bool(rift.get("bought_cloak", False)),
        "motes": int(rift.get("motes") or 0),
        "lifetime_motes": int(rift.get("lifetime_motes") or 0),
        "visits": int(rift.get("visits") or 0),
        "montezuma_cats": int(rift.get("montezuma_cats") or 0),
        "montezuma_unlocked": bool(rift.get("montezuma_unlocked", False)),
        "total_souls": total_souls,
        "total_found": total_found,
        "total_missing": total_souls - total_found,
        "filtered_souls": filtered_souls,
        "filtered_found": filtered_found,
        "filtered_missing": filtered_souls - filtered_found,
        "area_filter": area,
        "areas": areas_out,
        "guide_zones": guide_zones,
        "unmatched_api_souls": unmatched_api_souls,
        "unresolved_api_souls": unresolved_api_souls,
        "catalog_empty": not bool(areas_raw),
    }


def format_rift_checklist(
    result: dict, show_found: bool = False, show_guides: bool = False
) -> str:
    """Format compute_rift_checklist output as a scannable CLI checklist."""
    header = (
        f"Rift Enigma Soul Checklist (found: {result['total_found']}/{result['total_souls']}, "
        f"missing: {result['total_missing']})"
    )
    if result.get("area_filter"):
        header += (
            f" | area~={result['area_filter']!r} "
            f"({result['filtered_found']}/{result['filtered_souls']})"
        )
    lines = [header]

    if not result.get("api_loaded"):
        lines.append(
            "[!] API Rift progress not loaded (missing profile_detail.json); "
            "showing local Skyblocker Enigma Soul coords only."
        )
    else:
        cloak = "Yes" if result.get("bought_cloak") else "No"
        mont = "Unlocked" if result.get("montezuma_unlocked") else "Locked"
        lines.append(
            f"Summary: Timecharms: {result.get('timecharms', 0)} | "
            f"Enigma Cloak: {cloak} | "
            f"Montezuma: {mont} ({result.get('montezuma_cats', 0)} cats) | "
            f"API Souls: {result.get('api_enigma_souls', 0)} | "
            f"Motes: {result.get('motes', 0):,} (Lifetime: {result.get('lifetime_motes', 0):,}) | "
            f"Visits: {result.get('visits', 0)}"
        )

    secured_trophies = result.get("secured_trophies") or []
    if secured_trophies:
        lines.append(
            f"Secured Timecharms: {', '.join(str(t) for t in secured_trophies)}"
        )

    unresolved = result.get("unresolved_api_souls")
    if unresolved is None:
        unresolved = max(
            0, int(result.get("api_enigma_souls") or 0) - int(result.get("total_found") or 0)
        )
    if unresolved > 0:
        lines.append(
            f"Unresolved API souls: {unresolved} "
            f"(API={result.get('api_enigma_souls', 0)}, Mapped={result.get('total_found', 0)} — "
            "open /riftguide -> Enigma Souls in-game or run 'sb_opt.py rift-mark done <soul_name> --kind soul')"
        )

    has_area_filter = bool(str(result.get("area_filter") or "").strip())
    include_guides = has_area_filter or bool(show_guides)

    areas = result.get("areas") or []
    if result.get("catalog_empty"):
        lines.append("No Enigma Souls catalog loaded.")
    elif not areas:
        lines.append(f"No Rift areas matched filter '{result.get('area_filter')}'.")
    else:
        for area_entry in areas:
            status = (
                " [COMPLETE]"
                if area_entry["missing_count"] == 0
                else f" ({area_entry['missing_count']} missing)"
            )
            lines.append(
                f"  {area_entry['area']} ({area_entry['found_count']}/{area_entry['total']}){status}:"
            )
            for soul in area_entry["missing_souls"]:
                line = f"    [ ] {soul['name']} @ {soul['position']}"
                guide_text = str(soul.get("guide") or "").strip()
                if include_guides and guide_text:
                    line += f" — {guide_text}"
                lines.append(line)
            if show_found:
                for soul in area_entry["found_souls"]:
                    src_str = ", ".join(soul["sources"])
                    lines.append(f"    [x] {soul['name']} @ {soul['position']} ({src_str})")

        if not show_found:
            hidden_found = sum(a["found_count"] for a in areas)
            if hidden_found > 0:
                lines.append(
                    f"({hidden_found} found souls hidden; pass --show-found to show)"
                )

    if has_area_filter and areas:
        missing_coords = [
            pos
            for area_entry in areas
            for soul in area_entry.get("missing_souls") or []
            if (pos := _normalize_enigma_coord(soul.get("position"))) is not None
        ]
        if len(missing_coords) == 1:
            x, y, z = missing_coords[0].split(":")
            lines.append(f"SkyHanni /shnav: /shnav coords {x} {y} {z}")
        elif len(missing_coords) > 1:
            lines.append("SkyHanni /shnavclipboard optimized (copy lines below):")
            lines.extend(missing_coords)

    guide_zones = result.get("guide_zones") or []
    if guide_zones:
        total_guide_tasks = sum(len(z.get("tasks") or []) for z in guide_zones)
        lines.append(
            f"Rift Guide Tasks ({total_guide_tasks} across {len(guide_zones)} "
            f"{'zone' if len(guide_zones) == 1 else 'zones'}):"
        )
        for z in guide_zones:
            tasks = z.get("tasks") or []
            display_zone = z.get("display_zone") or z.get("zone") or ""
            zone_key = z.get("zone") or ""
            task_word = "task" if len(tasks) == 1 else "tasks"
            if has_area_filter:
                lines.append(f"  {display_zone} [{zone_key}] ({len(tasks)} {task_word}):")
                for task in tasks:
                    tid = task.get("id") or ""
                    tname = task.get("name") or ""
                    status = str(task.get("status") or "").strip().lower()
                    marker = _RIFT_STATUS_MARKERS.get(status, "")
                    parts = [p for p in (marker, f"[{tid}]" if tid else "", tname) if p]
                    line = "    " + " ".join(parts)
                    if str(task.get("evidence") or "").strip().lower() == "manual":
                        line += " (manual)"
                    note = str(task.get("note") or "").strip()
                    if note:
                        line += f" ({note})"
                    lines.append(line)
            else:
                if "done_count" in z:
                    total_cnt = int(z.get("total", len(tasks)))
                    lines.append(
                        f"  {display_zone} [{zone_key}]: {int(z['done_count'])}/{total_cnt} done"
                    )
                else:
                    lines.append(f"  {display_zone} [{zone_key}]: {len(tasks)} {task_word}")

    return "\n".join(lines)


def _extract_identity(detail: dict | None, cfg: dict) -> tuple[str, str]:
    meta = (
        detail.get("meta")
        if isinstance(detail, dict) and isinstance(detail.get("meta"), dict)
        else {}
    )
    cfg_dict = cfg if isinstance(cfg, dict) else {}
    uuid = str(meta.get("uuid") or cfg_dict.get("uuid") or "")
    profile_name = str(meta.get("profile_name") or cfg_dict.get("profile_name") or "")
    return uuid, profile_name


def _load_config_dict() -> dict:
    if sb_sync.CONFIG_PATH.exists():
        try:
            raw_cfg = json.loads(
                sb_sync.CONFIG_PATH.read_text(encoding="utf-8", errors="replace")
            )
            if isinstance(raw_cfg, dict):
                return raw_cfg
        except (OSError, json.JSONDecodeError, ValueError):
            return {}
    return {}


_IRONMAN_NO_PRICE_COMMANDS = frozenset(
    {
        "missing-mp",
        "cheapest-minions",
        "forge-profit",
        "cheapest-attributes",
        "shard-plan",
        "cheapest-pets",
        "essence-shop",
        "cheapest-sbxp",
        "garden-roi",
        "greenhouse-plan",
        "greenhouse-layout",
        "garden-plots",
        "hotm-plan",
        "hotf-plan",
        "mining-gear",
        "trophy-fishing",
        "dungeon-plan",
        "slayer-plan",
    }
)


def _load_runtime_context(
    refresh: bool = False,
    *,
    need_prices: bool = True,
    mode_arg: str = "auto",
    command: str | None = None,
) -> tuple[dict | None, dict, sb_prices.MarketPrices, list[dict], Path | None]:
    cfg = _load_config_dict()

    instance_dir = mc_local.get_mc_instance_dir(cfg)
    if not sb_sync.DETAIL_PATH.exists():
        return None, cfg, sb_prices.MarketPrices(), [], instance_dir

    try:
        raw_detail = json.loads(
            sb_sync.DETAIL_PATH.read_text(encoding="utf-8", errors="replace")
        )
    except (OSError, json.JSONDecodeError, ValueError):
        return None, cfg, sb_prices.MarketPrices(), [], instance_dir

    if not isinstance(raw_detail, dict):
        return None, cfg, sb_prices.MarketPrices(), [], instance_dir

    detail = raw_detail
    uuid, profile_name = _extract_identity(detail, cfg)
    island_chests = (
        mc_local.read_skyocean_chests(instance_dir, uuid, profile_name)
        if instance_dir is not None and uuid and profile_name
        else []
    )
    load_prices_now = bool(need_prices)
    if load_prices_now and command in _IRONMAN_NO_PRICE_COMMANDS:
        early_mode, _ = sb_ironman.resolve_profile_mode(detail, mode_arg)
        if early_mode == "ironman":
            load_prices_now = False
    prices = (
        sb_prices.load_market_prices(refresh=refresh)
        if load_prices_now
        else sb_prices.MarketPrices()
    )
    return detail, cfg, prices, island_chests, instance_dir


def _clamp_nonneg_int(val: object) -> int:
    try:
        return max(0, int(val)) if val is not None else 0
    except (TypeError, ValueError):
        return 0


def _extract_hunting_level(detail: dict | None) -> tuple[bool, bool, int]:
    """Return (api_loaded, skills_enabled, hunting_level) from profile detail."""
    if not isinstance(detail, dict) or not isinstance(detail.get("leveling"), dict):
        return False, False, 0
    meta = detail.get("meta") if isinstance(detail.get("meta"), dict) else {}
    vis = meta.get("api_visibility") if isinstance(meta.get("api_visibility"), dict) else {}
    skills_enabled = vis.get("skills", True) is not False
    skills = detail["leveling"].get("skills")
    entry = skills.get("hunting") if isinstance(skills, dict) else None
    if isinstance(entry, dict):
        return True, skills_enabled, _clamp_nonneg_int(entry.get("level"))
    if isinstance(entry, (int, float)):
        return True, skills_enabled, _clamp_nonneg_int(entry)
    return True, skills_enabled, 0


def _build_attribute_chain(
    *,
    shard_id: str,
    bazaar_name: str,
    bazaar_key: str,
    display_name: str,
    rarity: str,
    alignment: str,
    hunting_req: int,
    increments: list[int],
    owned: int,
    syphoned: int,
    unit_price: float | None,
) -> list[dict]:
    """Build marginal +1 SB XP upgrade steps for one attribute with sequential owned deduction."""
    current_level, partial = attribute_level_from_syphoned(syphoned, increments)
    if current_level >= len(increments):
        return []

    owned_rem = owned
    chain: list[dict] = []
    for target_lvl in range(current_level + 1, len(increments) + 1):
        inc = increments[target_lvl - 1]
        needed_shards = max(0, inc - partial) if target_lvl == current_level + 1 else inc
        owned_used = min(owned_rem, needed_shards)
        owned_rem -= owned_used
        buy_shards = needed_shards - owned_used
        if buy_shards == 0:
            step_cost = 0.0
        else:
            if not bazaar_key or unit_price is None:
                break
            step_cost = float(buy_shards) * float(unit_price)
        chain.append(
            {
                "shard_id": shard_id,
                "bazaar_name": bazaar_name,
                "name": display_name,
                "rarity": rarity,
                "alignment": alignment,
                "from_level": target_lvl - 1,
                "to_level": target_lvl,
                "xp": 1,
                "needed_shards": needed_shards,
                "owned_used": owned_used,
                "buy_shards": buy_shards,
                "unit_price": float(unit_price) if unit_price is not None else None,
                "step_cost": step_cost,
                "free": step_cost == 0.0,
                "hunting_req": hunting_req,
            }
        )
    return chain


def _collapse_attribute_steps(steps: list[dict]) -> list[dict]:
    """Aggregate marginal +1 SB XP steps per attribute into a shopping list."""
    by_attr: dict[str, list[dict]] = {}
    for step in steps:
        by_attr.setdefault(step["shard_id"], []).append(step)

    collapsed: list[dict] = []
    for sid, group in by_attr.items():
        first = group[0]
        last = group[-1]
        xp_gain = sum(s["xp"] for s in group)
        buy_shards = sum(s["buy_shards"] for s in group)
        owned_used = sum(s["owned_used"] for s in group)
        total_cost = sum(s["step_cost"] for s in group)
        collapsed.append(
            {
                "shard_id": sid,
                "bazaar_name": first["bazaar_name"],
                "name": first["name"],
                "rarity": first["rarity"],
                "alignment": first["alignment"],
                "from_level": first["from_level"],
                "to_level": last["to_level"],
                "xp": xp_gain,
                "buy_shards": buy_shards,
                "owned_used": owned_used,
                "total_cost": total_cost,
                "avg_cost_per_xp": total_cost / xp_gain if xp_gain > 0 else 0.0,
                "free": total_cost == 0.0,
            }
        )
    collapsed.sort(
        key=lambda c: (c["avg_cost_per_xp"], c["total_cost"], c["name"].lower(), c["shard_id"])
    )
    return collapsed


def compute_cheapest_attributes(
    detail: dict | None,
    shards_catalog: dict,
    user_attributes: dict[str, dict],
    prices: sb_prices.MarketPrices,
    *,
    buy_mode: str = "instant",
    budget: float | None = None,
    alignment: str | None = None,
    include_locked: bool = False,
    top: int | None = None,
    ironman: bool = False,
) -> dict:
    """Rank Hunting Attribute Shard level-ups by marginal coins/XP (or Ironman box/remaining shards)."""
    api_loaded, skills_enabled, hunting_level = _extract_hunting_level(detail)

    norm_user: dict[str, dict] = {}
    for raw_k, raw_v in (user_attributes or {}).items():
        if not isinstance(raw_v, dict):
            continue
        k = str(raw_k).strip().lower().removeprefix("attribute:")
        if k:
            norm_user[k] = raw_v

    levelling_raw = (shards_catalog or {}).get("attribute_levelling") or {}
    levelling: dict[str, list[int]] = {
        str(k).strip().upper(): [int(x) for x in v if int(x) > 0]
        for k, v in levelling_raw.items()
        if isinstance(v, list)
    }
    unconsumable = {
        str(x).strip().upper()
        for x in ((shards_catalog or {}).get("unconsumable_attributes") or [])
        if x
    }
    alignment_filter = str(alignment).strip() if alignment and str(alignment).strip() else None
    alignment_needle = alignment_filter.lower() if alignment_filter else None
    attrs_raw = (shards_catalog or {}).get("attributes") or []

    chains: list[list[dict]] = []
    locked_all: list[dict] = []

    if ironman:
        return _compute_attributes_ironman(
            api_loaded=api_loaded,
            skills_enabled=skills_enabled,
            hunting_level=hunting_level,
            attrs_raw=attrs_raw,
            norm_user=norm_user,
            levelling=levelling,
            unconsumable=unconsumable,
            alignment_filter=alignment_filter,
            alignment_needle=alignment_needle,
            include_locked=include_locked,
            top=top,
        )

    for attr in attrs_raw:
        if not isinstance(attr, dict):
            continue
        shard_id = str(attr.get("shardId") or "").strip()
        shard_key = shard_id.lower()
        bazaar_name = str(attr.get("bazaarName") or "").strip()
        bazaar_key = bazaar_name.upper()
        internal_name = str(attr.get("internalName") or "").strip().upper()

        if (
            (bazaar_key and bazaar_key in unconsumable)
            or (internal_name and internal_name in unconsumable)
            or (shard_key and shard_key.upper() in unconsumable)
        ):
            continue

        attr_alignment = str(attr.get("alignment") or "").strip()
        if alignment_needle is not None and attr_alignment.lower() != alignment_needle:
            continue

        rarity = str(attr.get("rarity") or "COMMON").strip().upper()
        increments = levelling.get(rarity) or []
        if not increments:
            continue

        display_name = str(
            attr.get("displayName") or attr.get("abilityName") or shard_id or bazaar_name
        ).strip()
        u_entry = norm_user.get(shard_key) or {}
        owned = _clamp_nonneg_int(u_entry.get("owned"))
        syphoned = _clamp_nonneg_int(u_entry.get("syphoned"))
        unit_price, _ = (
            prices.buy_price(bazaar_key, mode=buy_mode) if bazaar_key else (None, "missing")
        )
        hunting_req = HUNTING_REQ_BY_RARITY.get(rarity, 0)

        chain = _build_attribute_chain(
            shard_id=shard_id,
            bazaar_name=bazaar_name,
            bazaar_key=bazaar_key,
            display_name=display_name,
            rarity=rarity,
            alignment=attr_alignment,
            hunting_req=hunting_req,
            increments=increments,
            owned=owned,
            syphoned=syphoned,
            unit_price=unit_price,
        )
        if not chain:
            continue

        if hunting_level < hunting_req:
            locked_all.append(chain[0])
        else:
            chains.append(chain)

    heap: list[tuple[float, str, str, int, int]] = []
    for chain_idx, chain in enumerate(chains):
        first = chain[0]
        heapq.heappush(
            heap,
            (first["step_cost"], first["name"].lower(), first["shard_id"], chain_idx, 0),
        )

    picked_steps: list[dict] = []
    spent = 0.0
    while heap:
        cost, _name, _sid, chain_idx, pos = heap[0]
        if budget is not None and spent + cost > budget:
            break
        heapq.heappop(heap)
        step = chains[chain_idx][pos]
        picked_steps.append(step)
        spent += cost
        nxt_pos = pos + 1
        if nxt_pos < len(chains[chain_idx]):
            nxt = chains[chain_idx][nxt_pos]
            heapq.heappush(
                heap,
                (nxt["step_cost"], nxt["name"].lower(), nxt["shard_id"], chain_idx, nxt_pos),
            )

    locked_all.sort(
        key=lambda c: (c["step_cost"], c["hunting_req"], c["name"].lower(), c["shard_id"])
    )

    total_xp = sum(s["xp"] for s in picked_steps)
    total_cost = sum(s["step_cost"] for s in picked_steps)

    if budget is not None:
        all_collapsed = _collapse_attribute_steps(picked_steps)
        shopping_list = (
            all_collapsed[:top] if top is not None and top > 0 else all_collapsed
        )
        steps_out = picked_steps
        total_attributes = len(all_collapsed)
    else:
        shopping_list = []
        steps_out = picked_steps[:top] if top is not None and top > 0 else picked_steps
        total_attributes = len({s["shard_id"] for s in picked_steps})

    return {
        "api_loaded": api_loaded,
        "skills_enabled": skills_enabled,
        "hunting_level": hunting_level,
        "buy_mode": buy_mode,
        "budget": budget,
        "alignment": alignment_filter,
        "include_locked": include_locked,
        "top": top,
        "steps": steps_out,
        "total_steps": len(picked_steps),
        "shopping_list": shopping_list,
        "total_attributes": total_attributes,
        "total_xp": total_xp,
        "total_cost": total_cost,
        "locked": locked_all if include_locked else [],
        "locked_omitted_count": 0 if include_locked else len(locked_all),
        "catalog_empty": not bool(attrs_raw),
        "stale_sources": list(prices.stale_sources),
        "ironman": False,
    }


def _compute_attributes_ironman(
    *,
    api_loaded: bool,
    skills_enabled: bool,
    hunting_level: int,
    attrs_raw: list,
    norm_user: dict[str, dict],
    levelling: dict[str, list[int]],
    unconsumable: set[str],
    alignment_filter: str | None,
    alignment_needle: str | None,
    include_locked: bool,
    top: int | None,
) -> dict:
    chains: list[list[dict]] = []
    locked_all: list[dict] = []

    for attr in attrs_raw:
        if not isinstance(attr, dict):
            continue
        shard_id = str(attr.get("shardId") or "").strip()
        shard_key = shard_id.lower()
        bazaar_name = str(attr.get("bazaarName") or "").strip()
        bazaar_key = bazaar_name.upper()
        internal_name = str(attr.get("internalName") or "").strip().upper()
        if (
            (bazaar_key and bazaar_key in unconsumable)
            or (internal_name and internal_name in unconsumable)
            or (shard_key and shard_key.upper() in unconsumable)
        ):
            continue

        attr_alignment = str(attr.get("alignment") or "").strip()
        if alignment_needle is not None and attr_alignment.lower() != alignment_needle:
            continue

        rarity = str(attr.get("rarity") or "COMMON").strip().upper()
        increments = levelling.get(rarity) or []
        if not increments:
            continue

        display_name = str(
            attr.get("displayName") or attr.get("abilityName") or shard_id or bazaar_name
        ).strip()
        u_entry = norm_user.get(shard_key) or {}
        owned = _clamp_nonneg_int(u_entry.get("owned"))
        syphoned = _clamp_nonneg_int(u_entry.get("syphoned"))
        current_level, partial = attribute_level_from_syphoned(syphoned, increments)
        if current_level >= len(increments):
            continue

        hunting_req = HUNTING_REQ_BY_RARITY.get(rarity, 0)
        owned_rem = owned
        chain: list[dict] = []
        for target_lvl in range(current_level + 1, len(increments) + 1):
            inc = increments[target_lvl - 1]
            needed_shards = max(0, inc - partial) if target_lvl == current_level + 1 else inc
            owned_used = min(owned_rem, needed_shards)
            owned_rem -= owned_used
            rem_shards = needed_shards - owned_used
            free_in_box = rem_shards == 0
            chain.append(
                {
                    "shard_id": shard_id,
                    "bazaar_name": bazaar_name,
                    "name": display_name,
                    "rarity": rarity,
                    "alignment": attr_alignment,
                    "from_level": target_lvl - 1,
                    "to_level": target_lvl,
                    "xp": 1,
                    "needed_shards": needed_shards,
                    "owned_used": owned_used,
                    "buy_shards": rem_shards,
                    "remaining_shards": rem_shards,
                    "free_in_box": free_in_box,
                    "unit_price": None,
                    "step_cost": None,
                    "free": free_in_box,
                    "hunting_req": hunting_req,
                }
            )
        if not chain:
            continue
        if hunting_level < hunting_req:
            locked_all.append(chain[0])
        else:
            chains.append(chain)

    heap: list[tuple[int, int, int, str, str, int, int]] = []
    for chain_idx, chain in enumerate(chains):
        first = chain[0]
        heapq.heappush(
            heap,
            (
                0 if first["free_in_box"] else 1,
                first["remaining_shards"],
                first["needed_shards"],
                first["name"].lower(),
                first["shard_id"],
                chain_idx,
                0,
            ),
        )

    picked_steps: list[dict] = []
    while heap:
        _free_r, _rem, _need, _nm, _sid, chain_idx, pos = heapq.heappop(heap)
        step = chains[chain_idx][pos]
        picked_steps.append(step)
        nxt_pos = pos + 1
        if nxt_pos < len(chains[chain_idx]):
            nxt = chains[chain_idx][nxt_pos]
            heapq.heappush(
                heap,
                (
                    0 if nxt["free_in_box"] else 1,
                    nxt["remaining_shards"],
                    nxt["needed_shards"],
                    nxt["name"].lower(),
                    nxt["shard_id"],
                    chain_idx,
                    nxt_pos,
                ),
            )

    locked_all.sort(
        key=lambda c: (
            0 if c["free_in_box"] else 1,
            c["remaining_shards"],
            c["hunting_req"],
            c["name"].lower(),
            c["shard_id"],
        )
    )
    steps_out = picked_steps[:top] if top is not None and top > 0 else picked_steps
    total_xp = sum(s["xp"] for s in picked_steps)
    free_steps_count = sum(1 for s in picked_steps if s["free_in_box"])
    return {
        "api_loaded": api_loaded,
        "skills_enabled": skills_enabled,
        "hunting_level": hunting_level,
        "buy_mode": "ironman",
        "budget": None,
        "alignment": alignment_filter,
        "include_locked": include_locked,
        "top": top,
        "steps": steps_out,
        "total_steps": len(picked_steps),
        "shopping_list": [],
        "total_attributes": len({s["shard_id"] for s in picked_steps}),
        "total_xp": total_xp,
        "total_cost": None,
        "free_steps_count": free_steps_count,
        "locked": locked_all if include_locked else [],
        "locked_omitted_count": 0 if include_locked else len(locked_all),
        "catalog_empty": not bool(attrs_raw),
        "stale_sources": [],
        "ironman": True,
    }


def _format_attributes_ironman(result: dict, top: int = 15) -> str:
    align_note = f", alignment={result['alignment']}" if result.get("alignment") else ""
    lines = [
        f"Attribute Shards [IRONMAN] (Hunting {result.get('hunting_level', 0)}{align_note}) — Bazaar costs omitted"
    ]
    if result.get("mode_warning"):
        lines.append(f"[!] {result['mode_warning']}")
    if not result.get("api_loaded"):
        lines.append(
            "[!] API profile not loaded (missing profile_detail.json); assuming Hunting 0 (COMMON unlocked only)."
        )
    elif result.get("skills_enabled") is False:
        lines.append(
            "[!] Skills API is OFF — assuming Hunting 0 (COMMON unlocked only)."
        )
    if result.get("catalog_empty"):
        lines.append("No attribute shards found in catalog.")
        return "\n".join(lines)

    steps = result.get("steps") or []
    shown = steps[:top] if top and top > 0 else steps
    total_steps = result.get("total_steps", len(steps))
    lines.append(
        f"Syphon & Hunting Steps ({len(shown)} shown of {total_steps}, "
        f"FREE IN BOX steps: {result.get('free_steps_count', 0)}, total +{result.get('total_xp', 0)} SB XP):"
    )
    if not shown:
        lines.append("  (none)")
    else:
        lines.append(
            f"  {'Attribute':<24} {'Rarity':<9} {'Step':<9} {'+XP':>4} {'Box':>5} {'Need':>5}  {'Status'}"
        )
        for step in shown:
            name = step["name"]
            if len(name) > 24:
                name = name[:21] + "..."
            lv_str = f"Lv {step['from_level']}->{step['to_level']}"
            status = (
                "FREE IN BOX"
                if step.get("free_in_box")
                else f"Need {step['remaining_shards']} shards"
            )
            lines.append(
                f"  {name:<24} {step['rarity']:<9} {lv_str:<9} "
                f"{'+1':>4} {step['owned_used']:>5} {step['remaining_shards']:>5}  {status}"
            )
        if total_steps > len(shown):
            lines.append(
                f"  ... ({total_steps - len(shown)} more; use --top {total_steps} to view all)"
            )

    locked = result.get("locked") or []
    if result.get("include_locked"):
        lines.append(f"Locked Attributes (unmet Hunting level: {len(locked)}):")
        if not locked:
            lines.append("  (none)")
        else:
            for cand in locked:
                st = (
                    "FREE IN BOX"
                    if cand.get("free_in_box")
                    else f"Need {cand['remaining_shards']} shards"
                )
                lines.append(
                    f"  {cand['name']} ({cand['rarity']}) Lv {cand['from_level']}->{cand['to_level']} "
                    f"+1 SB XP, {st} [LOCKED: Hunting {cand['hunting_req']}]"
                )
    elif result.get("locked_omitted_count"):
        lines.append(
            f"({result['locked_omitted_count']} locked attributes hidden; pass --include-locked to show)"
        )
    return "\n".join(lines)


def format_cheapest_attributes(result: dict, top: int = 15) -> str:
    """Format compute_cheapest_attributes output as a concise CLI report."""
    if result.get("ironman"):
        return _format_attributes_ironman(result, top=top)
    align_note = f", alignment={result['alignment']}" if result.get("alignment") else ""
    budget_note = (
        f", budget={sb_prices.fmt_coins(result['budget'])}"
        if result.get("budget") is not None
        else ""
    )
    lines = [
        f"Cheapest Attribute Shards (Hunting {result.get('hunting_level', 0)}, "
        f"buy_mode={result.get('buy_mode', 'instant')}{align_note}{budget_note})"
    ]
    if not result.get("api_loaded"):
        lines.append(
            "[!] API profile not loaded (missing profile_detail.json); assuming Hunting 0 (COMMON unlocked only)."
        )
    elif result.get("skills_enabled") is False:
        lines.append(
            "[!] Skills API is OFF — assuming Hunting 0 (COMMON unlocked only)."
        )
    if result.get("stale_sources"):
        lines.append(
            f"[!] Stale price cache fallback used for: {', '.join(result['stale_sources'])}"
        )

    if result.get("catalog_empty"):
        lines.append("No attribute shards found in catalog.")
        return "\n".join(lines)

    if result.get("budget") is not None:
        lines.append(
            f"Total +SB XP: +{result.get('total_xp', 0)} | "
            f"Total Cost: {sb_prices.fmt_coins(result.get('total_cost', 0.0))} "
            f"({result.get('total_attributes', 0)} attributes)"
        )
        shopping = result.get("shopping_list") or []
        shown = shopping[:top] if top and top > 0 else shopping
        if not shown:
            lines.append("  (no affordable attribute upgrades under budget)")
        else:
            lines.append(
                f"  {'Attribute':<24} {'Rarity':<9} {'Levels':<9} {'+XP':>4} {'Buy':>5} {'Own':>5} {'Total Cost':>11} {'Avg/XP':>10}"
            )
            for row in shown:
                name = row["name"]
                if len(name) > 24:
                    name = name[:21] + "..."
                lv_str = f"Lv {row['from_level']}->{row['to_level']}"
                cost_str = "FREE" if row["total_cost"] == 0 else sb_prices.fmt_coins(row["total_cost"])
                avg_str = "FREE" if row["avg_cost_per_xp"] == 0 else sb_prices.fmt_coins(row["avg_cost_per_xp"])
                xp_str = f"+{row['xp']}"
                lines.append(
                    f"  {name:<24} {row['rarity']:<9} {lv_str:<9} "
                    f"{xp_str:>4} {row['buy_shards']:>5} {row['owned_used']:>5} "
                    f"{cost_str:>11} {avg_str:>10}"
                )
            total_attrs = result.get("total_attributes", len(shown))
            if total_attrs > len(shown):
                lines.append(
                    f"  ... ({total_attrs - len(shown)} more; use --top {total_attrs} to view all)"
                )
    else:
        steps = result.get("steps") or []
        shown = steps[:top] if top and top > 0 else steps
        total_steps = result.get("total_steps", len(steps))
        lines.append(
            f"Marginal +1 SB XP Steps ({len(shown)} shown of {total_steps}, "
            f"total actionable +{result.get('total_xp', 0)} SB XP):"
        )
        if not shown:
            lines.append("  (none)")
        else:
            lines.append(
                f"  {'Attribute':<24} {'Rarity':<9} {'Step':<9} {'+XP':>4} {'Buy':>5} {'Own':>5} {'Cost':>11}"
            )
            for step in shown:
                name = step["name"]
                if len(name) > 24:
                    name = name[:21] + "..."
                lv_str = f"Lv {step['from_level']}->{step['to_level']}"
                cost_str = "FREE" if step["step_cost"] == 0 else sb_prices.fmt_coins(step["step_cost"])
                lines.append(
                    f"  {name:<24} {step['rarity']:<9} {lv_str:<9} "
                    f"{'+1':>4} {step['buy_shards']:>5} {step['owned_used']:>5} {cost_str:>11}"
                )
            if total_steps > len(shown):
                lines.append(
                    f"  ... ({total_steps - len(shown)} more; use --top {total_steps} to view all)"
                )

    locked = result.get("locked") or []
    if result.get("include_locked"):
        lines.append(f"Locked Attributes (unmet Hunting level: {len(locked)}):")
        if not locked:
            lines.append("  (none)")
        else:
            for cand in locked:
                cost_str = "FREE" if cand["step_cost"] == 0 else sb_prices.fmt_coins(cand["step_cost"])
                lines.append(
                    f"  {cand['name']} ({cand['rarity']}) Lv {cand['from_level']}->{cand['to_level']} "
                    f"+1 SB XP, {cost_str} [LOCKED: Hunting {cand['hunting_req']}]"
                )
    elif result.get("locked_omitted_count"):
        lines.append(
            f"({result['locked_omitted_count']} locked attributes hidden; pass --include-locked to show)"
        )
    return "\n".join(lines)


def format_markdown_report(command: str, res: dict, text_output: str) -> str:
    """Render an optimizer result and text report as GitHub-flavored Markdown."""
    lines = [f"# Skyblock Optimizer: `{command}`", ""]
    meta_keys = (
        ("mode", "Mode"),
        ("buy_mode", "Buy Mode"),
        ("sell_mode", "Sell Mode"),
        ("budget", "Budget"),
        ("current_mp", "Current MP"),
        ("total_buyable_mp", "Buyable MP"),
        ("total_xp", "Total +SB XP"),
        ("total_cost", "Total Cost"),
        ("fame_rank", "Fame Rank"),
        ("cookie_cost", "Cookie Cost"),
    )
    meta_items: list[str] = []
    if isinstance(res, dict):
        for key, label in meta_keys:
            val = res.get(key)
            if val is not None and not isinstance(val, (dict, list)):
                meta_items.append(f"- **{label}:** `{val}`")
        if res.get("mode_warning"):
            meta_items.append(f"- **Warning:** {res['mode_warning']}")
    if meta_items:
        lines.extend(meta_items)
        lines.append("")
    body = (text_output or "").rstrip()
    lines.append("```text")
    lines.append(body)
    lines.append("```")
    return "\n".join(lines)


def _emit_opt_output(command: str, res: dict, text_output, output_format: str) -> None:
    if output_format == "json":
        print(json.dumps(res, indent=2, ensure_ascii=False, default=str))
        return
    rendered = text_output() if callable(text_output) else str(text_output)
    if output_format == "md":
        print(format_markdown_report(command, res, rendered))
    else:
        print(rendered)


def _build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "--refresh",
        action="store_true",
        default=argparse.SUPPRESS,
        help="Bypass price/static TTL caches and fetch live data",
    )
    common.add_argument(
        "--mode",
        choices=("auto", "normal", "ironman"),
        default=argparse.SUPPRESS,
        help="Profile mode override (auto detects Ironman/Stranded from profile, default auto)",
    )
    common.add_argument(
        "--format",
        dest="output_format",
        choices=("text", "json", "md"),
        default=argparse.SUPPRESS,
        help="Output format (text, json, or md; default text)",
    )

    parser = argparse.ArgumentParser(
        description=(
            "Hypixel SkyBlock optimizers (missing-mp, donatable-museum, cheapest-minions, forge-profit, "
            "rift-checklist, cheapest-attributes, shard-plan, bits-roi, bestiary-plan, cheapest-pets, "
            "essence-shop, cheapest-sbxp, garden-roi, greenhouse-plan, greenhouse-layout, garden-plots, hotm-plan, mining-gear, "
            "hotf-plan, trophy-fishing, dungeon-plan, slayer-plan)."
        )
    )
    parser.add_argument(
        "--refresh",
        action="store_true",
        default=False,
        help="Bypass price/static TTL caches and fetch live data",
    )
    parser.add_argument(
        "--mode",
        choices=("auto", "normal", "ironman"),
        default=argparse.SUPPRESS,
        help="Profile mode override (auto detects Ironman/Stranded from profile, default auto)",
    )
    parser.add_argument(
        "--format",
        dest="output_format",
        choices=("text", "json", "md"),
        default="text",
        help="Output format (text, json, or md; default text)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_mp = sub.add_parser(
        "missing-mp",
        parents=[common],
        help="Rank missing accessories by coins per Accessory Power (MP)",
    )
    p_mp.add_argument("--top", type=int, default=15, help="Max buyable rows to display (default 15)")
    p_mp.add_argument(
        "--buy-mode",
        choices=("instant", "order"),
        default="instant",
        help="Bazaar buy pricing mode (default instant)",
    )
    p_mp.add_argument(
        "--budget",
        type=_parse_coins,
        default=None,
        help="Maximum coin budget (supports k/M/B suffixes)",
    )
    p_mp.add_argument(
        "--include-soulbound",
        action="store_true",
        help="Include separate section for soulbound accessories",
    )
    p_mp.add_argument(
        "--include-locked",
        action="store_true",
        help="Include separate section for requirement-locked accessories (Slayer/HOTM/Skill/Cata)",
    )
    p_mp.add_argument(
        "--include-unavailable",
        action="store_true",
        help="Include separate section for 0-AH-supply / uncraftable accessories",
    )

    p_mus = sub.add_parser(
        "donatable-museum",
        parents=[common],
        help="List un-donated Museum items and complete armor sets in storage",
    )
    p_mus.add_argument(
        "--max-value",
        type=_parse_coins,
        default=2_000_000.0,
        help="Flag items above this coin value with [HIGH VALUE] (default 2M)",
    )
    p_mus.add_argument(
        "--show-partial",
        action="store_true",
        help="Also show partially owned armor sets",
    )
    p_mus.add_argument(
        "--include-equipped",
        action="store_true",
        help="Also scan currently equipped armor and equipment slots",
    )

    p_min = sub.add_parser(
        "cheapest-minions",
        parents=[common],
        help="Rank cheapest next uncrafted minion tiers toward the next minion slot",
    )
    p_min.add_argument("--top", type=int, default=15, help="Max ranked minion tiers to display (default 15)")
    p_min.add_argument(
        "--buy-mode",
        choices=("instant", "order"),
        default="instant",
        help="Bazaar buy pricing mode (default instant)",
    )
    p_min.add_argument(
        "--flat",
        action="store_true",
        help="Show per-tier flat table instead of compact grouped chains",
    )

    p_forge = sub.add_parser(
        "forge-profit",
        parents=[common],
        help="Rank Forge recipes by after-tax coins per hour with Quick Forge adjustment",
    )
    p_forge.add_argument("--top", type=int, default=15, help="Max recipes to display (default 15)")
    p_forge.add_argument(
        "--buy-mode",
        choices=("instant", "order"),
        default="instant",
        help="Bazaar buy pricing mode for ingredients (default instant)",
    )
    p_forge.add_argument(
        "--sell-mode",
        choices=("instant", "offer"),
        default="offer",
        help="Bazaar sell pricing mode for outputs (default offer)",
    )
    p_forge.add_argument(
        "--min-profit",
        type=_parse_coins,
        default=0.0,
        help="Minimum net profit per forge (supports k/M/B suffixes, default 0)",
    )
    p_forge.add_argument(
        "--max-hours",
        type=float,
        default=0.0,
        help="Maximum Quick-Forge adjusted duration in hours (0 = no limit)",
    )
    p_forge.add_argument(
        "--all-tiers",
        action="store_true",
        help="Include recipes requiring a higher HOTM tier than currently unlocked",
    )
    p_forge.add_argument(
        "--min-listings",
        type=int,
        default=1,
        help="Minimum active BIN listings required for AH outputs (default 1; Bazaar outputs unaffected)",
    )

    p_rift = sub.add_parser(
        "rift-checklist",
        parents=[common],
        help="Show Rift Timecharms, Montezuma, Enigma Cloak, and missing Enigma Souls with coords",
    )
    p_rift.add_argument(
        "--area",
        type=str,
        default=None,
        help="Filter Rift areas by case-insensitive substring",
    )
    p_rift.add_argument(
        "--show-found",
        action="store_true",
        help="Also list already-found Enigma Souls",
    )
    p_rift.add_argument(
        "--guides",
        action="store_true",
        help="Show Official Wiki obtain guides for missing Enigma Souls",
    )

    p_mark = sub.add_parser(
        "rift-mark",
        parents=[common],
        help="Manually mark or clear a Rift Guide task or Enigma Soul override in SQLite",
    )
    p_mark.add_argument(
        "action",
        choices=("done", "clear"),
        help="Mark item done or clear its manual override",
    )
    p_mark.add_argument(
        "item_id",
        nargs="+",
        help="Rift Guide task ID (e.g. rift_reed) or Enigma Soul name/coord (e.g. Tough Bark)",
    )
    p_mark.add_argument(
        "--kind",
        choices=("auto", "guide", "soul"),
        default="auto",
        help="Override kind (default: auto-detect guide vs soul)",
    )

    p_attr = sub.add_parser(
        "cheapest-attributes",
        parents=[common],
        help="Rank cheapest Hunting Attribute Shard level-ups per +1 SkyBlock XP",
    )
    p_attr.add_argument("--top", type=int, default=15, help="Max rows to display (default 15)")
    p_attr.add_argument(
        "--budget",
        type=_parse_coins,
        default=None,
        help="Maximum coin budget (supports k/M/B suffixes); outputs collapsed shopping list",
    )
    p_attr.add_argument(
        "--alignment",
        type=str,
        default=None,
        help="Filter shards by alignment (Combat, Forest, or Water; case-insensitive)",
    )
    p_attr.add_argument(
        "--buy-mode",
        choices=("instant", "order"),
        default="instant",
        help="Bazaar buy pricing mode (default instant)",
    )
    p_attr.add_argument(
        "--include-locked",
        action="store_true",
        help="Include separate section for Hunting-level-locked attributes",
    )

    p_shard = sub.add_parser(
        "shard-plan",
        parents=[common],
        help="Recommend Hunting Attribute Shards for a content domain or explicit shard list",
    )
    p_shard.add_argument(
        "--content",
        type=str,
        default=None,
        help="Content domain or alias (e.g. dungeons, f7, slayer, mining, farming, foraging, fishing, kuudra, combat, hunting, magic-find)",
    )
    p_shard.add_argument(
        "shards",
        nargs="*",
        help="Optional explicit shard names or IDs (e.g. Shellwise E26)",
    )
    p_shard.add_argument(
        "--target-level",
        type=int,
        default=5,
        help="Target attribute level 1-10 (default 5)",
    )
    p_shard.add_argument(
        "--budget",
        type=_parse_coins,
        default=None,
        help="Maximum coin budget for affordability tags (supports k/M/B suffixes)",
    )
    p_shard.add_argument(
        "--buy-mode",
        choices=("instant", "order"),
        default="instant",
        help="Bazaar buy pricing mode (default instant)",
    )
    p_shard.add_argument(
        "--include-locked",
        action="store_true",
        help="Include Hunting-level-locked shards in results",
    )
    p_shard.add_argument(
        "--include-maxed",
        action="store_true",
        help="Include already maxed (Lv 10) shards in results",
    )
    p_shard.add_argument(
        "--top",
        type=int,
        default=15,
        help="Max rows to display (default 15)",
    )

    p_bits = sub.add_parser(
        "bits-roi",
        parents=[common],
        help="Rank Elizabeth Bits Shop items by coins/Bit and compute Booster Cookie ROI",
    )
    p_bits.add_argument(
        "--top",
        type=int,
        default=15,
        help="Max rows to display (default 15; 0 = all)",
    )
    p_bits.add_argument(
        "--fame-rank",
        type=str,
        default=None,
        help="Override Fame Rank (e.g. STATESPERSON, PARAGON)",
    )
    p_bits.add_argument(
        "--buy-mode",
        choices=("instant", "order"),
        default="instant",
        help="Bazaar buy pricing mode for Booster Cookies and item inputs (default instant)",
    )
    p_bits.add_argument(
        "--sell-mode",
        choices=("offer", "instant"),
        default="offer",
        help="Bazaar sell pricing mode for Bits Shop outputs (default offer)",
    )
    p_bits.add_argument(
        "--include-all",
        action="store_true",
        help="Include untradeable and 0-supply Bits Shop items",
    )

    p_best = sub.add_parser(
        "bestiary-plan",
        parents=[common],
        help="Rank next Bestiary family tier-ups by kills needed and track milestone progress",
    )
    p_best.add_argument(
        "--island",
        type=str,
        default=None,
        help="Filter by island name or alias (e.g. hub, galatea, end, private, fishing)",
    )
    p_best.add_argument(
        "--top",
        type=int,
        default=15,
        help="Max rows to display (default 15; 0 = all)",
    )
    p_best.add_argument(
        "--include-maxed",
        action="store_true",
        help="Include already maxed Bestiary families",
    )

    p_pets = sub.add_parser(
        "cheapest-pets",
        parents=[common],
        help="Rank cheapest Pet Score upgrades and George Taming 51-60 sacrifices",
    )
    p_pets.add_argument(
        "--budget",
        type=_parse_coins,
        default=None,
        help="Maximum coin budget (supports k/M/B suffixes)",
    )
    p_pets.add_argument(
        "--top",
        type=int,
        default=15,
        help="Max rows to display (default 15; 0 = all)",
    )
    p_pets.add_argument(
        "--taming-cap",
        action="store_true",
        help="Show George Taming 51-60 pet sacrifice checklist and cheapest AH prices",
    )
    p_pets.add_argument(
        "--include-untradeable",
        action="store_true",
        help="Include soulbound and 0-supply pets in standard mode",
    )
    p_pets.add_argument(
        "--include-max-level",
        action="store_true",
        help="Include max-level pet purchases (+1 Pet Score bonus) for owned non-max families",
    )

    p_ess = sub.add_parser(
        "essence-shop",
        parents=[common],
        help="Rank Essence Shop perks by coins per SkyBlock XP or show gear star-upgrade costs",
    )
    p_ess.add_argument(
        "--top",
        type=int,
        default=15,
        help="Max rows to display (default 15; 0 = all)",
    )
    p_ess.add_argument(
        "--shop",
        type=str,
        default=None,
        help="Filter Essence shop (e.g. wither, dragon, ESSENCE_UNDEAD)",
    )
    p_ess.add_argument(
        "--buy-mode",
        choices=("instant", "order"),
        default="instant",
        help="Bazaar buy pricing mode for Essence and upgrade inputs (default instant)",
    )
    p_ess.add_argument(
        "--gear",
        action="store_true",
        help="Show star-upgrade cost breakdown for player's starable gear",
    )
    p_ess.add_argument(
        "--gear-filter",
        type=str,
        default=None,
        help="Filter starable gear by case-insensitive name or ID substring",
    )
    p_ess.add_argument(
        "--include-maxed",
        action="store_true",
        help="Include already maxed Essence perks in shop summary",
    )

    p_sbxp = sub.add_parser(
        "cheapest-sbxp",
        parents=[common],
        help="Rank free and coin-buyable SkyBlock XP upgrades across all systems",
    )
    p_sbxp.add_argument(
        "--budget",
        type=_parse_coins,
        default=None,
        help="Maximum coin budget (supports k/M/B suffixes)",
    )
    p_sbxp.add_argument(
        "--top",
        type=int,
        default=20,
        help="Max coin-buyable opportunities to display (default 20; 0 = all)",
    )
    p_sbxp.add_argument(
        "--buy-mode",
        choices=("instant", "order"),
        default="instant",
        help="Bazaar buy pricing mode (default instant)",
    )
    p_sbxp.add_argument(
        "--include-locked",
        action="store_true",
        help="Pass include_locked to accessory and attribute sub-optimizers",
    )

    p_garden = sub.add_parser(
        "garden-roi",
        parents=[common],
        help="Rank Garden Composter, Skymart Brass ROI, Crop upgrades, and Jacob's/Anita path",
    )
    p_garden.add_argument(
        "--top",
        type=int,
        default=15,
        help="Max rows per section (default 15; 0 = all)",
    )
    p_garden.add_argument(
        "--buy-mode",
        choices=("instant", "order"),
        default="instant",
        help="Bazaar buy pricing mode (default instant)",
    )

    p_gh = sub.add_parser(
        "greenhouse-plan",
        parents=[common],
        help="Plan Greenhouse (0.27.2) Mutations, Desk #2/#3 upgrades, and 10 Garden Chips / 25M Sowdust",
    )
    p_gh.add_argument(
        "--top",
        type=int,
        default=15,
        help="Max rows per section (default 15; 0 = all)",
    )
    p_gh.add_argument(
        "--buy-mode",
        choices=("instant", "order"),
        default="instant",
        help="Bazaar buy pricing mode (default instant)",
    )

    p_gplots = sub.add_parser(
        "garden-plots",
        parents=[common],
        help="Inspect 5x5 Garden plot grid (API + local mods) and stage-aware Superfarm/Greenhouse layout",
    )
    p_gplots.add_argument(
        "--render",
        nargs="?",
        const="auto",
        default=None,
        metavar="PATH",
        help="Render visual 5x5 plot map to PNG/SVG (default: tools/.cache/garden_plots.png or .svg)",
    )

    p_ghl = sub.add_parser(
        "greenhouse-layout",
        parents=[common],
        help="Generate parent-sharing 10x10 Greenhouse layout (discover|sb-xp|profit|target), SkyShards URL, & SVG/PNG",
    )
    p_ghl.add_argument(
        "--goal",
        choices=("discover", "sb-xp", "profit", "target"),
        default="discover",
        help="Optimization goal (default discover)",
    )
    p_ghl.add_argument(
        "--target",
        default=None,
        help="Comma-separated target mutation IDs/names (auto-selects --goal target when --goal is discover)",
    )
    p_ghl.add_argument(
        "--expand",
        type=int,
        default=0,
        help="Preview N additional unlocked tiles (default 0)",
    )
    p_ghl.add_argument(
        "--preset",
        default=None,
        help="Audit a specific saved preset from Skyblocker greenhouse_presets.json",
    )
    p_ghl.add_argument(
        "--audit-presets",
        action="store_true",
        help="Audit all saved presets from Skyblocker greenhouse_presets.json",
    )
    p_ghl.add_argument(
        "--render",
        nargs="?",
        const="__DEFAULT__",
        default=None,
        metavar="PATH",
        help="Render 10x10 layout image to PNG/SVG (default: tools/.cache/greenhouse_layout.png or .svg)",
    )

    p_hotm = sub.add_parser(
        "hotm-plan",
        parents=[common],
        help="Plan HOTM 10 perk priorities and powder upgrades (powder|gemstone|glacite)",
    )
    p_hotm.add_argument(
        "--goal",
        choices=("powder", "gemstone", "glacite"),
        default="powder",
        help="HOTM optimization goal (default powder)",
    )
    p_hotm.add_argument(
        "--top",
        type=int,
        default=15,
        help="Max rows per section (default 15; 0 = all)",
    )

    p_hotf = sub.add_parser(
        "hotf-plan",
        parents=[common],
        help="Plan HOTF 8 perk priorities and Forest/Desert Whisper upgrades (whispers|fortune|safari)",
    )
    p_hotf.add_argument(
        "--goal",
        choices=("whispers", "fortune", "safari"),
        default="whispers",
        help="HOTF optimization goal (default whispers)",
    )
    p_hotf.add_argument(
        "--top",
        type=int,
        default=15,
        help="Max rows per section (default 15; 0 = all)",
    )

    p_mgear = sub.add_parser(
        "mining-gear",
        parents=[common],
        help="Plan Mining Drill, Drill Parts, Armor, Gemstone Chambers, and Frozen Corpse keys",
    )
    p_mgear.add_argument(
        "--top",
        type=int,
        default=12,
        help="Max rows per section (default 12; 0 = all)",
    )
    p_mgear.add_argument(
        "--buy-mode",
        choices=("instant", "order"),
        default="instant",
        help="Bazaar buy pricing mode (default instant)",
    )

    p_trophy = sub.add_parser(
        "trophy-fishing",
        parents=[common],
        help="Plan Crimson Isle 18 Trophy Fish & Lotus Atoll 12 Trophy Frogs with 0.28 pity & condition clusters",
    )
    p_trophy.add_argument(
        "--scope",
        choices=("all", "fish", "frogs"),
        default="all",
        help="Target scope (all, fish, or frogs; default all)",
    )

    p_dng = sub.add_parser(
        "dungeon-plan",
        parents=[common],
        help="Plan Dungeon RNG Meter EV, S+/S runs remaining, and advisory readiness gate",
    )
    p_dng.add_argument(
        "--floor",
        type=str,
        default=None,
        help="Target floor (F1..F7 or M1..M7; default auto-detected or F7)",
    )
    p_dng.add_argument(
        "--stored-xp",
        type=int,
        default=None,
        help="Override stored Dungeon RNG Meter XP",
    )
    p_dng.add_argument(
        "--target",
        type=str,
        default=None,
        help="Target drop ID or substring to highlight",
    )
    p_dng.add_argument(
        "--buy-mode",
        choices=("instant", "order"),
        default="instant",
        help="Bazaar buy pricing mode (default instant)",
    )
    p_dng.add_argument(
        "--top",
        type=int,
        default=12,
        help="Max RNG EV rows to display (default 12; 0 = all)",
    )

    p_slay = sub.add_parser(
        "slayer-plan",
        parents=[common],
        help="Plan Slayer RNG Meter EV, Aatrox modifiers, Sven T5 0.28, and advisory readiness gate",
    )
    p_slay.add_argument(
        "--boss",
        type=str,
        default=None,
        help="Slayer boss (zombie|spider|wolf|enderman|blaze|vampire, optional _t4/_t5)",
    )
    p_slay.add_argument(
        "--stored-xp",
        type=int,
        default=None,
        help="Override stored Slayer RNG Meter XP",
    )
    p_slay.add_argument(
        "--target",
        type=str,
        default=None,
        help="Target drop ID or substring to highlight",
    )
    p_slay.add_argument(
        "--buy-mode",
        choices=("instant", "order"),
        default="instant",
        help="Bazaar buy pricing mode (default instant)",
    )
    p_slay.add_argument(
        "--top",
        type=int,
        default=12,
        help="Max RNG EV rows to display (default 12; 0 = all)",
    )
    return parser


def _resolve_rift_mark_target(
    raw_id: str,
    kind_arg: str,
    *,
    instance_dir: Path | None,
) -> tuple[str, str]:
    cleaned = " ".join(str(raw_id or "").split()).strip()
    coord = _parse_numeric_coord(cleaned)
    if kind_arg == "guide":
        return "guide", cleaned
    if kind_arg == "soul":
        if coord is not None:
            return "soul", coord
        return "soul", sb_rift_state.normalize_soul_key(cleaned) or cleaned

    # Auto-detect kind: numeric coord -> soul; rift_* or known local rift_guide ID -> guide; else soul.
    if coord is not None:
        return "soul", coord
    if cleaned.startswith("rift_"):
        return "guide", cleaned
    local_guide_paths: list[Path] = []
    if instance_dir is not None:
        local_guide_paths.append(
            Path(instance_dir) / "skyhanni" / "neurepo" / "constants" / "rift_guide.json"
        )
    local_guide_paths.append(Path(sb_prices.CACHE_DIR) / "neu_rift_guide.json")
    rift_guide: dict = {}
    for gpath in local_guide_paths:
        data = sb_prices._read_json_safe(gpath)
        if isinstance(data, dict):
            rift_guide = data
            break
    if rift_guide:
        known_guide_ids: set[str] = set()
        for zone_key, tasks in rift_guide.items():
            if not isinstance(tasks, list):
                continue
            for task in tasks:
                if not isinstance(task, dict):
                    continue
                known_guide_ids.add(sb_rift_state.canonical_guide_task_id(str(zone_key), task))
                raw_tid = str(task.get("id") or "").strip()
                if raw_tid:
                    known_guide_ids.add(raw_tid)
        if cleaned in known_guide_ids:
            return "guide", cleaned
    return "soul", sb_rift_state.normalize_soul_key(cleaned) or cleaned


def _load_enigma_catalog_readonly_for_mark(
    instance_dir: Path | None, *, refresh: bool = False
) -> dict:
    local_path = (
        Path(instance_dir) / "skyhanni" / "shrepo" / "constants" / "EnigmaSouls.json"
        if instance_dir is not None
        else None
    )
    cache_path = Path(sb_prices.CACHE_DIR) / "enigma_souls.json"
    if refresh or (local_path is not None and local_path.is_file()):
        data = sb_prices.load_enigma_souls(instance_dir, refresh=refresh)
        return data if isinstance(data, dict) else {}
    if cache_path.is_file():
        data = sb_prices._read_json_safe(cache_path)
        return data if isinstance(data, dict) else {}
    return {}


def _find_matching_enigma_souls(
    enigma_catalog: dict, soul_key: str
) -> list[tuple[str, str, str]]:
    matches: list[tuple[str, str, str]] = []
    areas = (enigma_catalog or {}).get("areas") or {}
    if not isinstance(areas, dict):
        return matches
    for area_name, entries in areas.items():
        if not isinstance(entries, list):
            continue
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            name = str(entry.get("name") or "").strip()
            if sb_rift_state.normalize_soul_key(name) != soul_key:
                continue
            raw_pos = entry.get("position")
            pos = _normalize_enigma_coord(raw_pos) or str(raw_pos or "").strip()
            matches.append((str(area_name), name, pos))
    return matches


def _prepare_rift_mark_argv(raw_argv: list[str]) -> list[str]:
    """Allow negative x:y:z Enigma Soul coords (e.g. -115:69:61) without requiring '--'."""
    if not raw_argv or "--" in raw_argv or "-h" in raw_argv or "--help" in raw_argv:
        return raw_argv
    # Only rewrite when 'rift-mark' is the subcommand and a negative coord token is present.
    try:
        idx = raw_argv.index("rift-mark")
    except ValueError:
        return raw_argv
    tail = raw_argv[idx + 1 :]
    if not any(tok.startswith("-") and _parse_numeric_coord(tok) is not None for tok in tail):
        return raw_argv

    opts: list[str] = []
    pos: list[str] = []
    i = 0
    while i < len(tail):
        tok = tail[i]
        if tok in ("--kind", "--format", "--mode"):
            opts.append(tok)
            if i + 1 < len(tail):
                opts.append(tail[i + 1])
                i += 2
                continue
        elif tok.startswith("-") and _parse_numeric_coord(tok) is None:
            opts.append(tok)
        else:
            pos.append(tok)
        i += 1
    return raw_argv[: idx + 1] + opts + ["--"] + pos


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    raw_argv = list(sys.argv[1:]) if argv is None else list(argv)
    args = parser.parse_args(_prepare_rift_mark_argv(raw_argv))
    refresh = bool(getattr(args, "refresh", False))
    mode_arg = getattr(args, "mode", "auto")
    output_format = getattr(args, "output_format", "text")
    need_prices = args.command not in (
        "rift-checklist",
        "rift-mark",
        "bestiary-plan",
        "hotm-plan",
        "hotf-plan",
        "trophy-fishing",
        "garden-plots",
    ) and not (
        mode_arg == "ironman"
        and args.command in _IRONMAN_NO_PRICE_COMMANDS
    )
    if args.command == "greenhouse-layout":
        ghl_goal = "target" if (args.target is not None and args.goal == "discover") else args.goal
        if ghl_goal != "profit" and (args.expand is None or args.expand <= 0):
            need_prices = False

    if args.command == "shard-plan":
        valid_domains = ", ".join(sorted(sb_shards.CONTENT_DOMAINS.keys()))
        has_content = bool(args.content and str(args.content).strip())
        shard_queries = [str(s).strip() for s in (args.shards or []) if str(s).strip()]
        if not has_content and not shard_queries:
            print(
                f"shard-plan requires --content <domain> and/or positional shard names/IDs. "
                f"Valid domains: {valid_domains}",
                file=sys.stderr,
            )
            return 2
        if has_content and sb_shards.resolve_content_domain(args.content) is None:
            print(
                f"Unknown content domain '{args.content}'. Valid domains: {valid_domains}",
                file=sys.stderr,
            )
            return 2
        if args.top is not None and args.top < 0:
            print("--top must be >= 0 (use 0 to show all matched shards).", file=sys.stderr)
            return 2

    preloaded_fame_ranks: dict[str, dict] | None = None
    if args.command == "bits-roi":
        if args.top is not None and args.top < 0:
            print("--top must be >= 0 (use 0 to show all rows).", file=sys.stderr)
            return 2
        if args.fame_rank is not None:
            if not str(args.fame_rank).strip():
                print("Fame rank must not be empty.", file=sys.stderr)
                return 2
            inst_pre = mc_local.get_mc_instance_dir(_load_config_dict())
            preloaded_fame_ranks = sb_bits.load_fame_ranks(inst_pre, refresh=refresh)
            try:
                sb_bits.resolve_fame_rank(args.fame_rank, preloaded_fame_ranks)
            except ValueError as exc:
                print(str(exc), file=sys.stderr)
                return 2

    if args.command == "bestiary-plan":
        if args.top is not None and args.top < 0:
            print("--top must be >= 0 (use 0 to show all rows).", file=sys.stderr)
            return 2

    if args.command == "cheapest-pets":
        if args.top is not None and args.top < 0:
            print("--top must be >= 0 (use 0 to show all rows).", file=sys.stderr)
            return 2

    if args.command == "essence-shop":
        if args.top is not None and args.top < 0:
            print("--top must be >= 0 (use 0 to show all rows).", file=sys.stderr)
            return 2

    if args.command == "cheapest-sbxp":
        if args.top is not None and args.top < 0:
            print("--top must be >= 0 (use 0 to show all rows).", file=sys.stderr)
            return 2

    if args.command in ("garden-roi", "greenhouse-plan", "hotm-plan", "hotf-plan", "mining-gear", "dungeon-plan", "slayer-plan"):
        if args.top is not None and args.top < 0:
            print("--top must be >= 0 (use 0 to show all rows).", file=sys.stderr)
            return 2
    if args.command in ("dungeon-plan", "slayer-plan"):
        if args.stored_xp is not None and args.stored_xp < 0:
            print("--stored-xp must be >= 0.", file=sys.stderr)
            return 2
    if args.command == "greenhouse-layout":
        if args.expand is not None and args.expand < 0:
            print("--expand must be >= 0.", file=sys.stderr)
            return 2
        if getattr(args, "target", None) is not None and args.goal in ("sb-xp", "profit"):
            print(
                f"--target cannot be combined with --goal {args.goal}; omit --goal or use --goal target.",
                file=sys.stderr,
            )
            return 2

    detail, cfg, prices, island_chests, instance_dir = _load_runtime_context(
        refresh=refresh,
        need_prices=need_prices,
        mode_arg=mode_arg,
        command=args.command,
    )
    effective_mode, mode_warning = sb_ironman.resolve_profile_mode(detail, mode_arg)
    is_ironman = effective_mode == "ironman"
    if detail is None and args.command not in (
        "rift-checklist",
        "rift-mark",
        "cheapest-attributes",
        "shard-plan",
        "bits-roi",
        "bestiary-plan",
        "cheapest-pets",
        "essence-shop",
        "garden-roi",
        "greenhouse-plan",
        "greenhouse-layout",
        "garden-plots",
        "hotm-plan",
        "hotf-plan",
        "mining-gear",
        "trophy-fishing",
        "dungeon-plan",
        "slayer-plan",
    ):
        print(
            f"Missing {sb_sync.DETAIL_PATH}. Run tools/sb_sync.py first to sync profile data.",
            file=sys.stderr,
        )
        return 1

    if args.command == "rift-mark":
        raw_id = " ".join(args.item_id).strip()
        if not raw_id:
            print("Item ID or soul name must not be empty.", file=sys.stderr)
            return 1
        _, profile_name = _extract_identity(detail, cfg)
        profile_name = profile_name or "Banana"
        kind, canonical_id = _resolve_rift_mark_target(
            raw_id, args.kind, instance_dir=instance_dir
        )
        if (
            args.action == "done"
            and kind == "soul"
            and _parse_numeric_coord(canonical_id) is None
        ):
            enigma_catalog = _load_enigma_catalog_readonly_for_mark(
                instance_dir, refresh=refresh
            )
            matches = _find_matching_enigma_souls(enigma_catalog, canonical_id)
            if len(matches) > 1:
                choices = ", ".join(
                    f"{area_name} @ {pos}" for area_name, _name, pos in matches
                )
                print(
                    f"Ambiguous Enigma Soul name '{raw_id}' matches {len(matches)} souls ({choices}). "
                    "Use an exact x:y:z coordinate instead.",
                    file=sys.stderr,
                )
                return 1
        conn = sb_ledger.init_db(DB_PATH)
        try:
            if args.action == "done":
                sb_ledger.set_rift_override(conn, profile_name, kind, canonical_id, status="done")
                saved = True
                msg = f"Marked {kind} '{canonical_id}' as done for profile {profile_name}."
            else:
                removed = sb_ledger.clear_rift_override(conn, profile_name, kind, canonical_id)
                saved = bool(removed)
                state_msg = "removed" if removed else "not found"
                msg = f"Cleared {kind} override '{canonical_id}' for profile {profile_name} ({state_msg})."
        finally:
            conn.close()
        res_mark = {
            "command": "rift-mark",
            "action": args.action,
            "kind": kind,
            "id": canonical_id,
            "profile": profile_name,
            "saved": saved,
        }
        _emit_opt_output("rift-mark", res_mark, msg, output_format)
        return 0

    if args.command == "cheapest-attributes":
        if detail is None and need_prices:
            prices = sb_prices.load_market_prices(refresh=refresh)
        shards_catalog = sb_prices.load_attribute_shards(instance_dir, refresh=refresh)
        uuid, profile_name = _extract_identity(detail, cfg)
        user_attributes = (
            mc_local.read_skyblockapi_attributes(instance_dir, uuid, profile_name)
            if instance_dir is not None and uuid and profile_name
            else {}
        )
        res = compute_cheapest_attributes(
            detail,
            shards_catalog,
            user_attributes,
            prices,
            buy_mode=args.buy_mode,
            budget=args.budget,
            alignment=args.alignment,
            include_locked=args.include_locked,
            top=args.top,
            ironman=is_ironman,
        )
        if mode_warning:
            res["mode_warning"] = mode_warning
        _emit_opt_output(
            "cheapest-attributes",
            res,
            lambda: format_cheapest_attributes(res, top=args.top),
            output_format,
        )
        return 0

    if args.command == "shard-plan":
        if detail is None and need_prices:
            prices = sb_prices.load_market_prices(refresh=refresh)
        shards_catalog = sb_prices.load_attribute_shards(instance_dir, refresh=refresh)
        lore_map, lore_loaded = sb_shards.load_shard_lore_map(
            shards_catalog, instance_dir=instance_dir, refresh=refresh
        )
        uuid, profile_name = _extract_identity(detail, cfg)
        skyblockapi_loaded = (
            instance_dir is not None
            and (Path(instance_dir) / "config" / "skyblockapi" / "attribute_data.json").is_file()
        )
        user_attributes = (
            mc_local.read_skyblockapi_attributes(instance_dir, uuid, profile_name)
            if instance_dir is not None and uuid and profile_name
            else {}
        )
        res = sb_shards.compute_shard_plan(
            detail,
            shards_catalog,
            user_attributes,
            prices,
            content=args.content,
            shard_queries=shard_queries,
            lore_map=lore_map,
            target_level=args.target_level,
            budget=args.budget,
            buy_mode=args.buy_mode,
            include_locked=args.include_locked,
            include_maxed=args.include_maxed,
            top=args.top,
            skyblockapi_loaded=skyblockapi_loaded,
            lore_loaded=lore_loaded,
            ironman=is_ironman,
        )
        if mode_warning:
            res["mode_warning"] = mode_warning
        _emit_opt_output("shard-plan", res, lambda: sb_shards.format_shard_plan(res), output_format)
        return 0

    if args.command == "rift-checklist":
        enigma_catalog = sb_prices.load_enigma_souls(instance_dir, refresh=refresh)
        try:
            rift_guide = sb_prices.load_rift_guide(
                instance_dir=instance_dir,
                cache_dir=sb_prices.CACHE_DIR,
                refresh=refresh,
            )
        except Exception:
            rift_guide = {}
        if not isinstance(rift_guide, dict):
            rift_guide = {}
        uuid, profile_name = _extract_identity(detail, cfg)
        profile_name = profile_name or "Banana"
        profile_id = str(
            ((detail or {}).get("meta") or {}).get("profile_id")
            or cfg.get("profile_id")
            or ""
        ).strip()
        skyblocker_coords = read_skyblocker_enigma_souls(instance_dir, profile_name)
        skyblocker_accessories = (
            mc_local.read_skyblocker_accessories(instance_dir, uuid, profile_id)
            if instance_dir is not None and uuid and profile_id
            else {}
        )
        hypixel_items = sb_rift_state.load_cached_hypixel_items_readonly(
            cache_dir=sb_prices.CACHE_DIR
        )
        rift_accessories = sb_rift_state.extract_rift_accessories(
            detail, skyblocker_accessories, hypixel_items
        )
        overrides: dict[tuple[str, str], dict] = {}
        if Path(DB_PATH).is_file():
            conn = sb_ledger.init_db(DB_PATH)
            try:
                overrides = sb_ledger.get_rift_overrides(conn, profile_name)
            finally:
                conn.close()
        soul_guides = sb_rift_state.load_enigma_soul_guides(
            cache_dir=sb_lookup.WIKI_CACHE_DIR,
            refresh=refresh,
            allow_network=bool(args.guides or refresh),
        )
        res = compute_rift_checklist(
            detail,
            enigma_catalog,
            skyblocker_coords,
            area=args.area,
            rift_guide=rift_guide,
            soul_guides=soul_guides,
            rift_accessories=rift_accessories,
            overrides=overrides,
        )
        _emit_opt_output(
            "rift-checklist",
            res,
            lambda: format_rift_checklist(
                res, show_found=args.show_found, show_guides=args.guides
            ),
            output_format,
        )
        return 0

    if args.command == "missing-mp":
        items_by_id = sb_prices.load_hypixel_items(refresh=refresh)
        neu_misc = sb_prices.load_neu_misc(instance_dir, refresh=refresh)
        catalog = sb_prices.load_recipe_catalog(instance_dir, refresh=refresh)
        res = compute_missing_mp(
            detail,
            items_by_id,
            neu_misc,
            prices,
            buy_mode=args.buy_mode,
            budget=args.budget,
            include_soulbound=args.include_soulbound,
            include_locked=args.include_locked,
            include_unavailable=args.include_unavailable,
            island_chests=island_chests,
            catalog=catalog,
            ironman=is_ironman,
        )
        if mode_warning:
            res["mode_warning"] = mode_warning
        _emit_opt_output("missing-mp", res, lambda: format_missing_mp(res, top=args.top), output_format)
        return 0

    if args.command == "donatable-museum":
        items_by_id = sb_prices.load_hypixel_items(refresh=refresh)
        res = compute_donatable_museum(
            detail,
            items_by_id,
            prices,
            island_chests=island_chests,
            max_value=args.max_value,
            show_partial=args.show_partial,
            include_equipped=args.include_equipped,
        )
        _emit_opt_output("donatable-museum", res, lambda: format_donatable_museum(res), output_format)
        return 0

    if args.command == "cheapest-minions":
        catalog = sb_prices.load_recipe_catalog(instance_dir, refresh=refresh)
        placed_minions: list[dict] = []
        if instance_dir is not None:
            uuid, profile_name = _extract_identity(detail, cfg)
            if uuid and profile_name:
                try:
                    sh_snap = mc_local.read_skyhanni_snapshot(
                        instance_dir, uuid, profile_name
                    )
                    placed_minions = list(sh_snap.get("placed_minions") or [])
                except Exception:
                    placed_minions = []
        res = compute_cheapest_minions(
            detail,
            catalog,
            prices,
            buy_mode=args.buy_mode,
            top=args.top,
            island_chests=island_chests,
            placed_minions=placed_minions,
            ironman=is_ironman,
        )
        if mode_warning:
            res["mode_warning"] = mode_warning
        _emit_opt_output("cheapest-minions", res, lambda: format_cheapest_minions(res, flat=args.flat), output_format)
        return 0

    if args.command == "forge-profit":
        catalog = sb_prices.load_recipe_catalog(instance_dir, refresh=refresh)
        res = compute_forge_profit(
            detail,
            catalog,
            prices,
            buy_mode=args.buy_mode,
            sell_mode=args.sell_mode,
            min_profit=args.min_profit,
            max_hours=args.max_hours,
            all_tiers=args.all_tiers,
            min_listings=args.min_listings,
            ironman=is_ironman,
            island_chests=island_chests,
            allow_volume_network=not is_ironman,
            refresh_volume=refresh,
            volume_cache_path=sb_volume.VOLUME_CACHE_PATH,
        )
        if mode_warning:
            res["mode_warning"] = mode_warning
        _emit_opt_output("forge-profit", res, lambda: format_forge_profit(res, top=args.top), output_format)
        return 0

    if args.command == "bits-roi":
        if detail is None and need_prices:
            prices = sb_prices.load_market_prices(refresh=refresh)
        catalog, _cat_stale = sb_bits.load_bits_shop_catalog(
            instance_dir, refresh=refresh
        )
        fame_ranks = (
            preloaded_fame_ranks
            if preloaded_fame_ranks is not None
            else sb_bits.load_fame_ranks(instance_dir, refresh=refresh)
        )
        shards_catalog = sb_prices.load_attribute_shards(instance_dir, refresh=refresh)
        items_by_id = sb_prices.load_hypixel_items(refresh=refresh)
        uuid, profile_name = _extract_identity(detail, cfg)
        community_center = (
            mc_local.read_skyblockapi_snapshot(instance_dir, uuid, profile_name).get(
                "community_center"
            )
            if instance_dir is not None and uuid
            else None
        )
        try:
            res = sb_bits.compute_bits_roi(
                prices,
                catalog,
                fame_ranks=fame_ranks,
                fame_rank=args.fame_rank,
                community_center=community_center,
                shards_catalog=shards_catalog,
                items_by_id=items_by_id,
                buy_mode=args.buy_mode,
                sell_mode=args.sell_mode,
                include_all=args.include_all,
                top=args.top,
                ironman=is_ironman,
                allow_volume_network=not is_ironman,
                refresh_volume=refresh,
                volume_cache_path=sb_volume.VOLUME_CACHE_PATH,
            )
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 2
        if mode_warning:
            res["mode_warning"] = mode_warning
        _emit_opt_output("bits-roi", res, lambda: sb_bits.format_bits_roi(res), output_format)
        return 0

    if args.command == "bestiary-plan":
        catalog, _cat_stale = sb_bestiary.load_bestiary_catalog(
            instance_dir, refresh=refresh
        )
        try:
            res = sb_bestiary.compute_bestiary_plan(
                detail,
                catalog,
                island=args.island,
                top=args.top,
                include_maxed=args.include_maxed,
            )
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 2
        if not catalog:
            warn_msg = "Bestiary catalog is empty (local neurepo/constants/bestiary.json not found and network fetch unavailable)."
            print(f"[!] {warn_msg}", file=sys.stderr)
            if isinstance(res, dict):
                res["catalog_empty"] = True
                if not res.get("diagnostic"):
                    res["diagnostic"] = warn_msg
        _emit_opt_output("bestiary-plan", res, lambda: sb_bestiary.format_bestiary_plan(res), output_format)
        return 0

    if args.command == "cheapest-pets":
        if detail is None and need_prices:
            prices = sb_prices.load_market_prices(refresh=refresh)
        pet_catalog, _pet_loaded = sb_pets.load_pet_catalog(
            instance_dir, refresh=refresh
        )
        pets_const, _const_loaded = sb_pets.load_pet_leveling_constants(
            instance_dir, refresh=refresh, allow_network=False
        )
        try:
            res = sb_pets.compute_cheapest_pets(
                detail,
                pet_catalog,
                prices,
                pets_const=pets_const,
                budget=args.budget,
                top=args.top,
                taming_cap=args.taming_cap,
                include_untradeable=args.include_untradeable,
                include_max_level=args.include_max_level,
                ironman=is_ironman,
            )
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 2
        if mode_warning:
            res["mode_warning"] = mode_warning
        _emit_opt_output("cheapest-pets", res, lambda: sb_pets.format_cheapest_pets(res), output_format)
        return 0

    if args.command == "essence-shop":
        if detail is None and need_prices:
            prices = sb_prices.load_market_prices(refresh=refresh)
        if args.gear or args.gear_filter:
            costs_catalog, _costs_stale = sb_essence.load_essence_costs_catalog(
                instance_dir, refresh=refresh
            )
            try:
                res = sb_essence.compute_gear_star_costs(
                    detail,
                    costs_catalog,
                    prices,
                    buy_mode=args.buy_mode,
                    gear_filter=args.gear_filter,
                    ironman=is_ironman,
                )
            except ValueError as exc:
                print(str(exc), file=sys.stderr)
                return 2
            if args.shop:
                shop_note = f"--shop '{args.shop}' is ignored in --gear mode."
                res["diagnostic"] = (
                    f"{res['diagnostic']} | {shop_note}"
                    if res.get("diagnostic")
                    else shop_note
                )
            if mode_warning:
                res["mode_warning"] = mode_warning
            _emit_opt_output("essence-shop", res, lambda: sb_essence.format_gear_star_costs(res), output_format)
            return 0
        shops_catalog, _shops_stale = sb_essence.load_essence_shops_catalog(
            instance_dir, refresh=refresh
        )
        try:
            res = sb_essence.compute_essence_shop_plan(
                detail,
                shops_catalog,
                prices,
                shop=args.shop,
                buy_mode=args.buy_mode,
                top=args.top,
                include_maxed=args.include_maxed,
                ironman=is_ironman,
            )
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 2
        if mode_warning:
            res["mode_warning"] = mode_warning
        _emit_opt_output("essence-shop", res, lambda: sb_essence.format_essence_shop_plan(res), output_format)
        return 0

    if args.command == "cheapest-sbxp":
        items_by_id = sb_prices.load_hypixel_items(refresh=refresh)
        neu_misc = sb_prices.load_neu_misc(instance_dir, refresh=refresh)
        catalog = sb_prices.load_recipe_catalog(instance_dir, refresh=refresh)
        shards_catalog = sb_prices.load_attribute_shards(instance_dir, refresh=refresh)
        pet_catalog, _pet_loaded = sb_pets.load_pet_catalog(
            instance_dir, refresh=refresh
        )
        pets_const, _const_loaded = sb_pets.load_pet_leveling_constants(
            instance_dir, refresh=refresh, allow_network=False
        )
        shops_catalog, _shops_stale = sb_essence.load_essence_shops_catalog(
            instance_dir, refresh=refresh
        )
        bestiary_catalog, _best_stale = sb_bestiary.load_bestiary_catalog(
            instance_dir, refresh=refresh
        )

        uuid, profile_name = _extract_identity(detail, cfg)
        user_attributes = (
            mc_local.read_skyblockapi_attributes(instance_dir, uuid, profile_name)
            if instance_dir is not None and uuid and profile_name
            else {}
        )
        placed_minions: list[dict] = []
        if instance_dir is not None and uuid and profile_name:
            try:
                sh_snap = mc_local.read_skyhanni_snapshot(
                    instance_dir, uuid, profile_name
                )
                placed_minions = list(sh_snap.get("placed_minions") or [])
            except Exception:
                placed_minions = []

        missing_mp_res = compute_missing_mp(
            detail,
            items_by_id,
            neu_misc,
            prices,
            buy_mode=args.buy_mode,
            budget=None,
            include_locked=args.include_locked,
            island_chests=island_chests,
            catalog=catalog,
            ironman=is_ironman,
        )
        museum_res = compute_donatable_museum(
            detail,
            items_by_id,
            prices,
            island_chests=island_chests,
        )
        minions_res = compute_cheapest_minions(
            detail,
            catalog,
            prices,
            buy_mode=args.buy_mode,
            top=0,
            island_chests=island_chests,
            placed_minions=placed_minions,
            ironman=is_ironman,
        )
        attributes_res = compute_cheapest_attributes(
            detail,
            shards_catalog,
            user_attributes,
            prices,
            buy_mode=args.buy_mode,
            budget=None,
            include_locked=args.include_locked,
            top=0,
            ironman=is_ironman,
        )
        pets_res = (
            None
            if is_ironman
            else sb_pets.compute_cheapest_pets(
                detail,
                pet_catalog,
                prices,
                pets_const=pets_const,
                budget=None,
                top=0,
            )
        )
        essence_res = sb_essence.compute_essence_shop_plan(
            detail,
            shops_catalog,
            prices,
            buy_mode=args.buy_mode,
            top=0,
            ironman=is_ironman,
        )
        bestiary_res = sb_bestiary.compute_bestiary_plan(
            detail,
            bestiary_catalog,
            top=0,
        )
        glacite_res = sb_mining.build_glacite_inspect(
            detail,
            instance_dir=instance_dir,
            prices=None if is_ironman else prices,
            ironman=is_ironman,
            buy_mode=args.buy_mode,
        )
        garden_res = sb_garden.build_garden_inspect(detail, instance_dir=instance_dir)
        fishing_res = sb_fishing.build_fishing_inspect(detail, instance_dir=instance_dir)

        try:
            res = sb_sbxp.compute_cheapest_sbxp(
                detail=detail,
                missing_mp_res=missing_mp_res,
                museum_res=museum_res,
                minions_res=minions_res,
                attributes_res=attributes_res,
                pets_res=pets_res,
                essence_res=essence_res,
                bestiary_res=bestiary_res,
                glacite_res=glacite_res,
                garden_res=garden_res,
                fishing_res=fishing_res,
                prices=prices,
                buy_mode=args.buy_mode,
                island_chests=island_chests,
                instance_dir=instance_dir,
                budget=args.budget,
                top=args.top,
                ironman=is_ironman,
            )
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 2
        if mode_warning:
            res["mode_warning"] = mode_warning
        _emit_opt_output("cheapest-sbxp", res, lambda: sb_sbxp.format_cheapest_sbxp(res), output_format)
        return 0

    if args.command == "garden-roi":
        if detail is None and need_prices and not is_ironman:
            prices = sb_prices.load_market_prices(refresh=refresh)
        try:
            res = sb_garden.compute_garden_roi(
                detail,
                prices,
                ironman=is_ironman,
                buy_mode=args.buy_mode,
                top=args.top,
                instance_dir=instance_dir,
            )
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 2
        if mode_warning:
            res["mode_warning"] = mode_warning
        _emit_opt_output("garden-roi", res, lambda: sb_garden.format_garden_roi(res), output_format)
        return 0

    if args.command == "greenhouse-plan":
        if detail is None and need_prices and not is_ironman:
            prices = sb_prices.load_market_prices(refresh=refresh)
        try:
            res = sb_garden.compute_greenhouse_plan(
                detail,
                prices,
                ironman=is_ironman,
                buy_mode=args.buy_mode,
                top=args.top,
                instance_dir=instance_dir,
            )
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 2
        if mode_warning:
            res["mode_warning"] = mode_warning
        _emit_opt_output("greenhouse-plan", res, lambda: sb_garden.format_greenhouse_plan(res), output_format)
        return 0

    if args.command == "garden-plots":
        res = sb_garden.compute_garden_plot_plan(
            detail,
            ironman=is_ironman,
            instance_dir=instance_dir,
        )
        if mode_warning:
            res["mode_warning"] = mode_warning
        render_arg = getattr(args, "render", None)
        if render_arg is not None:
            try:
                render_info = sb_garden_render.render_garden_grid(res, render_arg)
            except (RuntimeError, ValueError, OSError) as exc:
                print(str(exc), file=sys.stderr)
                return 2
            res["rendered_file"] = render_info["path"]
            res["render_format"] = render_info["format"]

        def _format_gplots_text() -> str:
            txt = sb_garden.format_garden_plot_plan(res)
            if res.get("rendered_file"):
                txt = f"{txt}\nRendered visual grid: {res['rendered_file']}"
            return txt

        _emit_opt_output("garden-plots", res, _format_gplots_text, output_format)
        return 0

    if args.command == "greenhouse-layout":
        raw_target_arg = getattr(args, "target", None)
        if raw_target_arg is not None:
            parsed_targets: list[str] | None = [
                t.strip() for t in str(raw_target_arg).split(",") if t.strip()
            ]
            effective_cli_goal = "target" if args.goal == "discover" else args.goal
        else:
            parsed_targets = None
            effective_cli_goal = args.goal

        raw_top_mode = (
            str(detail.get("mode") or "").strip().lower()
            if isinstance(detail, dict)
            else ""
        )
        raw_meta_mode = (
            str((detail.get("meta") or {}).get("mode") or "").strip().lower()
            if isinstance(detail, dict) and isinstance(detail.get("meta"), dict)
            else ""
        )
        eff_is_ironman = is_ironman or (
            mode_arg == "auto" and raw_top_mode in ("ironman", "stranded", "island", "bingo")
        )
        raw_mode_str = raw_meta_mode or raw_top_mode
        gh_mode = (
            (raw_mode_str if raw_mode_str in ("ironman", "stranded", "island", "bingo") else "ironman")
            if eff_is_ironman
            else "normal"
        )
        gh_profile = {
            "mode": gh_mode,
            "garden": (
                detail.get("garden")
                if isinstance(detail, dict) and isinstance(detail.get("garden"), dict)
                else {}
            ),
        }

        if detail is None and need_prices and not eff_is_ironman:
            prices = sb_prices.load_market_prices(refresh=refresh)

        try:
            res = sb_greenhouse.compute_greenhouse_layout(
                gh_profile,
                goal=effective_cli_goal,
                targets=parsed_targets,
                expand=args.expand,
                prices=None if eff_is_ironman else prices,
                allow_volume_network=(effective_cli_goal == "profit" and not eff_is_ironman),
                refresh_volume=refresh,
                volume_cache_path=sb_volume.VOLUME_CACHE_PATH,
                mc_dir=instance_dir,
                preset_name=args.preset,
                audit_presets=bool(args.audit_presets),
            )
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 2

        if mode_warning:
            res["mode_warning"] = mode_warning

        render_arg = getattr(args, "render", None)
        if render_arg is not None:
            out_path = (
                Path(sb_prices.CACHE_DIR) / "greenhouse_layout.png"
                if render_arg == "__DEFAULT__"
                else Path(render_arg)
            )
            try:
                saved_path = sb_greenhouse_render.render_greenhouse_image(
                    res,
                    out_path,
                    mc_dir=instance_dir,
                    allow_sprite_network=True,
                )
            except (ValueError, OSError) as exc:
                print(str(exc), file=sys.stderr)
                return 2
            res["render_path"] = str(saved_path)

        def _format_gh_layout_text() -> str:
            txt = sb_greenhouse.format_greenhouse_layout(res)
            if res.get("render_path"):
                txt = f"{txt}\nRendered 10x10 layout image: {res['render_path']}"
            return txt

        _emit_opt_output("greenhouse-layout", res, _format_gh_layout_text, output_format)
        return 0

    if args.command == "hotm-plan":
        try:
            res = sb_mining.compute_hotm_plan(
                detail,
                goal=args.goal,
                top=args.top,
                instance_dir=instance_dir,
            )
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 2
        if mode_warning:
            res["mode_warning"] = mode_warning
        _emit_opt_output("hotm-plan", res, lambda: sb_mining.format_hotm_plan(res), output_format)
        return 0

    if args.command == "hotf-plan":
        try:
            res = sb_foraging.compute_hotf_plan(
                detail,
                goal=args.goal,
                top=args.top,
                instance_dir=instance_dir,
            )
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 2
        if mode_warning:
            res["mode_warning"] = mode_warning
        _emit_opt_output("hotf-plan", res, lambda: sb_foraging.format_hotf_plan(res), output_format)
        return 0

    if args.command == "mining-gear":
        if detail is None and need_prices and not is_ironman:
            prices = sb_prices.load_market_prices(refresh=refresh)
        try:
            res = sb_mining.compute_mining_gear_plan(
                detail,
                prices,
                ironman=is_ironman,
                buy_mode=args.buy_mode,
                top=args.top,
                instance_dir=instance_dir,
            )
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 2
        if mode_warning:
            res["mode_warning"] = mode_warning
        _emit_opt_output("mining-gear", res, lambda: sb_mining.format_mining_gear_plan(res), output_format)
        return 0

    if args.command == "trophy-fishing":
        try:
            res = sb_fishing.compute_trophy_fishing_plan(
                detail,
                ironman=is_ironman,
                scope=args.scope,
                instance_dir=instance_dir,
            )
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 2
        if mode_warning:
            res["mode_warning"] = mode_warning
        _emit_opt_output("trophy-fishing", res, lambda: sb_fishing.format_trophy_fishing_plan(res), output_format)
        return 0

    if args.command == "dungeon-plan":
        if detail is None and need_prices and not is_ironman:
            prices = sb_prices.load_market_prices(refresh=refresh)
        try:
            res = sb_combat.compute_dungeon_plan(
                detail,
                prices,
                floor=args.floor,
                stored_xp=args.stored_xp,
                target=args.target,
                ironman=is_ironman,
                buy_mode=args.buy_mode,
                top=args.top,
                instance_dir=instance_dir,
            )
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 2
        if mode_warning:
            res["mode_warning"] = mode_warning
        _emit_opt_output("dungeon-plan", res, lambda: sb_combat.format_dungeon_plan(res), output_format)
        return 0

    if args.command == "slayer-plan":
        if detail is None and need_prices and not is_ironman:
            prices = sb_prices.load_market_prices(refresh=refresh)
        mayor_info = (
            mc_local.read_skyblockapi_election(instance_dir)
            if instance_dir is not None
            else None
        )
        try:
            res = sb_combat.compute_slayer_plan(
                detail,
                prices,
                boss=args.boss,
                stored_xp=args.stored_xp,
                target=args.target,
                mayor_info=mayor_info,
                ironman=is_ironman,
                buy_mode=args.buy_mode,
                top=args.top,
                instance_dir=instance_dir,
            )
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 2
        if mode_warning:
            res["mode_warning"] = mode_warning
        _emit_opt_output("slayer-plan", res, lambda: sb_combat.format_slayer_plan(res), output_format)
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
