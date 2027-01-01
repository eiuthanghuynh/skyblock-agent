#!/usr/bin/env python3
"""Authentic Hypixel / Minecraft Pixel-Art 10x10 Greenhouse Renderer (zero-dep stdlib SVG + optional Pillow PNG)."""

from __future__ import annotations

import math
from pathlib import Path
import re
import sys
from typing import Any
from xml.sax.saxutils import escape as _xml_escape

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import mc_sprites  # noqa: E402
import sb_greenhouse  # noqa: E402

CANVAS_WIDTH = 1280
CANVAS_HEIGHT = 720

_XML_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

# Authentic Minecraft Dark-UI & Hypixel Item Tooltip Palette (pixel-art, zero rounded corners)
BACKDROP_BG = "#0E0F17"
BACKDROP_FRAME = "#181B29"

MC_WIN_OUTER = "#07080D"
MC_WIN_LIGHT = "#3D425E"
MC_WIN_DARK = "#141622"
MC_WIN_BODY = "#232638"

SLOT_SHADOW = "#11131C"
SLOT_HIGHLIGHT = "#363A52"

LOCKED_BG = "#171924"
LOCKED_DOT = "#272B3E"

EMPTY_BG = "#3C2D20"
EMPTY_DETAIL = "#2C2016"

EXPAND_BG = "#122C3B"
EXPAND_ACCENT = "#55FFFF"

MUT_OUTER = "#144B22"
MUT_EMERALD = "#55FF55"
MUT_BG = "#122D20"

# Hypixel SkyBlock Tooltip
TOOLTIP_OUTER = "#09000E"
TOOLTIP_FILL = "#100010"
TOOLTIP_BORDER_TOP = "#5000FF"
TOOLTIP_BORDER_BOT = "#28007F"
TOOLTIP_DIVIDER = "#2A184A"

CHAT_BOX_BG = "#08080D"
CHAT_BOX_BORDER = "#3B3B4F"

# Minecraft § color codes tuned for >= 4.5:1 readability on dark surfaces
MC_WHITE = "#FFFFFF"
MC_GRAY = "#AAAAAA"
MC_DARK_GRAY = "#8E95B2"
MC_GOLD = "#FFAA00"
MC_YELLOW = "#FFFF55"
MC_GREEN = "#55FF55"
MC_AQUA = "#55FFFF"
MC_RED = "#FF5555"

_RARITY_COLORS: dict[str, str] = {
    "common": "#FFFFFF",
    "uncommon": "#55FF55",
    "rare": "#7080FF",
    "epic": "#C655FF",
    "legendary": "#FFAA00",
    "mythic": "#FF55FF",
    "special": "#FF5555",
}

_PLANT_CATALOG: dict[str, dict[str, Any]] = {
    **sb_greenhouse.CROP_CATALOG,
    **sb_greenhouse.MUTATION_CATALOG,
}

_SOIL_META: dict[str, tuple[str, str, str, str]] = {
    "farmland": ("F", "#3A2818", "#FFD8A8", "Farmland"),
    "sand": ("S", "#4B3F1D", "#FFF099", "Sand"),
    "soul_sand": ("SS", "#362030", "#E9D5FF", "Soul Sand"),
    "mycelium": ("M", "#32274B", "#DDD6FE", "Mycelium"),
    "netherrack": ("N", "#4A181C", "#FFB8B8", "Netherrack"),
    "end_stone": ("E", "#424822", "#F6F7A8", "End Stone"),
}

_CROP_COLORS: dict[str, str] = {
    "wheat": "#E6B84C",
    "potato": "#C9A46B",
    "carrot": "#E67E22",
    "pumpkin": "#D96B27",
    "melon": "#6AB04C",
    "cocoa_beans": "#9E6B47",
    "sugar_cane": "#38D9A9",
    "cactus": "#27AE60",
    "nether_wart": "#D64545",
    "red_mushroom": "#E17055",
    "brown_mushroom": "#B07D56",
    "moonflower": "#74B9FF",
    "sunflower": "#F1C40F",
    "wild_rose": "#FD79A8",
    "fire": "#F97316",
    "dead_plant": "#94A3B8",
    "fermento": "#C655FF",
}

_SHORT_LABELS: dict[str, str] = {
    "wheat": "Wheat",
    "potato": "Potato",
    "carrot": "Carrot",
    "pumpkin": "Pumpk",
    "melon": "Melon",
    "cocoa_beans": "Cocoa",
    "sugar_cane": "Cane",
    "cactus": "Cactus",
    "nether_wart": "N.Wart",
    "red_mushroom": "R.Shrm",
    "brown_mushroom": "B.Shrm",
    "moonflower": "Moonfl",
    "sunflower": "Sunflw",
    "wild_rose": "W.Rose",
    "fire": "Fire",
    "dead_plant": "Dead",
    "fermento": "Fermnt",
    "ashwreath": "Ashwr",
    "choconut": "Chocnt",
    "dustgrain": "Dustgr",
    "gloomgourd": "Gloom",
    "lonelily": "Lonel",
    "scourroot": "Scour",
    "shadevine": "Shade",
    "veilshroom": "Veils",
    "witherbloom": "Wither",
    "chocoberry": "Chocob",
    "cindershade": "Cinder",
    "coalroot": "Coalrt",
    "creambloom": "Cream",
    "duskbloom": "Duskb",
    "thornshade": "Thorn",
    "blastberry": "Blast",
    "cheesebite": "Cheese",
    "chloronite": "Chloro",
    "do_not_eat_shroom": "DNE",
    "fleshtrap": "Flesh",
    "magic_jellybean": "JBean",
    "noctilume": "Nocti",
    "snoozling": "Snooz",
    "soggybud": "Soggy",
    "chorus_fruit": "Chorus",
    "plantboy_advance": "P.Adv",
    "puffercloud": "Puffr",
    "shellfruit": "Shell",
    "startlevine": "Startl",
    "stoplight_petal": "Stopl",
    "thunderling": "Thundr",
    "turtlellini": "Turtle",
    "zombud": "Zombud",
    "all_in_aloe": "Aloe",
    "devourer": "Devour",
    "glasscorn": "Glassc",
    "godseed": "Godsd",
    "jerryflower": "Jerry",
    "phantomleaf": "Phantm",
    "timestalk": "Time",
}

_GOAL_BADGE_STYLES: dict[str, tuple[str, str, str]] = {
    "discover": ("DISCOVER", "#13361B", "#55FF55"),
    "sb-xp": ("SB-XP", "#112B3C", "#55FFFF"),
    "profit": ("PROFIT", "#3B2808", "#FFAA00"),
    "target": ("TARGET", "#2E1242", "#FF55FF"),
}

# Shared 1280x720 pixel-art geometry
_LEFT_WIN_X = 24
_LEFT_WIN_Y = 20
_LEFT_WIN_W = 636
_LEFT_WIN_H = 680

_RIGHT_WIN_X = 680
_RIGHT_WIN_Y = 20
_RIGHT_WIN_W = 576
_RIGHT_WIN_H = 680

_CELL_SIZE = 54
_CELL_GAP = 2
_CELL_STEP = _CELL_SIZE + _CELL_GAP  # 56px
_GRID_X0 = _LEFT_WIN_X + 54  # 78px
_GRID_Y0 = _LEFT_WIN_Y + 94  # 114px
_GRID_SPAN = 10 * _CELL_SIZE + 9 * _CELL_GAP  # 558px


def _clean_text(val: Any) -> str:
    return _XML_CTRL_RE.sub("", "" if val is None else str(val))


def _svg_text(val: Any) -> str:
    return _xml_escape(_clean_text(val))


def _truncate(text: Any, max_len: int) -> str:
    s = " ".join(_clean_text(text).split()).strip()
    if len(s) <= max_len:
        return s
    return s[: max(1, max_len - 1)].rstrip() + "…"


def _safe_int(val: Any, default: int = 0) -> int:
    if val is None or isinstance(val, bool):
        return default
    try:
        f = float(val)
    except (TypeError, ValueError):
        return default
    return int(f) if math.isfinite(f) else default


def _fmt_coins_short(val: Any) -> str:
    if val is None or isinstance(val, bool):
        return "N/A"
    try:
        num = float(val)
    except (TypeError, ValueError):
        return "N/A"
    if not math.isfinite(num):
        return "N/A"
    if num >= 1_000_000_000:
        return f"{num / 1_000_000_000:.2f}B"
    if num >= 1_000_000:
        return f"{num / 1_000_000:.2f}M"
    if num >= 1_000:
        return f"{num / 1_000:.1f}k"
    return f"{num:.0f}"


def _hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    cleaned = hex_color.strip().lstrip("#")
    if len(cleaned) != 6:
        return (14, 15, 23)
    return (int(cleaned[0:2], 16), int(cleaned[2:4], 16), int(cleaned[4:6], 16))


def _blend_hex(fg_hex: str, bg_hex: str, alpha: float) -> str:
    fr, fg, fb = _hex_to_rgb(fg_hex)
    br, bg, bb = _hex_to_rgb(bg_hex)
    r = max(0, min(255, round(fr * alpha + br * (1.0 - alpha))))
    g = max(0, min(255, round(fg * alpha + bg * (1.0 - alpha))))
    b = max(0, min(255, round(fb * alpha + bb * (1.0 - alpha))))
    return f"#{r:02x}{g:02x}{b:02x}"


def _short_plant_label(plant_id: str, size: int = 1) -> str:
    meta = _PLANT_CATALOG.get(plant_id) or {}
    full_name = str(meta.get("name") or plant_id)
    if size >= 2:
        return _truncate(full_name, 13)
    if plant_id in _SHORT_LABELS:
        return _SHORT_LABELS[plant_id]
    return _truncate(full_name, 6)


def _plant_accent_color(plant_id: str) -> str:
    if plant_id in _CROP_COLORS:
        return _CROP_COLORS[plant_id]
    meta = _PLANT_CATALOG.get(plant_id) or {}
    rarity = str(meta.get("rarity") or "common").lower()
    return _RARITY_COLORS.get(rarity, "#7080FF")


def _cell_rect(row: int, col: int, size: int = 1) -> tuple[int, int, int, int]:
    x = _GRID_X0 + col * _CELL_STEP
    y = _GRID_Y0 + row * _CELL_STEP
    span = size * _CELL_SIZE + max(0, size - 1) * _CELL_GAP
    return (x, y, span, span)


def _normalize_cell_set(raw: Any) -> set[tuple[int, int]]:
    out: set[tuple[int, int]] = set()
    if not isinstance(raw, (list, tuple, set)):
        return out
    for item in raw:
        if isinstance(item, (list, tuple)) and len(item) == 2:
            r = _safe_int(item[0], -1)
            c = _safe_int(item[1], -1)
            if 0 <= r < sb_greenhouse.GRID_SIZE and 0 <= c < sb_greenhouse.GRID_SIZE:
                out.add((r, c))
    return out


def _build_view_model(plan: dict[str, Any], *, title: str | None = None) -> dict[str, Any]:
    p = plan if isinstance(plan, dict) else {}
    header_title = _clean_text(title) if title is not None else "Greenhouse 10x10 Layout"
    header_title = _truncate(header_title or "Greenhouse 10x10 Layout", 26)

    eff_goal = str(p.get("effective_goal") or p.get("goal") or "discover").strip().lower()
    raw_goal = str(p.get("goal") or eff_goal).strip().lower()
    mode_str = str(p.get("mode") or "normal").strip().lower()
    badge_label, badge_bg, badge_fg = _GOAL_BADGE_STYLES.get(
        eff_goal, (eff_goal.upper() or "DISCOVER", "#13361B", "#55FF55")
    )
    if eff_goal != raw_goal and mode_str in ("ironman", "stranded", "island", "bingo"):
        badge_label = f"{badge_label} (IRONMAN)"

    garden_lv = max(0, _safe_int(p.get("garden_level"), 0))
    unlocked_cnt = max(0, _safe_int(p.get("unlocked_count"), 12))
    max_slots = max(1, _safe_int(p.get("max_slots"), sb_greenhouse.TOTAL_CELLS))
    expand_cnt = max(0, _safe_int(p.get("expand_count"), 0))
    unlocked_str = f"{unlocked_cnt}/{max_slots}"
    if expand_cnt > 0:
        unlocked_str += f" (+{expand_cnt} Exp)"

    unlocked_set = _normalize_cell_set(p.get("unlocked_cells"))
    if not unlocked_set and "unlocked_cells" not in p:
        unlocked_set = set(sb_greenhouse.DEFAULT_UNLOCKED_CELLS)
    expand_set = _normalize_cell_set(p.get("expand_cells"))

    ground_override: dict[tuple[int, int], str] = {}
    for gtile in p.get("ground_tiles") or ():
        if isinstance(gtile, dict):
            r = _safe_int(gtile.get("row"), -1)
            c = _safe_int(gtile.get("col"), -1)
            g = str(gtile.get("ground") or "")
            if 0 <= r < 10 and 0 <= c < 10 and g in _SOIL_META:
                ground_override[(r, c)] = g

    plant_ids: set[str] = set()
    inputs_cards: list[dict[str, Any]] = []
    for inp in p.get("inputs") or ():
        if not isinstance(inp, dict):
            continue
        cid = str(inp.get("crop_id") or "")
        r = _safe_int(inp.get("row"), -1)
        c = _safe_int(inp.get("col"), -1)
        if not (0 <= r < 10 and 0 <= c < 10):
            continue
        plant_ids.add(cid)
        meta = _PLANT_CATALOG.get(cid) or {}
        sz = max(1, min(3, _safe_int(meta.get("size"), 1)))
        soil = ground_override.get((r, c)) or str(meta.get("ground") or "farmland")
        soil_code, soil_bg, soil_fg, _ = _SOIL_META.get(soil, _SOIL_META["farmland"])
        accent = _plant_accent_color(cid)
        has_expand = any((r + dr, c + dc) in expand_set for dr in range(sz) for dc in range(sz))
        inputs_cards.append(
            {
                "crop_id": cid,
                "row": r,
                "col": c,
                "size": sz,
                "rect": _cell_rect(r, c, sz),
                "label": _short_plant_label(cid, sz),
                "soil": soil,
                "bg": _blend_hex(accent, "#161925", 0.22),
                "accent": accent,
                "soil_code": soil_code,
                "soil_bg": soil_bg,
                "soil_fg": soil_fg,
                "has_expand": has_expand,
            }
        )

    target_cards: list[dict[str, Any]] = []
    for tgt in p.get("targets") or ():
        if not isinstance(tgt, dict):
            continue
        tid = str(tgt.get("crop_id") or "")
        r = _safe_int(tgt.get("row"), -1)
        c = _safe_int(tgt.get("col"), -1)
        if not (0 <= r < 10 and 0 <= c < 10):
            continue
        plant_ids.add(tid)
        meta = _PLANT_CATALOG.get(tid) or {}
        sz = max(1, min(3, _safe_int(meta.get("size"), 1)))
        soil = ground_override.get((r, c)) or str(meta.get("ground") or "farmland")
        soil_code, soil_bg, soil_fg, _ = _SOIL_META.get(soil, _SOIL_META["farmland"])
        has_expand = any((r + dr, c + dc) in expand_set for dr in range(sz) for dc in range(sz))
        target_cards.append(
            {
                "crop_id": tid,
                "row": r,
                "col": c,
                "size": sz,
                "rect": _cell_rect(r, c, sz),
                "label": _short_plant_label(tid, sz),
                "soil": soil,
                "soil_code": soil_code,
                "soil_bg": soil_bg,
                "soil_fg": soil_fg,
                "has_expand": has_expand,
            }
        )

    target_rows: list[dict[str, Any]] = []
    raw_targets = p.get("target_summary") or []
    for row in raw_targets[:4]:
        if not isinstance(row, dict):
            continue
        tid = str(row.get("crop_id") or "")
        if tid:
            plant_ids.add(tid)
        name = _clean_text(row.get("name") or tid or "?")
        slots = max(1, _safe_int(row.get("slots"), 1))
        sz = max(1, _safe_int(row.get("size"), 1))
        rarity_key = str(row.get("rarity") or "common").strip().lower()
        rarity_color = _RARITY_COLORS.get(rarity_key, MC_WHITE)
        meta_parts = [f"{sz}x{sz}", rarity_key.capitalize()]
        if eff_goal == "profit" and row.get("demand_tier"):
            meta_parts.append(f"Demand: {_clean_text(row['demand_tier'])}")
        needs = row.get("needs_parents") or []
        if needs:
            p_names = ", ".join(
                (_PLANT_CATALOG.get(str(nid)) or {}).get("name", str(nid))
                for nid in needs[:1]
            )
            meta_parts.append(f"Parent: {p_names}")
        target_rows.append(
            {
                "crop_id": tid,
                "title": _truncate(f"{slots}x {name}", 24),
                "meta": _truncate(" | ".join(meta_parts), 34),
                "color": rarity_color,
            }
        )
    more_targets = max(0, len(raw_targets) - 4)

    shopping_rows: list[dict[str, Any]] = []
    raw_shop = p.get("shopping_list") or {}
    if isinstance(raw_shop, dict):
        items_shop = list(raw_shop.items())
        limit_shop = 7 if len(items_shop) <= 7 else 6
        for cid, cnt in items_shop[:limit_shop]:
            cid_s = str(cid)
            plant_ids.add(cid_s)
            cname = str((_PLANT_CATALOG.get(cid_s) or {}).get("name") or cid_s)
            shopping_rows.append(
                {
                    "crop_id": cid_s,
                    "label": _truncate(f"{_safe_int(cnt, 0)}x {cname}", 21),
                    "color": _plant_accent_color(cid_s),
                }
            )
        if len(items_shop) > 7:
            shopping_rows.append(
                {
                    "crop_id": "",
                    "label": f"... +{len(items_shop) - 6} more",
                    "color": MC_GRAY,
                }
            )
    if not shopping_rows:
        shopping_rows.append({"crop_id": "", "label": "(none required)", "color": MC_GRAY})

    soil_rows: list[dict[str, Any]] = []
    raw_soil = p.get("soil_checklist") or {}
    if isinstance(raw_soil, dict):
        items_soil = list(raw_soil.items())
        limit_soil = 6 if len(items_soil) <= 6 else 5
        for g_key, cnt in items_soil[:limit_soil]:
            gk = str(g_key)
            s_code, s_bg, s_fg, s_name = _SOIL_META.get(gk, ("?", "#334155", "#FFFFFF", gk))
            soil_rows.append(
                {
                    "soil": gk,
                    "label": _truncate(f"{_safe_int(cnt, 0)}x {s_name} ({s_code})", 21),
                    "bg": s_bg,
                    "fg": s_fg,
                }
            )
        if len(items_soil) > 6:
            soil_rows.append(
                {
                    "soil": "",
                    "label": f"... +{len(items_soil) - 5} more",
                    "bg": "#2B2D42",
                    "fg": MC_GRAY,
                }
            )
    if not soil_rows:
        soil_rows.append({"soil": "", "label": "(none)", "bg": "#2B2D42", "fg": MC_GRAY})

    status_lines: list[tuple[str, str]] = []
    if expand_cnt > 0:
        unit_str = _fmt_coins_short(p.get("ethereal_vine_unit_price"))
        tot_str = _fmt_coins_short(p.get("expand_cost_coins"))
        status_lines.append((
            f"+{expand_cnt} Expand | Ethereal Vine: {unit_str}/ea | Est: {tot_str}",
            MC_YELLOW,
        ))
    for w in p.get("warnings") or ():
        if len(status_lines) >= 2:
            break
        status_lines.append((f"! {_truncate(w, 58)}", MC_RED))
    for n in p.get("notes") or ():
        if len(status_lines) >= 2:
            break
        status_lines.append((f"- {_truncate(n, 58)}", MC_GRAY))
    if not status_lines:
        status_lines.append(("Ready to paste into Skyblocker", MC_GREEN))

    skyshards_url = _clean_text(p.get("skyshards_url") or "")
    paste_cmd = _clean_text(p.get("paste_command") or "/skyblocker garden greenhouse paste")
    url_display = (
        _truncate(skyshards_url.removeprefix("https://"), 48)
        if skyshards_url
        else "See chat/CLI output for SkyShards URL"
    )
    goal_disp = eff_goal.upper()
    mode_disp = mode_str.capitalize() if mode_str else "Normal"

    return {
        "title": header_title,
        "badge_label": badge_label,
        "badge_bg": badge_bg,
        "badge_fg": badge_fg,
        "garden_lv": garden_lv,
        "unlocked_str": unlocked_str,
        "tooltip_subtitle": _truncate(f"Goal: {goal_disp} | {mode_disp} | Garden Lv {garden_lv}", 46),
        "unlocked_set": unlocked_set,
        "expand_set": expand_set,
        "inputs": inputs_cards,
        "targets": target_cards,
        "target_rows": target_rows,
        "more_targets": more_targets,
        "shopping_rows": shopping_rows,
        "soil_rows": soil_rows,
        "status_lines": status_lines[:2],
        "paste_cmd": paste_cmd,
        "url_display": url_display,
        "rotate_cmd": "/skyblocker garden greenhouse rotate left|right",
        "plant_ids": plant_ids,
    }


def _svg_pixel_text(
    x: float,
    y: float,
    text: str,
    *,
    fill: str,
    size: int = 12,
    anchor: str = "start",
    weight: str = "700",
    font_family: str = "Consolas, Menlo, Monaco, monospace",
) -> str:
    esc = _svg_text(text)
    shadow = (
        f'<text x="{x + 1.5:.1f}" y="{y + 1.5:.1f}" text-anchor="{anchor}" '
        f'fill="#07050A" font-family="{font_family}" font-size="{size}" font-weight="{weight}">{esc}</text>'
    )
    fg = (
        f'<text x="{x:.1f}" y="{y:.1f}" text-anchor="{anchor}" '
        f'fill="{fill}" font-family="{font_family}" font-size="{size}" font-weight="{weight}">{esc}</text>'
    )
    return shadow + "\n" + fg


def _svg_recessed_slot(x: int, y: int, w: int, h: int, fill: str) -> list[str]:
    return [
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{fill}"/>',
        # Top & left dark bevel
        f'<rect x="{x}" y="{y}" width="{w}" height="2" fill="{SLOT_SHADOW}"/>',
        f'<rect x="{x}" y="{y}" width="2" height="{h}" fill="{SLOT_SHADOW}"/>',
        # Bottom & right light bevel
        f'<rect x="{x}" y="{y + h - 2}" width="{w}" height="2" fill="{SLOT_HIGHLIGHT}"/>',
        f'<rect x="{x + w - 2}" y="{y}" width="2" height="{h}" fill="{SLOT_HIGHLIGHT}"/>',
    ]


def render_greenhouse_svg(
    plan: dict[str, Any],
    *,
    title: str | None = None,
    mc_dir: Path | str | None = None,
    allow_sprite_network: bool = False,
) -> str:
    """Render 10x10 Greenhouse layout plan as an authentic Hypixel/Minecraft pixel-art SVG."""
    vm = _build_view_model(plan, title=title)
    assets = mc_sprites.load_greenhouse_assets(
        vm["plant_ids"], mc_dir=mc_dir, allow_network=allow_sprite_network
    )
    soil_b64: dict[str, str] = assets["soil_b64"]
    soil_block_b64: dict[str, str] = assets["soil_block_b64"]
    crop_b64: dict[str, str] = assets["crop_b64"]
    gh_icon_b64: str | None = assets["greenhouse_icon_b64"]

    font_px = "Consolas, Menlo, Monaco, monospace"
    parts: list[str] = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{CANVAS_WIDTH}" height="{CANVAS_HEIGHT}" '
        f'viewBox="0 0 {CANVAS_WIDTH} {CANVAS_HEIGHT}" shape-rendering="crispEdges">',
        "<defs>",
        '<linearGradient id="hypixelBorder" x1="0" y1="0" x2="0" y2="1">',
        f'<stop offset="0%" stop-color="{TOOLTIP_BORDER_TOP}"/>',
        f'<stop offset="100%" stop-color="{TOOLTIP_BORDER_BOT}"/>',
        "</linearGradient>",
        "</defs>",
        # Pixel backdrop
        f'<rect width="{CANVAS_WIDTH}" height="{CANVAS_HEIGHT}" fill="{BACKDROP_BG}"/>',
        f'<rect x="6" y="6" width="{CANVAS_WIDTH - 12}" height="{CANVAS_HEIGHT - 12}" fill="none" stroke="{BACKDROP_FRAME}" stroke-width="2"/>',
        # Left Window: Minecraft Dark-UI Inventory Frame (0px radius, stepped bevel)
        f'<rect x="{_LEFT_WIN_X}" y="{_LEFT_WIN_Y}" width="{_LEFT_WIN_W}" height="{_LEFT_WIN_H}" fill="{MC_WIN_BODY}"/>',
        f'<rect x="{_LEFT_WIN_X}" y="{_LEFT_WIN_Y}" width="{_LEFT_WIN_W}" height="3" fill="{MC_WIN_LIGHT}"/>',
        f'<rect x="{_LEFT_WIN_X}" y="{_LEFT_WIN_Y}" width="3" height="{_LEFT_WIN_H}" fill="{MC_WIN_LIGHT}"/>',
        f'<rect x="{_LEFT_WIN_X}" y="{_LEFT_WIN_Y + _LEFT_WIN_H - 3}" width="{_LEFT_WIN_W}" height="3" fill="{MC_WIN_DARK}"/>',
        f'<rect x="{_LEFT_WIN_X + _LEFT_WIN_W - 3}" y="{_LEFT_WIN_Y}" width="3" height="{_LEFT_WIN_H}" fill="{MC_WIN_DARK}"/>',
        f'<rect x="{_LEFT_WIN_X - 2}" y="{_LEFT_WIN_Y - 2}" width="{_LEFT_WIN_W + 4}" height="{_LEFT_WIN_H + 4}" fill="none" stroke="{MC_WIN_OUTER}" stroke-width="2"/>',
    ]

    # Header icon + title + right-aligned Goal pixel badge
    if gh_icon_b64:
        parts.append(
            f'<image x="{_LEFT_WIN_X + 16}" y="{_LEFT_WIN_Y + 13}" width="28" height="28" '
            f'href="data:image/png;base64,{gh_icon_b64}" image-rendering="pixelated"/>'
        )
    else:
        # Pixel-art mini greenhouse block fallback
        ix, iy = _LEFT_WIN_X + 16, _LEFT_WIN_Y + 14
        parts.extend(
            [
                f'<rect x="{ix}" y="{iy}" width="26" height="26" fill="#173822" stroke="#55FF55" stroke-width="2"/>',
                f'<rect x="{ix + 6}" y="{iy + 6}" width="14" height="14" fill="#55FF55"/>',
            ]
        )

    parts.append(_svg_pixel_text(_LEFT_WIN_X + 52, _LEFT_WIN_Y + 34, vm["title"], fill=MC_WHITE, size=18))

    badge_w = max(84, len(vm["badge_label"]) * 11 + 20)
    badge_x = _LEFT_WIN_X + _LEFT_WIN_W - badge_w - 16
    badge_y = _LEFT_WIN_Y + 13
    parts.extend(
        [
            f'<rect x="{badge_x}" y="{badge_y}" width="{badge_w}" height="28" fill="{vm["badge_bg"]}" stroke="{vm["badge_fg"]}" stroke-width="2"/>',
            _svg_pixel_text(badge_x + badge_w / 2, badge_y + 18.5, vm["badge_label"], fill=vm["badge_fg"], size=12, anchor="middle"),
        ]
    )

    # Sub-header strip: Garden Lv + slots | N ↑ | axis key
    sub_y = _LEFT_WIN_Y + 62
    parts.extend(
        [
            _svg_pixel_text(
                _LEFT_WIN_X + 16,
                sub_y,
                f"Garden Lv {vm['garden_lv']} | {vm['unlocked_str']}",
                fill=MC_YELLOW,
                size=12,
            ),
            _svg_pixel_text(_GRID_X0 + _GRID_SPAN / 2, sub_y, "N ↑", fill=MC_AQUA, size=12, anchor="middle"),
            _svg_pixel_text(
                _GRID_X0 + _GRID_SPAN,
                sub_y,
                "x:0->9  z:0->9",
                fill=MC_DARK_GRAY,
                size=11,
                anchor="end",
            ),
        ]
    )

    # Axis ticks 0..9
    for idx in range(sb_greenhouse.GRID_SIZE):
        cx = _GRID_X0 + idx * _CELL_STEP + _CELL_SIZE / 2
        cy = _GRID_Y0 + idx * _CELL_STEP + _CELL_SIZE / 2 + 4
        parts.append(_svg_pixel_text(cx, _GRID_Y0 - 11, str(idx), fill=MC_DARK_GRAY, size=11, anchor="middle"))
        parts.append(_svg_pixel_text(_GRID_X0 - 17, cy, str(idx), fill=MC_DARK_GRAY, size=11, anchor="middle"))

    def _svg_soil_bg(x: int, y: int, w: int, h: int, soil_key: str, dim_opacity: float, fallback_fill: str) -> None:
        b64 = soil_b64.get(soil_key)
        if b64:
            for r_off in range(0, h, _CELL_STEP):
                for c_off in range(0, w, _CELL_STEP):
                    tw = min(_CELL_SIZE - 4, w - c_off - 4)
                    th = min(_CELL_SIZE - 4, h - r_off - 4)
                    if tw > 0 and th > 0:
                        parts.append(
                            f'<image x="{x + c_off + 2}" y="{y + r_off + 2}" width="{tw}" height="{th}" '
                            f'href="data:image/png;base64,{b64}" image-rendering="pixelated" preserveAspectRatio="none"/>'
                        )
            if dim_opacity > 0:
                parts.append(
                    f'<rect x="{x + 2}" y="{y + 2}" width="{w - 4}" height="{h - 4}" '
                    f'fill="#090A10" fill-opacity="{dim_opacity:.2f}"/>'
                )
        elif fallback_fill:
            parts.append(f'<rect x="{x + 2}" y="{y + 2}" width="{w - 4}" height="{h - 4}" fill="{fallback_fill}"/>')

    # Base 100 recessed inventory slots
    for r in range(sb_greenhouse.GRID_SIZE):
        for c in range(sb_greenhouse.GRID_SIZE):
            x, y, w, h = _cell_rect(r, c, 1)
            if (r, c) in vm["expand_set"]:
                parts.extend(_svg_recessed_slot(x, y, w, h, EXPAND_BG))
                _svg_soil_bg(x, y, w, h, "farmland", 0.55, "")
                parts.append(f'<rect x="{x + 2}" y="{y + 2}" width="{w - 4}" height="{h - 4}" fill="#0D2B38" fill-opacity="0.58"/>')
                # Stepped cyan corner brackets + '+'
                parts.extend(
                    [
                        f'<rect x="{x + 3}" y="{y + 3}" width="8" height="2" fill="{EXPAND_ACCENT}"/>',
                        f'<rect x="{x + 3}" y="{y + 3}" width="2" height="8" fill="{EXPAND_ACCENT}"/>',
                        f'<rect x="{x + w - 11}" y="{y + 3}" width="8" height="2" fill="{EXPAND_ACCENT}"/>',
                        f'<rect x="{x + w - 5}" y="{y + 3}" width="2" height="8" fill="{EXPAND_ACCENT}"/>',
                        f'<rect x="{x + 3}" y="{y + h - 5}" width="8" height="2" fill="{EXPAND_ACCENT}"/>',
                        f'<rect x="{x + 3}" y="{y + h - 11}" width="2" height="8" fill="{EXPAND_ACCENT}"/>',
                        f'<rect x="{x + w - 11}" y="{y + h - 5}" width="8" height="2" fill="{EXPAND_ACCENT}"/>',
                        f'<rect x="{x + w - 5}" y="{y + h - 11}" width="2" height="8" fill="{EXPAND_ACCENT}"/>',
                        _svg_pixel_text(x + w / 2, y + h / 2 + 5, "+", fill=EXPAND_ACCENT, size=18, anchor="middle"),
                    ]
                )
            elif (r, c) in vm["unlocked_set"]:
                parts.extend(_svg_recessed_slot(x, y, w, h, EMPTY_BG))
                if "farmland" in soil_b64:
                    _svg_soil_bg(x, y, w, h, "farmland", 0.18, "")
                else:
                    parts.append(f'<rect x="{x + 8}" y="{y + 14}" width="{w - 16}" height="3" fill="{EMPTY_DETAIL}"/>')
                    parts.append(f'<rect x="{x + 8}" y="{y + 26}" width="{w - 16}" height="3" fill="{EMPTY_DETAIL}"/>')
                    parts.append(f'<rect x="{x + 8}" y="{y + 38}" width="{w - 16}" height="3" fill="{EMPTY_DETAIL}"/>')
            else:
                parts.extend(_svg_recessed_slot(x, y, w, h, LOCKED_BG))
                if "locked" in soil_b64:
                    _svg_soil_bg(x, y, w, h, "locked", 0.72, "")
                else:
                    parts.append(f'<rect x="{x + w // 2 - 2}" y="{y + h // 2 - 2}" width="4" height="4" fill="{LOCKED_DOT}"/>')

    def _svg_soil_tag(x: int, y: int, w: int, h: int, code: str, fg: str) -> None:
        pw = 13 if len(code) == 1 else 19
        px = x + w - pw - 4
        py = y + h - 15
        parts.append(f'<rect x="{px}" y="{py}" width="{pw}" height="11" fill="#090A10" stroke="#2D3248" stroke-width="1"/>')
        parts.append(
            f'<text x="{px + pw / 2:.1f}" y="{py + 8.5}" text-anchor="middle" fill="{fg}" '
            f'font-family="{font_px}" font-size="8.5" font-weight="700">{_svg_text(code)}</text>'
        )

    # Planted Input Crops
    for card in vm["inputs"]:
        x, y, w, h = card["rect"]
        parts.extend(_svg_recessed_slot(x, y, w, h, card["bg"]))
        _svg_soil_bg(x, y, w, h, card["soil"], 0.36, card["bg"])
        if card["has_expand"]:
            parts.append(f'<rect x="{x + 4}" y="{y + 4}" width="6" height="6" fill="{EXPAND_ACCENT}"/>')
        spr_b64 = crop_b64.get(card["crop_id"])
        if spr_b64:
            spr_sz = 36 if card["size"] == 1 else (64 if card["size"] == 2 else 88)
            sx = x + (w - spr_sz) // 2
            sy = y + (h - spr_sz) // 2 - (4 if card["size"] >= 2 else 2)
            parts.append(
                f'<image x="{sx}" y="{sy}" width="{spr_sz}" height="{spr_sz}" '
                f'href="data:image/png;base64,{spr_b64}" image-rendering="pixelated"/>'
            )
            if card["size"] >= 2:
                parts.append(_svg_pixel_text(x + w / 2, y + h - 18, card["label"], fill=MC_WHITE, size=11, anchor="middle"))
        else:
            parts.append(
                f'<rect x="{x + 4}" y="{y + 4}" width="{w - 8}" height="3" fill="{card["accent"]}"/>'
            )
            parts.append(
                _svg_pixel_text(
                    x + w / 2,
                    y + h / 2 + 3,
                    card["label"],
                    fill=MC_WHITE,
                    size=12 if card["size"] >= 2 else 10,
                    anchor="middle",
                )
            )
        _svg_soil_tag(x, y, w, h, card["soil_code"], card["soil_fg"])

    # Target Mutation Spawn Slots (Emerald border + Hypixel 3D Skull)
    for card in vm["targets"]:
        x, y, w, h = card["rect"]
        parts.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{MUT_BG}"/>')
        _svg_soil_bg(x, y, w, h, card["soil"], 0.48, MUT_BG)
        # 3px Minecraft Emerald pixel frame
        parts.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="none" stroke="{MUT_OUTER}" stroke-width="4"/>')
        parts.append(f'<rect x="{x + 1}" y="{y + 1}" width="{w - 2}" height="{h - 2}" fill="none" stroke="{MUT_EMERALD}" stroke-width="2"/>')
        if card["has_expand"]:
            parts.append(f'<rect x="{x + 5}" y="{y + 5}" width="6" height="6" fill="{EXPAND_ACCENT}"/>')
        # Top-right emerald pixel star pip
        parts.append(f'<rect x="{x + w - 9}" y="{y + 4}" width="5" height="5" fill="{MUT_EMERALD}"/>')
        spr_b64 = crop_b64.get(card["crop_id"])
        if spr_b64:
            spr_sz = 38 if card["size"] == 1 else (64 if card["size"] == 2 else 88)
            sx = x + (w - spr_sz) // 2
            sy = y + (h - spr_sz) // 2 - (5 if card["size"] >= 2 else 2)
            parts.append(
                f'<image x="{sx}" y="{sy}" width="{spr_sz}" height="{spr_sz}" '
                f'href="data:image/png;base64,{spr_b64}" image-rendering="pixelated"/>'
            )
            if card["size"] >= 2:
                parts.append(
                    _svg_pixel_text(x + w / 2, y + h - 18, card["label"], fill="#F0FFF4", size=12, anchor="middle")
                )
        else:
            parts.append(
                _svg_pixel_text(
                    x + w / 2,
                    y + h / 2 + 4,
                    card["label"],
                    fill="#F0FFF4",
                    size=13 if card["size"] >= 2 else 10,
                    anchor="middle",
                )
            )
        _svg_soil_tag(x, y, w, h, card["soil_code"], card["soil_fg"])

    # Right Panel: Authentic Hypixel SkyBlock Item Tooltip (stepped corners, 0px curve)
    tx, ty, tw, th = _RIGHT_WIN_X, _RIGHT_WIN_Y, _RIGHT_WIN_W, _RIGHT_WIN_H
    parts.extend(
        [
            f'<rect x="{tx}" y="{ty}" width="{tw}" height="{th}" fill="{TOOLTIP_OUTER}"/>',
            f'<rect x="{tx + 3}" y="{ty + 3}" width="{tw - 6}" height="{th - 6}" fill="{TOOLTIP_FILL}" stroke="url(#hypixelBorder)" stroke-width="3"/>',
        ]
    )

    rx = tx + 18
    rw = tw - 36

    # 1. Tooltip Header
    parts.append(_svg_pixel_text(rx, ty + 38, "GREENHOUSE LAYOUT", fill=MC_GOLD, size=20))
    parts.append(_svg_pixel_text(rx, ty + 59, vm["tooltip_subtitle"], fill=MC_GRAY, size=12))
    parts.append(f'<rect x="{rx}" y="{ty + 72}" width="{rw}" height="2" fill="{TOOLTIP_DIVIDER}"/>')

    # 2. TARGET MUTATIONS
    parts.append(_svg_pixel_text(rx, ty + 96, "TARGET MUTATIONS", fill=MC_GREEN, size=13))
    row_y = ty + 110
    if vm["target_rows"]:
        for trow in vm["target_rows"][:4]:
            t_b64 = crop_b64.get(trow["crop_id"])
            if t_b64:
                parts.append(
                    f'<image x="{rx}" y="{row_y}" width="24" height="24" '
                    f'href="data:image/png;base64,{t_b64}" image-rendering="pixelated"/>'
                )
            else:
                parts.append(
                    f'<rect x="{rx + 2}" y="{row_y + 2}" width="20" height="20" '
                    f'fill="{MUT_BG}" stroke="{trow["color"]}" stroke-width="2"/>'
                )
            parts.append(_svg_pixel_text(rx + 32, row_y + 16, trow["title"], fill=trow["color"], size=13))
            parts.append(_svg_pixel_text(rx + 246, row_y + 16, trow["meta"], fill=MC_GRAY, size=11))
            row_y += 29
        if vm["more_targets"] > 0:
            parts.append(
                _svg_pixel_text(
                    rx + 32,
                    row_y + 10,
                    f"... +{vm['more_targets']} more target mutation(s)",
                    fill=MC_GRAY,
                    size=11,
                )
            )
    else:
        parts.append(_svg_pixel_text(rx, row_y + 14, "(none placed - review expansion/warnings)", fill=MC_GRAY, size=12))

    parts.append(f'<rect x="{rx}" y="{ty + 236}" width="{rw}" height="2" fill="{TOOLTIP_DIVIDER}"/>')

    # 3. Two-column PLANTING LIST | SOIL BLOCKS
    col_w = (rw - 16) // 2
    col2_x = rx + col_w + 16
    parts.append(_svg_pixel_text(rx, ty + 260, "PLANTING LIST", fill=MC_YELLOW, size=13))
    parts.append(_svg_pixel_text(col2_x, ty + 260, "SOIL BLOCKS", fill=MC_GOLD, size=13))

    for idx, srow in enumerate(vm["shopping_rows"][:7]):
        sy = ty + 270 + idx * 23
        c_b64 = crop_b64.get(srow["crop_id"])
        if c_b64:
            parts.append(
                f'<image x="{rx}" y="{sy}" width="22" height="22" '
                f'href="data:image/png;base64,{c_b64}" image-rendering="pixelated"/>'
            )
        elif srow["crop_id"]:
            parts.append(
                f'<rect x="{rx + 2}" y="{sy + 2}" width="18" height="18" '
                f'fill="{_blend_hex(srow["color"], TOOLTIP_FILL, 0.25)}" stroke="{srow["color"]}" stroke-width="2"/>'
            )
        parts.append(_svg_pixel_text(rx + 28, sy + 15, srow["label"], fill=MC_WHITE if srow["crop_id"] else MC_GRAY, size=12))

    for idx, srow in enumerate(vm["soil_rows"][:6]):
        sy = ty + 272 + idx * 27
        sb_b64 = soil_block_b64.get(srow["soil"])
        if sb_b64:
            parts.append(
                f'<image x="{col2_x}" y="{sy + 1}" width="20" height="20" '
                f'href="data:image/png;base64,{sb_b64}" image-rendering="pixelated"/>'
            )
        elif srow["soil"]:
            parts.append(
                f'<rect x="{col2_x + 1}" y="{sy + 2}" width="18" height="18" '
                f'fill="{srow["bg"]}" stroke="{srow["fg"]}" stroke-width="2"/>'
            )
        parts.append(_svg_pixel_text(col2_x + 26, sy + 15, srow["label"], fill=MC_WHITE if srow["soil"] else MC_GRAY, size=12))

    parts.append(f'<rect x="{rx}" y="{ty + 440}" width="{rw}" height="2" fill="{TOOLTIP_DIVIDER}"/>')

    # 4. SLOT LEGEND
    parts.append(_svg_pixel_text(rx, ty + 462, "SLOT LEGEND", fill=MC_AQUA, size=12))
    legend_items = [
        ("Locked", LOCKED_BG, SLOT_SHADOW),
        ("Unlocked", EMPTY_BG, SLOT_HIGHLIGHT),
        ("+Expand", EXPAND_BG, EXPAND_ACCENT),
        ("Planted", "#3D2B1A", "#A88B68"),
        ("Emerald = Mutation Slot", MUT_BG, MUT_EMERALD),
    ]
    lx = rx
    for lbl, fill_c, stroke_c in legend_items:
        parts.append(
            f'<rect x="{lx}" y="{ty + 472}" width="13" height="13" fill="{fill_c}" stroke="{stroke_c}" stroke-width="2"/>'
        )
        parts.append(_svg_pixel_text(lx + 18, ty + 483, lbl, fill=MC_WHITE if stroke_c == MUT_EMERALD else MC_GRAY, size=10.5))
        lx += 28 + len(lbl) * 6.4

    parts.append(
        _svg_pixel_text(
            rx,
            ty + 503,
            "F=Farmland  S=Sand  SS=Soul Sand  M=Mycelium  N=Netherrack  E=End Stone",
            fill=MC_GRAY,
            size=10,
        )
    )

    parts.append(f'<rect x="{rx}" y="{ty + 514}" width="{rw}" height="2" fill="{TOOLTIP_DIVIDER}"/>')

    # 5. STATUS / EXPANSION
    parts.append(_svg_pixel_text(rx, ty + 534, "STATUS / EXPANSION", fill=MC_GOLD, size=12))
    for idx, (line, color) in enumerate(vm["status_lines"][:2]):
        parts.append(_svg_pixel_text(rx, ty + 553 + idx * 17, line, fill=color, size=11))

    # 6. Bottom Minecraft Chat Command Bar
    chat_y = ty + 584
    chat_h = 80
    parts.append(
        f'<rect x="{rx}" y="{chat_y}" width="{rw}" height="{chat_h}" fill="{CHAT_BOX_BG}" stroke="{CHAT_BOX_BORDER}" stroke-width="2"/>'
    )
    parts.append(_svg_pixel_text(rx + 12, chat_y + 23, vm["paste_cmd"], fill=MC_AQUA, size=12))
    parts.append(_svg_pixel_text(rx + 12, chat_y + 44, f"Copy URL: {vm['url_display']}", fill=MC_WHITE, size=11))
    parts.append(_svg_pixel_text(rx + 12, chat_y + 65, f"Rotate: {vm['rotate_cmd']}", fill=MC_YELLOW, size=11))

    parts.append("</svg>")
    return "\n".join(parts)


def _draw_pixel_bevel_rect(
    draw: Any,
    x: int,
    y: int,
    w: int,
    h: int,
    *,
    fill: str,
    light: str,
    dark: str,
    outer: str | None = None,
    bevel: int = 2,
) -> None:
    if outer:
        draw.rectangle([x - 2, y - 2, x + w + 1, y + h + 1], fill=outer)
    draw.rectangle([x, y, x + w - 1, y + h - 1], fill=fill)
    draw.rectangle([x, y, x + w - 1, y + bevel - 1], fill=light)
    draw.rectangle([x, y, x + bevel - 1, y + h - 1], fill=light)
    draw.rectangle([x, y + h - bevel, x + w - 1, y + h - 1], fill=dark)
    draw.rectangle([x + w - bevel, y, x + w - 1, y + h - 1], fill=dark)


def _draw_hypixel_tooltip_box(draw: Any, x: int, y: int, w: int, h: int) -> None:
    # Outer obsidian border (#09000E) with 2px stepped pixel corners
    draw.rectangle([x + 2, y, x + w - 3, y + h - 1], fill=TOOLTIP_OUTER)
    draw.rectangle([x, y + 2, x + w - 1, y + h - 3], fill=TOOLTIP_OUTER)
    # 3px vertical purple gradient (#5000FF -> #28007F)
    r0, g0, b0 = _hex_to_rgb(TOOLTIP_BORDER_TOP)
    r1, g1, b1 = _hex_to_rgb(TOOLTIP_BORDER_BOT)
    inner_h = max(1, h - 7)
    for dy in range(3, h - 3):
        t = (dy - 3) / inner_h
        col = (
            round(r0 + (r1 - r0) * t),
            round(g0 + (g1 - g0) * t),
            round(b0 + (b1 - b0) * t),
        )
        draw.line([(x + 3, y + dy), (x + w - 4, y + dy)], fill=col)
    # Inner fill (#100010)
    draw.rectangle([x + 6, y + 6, x + w - 7, y + h - 7], fill=TOOLTIP_FILL)


def _paste_soil_texture(
    canvas: Any,
    soil_tiles: dict[str, Any],
    soil_key: str,
    x: int,
    y: int,
    w: int,
    h: int,
    *,
    brightness: float,
    fallback_hex: str | None = None,
) -> None:
    from PIL import Image, ImageEnhance

    tile = soil_tiles.get(soil_key)
    if tile is None:
        if fallback_hex:
            overlay = Image.new("RGBA", (w - 4, h - 4), _hex_to_rgb(fallback_hex) + (255,))
            canvas.alpha_composite(overlay, (x + 2, y + 2))
        return

    dimmed = ImageEnhance.Brightness(tile).enhance(brightness) if brightness < 0.99 else tile
    for r_off in range(0, h, _CELL_STEP):
        for c_off in range(0, w, _CELL_STEP):
            tw = min(_CELL_SIZE - 4, w - c_off - 4)
            th = min(_CELL_SIZE - 4, h - r_off - 4)
            if tw <= 0 or th <= 0:
                continue
            patch = dimmed if (tw == dimmed.width and th == dimmed.height) else dimmed.crop((0, 0, tw, th))
            canvas.alpha_composite(patch, (x + c_off + 2, y + r_off + 2))


def _render_greenhouse_png(
    plan: dict[str, Any],
    out_path: Path,
    *,
    title: str | None = None,
    mc_dir: Path | str | None = None,
    allow_sprite_network: bool = False,
) -> Path:
    from PIL import Image, ImageDraw

    vm = _build_view_model(plan, title=title)
    assets = mc_sprites.load_greenhouse_assets(
        vm["plant_ids"], mc_dir=mc_dir, allow_network=allow_sprite_network
    )
    pfont: mc_sprites.MinecraftPixelFont = assets["pixel_font"]
    soil_tiles: dict[str, Any] = assets["soil_tiles"]
    soil_blocks: dict[str, Any] = assets["soil_blocks"]

    canvas = Image.new("RGBA", (CANVAS_WIDTH, CANVAS_HEIGHT), _hex_to_rgb(BACKDROP_BG) + (255,))
    draw = ImageDraw.Draw(canvas)

    # Backdrop subtle pixel frame
    draw.rectangle([6, 6, CANVAS_WIDTH - 7, CANVAS_HEIGHT - 7], outline=BACKDROP_FRAME, width=2)

    # Left Window: Minecraft Dark-UI Inventory Frame
    _draw_pixel_bevel_rect(
        draw,
        _LEFT_WIN_X,
        _LEFT_WIN_Y,
        _LEFT_WIN_W,
        _LEFT_WIN_H,
        fill=MC_WIN_BODY,
        light=MC_WIN_LIGHT,
        dark=MC_WIN_DARK,
        outer=MC_WIN_OUTER,
        bevel=3,
    )

    # Header Icon + Title + Goal Badge
    gh_icon = assets.get("greenhouse_icon")
    if gh_icon is not None:
        shadowed = mc_sprites.add_pixel_drop_shadow(gh_icon, offset=2)
        canvas.alpha_composite(shadowed, (_LEFT_WIN_X + 16, _LEFT_WIN_Y + 13))
    else:
        ix, iy = _LEFT_WIN_X + 16, _LEFT_WIN_Y + 14
        draw.rectangle([ix, iy, ix + 25, iy + 25], fill="#173822", outline="#55FF55", width=2)
        draw.rectangle([ix + 6, iy + 6, ix + 19, iy + 19], fill="#55FF55")

    pfont.draw(canvas, (_LEFT_WIN_X + 52, _LEFT_WIN_Y + 19), vm["title"], MC_WHITE, scale=2, shadow=True)

    bw_txt, bh_txt = pfont.measure(vm["badge_label"], scale=2)
    use_badge_scale = 2 if bw_txt <= 170 else 1
    if use_badge_scale == 1:
        bw_txt, bh_txt = pfont.measure(vm["badge_label"], scale=1)
    badge_w = max(108, bw_txt + 22)
    badge_x = _LEFT_WIN_X + _LEFT_WIN_W - badge_w - 16
    badge_y = _LEFT_WIN_Y + 13
    draw.rectangle([badge_x, badge_y, badge_x + badge_w - 1, badge_y + 27], fill=vm["badge_bg"], outline=vm["badge_fg"], width=2)
    pfont.draw(
        canvas,
        (badge_x + (badge_w - bw_txt) // 2, badge_y + max(3, (28 - bh_txt) // 2)),
        vm["badge_label"],
        vm["badge_fg"],
        scale=use_badge_scale,
        shadow=True,
    )

    # Sub-header strip
    sub_y = _LEFT_WIN_Y + 52
    pfont.draw(canvas, (_LEFT_WIN_X + 16, sub_y), f"Garden Lv {vm['garden_lv']} | {vm['unlocked_str']}", MC_YELLOW, scale=1, shadow=True)
    nw, _ = pfont.measure("N ^", scale=1)
    pfont.draw(canvas, (_GRID_X0 + (_GRID_SPAN - nw) // 2, sub_y), "N ^", MC_AQUA, scale=1, shadow=True)
    ax_txt = "x:0->9  z:0->9"
    axw, _ = pfont.measure(ax_txt, scale=1)
    pfont.draw(canvas, (_GRID_X0 + _GRID_SPAN - axw, sub_y), ax_txt, MC_DARK_GRAY, scale=1, shadow=True)

    # Axis ticks 0..9
    for idx in range(sb_greenhouse.GRID_SIZE):
        tw, th = pfont.measure(str(idx), scale=1)
        cx = _GRID_X0 + idx * _CELL_STEP + (_CELL_SIZE - tw) // 2
        cy = _GRID_Y0 + idx * _CELL_STEP + (_CELL_SIZE - th) // 2
        pfont.draw(canvas, (cx, _GRID_Y0 - 16), str(idx), MC_DARK_GRAY, scale=1, shadow=True)
        pfont.draw(canvas, (_GRID_X0 - 18 - tw // 2, cy), str(idx), MC_DARK_GRAY, scale=1, shadow=True)

    # Base 100 cells
    for r in range(sb_greenhouse.GRID_SIZE):
        for c in range(sb_greenhouse.GRID_SIZE):
            x, y, w, h = _cell_rect(r, c, 1)
            if (r, c) in vm["expand_set"]:
                _draw_pixel_bevel_rect(draw, x, y, w, h, fill=EXPAND_BG, light=SLOT_SHADOW, dark=SLOT_HIGHLIGHT, bevel=2)
                _paste_soil_texture(canvas, soil_tiles, "farmland", x, y, w, h, brightness=0.45)
                tint = Image.new("RGBA", (w - 4, h - 4), _hex_to_rgb("#0D2B38") + (140,))
                canvas.alpha_composite(tint, (x + 2, y + 2))
                # Corner brackets
                draw.rectangle([x + 3, y + 3, x + 10, y + 4], fill=EXPAND_ACCENT)
                draw.rectangle([x + 3, y + 3, x + 4, y + 10], fill=EXPAND_ACCENT)
                draw.rectangle([x + w - 11, y + 3, x + w - 4, y + 4], fill=EXPAND_ACCENT)
                draw.rectangle([x + w - 5, y + 3, x + w - 4, y + 10], fill=EXPAND_ACCENT)
                draw.rectangle([x + 3, y + h - 5, x + 10, y + h - 4], fill=EXPAND_ACCENT)
                draw.rectangle([x + 3, y + h - 11, x + 4, y + h - 4], fill=EXPAND_ACCENT)
                draw.rectangle([x + w - 11, y + h - 5, x + w - 4, y + h - 4], fill=EXPAND_ACCENT)
                draw.rectangle([x + w - 5, y + h - 11, x + w - 4, y + h - 4], fill=EXPAND_ACCENT)
                pw, ph = pfont.measure("+", scale=2)
                pfont.draw(canvas, (x + (w - pw) // 2, y + (h - ph) // 2), "+", EXPAND_ACCENT, scale=2, shadow=True)
            elif (r, c) in vm["unlocked_set"]:
                _draw_pixel_bevel_rect(draw, x, y, w, h, fill=EMPTY_BG, light=SLOT_SHADOW, dark=SLOT_HIGHLIGHT, bevel=2)
                if "farmland" in soil_tiles:
                    _paste_soil_texture(canvas, soil_tiles, "farmland", x, y, w, h, brightness=0.82)
                else:
                    draw.rectangle([x + 8, y + 14, x + w - 9, y + 16], fill=EMPTY_DETAIL)
                    draw.rectangle([x + 8, y + 26, x + w - 9, y + 28], fill=EMPTY_DETAIL)
                    draw.rectangle([x + 8, y + 38, x + w - 9, y + 40], fill=EMPTY_DETAIL)
            else:
                _draw_pixel_bevel_rect(draw, x, y, w, h, fill=LOCKED_BG, light=SLOT_SHADOW, dark=SLOT_HIGHLIGHT, bevel=2)
                if "locked" in soil_tiles:
                    _paste_soil_texture(canvas, soil_tiles, "locked", x, y, w, h, brightness=0.28)
                    cool_scrim = Image.new("RGBA", (w - 4, h - 4), (12, 14, 24, 120))
                    canvas.alpha_composite(cool_scrim, (x + 2, y + 2))
                else:
                    draw.rectangle([x + w // 2 - 2, y + h // 2 - 2, x + w // 2 + 1, y + h // 2 + 1], fill=LOCKED_DOT)

    def _draw_soil_tag(x: int, y: int, w: int, h: int, code: str, fg: str) -> None:
        pw = 13 if len(code) == 1 else 19
        px = x + w - pw - 4
        py = y + h - 15
        draw.rectangle([px, py, px + pw - 1, py + 10], fill="#090A10", outline="#2D3248", width=1)
        cw, _ = pfont.measure(code, scale=1)
        pfont.draw(canvas, (px + max(1, (pw - cw) // 2), py + 2), code, fg, scale=1, shadow=False)

    # Planted Input Crops
    for card in vm["inputs"]:
        x, y, w, h = card["rect"]
        _draw_pixel_bevel_rect(draw, x, y, w, h, fill=card["bg"], light=SLOT_SHADOW, dark=SLOT_HIGHLIGHT, bevel=2)
        _paste_soil_texture(canvas, soil_tiles, card["soil"], x, y, w, h, brightness=0.62, fallback_hex=card["bg"])
        if card["has_expand"]:
            draw.rectangle([x + 4, y + 4, x + 9, y + 9], fill=EXPAND_ACCENT)

        spr_sz = 36 if card["size"] == 1 else (64 if card["size"] == 2 else 88)
        spr = mc_sprites.get_sized_crop_sprite(assets, card["crop_id"], spr_sz)
        if spr is not None:
            shadowed = mc_sprites.add_pixel_drop_shadow(spr, offset=2)
            sx = x + (w - shadowed.width) // 2 + 1
            sy = y + (h - shadowed.height) // 2 - (4 if card["size"] >= 2 else 1)
            canvas.alpha_composite(shadowed, (sx, sy))
            if card["size"] >= 2:
                lw, _ = pfont.measure(card["label"], scale=1)
                pfont.draw(canvas, (x + (w - lw) // 2, y + h - 24), card["label"], MC_WHITE, scale=1, shadow=True)
        else:
            draw.rectangle([x + 4, y + 4, x + w - 5, y + 6], fill=card["accent"])
            lw, lh = pfont.measure(card["label"], scale=1)
            pfont.draw(canvas, (x + (w - lw) // 2, y + (h - lh) // 2), card["label"], MC_WHITE, scale=1, shadow=True)
        _draw_soil_tag(x, y, w, h, card["soil_code"], card["soil_fg"])

    # Target Mutation Spawn Slots
    for card in vm["targets"]:
        x, y, w, h = card["rect"]
        draw.rectangle([x, y, x + w - 1, y + h - 1], fill=MUT_BG)
        _paste_soil_texture(canvas, soil_tiles, card["soil"], x, y, w, h, brightness=0.50, fallback_hex=MUT_BG)
        # 3px Minecraft Emerald highlight
        draw.rectangle([x, y, x + w - 1, y + h - 1], outline=MUT_OUTER, width=3)
        draw.rectangle([x + 1, y + 1, x + w - 2, y + h - 2], outline=MUT_EMERALD, width=2)
        if card["has_expand"]:
            draw.rectangle([x + 5, y + 5, x + 10, y + 10], fill=EXPAND_ACCENT)
        draw.rectangle([x + w - 9, y + 4, x + w - 5, y + 8], fill=MUT_EMERALD)

        spr_sz = 38 if card["size"] == 1 else (64 if card["size"] == 2 else 88)
        spr = mc_sprites.get_sized_crop_sprite(assets, card["crop_id"], spr_sz)
        if spr is not None:
            shadowed = mc_sprites.add_pixel_drop_shadow(spr, offset=2)
            sx = x + (w - shadowed.width) // 2 + 1
            sy = y + (h - shadowed.height) // 2 - (4 if card["size"] >= 2 else 1)
            canvas.alpha_composite(shadowed, (sx, sy))
            if card["size"] >= 2:
                lw, _ = pfont.measure(card["label"], scale=1)
                pfont.draw(canvas, (x + (w - lw) // 2, y + h - 24), card["label"], "#F0FFF4", scale=1, shadow=True)
        else:
            lw, lh = pfont.measure(card["label"], scale=1)
            pfont.draw(canvas, (x + (w - lw) // 2, y + (h - lh) // 2), card["label"], "#F0FFF4", scale=1, shadow=True)
        _draw_soil_tag(x, y, w, h, card["soil_code"], card["soil_fg"])

    # Right Panel: Authentic Hypixel Item Tooltip
    tx, ty, tw, th = _RIGHT_WIN_X, _RIGHT_WIN_Y, _RIGHT_WIN_W, _RIGHT_WIN_H
    _draw_hypixel_tooltip_box(draw, tx, ty, tw, th)
    rx = tx + 18
    rw = tw - 36

    # 1. Tooltip Header
    pfont.draw(canvas, (rx, ty + 16), "GREENHOUSE LAYOUT", MC_GOLD, scale=3, shadow=True)
    pfont.draw(canvas, (rx, ty + 46), vm["tooltip_subtitle"], MC_GRAY, scale=2 if pfont.measure(vm["tooltip_subtitle"], scale=2)[0] <= rw else 1, shadow=True)
    draw.rectangle([rx, ty + 70, rx + rw - 1, ty + 71], fill=TOOLTIP_DIVIDER)

    # 2. TARGET MUTATIONS
    pfont.draw(canvas, (rx, ty + 80), "TARGET MUTATIONS", MC_GREEN, scale=2, shadow=True)
    row_y = ty + 104
    if vm["target_rows"]:
        for trow in vm["target_rows"][:4]:
            spr = mc_sprites.get_sized_crop_sprite(assets, trow["crop_id"], 24)
            if spr is not None:
                canvas.alpha_composite(mc_sprites.add_pixel_drop_shadow(spr, offset=1), (rx, row_y))
            else:
                draw.rectangle([rx + 2, row_y + 2, rx + 21, row_y + 21], fill=MUT_BG, outline=trow["color"], width=2)
            t_scale = 2 if pfont.measure(trow["title"], scale=2)[0] <= 240 else 1
            pfont.draw(canvas, (rx + 32, row_y + (4 if t_scale == 2 else 8)), trow["title"], trow["color"], scale=t_scale, shadow=True)
            m_scale = 2 if pfont.measure(trow["meta"], scale=2)[0] <= (rw - 282) else 1
            pfont.draw(canvas, (rx + 282, row_y + (4 if m_scale == 2 else 8)), trow["meta"], MC_GRAY, scale=m_scale, shadow=True)
            row_y += 29
        if vm["more_targets"] > 0:
            pfont.draw(canvas, (rx + 32, row_y + 3), f"... +{vm['more_targets']} more target mutation(s)", MC_GRAY, scale=1, shadow=True)
    else:
        pfont.draw(canvas, (rx, row_y + 6), "(none placed - review expansion/warnings)", MC_GRAY, scale=2, shadow=True)

    draw.rectangle([rx, ty + 236, rx + rw - 1, ty + 237], fill=TOOLTIP_DIVIDER)

    # 3. Two-column PLANTING LIST | SOIL BLOCKS
    col_w = (rw - 16) // 2
    col2_x = rx + col_w + 16
    pfont.draw(canvas, (rx, ty + 245), "PLANTING LIST", MC_YELLOW, scale=2, shadow=True)
    pfont.draw(canvas, (col2_x, ty + 245), "SOIL BLOCKS", MC_GOLD, scale=2, shadow=True)

    for idx, srow in enumerate(vm["shopping_rows"][:7]):
        sy = ty + 268 + idx * 23
        spr = mc_sprites.get_sized_crop_sprite(assets, srow["crop_id"], 22) if srow["crop_id"] else None
        if spr is not None:
            canvas.alpha_composite(mc_sprites.add_pixel_drop_shadow(spr, offset=1), (rx, sy))
        elif srow["crop_id"]:
            draw.rectangle(
                [rx + 2, sy + 2, rx + 19, sy + 19],
                fill=_blend_hex(srow["color"], TOOLTIP_FILL, 0.25),
                outline=srow["color"],
                width=2,
            )
        r_scale = 2 if pfont.measure(srow["label"], scale=2)[0] <= (col_w - 30) else 1
        pfont.draw(canvas, (rx + 28, sy + (3 if r_scale == 2 else 7)), srow["label"], MC_WHITE if srow["crop_id"] else MC_GRAY, scale=r_scale, shadow=True)

    for idx, srow in enumerate(vm["soil_rows"][:6]):
        sy = ty + 269 + idx * 27
        blk = soil_blocks.get(srow["soil"])
        if blk is not None:
            canvas.alpha_composite(mc_sprites.add_pixel_drop_shadow(blk, offset=1), (col2_x, sy + 1))
        elif srow["soil"]:
            draw.rectangle([col2_x + 1, sy + 2, col2_x + 18, sy + 19], fill=srow["bg"], outline=srow["fg"], width=2)
        s_scale = 2 if pfont.measure(srow["label"], scale=2)[0] <= (col_w - 28) else 1
        pfont.draw(canvas, (col2_x + 26, sy + (3 if s_scale == 2 else 7)), srow["label"], MC_WHITE if srow["soil"] else MC_GRAY, scale=s_scale, shadow=True)

    draw.rectangle([rx, ty + 440, rx + rw - 1, ty + 441], fill=TOOLTIP_DIVIDER)

    # 4. SLOT LEGEND
    pfont.draw(canvas, (rx, ty + 448), "SLOT LEGEND", MC_AQUA, scale=2, shadow=True)
    legend_items = [
        ("Locked", LOCKED_BG, SLOT_SHADOW),
        ("Unlocked", EMPTY_BG, SLOT_HIGHLIGHT),
        ("+Expand", EXPAND_BG, EXPAND_ACCENT),
        ("Planted", "#3D2B1A", "#A88B68"),
        ("Emerald = Mutation Slot", MUT_BG, MUT_EMERALD),
    ]
    lx = rx
    for lbl, fill_c, stroke_c in legend_items:
        draw.rectangle([lx, ty + 471, lx + 12, ty + 483], fill=fill_c, outline=stroke_c, width=2)
        pfont.draw(canvas, (lx + 17, ty + 473), lbl, MC_WHITE if stroke_c == MUT_EMERALD else MC_GRAY, scale=1, shadow=True)
        lw, _ = pfont.measure(lbl, scale=1)
        lx += 27 + lw

    pfont.draw(
        canvas,
        (rx, ty + 494),
        "F=Farmland  S=Sand  SS=Soul Sand  M=Mycelium  N=Netherrack  E=End Stone",
        MC_GRAY,
        scale=1,
        shadow=True,
    )
    draw.rectangle([rx, ty + 514, rx + rw - 1, ty + 515], fill=TOOLTIP_DIVIDER)

    # 5. STATUS / EXPANSION
    pfont.draw(canvas, (rx, ty + 522), "STATUS / EXPANSION", MC_GOLD, scale=2, shadow=True)
    for idx, (line, color) in enumerate(vm["status_lines"][:2]):
        st_scale = 2 if (idx == 0 and pfont.measure(line, scale=2)[0] <= rw) else 1
        pfont.draw(canvas, (rx, ty + 544 + idx * 18), line, color, scale=st_scale, shadow=True)

    # 6. Bottom Minecraft Chat Command Bar
    chat_y = ty + 584
    chat_h = 80
    draw.rectangle([rx, chat_y, rx + rw - 1, chat_y + chat_h - 1], fill=CHAT_BOX_BG, outline=CHAT_BOX_BORDER, width=2)
    paste_scale = 2 if pfont.measure(vm["paste_cmd"], scale=2)[0] <= (rw - 24) else 1
    pfont.draw(canvas, (rx + 12, chat_y + (9 if paste_scale == 2 else 13)), vm["paste_cmd"], MC_AQUA, scale=paste_scale, shadow=True)
    pfont.draw(canvas, (rx + 12, chat_y + 35), f"Copy URL: {vm['url_display']}", MC_WHITE, scale=1, shadow=True)
    pfont.draw(canvas, (rx + 12, chat_y + 56), f"Rotate: {vm['rotate_cmd']}", MC_YELLOW, scale=1, shadow=True)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.convert("RGB").save(out_path, format="PNG")
    return out_path


def render_greenhouse_image(
    plan: dict[str, Any],
    out_path: Path | str,
    *,
    title: str | None = None,
    mc_dir: Path | str | None = None,
    allow_sprite_network: bool = False,
) -> Path:
    """Render 10x10 Greenhouse plan to SVG or PNG (auto-falls back to .svg if Pillow is absent)."""
    target = Path(out_path)
    if target.suffix.lower() not in (".png", ".svg"):
        target = target.with_suffix(".png")
    target.parent.mkdir(parents=True, exist_ok=True)

    if target.suffix.lower() == ".svg":
        target.write_text(
            render_greenhouse_svg(
                plan,
                title=title,
                mc_dir=mc_dir,
                allow_sprite_network=allow_sprite_network,
            ),
            encoding="utf-8",
        )
        return target

    try:
        from PIL import Image, ImageDraw  # noqa: F401
    except ImportError:
        svg_target = target.with_suffix(".svg")
        svg_target.write_text(
            render_greenhouse_svg(
                plan,
                title=title,
                mc_dir=mc_dir,
                allow_sprite_network=allow_sprite_network,
            ),
            encoding="utf-8",
        )
        return svg_target

    return _render_greenhouse_png(
        plan,
        target,
        title=title,
        mc_dir=mc_dir,
        allow_sprite_network=allow_sprite_network,
    )
