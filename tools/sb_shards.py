#!/usr/bin/env python3
"""Dynamic, content-aware Hunting Attribute Shard advisor engine."""

import json
import re
import sys
from pathlib import Path

if sys.stdout is not None and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from nbt_parser import strip_mc  # noqa: E402
from sb_constants import DEFAULT_ATTRIBUTE_LEVELLING, HUNTING_REQ_BY_RARITY  # noqa: E402
import sb_prices  # noqa: E402

SHARD_LORE_SCHEMA_VERSION: int = 1

_RARITY_ORDER: dict[str, int] = {
    "COMMON": 0,
    "UNCOMMON": 1,
    "RARE": 2,
    "EPIC": 3,
    "LEGENDARY": 4,
}
_RARITY_SHORT: dict[str, str] = {
    "COMMON": "C",
    "UNCOMMON": "U",
    "RARE": "R",
    "EPIC": "E",
    "LEGENDARY": "L",
}
_WHITESPACE_RE = re.compile(r"\s+")
_FOOTER_PREFIXES = (
    "you can syphon",
    "hunting box",
    "right-click",
    "shift right-click",
)

CONTENT_DOMAINS: dict[str, dict] = {
    "dungeons": {
        "primary": (
            "catacombs",
            "dungeon",
            "wither",
            "undead",
            "skeletal",
            "knockback",
            "killing a prince",
            "killing a bat",
            "blessing",
            "rng meter",
        ),
        "secondary": (
            "vitality",
            "true defense",
            "attack speed",
            "melee damage",
            "ranged weapons",
            "life recovery",
            "mana regeneration",
            "mana steal",
            "bosses and mini-bosses",
            "damage when at full health",
            "grants +1 speed",
            "grants +2 health",
            "grants +1 intelligence",
            "intelligence is increased",
            "grants +1 strength",
            "strength is increased",
            "defense is increased",
            "crit damage",
            "combat wisdom",
        ),
        "exclude_phrases": (
            "while on foraging",
            "while on mining",
            "while on fishing",
            "while in the garden",
            "while in the end",
            "while in the backwater",
            "while on combat",
            "mining speed",
            "fishing speed",
            "chocolate factory",
            "against aquatic",
            "against animal",
            "against arthropod",
            "against woodland",
            "against frozen",
            "against mythological",
            "against cubic",
            "against pest",
            "against airborne",
            "against arcane",
            "against subterranean",
            "against elusive",
            "against construct",
            "against magmatic",
            "against infernal",
            "dragon shortbow",
        ),
    },
    "slayer": {
        "primary": (
            "slayer",
            "rng meter",
            "undead",
            "arthropod",
            "infernal",
            "ender mobs",
            "cocooning",
            "spider pet",
            "tarantula pet",
            "enderman",
        ),
        "secondary": (
            "vitality",
            "true defense",
            "attack speed",
            "melee damage",
            "life recovery",
            "mana regeneration",
            "mana steal",
            "combat wisdom",
            "bosses and mini-bosses",
            "damage when at full health",
            "magic find",
            "grants +1 strength",
            "strength is increased",
            "crit damage",
            "grants +2 health",
            "defense is increased",
            "grants +1 intelligence",
            "intelligence is increased",
            "grants +1 speed",
        ),
        "exclude_phrases": (
            "while on foraging",
            "while on mining",
            "while on fishing",
            "while in the garden",
            "while in the end",
            "while in the backwater",
            "foraging islands",
            "fishing islands",
            "mining islands",
            "mining speed",
            "fishing speed",
            "chocolate factory",
            "against aquatic",
            "against animal",
            "against woodland",
            "against frozen",
            "against mythological",
            "against cubic",
            "against pest",
            "against airborne",
            "against arcane",
            "against subterranean",
            "against elusive",
            "against construct",
            "against magmatic",
            "against skeletal",
            "undead essence",
            "dragon shortbow",
        ),
    },
    "mining": {
        "primary": (
            "mining fortune",
            "mining speed",
            "mining spread",
            "gemstone",
            "pristine",
            "hotm",
            "heart of the mountain",
            "mithril",
            "glacite",
            "divan",
            "pickaxe",
            "ore fortune",
            "block fortune",
            "crystal hollows",
            "crystal nucleus",
            "cold resistance",
            "heat resistance",
            "suspicious scrap",
            "refined mineral",
            "goblin",
            "fossil",
            "powder",
            "fiesta",
            "mining wisdom",
        ),
        "secondary": (
            "ultimate dna",
            "sack size",
            "grants +1 speed",
            "mana regeneration",
        ),
        "exclude_phrases": (
            "fishing speed",
            "sea creature",
            "trophy",
            "double hook",
            "fishing islands",
            "foraging islands",
            "combat islands",
        ),
    },
    "farming": {
        "primary": (
            "farming fortune",
            "farming wisdom",
            "garden",
            "crop",
            "pest",
            "compost",
            "overbloom",
            "greenhouse",
            "nether wart",
            "warty",
            "sprayonator",
            "atmospheric filter",
            "vinyl",
            "chocolate",
            "rabbit",
            "hoppity",
        ),
        "secondary": (
            "ultimate dna",
            "sack size",
            "grants +1 speed",
        ),
        "exclude_phrases": (
            "fishing",
            "sea creature",
            "mining",
            "foraging",
        ),
    },
    "foraging": {
        "primary": (
            "foraging fortune",
            "foraging wisdom",
            "sweep",
            "fig ",
            "mangrove",
            "helix",
            "tree gift",
            "trees",
            "tree with",
            "chop",
            "timber",
            "galatea",
            "heart of the forest",
            "whispers",
            "moonglade",
            "torrhus",
            "starlyn",
            "honeycomb",
            "honeyhive",
            "foraging islands",
            "safari",
            "forest essence",
            "salts",
            "axe",
        ),
        "secondary": (
            "ultimate dna",
            "grants +1 speed",
            "magic find while on foraging",
        ),
        "exclude_phrases": (
            "fishing speed",
            "sea creature",
            "pressure resistance",
            "hunting axes",
            "mining",
        ),
    },
    "fishing": {
        "primary": (
            "fishing",
            "sea creature",
            "double hook",
            "trophy",
            "treasure chance",
            "treasure catches",
            "junk catches",
            "bait",
            "chum",
            "bucket",
            "respiration",
            "pressure resistance",
            "golden fish",
            "yeti",
            "titanoboa",
            "wiki tiki",
            "bayou",
            "lotus",
            "wet book",
            "flexbones",
            "crimson hook",
            "vanquisher",
            "shinyfish",
            "sea lumies",
            "aquatic",
        ),
        "secondary": (
            "grants +1 speed",
            "sack size",
            "magic find while on fishing",
        ),
        "exclude_phrases": (
            "chocolate",
            "garden",
        ),
    },
    "kuudra": {
        "primary": (
            "kuudra",
            "crimson",
            "infernal",
            "magmatic",
            "knockback",
            "heavy pearl",
            "matriarch",
            "vanquisher",
            "mana costs",
            "lifeline",
        ),
        "secondary": (
            "vitality",
            "true defense",
            "attack speed",
            "melee damage",
            "ranged weapons",
            "mana regeneration",
            "mana steal",
            "bosses and mini-bosses",
            "damage when at full health",
            "magic find",
            "grants +1 strength",
            "strength is increased",
            "crit damage",
            "grants +2 health",
            "defense is increased",
            "grants +1 intelligence",
            "intelligence is increased",
            "grants +1 speed",
        ),
        "exclude_phrases": (
            "while on foraging",
            "while on mining",
            "while on fishing",
            "while in the garden",
            "while in the end",
            "while in the backwater",
            "mining speed",
            "fishing speed",
            "double hook",
            "sea creature",
            "chocolate factory",
            "against aquatic",
            "against animal",
            "against arthropod",
            "against woodland",
            "against frozen",
            "against mythological",
            "against cubic",
            "against pest",
            "against airborne",
            "against arcane",
            "against subterranean",
            "against elusive",
            "against construct",
            "against skeletal",
            "against undead",
            "dragon shortbow",
        ),
    },
    "combat": {
        "primary": (
            "combat wisdom",
            "melee damage",
            "ranged weapons",
            "attack speed",
            "crit damage",
            "bosses and mini-bosses",
            "damage when at full health",
            "knockback",
            "true defense",
            "vitality",
            "life recovery",
            "mana steal",
        ),
        "secondary": (
            "grants +1 strength",
            "strength is increased",
            "grants +2 health",
            "defense is increased",
            "grants +1 intelligence",
            "intelligence is increased",
            "grants +1 speed",
            "pet growth from combat",
            "experience orbs",
        ),
        "exclude_phrases": (
            "foraging islands",
            "fishing islands",
            "mining islands",
            "hunting axes",
            "axe gains",
            "double hook",
            "sea creature",
        ),
    },
    "hunting": {
        "primary": (
            "hunting",
            "tracking",
            "black hole",
            "lasso",
            "trap",
            "reptile fusion",
            "karma",
            "salts",
            "charm chance",
            "safari",
            "rainbow feather",
        ),
        "secondary": (
            "grants +1 speed",
            "magic find",
            "echo of tracking",
        ),
        "exclude_phrases": (
            "fishing speed",
            "sea creature",
        ),
    },
    "magic-find": {
        "primary": (
            "magic find",
            "rng meter",
            "rare items",
            "double loot",
            "bonus score",
            "boss rewards",
            "ananke",
            "dyes",
            "treasure chance",
            "outstanding",
            "overbloom",
            "rare crops",
        ),
        "secondary": (
            "tracking",
        ),
        "exclude_phrases": (
            "chocolate",
            "rabbit",
            "cookie",
        ),
    },
}

CONTENT_DOMAIN_ALIASES: dict[str, str] = {
    "f7": "dungeons",
    "m7": "dungeons",
    "cata": "dungeons",
    "catacombs": "dungeons",
    "dungeon": "dungeons",
    "rev": "slayer",
    "sven": "slayer",
    "eman": "slayer",
    "blaze": "slayer",
    "slayers": "slayer",
    "mf": "magic-find",
    "magic_find": "magic-find",
    "garden": "farming",
    "galatea": "foraging",
    "crimson": "kuudra",
    "hunt": "hunting",
}


def resolve_content_domain(raw: str | None) -> str | None:
    """Normalize a user-supplied content domain or alias to a canonical key in CONTENT_DOMAINS."""
    if raw is None:
        return None
    norm = str(raw).strip().lower().replace("_", "-")
    if not norm:
        return None
    if norm in CONTENT_DOMAINS:
        return norm
    return CONTENT_DOMAIN_ALIASES.get(norm)


def _is_footer_line(line: str) -> bool:
    low = line.lower()
    return any(low.startswith(prefix) for prefix in _FOOTER_PREFIXES) or "shard (id " in low


def extract_shard_effect(lore: list[str] | None) -> tuple[str, str]:
    """Extract (ability_title, effect_text) from NEU shard item lore."""
    if not isinstance(lore, list) or not lore:
        return ("", "")

    cleaned = [_WHITESPACE_RE.sub(" ", strip_mc(line)).strip() for line in lore]
    if not cleaned[0] or _is_footer_line(cleaned[0]):
        return ("", "")

    ability = cleaned[0]
    effect_lines: list[str] = []
    for line in cleaned[1:]:
        if not line:
            if effect_lines:
                break
            continue
        if _is_footer_line(line):
            break
        effect_lines.append(line)
    return (ability, " ".join(effect_lines))


def load_shard_lore_map(
    shards_catalog: dict,
    *,
    instance_dir: Path | None = None,
    cache_path: Path | None = None,
    refresh: bool = False,
) -> tuple[dict[str, dict], bool]:
    """Load level-1 shard ability/effect lore from local NEU items dir with fingerprint cache."""
    if not (shards_catalog or {}).get("attributes"):
        return ({}, False)

    items_dir, _src = sb_prices._resolve_items_dir(instance_dir)
    if items_dir is None:
        return ({}, False)

    fp = sb_prices._items_dir_fingerprint(items_dir)
    target_cache = Path(cache_path) if cache_path is not None else (sb_prices.CACHE_DIR / "shard_lore.json")

    if not refresh and target_cache.exists():
        cached = sb_prices._read_json_safe(target_cache)
        if (
            isinstance(cached, dict)
            and cached.get("schema_version") == SHARD_LORE_SCHEMA_VERSION
            and cached.get("fingerprint") == fp
            and isinstance(cached.get("lore"), dict)
            and bool(cached.get("lore"))
        ):
            return (cached["lore"], True)

    lore_map: dict[str, dict] = {}
    for attr in (shards_catalog or {}).get("attributes") or []:
        if not isinstance(attr, dict):
            continue
        shard_id = str(attr.get("shardId") or "").strip().lower()
        internal_name = str(attr.get("internalName") or "").strip()
        if not shard_id or not internal_name:
            continue
        item_path = items_dir / f"{internal_name}.json"
        if not item_path.is_file():
            continue
        try:
            with open(item_path, "r", encoding="utf-8", errors="replace") as handle:
                data = json.load(handle)
        except (OSError, json.JSONDecodeError, ValueError):
            continue
        ability, effect = extract_shard_effect(data.get("lore") if isinstance(data, dict) else None)
        lore_map[shard_id] = {
            "ability": ability or str(attr.get("abilityName") or "").strip(),
            "effect": effect,
        }

    if lore_map:
        sb_prices._write_json_atomic(
            target_cache,
            {
                "schema_version": SHARD_LORE_SCHEMA_VERSION,
                "fingerprint": fp,
                "lore": lore_map,
            },
        )
    return (lore_map, bool(lore_map))


def _clamp_nonneg_int(val) -> int:
    try:
        return max(0, int(val))
    except (TypeError, ValueError):
        return 0


def _normalize_user_attributes(user_attributes: dict[str, dict] | None) -> dict[str, dict]:
    norm: dict[str, dict] = {}
    for raw_k, raw_v in (user_attributes or {}).items():
        if not isinstance(raw_v, dict):
            continue
        key = str(raw_k).strip().lower().removeprefix("attribute:")
        if key:
            norm[key] = raw_v
    return norm


def _extract_hunting_level(detail: dict | None) -> tuple[bool, bool, int]:
    """Return (api_loaded, skills_enabled, hunting_level) from profile detail."""
    if not isinstance(detail, dict) or not isinstance(detail.get("leveling"), dict):
        return (False, False, 0)
    meta = detail.get("meta") if isinstance(detail.get("meta"), dict) else {}
    vis = meta.get("api_visibility") if isinstance(meta.get("api_visibility"), dict) else {}
    skills_enabled = vis.get("skills", True) is not False
    skills = detail["leveling"].get("skills")
    entry = skills.get("hunting") if isinstance(skills, dict) else None
    if isinstance(entry, dict):
        return (True, skills_enabled, _clamp_nonneg_int(entry.get("level")))
    if isinstance(entry, (int, float)):
        return (True, skills_enabled, _clamp_nonneg_int(entry))
    return (True, skills_enabled, 0)


def _extract_cash_baseline(detail: dict | None, budget: float | None) -> tuple[float | None, str]:
    if budget is not None:
        return (float(budget), "budget")
    if isinstance(detail, dict) and isinstance(detail.get("economy"), dict):
        raw_cash = detail["economy"].get("total_cash")
        if raw_cash is not None:
            try:
                return (float(raw_cash), "profile")
            except (TypeError, ValueError):
                pass
    return (None, "none")


def _resolve_increments(levelling: dict[str, list[int]], rarity: str) -> list[int]:
    return levelling.get(rarity) or DEFAULT_ATTRIBUTE_LEVELLING.get(rarity) or []


def classify_affordability(
    cost: float | None,
    cash_baseline: float | None,
    *,
    current_level: int,
    buy_count: int,
    target_level: int = 10,
) -> tuple[float | None, str]:
    """Classify upgrade affordability relative to cash_baseline."""
    if current_level >= 10:
        return (None, "MAXED")
    if current_level >= target_level:
        return (None, "REACHED")
    if buy_count <= 0:
        return (0.0, "FREE IN BOX")
    if cost is None:
        return (None, "NO BZ PRICE")
    if cash_baseline is None or cash_baseline <= 0:
        return (None, "N/A")
    pct = (float(cost) / float(cash_baseline)) * 100.0
    if pct <= 5.0:
        return (pct, "CHEAP")
    if pct <= 20.0:
        return (pct, "MODERATE")
    return (pct, "HEAVY")


def _compute_milestone(
    *,
    current_level: int,
    syphoned: int,
    owned: int,
    increments: list[int],
    milestone_level: int,
    unit_price: float | None,
    cash_baseline: float | None,
    ironman: bool = False,
) -> dict:
    if current_level >= milestone_level:
        shards_needed = 0
        owned_used = 0
        buy_count = 0
        cost: float | None = None if ironman else 0.0
    else:
        total_req = sum(increments[:milestone_level])
        shards_needed = max(0, total_req - syphoned)
        owned_used = min(owned, shards_needed)
        buy_count = shards_needed - owned_used
        if ironman:
            cost = None
        elif buy_count == 0:
            cost = 0.0
        elif unit_price is not None:
            cost = float(buy_count) * float(unit_price)
        else:
            cost = None

    if ironman:
        pct = None
        if current_level >= 10:
            affordability = "MAXED"
        elif current_level >= milestone_level:
            affordability = "REACHED"
        elif buy_count <= 0:
            affordability = "FREE IN BOX"
        else:
            affordability = f"NEED {buy_count}"
    else:
        pct, affordability = classify_affordability(
            cost,
            cash_baseline,
            current_level=current_level,
            buy_count=buy_count,
            target_level=milestone_level,
        )
    return {
        "level": milestone_level,
        "shards_needed": shards_needed,
        "owned_used": owned_used,
        "buy_count": buy_count,
        "cost": cost,
        "pct_of_cash": pct,
        "affordability": affordability,
    }


def _resolve_shard_query(query: str, attrs_raw: list[dict]) -> list[dict]:
    needle = str(query or "").strip().lower()
    if not needle:
        return []

    exact_id = [
        a for a in attrs_raw if str(a.get("shardId") or "").strip().lower() == needle
    ]
    if exact_id:
        return exact_id

    exact_name = [
        a
        for a in attrs_raw
        if needle
        in (
            str(a.get("displayName") or "").strip().lower(),
            str(a.get("abilityName") or "").strip().lower(),
            str(a.get("bazaarName") or "").strip().lower(),
        )
    ]
    if exact_name:
        return exact_name

    partial = [
        a
        for a in attrs_raw
        if needle in str(a.get("displayName") or "").strip().lower()
        or needle in str(a.get("abilityName") or "").strip().lower()
        or needle in str(a.get("bazaarName") or "").strip().lower()
        or needle in str(a.get("shardId") or "").strip().lower()
    ]
    partial.sort(key=lambda a: (len(str(a.get("displayName") or "")), str(a.get("shardId") or "")))
    return partial


def _score_domain_match(
    domain_cfg: dict,
    *,
    display_name: str,
    ability_text: str,
    effect_text: str,
) -> tuple[str | None, int]:
    haystack = (
        f"{ability_text or ''} {effect_text}"
        if (effect_text or "").strip()
        else f"{display_name or ''} {ability_text or ''}"
    ).lower()
    for excl in domain_cfg.get("exclude_phrases") or ():
        if excl in haystack:
            return (None, 0)

    primary_hits = sum(1 for kw in (domain_cfg.get("primary") or ()) if kw in haystack)
    if primary_hits > 0:
        return ("Direct", 2 + primary_hits)

    secondary_hits = sum(1 for kw in (domain_cfg.get("secondary") or ()) if kw in haystack)
    if secondary_hits > 0:
        return ("Stat", 1)

    return (None, 0)


def _build_plan_entry(
    attr: dict,
    *,
    norm_user: dict[str, dict],
    lore_map: dict[str, dict],
    levelling: dict[str, list[int]],
    prices,
    buy_mode: str,
    hunting_level: int,
    target_level: int,
    cash_baseline: float | None,
    match_tier: str,
    match_score: int,
    ironman: bool = False,
) -> dict | None:
    shard_id = str(attr.get("shardId") or "").strip()
    shard_key = shard_id.lower()
    rarity = str(attr.get("rarity") or "COMMON").strip().upper()
    increments = _resolve_increments(levelling, rarity)
    if not increments:
        return None

    bazaar_name = str(attr.get("bazaarName") or "").strip()
    bazaar_key = bazaar_name.upper()
    display_name = str(
        attr.get("displayName") or attr.get("abilityName") or shard_id or bazaar_name
    ).strip()
    ability_name = str(attr.get("abilityName") or "").strip()
    alignment = str(attr.get("alignment") or "").strip()
    lore_entry = lore_map.get(shard_key) or {}
    ability_text = str(lore_entry.get("ability") or ability_name).strip()
    effect_text = str(lore_entry.get("effect") or "").strip()

    u_entry = norm_user.get(shard_key) or {}
    owned = _clamp_nonneg_int(u_entry.get("owned"))
    syphoned = _clamp_nonneg_int(u_entry.get("syphoned"))
    current_level, partial = sb_prices.attribute_level_from_syphoned(syphoned, increments)

    if ironman:
        unit_price, price_source = (None, "ironman")
    else:
        unit_price, price_source = (
            prices.buy_price(bazaar_key, mode=buy_mode)
            if (bazaar_key and prices is not None)
            else (None, "missing")
        )
    hunting_req = HUNTING_REQ_BY_RARITY.get(rarity, 0)
    locked = hunting_level < hunting_req

    next_level = min(len(increments), current_level + 1)
    next_m = _compute_milestone(
        current_level=current_level,
        syphoned=syphoned,
        owned=owned,
        increments=increments,
        milestone_level=next_level,
        unit_price=unit_price,
        cash_baseline=cash_baseline,
        ironman=ironman,
    )
    target_m = _compute_milestone(
        current_level=current_level,
        syphoned=syphoned,
        owned=owned,
        increments=increments,
        milestone_level=target_level,
        unit_price=unit_price,
        cash_baseline=cash_baseline,
        ironman=ironman,
    )
    max_m = _compute_milestone(
        current_level=current_level,
        syphoned=syphoned,
        owned=owned,
        increments=increments,
        milestone_level=len(increments),
        unit_price=unit_price,
        cash_baseline=cash_baseline,
        ironman=ironman,
    )

    return {
        "shard_id": shard_id,
        "display_name": display_name,
        "bazaar_name": bazaar_name,
        "ability_name": ability_name,
        "ability": ability_text,
        "effect": effect_text,
        "rarity": rarity,
        "alignment": alignment,
        "hunting_req": hunting_req,
        "locked": locked,
        "current_level": current_level,
        "partial": partial,
        "max_level": len(increments),
        "syphoned": syphoned,
        "owned": owned,
        "unit_price": float(unit_price) if unit_price is not None else None,
        "price_source": price_source,
        "match_tier": match_tier,
        "match_score": match_score,
        "next": next_m,
        "target": target_m,
        "max": max_m,
    }


def _ironman_sort_key(item: dict) -> tuple:
    target_free = item["target"]["affordability"] == "FREE IN BOX"
    next_free = item["next"]["affordability"] == "FREE IN BOX"
    free_rank = 0 if target_free else (1 if next_free else 2)
    tier_rank = {"Explicit": 0, "Direct": 1, "Stat": 2}.get(item["match_tier"], 3)
    rarity_rank = _RARITY_ORDER.get(item["rarity"], 99)
    return (
        free_rank,
        tier_rank,
        -item["match_score"],
        item["next"]["buy_count"],
        item["target"]["buy_count"],
        item["max"]["buy_count"],
        rarity_rank,
        item["display_name"].lower(),
        item["shard_id"],
    )


def _tier_sort_key(item: dict) -> tuple:
    tier_rank = {"Explicit": 0, "Direct": 1, "Stat": 2}.get(item["match_tier"], 3)
    target_tag = item["target"]["affordability"]
    target_cost = item["target"]["cost"]
    free_rank = 0 if target_tag == "FREE IN BOX" else (1 if target_cost is not None else 2)
    cost_key = float(target_cost) if target_cost is not None else float("inf")
    rarity_rank = _RARITY_ORDER.get(item["rarity"], 99)
    return (
        tier_rank,
        -item["match_score"],
        free_rank,
        cost_key,
        rarity_rank,
        item["display_name"].lower(),
        item["shard_id"],
    )


def compute_shard_plan(
    detail: dict | None,
    shards_catalog: dict,
    user_attributes: dict[str, dict],
    prices,
    *,
    content: str | None = None,
    shard_queries: list[str] | None = None,
    lore_map: dict[str, dict] | None = None,
    target_level: int = 5,
    budget: float | None = None,
    buy_mode: str = "instant",
    include_locked: bool = False,
    include_maxed: bool = False,
    top: int = 15,
    skyblockapi_loaded: bool = True,
    lore_loaded: bool = True,
    ironman: bool = False,
) -> dict:
    """Compute a content-aware and/or explicit Attribute Shard upgrade plan."""
    if buy_mode not in ("instant", "order"):
        raise ValueError(f"Unsupported buy mode: {buy_mode}")

    domain: str | None = None
    if content is not None and str(content).strip():
        domain = resolve_content_domain(content)
        if domain is None:
            valid = ", ".join(CONTENT_DOMAINS.keys())
            raise ValueError(f"Unknown content domain '{content}'. Valid domains: {valid}")

    clamped_target = max(1, min(10, int(target_level)))
    api_loaded, skills_enabled, hunting_level = _extract_hunting_level(detail)
    cash_baseline, cash_source = _extract_cash_baseline(detail, budget)
    norm_user = _normalize_user_attributes(user_attributes)
    lore_lookup = lore_map or {}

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
    attrs_raw = [
        a for a in ((shards_catalog or {}).get("attributes") or []) if isinstance(a, dict)
    ]

    explicit_items: list[dict] = []
    seen_ids: set[str] = set()
    unmatched_queries: list[str] = []

    for query in shard_queries or []:
        matches = _resolve_shard_query(query, attrs_raw)
        if not matches:
            unmatched_queries.append(str(query))
            continue
        for attr in matches:
            sid_key = str(attr.get("shardId") or "").strip().lower()
            if not sid_key or sid_key in seen_ids:
                continue
            entry = _build_plan_entry(
                attr,
                norm_user=norm_user,
                lore_map=lore_lookup,
                levelling=levelling,
                prices=prices,
                buy_mode=buy_mode,
                hunting_level=hunting_level,
                target_level=clamped_target,
                cash_baseline=cash_baseline,
                match_tier="Explicit",
                match_score=100,
                ironman=ironman,
            )
            if entry is not None:
                seen_ids.add(sid_key)
                explicit_items.append(entry)

    domain_items: list[dict] = []
    skipped_locked_count = 0
    skipped_maxed_count = 0

    if domain is not None:
        domain_cfg = CONTENT_DOMAINS[domain]
        for attr in attrs_raw:
            shard_id = str(attr.get("shardId") or "").strip()
            sid_key = shard_id.lower()
            if not sid_key or sid_key in seen_ids:
                continue
            bazaar_key = str(attr.get("bazaarName") or "").strip().upper()
            internal_key = str(attr.get("internalName") or "").strip().upper()
            if (
                (bazaar_key and bazaar_key in unconsumable)
                or (internal_key and internal_key in unconsumable)
                or sid_key.upper() in unconsumable
            ):
                continue

            lore_entry = lore_lookup.get(sid_key) or {}
            ability_text = str(lore_entry.get("ability") or attr.get("abilityName") or "").strip()
            effect_text = str(lore_entry.get("effect") or "").strip()
            display_name = str(attr.get("displayName") or ability_text or shard_id).strip()

            tier, score = _score_domain_match(
                domain_cfg,
                display_name=display_name,
                ability_text=ability_text,
                effect_text=effect_text,
            )
            if tier is None:
                continue

            entry = _build_plan_entry(
                attr,
                norm_user=norm_user,
                lore_map=lore_lookup,
                levelling=levelling,
                prices=prices,
                buy_mode=buy_mode,
                hunting_level=hunting_level,
                target_level=clamped_target,
                cash_baseline=cash_baseline,
                match_tier=tier,
                match_score=score,
                ironman=ironman,
            )
            if entry is None:
                continue

            if entry["locked"] and not include_locked:
                skipped_locked_count += 1
                continue
            if entry["current_level"] >= entry["max_level"] and not include_maxed:
                skipped_maxed_count += 1
                continue

            seen_ids.add(sid_key)
            domain_items.append(entry)

    if ironman:
        explicit_items.sort(key=_ironman_sort_key)
        domain_items.sort(key=_ironman_sort_key)
    else:
        domain_items.sort(key=_tier_sort_key)
    combined = explicit_items + domain_items
    total_matched = len(combined)
    displayed = combined[:top] if (top is not None and top > 0) else combined

    total_target_cost = (
        None
        if ironman
        else sum(
            item["target"]["cost"] for item in displayed if item["target"]["cost"] is not None
        )
    )
    total_max_cost = (
        None
        if ironman
        else sum(
            item["max"]["cost"] for item in displayed if item["max"]["cost"] is not None
        )
    )
    free_in_box_count = sum(
        1
        for item in displayed
        if item["next"]["affordability"] == "FREE IN BOX"
        or item["target"]["affordability"] == "FREE IN BOX"
        or item["max"]["affordability"] == "FREE IN BOX"
    )
    total_next_shards = sum(item["next"]["buy_count"] for item in displayed)
    total_target_shards = sum(item["target"]["buy_count"] for item in displayed)
    total_max_shards = sum(item["max"]["buy_count"] for item in displayed)

    return {
        "content_domain": domain,
        "target_level": clamped_target,
        "buy_mode": buy_mode,
        "cash_baseline": None if ironman else cash_baseline,
        "cash_source": "ironman" if ironman else cash_source,
        "hunting_level": hunting_level,
        "api_loaded": api_loaded,
        "skills_enabled": skills_enabled,
        "skyblockapi_loaded": skyblockapi_loaded,
        "lore_loaded": lore_loaded,
        "items": displayed,
        "total_matched": total_matched,
        "unmatched_queries": unmatched_queries,
        "skipped_locked_count": skipped_locked_count,
        "skipped_maxed_count": skipped_maxed_count,
        "total_target_cost": total_target_cost,
        "total_max_cost": total_max_cost,
        "total_next_shards": total_next_shards,
        "total_target_shards": total_target_shards,
        "total_max_shards": total_max_shards,
        "free_in_box_count": free_in_box_count,
        "ironman": ironman,
    }


def _format_milestone_cell(m: dict) -> str:
    tag = m["affordability"]
    if tag == "MAXED":
        return "MAXED"
    if tag == "REACHED":
        return "DONE (0)"
    if tag == "FREE IN BOX":
        return f"{m['owned_used']}box FREE IN BOX"
    cost_str = sb_prices.fmt_coins(m["cost"])
    pct = m["pct_of_cash"]
    pct_str = f"{pct:.1f}%" if pct is not None else "N/A"
    return f"{m['buy_count']}x {cost_str} ({pct_str}) {tag}"


def _truncate(text: str, width: int) -> str:
    if len(text) <= width:
        return text
    return text[: max(1, width - 3)] + "..."


def _format_milestone_cell_ironman(m: dict) -> str:
    tag = m["affordability"]
    if tag == "MAXED":
        return "MAXED"
    if tag == "REACHED":
        return "DONE (0)"
    if tag == "FREE IN BOX":
        return f"{m['owned_used']}box FREE IN BOX"
    if m["owned_used"] > 0:
        return f"need {m['buy_count']} (box:{m['owned_used']})"
    return f"need {m['buy_count']}"


def _format_shard_plan_ironman(result: dict) -> str:
    domain = result.get("content_domain")
    title_scope = f"Domain: {domain}" if domain else "Explicit Shards"
    lines = [
        f"Attribute Shard Plan [IRONMAN] | {title_scope} "
        f"(Target Lv {result.get('target_level', 5)}, "
        f"Hunting {result.get('hunting_level', 0)}) — Bazaar costs omitted"
    ]
    if result.get("mode_warning"):
        lines.append(f"[!] {result['mode_warning']}")
    if not result.get("api_loaded"):
        lines.append(
            "[!] Profile detail not loaded; assuming Hunting 0 (COMMON unlocked only)."
        )
    elif result.get("skills_enabled") is False:
        lines.append("[!] Skills API visibility disabled; Hunting level reported as 0.")
    if not result.get("skyblockapi_loaded"):
        lines.append(
            "[!] SkyBlockAPI attribute_data.json not found; assuming syphoned=0 and box owned=0."
        )
    if not result.get("lore_loaded"):
        lines.append("[!] NEU item lore not loaded; falling back to catalog ability names.")
    for q in result.get("unmatched_queries") or []:
        lines.append(f"[!] Unrecognized shard query: '{q}'")

    items = result.get("items") or []
    if not items:
        lines.append("No matching Attribute Shards found for current filters.")
    else:
        tgt_hdr = f"To Lv {result.get('target_level', 5)}"
        header = (
            f"{'Shard':<24} {'Rar/Req':<7} {'Tier':<4} {'Lv':<8} {'Box':>4} "
            f"{'To Next':<20} {tgt_hdr:<20} {'To Max 10':<20} {'Effect'}"
        )
        lines.append(header)
        lines.append("-" * min(155, len(header) + 38))
        for item in items:
            shard_label = _truncate(f"{item['display_name']} ({item['shard_id']})", 24)
            rar_short = _RARITY_SHORT.get(item["rarity"], "?")
            req_str = f"{rar_short}/H{item['hunting_req']}"
            tier_short = {"Explicit": "Exp", "Direct": "Dir", "Stat": "Stat"}.get(
                item["match_tier"], item["match_tier"][:4]
            )
            tgt_lv = result.get("target_level", 5)
            if item["current_level"] < tgt_lv:
                lv_str = f"{item['current_level']}->{tgt_lv}/{item['max_level']}"
            else:
                lv_str = f"{item['current_level']}/{item['max_level']}"
            next_cell = _format_milestone_cell_ironman(item["next"])
            tgt_cell = _format_milestone_cell_ironman(item["target"])
            max_cell = _format_milestone_cell_ironman(item["max"])
            raw_effect = item.get("effect") or item.get("ability") or ""
            lock_prefix = f"[LOCKED H{item['hunting_req']}] " if item.get("locked") else ""
            effect_str = lock_prefix + _truncate(raw_effect, 50)
            lines.append(
                f"{shard_label:<24} {req_str:<7} {tier_short:<4} {lv_str:<8} "
                f"{item['owned']:>4} {next_cell:<20} {tgt_cell:<20} {max_cell:<20} {effect_str}"
            )

    lines.append("")
    lines.append(
        f"Summary ({len(items)}/{result.get('total_matched', len(items))} shown): "
        f"Shards Needed -> Next Lv = {result.get('total_next_shards', 0)} | "
        f"To Lv {result.get('target_level', 5)} = {result.get('total_target_shards', 0)} | "
        f"To Max 10 = {result.get('total_max_shards', 0)} | "
        f"Free in Box: {result.get('free_in_box_count', 0)}"
    )

    hidden_parts: list[str] = []
    if result.get("skipped_locked_count"):
        hidden_parts.append(
            f"{result['skipped_locked_count']} locked (pass --include-locked)"
        )
    if result.get("skipped_maxed_count"):
        hidden_parts.append(
            f"{result['skipped_maxed_count']} maxed (pass --include-maxed)"
        )
    if hidden_parts:
        lines.append("Hidden: " + ", ".join(hidden_parts))

    return "\n".join(lines)


def format_shard_plan(result: dict) -> str:
    """Format compute_shard_plan output as a scannable CLI report."""
    if result.get("ironman"):
        return _format_shard_plan_ironman(result)
    domain = result.get("content_domain")
    title_scope = f"Domain: {domain}" if domain else "Explicit Shards"
    cash_str = sb_prices.fmt_coins(result.get("cash_baseline"))
    lines = [
        f"Attribute Shard Plan | {title_scope} "
        f"(Target Lv {result.get('target_level', 5)}, "
        f"buy_mode={result.get('buy_mode', 'instant')}, "
        f"Hunting {result.get('hunting_level', 0)}, Cash: {cash_str})"
    ]

    if not result.get("api_loaded"):
        lines.append(
            "[!] Profile detail not loaded; assuming Hunting 0 (COMMON unlocked only) unless --budget supplied."
        )
    elif result.get("skills_enabled") is False:
        lines.append("[!] Skills API visibility disabled; Hunting level reported as 0.")
    if not result.get("skyblockapi_loaded"):
        lines.append(
            "[!] SkyBlockAPI attribute_data.json not found; assuming syphoned=0 and box owned=0."
        )
    if not result.get("lore_loaded"):
        lines.append("[!] NEU item lore not loaded; falling back to catalog ability names.")
    for q in result.get("unmatched_queries") or []:
        lines.append(f"[!] Unrecognized shard query: '{q}'")

    items = result.get("items") or []
    if not items:
        lines.append("No matching Attribute Shards found for current filters.")
    else:
        tgt_hdr = f"To Lv {result.get('target_level', 5)}"
        header = (
            f"{'Shard':<24} {'Rar/Req':<7} {'Tier':<4} {'Lv':<8} {'Box':>4} "
            f"{tgt_hdr:<28} {'To Max 10':<28} {'Effect'}"
        )
        lines.append(header)
        lines.append("-" * min(155, len(header) + 38))
        for item in items:
            shard_label = _truncate(f"{item['display_name']} ({item['shard_id']})", 24)
            rar_short = _RARITY_SHORT.get(item["rarity"], "?")
            req_str = f"{rar_short}/H{item['hunting_req']}"
            tier_short = {"Explicit": "Exp", "Direct": "Dir", "Stat": "Stat"}.get(
                item["match_tier"], item["match_tier"][:4]
            )
            tgt_lv = result.get("target_level", 5)
            if item["current_level"] < tgt_lv:
                lv_str = f"{item['current_level']}->{tgt_lv}/{item['max_level']}"
            else:
                lv_str = f"{item['current_level']}/{item['max_level']}"
            tgt_cell = _format_milestone_cell(item["target"])
            max_cell = _format_milestone_cell(item["max"])
            raw_effect = item.get("effect") or item.get("ability") or ""
            lock_prefix = f"[LOCKED H{item['hunting_req']}] " if item.get("locked") else ""
            effect_str = lock_prefix + _truncate(raw_effect, 56)
            lines.append(
                f"{shard_label:<24} {req_str:<7} {tier_short:<4} {lv_str:<8} "
                f"{item['owned']:>4} {tgt_cell:<28} {max_cell:<28} {effect_str}"
            )

    unpriced_target = sum(1 for item in items if item["target"]["cost"] is None)
    unpriced_max = sum(1 for item in items if item["max"]["cost"] is None)
    target_suffix = f" (+{unpriced_target} unpriced)" if unpriced_target else ""
    max_suffix = f" (+{unpriced_max} unpriced)" if unpriced_max else ""
    lines.append("")
    lines.append(
        f"Summary ({len(items)}/{result.get('total_matched', len(items))} shown): "
        f"To Lv {result.get('target_level', 5)} = {sb_prices.fmt_coins(result.get('total_target_cost', 0.0))}{target_suffix} | "
        f"To Max 10 = {sb_prices.fmt_coins(result.get('total_max_cost', 0.0))}{max_suffix} | "
        f"Free in Box: {result.get('free_in_box_count', 0)}"
    )

    hidden_parts: list[str] = []
    if result.get("skipped_locked_count"):
        hidden_parts.append(
            f"{result['skipped_locked_count']} locked (pass --include-locked)"
        )
    if result.get("skipped_maxed_count"):
        hidden_parts.append(
            f"{result['skipped_maxed_count']} maxed (pass --include-maxed)"
        )
    if hidden_parts:
        lines.append("Hidden: " + ", ".join(hidden_parts))

    return "\n".join(lines)


def compute_attributes_overview(
    shards_catalog: dict,
    user_attributes: dict[str, dict],
    *,
    lore_map: dict[str, dict] | None = None,
    flt: str | None = None,
    owned_only: bool = False,
    skyblockapi_loaded: bool = True,
    lore_loaded: bool = True,
) -> dict:
    """Summarize player's Hunting Box (owned) and syphoned Attribute Shards."""
    norm_user = _normalize_user_attributes(user_attributes)
    lore_lookup = lore_map or {}
    levelling_raw = (shards_catalog or {}).get("attribute_levelling") or {}
    levelling: dict[str, list[int]] = {
        str(k).strip().upper(): [int(x) for x in v if int(x) > 0]
        for k, v in levelling_raw.items()
        if isinstance(v, list)
    }
    needle = str(flt).strip().lower() if (flt and str(flt).strip()) else None

    rows: list[dict] = []
    total_owned_shards = 0
    total_syphoned_shards = 0
    unlocked_count = 0

    for attr in (shards_catalog or {}).get("attributes") or []:
        if not isinstance(attr, dict):
            continue
        shard_id = str(attr.get("shardId") or "").strip()
        sid_key = shard_id.lower()
        rarity = str(attr.get("rarity") or "COMMON").strip().upper()
        increments = _resolve_increments(levelling, rarity)
        max_level = len(increments) if increments else 10

        u_entry = norm_user.get(sid_key) or {}
        owned = _clamp_nonneg_int(u_entry.get("owned"))
        syphoned = _clamp_nonneg_int(u_entry.get("syphoned"))
        current_level, partial = (
            sb_prices.attribute_level_from_syphoned(syphoned, increments)
            if increments
            else (0, 0)
        )

        total_owned_shards += owned
        total_syphoned_shards += syphoned
        if syphoned > 0 or current_level > 0:
            unlocked_count += 1

        if owned_only and owned == 0 and syphoned == 0:
            continue

        display_name = str(
            attr.get("displayName") or attr.get("abilityName") or shard_id
        ).strip()
        ability_name = str(attr.get("abilityName") or "").strip()
        alignment = str(attr.get("alignment") or "").strip()
        lore_entry = lore_lookup.get(sid_key) or {}
        effect_text = str(lore_entry.get("effect") or "").strip()

        if needle is not None:
            haystack = (
                f"{shard_id} {display_name} {ability_name} {alignment} {rarity} {effect_text}"
            ).lower()
            if needle not in haystack:
                continue

        rows.append(
            {
                "shard_id": shard_id,
                "display_name": display_name,
                "rarity": rarity,
                "alignment": alignment,
                "current_level": current_level,
                "partial": partial,
                "max_level": max_level,
                "syphoned": syphoned,
                "owned": owned,
                "ability": str(lore_entry.get("ability") or ability_name).strip(),
                "effect": effect_text,
            }
        )

    rows.sort(
        key=lambda r: (
            0 if (r["owned"] > 0 or r["syphoned"] > 0) else 1,
            -r["current_level"],
            -r["owned"],
            _RARITY_ORDER.get(r["rarity"], 99),
            r["display_name"].lower(),
            r["shard_id"],
        )
    )

    return {
        "items": rows,
        "filter": flt,
        "owned_only": owned_only,
        "skyblockapi_loaded": skyblockapi_loaded,
        "lore_loaded": lore_loaded,
        "total_catalog": len((shards_catalog or {}).get("attributes") or []),
        "unlocked_count": unlocked_count,
        "total_owned_shards": total_owned_shards,
        "total_syphoned_shards": total_syphoned_shards,
    }


def format_attributes_overview(result: dict) -> str:
    """Format compute_attributes_overview output as a concise CLI report."""
    flt_note = f", filter='{result['filter']}'" if result.get("filter") else ""
    owned_note = ", owned-only" if result.get("owned_only") else ""
    lines = [
        f"Hunting Box & Attribute Shards "
        f"({result.get('unlocked_count', 0)}/{result.get('total_catalog', 0)} syphoned, "
        f"box={result.get('total_owned_shards', 0)} shards{flt_note}{owned_note})"
    ]

    if not result.get("skyblockapi_loaded"):
        lines.append(
            "[!] SkyBlockAPI attribute_data.json not loaded; showing 0 owned/syphoned."
        )
    if not result.get("lore_loaded"):
        lines.append("[!] NEU item lore (neurepo) not loaded; effect text unavailable.")

    items = result.get("items") or []
    if not items:
        lines.append("No attribute shards matched the filter.")
        return "\n".join(lines)

    header = (
        f"{'Shard':<22} {'ID':<4} {'Rar':<3} {'Align':<6} "
        f"{'Lv':>5} {'Syph':>5} {'Box':>5} {'Effect'}"
    )
    lines.append(header)
    lines.append("-" * min(130, len(header) + 45))
    for item in items:
        lv_str = f"{item['current_level']}/{item['max_level']}"
        rar_short = _RARITY_SHORT.get(item["rarity"], "?")
        effect_str = _truncate(item.get("effect") or item.get("ability") or "", 60)
        lines.append(
            f"{_truncate(item['display_name'], 22):<22} "
            f"{item['shard_id']:<4} "
            f"{rar_short:<3} "
            f"{item['alignment'][:6]:<6} "
            f"{lv_str:>5} "
            f"{item['syphoned']:>5} "
            f"{item['owned']:>5} "
            f"{effect_str}"
        )
    return "\n".join(lines)
