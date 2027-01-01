#!/usr/bin/env python3
"""Grounded Hypixel SkyBlock lookup CLI (Hypixel Public API v2, NEU Repo, Minecraft Wiki, CoflNet)."""

import argparse
import datetime
import hashlib
import html as html_mod
from html.parser import HTMLParser
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

if sys.stdout is not None and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parent.parent
TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import mc_local  # noqa: E402
import sb_calendar  # noqa: E402
import sb_constants  # noqa: E402
import sb_prices  # noqa: E402
import sb_tip  # noqa: E402
import sb_volume  # noqa: E402

CACHE_DIR = ROOT / "tools" / ".cache"
WIKI_CACHE_DIR = CACHE_DIR / "wiki"
WIKI_CACHE_TTL_SECONDS = 3 * 86400
WIKI_SKIP_SECTIONS = frozenset(
    {
        "history",
        "navigation",
        "gallery",
        "references",
        "external links",
        "see also",
        "contents",
    }
)
_WIKI_NON_ARTICLE_NAMESPACES = frozenset(
    {
        "file",
        "image",
        "category",
        "special",
        "template",
        "help",
        "user",
        "talk",
        "module",
        "mediawiki",
        "hypixel_skyblock_wiki",
    }
)
UA = "SkyblockAgent/2.0 (local personal CLI)"
WIKI_API = "https://hypixelskyblock.minecraft.wiki/api.php"
NEU_RAW = "https://raw.githubusercontent.com/NotEnoughUpdates/NotEnoughUpdates-REPO/master/items"
NEU_PETNUMS_RAW = (
    "https://raw.githubusercontent.com/NotEnoughUpdates/NotEnoughUpdates-REPO/"
    "master/constants/petnums.json"
)
PET_RARITY_ORDER = ("COMMON", "UNCOMMON", "RARE", "EPIC", "LEGENDARY", "MYTHIC")
_PET_ID_ALIASES: dict[str, str] = {"IRON_GOLEM": "GOLEM"}
_VERIFIED_PET_OVERRIDES: dict[str, dict] = {
    "BABY_YETI": {
        "note": "Strength +50 at Lvl 100 across rarities; Mythic Yeti Fury 150 Damage/Intel & 75% cooldown",
        "stat_nums": {
            "*": {"STRENGTH": (0.5, 50.0)},
        },
        "other_nums": {
            "MYTHIC": {0: (1.5, 150.0), 1: (0.75, 75.0)},
        },
    },
    "COPPER_GOLEM": {
        "note": "Mining Speed +100 at Lvl 100; Well-Oiled +50/+50 RARE, +100/+100 EPIC/LEGENDARY",
        "stat_nums": {
            "*": {"MINING_SPEED": (1.0, 100.0)},
        },
        "other_nums": {
            "RARE": {1: (0.5, 50.0), 2: (0.5, 50.0)},
            "EPIC": {1: (1.0, 100.0), 2: (1.0, 100.0)},
            "LEGENDARY": {1: (1.0, 100.0), 2: (1.0, 100.0)},
        },
    },
}
_PET_LVL_PREFIX_RE = re.compile(r"^\s*\[Lvl\s+(?:\{LVL\}|\d+)\]\s*", re.IGNORECASE)
_RECENT_REWORK_RE = re.compile(r"\b(2025|2026|rework\w*|nerf\w*|buff\w*|overhaul\w*|remov\w*)\b", re.I)


def fetch_json(url: str, timeout: int = 15):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def strip_mc_colors(text: str) -> str:
    return re.sub(r"§[0-9a-fk-orA-FK-ORzZ]", "", text or "")


def fmt_coins(val) -> str:
    if val is None:
        return "N/A"
    val = float(val)
    if val >= 1_000_000_000:
        return f"{val / 1_000_000_000:.2f}B"
    if val >= 1_000_000:
        return f"{val / 1_000_000:.2f}M"
    if val >= 1_000:
        return f"{val / 1_000:.1f}k"
    return f"{val:,.1f}"


def load_cached_json(name: str, url: str, ttl_seconds: int = 86400):
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    path = CACHE_DIR / name
    if path.exists() and (time.time() - path.stat().st_mtime) < ttl_seconds:
        return json.loads(path.read_text(encoding="utf-8"))
    data = fetch_json(url, timeout=20)
    path.write_text(json.dumps(data), encoding="utf-8")
    return data


def cmd_mayor(_args):
    data = fetch_json("https://api.hypixel.net/v2/resources/skyblock/election")
    mayor = data.get("mayor") or {}
    print(f"[Verified | Hypixel Election API | {datetime.date.today()}]")
    print(f"Current Mayor: {mayor.get('name')} ({mayor.get('key')})")
    for p in mayor.get("perks") or []:
        print(f"  - {p.get('name')}: {strip_mc_colors(p.get('description', ''))}")
    minister = mayor.get("minister")
    if minister:
        perk = minister.get("perk") or {}
        print(f"Minister: {minister.get('name')} -> {perk.get('name')}: {strip_mc_colors(perk.get('description', ''))}")
    cur = data.get("current") or {}
    cands = cur.get("candidates") or []
    if cands:
        cands_sorted = sorted(cands, key=lambda c: c.get("votes", 0), reverse=True)
        print(f"Upcoming Election (Year {cur.get('year')}):")
        for c in cands_sorted[:5]:
            perks_names = ", ".join(p.get("name", "") for p in (c.get("perks") or []))
            print(f"  - {c.get('name')}: {c.get('votes', 0):,} votes ({perks_names})")


def cmd_bazaar(args):
    q_raw = " ".join(args.query).strip()
    q = re.sub(r"[^A-Z0-9;:]+", "_", q_raw.upper()).strip("_")
    q_words = [w for w in re.split(r"[^A-Z0-9;:]+", q_raw.upper()) if w]
    if not q or not q_words:
        print(f"No Bazaar product matched '{q_raw}'.")
        return
    data = fetch_json("https://api.hypixel.net/v2/skyblock/bazaar", timeout=20)
    products = data.get("products") or {}
    matches = []
    for pid, pdata in products.items():
        if all(w in pid for w in q_words):
            qs = pdata.get("quick_status") or {}
            score = (0 if pid == q else 1 if pid.startswith(q) else 2, -qs.get("buyMovingWeek", 0))
            matches.append((score, pid, qs))
    matches.sort(key=lambda x: x[0])
    print(f"[Verified | Hypixel Bazaar API | {datetime.datetime.now().strftime('%Y-%m-%d %H:%M')}]")
    if not matches:
        print(f"No Bazaar product matched '{' '.join(args.query)}'.")
        return
    for _, pid, qs in matches[: args.limit]:
        buy = qs.get("buyPrice", 0)
        sell = qs.get("sellPrice", 0)
        vol = sb_volume.get_item_volume(
            pid,
            is_bazaar=True,
            bz_quick_status=qs,
            allow_network=False,
            bz_30d=False,
            cache_path=None,
        )
        buy7 = sb_volume.fmt_vol_num(vol.get("buy_7d"))
        sell7 = sb_volume.fmt_vol_num(vol.get("sell_7d"))
        est1 = sb_volume.fmt_vol_num(vol.get("sales_1d"))
        tier_tags = sb_volume.format_tier_tags(
            str(vol.get("demand_tier") or "UNKNOWN"),
            list(vol.get("flags") or []),
        )
        print(
            f"- {pid}: InstaBuy={fmt_coins(buy)} | InstaSell={fmt_coins(sell)} | "
            f"Buy7d={buy7} / Sell7d={sell7} (~{est1}/d) {tier_tags}"
        )


def _load_prices_with_network_flag(refresh: bool, no_network: bool) -> sb_prices.MarketPrices:
    if not no_network:
        return sb_prices.load_market_prices(refresh=refresh)

    def _offline_fetcher(_url: str):
        raise urllib.error.URLError("offline (--no-network)")

    return sb_prices.load_market_prices(refresh=False, fetcher=_offline_fetcher)


def cmd_ah(args):
    q_raw = " ".join(args.query).strip()
    q_upper = re.sub(r"[^A-Z0-9;:]+", "_", q_raw.upper()).strip("_")
    q_words = [w for w in re.split(r"[^A-Z0-9;:]+", q_raw.upper()) if w]
    if not q_upper or not q_words:
        print(f"No matching item for '{q_raw}'.")
        return
    refresh = bool(getattr(args, "refresh", False))
    allow_network = not bool(getattr(args, "no_network", False))
    limit = max(1, int(getattr(args, "limit", 5) or 5))

    prices = _load_prices_with_network_flag(refresh=refresh, no_network=not allow_network)
    now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")

    if "ah" in prices.stale_sources and not prices.ah_live:
        est = prices.ah_est.get(q_upper)
        print(f"[Unverified | Hypixel Live AH API v2 | {now_str}]")
        print("[!] Live AH fetch failed and no cached snapshot is available.")
        hist_part = f" | HistRef={fmt_coins(est)}" if est else ""
        print(f"- {q_upper}: Live AH UNAVAILABLE (cannot verify active BINs){hist_part}")
        return

    print(f"[Verified | Hypixel Live AH API v2 | {now_str}]")
    if "ah" in prices.stale_sources:
        print("[!] Stale live AH cache fallback used.")

    matches = []
    for iid, entry in prices.ah_live.items():
        if q_words and all(w in iid for w in q_words):
            score = (
                0 if iid == q_upper else 1 if iid.startswith(q_upper) else 2,
                -int(entry.get("count") or 0),
                iid,
            )
            matches.append((score, iid))
    matches.sort(key=lambda x: x[0])
    top_ids = [iid for _, iid in matches[:limit]]

    if not top_ids:
        est = prices.ah_est.get(q_upper)
        vols = sb_volume.fetch_volumes_batch(
            [(q_upper, False, None, 0)],
            refresh=refresh,
            allow_network=allow_network,
        )
        vol = vols.get(q_upper) or {}
        hist_part = f" | HistRef={fmt_coins(est)}" if est else ""
        print(
            f"- {q_upper}: ActiveBINs=0 (NONE ON AH){hist_part} | "
            f"Sold(1d/7d/30d)={sb_volume.format_volume_compact(vol)}"
        )
        return

    batch_items = [
        (iid, False, None, int((prices.ah_stats(iid) or {}).get("count") or 0))
        for iid in top_ids
    ]
    vols = sb_volume.fetch_volumes_batch(
        batch_items,
        refresh=refresh,
        allow_network=allow_network,
    )
    for iid in top_ids:
        stats = prices.ah_stats(iid)
        if stats is None:
            continue
        est = prices.ah_est.get(iid)
        est_part = f" | EstRef={fmt_coins(est)}" if est else ""
        vol = vols.get(iid) or {}
        print(
            f"- {iid}: LBIN={fmt_coins(stats['lowest'])} | "
            f"2ndLBIN={fmt_coins(stats['second_lowest'])} | "
            f"ActiveBINs={stats['count']}{est_part} | "
            f"Sold(1d/7d/30d)={sb_volume.format_volume_compact(vol)}"
        )


def _resolve_volume_target(
    q_raw: str,
    prices: sb_prices.MarketPrices,
) -> tuple[str, bool, dict | None, int | None]:
    q_upper = re.sub(r"[^A-Z0-9;:]+", "_", q_raw.upper()).strip("_")
    q_words = [w for w in re.split(r"[^A-Z0-9;:]+", q_raw.upper()) if w]

    if q_upper in prices.bazaar:
        return q_upper, True, prices.bazaar[q_upper].get("quick_status"), None
    if q_upper in prices.ah_live:
        return q_upper, False, None, int((prices.ah_stats(q_upper) or {}).get("count") or 0)

    bz_matches = []
    for pid, pdata in prices.bazaar.items():
        if q_words and all(w in pid for w in q_words):
            qs = pdata.get("quick_status") or {}
            score = (0 if pid.startswith(q_upper) else 1, -float(qs.get("buyMovingWeek") or 0))
            bz_matches.append((score, pid, qs))
    bz_matches.sort(key=lambda x: x[0])

    ah_matches = []
    for iid, entry in prices.ah_live.items():
        if q_words and all(w in iid for w in q_words):
            score = (0 if iid.startswith(q_upper) else 1, -int(entry.get("count") or 0))
            ah_matches.append((score, iid, int(entry.get("count") or 0)))
    ah_matches.sort(key=lambda x: x[0])

    if bz_matches and (not ah_matches or bz_matches[0][0][0] <= ah_matches[0][0][0]):
        _, pid, qs = bz_matches[0]
        return pid, True, qs, None
    if ah_matches:
        _, iid, cnt = ah_matches[0]
        return iid, False, None, cnt
    return q_upper, False, None, 0 if prices.ah_live else None


def cmd_volume(args) -> int:
    q_raw = " ".join(args.query).strip()
    q_upper = re.sub(r"[^A-Z0-9;:]+", "_", q_raw.upper()).strip("_")
    if not q_upper:
        print(f"No matching item for '{q_raw}'.")
        return 0
    refresh = bool(getattr(args, "refresh", False))
    no_network = bool(getattr(args, "no_network", False))

    prices = _load_prices_with_network_flag(refresh=refresh, no_network=no_network)
    item_id, is_bazaar, bz_qs, active_listings = _resolve_volume_target(q_raw, prices)

    vol = sb_volume.get_item_volume(
        item_id,
        is_bazaar=is_bazaar,
        bz_quick_status=bz_qs,
        active_listings=active_listings,
        refresh=refresh,
        allow_network=not no_network,
        exact_1d=True,
    )

    now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    status = "Unavailable/Offline" if vol.get("source") == "unavailable" else "Verified"
    src_label = vol.get("source") or "unknown"
    market_label = "Bazaar" if is_bazaar else "Auction House"
    print(f"[{status} | {src_label} | {now_str}]")
    print(f"Item: {item_id} ({market_label})")
    print(
        f"Sold Volume: 1d={sb_volume.fmt_vol_num(vol.get('sales_1d'))} | "
        f"7d={sb_volume.fmt_vol_num(vol.get('sales_7d'))} | "
        f"30d={sb_volume.fmt_vol_num(vol.get('sales_30d'))}"
    )
    trend = vol.get("trend_pct")
    trend_str = f"{trend:+.1f}%" if trend is not None else "N/A"
    avg7 = sb_volume.fmt_vol_num(vol.get("avg_per_day_7d"))
    avg30 = sb_volume.fmt_vol_num(vol.get("avg_per_day_30d"))
    print(f"Daily Avg: 7d={avg7}/d | 30d={avg30}/d | Trend (7d vs 30d): {trend_str}")

    if is_bazaar:
        b7 = sb_volume.fmt_vol_num(vol.get("buy_7d"))
        s7 = sb_volume.fmt_vol_num(vol.get("sell_7d"))
        bn7 = sb_volume.fmt_vol_num(vol.get("bottleneck_7d"))
        bz_line = f"BZ MovingWeek: Buy7d={b7} | Sell7d={s7} | Bottleneck7d={bn7}"
        if vol.get("buy_30d") is not None and vol.get("sell_30d") is not None:
            bz_line += (
                f" | Buy30d={sb_volume.fmt_vol_num(vol.get('buy_30d'))}"
                f" | Sell30d={sb_volume.fmt_vol_num(vol.get('sell_30d'))}"
            )
        print(bz_line)
    else:
        dos = vol.get("days_of_supply")
        dos_str = f"{dos:.1f}d" if dos is not None else "N/A"
        act_str = str(active_listings) if active_listings is not None else "N/A"
        print(f"Active BINs: {act_str} | Days of Supply: {dos_str}")

    flags = list(vol.get("flags") or [])
    warn_str = (" " + " ".join(flags)) if flags else ""
    print(f"Demand Tier: {vol.get('demand_tier', 'UNKNOWN')}{warn_str}")
    return 0


def cmd_item(args):
    q_raw = " ".join(args.query).strip()
    q_upper = q_raw.upper().replace(" ", "_")
    q_lower = q_raw.lower()

    items_resp = load_cached_json(
        "hypixel_items.json",
        "https://api.hypixel.net/v2/resources/skyblock/items",
        ttl_seconds=86400,
    )
    items = items_resp.get("items") or []

    # Score matches: exact ID, exact name, contains all words
    words = [w for w in re.split(r"\s+", q_lower) if w]
    scored = []
    for it in items:
        iid = it.get("id", "")
        name = strip_mc_colors(it.get("name", ""))
        nl = name.lower()
        if iid == q_upper or nl == q_lower:
            scored.append((0, it))
        elif all(w in nl or w.upper() in iid for w in words):
            scored.append((1 if nl.startswith(q_lower) else 2, it))
    scored.sort(key=lambda x: (x[0], len(x[1].get("name", ""))))

    if not scored:
        pet_id, petnums = _try_match_pet_for_query(q_raw)
        if pet_id is not None:
            print(f"[Pet detected for '{q_raw}' — Hypixel Items API excludes Pets; showing NEU Pet data]")
            _render_pet(pet_id, petnums, rarity=None, level=None, show_price=False, refresh=False)
            return
        if _fallback_pet_wiki(
            q_raw,
            refresh=False,
            require_pet_title=("pet" not in q_lower),
        ):
            return
        print(f"No SkyBlock item matched '{q_raw}'.")
        return

    it = scored[0][1]
    iid = it.get("id")
    if (str(iid or "").startswith("PET_SKIN_") or it.get("category") == "COSMETIC"):
        pet_id, petnums = _try_match_pet_for_query(q_raw)
        if pet_id is not None:
            print(
                f"[Pet detected for '{q_raw}' — Hypixel Items API only returned cosmetic "
                f"'{strip_mc_colors(it.get('name', iid))}' ({iid}); showing actual Pet stats & perks]"
            )
            _render_pet(pet_id, petnums, rarity=None, level=None, show_price=False, refresh=False)
            return
        if _fallback_pet_wiki(q_raw, refresh=False, require_pet_title=True):
            return

    print(f"[Verified | Hypixel Items API + NEU Repo | {datetime.date.today()}]")
    print(f"Item: {strip_mc_colors(it.get('name', iid))} (ID: {iid})")
    print(f"Tier: {it.get('tier', 'N/A')} | Category: {it.get('category', 'N/A')} | NPC Sell: {fmt_coins(it.get('npc_sell_price'))} | Soulbound: {it.get('soulbound', False)}")
    if it.get("stats"):
        print("Stats:", ", ".join(f"{k}={v}" for k, v in it["stats"].items()))
    if it.get("requirements"):
        print("Requirements:", json.dumps(it["requirements"]))
    if it.get("upgrade_costs"):
        print(f"Has Essence Upgrades: {len(it['upgrade_costs'])} tiers")

    # Read local NEU Repo item JSON first (read-only), then fall back to NEU GitHub raw
    neu = load_neu_item_json(str(iid or ""))
    if isinstance(neu, dict):
        lore = [strip_mc_colors(line) for line in (neu.get("lore") or []) if strip_mc_colors(line).strip()]
        if lore:
            print("Lore:")
            for line in lore[:14]:
                print(f"  {line}")
        recipe = neu.get("recipe")
        if isinstance(recipe, dict):
            non_empty = {k: v for k, v in recipe.items() if v}
            if non_empty:
                print("Craft Recipe:", ", ".join(f"{k}={v}" for k, v in sorted(non_empty.items())))
        if neu.get("crafttext"):
            print("Craft Req:", strip_mc_colors(neu["crafttext"]))
    else:
        print("(NEU extra details unavailable for this ID)")

    if len(scored) > 1:
        others = [f"{strip_mc_colors(x[1].get('name', ''))} ({x[1].get('id')})" for x in scored[1:5]]
        print("Other close matches:", "; ".join(others))


def _fmt_pet_num(val: float) -> str:
    rounded = round(float(val), 2)
    if abs(rounded - round(rounded)) < 1e-6:
        return str(int(round(rounded)))
    return f"{rounded:.2f}".rstrip("0").rstrip(".")


def load_petnums(
    instance_dir: Path | None = None,
    refresh: bool = False,
    fetcher=None,
) -> dict:
    """Load NEU petnums.json from local Modrinth neurepo (read-only) or cached GitHub raw."""
    inst = instance_dir if instance_dir is not None else mc_local.get_mc_instance_dir()
    if inst is not None:
        local_p = Path(inst) / "skyhanni" / "neurepo" / "constants" / "petnums.json"
        if local_p.is_file():
            try:
                data = json.loads(local_p.read_text(encoding="utf-8", errors="replace"))
                if isinstance(data, dict) and data:
                    return data
            except (OSError, json.JSONDecodeError, ValueError):
                pass
    if fetcher is not None:
        data = fetcher(NEU_PETNUMS_RAW)
        return data if isinstance(data, dict) else {}
    try:
        ttl = 0 if refresh else 86400
        data = load_cached_json("neu_petnums.json", NEU_PETNUMS_RAW, ttl_seconds=ttl)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def load_neu_item_json(
    item_id: str,
    instance_dir: Path | None = None,
    fetcher=None,
) -> dict | None:
    """Load NEU <ITEM_ID>.json read-only from local neurepo/skyblocker or NEU GitHub raw."""
    if not item_id:
        return None
    fname = f"{item_id}.json"
    inst = instance_dir if instance_dir is not None else mc_local.get_mc_instance_dir()
    if inst is not None:
        for rel in (
            Path("skyhanni") / "neurepo" / "items" / fname,
            Path("config") / "skyblocker" / "item-repo" / "items" / fname,
        ):
            p = Path(inst) / rel
            if p.is_file():
                try:
                    data = json.loads(p.read_text(encoding="utf-8", errors="replace"))
                    if isinstance(data, dict):
                        return data
                except (OSError, json.JSONDecodeError, ValueError):
                    pass
    url = f"{NEU_RAW}/{urllib.parse.quote(item_id)}.json"
    try:
        fn = fetcher or fetch_json
        data = fn(url, timeout=10) if fetcher is None else fn(url)
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def load_pet_item_json(
    pet_id: str,
    rarity_idx: int,
    instance_dir: Path | None = None,
    fetcher=None,
) -> dict | None:
    """Load NEU <PET_ID>;<rarity_idx>.json from local neurepo (read-only) or NEU GitHub raw."""
    return load_neu_item_json(
        f"{pet_id};{rarity_idx}",
        instance_dir=instance_dir,
        fetcher=fetcher,
    )


def _local_pet_displaynames(
    petnums: dict,
    instance_dir: Path | None = None,
) -> dict[str, str]:
    """Read local NEU pet JSON displaynames (without hitting network) for petnums keys."""
    inst = instance_dir if instance_dir is not None else mc_local.get_mc_instance_dir()
    if inst is None:
        return {}
    items_dirs = [
        Path(inst) / "skyhanni" / "neurepo" / "items",
        Path(inst) / "config" / "skyblocker" / "item-repo" / "items",
    ]
    existing_dirs = [d for d in items_dirs if d.is_dir()]
    if not existing_dirs:
        return {}

    names: dict[str, str] = {}
    for pid in petnums:
        found = False
        for d in existing_dirs:
            for r_idx in (4, 3, 2, 1, 0, 5):
                p = d / f"{pid};{r_idx}.json"
                if not p.is_file():
                    continue
                try:
                    data = json.loads(p.read_text(encoding="utf-8", errors="replace"))
                except (OSError, json.JSONDecodeError, ValueError):
                    continue
                if isinstance(data, dict) and data.get("displayname"):
                    raw_disp = strip_mc_colors(str(data["displayname"]))
                    clean_disp = _PET_LVL_PREFIX_RE.sub("", raw_disp).strip()
                    if clean_disp:
                        names[pid] = clean_disp
                        found = True
                        break
            if found:
                break
    return names


def _match_pet_id(
    query: str,
    petnums: dict,
    *,
    instance_dir: Path | None = None,
) -> str | None:
    if not isinstance(petnums, dict) or not petnums:
        return None
    q_clean = re.sub(r"\bpet\b", "", str(query or ""), flags=re.IGNORECASE).strip()
    q_norm = re.sub(r"[^A-Z0-9]+", "_", q_clean.upper()).strip("_")
    if not q_norm:
        return None
    if q_norm in petnums:
        return q_norm
    alias = _PET_ID_ALIASES.get(q_norm)
    if alias and alias in petnums:
        return alias

    words = [w for w in q_norm.split("_") if w]
    displaynames = _local_pet_displaynames(petnums, instance_dir=instance_dir)
    for pid, disp in displaynames.items():
        d_norm = re.sub(r"[^A-Z0-9]+", "_", disp.upper()).strip("_")
        if d_norm == q_norm:
            return pid

    candidates = []
    for pid in petnums:
        pu = str(pid).upper()
        if pu.startswith(q_norm):
            candidates.append((0, len(pu), pid))
        elif all(w in pu for w in words):
            candidates.append((1, len(pu), pid))
    if candidates:
        candidates.sort()
        return candidates[0][2]

    disp_candidates = []
    for pid, disp in displaynames.items():
        du = re.sub(r"[^A-Z0-9]+", "_", disp.upper()).strip("_")
        if du.startswith(q_norm):
            disp_candidates.append((0, len(du), pid))
        elif all(w in du for w in words):
            disp_candidates.append((1, len(du), pid))
    if disp_candidates:
        disp_candidates.sort()
        return disp_candidates[0][2]
    return None


def _try_match_pet_for_query(query: str) -> tuple[str | None, dict]:
    petnums = load_petnums()
    pet_id = _match_pet_id(query, petnums)
    return pet_id, petnums


def _parse_level_curve(tier_obj: dict) -> tuple[int, int]:
    curve = str(tier_obj.get("stats_levelling_curve") or "").strip()
    if curve:
        parts = curve.split(":")
        if len(parts) >= 2:
            try:
                lo = int(parts[0])
                hi = int(parts[1])
                if hi > lo:
                    return lo, hi
            except ValueError:
                pass
    return 1, 100


def interpolate_pet_numbers(
    pet_entry: dict,
    rarity: str,
    level: int | None = None,
) -> tuple[int, dict[str, float], list[float]]:
    """Interpolate NEU petnums statNums and otherNums at target level."""
    tier_key = str(rarity or "").strip().upper()
    tier_obj = pet_entry.get(tier_key)
    if not isinstance(tier_obj, dict):
        raise KeyError(f"Rarity '{tier_key}' not available for pet")

    min_lvl, max_lvl = _parse_level_curve(tier_obj)
    target_lvl = max_lvl if level is None else max(min_lvl, min(max_lvl, int(level)))
    frac = 1.0 if max_lvl == min_lvl else (target_lvl - min_lvl) / float(max_lvl - min_lvl)

    lo_obj = tier_obj.get("1") or {}
    hi_obj = tier_obj.get("100") or lo_obj
    lo_stats = lo_obj.get("statNums") or {}
    hi_stats = hi_obj.get("statNums") or {}
    stat_nums: dict[str, float] = {}
    for sk in sorted(set(lo_stats) | set(hi_stats)):
        v0 = float(lo_stats.get(sk, hi_stats.get(sk, 0.0)))
        v1 = float(hi_stats.get(sk, lo_stats.get(sk, 0.0)))
        stat_nums[sk] = v0 + (v1 - v0) * frac

    lo_other = lo_obj.get("otherNums") or []
    hi_other = hi_obj.get("otherNums") or []
    n_other = max(len(lo_other), len(hi_other))
    other_nums: list[float] = []
    for i in range(n_other):
        v0 = float(lo_other[i] if i < len(lo_other) else hi_other[i])
        v1 = float(hi_other[i] if i < len(hi_other) else lo_other[i])
        other_nums.append(v0 + (v1 - v0) * frac)

    return target_lvl, stat_nums, other_nums


def format_pet_lore(
    lore_lines: list[str],
    level: int,
    stat_nums: dict[str, float],
    other_nums: list[float],
) -> list[str]:
    """Substitute {LVL}, {STAT}, and {0}..{N} placeholders and strip Minecraft color codes."""
    out: list[str] = []
    for raw in lore_lines or []:
        line = strip_mc_colors(str(raw))
        line = line.replace("{LVL}", str(level))
        for sk, sv in stat_nums.items():
            line = line.replace("{" + sk + "}", _fmt_pet_num(sv))
        for idx, ov in enumerate(other_nums):
            line = line.replace("{" + str(idx) + "}", _fmt_pet_num(ov))
        cleaned = line.strip()
        if cleaned:
            out.append(cleaned)
    return out


def _choose_pet_rarity(pet_entry: dict, requested: str | None) -> str:
    avail = [r for r in PET_RARITY_ORDER if r in pet_entry]
    if requested:
        req_up = requested.strip().upper()
        if req_up in pet_entry:
            return req_up
    if "LEGENDARY" in avail:
        return "LEGENDARY"
    return avail[-1] if avail else next(iter(pet_entry.keys()))


def _fmt_pet_bucket(label: str, bucket: dict | None) -> str:
    if not isinstance(bucket, dict) or int(bucket.get("count") or 0) <= 0:
        return f"{label}: 0 BINs"
    sec = f", 2nd={fmt_coins(bucket.get('second_lowest'))}" if bucket.get("second_lowest") else ""
    return f"{label} LBIN={fmt_coins(bucket.get('lowest'))} ({sec.lstrip(', ') + ', ' if sec else ''}Active={bucket['count']})"


def _apply_verified_pet_override(
    pet_id: str,
    rarity: str,
    pet_entry: dict,
) -> tuple[dict, str | None]:
    """Return (patched_pet_entry, override_note) for pets whose NEU numbers drifted from Patch 0.28."""
    override = _VERIFIED_PET_OVERRIDES.get(str(pet_id or "").upper())
    if not isinstance(override, dict):
        return pet_entry, None

    tier_obj = pet_entry.get(rarity)
    if not isinstance(tier_obj, dict):
        return pet_entry, None

    stat_rules: dict[str, tuple[float, float]] = {}
    stat_cfg = override.get("stat_nums") or {}
    stat_rules.update(stat_cfg.get("*") or {})
    stat_rules.update(stat_cfg.get(rarity) or {})

    other_rules: dict[int, tuple[float, float]] = {}
    other_cfg = override.get("other_nums") or {}
    other_rules.update(other_cfg.get("*") or {})
    other_rules.update(other_cfg.get(rarity) or {})

    if not stat_rules and not other_rules:
        return pet_entry, None

    patched_tier = dict(tier_obj)
    lo_obj = dict(tier_obj.get("1") or {})
    hi_obj = dict(tier_obj.get("100") or {})

    if stat_rules:
        lo_stats = dict(lo_obj.get("statNums") or {})
        hi_stats = dict(hi_obj.get("statNums") or {})
        for sk, (v1, v100) in stat_rules.items():
            lo_stats[sk] = v1
            hi_stats[sk] = v100
        lo_obj["statNums"] = lo_stats
        hi_obj["statNums"] = hi_stats

    if other_rules:
        lo_other = list(lo_obj.get("otherNums") or [])
        hi_other = list(hi_obj.get("otherNums") or [])
        for idx, (v1, v100) in other_rules.items():
            while len(lo_other) <= idx:
                lo_other.append(v1)
            while len(hi_other) <= idx:
                hi_other.append(v100)
            lo_other[idx] = v1
            hi_other[idx] = v100
        lo_obj["otherNums"] = lo_other
        hi_obj["otherNums"] = hi_other

    patched_tier["1"] = lo_obj
    patched_tier["100"] = hi_obj
    patched_entry = dict(pet_entry)
    patched_entry[rarity] = patched_tier
    return patched_entry, str(override.get("note") or "Patch 0.28 Wiki override")


def _fallback_pet_wiki(
    query: str,
    *,
    refresh: bool = False,
    require_pet_title: bool = False,
) -> bool:
    """Fall back to Official Wiki '<Pet> Pet' page when a pet is missing from NEU petnums.json."""
    q_clean = re.sub(r"\bpet\b", "", str(query or ""), flags=re.IGNORECASE).strip()
    if not q_clean:
        return False
    wiki_query = f"{q_clean} Pet"
    try:
        payload, cache_hit = resolve_and_load_wiki_page(
            wiki_query,
            cache_dir=WIKI_CACHE_DIR,
            ttl_seconds=WIKI_CACHE_TTL_SECONDS,
            refresh=refresh,
        )
    except Exception:
        return False
    if payload is None:
        return False
    resolved_title = str(payload.get("resolved_title") or payload.get("title") or wiki_query)
    if require_pet_title and "pet" not in resolved_title.lower():
        return False

    fetched_date = datetime.date.fromtimestamp(float(payload["fetched_at"]))
    cache_label = "HIT" if cache_hit else "MISS"
    sections, _ = parse_wiki_sections(payload["html"], page_title=resolved_title)

    print(f"[NEU Pet Repo missing '{query}'; falling back to Official Wiki]")
    print(f"[Verified | {payload['page_url']} | {fetched_date} | cache: {cache_label}]")
    print(f"Page: {resolved_title}")

    kept: list[str] = []
    for sec in sections:
        sec_lower = sec["title"].strip().lower()
        if sec_lower in WIKI_SKIP_SECTIONS or sec_lower == "dialogue" or not sec["text"]:
            continue
        if sec["title"] == "Intro":
            kept.append(sec["text"])
        else:
            kept.append(f"## {sec['title']}\n{sec['text']}")
    body = "\n\n".join(kept)
    if body:
        max_chars = 3000
        print(body[:max_chars])
        if len(body) > max_chars:
            print(f"... [truncated at {max_chars} chars; run `wiki \"{resolved_title}\" --full` for more]")
    return True


def _render_pet(
    pet_id: str,
    petnums: dict,
    *,
    rarity: str | None,
    level: int | None,
    show_price: bool,
    refresh: bool,
) -> None:
    raw_pet_entry = petnums[pet_id]
    chosen_rarity = _choose_pet_rarity(raw_pet_entry, rarity)
    avail = [r for r in PET_RARITY_ORDER if r in raw_pet_entry]
    r_idx = sb_prices.PET_RARITY_INDEX.get(chosen_rarity, 4)

    pet_entry, override_note = _apply_verified_pet_override(
        pet_id, chosen_rarity, raw_pet_entry
    )
    target_lvl, stat_nums, other_nums = interpolate_pet_numbers(pet_entry, chosen_rarity, level)
    item_json = load_pet_item_json(pet_id, r_idx)
    display = (
        strip_mc_colors(str(item_json.get("displayname", pet_id))).replace("{LVL}", str(target_lvl))
        if isinstance(item_json, dict)
        else f"[Lvl {target_lvl}] {pet_id.replace('_', ' ').title()}"
    )

    print(f"[Verified | NEU Pet Repo + petnums.json | {datetime.date.today()}]")
    if override_note:
        print(f"[Verified Patch 0.28 Wiki override] {override_note}")
    print(f"Pet: {display} (ID: {pet_id};{r_idx})")
    print(f"Rarity: {chosen_rarity} | Available: {', '.join(avail)} | Level: {target_lvl}")
    if stat_nums:
        stats_str = ", ".join(f"{k}=+{_fmt_pet_num(v)}" for k, v in stat_nums.items())
        print(f"Stats (Lvl {target_lvl}): {stats_str}")
    if isinstance(item_json, dict) and item_json.get("lore"):
        print("Perks & Lore:")
        for line in format_pet_lore(item_json["lore"], target_lvl, stat_nums, other_nums):
            print(f"  {line}")
    else:
        print("(NEU pet lore JSON unavailable for this rarity)")

    if show_price:
        prices = sb_prices.load_market_prices(refresh=refresh)
        pstats = prices.pet_ah_stats(pet_id, chosen_rarity)
        est = prices.ah_est.get(f"{pet_id};{r_idx}")
        if "ah" in prices.stale_sources and not prices.ah_pets:
            est_part = f" | HistRef={fmt_coins(est)}" if est else ""
            print(f"Live AH ({chosen_rarity}): UNAVAILABLE (fetch failed){est_part}")
        elif pstats is None:
            est_part = f" | HistRef={fmt_coins(est)}" if est else ""
            print(f"Live AH ({chosen_rarity}): ActiveBINs=0 (NONE ON AH){est_part}")
        else:
            max_lbl = f"Max Lvl ({200 if pet_id in sb_constants.LVL_200_PETS else 100})"
            parts = [
                _fmt_pet_bucket("Lvl 1", pstats.get("lvl1")),
                _fmt_pet_bucket(max_lbl, pstats.get("max")),
                _fmt_pet_bucket("Any Lvl", pstats.get("any")),
            ]
            stale_tag = " [STALE CACHE]" if "ah" in prices.stale_sources else ""
            print(f"Live AH ({chosen_rarity}){stale_tag}: " + " | ".join(parts))


def cmd_pet(args):
    q_raw = " ".join(args.query).strip()
    refresh = bool(getattr(args, "refresh", False))
    petnums = load_petnums(refresh=refresh)
    pet_id = _match_pet_id(q_raw, petnums)
    if pet_id is None:
        if _fallback_pet_wiki(q_raw, refresh=refresh, require_pet_title=False):
            return
        print(f"No SkyBlock pet matched '{q_raw}' in NEU petnums.json or Official Wiki.")
        return
    _render_pet(
        pet_id,
        petnums,
        rarity=getattr(args, "rarity", None),
        level=getattr(args, "level", None),
        show_price=bool(getattr(args, "price", False)),
        refresh=refresh,
    )


def _normalize_wiki_title(title: str) -> str:
    return " ".join(html_mod.unescape(str(title or "")).replace("_", " ").split()).lower()


class _WikiHTMLParser(HTMLParser):
    """Stdlib HTML-to-text converter preserving tables (including nested), sections, and body links."""

    _SKIP_TAGS = frozenset({"style", "script", "noscript"})
    _VOID_TAGS = frozenset(
        {
            "area",
            "base",
            "br",
            "col",
            "embed",
            "hr",
            "img",
            "input",
            "link",
            "meta",
            "param",
            "source",
            "track",
            "wbr",
        }
    )

    def __init__(self, *, track_sections: bool = False, page_title: str = "") -> None:
        super().__init__(convert_charrefs=True)
        self._skip_depth = 0
        self._chunks: list[str] = []
        self._row_stack: list[dict] = []
        self._track_sections = track_sections
        self._page_title_norm = _normalize_wiki_title(page_title) if page_title else ""
        self._in_h2 = False
        self._h2_buf: list[str] = []
        self._current_title = "Intro"
        self._current_links: list[str] = []
        self._current_links_seen: set[str] = set()
        self._sections: list[dict] = []
        self._all_links: list[str] = []
        self._all_links_seen: set[str] = set()

    def _is_skipped_attr(self, tag: str, attrs: list[tuple[str, str | None]]) -> bool:
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        if attr_map.get("id", "").lower() == "toc":
            return True
        cls_tokens = set(attr_map.get("class", "").lower().split())
        if "reference" in cls_tokens:
            return True
        if tag in ("div", "table", "aside", "span", "nav") and bool(
            cls_tokens & {"navbox", "mw-editsection", "toc", "noprint"}
        ):
            return True
        return False

    def _extract_wiki_link_title(self, href: str) -> str | None:
        if not href:
            return None
        parsed = urllib.parse.urlparse(href.strip())
        if parsed.scheme and parsed.netloc.lower() != "hypixelskyblock.minecraft.wiki":
            return None
        path = parsed.path or ""
        if not path.startswith("/w/"):
            return None
        slug = path[3:]
        if not slug or slug.startswith("index.php"):
            return None
        decoded = " ".join(urllib.parse.unquote(slug).replace("_", " ").split())
        if not decoded:
            return None
        if ":" in decoded:
            ns = decoded.split(":", 1)[0].strip().replace(" ", "_").lower()
            if ns in _WIKI_NON_ARTICLE_NAMESPACES or ns.endswith("_talk"):
                return None
        if self._page_title_norm and _normalize_wiki_title(decoded) == self._page_title_norm:
            return None
        return decoded

    def _flush_section(self) -> None:
        text = self._render_chunks(self._chunks)
        self._chunks = []
        self._row_stack = []
        if (
            self._current_title == "Intro"
            and not self._sections
            and not text
            and not self._current_links
        ):
            return
        self._sections.append(
            {
                "title": self._current_title,
                "text": text,
                "links": self._current_links,
            }
        )
        self._current_links = []
        self._current_links_seen = set()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if self._skip_depth > 0:
            if t not in self._VOID_TAGS:
                self._skip_depth += 1
            return
        if t in self._SKIP_TAGS or self._is_skipped_attr(t, attrs):
            if t not in self._VOID_TAGS:
                self._skip_depth = 1
            return
        if self._track_sections and t == "h2":
            self._flush_section()
            self._in_h2 = True
            self._h2_buf = []
            return
        if self._track_sections and t == "a":
            href = ""
            for k, v in attrs:
                if k.lower() == "href":
                    href = v or ""
                    break
            target_title = self._extract_wiki_link_title(href)
            if target_title:
                norm = _normalize_wiki_title(target_title)
                if norm not in self._current_links_seen:
                    self._current_links_seen.add(norm)
                    self._current_links.append(target_title)
                if norm not in self._all_links_seen:
                    self._all_links_seen.add(norm)
                    self._all_links.append(target_title)
            return
        if t == "tr":
            self._row_stack.append({"cells": [], "cell_buf": None})
        elif t in ("th", "td") and self._row_stack:
            self._row_stack[-1]["cell_buf"] = []
        elif t == "li":
            self._emit("\n- ")
        elif t in ("br", "p", "h1", "h2", "h3", "h4", "h5", "h6", "div"):
            self._emit("\n" if not self._row_stack else " ")

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if self._skip_depth > 0:
            if t not in self._VOID_TAGS:
                self._skip_depth -= 1
            return
        if self._track_sections and t == "h2" and self._in_h2:
            self._in_h2 = False
            title = re.sub(r"\s+", " ", html_mod.unescape("".join(self._h2_buf))).strip()
            self._h2_buf = []
            self._current_title = title or "Section"
            return
        if t in ("th", "td") and self._row_stack:
            top = self._row_stack[-1]
            if top["cell_buf"] is not None:
                cell_txt = re.sub(r"\s+", " ", "".join(top["cell_buf"])).strip()
                if cell_txt:
                    top["cells"].append(cell_txt)
                top["cell_buf"] = None
        elif t == "tr" and self._row_stack:
            row = self._row_stack.pop()
            if row["cell_buf"] is not None:
                cell_txt = re.sub(r"\s+", " ", "".join(row["cell_buf"])).strip()
                if cell_txt:
                    row["cells"].append(cell_txt)
            if row["cells"]:
                if self._row_stack:
                    self._emit(" " + " / ".join(row["cells"]) + " ")
                else:
                    self._chunks.append("\n" + " | ".join(row["cells"]) + "\n")
        elif t in ("p", "h1", "h2", "h3", "h4", "h5", "h6"):
            self._emit("\n" if not self._row_stack else " ")

    def handle_data(self, data: str) -> None:
        if self._skip_depth > 0 or not data:
            return
        if self._in_h2:
            self._h2_buf.append(data)
            return
        self._emit(data)

    def _emit(self, text: str) -> None:
        if self._row_stack and self._row_stack[-1]["cell_buf"] is not None:
            self._row_stack[-1]["cell_buf"].append(text)
        else:
            self._chunks.append(text)

    @staticmethod
    def _render_chunks(chunks: list[str]) -> str:
        raw = html_mod.unescape("".join(chunks))
        lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in raw.splitlines()]
        out: list[str] = []
        prev_blank = False
        for ln in lines:
            if not ln:
                if not prev_blank and out:
                    out.append("")
                prev_blank = True
            else:
                out.append(ln)
                prev_blank = False
        return "\n".join(out).strip()

    def get_text(self) -> str:
        return self._render_chunks(self._chunks)

    def get_sections(self) -> tuple[list[dict], list[str]]:
        if self._track_sections:
            self._flush_section()
        return self._sections, self._all_links


def clean_wiki_html(html_text: str) -> str:
    """Convert MediaWiki rendered HTML into compact plain text preserving tables and lists."""
    parser = _WikiHTMLParser()
    parser.feed(html_text or "")
    parser.close()
    return parser.get_text()


def parse_wiki_sections(html_text: str, page_title: str = "") -> tuple[list[dict], list[str]]:
    """Parse MediaWiki HTML into Intro + h2 sections and extract decoded in-body /w/ links."""
    parser = _WikiHTMLParser(track_sections=True, page_title=page_title)
    parser.feed(html_text or "")
    parser.close()
    return parser.get_sections()


def parse_wiki_history_rows(html_text: str) -> list[tuple[str, str]]:
    """Extract (patch_or_date, description) pairs from a MediaWiki History section HTML table."""
    cleaned = clean_wiki_html(html_text)
    rows: list[tuple[str, str]] = []
    for ln in cleaned.splitlines():
        if " | " not in ln:
            continue
        parts = [p.strip() for p in ln.split(" | ") if p.strip()]
        if len(parts) < 2:
            continue
        patch = parts[0]
        desc = " — ".join(parts[1:])
        if patch.lower() in ("version", "date", "patch") and desc.lower() in ("changes", "description"):
            continue
        rows.append((patch, desc))
    return rows


def clean_wikitext(wt: str) -> str:
    wt = re.sub(r"<!--.*?-->", "", wt, flags=re.S)
    wt = re.sub(r"<ref[^>]*>.*?</ref>", "", wt, flags=re.S)
    wt = re.sub(r"<[^>]+>", " ", wt)
    wt = re.sub(r"\[\[(?:[^|\]]*\|)?([^\]]+)\]\]", r"\1", wt)
    wt = re.sub(r"\{\{[^{}]*\}\}", "", wt)
    wt = re.sub(r"'{2,}", "", wt)
    wt = re.sub(r"\n{3,}", "\n\n", wt)
    return wt.strip()


def _resolve_wiki_page(q: str) -> tuple[str, str, str, list[dict]] | None:
    search_url = f"{WIKI_API}?action=opensearch&search={urllib.parse.quote(q)}&limit=5&format=json"
    res = fetch_json(search_url)
    titles = res[1] if len(res) > 1 else []
    if not titles:
        s2 = fetch_json(
            f"{WIKI_API}?action=query&list=search&srsearch={urllib.parse.quote(q)}&srlimit=5&format=json"
        )
        hits = (s2.get("query") or {}).get("search") or []
        if not hits:
            return None
        title = hits[0]["title"]
    else:
        title = titles[0]

    sec_resp = fetch_json(
        f"{WIKI_API}?action=parse&page={urllib.parse.quote(title)}&redirects=1&prop=sections&format=json"
    )
    parse_obj = sec_resp.get("parse") or {}
    resolved_title = parse_obj.get("title") or title
    page_url = f"https://hypixelskyblock.minecraft.wiki/w/{urllib.parse.quote(resolved_title.replace(' ', '_'))}"
    sections = parse_obj.get("sections") or []
    return title, resolved_title, page_url, sections


def _fetch_wiki_section_html(resolved_title: str, sec_index: str) -> str:
    resp = fetch_json(
        f"{WIKI_API}?action=parse&page={urllib.parse.quote(resolved_title)}"
        f"&redirects=1&section={urllib.parse.quote(str(sec_index))}"
        f"&prop=text&disableeditsection=1&format=json"
    )
    return ((resp.get("parse") or {}).get("text") or {}).get("*", "")


def _wiki_cache_path(cache_dir: Path, resolved_title: str) -> Path:
    slug = re.sub(r"[^A-Za-z0-9._-]+", "_", resolved_title.strip()).strip("_")[:60] or "page"
    digest = hashlib.sha1(resolved_title.encode("utf-8")).hexdigest()[:8]
    return Path(cache_dir) / f"{slug}_{digest}.json"


def _is_valid_wiki_payload(payload: object) -> bool:
    return (
        isinstance(payload, dict)
        and isinstance(payload.get("resolved_title"), str)
        and isinstance(payload.get("page_url"), str)
        and isinstance(payload.get("sections_meta"), list)
        and isinstance(payload.get("html"), str)
        and isinstance(payload.get("fetched_at"), (int, float))
    )


def resolve_and_load_wiki_page(
    query: str,
    *,
    cache_dir: Path = WIKI_CACHE_DIR,
    ttl_seconds: int = WIKI_CACHE_TTL_SECONDS,
    refresh: bool = False,
    fetcher=None,
) -> tuple[dict | None, bool]:
    """Resolve and load a rendered SkyBlock Wiki page using a 3-day local cache."""
    q = str(query or "").strip()
    if not q:
        return None, False

    cache_root = Path(cache_dir)
    index_path = cache_root / "index.json"
    q_norm = " ".join(q.lower().split())

    raw_index = sb_prices._read_json_safe(index_path)
    index_data = raw_index if isinstance(raw_index, dict) else {}

    if not refresh and ttl_seconds > 0:
        cached_title = index_data.get(q_norm)
        if isinstance(cached_title, str) and cached_title.strip():
            page_path = _wiki_cache_path(cache_root, cached_title)
            payload = sb_prices._read_json_safe(page_path)
            if _is_valid_wiki_payload(payload):
                now = time.time()
                try:
                    file_age = now - page_path.stat().st_mtime
                except OSError:
                    file_age = ttl_seconds + 1
                payload_age = now - float(payload["fetched_at"])
                if file_age < ttl_seconds and payload_age < ttl_seconds:
                    return payload, True

    fn = fetcher or fetch_json
    search_url = f"{WIKI_API}?action=opensearch&search={urllib.parse.quote(q)}&limit=5&format=json"
    res = fn(search_url)
    titles = res[1] if isinstance(res, list) and len(res) > 1 else []
    if not titles:
        s2 = fn(
            f"{WIKI_API}?action=query&list=search&srsearch={urllib.parse.quote(q)}&srlimit=5&format=json"
        )
        hits = ((s2 or {}).get("query") or {}).get("search") or []
        if not hits:
            return None, False
        title = hits[0]["title"]
    else:
        title = titles[0]

    parse_resp = fn(
        f"{WIKI_API}?action=parse&page={urllib.parse.quote(title)}&redirects=1"
        f"&prop=text|sections&disableeditsection=1&format=json"
    )
    parse_obj = (parse_resp or {}).get("parse") or {}
    if not parse_obj:
        return None, False

    resolved_title = parse_obj.get("title") or title
    page_url = (
        f"https://hypixelskyblock.minecraft.wiki/w/"
        f"{urllib.parse.quote(resolved_title.replace(' ', '_'))}"
    )
    sections_meta = parse_obj.get("sections") or []
    html_text = (parse_obj.get("text") or {}).get("*", "")
    payload = {
        "title": title,
        "resolved_title": resolved_title,
        "page_url": page_url,
        "sections_meta": sections_meta,
        "html": html_text,
        "fetched_at": time.time(),
    }

    page_path = _wiki_cache_path(cache_root, resolved_title)
    sb_prices._write_json_atomic(page_path, payload)

    fresh_index = sb_prices._read_json_safe(index_path)
    if not isinstance(fresh_index, dict):
        fresh_index = {}
    fresh_index[q_norm] = resolved_title
    fresh_index[" ".join(resolved_title.strip().lower().split())] = resolved_title
    sb_prices._write_json_atomic(index_path, fresh_index)
    return payload, False


def _print_linked_pages(links: list[str], limit: int = 40) -> None:
    if not links:
        return
    shown = links[:limit]
    suffix = " ..." if len(links) > limit else ""
    print(f"Linked pages ({len(links)}): " + ", ".join(shown) + suffix)


def cmd_wiki(args):
    q = " ".join(args.query).strip()
    is_full = bool(getattr(args, "full", False))
    include_dialogue = bool(getattr(args, "include_dialogue", False))
    section_q = getattr(args, "section", None)
    chars_arg = getattr(args, "chars", None)
    max_chars = int(chars_arg) if chars_arg is not None else (6000 if is_full else 1600)
    refresh = bool(getattr(args, "refresh", False))

    payload, cache_hit = resolve_and_load_wiki_page(
        q,
        cache_dir=WIKI_CACHE_DIR,
        ttl_seconds=WIKI_CACHE_TTL_SECONDS,
        refresh=refresh,
    )
    if payload is None:
        print(f"No wiki page found for '{q}' on hypixelskyblock.minecraft.wiki.")
        return

    title = payload["title"]
    resolved_title = payload["resolved_title"]
    page_url = payload["page_url"]
    fetched_date = datetime.date.fromtimestamp(float(payload["fetched_at"]))
    cache_label = "HIT" if cache_hit else "MISS"
    sections, _all_links = parse_wiki_sections(payload["html"], page_title=resolved_title)

    print(f"[Verified | {page_url} | {fetched_date} | cache: {cache_label}]")
    print(f"Page: {resolved_title}" + (f" (redirected from {title})" if resolved_title != title else ""))

    if section_q:
        target = section_q.lower()
        sec = next((s for s in sections if target in s["title"].lower()), None)
        if not sec:
            avail = [s["title"] for s in sections] or [
                s.get("line", "") for s in (payload.get("sections_meta") or [])
            ]
            print(f"Section '{section_q}' not found. Available sections:")
            print("  " + ", ".join(avail[:25]))
            return
        print(f"Sections read: {sec['title']}")
        _print_linked_pages(sec["links"], limit=30)
        print(f"--- Section: {sec['title']} ---")
        text = sec["text"]
        print(text[:max_chars])
        if len(text) > max_chars:
            print(f"... [truncated at {max_chars} chars; pass --chars N for more]")
        return

    if is_full:
        read_secs: list[dict] = []
        skipped_titles: list[str] = []
        for sec in sections:
            sec_lower = sec["title"].strip().lower()
            is_dialogue = sec_lower == "dialogue" or "dialogue" in sec_lower.split()
            if sec_lower in WIKI_SKIP_SECTIONS or (not include_dialogue and is_dialogue):
                skipped_titles.append(sec["title"])
                continue
            if sec["text"] or sec["links"]:
                read_secs.append(sec)

        linked_pages: list[str] = []
        seen_links: set[str] = set()
        for sec in read_secs:
            for lnk in sec["links"]:
                norm = _normalize_wiki_title(lnk)
                if norm not in seen_links:
                    seen_links.add(norm)
                    linked_pages.append(lnk)

        print("Sections read: " + (", ".join(s["title"] for s in read_secs) if read_secs else "(none)"))
        if skipped_titles:
            print("Skipped: " + ", ".join(skipped_titles))
        _print_linked_pages(linked_pages, limit=40)

        body = "\n\n".join(f"## {s['title']}\n{s['text']}" for s in read_secs if s["text"])
        if body:
            print(body[:max_chars])
            if len(body) > max_chars:
                print(f"... [truncated at {max_chars} chars; pass --chars N for more]")
        return

    # Default intro mode
    intro_sec = next((s for s in sections if s["title"] == "Intro"), sections[0] if sections else None)
    print(f"Sections read: {intro_sec['title'] if intro_sec else '(none)'}")
    if intro_sec and intro_sec["links"]:
        _print_linked_pages(intro_sec["links"], limit=30)
    if intro_sec and intro_sec["text"]:
        print(intro_sec["text"][:max_chars])
        if len(intro_sec["text"]) > max_chars:
            print(f"... [truncated at {max_chars} chars; pass --chars N for more]")
    other_secs = [s["title"] for s in sections if not intro_sec or s["title"] != intro_sec["title"]]
    if other_secs:
        print("Sections:", ", ".join(other_secs[:25]))
    elif payload.get("sections_meta"):
        print("Sections:", ", ".join(s.get("line", "") for s in payload["sections_meta"][:25]))
    print('Tip: pass --full or --section "<name>" to read more cleanly.')


def _normalize_zone_key(raw: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(raw or "").strip().lower()).strip("_")


def cmd_rift_guide(args):
    refresh = bool(getattr(args, "refresh", False))
    zone_arg = getattr(args, "zone", None)
    query_arg = getattr(args, "query", None)

    guide = sb_prices.load_rift_guide(
        instance_dir=mc_local.get_mc_instance_dir(),
        refresh=refresh,
    )
    print(f"[Verified | NEU Rift Guide | {datetime.date.today()}]")
    if not isinstance(guide, dict) or not guide:
        print("Rift guide catalog is empty or unavailable.")
        return

    zone_items = [(str(k), v) for k, v in guide.items() if isinstance(v, list)]
    if not zone_items:
        print("Rift guide catalog is empty or unavailable.")
        return

    if zone_arg:
        z_norm = _normalize_zone_key(zone_arg)
        exact = [(k, v) for k, v in zone_items if _normalize_zone_key(k) == z_norm]
        if exact:
            matched_zones = exact
        else:
            sub_matches = [(k, v) for k, v in zone_items if z_norm and z_norm in _normalize_zone_key(k)]
            if sub_matches:
                matched_zones = sub_matches
            else:
                z_words = [w for w in z_norm.split("_") if w]
                matched_zones = [
                    (k, v)
                    for k, v in zone_items
                    if z_words and all(w in _normalize_zone_key(k) for w in z_words)
                ]
        if not matched_zones:
            print(
                f"No Rift Guide zone matched '{zone_arg}'. Available zones: "
                + ", ".join(k for k, _ in zone_items)
            )
            return
    else:
        matched_zones = zone_items

    q_words = [w for w in re.split(r"\s+", str(query_arg or "").strip().lower()) if w]
    total_shown = 0
    for zone_key, entries in matched_zones:
        filtered = []
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            if q_words:
                haystack = " ".join(
                    [
                        str(entry.get("id") or ""),
                        strip_mc_colors(str(entry.get("name") or "")),
                        strip_mc_colors(str(entry.get("description") or "")),
                    ]
                ).lower()
                if not all(w in haystack for w in q_words):
                    continue
            filtered.append(entry)

        if q_words and not filtered:
            continue

        zone_label = zone_key.replace("_", " ").title()
        print(f"Zone: {zone_label} ({zone_key}) — {len(filtered)} entries")
        for entry in filtered:
            total_shown += 1
            eid = str(entry.get("id") or "")
            name = strip_mc_colors(str(entry.get("name") or eid)).strip()
            desc = strip_mc_colors(str(entry.get("description") or "")).strip()
            wiki = str(entry.get("wiki") or "").strip()
            print(f"  - {name}" + (f" (id: {eid})" if eid else ""))
            if desc:
                print(f"    {desc}")
            if wiki:
                print(f"    Wiki: {wiki}")

    if q_words and total_shown == 0:
        print(f"No Rift Guide entries matched '{query_arg}'.")


def cmd_history(args):
    q = " ".join(args.query).strip()
    resolved = _resolve_wiki_page(q)
    if resolved is None:
        print(f"No wiki page found for '{q}' on hypixelskyblock.minecraft.wiki.")
        return
    title, resolved_title, page_url, sections = resolved
    sec = next((s for s in sections if "history" in s.get("line", "").lower()), None)
    print(f"[Verified | {page_url}#History | {datetime.date.today()}]")
    print(f"Page: {resolved_title}" + (f" (redirected from {title})" if resolved_title != title else ""))
    if sec is None:
        print("No History section found on this wiki page.")
        return
    html_body = _fetch_wiki_section_html(resolved_title, sec["index"])
    rows = parse_wiki_history_rows(html_body)
    if not rows:
        print("History section parsed 0 table rows.")
        return
    limit = max(1, int(getattr(args, "limit", 8) or 8))
    recent = rows[-limit:]
    flagged = any(_RECENT_REWORK_RE.search(f"{p} {d}") for p, d in recent)
    if flagged:
        print("[RECENT REWORK/CHANGE] Recent 2025/2026 or rework/nerf/buff entries detected!")
    print(f"Recent History ({len(recent)} of {len(rows)} entries, oldest -> newest):")
    for patch, desc in recent:
        mark = " [!]" if _RECENT_REWORK_RE.search(f"{patch} {desc}") else ""
        print(f"  - {patch}: {desc}{mark}")


_HTML_HINT_RE = re.compile(r"<(?:html|div|table|p|h[1-6]|ul|ol|span)\b", re.IGNORECASE)


def _normalize_wiki_text(raw, page_title: str) -> str | None:
    if raw is None:
        return None
    if isinstance(raw, dict):
        if isinstance(raw.get("html"), str):
            sections, _ = parse_wiki_sections(
                raw["html"],
                page_title=str(raw.get("resolved_title") or page_title),
            )
            return "\n".join(f"{sec['title']}\n{sec['text']}" for sec in sections)
        if isinstance(raw.get("text"), str):
            return raw["text"]
        return json.dumps(raw)
    if isinstance(raw, str):
        if _HTML_HINT_RE.search(raw):
            sections, _ = parse_wiki_sections(raw, page_title=page_title)
            return "\n".join(f"{sec['title']}\n{sec['text']}" for sec in sections)
        return raw
    return str(raw)


def _audit_tips_freshness(
    catalog_path: Path,
    now_utc: datetime.datetime,
    stale_days: int,
) -> dict:
    tips = sb_tip.load_tips_catalog(catalog_path)
    stale: list[dict] = []
    missing_source: list[str] = []
    for tip in tips:
        tid = str(tip.get("id"))
        if sb_tip.is_tip_stale(tip, now_utc=now_utc, max_age_days=stale_days):
            stale.append(
                {
                    "id": tid,
                    "verified": tip.get("verified"),
                    "age_days": sb_tip.tip_age_days(tip, now_utc=now_utc),
                    "title": tip.get("title"),
                }
            )
        src = tip.get("source")
        if not isinstance(src, str) or not src.strip():
            missing_source.append(tid)
    return {"total": len(tips), "stale": stale, "missing_source": missing_source}


def _audit_wiki_cache_freshness(wiki_cache_dir: Path, now_ts: float) -> dict:
    ttl_days = max(1, int(WIKI_CACHE_TTL_SECONDS // 86400))
    if not wiki_cache_dir.is_dir():
        return {"total": 0, "expired": [], "ttl_days": ttl_days}
    page_files = sorted(
        (p for p in wiki_cache_dir.glob("*.json") if p.name != "index.json"),
        key=lambda p: p.name,
    )
    expired: list[str] = []
    for page_file in page_files:
        try:
            age = now_ts - page_file.stat().st_mtime
        except OSError:
            age = WIKI_CACHE_TTL_SECONDS + 1
        if age >= WIKI_CACHE_TTL_SECONDS:
            expired.append(page_file.name)
    return {"total": len(page_files), "expired": expired, "ttl_days": ttl_days}


def _audit_constants_freshness(
    *,
    offline: bool,
    refresh: bool,
    cache_dir: Path,
    wiki_loader,
) -> tuple[list[dict], bool]:
    if offline:
        entries = [
            {
                "id": meta["id"],
                "wiki_page": meta["wiki_page"],
                "status": "SKIPPED",
                "detail": "offline mode",
            }
            for meta in sb_constants.CONSTANTS_METADATA
        ]
        return entries, False

    def _default_loader(page: str, do_refresh: bool) -> dict | None:
        payload, _hit = resolve_and_load_wiki_page(
            page,
            cache_dir=cache_dir,
            ttl_seconds=WIKI_CACHE_TTL_SECONDS,
            refresh=do_refresh,
        )
        return payload

    loader = wiki_loader if wiki_loader is not None else _default_loader
    page_cache: dict[str, tuple[str | None, str | None]] = {}
    entries: list[dict] = []
    has_drift = False

    for meta in sb_constants.CONSTANTS_METADATA:
        cid = meta["id"]
        page = meta["wiki_page"]
        anchors = meta.get("anchors") or []

        if page not in page_cache:
            try:
                raw = loader(page, refresh)
                page_cache[page] = (_normalize_wiki_text(raw, page), None)
            except (urllib.error.URLError, OSError, TimeoutError, ValueError, json.JSONDecodeError) as exc:
                page_cache[page] = (None, str(exc))

        text, err = page_cache[page]
        if err is not None:
            entries.append(
                {
                    "id": cid,
                    "wiki_page": page,
                    "status": "WARN",
                    "detail": f"fetch error: {err}",
                }
            )
            continue
        if text is None:
            entries.append(
                {
                    "id": cid,
                    "wiki_page": page,
                    "status": "WARN",
                    "detail": "wiki page not found",
                }
            )
            continue

        missing = [pat for pat in anchors if not re.search(pat, text, flags=re.IGNORECASE)]
        if missing:
            has_drift = True
            entries.append(
                {
                    "id": cid,
                    "wiki_page": page,
                    "status": "DRIFT",
                    "detail": f"missing anchor(s): {', '.join(missing)}",
                }
            )
        else:
            entries.append(
                {
                    "id": cid,
                    "wiki_page": page,
                    "status": "OK",
                    "detail": f"matched {len(anchors)} anchor(s) (verified {meta.get('verified', 'unknown')})",
                }
            )

    return entries, has_drift


def audit_freshness(
    *,
    offline: bool = False,
    refresh: bool = False,
    stale_days: int = sb_tip.TIP_STALE_DAYS,
    catalog_path: Path | None = None,
    wiki_cache_dir: Path | None = None,
    now_utc: datetime.datetime | None = None,
    wiki_loader=None,
) -> dict:
    """Audit tips catalog freshness, wiki cache TTL expirations, and Patch 0.28 constant anchors."""
    now = sb_tip._normalize_utc(now_utc)
    cat_path = Path(catalog_path) if catalog_path is not None else sb_tip.CATALOG_PATH
    cache_dir = Path(wiki_cache_dir) if wiki_cache_dir is not None else WIKI_CACHE_DIR

    tips_report = _audit_tips_freshness(cat_path, now, int(stale_days))
    cache_report = _audit_wiki_cache_freshness(cache_dir, now.timestamp())
    constants_report, has_drift = _audit_constants_freshness(
        offline=bool(offline),
        refresh=bool(refresh),
        cache_dir=cache_dir,
        wiki_loader=wiki_loader,
    )
    return {
        "tips": tips_report,
        "wiki_cache": cache_report,
        "constants": constants_report,
        "has_drift": has_drift,
    }


def format_audit_freshness(report: dict) -> str:
    """Format an audit_freshness() report into a concise multi-line CLI summary."""
    tips = report.get("tips") or {}
    cache = report.get("wiki_cache") or {}
    constants = report.get("constants") or []
    has_drift = bool(report.get("has_drift"))
    has_warn = any(entry.get("status") == "WARN" for entry in constants)

    if has_drift:
        header_status = "DRIFT"
    elif has_warn:
        header_status = "WARN"
    else:
        header_status = "OK"
    lines = [f"[Freshness Audit | {header_status}]"]

    stale_list = tips.get("stale") or []
    missing_src = tips.get("missing_source") or []
    lines.append(
        f"Tips Catalog: total={tips.get('total', 0)} | "
        f"stale={len(stale_list)} | missing_source={len(missing_src)}"
    )
    for item in stale_list:
        age_str = f"{item['age_days']}d" if item.get("age_days") is not None else "unverified"
        lines.append(f"  - [STALE] {item.get('id')} ({age_str}, verified={item.get('verified')})")
    for tid in missing_src:
        lines.append(f"  - [MISSING_SOURCE] {tid}")

    expired_list = cache.get("expired") or []
    lines.append(
        f"Wiki Cache (TTL={cache.get('ttl_days', 3)}d): "
        f"total={cache.get('total', 0)} | expired={len(expired_list)}"
    )
    for fname in expired_list:
        lines.append(f"  - [EXPIRED] {fname}")

    lines.append(f"Constants ({len(constants)}):")
    for entry in constants:
        lines.append(
            f"  - [{entry.get('status')}] {entry.get('id')} ({entry.get('wiki_page')}): {entry.get('detail')}"
        )

    return "\n".join(lines)


def cmd_audit_freshness(args) -> int:
    report = audit_freshness(
        offline=bool(getattr(args, "offline", False)),
        refresh=bool(getattr(args, "refresh", False)),
        stale_days=int(getattr(args, "stale_days", sb_tip.TIP_STALE_DAYS)),
    )
    print(format_audit_freshness(report))
    return 1 if report.get("has_drift") else 0


def cmd_calendar(args) -> int:
    now_utc = datetime.datetime.now(datetime.timezone.utc)
    election = None
    election_err: str | None = None
    try:
        election = fetch_json("https://api.hypixel.net/v2/resources/skyblock/election", timeout=10)
    except Exception as exc:
        election_err = str(exc)

    res = sb_calendar.compute_calendar_events(
        now_utc,
        election=election,
        window_hours=float(getattr(args, "hours", 24.0)),
        include_all_yearly=bool(getattr(args, "all_yearly", False)),
    )
    now_str = now_utc.strftime("%Y-%m-%d %H:%M UTC")
    if election is not None:
        print(f"[Verified | SkyBlock Epoch + Hypixel Election API | {now_str}]")
    else:
        print(
            f"[Verified | SkyBlock Epoch (offline: live election unavailable: {election_err}) | {now_str}]"
        )
    print(sb_calendar.format_calendar(res))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Grounded SkyBlock Lookup CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("mayor", help="Current Mayor, perks & election")

    p_bz = sub.add_parser("bazaar", help="Live Bazaar prices")
    p_bz.add_argument("query", nargs="+")
    p_bz.add_argument("--limit", type=int, default=8)

    p_ah = sub.add_parser("ah", help="Official Hypixel Live AH BIN price, active listing count, and real sales volume")
    p_ah.add_argument("query", nargs="+")
    p_ah.add_argument("--limit", type=int, default=5, help="Max matched AH items to show (default 5)")
    p_ah.add_argument("--refresh", action="store_true", help="Bypass 5-min live AH & 6h volume cache")
    p_ah.add_argument("--no-network", action="store_true", help="Do not hit network; use cached prices/volume only")

    p_vol = sub.add_parser("volume", help="Detailed 1d/7d/30d market sales volume, trend, and demand tier")
    p_vol.add_argument("query", nargs="+")
    p_vol.add_argument("--refresh", action="store_true", help="Bypass 6h volume cache")
    p_vol.add_argument("--no-network", action="store_true", help="Do not hit network; use cached prices/volume only")

    p_it = sub.add_parser("item", help="Exact item stats, requirements, lore & recipe")
    p_it.add_argument("query", nargs="+")

    p_pet = sub.add_parser("pet", help="Exact NEU pet stats & perks (optional live AH pricing)")
    p_pet.add_argument("query", nargs="+")
    p_pet.add_argument("--rarity", help="Target rarity (COMMON..MYTHIC; default LEGENDARY/highest)")
    p_pet.add_argument("--level", type=int, default=None, help="Target level (default 100, or 200 for Golden Dragon)")
    p_pet.add_argument("--price", action="store_true", help="Also query Official Live AH BIN prices by level bucket")
    p_pet.add_argument("--refresh", action="store_true", help="Bypass cached petnums / 5-min live AH cache")

    p_wk = sub.add_parser("wiki", help="Clean rendered MediaWiki extract from hypixelskyblock.minecraft.wiki")
    p_wk.add_argument("query", nargs="+")
    p_wk.add_argument("--section", help="Specific section name to read")
    p_wk.add_argument("--full", action="store_true", help="Read all content sections (skipping boilerplate)")
    p_wk.add_argument("--include-dialogue", action="store_true", help="Include Dialogue sections when using --full")
    p_wk.add_argument("--chars", type=int, default=None, help="Max output chars (default 6000 for --full, 1600 otherwise)")
    p_wk.add_argument("--refresh", action="store_true", help="Bypass 3-day local wiki cache")

    p_rg = sub.add_parser("rift-guide", help="NEU Rift Guide objectives by zone or keyword")
    p_rg.add_argument("--zone", help="Filter by Rift zone (e.g. 'Black Lagoon', 'black_lagoon', 'lagoon')")
    p_rg.add_argument("--query", help="Filter entries by text query")
    p_rg.add_argument("--refresh", action="store_true", help="Bypass cached remote NEU rift_guide.json")

    p_hist = sub.add_parser("history", help="Recent patch History table from hypixelskyblock.minecraft.wiki")
    p_hist.add_argument("query", nargs="+")
    p_hist.add_argument("--limit", type=int, default=8, help="Number of most recent entries to show (default 8)")

    p_af = sub.add_parser("audit-freshness", help="Audit tip staleness, 3-day wiki cache TTL, and Patch 0.28 constant anchors")
    p_af.add_argument("--offline", action="store_true", help="Skip live wiki checks and audit local tips & wiki cache only")
    p_af.add_argument("--refresh", action="store_true", help="Bypass 3-day wiki cache when verifying constant anchors")
    p_af.add_argument(
        "--stale-days",
        type=int,
        default=sb_tip.TIP_STALE_DAYS,
        help=f"Tip age threshold in days (default: {sb_tip.TIP_STALE_DAYS})",
    )

    p_cal = sub.add_parser("calendar", help="Live SkyBlock epoch calendar, upcoming events, and Mayor/Minister modifiers")
    p_cal.add_argument("--hours", type=float, default=24.0, help="Lookahead window in hours (default: 24.0)")
    p_cal.add_argument("--all-yearly", action="store_true", help="Include next occurrence of all yearly events beyond --hours")

    args = parser.parse_args(argv)
    rc = {
        "mayor": cmd_mayor,
        "bazaar": cmd_bazaar,
        "ah": cmd_ah,
        "volume": cmd_volume,
        "item": cmd_item,
        "pet": cmd_pet,
        "wiki": cmd_wiki,
        "rift-guide": cmd_rift_guide,
        "history": cmd_history,
        "audit-freshness": cmd_audit_freshness,
        "calendar": cmd_calendar,
    }[args.cmd](args)
    return int(rc or 0)


if __name__ == "__main__":
    raise SystemExit(main())
