#!/usr/bin/env python3
"""Grounded Hypixel SkyBlock lookup CLI (Hypixel Public API v2, NEU Repo, Minecraft Wiki, CoflNet)."""

import argparse
import datetime
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parent.parent
TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import sb_prices  # noqa: E402

CACHE_DIR = ROOT / "tools" / ".cache"
UA = "SkyblockAgent/1.0 (local personal CLI)"
WIKI_API = "https://hypixelskyblock.minecraft.wiki/api.php"
NEU_RAW = "https://raw.githubusercontent.com/NotEnoughUpdates/NotEnoughUpdates-REPO/master/items"


def fetch_json(url: str, timeout: int = 15):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def strip_mc_colors(text: str) -> str:
    return re.sub(r"§[0-9a-fk-orA-FK-OR]", "", text or "")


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
    q = " ".join(args.query).upper().replace(" ", "_")
    q_words = [w for w in re.split(r"[^A-Z0-9]+", q) if w]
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
        vol = qs.get("buyMovingWeek", 0)
        print(f"- {pid}: InstaBuy={fmt_coins(buy)} | InstaSell={fmt_coins(sell)} | WkVol={fmt_coins(vol)}")


def cmd_ah(args):
    item_id = "_".join(args.query).upper()
    refresh = bool(getattr(args, "refresh", False))
    prices = sb_prices.load_market_prices(refresh=refresh)
    est = prices.ah_est.get(item_id)
    now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")

    if "ah" in prices.stale_sources and not prices.ah_live:
        print(f"[Unverified | Hypixel Live AH API v2 | {now_str}]")
        print("[!] Live AH fetch failed and no cached snapshot is available.")
        hist_part = f" | HistRef={fmt_coins(est)}" if est else ""
        print(f"- {item_id}: Live AH UNAVAILABLE (cannot verify active BINs){hist_part}")
        return

    print(f"[Verified | Hypixel Live AH API v2 | {now_str}]")
    if "ah" in prices.stale_sources:
        print("[!] Stale live AH cache fallback used.")

    stats = prices.ah_stats(item_id)
    if stats is not None:
        low_liq, _ = prices.is_low_liquidity_ah(item_id)
        tag = " [LOW-LIQ]" if low_liq else ""
        est_part = f" | EstRef={fmt_coins(est)}" if est else ""
        print(
            f"- {item_id}: LBIN={fmt_coins(stats['lowest'])} | "
            f"2ndLBIN={fmt_coins(stats['second_lowest'])} | "
            f"ActiveBINs={stats['count']}{est_part}{tag}"
        )
    else:
        hist_part = f" | HistRef={fmt_coins(est)}" if est else ""
        print(f"- {item_id}: ActiveBINs=0 (NONE ON AH){hist_part}")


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
        print(f"No SkyBlock item matched '{q_raw}'.")
        return

    it = scored[0][1]
    iid = it.get("id")
    print(f"[Verified | Hypixel Items API + NEU Repo | {datetime.date.today()}]")
    print(f"Item: {strip_mc_colors(it.get('name', iid))} (ID: {iid})")
    print(f"Tier: {it.get('tier', 'N/A')} | Category: {it.get('category', 'N/A')} | NPC Sell: {fmt_coins(it.get('npc_sell_price'))} | Soulbound: {it.get('soulbound', False)}")
    if it.get("stats"):
        print("Stats:", ", ".join(f"{k}={v}" for k, v in it["stats"].items()))
    if it.get("requirements"):
        print("Requirements:", json.dumps(it["requirements"]))
    if it.get("upgrade_costs"):
        print(f"Has Essence Upgrades: {len(it['upgrade_costs'])} tiers")

    # Fetch NEU Repo details (lore + crafting recipe)
    try:
        neu = fetch_json(f"{NEU_RAW}/{urllib.parse.quote(iid)}.json", timeout=10)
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
    except Exception:
        print("(NEU extra details unavailable for this ID)")

    if len(scored) > 1:
        others = [f"{strip_mc_colors(x[1].get('name', ''))} ({x[1].get('id')})" for x in scored[1:5]]
        print("Other close matches:", "; ".join(others))


def clean_wikitext(wt: str) -> str:
    wt = re.sub(r"<!--.*?-->", "", wt, flags=re.S)
    wt = re.sub(r"<ref[^>]*>.*?</ref>", "", wt, flags=re.S)
    wt = re.sub(r"<[^>]+>", " ", wt)
    wt = re.sub(r"\[\[(?:[^|\]]*\|)?([^\]]+)\]\]", r"\1", wt)
    wt = re.sub(r"\{\{[^{}]*\}\}", "", wt)
    wt = re.sub(r"'{2,}", "", wt)
    wt = re.sub(r"\n{3,}", "\n\n", wt)
    return wt.strip()


def cmd_wiki(args):
    q = " ".join(args.query).strip()
    search_url = f"{WIKI_API}?action=opensearch&search={urllib.parse.quote(q)}&limit=5&format=json"
    res = fetch_json(search_url)
    titles = res[1] if len(res) > 1 else []
    urls = res[3] if len(res) > 3 else []
    if not titles:
        # Fallback to fulltext search
        s2 = fetch_json(f"{WIKI_API}?action=query&list=search&srsearch={urllib.parse.quote(q)}&srlimit=5&format=json")
        hits = (s2.get("query") or {}).get("search") or []
        if not hits:
            print(f"No wiki page found for '{q}' on hypixelskyblock.minecraft.wiki.")
            return
        title = hits[0]["title"]
        page_url = f"https://hypixelskyblock.minecraft.wiki/w/{urllib.parse.quote(title.replace(' ', '_'))}"
    else:
        title = titles[0]
        page_url = urls[0]

    sec_resp = fetch_json(f"{WIKI_API}?action=parse&page={urllib.parse.quote(title)}&redirects=1&prop=sections&format=json")
    parse_obj = sec_resp.get("parse") or {}
    resolved_title = parse_obj.get("title") or title
    page_url = f"https://hypixelskyblock.minecraft.wiki/w/{urllib.parse.quote(resolved_title.replace(' ', '_'))}"
    sections = parse_obj.get("sections") or []

    print(f"[Verified | {page_url} | {datetime.date.today()}]")
    print(f"Page: {resolved_title}" + (f" (redirected from {title})" if resolved_title != title else ""))

    if args.section:
        target = args.section.lower()
        sec = next((s for s in sections if target in s.get("line", "").lower()), None)
        if not sec:
            print(f"Section '{args.section}' not found. Available sections:")
            print("  " + ", ".join(s.get("line", "") for s in sections[:25]))
            return
        wt_resp = fetch_json(
            f"{WIKI_API}?action=parse&page={urllib.parse.quote(resolved_title)}&redirects=1&section={sec['index']}&prop=wikitext&format=json"
        )
        wt = ((wt_resp.get("parse") or {}).get("wikitext") or {}).get("*", "")
        cleaned = clean_wikitext(wt)
        print(f"--- Section: {sec['line']} ---")
        print(cleaned[: args.chars])
        if len(cleaned) > args.chars:
            print(f"... [truncated at {args.chars} chars; pass --chars N for more]")
    else:
        ext_resp = fetch_json(
            f"{WIKI_API}?action=query&titles={urllib.parse.quote(resolved_title)}&redirects=1&prop=extracts&exintro=1&explaintext=1&format=json"
        )
        pages = (ext_resp.get("query") or {}).get("pages") or {}
        extract = next(iter(pages.values()), {}).get("extract", "").strip()
        if extract:
            print(extract[: args.chars])
        if sections:
            print("Sections:", ", ".join(s.get("line", "") for s in sections[:25]))
            print('Tip: pass --section "<name>" to read a specific section cleanly.')


def main():
    parser = argparse.ArgumentParser(description="Grounded SkyBlock Lookup CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("mayor", help="Current Mayor, perks & election")

    p_bz = sub.add_parser("bazaar", help="Live Bazaar prices")
    p_bz.add_argument("query", nargs="+")
    p_bz.add_argument("--limit", type=int, default=8)

    p_ah = sub.add_parser("ah", help="Official Hypixel Live AH BIN price & active listing count by item ID")
    p_ah.add_argument("query", nargs="+")
    p_ah.add_argument("--refresh", action="store_true", help="Bypass 5-min live AH cache")

    p_it = sub.add_parser("item", help="Exact item stats, requirements, lore & recipe")
    p_it.add_argument("query", nargs="+")

    p_wk = sub.add_parser("wiki", help="Clean MediaWiki extract from hypixelskyblock.minecraft.wiki")
    p_wk.add_argument("query", nargs="+")
    p_wk.add_argument("--section", help="Specific section name to read")
    p_wk.add_argument("--chars", type=int, default=1600)

    args = parser.parse_args()
    {"mayor": cmd_mayor, "bazaar": cmd_bazaar, "ah": cmd_ah, "item": cmd_item, "wiki": cmd_wiki}[args.cmd](args)


if __name__ == "__main__":
    main()
