#!/usr/bin/env python3
"""Grounded Hypixel SkyBlock lookup CLI (Hypixel Public API v2, NEU Repo, Minecraft Wiki, CoflNet)."""

import argparse
import datetime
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
import sb_prices  # noqa: E402

CACHE_DIR = ROOT / "tools" / ".cache"
UA = "SkyblockAgent/2.0 (local personal CLI)"
WIKI_API = "https://hypixelskyblock.minecraft.wiki/api.php"
NEU_RAW = "https://raw.githubusercontent.com/NotEnoughUpdates/NotEnoughUpdates-REPO/master/items"
NEU_PETNUMS_RAW = (
    "https://raw.githubusercontent.com/NotEnoughUpdates/NotEnoughUpdates-REPO/"
    "master/constants/petnums.json"
)
PET_RARITY_ORDER = ("COMMON", "UNCOMMON", "RARE", "EPIC", "LEGENDARY", "MYTHIC")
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
        pet_id, petnums = _try_match_pet_for_query(q_raw)
        if pet_id is not None:
            print(f"[Pet detected for '{q_raw}' — Hypixel Items API excludes Pets; showing NEU Pet data]")
            _render_pet(pet_id, petnums, rarity=None, level=None, show_price=False, refresh=False)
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


def load_pet_item_json(
    pet_id: str,
    rarity_idx: int,
    instance_dir: Path | None = None,
    fetcher=None,
) -> dict | None:
    """Load NEU <PET_ID>;<rarity_idx>.json from local neurepo (read-only) or NEU GitHub raw."""
    fname = f"{pet_id};{rarity_idx}.json"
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
    url = f"{NEU_RAW}/{urllib.parse.quote(f'{pet_id};{rarity_idx}')}.json"
    try:
        fn = fetcher or fetch_json
        data = fn(url, timeout=10) if fetcher is None else fn(url)
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def _match_pet_id(query: str, petnums: dict) -> str | None:
    if not isinstance(petnums, dict) or not petnums:
        return None
    q_clean = re.sub(r"\bpet\b", "", str(query or ""), flags=re.IGNORECASE).strip()
    q_norm = re.sub(r"[^A-Z0-9]+", "_", q_clean.upper()).strip("_")
    if not q_norm:
        return None
    if q_norm in petnums:
        return q_norm
    words = [w for w in q_norm.split("_") if w]
    candidates = []
    for pid in petnums:
        pu = str(pid).upper()
        if pu.startswith(q_norm):
            candidates.append((0, len(pu), pid))
        elif all(w in pu for w in words):
            candidates.append((1, len(pu), pid))
    if not candidates:
        return None
    candidates.sort()
    return candidates[0][2]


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


def _render_pet(
    pet_id: str,
    petnums: dict,
    *,
    rarity: str | None,
    level: int | None,
    show_price: bool,
    refresh: bool,
) -> None:
    pet_entry = petnums[pet_id]
    chosen_rarity = _choose_pet_rarity(pet_entry, rarity)
    avail = [r for r in PET_RARITY_ORDER if r in pet_entry]
    r_idx = sb_prices.PET_RARITY_INDEX.get(chosen_rarity, 4)

    target_lvl, stat_nums, other_nums = interpolate_pet_numbers(pet_entry, chosen_rarity, level)
    item_json = load_pet_item_json(pet_id, r_idx)
    display = (
        strip_mc_colors(str(item_json.get("displayname", pet_id))).replace("{LVL}", str(target_lvl))
        if isinstance(item_json, dict)
        else f"[Lvl {target_lvl}] {pet_id.replace('_', ' ').title()}"
    )

    print(f"[Verified | NEU Pet Repo + petnums.json | {datetime.date.today()}]")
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
            max_lbl = f"Max Lvl ({200 if pet_id == 'GOLDEN_DRAGON' else 100})"
            parts = [
                _fmt_pet_bucket("Lvl 1", pstats.get("lvl1")),
                _fmt_pet_bucket(max_lbl, pstats.get("max")),
                _fmt_pet_bucket("Any Lvl", pstats.get("any")),
            ]
            stale_tag = " [STALE CACHE]" if "ah" in prices.stale_sources else ""
            print(f"Live AH ({chosen_rarity}){stale_tag}: " + " | ".join(parts))


def cmd_pet(args):
    q_raw = " ".join(args.query).strip()
    petnums = load_petnums(refresh=bool(getattr(args, "refresh", False)))
    pet_id = _match_pet_id(q_raw, petnums)
    if pet_id is None:
        print(f"No SkyBlock pet matched '{q_raw}' in NEU petnums.json.")
        return
    _render_pet(
        pet_id,
        petnums,
        rarity=getattr(args, "rarity", None),
        level=getattr(args, "level", None),
        show_price=bool(getattr(args, "price", False)),
        refresh=bool(getattr(args, "refresh", False)),
    )


class _WikiHTMLParser(HTMLParser):
    """Stdlib HTML-to-text converter preserving tables (including nested) and stripping CSS/JS/navboxes."""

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

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._skip_depth = 0
        self._chunks: list[str] = []
        self._row_stack: list[dict] = []

    def _is_skipped_attr(self, tag: str, attrs: list[tuple[str, str | None]]) -> bool:
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        cls_tokens = set(attr_map.get("class", "").lower().split())
        if tag == "sup" and "reference" in cls_tokens:
            return True
        if tag in ("div", "table", "aside") and bool(
            cls_tokens & {"navbox", "mw-editsection", "toc", "noprint"}
        ):
            return True
        return False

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
        self._emit(data)

    def _emit(self, text: str) -> None:
        if self._row_stack and self._row_stack[-1]["cell_buf"] is not None:
            self._row_stack[-1]["cell_buf"].append(text)
        else:
            self._chunks.append(text)

    def get_text(self) -> str:
        raw = html_mod.unescape("".join(self._chunks))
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


def clean_wiki_html(html_text: str) -> str:
    """Convert MediaWiki rendered HTML into compact plain text preserving tables and lists."""
    parser = _WikiHTMLParser()
    parser.feed(html_text or "")
    parser.close()
    return parser.get_text()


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


def cmd_wiki(args):
    q = " ".join(args.query).strip()
    resolved = _resolve_wiki_page(q)
    if resolved is None:
        print(f"No wiki page found for '{q}' on hypixelskyblock.minecraft.wiki.")
        return
    title, resolved_title, page_url, sections = resolved

    print(f"[Verified | {page_url} | {datetime.date.today()}]")
    print(f"Page: {resolved_title}" + (f" (redirected from {title})" if resolved_title != title else ""))

    if args.section:
        target = args.section.lower()
        sec = next((s for s in sections if target in s.get("line", "").lower()), None)
        if not sec:
            print(f"Section '{args.section}' not found. Available sections:")
            print("  " + ", ".join(s.get("line", "") for s in sections[:25]))
            return
        html_body = _fetch_wiki_section_html(resolved_title, sec["index"])
        cleaned = clean_wiki_html(html_body) if html_body else ""
        if not cleaned:
            wt_resp = fetch_json(
                f"{WIKI_API}?action=parse&page={urllib.parse.quote(resolved_title)}"
                f"&redirects=1&section={sec['index']}&prop=wikitext&format=json"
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

    p_pet = sub.add_parser("pet", help="Exact NEU pet stats & perks (optional live AH pricing)")
    p_pet.add_argument("query", nargs="+")
    p_pet.add_argument("--rarity", help="Target rarity (COMMON..MYTHIC; default LEGENDARY/highest)")
    p_pet.add_argument("--level", type=int, default=None, help="Target level (default 100, or 200 for Golden Dragon)")
    p_pet.add_argument("--price", action="store_true", help="Also query Official Live AH BIN prices by level bucket")
    p_pet.add_argument("--refresh", action="store_true", help="Bypass cached petnums / 5-min live AH cache")

    p_wk = sub.add_parser("wiki", help="Clean rendered MediaWiki extract from hypixelskyblock.minecraft.wiki")
    p_wk.add_argument("query", nargs="+")
    p_wk.add_argument("--section", help="Specific section name to read")
    p_wk.add_argument("--chars", type=int, default=1600)

    p_hist = sub.add_parser("history", help="Recent patch History table from hypixelskyblock.minecraft.wiki")
    p_hist.add_argument("query", nargs="+")
    p_hist.add_argument("--limit", type=int, default=8, help="Number of most recent entries to show (default 8)")

    args = parser.parse_args()
    {
        "mayor": cmd_mayor,
        "bazaar": cmd_bazaar,
        "ah": cmd_ah,
        "item": cmd_item,
        "pet": cmd_pet,
        "wiki": cmd_wiki,
        "history": cmd_history,
    }[args.cmd](args)


if __name__ == "__main__":
    main()
