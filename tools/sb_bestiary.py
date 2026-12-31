#!/usr/bin/env python3
"""Bestiary catalog loader, milestone tracker, and kill-target planner."""

from bisect import bisect_right
import math
from pathlib import Path
import sys
import time
import urllib.error

if sys.stdout is not None and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import sb_prices  # noqa: E402

BESTIARY_CACHE_TTL_SEC: int = 86400
CRITTERS_ISLANDS: tuple[str, ...] = ("foraging_2", "foraging_3", "lotus_atoll", "safari")
NEU_BESTIARY_URL: str = (
    "https://raw.githubusercontent.com/NotEnoughUpdates/NotEnoughUpdates-REPO/"
    "master/constants/bestiary.json"
)

ISLAND_ALIASES: dict[str, str] = {
    "hub": "hub",
    "galatea": "foraging_2",
    "moonglade": "foraging_2",
    "moonglade_marsh": "foraging_2",
    "foraging_2": "foraging_2",
    "torrhus": "foraging_3",
    "torrhus_canyon": "foraging_3",
    "foraging_3": "foraging_3",
    "crimson": "crimson_isle",
    "crimson_isle": "crimson_isle",
    "end": "combat_3",
    "the_end": "combat_3",
    "combat_3": "combat_3",
    "spider": "combat_1",
    "spiders_den": "combat_1",
    "spider_den": "combat_1",
    "combat_1": "combat_1",
    "dwarven": "mining_3",
    "dwarven_mines": "mining_3",
    "mining_3": "mining_3",
    "deep": "mining_2",
    "deep_caverns": "mining_2",
    "mining_2": "mining_2",
    "farming": "farming_1",
    "barn": "farming_1",
    "farming_islands": "farming_1",
    "the_farming_islands": "farming_1",
    "farming_1": "farming_1",
    "park": "foraging_1",
    "the_park": "foraging_1",
    "foraging_1": "foraging_1",
    "private": "dynamic",
    "island": "dynamic",
    "private_island": "dynamic",
    "dynamic": "dynamic",
    "crystal_hollows": "crystal_hollows",
    "ch": "crystal_hollows",
    "catacombs": "catacombs",
    "dungeons": "catacombs",
    "dungeon": "catacombs",
    "garden": "garden",
    "fishing": "fishing",
    "safari": "safari",
    "critter_safari": "safari",
    "lotus": "lotus_atoll",
    "lotus_atoll": "lotus_atoll",
    "spooky": "spooky_festival",
    "spooky_festival": "spooky_festival",
    "mytho": "mythological_creatures",
    "mythological": "mythological_creatures",
    "mythological_creatures": "mythological_creatures",
    "diana": "mythological_creatures",
    "jerry": "jerry",
    "jerrys_workshop": "jerry",
    "winter": "jerry",
    "kuudra": "kuudra",
}


def _safe_nonneg_int(val: object) -> int:
    if val is None or isinstance(val, bool):
        return 0
    if isinstance(val, int):
        return max(0, val)
    if isinstance(val, float):
        if not math.isfinite(val):
            return 0
        return max(0, int(val))
    try:
        return max(0, int(str(val).strip()))
    except (TypeError, ValueError):
        return 0


def _is_valid_bestiary_catalog(data: object) -> bool:
    if not isinstance(data, dict):
        return False
    brackets = data.get("brackets")
    if not isinstance(brackets, dict) or not brackets:
        return False
    for key, val in data.items():
        if key in ("brackets", "bracketSets") or not isinstance(val, dict):
            continue
        if val.get("hasSubcategories"):
            for sub_val in val.values():
                if (
                    isinstance(sub_val, dict)
                    and isinstance(sub_val.get("mobs"), list)
                    and len(sub_val["mobs"]) > 0
                ):
                    return True
        else:
            mobs = val.get("mobs")
            if isinstance(mobs, list) and len(mobs) > 0:
                return True
    return False


def load_bestiary_catalog(
    instance_dir: Path | None = None,
    *,
    cache_dir: Path | None = None,
    refresh: bool = False,
    allow_network: bool = True,
    fetcher=None,
) -> tuple[dict, bool]:
    """Load NEU bestiary.json from local NEUREPO, fresh 24h cache, GitHub raw, or stale cache."""
    if instance_dir is not None:
        local_path = (
            Path(instance_dir) / "skyhanni" / "neurepo" / "constants" / "bestiary.json"
        )
        if local_path.is_file():
            local_raw = sb_prices._read_json_safe(local_path)
            if _is_valid_bestiary_catalog(local_raw):
                return local_raw, False

    cache_root = Path(cache_dir) if cache_dir is not None else sb_prices.CACHE_DIR
    cache_path = cache_root / "neu_bestiary.json"

    if not refresh and cache_path.exists():
        try:
            age = time.time() - cache_path.stat().st_mtime
        except OSError:
            age = BESTIARY_CACHE_TTL_SEC + 1
        if age < BESTIARY_CACHE_TTL_SEC:
            cached = sb_prices._read_json_safe(cache_path)
            if _is_valid_bestiary_catalog(cached):
                return cached, False

    if allow_network:
        fn = fetcher or sb_prices._default_fetch_json
        try:
            remote_raw = fn(NEU_BESTIARY_URL)
            if _is_valid_bestiary_catalog(remote_raw):
                sb_prices._write_json_atomic(cache_path, remote_raw)
                return remote_raw, False
        except (
            urllib.error.URLError,
            TimeoutError,
            OSError,
            ValueError,
            TypeError,
        ):
            pass

    stale = sb_prices._read_json_safe(cache_path)
    if _is_valid_bestiary_catalog(stale):
        return stale, True
    return {}, True


def _resolve_thresholds(
    entry: dict,
    island_key: str,
    brackets: dict,
    critters: dict,
) -> tuple[list[int], bool]:
    cap = _safe_nonneg_int(entry.get("cap"))
    raw_bracket = entry.get("bracket")
    if raw_bracket is None or isinstance(raw_bracket, bool):
        return ([cap] if cap > 0 else []), False
    bracket_key = str(raw_bracket).strip()

    critter_scale = critters.get(bracket_key)
    has_explicit_critters = (
        entry.get("bracketSet") == "CRITTERS" or entry.get("bracketType") == "CRITTERS"
    )
    use_critters = (
        isinstance(critter_scale, list)
        and len(critter_scale) > 0
        and (
            has_explicit_critters
            or (
                cap > 0
                and cap == _safe_nonneg_int(critter_scale[-1])
                and island_key in CRITTERS_ISLANDS
            )
        )
    )
    if use_critters:
        thresholds = [
            _safe_nonneg_int(x)
            for x in critter_scale
            if _safe_nonneg_int(x) > 0 and (cap == 0 or _safe_nonneg_int(x) <= cap)
        ]
        if cap > 0 and (not thresholds or thresholds[-1] != cap):
            thresholds.append(cap)
        return thresholds, True

    std_scale = brackets.get(bracket_key)
    thresholds: list[int] = []
    if isinstance(std_scale, list):
        for val in std_scale:
            iv = _safe_nonneg_int(val)
            if 0 < iv <= cap:
                thresholds.append(iv)
    if cap > 0 and (not thresholds or thresholds[-1] != cap):
        thresholds.append(cap)
    return thresholds, False


def _parse_family_entries(
    raw_mobs: object,
    *,
    island_key: str,
    island_name: str,
    subcategory_key: str | None,
    subcategory_name: str | None,
    brackets: dict,
    critters: dict,
) -> list[dict]:
    if not isinstance(raw_mobs, list):
        return []
    out: list[dict] = []
    for entry in raw_mobs:
        if not isinstance(entry, dict):
            continue
        mobs = [str(m).strip() for m in (entry.get("mobs") or []) if str(m).strip()]
        thresholds, is_critters = _resolve_thresholds(
            entry, island_key, brackets, critters
        )
        if not thresholds:
            continue
        name = sb_prices._strip_mc(str(entry.get("name") or "")).strip()
        if not name:
            name = mobs[0] if mobs else "Unknown"
        raw_bracket = entry.get("bracket")
        bracket_val = (
            int(raw_bracket)
            if isinstance(raw_bracket, int) and not isinstance(raw_bracket, bool)
            else str(raw_bracket or "").strip()
        )
        out.append(
            {
                "name": name,
                "island_key": island_key,
                "island_name": island_name,
                "subcategory_key": subcategory_key,
                "subcategory_name": subcategory_name,
                "mobs": mobs,
                "bracket": bracket_val,
                "cap": _safe_nonneg_int(entry.get("cap")),
                "is_critters": is_critters,
                "scale": "Critter" if is_critters else "Combat",
                "thresholds": thresholds,
                "max_tier": len(thresholds),
            }
        )
    return out


def parse_bestiary_families(bestiary_catalog: dict) -> list[dict]:
    """Parse all bestiary families across islands, dynamic (Private Island), and subcategories."""
    if not isinstance(bestiary_catalog, dict):
        return []
    brackets = (
        bestiary_catalog.get("brackets")
        if isinstance(bestiary_catalog.get("brackets"), dict)
        else {}
    )
    bracket_sets = (
        bestiary_catalog.get("bracketSets")
        if isinstance(bestiary_catalog.get("bracketSets"), dict)
        else {}
    )
    critters = (
        bracket_sets.get("CRITTERS")
        if isinstance(bracket_sets.get("CRITTERS"), dict)
        else {}
    )

    families: list[dict] = []
    for island_key, island_val in bestiary_catalog.items():
        if island_key in ("brackets", "bracketSets") or not isinstance(island_val, dict):
            continue
        island_name = (
            sb_prices._strip_mc(str(island_val.get("name") or island_key)).strip()
            or island_key
        )
        if island_val.get("hasSubcategories"):
            for sub_key, sub_val in island_val.items():
                if not isinstance(sub_val, dict) or "mobs" not in sub_val:
                    continue
                sub_name = (
                    sb_prices._strip_mc(str(sub_val.get("name") or sub_key)).strip()
                    or sub_key
                )
                families.extend(
                    _parse_family_entries(
                        sub_val.get("mobs"),
                        island_key=island_key,
                        island_name=island_name,
                        subcategory_key=sub_key,
                        subcategory_name=sub_name,
                        brackets=brackets,
                        critters=critters,
                    )
                )
        else:
            families.extend(
                _parse_family_entries(
                    island_val.get("mobs"),
                    island_key=island_key,
                    island_name=island_name,
                    subcategory_key=None,
                    subcategory_name=None,
                    brackets=brackets,
                    critters=critters,
                )
            )
    return families


def _resolve_island_filter(island: str | None) -> tuple[str | None, str | None, str | None]:
    """Return (display_filter, resolved_island_key, raw_substring_lower)."""
    if island is None:
        return None, None, None
    raw = str(island).strip()
    if not raw:
        return None, None, None
    norm = raw.lower().replace("'", "").replace("-", "_").replace(" ", "_")
    while "__" in norm:
        norm = norm.replace("__", "_")
    if norm in ISLAND_ALIASES:
        resolved = ISLAND_ALIASES[norm]
        return resolved, resolved, None
    return raw, None, raw.lower()


def compute_bestiary_plan(
    detail: dict | None,
    bestiary_catalog: dict,
    *,
    island: str | None = None,
    top: int = 15,
    include_maxed: bool = False,
) -> dict:
    """Rank next Bestiary family tier-ups by kills needed and compute milestone progress."""
    if isinstance(top, bool) or (top is not None and top < 0):
        raise ValueError("--top must be >= 0 (use 0 to show all rows).")

    families = parse_bestiary_families(bestiary_catalog)
    bestiary_block = detail.get("bestiary") if isinstance(detail, dict) else None
    raw_kills = bestiary_block.get("kills") if isinstance(bestiary_block, dict) else None
    kills_map = raw_kills if isinstance(raw_kills, dict) else {}

    known_mob_ids: set[str] = set()
    evaluated: list[dict] = []
    for fam in families:
        known_mob_ids.update(fam["mobs"])
        kills = sum(_safe_nonneg_int(kills_map.get(m)) for m in fam["mobs"])
        thresholds = fam["thresholds"]
        max_tier = fam["max_tier"]
        current_tier = bisect_right(thresholds, kills)
        is_maxed = current_tier >= max_tier
        next_tier_threshold = None if is_maxed else thresholds[current_tier]
        kills_to_next_tier = (
            0 if is_maxed else max(0, next_tier_threshold - kills)
        )
        effective_sb_xp = 0.0 if is_maxed else 1.1

        evaluated.append(
            {
                **fam,
                "kills": kills,
                "current_tier": current_tier,
                "is_maxed": is_maxed,
                "next_tier_threshold": next_tier_threshold,
                "kills_to_next_tier": kills_to_next_tier,
                "effective_sb_xp": effective_sb_xp,
            }
        )

    total_tiers_unlocked = sum(row["current_tier"] for row in evaluated)
    total_max_tiers = sum(row["max_tier"] for row in evaluated)
    current_milestone = total_tiers_unlocked // 10
    tiers_to_next_milestone = 10 - (total_tiers_unlocked % 10)
    milestones_to_next_sb_xp = 10 - (current_milestone % 10)

    unmatched_keys = sorted(
        str(k)
        for k, v in kills_map.items()
        if str(k) not in known_mob_ids and _safe_nonneg_int(v) > 0
    )

    island_filter, resolved_key, raw_sub = _resolve_island_filter(island)
    if resolved_key is not None:
        filtered = [
            row for row in evaluated if row["island_key"].lower() == resolved_key
        ]
    elif raw_sub is not None:
        filtered = [
            row
            for row in evaluated
            if raw_sub in row["island_key"].lower()
            or raw_sub in row["island_name"].lower()
            or (
                row["subcategory_key"]
                and raw_sub in str(row["subcategory_key"]).lower()
            )
            or (
                row["subcategory_name"]
                and raw_sub in str(row["subcategory_name"]).lower()
            )
        ]
    else:
        filtered = list(evaluated)

    hidden_maxed_count = (
        0 if include_maxed else sum(1 for row in filtered if row["is_maxed"])
    )
    non_maxed = [row for row in filtered if not row["is_maxed"]]
    non_maxed.sort(
        key=lambda r: (r["kills_to_next_tier"], -r["current_tier"], r["name"].lower())
    )

    if include_maxed:
        maxed_rows = [row for row in filtered if row["is_maxed"]]
        maxed_rows.sort(key=lambda r: (-r["current_tier"], r["name"].lower()))
        ranked = non_maxed + maxed_rows
    else:
        ranked = non_maxed

    total_matching = len(ranked)
    displayed = ranked[:top] if (top is not None and top > 0) else ranked

    diag_parts: list[str] = []
    catalog_empty = not bool(bestiary_catalog)
    if catalog_empty:
        diag_parts.append(
            "Bestiary catalog is empty (local neurepo/constants/bestiary.json not found and network fetch unavailable)."
        )
    if detail is None or not isinstance(raw_kills, dict):
        diag_parts.append("No bestiary kill data in profile detail (assuming 0 kills).")
    if unmatched_keys:
        preview = ", ".join(unmatched_keys[:5])
        suffix = f" (+{len(unmatched_keys) - 5} more)" if len(unmatched_keys) > 5 else ""
        diag_parts.append(
            f"{len(unmatched_keys)} unmatched kill key(s) ignored: {preview}{suffix}"
        )
    if island_filter and not filtered:
        diag_parts.append(f"No bestiary families matched island '{island}'.")

    return {
        "catalog_empty": catalog_empty,
        "total_tiers_unlocked": total_tiers_unlocked,
        "total_max_tiers": total_max_tiers,
        "current_milestone": current_milestone,
        "tiers_to_next_milestone": tiers_to_next_milestone,
        "milestones_to_next_sb_xp": milestones_to_next_sb_xp,
        "families": displayed,
        "total_matching": total_matching,
        "hidden_maxed_count": hidden_maxed_count,
        "unmatched_keys": unmatched_keys,
        "island_filter": island_filter,
        "include_maxed": include_maxed,
        "diagnostic": " | ".join(diag_parts),
    }


def _format_island_label(row: dict) -> str:
    island_name = str(row.get("island_name") or row.get("island_key") or "")
    sub_name = row.get("subcategory_name")
    if sub_name and sub_name.lower() != island_name.lower():
        return f"{island_name} / {sub_name}"
    return island_name


def format_bestiary_plan(res: dict) -> str:
    """Format Bestiary milestone summary and ranked kill-target table for CLI output."""
    lines: list[str] = ["=== Bestiary Milestone & Kill-Target Planner ==="]
    unlocked = int(res.get("total_tiers_unlocked") or 0)
    max_tiers = int(res.get("total_max_tiers") or 0)
    milestone = int(res.get("current_milestone") or 0)
    to_next_ms = int(res.get("tiers_to_next_milestone") or 0)
    to_next_xp = int(res.get("milestones_to_next_sb_xp") or 0)

    tier_word = "tier" if to_next_ms == 1 else "tiers"
    ms_word = "milestone" if to_next_xp == 1 else "milestones"
    lines.append(
        f"Progress: {unlocked}/{max_tiers} tiers | Milestone {milestone} "
        f"({to_next_ms} {tier_word} to Milestone {milestone + 1}; "
        f"{to_next_xp} {ms_word} to next +10 SB XP)"
    )
    if res.get("island_filter"):
        lines.append(f"Island filter: {res['island_filter']}")
    if res.get("diagnostic"):
        lines.append(f"[INFO] {res['diagnostic']}")

    families = res.get("families") or []
    lines.append("")
    if not families:
        lines.append("  (no matching Bestiary families)")
    else:
        lines.append(
            f"  {'Family':<24} {'Island':<26} {'Scale':<8} {'Tier':>6} {'Kills':>9} {'Next':>9} {'Need':>9}"
        )
        for row in families:
            name = str(row["name"])
            if len(name) > 24:
                name = name[:21] + "..."
            isl = _format_island_label(row)
            if len(isl) > 26:
                isl = isl[:23] + "..."
            scale = str(row.get("scale") or "Combat")
            tier_str = f"{row['current_tier']}/{row['max_tier']}"
            kills_str = f"{row['kills']:,}"
            if row["is_maxed"]:
                next_str = "-"
                need_str = "MAX"
            else:
                next_str = f"{row['next_tier_threshold']:,}"
                need_str = f"{row['kills_to_next_tier']:,}"
            lines.append(
                f"  {name:<24} {isl:<26} {scale:<8} {tier_str:>6} {kills_str:>9} {next_str:>9} {need_str:>9}"
            )

    shown = len(families)
    total_matching = int(res.get("total_matching") or 0)
    hidden_maxed = int(res.get("hidden_maxed_count") or 0)
    footer_notes: list[str] = []
    if shown < total_matching:
        footer_notes.append(f"showing {shown} of {total_matching} targets (pass --top 0 for all)")
    if hidden_maxed > 0 and not res.get("include_maxed"):
        footer_notes.append(f"{hidden_maxed} maxed hidden (pass --include-maxed to show)")
    if footer_notes:
        lines.append(f"({'; '.join(footer_notes)})")
    return "\n".join(lines)
