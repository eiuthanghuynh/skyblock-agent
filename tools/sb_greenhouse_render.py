#!/usr/bin/env python3
"""Visual 10x10 Greenhouse Layout renderer (zero-dep stdlib SVG + optional Pillow PNG)."""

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

import sb_greenhouse  # noqa: E402

CANVAS_WIDTH = 1280
CANVAS_HEIGHT = 720

_XML_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

# Dark slate theme matching sb_garden_render.py aesthetic
BG_COLOR = "#0f141e"
PANEL_BG = "#151c2a"
PANEL_BORDER = "#273248"
CARD_BG = "#1a2234"
CARD_BORDER = "#2a3752"

TEXT_PRIMARY = "#f8fafc"
TEXT_SECONDARY = "#cbd5e1"
TEXT_MUTED = "#64748b"

LOCKED_BG = "#161b26"
LOCKED_BORDER = "#242c3d"
LOCKED_DOT = "#2d374d"

EMPTY_BG = "#2a231c"
EMPTY_BORDER = "#4a3f34"

EXPAND_BG = "#132a3a"
EXPAND_BORDER = "#38bdf8"

TARGET_BG = "#133425"
TARGET_BORDER = "#22c55e"
TARGET_BADGE_BG = "#165338"
TARGET_BADGE_FG = "#86efac"

PASTE_BG = "#112233"
PASTE_BORDER = "#38bdf8"

_PLANT_CATALOG: dict[str, dict[str, Any]] = {
    **sb_greenhouse.CROP_CATALOG,
    **sb_greenhouse.MUTATION_CATALOG,
}

_SOIL_META: dict[str, tuple[str, str, str, str]] = {
    "farmland": ("F", "#4d3820", "#f3c78a", "Farmland"),
    "sand": ("S", "#594a22", "#fde68a", "Sand"),
    "soul_sand": ("SS", "#42273c", "#e9d5ff", "Soul Sand"),
    "mycelium": ("M", "#3b2f59", "#ddd6fe", "Mycelium"),
    "netherrack": ("N", "#5c1f24", "#fecaca", "Netherrack"),
    "end_stone": ("E", "#4b5227", "#fef08a", "End Stone"),
}

_CROP_COLORS: dict[str, str] = {
    "wheat": "#e6b84c",
    "potato": "#c9a46b",
    "carrot": "#e67e22",
    "pumpkin": "#d96b27",
    "melon": "#6ab04c",
    "cocoa_beans": "#9e6b47",
    "sugar_cane": "#38d9a9",
    "cactus": "#27ae60",
    "nether_wart": "#d64545",
    "red_mushroom": "#e17055",
    "brown_mushroom": "#b07d56",
    "moonflower": "#74b9ff",
    "sunflower": "#f1c40f",
    "wild_rose": "#fd79a8",
    "fire": "#f97316",
    "dead_plant": "#94a3b8",
    "fermento": "#a855f7",
}

_RARITY_INPUT_COLORS: dict[str, str] = {
    "common": "#60a5fa",
    "uncommon": "#34d399",
    "rare": "#818cf8",
    "epic": "#c084fc",
    "legendary": "#fbbf24",
    "special": "#f472b6",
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
    "discover": ("DISCOVER", "#1e3a5f", "#7dd3fc"),
    "sb-xp": ("SB-XP", "#312e81", "#c4b5fd"),
    "profit": ("PROFIT", "#14532d", "#86efac"),
    "target": ("TARGET", "#4c1d95", "#e9d5ff"),
}

# Shared 1280x720 geometry
_MARGIN_X = 24
_HEADER_Y = 16
_HEADER_H = 56
_PANEL_Y = 84
_PANEL_H = 616
_LEFT_PANEL_X = _MARGIN_X
_LEFT_PANEL_W = 620
_RIGHT_PANEL_X = _LEFT_PANEL_X + _LEFT_PANEL_W + 16
_RIGHT_PANEL_W = CANVAS_WIDTH - _MARGIN_X - _RIGHT_PANEL_X

_CELL_SIZE = 52
_CELL_GAP = 4
_CELL_STEP = _CELL_SIZE + _CELL_GAP
_GRID_X0 = _LEFT_PANEL_X + 42
_GRID_Y0 = _PANEL_Y + 54
_GRID_SPAN = 10 * _CELL_SIZE + 9 * _CELL_GAP  # 556px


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
        return (15, 20, 30)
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
    return _RARITY_INPUT_COLORS.get(rarity, "#60a5fa")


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
    header_title = _clean_text(title) if title is not None else "Greenhouse 10×10 Layout"
    header_title = _truncate(header_title or "Greenhouse 10×10 Layout", 26)

    eff_goal = str(p.get("effective_goal") or p.get("goal") or "discover").strip().lower()
    raw_goal = str(p.get("goal") or eff_goal).strip().lower()
    badge_label, badge_bg, badge_fg = _GOAL_BADGE_STYLES.get(
        eff_goal, (eff_goal.upper() or "DISCOVER", "#1e3a5f", "#7dd3fc")
    )
    if eff_goal != raw_goal and str(p.get("mode") or "").lower() in ("ironman", "stranded", "island", "bingo"):
        badge_label = f"{badge_label} (IRONMAN)"

    garden_lv = max(0, _safe_int(p.get("garden_level"), 0))
    unlocked_cnt = max(0, _safe_int(p.get("unlocked_count"), 12))
    max_slots = max(1, _safe_int(p.get("max_slots"), sb_greenhouse.TOTAL_CELLS))
    expand_cnt = max(0, _safe_int(p.get("expand_count"), 0))
    unlocked_str = f"Unlocked: {unlocked_cnt}/{max_slots}"
    if expand_cnt > 0:
        unlocked_str += f"  (+{expand_cnt} Expand)"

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

    inputs_cards: list[dict[str, Any]] = []
    for inp in p.get("inputs") or ():
        if not isinstance(inp, dict):
            continue
        cid = str(inp.get("crop_id") or "")
        r = _safe_int(inp.get("row"), -1)
        c = _safe_int(inp.get("col"), -1)
        if not (0 <= r < 10 and 0 <= c < 10):
            continue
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
                "bg": _blend_hex(accent, "#161d2b", 0.24),
                "border": accent,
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
                "soil_code": soil_code,
                "soil_bg": soil_bg,
                "soil_fg": soil_fg,
                "has_expand": has_expand,
            }
        )

    target_lines: list[str] = []
    raw_targets = p.get("target_summary") or []
    for row in raw_targets[:4]:
        if not isinstance(row, dict):
            continue
        name = _clean_text(row.get("name") or row.get("crop_id") or "?")
        slots = max(1, _safe_int(row.get("slots"), 1))
        sz = max(1, _safe_int(row.get("size"), 1))
        rarity = _clean_text(row.get("rarity") or "").capitalize()
        parts = [f"{slots}× {name}", f"{sz}×{sz}"]
        if rarity:
            parts.append(rarity)
        if eff_goal == "profit" and row.get("demand_tier"):
            parts.append(f"Demand: {_clean_text(row['demand_tier'])}")
        needs = row.get("needs_parents") or []
        if needs:
            p_names = ", ".join(
                (_PLANT_CATALOG.get(str(nid)) or {}).get("name", str(nid))
                for nid in needs[:2]
            )
            parts.append(f"Parent: {p_names}")
        target_lines.append(_truncate(" · ".join(parts), 72))
    if len(raw_targets) > 4:
        target_lines.append(f"... +{len(raw_targets) - 4} more target mutation(s)")
    if not target_lines:
        target_lines.append("(none placed — review warnings/expansion below)")

    shopping_lines: list[str] = []
    raw_shop = p.get("shopping_list") or {}
    if isinstance(raw_shop, dict):
        items_shop = list(raw_shop.items())
        limit_shop = 6 if len(items_shop) <= 6 else 5
        for cid, cnt in items_shop[:limit_shop]:
            cname = str((_PLANT_CATALOG.get(str(cid)) or {}).get("name") or cid)
            shopping_lines.append(_truncate(f"{_safe_int(cnt, 0)}× {cname}", 32))
        if len(items_shop) > 6:
            shopping_lines.append(f"... +{len(items_shop) - 5} more crop(s)")
    if not shopping_lines:
        shopping_lines.append("(no input crops required)")

    soil_lines: list[str] = []
    raw_soil = p.get("soil_checklist") or {}
    if isinstance(raw_soil, dict):
        items_soil = list(raw_soil.items())
        limit_soil = 6 if len(items_soil) <= 6 else 5
        for g_key, cnt in items_soil[:limit_soil]:
            s_code, _, _, s_name = _SOIL_META.get(str(g_key), ("?", "#334155", "#f8fafc", str(g_key)))
            soil_lines.append(_truncate(f"{_safe_int(cnt, 0)}× {s_name} ({s_code})", 32))
        if len(items_soil) > 6:
            soil_lines.append(f"... +{len(items_soil) - 5} more soil(s)")
    if not soil_lines:
        soil_lines.append("(none)")

    alert_lines: list[tuple[str, str]] = []
    if expand_cnt > 0:
        unit_str = _fmt_coins_short(p.get("ethereal_vine_unit_price"))
        tot_str = _fmt_coins_short(p.get("expand_cost_coins"))
        alert_lines.append((
            f"+{expand_cnt} Expand tile(s) · Ethereal Vine: {unit_str}/ea · Est: {tot_str} coins",
            "#7dd3fc",
        ))
    for w in p.get("warnings") or ():
        if len(alert_lines) >= 3:
            break
        alert_lines.append((f"! {_truncate(w, 72)}", "#fca5a5"))
    for n in p.get("notes") or ():
        if len(alert_lines) >= 3:
            break
        alert_lines.append((f"• {_truncate(n, 72)}", TEXT_SECONDARY))
    if not alert_lines:
        alert_lines.append(("• All prerequisites satisfied — ready to paste into Skyblocker.", "#86efac"))

    skyshards_url = _clean_text(p.get("skyshards_url") or "")
    paste_cmd = _clean_text(p.get("paste_command") or "/skyblocker garden greenhouse paste")
    url_hint = (
        f"1. Copy URL: {_truncate(skyshards_url, 56)}"
        if skyshards_url
        else "1. Copy the SkyShards URL printed in chat/CLI"
    )

    return {
        "title": header_title,
        "badge_label": badge_label,
        "badge_bg": badge_bg,
        "badge_fg": badge_fg,
        "garden_lv": garden_lv,
        "unlocked_str": unlocked_str,
        "unlocked_set": unlocked_set,
        "expand_set": expand_set,
        "inputs": inputs_cards,
        "targets": target_cards,
        "target_lines": target_lines,
        "shopping_lines": shopping_lines,
        "soil_lines": soil_lines,
        "alert_lines": alert_lines[:3],
        "paste_lines": [
            url_hint,
            f"2. Run {paste_cmd}",
            "3. If rotated: /skyblocker garden greenhouse rotate left|right",
        ],
    }


def render_greenhouse_svg(plan: dict[str, Any], *, title: str | None = None) -> str:
    """Render 10x10 Greenhouse layout plan as a crisp 1280x720 zero-dependency SVG."""
    vm = _build_view_model(plan, title=title)
    font_sans = "Inter, Segoe UI, Arial, sans-serif"
    font_mono = "Consolas, Menlo, Monaco, monospace"

    parts: list[str] = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{CANVAS_WIDTH}" height="{CANVAS_HEIGHT}" '
        f'viewBox="0 0 {CANVAS_WIDTH} {CANVAS_HEIGHT}">',
        f'<rect width="{CANVAS_WIDTH}" height="{CANVAS_HEIGHT}" fill="{BG_COLOR}"/>',
        # Header banner
        f'<rect x="{_MARGIN_X}" y="{_HEADER_Y}" width="{CANVAS_WIDTH - _MARGIN_X * 2}" height="{_HEADER_H}" '
        f'rx="10" fill="{PANEL_BG}" stroke="{PANEL_BORDER}" stroke-width="1.5"/>',
        f'<text x="{_MARGIN_X + 20}" y="{_HEADER_Y + 35}" fill="{TEXT_PRIMARY}" '
        f'font-family="{font_sans}" font-size="21" font-weight="700">{_svg_text(vm["title"])}</text>',
    ]

    badge_w = max(92, len(vm["badge_label"]) * 9 + 26)
    badge_x = max(_MARGIN_X + 332, _MARGIN_X + 20 + len(vm["title"]) * 12 + 16)
    parts.extend(
        [
            f'<rect x="{badge_x}" y="{_HEADER_Y + 13}" width="{badge_w}" height="30" rx="7" '
            f'fill="{vm["badge_bg"]}" stroke="{vm["badge_fg"]}" stroke-width="1.2"/>',
            f'<text x="{badge_x + badge_w / 2:.1f}" y="{_HEADER_Y + 33}" text-anchor="middle" '
            f'fill="{vm["badge_fg"]}" font-family="{font_mono}" font-size="12.5" font-weight="700">'
            f'{_svg_text(vm["badge_label"])}</text>',
            f'<text x="{CANVAS_WIDTH - _MARGIN_X - 20}" y="{_HEADER_Y + 33}" text-anchor="end" '
            f'fill="{TEXT_SECONDARY}" font-family="{font_sans}" font-size="13.5" font-weight="600">'
            f'Garden Lv {vm["garden_lv"]}  ·  {_svg_text(vm["unlocked_str"])}</text>',
        ]
    )

    # Left panel (10x10 Grid)
    parts.extend(
        [
            f'<rect x="{_LEFT_PANEL_X}" y="{_PANEL_Y}" width="{_LEFT_PANEL_W}" height="{_PANEL_H}" '
            f'rx="12" fill="{PANEL_BG}" stroke="{PANEL_BORDER}" stroke-width="1.5"/>',
            f'<text x="{_LEFT_PANEL_X + 20}" y="{_PANEL_Y + 26}" fill="{TEXT_PRIMARY}" '
            f'font-family="{font_sans}" font-size="15" font-weight="700">10×10 Greenhouse Grid</text>',
            f'<text x="{_GRID_X0 + _GRID_SPAN / 2:.1f}" y="{_PANEL_Y + 25}" text-anchor="middle" '
            f'fill="#7dd3fc" font-family="{font_sans}" font-size="12.5" font-weight="700">N ↑</text>',
            f'<text x="{_GRID_X0 + _GRID_SPAN}" y="{_PANEL_Y + 25}" text-anchor="end" '
            f'fill="{TEXT_MUTED}" font-family="{font_mono}" font-size="11">x: 0→9 (W→E)  z: 0→9 (N→S)</text>',
        ]
    )

    # Axis ticks 0..9
    for idx in range(sb_greenhouse.GRID_SIZE):
        cx = _GRID_X0 + idx * _CELL_STEP + _CELL_SIZE / 2
        cy = _GRID_Y0 + idx * _CELL_STEP + _CELL_SIZE / 2 + 4
        parts.append(
            f'<text x="{cx:.1f}" y="{_GRID_Y0 - 10}" text-anchor="middle" '
            f'fill="{TEXT_MUTED}" font-family="{font_mono}" font-size="11.5" font-weight="700">{idx}</text>'
        )
        parts.append(
            f'<text x="{_GRID_X0 - 14}" y="{cy:.1f}" text-anchor="middle" '
            f'fill="{TEXT_MUTED}" font-family="{font_mono}" font-size="11.5" font-weight="700">{idx}</text>'
        )

    # Base 100 cells (Locked, Unlocked Empty, Expand-Suggested)
    for r in range(sb_greenhouse.GRID_SIZE):
        for c in range(sb_greenhouse.GRID_SIZE):
            x, y, w, h = _cell_rect(r, c, 1)
            if (r, c) in vm["expand_set"]:
                parts.append(
                    f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="6" '
                    f'fill="{EXPAND_BG}" stroke="{EXPAND_BORDER}" stroke-width="1.8" stroke-dasharray="4,3"/>'
                )
                parts.append(
                    f'<text x="{x + w / 2:.1f}" y="{y + h / 2 + 4:.1f}" text-anchor="middle" '
                    f'fill="#7dd3fc" font-family="{font_mono}" font-size="11" font-weight="700">+EXP</text>'
                )
            elif (r, c) in vm["unlocked_set"]:
                parts.append(
                    f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="6" '
                    f'fill="{EMPTY_BG}" stroke="{EMPTY_BORDER}" stroke-width="1.5"/>'
                )
            else:
                parts.append(
                    f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="6" '
                    f'fill="{LOCKED_BG}" stroke="{LOCKED_BORDER}" stroke-width="1.2"/>'
                )
                parts.append(
                    f'<line x1="{x + 12}" y1="{y + 12}" x2="{x + w - 12}" y2="{y + h - 12}" '
                    f'stroke="{LOCKED_DOT}" stroke-width="1"/>'
                )
                parts.append(
                    f'<circle cx="{x + w / 2:.1f}" cy="{y + h / 2:.1f}" r="2.2" fill="{LOCKED_DOT}"/>'
                )

    def _append_soil_pill(x: int, y: int, w: int, h: int, code: str, bg: str, fg: str) -> None:
        pw = 16 if len(code) == 1 else 21
        px = x + w - pw - 4
        py = y + h - 17
        parts.append(f'<rect x="{px}" y="{py}" width="{pw}" height="13" rx="3" fill="{bg}"/>')
        parts.append(
            f'<text x="{px + pw / 2:.1f}" y="{py + 10}" text-anchor="middle" fill="{fg}" '
            f'font-family="{font_mono}" font-size="9" font-weight="700">{_svg_text(code)}</text>'
        )

    # Planted Input Crops (merged size x size)
    for card in vm["inputs"]:
        x, y, w, h = card["rect"]
        parts.append(
            f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="6" '
            f'fill="{card["bg"]}" stroke="{card["border"]}" stroke-width="1.8"/>'
        )
        if card["has_expand"]:
            parts.append(f'<circle cx="{x + 7}" cy="{y + 7}" r="3" fill="{EXPAND_BORDER}"/>')
        font_sz = 13 if card["size"] >= 2 else 10.5
        parts.append(
            f'<text x="{x + w / 2:.1f}" y="{y + h / 2 + 1:.1f}" text-anchor="middle" '
            f'fill="{TEXT_PRIMARY}" font-family="{font_sans}" font-size="{font_sz}" font-weight="700">'
            f'{_svg_text(card["label"])}</text>'
        )
        _append_soil_pill(x, y, w, h, card["soil_code"], card["soil_bg"], card["soil_fg"])

    # Mutation Target Spawn Slots (merged size x size, emerald highlight)
    for card in vm["targets"]:
        x, y, w, h = card["rect"]
        parts.append(
            f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="6" '
            f'fill="{TARGET_BG}" stroke="{TARGET_BORDER}" stroke-width="2.5"/>'
        )
        if card["has_expand"]:
            parts.append(f'<circle cx="{x + w - 8}" cy="{y + 8}" r="3" fill="{EXPAND_BORDER}"/>')
        badge_txt = f"★ MUT {card['size']}×{card['size']}" if card["size"] >= 2 else "★ MUT"
        bw = 66 if card["size"] >= 2 else 36
        parts.append(f'<rect x="{x + 4}" y="{y + 4}" width="{bw}" height="13" rx="3" fill="{TARGET_BADGE_BG}"/>')
        parts.append(
            f'<text x="{x + 4 + bw / 2:.1f}" y="{y + 13.5}" text-anchor="middle" '
            f'fill="{TARGET_BADGE_FG}" font-family="{font_mono}" font-size="8.5" font-weight="700">'
            f'{_svg_text(badge_txt)}</text>'
        )
        font_sz = 14 if card["size"] >= 2 else 10.5
        parts.append(
            f'<text x="{x + w / 2:.1f}" y="{y + h / 2 + 4:.1f}" text-anchor="middle" '
            f'fill="#f0fdf4" font-family="{font_sans}" font-size="{font_sz}" font-weight="700">'
            f'{_svg_text(card["label"])}</text>'
        )
        _append_soil_pill(x, y, w, h, card["soil_code"], card["soil_bg"], card["soil_fg"])

    # Right panel (Coaching Card)
    parts.append(
        f'<rect x="{_RIGHT_PANEL_X}" y="{_PANEL_Y}" width="{_RIGHT_PANEL_W}" height="{_PANEL_H}" '
        f'rx="12" fill="{PANEL_BG}" stroke="{PANEL_BORDER}" stroke-width="1.5"/>'
    )
    rx = _RIGHT_PANEL_X + 16
    rw = _RIGHT_PANEL_W - 32

    # 1. Legend card
    parts.append(f'<rect x="{rx}" y="98" width="{rw}" height="64" rx="8" fill="{CARD_BG}" stroke="{CARD_BORDER}" stroke-width="1"/>')
    legend_items = [
        ("Locked", LOCKED_BG, LOCKED_BORDER, False),
        ("Empty", EMPTY_BG, EMPTY_BORDER, False),
        ("+Expand", EXPAND_BG, EXPAND_BORDER, True),
        ("Planted", _blend_hex("#60a5fa", "#161d2b", 0.24), "#60a5fa", False),
        ("Mutation ★", TARGET_BG, TARGET_BORDER, False),
    ]
    lx = rx + 14
    for lbl, fill_h, stroke_h, dashed in legend_items:
        dash_attr = ' stroke-dasharray="3,2"' if dashed else ""
        parts.append(
            f'<rect x="{lx}" y="110" width="13" height="13" rx="3" fill="{fill_h}" '
            f'stroke="{stroke_h}" stroke-width="1.8"{dash_attr}/>'
        )
        parts.append(
            f'<text x="{lx + 19}" y="121" fill="{TEXT_SECONDARY}" font-family="{font_sans}" '
            f'font-size="11.5" font-weight="600">{_svg_text(lbl)}</text>'
        )
        lx += 36 + len(lbl) * 7
    parts.append(
        f'<text x="{rx + 14}" y="147" fill="{TEXT_MUTED}" font-family="{font_mono}" font-size="10.5">'
        f'Soil: F=Farmland  S=Sand  SS=Soul Sand  M=Mycelium  N=Netherrack  E=End Stone</text>'
    )

    # 2. Target Mutations Summary
    parts.append(f'<rect x="{rx}" y="172" width="{rw}" height="138" rx="8" fill="{CARD_BG}" stroke="{CARD_BORDER}" stroke-width="1"/>')
    parts.append(
        f'<text x="{rx + 14}" y="193" fill="{TEXT_PRIMARY}" font-family="{font_sans}" '
        f'font-size="13.5" font-weight="700">Target Mutations</text>'
    )
    for idx, line in enumerate(vm["target_lines"][:5]):
        parts.append(
            f'<text x="{rx + 14}" y="{216 + idx * 20}" fill="{TEXT_SECONDARY}" '
            f'font-family="{font_sans}" font-size="12">{_svg_text(line)}</text>'
        )

    # 3. Planting & Soil Checklist
    col_w = (rw - 12) // 2
    parts.append(f'<rect x="{rx}" y="320" width="{col_w}" height="134" rx="8" fill="{CARD_BG}" stroke="{CARD_BORDER}" stroke-width="1"/>')
    parts.append(
        f'<text x="{rx + 14}" y="341" fill="{TEXT_PRIMARY}" font-family="{font_sans}" '
        f'font-size="13.5" font-weight="700">Planting Checklist</text>'
    )
    for idx, line in enumerate(vm["shopping_lines"][:6]):
        parts.append(
            f'<text x="{rx + 14}" y="{362 + idx * 17}" fill="{TEXT_SECONDARY}" '
            f'font-family="{font_sans}" font-size="11.5">{_svg_text(line)}</text>'
        )

    sx_col = rx + col_w + 12
    parts.append(f'<rect x="{sx_col}" y="320" width="{rw - col_w - 12}" height="134" rx="8" fill="{CARD_BG}" stroke="{CARD_BORDER}" stroke-width="1"/>')
    parts.append(
        f'<text x="{sx_col + 14}" y="341" fill="{TEXT_PRIMARY}" font-family="{font_sans}" '
        f'font-size="13.5" font-weight="700">Soil Checklist</text>'
    )
    for idx, line in enumerate(vm["soil_lines"][:6]):
        parts.append(
            f'<text x="{sx_col + 14}" y="{362 + idx * 17}" fill="{TEXT_SECONDARY}" '
            f'font-family="{font_sans}" font-size="11.5">{_svg_text(line)}</text>'
        )

    # 4. Expansion Cost & Warnings
    parts.append(f'<rect x="{rx}" y="464" width="{rw}" height="100" rx="8" fill="{CARD_BG}" stroke="{CARD_BORDER}" stroke-width="1"/>')
    parts.append(
        f'<text x="{rx + 14}" y="485" fill="{TEXT_PRIMARY}" font-family="{font_sans}" '
        f'font-size="13.5" font-weight="700">Expansion &amp; Warnings</text>'
    )
    for idx, (line, color) in enumerate(vm["alert_lines"][:3]):
        parts.append(
            f'<text x="{rx + 14}" y="{507 + idx * 20}" fill="{color}" '
            f'font-family="{font_sans}" font-size="11.5">{_svg_text(line)}</text>'
        )

    # 5. Skyblocker 1-Click Paste Box
    parts.append(f'<rect x="{rx}" y="574" width="{rw}" height="114" rx="8" fill="{PASTE_BG}" stroke="{PASTE_BORDER}" stroke-width="1.6"/>')
    parts.append(
        f'<text x="{rx + 14}" y="596" fill="#7dd3fc" font-family="{font_sans}" '
        f'font-size="13.5" font-weight="700">Skyblocker 1-Click Paste</text>'
    )
    for idx, line in enumerate(vm["paste_lines"]):
        parts.append(
            f'<text x="{rx + 14}" y="{619 + idx * 21}" fill="{TEXT_PRIMARY if idx == 1 else TEXT_SECONDARY}" '
            f'font-family="{font_mono if idx >= 1 else font_sans}" font-size="11.5" '
            f'font-weight="{"700" if idx == 1 else "500"}">{_svg_text(line)}</text>'
        )

    parts.append("</svg>")
    return "\n".join(parts)


def _load_pil_font(ImageFont_cls: Any, size: int, *, bold: bool = False, mono: bool = False) -> Any:
    if mono:
        candidates = (
            "C:/Windows/Fonts/consolab.ttf" if bold else "C:/Windows/Fonts/consola.ttf",
            "/System/Library/Fonts/Menlo.ttc",
            "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
        )
    else:
        candidates = (
            "C:/Windows/Fonts/segoeuib.ttf" if bold else "C:/Windows/Fonts/segoeui.ttf",
            "C:/Windows/Fonts/arialbd.ttf" if bold else "C:/Windows/Fonts/arial.ttf",
            "/System/Library/Fonts/Helvetica.ttc",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        )
    for path_str in candidates:
        if Path(path_str).is_file():
            try:
                return ImageFont_cls.truetype(path_str, size=size)
            except OSError:
                continue
    try:
        return ImageFont_cls.load_default(size=size)
    except TypeError:
        return ImageFont_cls.load_default()


def _draw_dashed_rounded_rect(
    draw: Any,
    xy: tuple[int, int, int, int],
    *,
    radius: int,
    fill: str,
    outline: str,
    width: int,
) -> None:
    x0, y0, x1, y1 = xy
    draw.rounded_rectangle([x0, y0, x1, y1], radius=radius, fill=fill)
    dash, gap = 5, 4
    x = x0 + radius
    while x < x1 - radius:
        x_end = min(x + dash, x1 - radius)
        draw.line([(x, y0), (x_end, y0)], fill=outline, width=width)
        draw.line([(x, y1), (x_end, y1)], fill=outline, width=width)
        x += dash + gap
    y = y0 + radius
    while y < y1 - radius:
        y_end = min(y + dash, y1 - radius)
        draw.line([(x0, y), (x0, y_end)], fill=outline, width=width)
        draw.line([(x1, y), (x1, y_end)], fill=outline, width=width)
        y += dash + gap


def _draw_centered_text(draw: Any, cx: float, cy: float, text: str, font: Any, fill: str) -> None:
    bbox = draw.textbbox((0, 0), text, font=font)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    draw.text((cx - tw / 2 - bbox[0], cy - th / 2 - bbox[1]), text, font=font, fill=fill)


def _render_greenhouse_png(plan: dict[str, Any], out_path: Path, *, title: str | None = None) -> Path:
    from PIL import Image, ImageDraw, ImageFont

    vm = _build_view_model(plan, title=title)
    img = Image.new("RGB", (CANVAS_WIDTH, CANVAS_HEIGHT), _hex_to_rgb(BG_COLOR))
    draw = ImageDraw.Draw(img)

    f_title = _load_pil_font(ImageFont, 21, bold=True)
    f_h2 = _load_pil_font(ImageFont, 14, bold=True)
    f_meta = _load_pil_font(ImageFont, 13, bold=True)
    f_body = _load_pil_font(ImageFont, 12, bold=False)
    f_sub = _load_pil_font(ImageFont, 11, bold=True)
    f_cell = _load_pil_font(ImageFont, 11, bold=True)
    f_cell_lg = _load_pil_font(ImageFont, 14, bold=True)
    f_mono = _load_pil_font(ImageFont, 11, bold=True, mono=True)
    f_mono_sm = _load_pil_font(ImageFont, 9, bold=True, mono=True)

    # Header
    draw.rounded_rectangle(
        [_MARGIN_X, _HEADER_Y, CANVAS_WIDTH - _MARGIN_X, _HEADER_Y + _HEADER_H],
        radius=10,
        fill=PANEL_BG,
        outline=PANEL_BORDER,
        width=2,
    )
    draw.text((_MARGIN_X + 20, _HEADER_Y + 15), vm["title"], font=f_title, fill=TEXT_PRIMARY)

    t_bbox = draw.textbbox((0, 0), vm["title"], font=f_title)
    b_bbox = draw.textbbox((0, 0), vm["badge_label"], font=f_mono)
    badge_w = max(92, (b_bbox[2] - b_bbox[0]) + 26)
    badge_x = max(_MARGIN_X + 332, _MARGIN_X + 20 + (t_bbox[2] - t_bbox[0]) + 16)
    draw.rounded_rectangle(
        [badge_x, _HEADER_Y + 13, badge_x + badge_w, _HEADER_Y + 43],
        radius=7,
        fill=vm["badge_bg"],
        outline=vm["badge_fg"],
        width=1,
    )
    _draw_centered_text(draw, badge_x + badge_w / 2, _HEADER_Y + 28, vm["badge_label"], f_mono, vm["badge_fg"])

    meta_str = f"Garden Lv {vm['garden_lv']}  ·  {vm['unlocked_str']}"
    mb = draw.textbbox((0, 0), meta_str, font=f_meta)
    draw.text((CANVAS_WIDTH - _MARGIN_X - 20 - (mb[2] - mb[0]), _HEADER_Y + 20), meta_str, font=f_meta, fill=TEXT_SECONDARY)

    # Left Panel
    draw.rounded_rectangle(
        [_LEFT_PANEL_X, _PANEL_Y, _LEFT_PANEL_X + _LEFT_PANEL_W, _PANEL_Y + _PANEL_H],
        radius=12,
        fill=PANEL_BG,
        outline=PANEL_BORDER,
        width=2,
    )
    draw.text((_LEFT_PANEL_X + 20, _PANEL_Y + 12), "10×10 Greenhouse Grid", font=f_h2, fill=TEXT_PRIMARY)
    _draw_centered_text(draw, _GRID_X0 + _GRID_SPAN / 2, _PANEL_Y + 20, "N ↑", f_sub, "#7dd3fc")
    axis_hint = "x: 0→9 (W→E)  z: 0→9 (N→S)"
    ab = draw.textbbox((0, 0), axis_hint, font=f_mono_sm)
    draw.text((_GRID_X0 + _GRID_SPAN - (ab[2] - ab[0]), _PANEL_Y + 14), axis_hint, font=f_mono_sm, fill=TEXT_MUTED)

    for idx in range(sb_greenhouse.GRID_SIZE):
        _draw_centered_text(draw, _GRID_X0 + idx * _CELL_STEP + _CELL_SIZE / 2, _GRID_Y0 - 13, str(idx), f_mono, TEXT_MUTED)
        _draw_centered_text(draw, _GRID_X0 - 14, _GRID_Y0 + idx * _CELL_STEP + _CELL_SIZE / 2, str(idx), f_mono, TEXT_MUTED)

    for r in range(sb_greenhouse.GRID_SIZE):
        for c in range(sb_greenhouse.GRID_SIZE):
            x, y, w, h = _cell_rect(r, c, 1)
            if (r, c) in vm["expand_set"]:
                _draw_dashed_rounded_rect(draw, (x, y, x + w, y + h), radius=6, fill=EXPAND_BG, outline=EXPAND_BORDER, width=2)
                _draw_centered_text(draw, x + w / 2, y + h / 2, "+EXP", f_mono_sm, "#7dd3fc")
            elif (r, c) in vm["unlocked_set"]:
                draw.rounded_rectangle([x, y, x + w, y + h], radius=6, fill=EMPTY_BG, outline=EMPTY_BORDER, width=1)
            else:
                draw.rounded_rectangle([x, y, x + w, y + h], radius=6, fill=LOCKED_BG, outline=LOCKED_BORDER, width=1)
                draw.line([(x + 12, y + 12), (x + w - 12, y + h - 12)], fill=LOCKED_DOT, width=1)
                draw.ellipse([x + w / 2 - 2, y + h / 2 - 2, x + w / 2 + 2, y + h / 2 + 2], fill=LOCKED_DOT)

    def _draw_soil_pill(x: int, y: int, w: int, h: int, code: str, bg: str, fg: str) -> None:
        pw = 16 if len(code) == 1 else 21
        px = x + w - pw - 4
        py = y + h - 17
        draw.rounded_rectangle([px, py, px + pw, py + 13], radius=3, fill=bg)
        _draw_centered_text(draw, px + pw / 2, py + 6.5, code, f_mono_sm, fg)

    for card in vm["inputs"]:
        x, y, w, h = card["rect"]
        draw.rounded_rectangle([x, y, x + w, y + h], radius=6, fill=card["bg"], outline=card["border"], width=2)
        if card["has_expand"]:
            draw.ellipse([x + 4, y + 4, x + 10, y + 10], fill=EXPAND_BORDER)
        _draw_centered_text(
            draw, x + w / 2, y + h / 2 - 2, card["label"], f_cell_lg if card["size"] >= 2 else f_cell, TEXT_PRIMARY
        )
        _draw_soil_pill(x, y, w, h, card["soil_code"], card["soil_bg"], card["soil_fg"])

    for card in vm["targets"]:
        x, y, w, h = card["rect"]
        draw.rounded_rectangle([x, y, x + w, y + h], radius=6, fill=TARGET_BG, outline=TARGET_BORDER, width=3)
        if card["has_expand"]:
            draw.ellipse([x + w - 11, y + 5, x + w - 5, y + 11], fill=EXPAND_BORDER)
        badge_txt = f"* MUT {card['size']}×{card['size']}" if card["size"] >= 2 else "* MUT"
        bw = 66 if card["size"] >= 2 else 36
        draw.rounded_rectangle([x + 4, y + 4, x + 4 + bw, y + 17], radius=3, fill=TARGET_BADGE_BG)
        _draw_centered_text(draw, x + 4 + bw / 2, y + 10.5, badge_txt, f_mono_sm, TARGET_BADGE_FG)
        _draw_centered_text(
            draw, x + w / 2, y + h / 2 + 1, card["label"], f_cell_lg if card["size"] >= 2 else f_cell, "#f0fdf4"
        )
        _draw_soil_pill(x, y, w, h, card["soil_code"], card["soil_bg"], card["soil_fg"])

    # Right Panel
    draw.rounded_rectangle(
        [_RIGHT_PANEL_X, _PANEL_Y, _RIGHT_PANEL_X + _RIGHT_PANEL_W, _PANEL_Y + _PANEL_H],
        radius=12,
        fill=PANEL_BG,
        outline=PANEL_BORDER,
        width=2,
    )
    rx = _RIGHT_PANEL_X + 16
    rw = _RIGHT_PANEL_W - 32

    draw.rounded_rectangle([rx, 98, rx + rw, 162], radius=8, fill=CARD_BG, outline=CARD_BORDER, width=1)
    lx = rx + 14
    for lbl, fill_h, stroke_h, dashed in (
        ("Locked", LOCKED_BG, LOCKED_BORDER, False),
        ("Empty", EMPTY_BG, EMPTY_BORDER, False),
        ("+Expand", EXPAND_BG, EXPAND_BORDER, True),
        ("Planted", _blend_hex("#60a5fa", "#161d2b", 0.24), "#60a5fa", False),
        ("Mutation *", TARGET_BG, TARGET_BORDER, False),
    ):
        if dashed:
            _draw_dashed_rounded_rect(draw, (lx, 110, lx + 13, 123), radius=3, fill=fill_h, outline=stroke_h, width=2)
        else:
            draw.rounded_rectangle([lx, 110, lx + 13, 123], radius=3, fill=fill_h, outline=stroke_h, width=2)
        draw.text((lx + 19, 109), lbl, font=f_sub, fill=TEXT_SECONDARY)
        lb = draw.textbbox((0, 0), lbl, font=f_sub)
        lx += 34 + (lb[2] - lb[0])
    draw.text(
        (rx + 14, 136),
        "Soil: F=Farmland  S=Sand  SS=Soul Sand  M=Mycelium  N=Netherrack  E=End Stone",
        font=f_mono_sm,
        fill=TEXT_MUTED,
    )

    draw.rounded_rectangle([rx, 172, rx + rw, 310], radius=8, fill=CARD_BG, outline=CARD_BORDER, width=1)
    draw.text((rx + 14, 180), "Target Mutations", font=f_h2, fill=TEXT_PRIMARY)
    for idx, line in enumerate(vm["target_lines"][:5]):
        draw.text((rx + 14, 204 + idx * 20), line, font=f_body, fill=TEXT_SECONDARY)

    col_w = (rw - 12) // 2
    draw.rounded_rectangle([rx, 320, rx + col_w, 454], radius=8, fill=CARD_BG, outline=CARD_BORDER, width=1)
    draw.text((rx + 14, 328), "Planting Checklist", font=f_h2, fill=TEXT_PRIMARY)
    for idx, line in enumerate(vm["shopping_lines"][:6]):
        draw.text((rx + 14, 350 + idx * 17), line, font=f_body, fill=TEXT_SECONDARY)

    sx_col = rx + col_w + 12
    draw.rounded_rectangle([sx_col, 320, rx + rw, 454], radius=8, fill=CARD_BG, outline=CARD_BORDER, width=1)
    draw.text((sx_col + 14, 328), "Soil Checklist", font=f_h2, fill=TEXT_PRIMARY)
    for idx, line in enumerate(vm["soil_lines"][:6]):
        draw.text((sx_col + 14, 350 + idx * 17), line, font=f_body, fill=TEXT_SECONDARY)

    draw.rounded_rectangle([rx, 464, rx + rw, 564], radius=8, fill=CARD_BG, outline=CARD_BORDER, width=1)
    draw.text((rx + 14, 472), "Expansion & Warnings", font=f_h2, fill=TEXT_PRIMARY)
    for idx, (line, color) in enumerate(vm["alert_lines"][:3]):
        draw.text((rx + 14, 495 + idx * 20), line, font=f_body, fill=color)

    draw.rounded_rectangle([rx, 574, rx + rw, 688], radius=8, fill=PASTE_BG, outline=PASTE_BORDER, width=2)
    draw.text((rx + 14, 582), "Skyblocker 1-Click Paste", font=f_h2, fill="#7dd3fc")
    for idx, line in enumerate(vm["paste_lines"]):
        draw.text(
            (rx + 14, 606 + idx * 21),
            line,
            font=f_mono if idx >= 1 else f_body,
            fill=TEXT_PRIMARY if idx == 1 else TEXT_SECONDARY,
        )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, format="PNG")
    return out_path


def render_greenhouse_image(
    plan: dict[str, Any],
    out_path: Path | str,
    *,
    title: str | None = None,
) -> Path:
    """Render 10x10 Greenhouse plan to SVG or PNG (auto-falls back to .svg if Pillow is absent)."""
    target = Path(out_path)
    if target.suffix.lower() not in (".png", ".svg"):
        target = target.with_suffix(".png")
    target.parent.mkdir(parents=True, exist_ok=True)

    if target.suffix.lower() == ".svg":
        target.write_text(render_greenhouse_svg(plan, title=title), encoding="utf-8")
        return target

    try:
        from PIL import Image, ImageDraw, ImageFont  # noqa: F401
    except ImportError:
        svg_target = target.with_suffix(".svg")
        svg_target.write_text(render_greenhouse_svg(plan, title=title), encoding="utf-8")
        return svg_target

    return _render_greenhouse_png(plan, target, title=title)
