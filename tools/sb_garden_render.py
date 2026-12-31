#!/usr/bin/env python3
"""Visual 5x5 Garden Plot Grid renderer (zero-dep stdlib SVG + optional Pillow PNG)."""

from __future__ import annotations

import math
from pathlib import Path
import re
import sys
from typing import Any
from xml.sax.saxutils import escape as _xml_escape

_XML_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def _svg_text(val: Any) -> str:
    return _xml_escape(_XML_CTRL_RE.sub("", "" if val is None else str(val)))

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import sb_prices  # noqa: E402

CANVAS_WIDTH = 1280
CANVAS_HEIGHT = 680

# Dark Hypixel-inspired palette
BG_COLOR = "#11141C"
PANEL_BG = "#1B2030"
PANEL_BORDER = "#2B334A"
TILE_BASE_BG = "#181D29"

TEXT_PRIMARY = "#F8FAFC"
TEXT_SECONDARY = "#94A3B8"
TEXT_MUTED = "#64748B"

BARN_BG = "#5C4938"
BARN_BORDER = "#9C7E5E"
BARN_TEXT = "#FFF4E0"

LOCKED_BG = "#1C202B"
LOCKED_BORDER = "#262C3D"
LOCKED_TEXT = "#5A657D"

EMPTY_BG = "#28362B"
EMPTY_BORDER = "#3E5A45"
EMPTY_TEXT = "#A7D7B2"

UNCLEARED_BG = "#2B2418"
UNCLEARED_BORDER = "#D99B26"
UNCLEARED_TEXT = "#F4C259"

GREENHOUSE_BG = "#142E24"
GREENHOUSE_BORDER = "#2ECC71"
GREENHOUSE_TEXT = "#6EE7B7"

PEST_BORDER = "#FF4757"
SPRAY_DOT = "#00D2D3"
UNLOCK_BORDER = "#F5A623"
LANE_ACCENT = "#38BDF8"

CROP_COLORS: dict[str, str] = {
    "Wheat": "#E6B84C",
    "Carrot": "#E67E22",
    "Potato": "#C9A46B",
    "Pumpkin": "#D35400",
    "Melon": "#6AB04C",
    "Sugar Cane": "#55EFC4",
    "Cactus": "#27AE60",
    "Cocoa Beans": "#8E5B3A",
    "Mushroom": "#E17055",
    "Nether Wart": "#B33939",
    "Sunflower": "#F1C40F",
    "Moonflower": "#74B9FF",
    "Wild Rose": "#FD79A8",
}

_STAGE_LABELS: dict[str, str] = {
    "locked": "LOCKED · Unlock Starter Ring",
    "early": "EARLY · Build 5-Plot Superfarm",
    "mid": "MID · Greenhouse + Lanes",
    "late": "LATE · Full 24-Plot Garden",
}

# Shared 1280x680 layout geometry
_MARGIN_X = 24
_HEADER_Y = 16
_HEADER_H = 58
_PANEL_Y = 86
_PANEL_W = 604
_PANEL_H = 498
_PANEL_GAP = 24
_LEFT_PANEL_X = _MARGIN_X
_RIGHT_PANEL_X = _LEFT_PANEL_X + _PANEL_W + _PANEL_GAP

_GRID_OFFSET_X = 26
_GRID_OFFSET_Y = 48
_TILE_W = 104
_TILE_H = 80
_TILE_GAP = 8

_FOOTER_Y = 594
_FOOTER_H = 72


def _has_pillow() -> bool:
    try:
        from PIL import Image, ImageDraw, ImageFont  # noqa: F401
        return True
    except ImportError:
        return False


def _hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    cleaned = hex_color.strip().lstrip("#")
    if len(cleaned) != 6:
        return (24, 29, 41)
    return (int(cleaned[0:2], 16), int(cleaned[2:4], 16), int(cleaned[4:6], 16))


def _blend_hex(fg_hex: str, bg_hex: str, alpha: float) -> str:
    fr, fg, fb = _hex_to_rgb(fg_hex)
    br, bg, bb = _hex_to_rgb(bg_hex)
    r = max(0, min(255, round(fr * alpha + br * (1.0 - alpha))))
    g = max(0, min(255, round(fg * alpha + bg * (1.0 - alpha))))
    b = max(0, min(255, round(fb * alpha + bb * (1.0 - alpha))))
    return f"#{r:02X}{g:02X}{b:02X}"


def _truncate_text(text: str, max_len: int) -> str:
    s = str(text or "").strip()
    if len(s) <= max_len:
        return s
    return s[: max(1, max_len - 1)].rstrip() + "…"


def _split_crop_label(label: str) -> list[str]:
    clean = str(label or "").strip().upper()
    if not clean:
        return [""]
    if len(clean) <= 9 or " " not in clean:
        return [clean[:11]]
    parts = clean.split()
    if len(parts) == 2:
        return [parts[0][:10], parts[1][:10]]
    mid = len(parts) // 2
    return [" ".join(parts[:mid])[:10], " ".join(parts[mid:])[:10]]


def _safe_int(val: Any, default: int = 0) -> int:
    if val is None or isinstance(val, bool):
        return default
    try:
        fval = float(val)
    except (TypeError, ValueError):
        return default
    if not math.isfinite(fval):
        return default
    return int(fval)


def _extract_grid_rows(grid_obj: Any) -> list[list[dict[str, Any]]]:
    if isinstance(grid_obj, dict):
        rows = grid_obj.get("grid")
    elif isinstance(grid_obj, list):
        rows = grid_obj
    else:
        rows = None
    if isinstance(rows, list) and len(rows) == 5 and all(isinstance(r, list) and len(r) == 5 for r in rows):
        out: list[list[dict[str, Any]]] = []
        for y, r in enumerate(rows):
            out_row: list[dict[str, Any]] = []
            for x, cell in enumerate(r):
                if isinstance(cell, dict):
                    out_row.append(cell)
                else:
                    out_row.append({"plot_id": 0 if (x == 2 and y == 2) else y * 5 + x, "x": x, "y": y})
            out.append(out_row)
        return out
    return [[{"plot_id": 0 if (x == 2 and y == 2) else y * 5 + x, "x": x, "y": y} for x in range(5)] for y in range(5)]


def _build_current_tile_spec(cell: Any) -> dict[str, Any]:
    c = cell if isinstance(cell, dict) else {}
    pid = _safe_int(c.get("plot_id"), 0)
    status = str(c.get("status") or ("barn" if pid == 0 else "locked"))
    crop = c.get("detected_crop")
    pests = max(0, _safe_int(c.get("pests"), 0))
    spray = bool(c.get("spray_active"))
    is_gh = bool(c.get("is_greenhouse") or status == "greenhouse")
    raw_name = str(c.get("name") or "").strip()

    bg = EMPTY_BG
    border = EMPTY_BORDER
    border_width = 1.5
    dashed = False
    main_label = "EMPTY"
    main_color = EMPTY_TEXT
    sub_label = ""

    if pid == 0 or status == "barn":
        bg = BARN_BG
        border = BARN_BORDER
        border_width = 2.0
        main_label = "BARN"
        main_color = BARN_TEXT
        sub_label = "Center Hub"
    elif status == "locked":
        bg = LOCKED_BG
        border = LOCKED_BORDER
        border_width = 1.2
        main_label = "LOCKED"
        main_color = LOCKED_TEXT
    elif is_gh:
        bg = GREENHOUSE_BG
        border = GREENHOUSE_BORDER
        border_width = 2.2
        main_label = "GH"
        main_color = GREENHOUSE_TEXT
        sub_label = _truncate_text(raw_name, 13) if raw_name and raw_name != str(pid) else "Greenhouse"
    elif status == "uncleared":
        bg = UNCLEARED_BG
        border = UNCLEARED_BORDER
        border_width = 2.0
        dashed = True
        main_label = crop.upper() if crop else "UNCLEAR"
        main_color = UNCLEARED_TEXT
        sub_label = "Uncleared"
    elif crop:
        accent = CROP_COLORS.get(crop, "#94A3B8")
        bg = _blend_hex(accent, TILE_BASE_BG, 0.22)
        border = accent
        border_width = 2.0
        main_label = crop.upper()
        main_color = TEXT_PRIMARY
        if raw_name and raw_name != str(pid) and raw_name.lower() != crop.lower():
            sub_label = _truncate_text(raw_name, 13)
        elif spray:
            sub_label = "Sprayed"
    else:
        if raw_name and raw_name != str(pid):
            sub_label = _truncate_text(raw_name, 13)
        elif spray:
            sub_label = "Sprayed"

    badge_text = ""
    badge_bg = ""
    badge_fg = TEXT_PRIMARY
    if pests > 0:
        border = PEST_BORDER
        border_width = 2.6
        dashed = False
        badge_text = f"x{pests}"
        badge_bg = PEST_BORDER
        badge_fg = "#FFFFFF"

    return {
        "plot_id": pid,
        "bg": bg,
        "border": border,
        "border_width": border_width,
        "dashed": dashed,
        "main_lines": _split_crop_label(main_label),
        "main_color": main_color,
        "sub_label": sub_label,
        "sub_color": TEXT_SECONDARY if status != "locked" else LOCKED_TEXT,
        "badge_text": badge_text,
        "badge_bg": badge_bg,
        "badge_fg": badge_fg,
        "spray_dot": spray,
        "id_color": BARN_TEXT if pid == 0 else (LOCKED_TEXT if status == "locked" else TEXT_SECONDARY),
    }


def _build_recommended_tile_spec(
    cell: Any,
    cur_cell: Any = None,
) -> dict[str, Any]:
    c = cell if isinstance(cell, dict) else {}
    cur_c = cur_cell if isinstance(cur_cell, dict) else {}
    pid = _safe_int(c.get("plot_id"), 0)
    role = str(c.get("recommended_role") or ("barn" if pid == 0 else "farming"))
    action = str(c.get("recommended_action") or "keep")
    rec_crop = c.get("recommended_crop")
    cur_crop = c.get("current_crop") or cur_c.get("detected_crop")
    pests = max(0, _safe_int(cur_c.get("pests"), 0))

    bg = EMPTY_BG
    border = EMPTY_BORDER
    border_width = 1.5
    dashed = False
    main_label = "KEEP"
    main_color = EMPTY_TEXT
    sub_label = ""
    badge_text = ""
    badge_bg = ""
    badge_fg = TEXT_PRIMARY

    if pid == 0 or role == "barn":
        bg = BARN_BG
        border = BARN_BORDER
        border_width = 2.0
        main_label = "BARN"
        main_color = BARN_TEXT
        sub_label = "Center Hub"
    elif action == "unlock_next":
        bg = _blend_hex(UNLOCK_BORDER, TILE_BASE_BG, 0.20)
        border = UNLOCK_BORDER
        border_width = 2.2
        dashed = True
        main_label = (rec_crop or "STARTER").upper()
        main_color = "#FDE68A"
        sub_label = "Unlock Next"
        badge_text = "+UNLOCK"
        badge_bg = UNLOCK_BORDER
        badge_fg = "#11141C"
    elif role == "locked":
        bg = LOCKED_BG
        border = LOCKED_BORDER
        border_width = 1.2
        main_label = "LOCKED"
        main_color = LOCKED_TEXT
    elif action == "pest_clear":
        bg = _blend_hex(PEST_BORDER, TILE_BASE_BG, 0.22)
        border = PEST_BORDER
        border_width = 2.6
        crop_lbl = rec_crop or cur_crop or "CLEAR"
        main_label = crop_lbl.upper()
        main_color = TEXT_PRIMARY
        sub_label = "Clear Pest"
        badge_text = f"x{pests}" if pests > 0 else "PEST!"
        badge_bg = PEST_BORDER
        badge_fg = "#FFFFFF"
    elif action == "clear":
        bg = UNCLEARED_BG
        border = UNCLEARED_BORDER
        border_width = 2.0
        dashed = True
        crop_lbl = rec_crop or cur_crop or "CLEAR"
        main_label = crop_lbl.upper()
        main_color = UNCLEARED_TEXT
        sub_label = "Clear Debris"
        badge_text = "CLEAR"
        badge_bg = UNCLEARED_BORDER
        badge_fg = "#11141C"
    elif role == "greenhouse" or action == "greenhouse":
        bg = GREENHOUSE_BG
        border = GREENHOUSE_BORDER
        border_width = 2.2
        main_label = "GH"
        main_color = GREENHOUSE_TEXT
        is_new_gh = action == "greenhouse"
        sub_label = "Reserve GH" if is_new_gh else "Active GH"
        if is_new_gh:
            badge_text = "+GH"
            badge_bg = GREENHOUSE_BORDER
            badge_fg = "#11141C"
    else:
        crop = rec_crop or cur_crop
        if crop:
            accent = CROP_COLORS.get(crop, "#94A3B8")
            bg = _blend_hex(accent, TILE_BASE_BG, 0.22)
            border = accent
            border_width = 2.0
            main_label = crop.upper()
            main_color = TEXT_PRIMARY
        else:
            main_label = "OPEN"
        if action == "plant":
            sub_label = "Plant"
        elif role == "superfarm_lane":
            sub_label = "Lane Keep"
        else:
            sub_label = "Keep"
        if role == "superfarm_lane":
            badge_text = "LANE"
            badge_bg = "#16354D"
            badge_fg = "#7DD3FC"

    return {
        "plot_id": pid,
        "bg": bg,
        "border": border,
        "border_width": border_width,
        "dashed": dashed,
        "main_lines": _split_crop_label(main_label),
        "main_color": main_color,
        "sub_label": sub_label,
        "sub_color": TEXT_SECONDARY if role != "locked" else LOCKED_TEXT,
        "badge_text": badge_text,
        "badge_bg": badge_bg,
        "badge_fg": badge_fg,
        "spray_dot": False,
        "id_color": BARN_TEXT if pid == 0 else (LOCKED_TEXT if role == "locked" else TEXT_SECONDARY),
    }


def _collect_plan_view_model(plan_res: dict[str, Any]) -> dict[str, Any]:
    d = plan_res if isinstance(plan_res, dict) else {}
    cur_grid_obj = d.get("current_grid") if isinstance(d.get("current_grid"), dict) else {}
    cur_rows = _extract_grid_rows(cur_grid_obj)
    rec_rows = _extract_grid_rows(d.get("recommended_grid"))

    level = max(0, _safe_int(d.get("garden_level"), 0))
    unlocked = max(0, _safe_int(d.get("unlocked_count"), _safe_int(cur_grid_obj.get("unlocked_count"), 0)))
    total_plots = max(1, _safe_int(d.get("total_plots"), 24))
    stage_key = str(d.get("stage") or "early").lower()
    stage_text = _STAGE_LABELS.get(stage_key, stage_key.upper())
    mode_text = "IRONMAN" if d.get("ironman") else "NORMAL"
    total_pests = max(0, _safe_int(cur_grid_obj.get("total_pests"), 0))
    identified_crops = max(0, _safe_int(cur_grid_obj.get("identified_crops_count"), 0))
    gh_plots = list(cur_grid_obj.get("greenhouse_plots") or [])
    sources = list(cur_grid_obj.get("sources_used") or [])
    lane = d.get("superfarm_lane") if isinstance(d.get("superfarm_lane"), dict) else None

    raw_actions = d.get("next_actions") or d.get("recommendations") or d.get("unlock_checklist") or []
    action_lines = [_truncate_text(str(item), 124) for item in raw_actions if str(item).strip()][:2]
    if not action_lines:
        action_lines = ["Garden plots inspected. Keep priority crops and Greenhouse watered."]

    cur_specs: list[list[dict[str, Any]]] = []
    rec_specs: list[list[dict[str, Any]]] = []
    for y in range(5):
        cur_row_specs: list[dict[str, Any]] = []
        rec_row_specs: list[dict[str, Any]] = []
        for x in range(5):
            cur_cell = cur_rows[y][x]
            rec_cell = rec_rows[y][x]
            cur_row_specs.append(_build_current_tile_spec(cur_cell))
            rec_row_specs.append(_build_recommended_tile_spec(rec_cell, cur_cell))
        cur_specs.append(cur_row_specs)
        rec_specs.append(rec_row_specs)

    if lane:
        lane_summary = f"{lane.get('label', 'Lane')} · {lane.get('target_crop', 'Crop')}"
    elif stage_key == "locked":
        lane_summary = "Starter Ring #1–#4"
    else:
        lane_summary = "Stage-Aware Layout"

    cur_meta = (
        f"Crops: {identified_crops}  |  GH: {len(gh_plots)}"
        if sources
        else "API Only (No Mod Cache)"
    )

    return {
        "level": level,
        "unlocked": unlocked,
        "total_plots": total_plots,
        "stage_key": stage_key,
        "stage_text": stage_text,
        "mode_text": mode_text,
        "total_pests": total_pests,
        "lane": lane,
        "lane_summary": lane_summary,
        "cur_meta": cur_meta,
        "action_lines": action_lines,
        "cur_specs": cur_specs,
        "rec_specs": rec_specs,
    }


def _lane_highlight_rect(lane: dict[str, Any] | None) -> tuple[int, int, int, int] | None:
    if not isinstance(lane, dict):
        return None
    axis = lane.get("axis")
    idx = lane.get("index")
    if isinstance(idx, bool) or not isinstance(idx, int) or not (0 <= idx <= 4):
        return None
    grid_x0 = _RIGHT_PANEL_X + _GRID_OFFSET_X
    grid_y0 = _PANEL_Y + _GRID_OFFSET_Y
    pad = 4
    if axis == "row":
        ry = grid_y0 + idx * (_TILE_H + _TILE_GAP) - pad
        rw = 5 * _TILE_W + 4 * _TILE_GAP + pad * 2
        rh = _TILE_H + pad * 2
        return (grid_x0 - pad, ry, rw, rh)
    if axis == "col":
        rx = grid_x0 + idx * (_TILE_W + _TILE_GAP) - pad
        rw = _TILE_W + pad * 2
        rh = 5 * _TILE_H + 4 * _TILE_GAP + pad * 2
        return (rx, grid_y0 - pad, rw, rh)
    return None


def _legend_items() -> list[tuple[str, str, str, bool]]:
    """Return (label, fill_hex, border_hex, dashed) tuples for bottom legend."""
    return [
        ("Barn", BARN_BG, BARN_BORDER, False),
        ("Crop", _blend_hex(CROP_COLORS["Wheat"], TILE_BASE_BG, 0.25), CROP_COLORS["Wheat"], False),
        ("Greenhouse", GREENHOUSE_BG, GREENHOUSE_BORDER, False),
        ("Pest", _blend_hex(PEST_BORDER, TILE_BASE_BG, 0.25), PEST_BORDER, False),
        ("Next Unlock", _blend_hex(UNLOCK_BORDER, TILE_BASE_BG, 0.22), UNLOCK_BORDER, True),
        ("Superfarm Lane", "#16354D", LANE_ACCENT, False),
        ("Locked", LOCKED_BG, LOCKED_BORDER, False),
    ]


def render_garden_grid_svg(plan_res: dict[str, Any], out_path: Path | None = None) -> str:
    """Render side-by-side 5x5 Garden Plot Grid as 100% stdlib 1280x680 SVG."""
    vm = _collect_plan_view_model(plan_res)
    font_sans = "'Segoe UI', 'Inter', 'Liberation Sans', Arial, sans-serif"
    font_mono = "'Consolas', 'Cascadia Mono', 'DejaVu Sans Mono', monospace"

    parts: list[str] = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{CANVAS_WIDTH}" height="{CANVAS_HEIGHT}" '
            f'viewBox="0 0 {CANVAS_WIDTH} {CANVAS_HEIGHT}">'
        ),
        f'<rect x="0" y="0" width="{CANVAS_WIDTH}" height="{CANVAS_HEIGHT}" fill="{BG_COLOR}"/>',
    ]

    # Header card
    parts.append(
        f'<rect x="{_MARGIN_X}" y="{_HEADER_Y}" width="{CANVAS_WIDTH - _MARGIN_X * 2}" height="{_HEADER_H}" '
        f'rx="10" fill="{PANEL_BG}" stroke="{PANEL_BORDER}" stroke-width="1.5"/>'
    )
    parts.append(
        f'<text x="{_MARGIN_X + 20}" y="{_HEADER_Y + 35}" fill="{TEXT_PRIMARY}" '
        f'font-family="{font_sans}" font-size="21" font-weight="700">Garden 5×5 Plot Map</text>'
    )
    meta_str = f"{vm['mode_text']}  ·  Garden Lv {vm['level']}  ·  Unlocked {vm['unlocked']}/{vm['total_plots']}"
    parts.append(
        f'<text x="{_MARGIN_X + 258}" y="{_HEADER_Y + 35}" fill="{TEXT_SECONDARY}" '
        f'font-family="{font_sans}" font-size="14" font-weight="600">{_svg_text(meta_str)}</text>'
    )

    # Right header pills (Stage + optional Pest alert)
    stage_lbl = vm["stage_text"]
    stage_w = max(180, len(stage_lbl) * 7 + 28)
    stage_x = CANVAS_WIDTH - _MARGIN_X - 16 - stage_w
    parts.append(
        f'<rect x="{stage_x}" y="{_HEADER_Y + 14}" width="{stage_w}" height="30" rx="8" '
        f'fill="#192942" stroke="#3B82F6" stroke-width="1.2"/>'
    )
    parts.append(
        f'<text x="{stage_x + stage_w / 2:.1f}" y="{_HEADER_Y + 34}" text-anchor="middle" fill="#93C5FD" '
        f'font-family="{font_sans}" font-size="12" font-weight="700">{_svg_text(stage_lbl)}</text>'
    )

    if vm["total_pests"] > 0:
        pest_lbl = f"PESTS x{vm['total_pests']}"
        pest_w = max(92, len(pest_lbl) * 8 + 24)
        pest_x = stage_x - pest_w - 10
        parts.append(
            f'<rect x="{pest_x}" y="{_HEADER_Y + 14}" width="{pest_w}" height="30" rx="8" '
            f'fill="#3D151D" stroke="{PEST_BORDER}" stroke-width="1.5"/>'
        )
        parts.append(
            f'<text x="{pest_x + pest_w / 2:.1f}" y="{_HEADER_Y + 34}" text-anchor="middle" fill="#FFD6DA" '
            f'font-family="{font_mono}" font-size="12" font-weight="700">{_svg_text(pest_lbl)}</text>'
        )

    def _append_panel(
        panel_x: int,
        title: str,
        subtitle: str,
        specs: list[list[dict[str, Any]]],
        lane_rect: tuple[int, int, int, int] | None = None,
    ) -> None:
        parts.append(
            f'<rect x="{panel_x}" y="{_PANEL_Y}" width="{_PANEL_W}" height="{_PANEL_H}" '
            f'rx="12" fill="{PANEL_BG}" stroke="{PANEL_BORDER}" stroke-width="1.5"/>'
        )
        parts.append(
            f'<text x="{panel_x + 24}" y="{_PANEL_Y + 30}" fill="{TEXT_PRIMARY}" '
            f'font-family="{font_sans}" font-size="16" font-weight="700">{_svg_text(title)}</text>'
        )
        parts.append(
            f'<text x="{panel_x + _PANEL_W - 24}" y="{_PANEL_Y + 30}" text-anchor="end" fill="{TEXT_SECONDARY}" '
            f'font-family="{font_sans}" font-size="12" font-weight="600">{_svg_text(subtitle)}</text>'
        )

        if lane_rect is not None:
            lx, ly, lw, lh = lane_rect
            parts.append(
                f'<rect x="{lx}" y="{ly}" width="{lw}" height="{lh}" rx="10" '
                f'fill="#0F273B" stroke="{LANE_ACCENT}" stroke-width="1.6" stroke-opacity="0.8"/>'
            )

        grid_x0 = panel_x + _GRID_OFFSET_X
        grid_y0 = _PANEL_Y + _GRID_OFFSET_Y
        for y in range(5):
            for x in range(5):
                spec = specs[y][x]
                tx = grid_x0 + x * (_TILE_W + _TILE_GAP)
                ty = grid_y0 + y * (_TILE_H + _TILE_GAP)
                dash_attr = ' stroke-dasharray="6,4"' if spec["dashed"] else ""
                parts.append(
                    f'<rect x="{tx}" y="{ty}" width="{_TILE_W}" height="{_TILE_H}" rx="8" '
                    f'fill="{spec["bg"]}" stroke="{spec["border"]}" stroke-width="{spec["border_width"]}"{dash_attr}/>'
                )
                # Top-left plot ID
                parts.append(
                    f'<text x="{tx + 8}" y="{ty + 17}" fill="{spec["id_color"]}" '
                    f'font-family="{font_mono}" font-size="11" font-weight="700">#{spec["plot_id"]}</text>'
                )

                # Top-right badge & spray dot
                badge_w = 0
                if spec["badge_text"]:
                    btxt = spec["badge_text"]
                    badge_w = max(24, len(btxt) * 7 + 10)
                    bx = tx + _TILE_W - 6 - badge_w
                    by = ty + 6
                    parts.append(
                        f'<rect x="{bx}" y="{by}" width="{badge_w}" height="16" rx="5" fill="{spec["badge_bg"]}"/>'
                    )
                    parts.append(
                        f'<text x="{bx + badge_w / 2:.1f}" y="{by + 11.5}" text-anchor="middle" '
                        f'fill="{spec["badge_fg"]}" font-family="{font_mono}" font-size="9.5" font-weight="700">'
                        f'{_svg_text(btxt)}</text>'
                    )
                if spec["spray_dot"]:
                    sx = (tx + _TILE_W - 12 - badge_w - 4) if badge_w else (tx + _TILE_W - 12)
                    sy = ty + 14
                    parts.append(f'<circle cx="{sx}" cy="{sy}" r="4.5" fill="{SPRAY_DOT}"/>')

                # Centered main label (1 or 2 lines)
                lines = spec["main_lines"]
                cx = tx + _TILE_W / 2
                if len(lines) == 1:
                    parts.append(
                        f'<text x="{cx:.1f}" y="{ty + 46}" text-anchor="middle" fill="{spec["main_color"]}" '
                        f'font-family="{font_sans}" font-size="12.5" font-weight="700">{_svg_text(lines[0])}</text>'
                    )
                else:
                    parts.append(
                        f'<text x="{cx:.1f}" y="{ty + 39}" text-anchor="middle" fill="{spec["main_color"]}" '
                        f'font-family="{font_sans}" font-size="11.5" font-weight="700">{_svg_text(lines[0])}</text>'
                    )
                    parts.append(
                        f'<text x="{cx:.1f}" y="{ty + 53}" text-anchor="middle" fill="{spec["main_color"]}" '
                        f'font-family="{font_sans}" font-size="11.5" font-weight="700">{_svg_text(lines[1])}</text>'
                    )

                if spec["sub_label"]:
                    parts.append(
                        f'<text x="{cx:.1f}" y="{ty + 70}" text-anchor="middle" fill="{spec["sub_color"]}" '
                        f'font-family="{font_sans}" font-size="10" font-weight="600">{_svg_text(spec["sub_label"])}</text>'
                    )

    _append_panel(
        _LEFT_PANEL_X,
        "Current Garden (Live Mod + API)",
        vm["cur_meta"],
        vm["cur_specs"],
        lane_rect=None,
    )
    _append_panel(
        _RIGHT_PANEL_X,
        "Recommended Plan",
        vm["lane_summary"],
        vm["rec_specs"],
        lane_rect=_lane_highlight_rect(vm["lane"]),
    )

    # Bottom Legend & Action Strip
    parts.append(
        f'<rect x="{_MARGIN_X}" y="{_FOOTER_Y}" width="{CANVAS_WIDTH - _MARGIN_X * 2}" height="{_FOOTER_H}" '
        f'rx="10" fill="{PANEL_BG}" stroke="{PANEL_BORDER}" stroke-width="1.5"/>'
    )

    lx = _MARGIN_X + 20
    ly = _FOOTER_Y + 12
    for label, fill_hex, border_hex, is_dashed in _legend_items():
        dash_attr = ' stroke-dasharray="3,2"' if is_dashed else ""
        parts.append(
            f'<rect x="{lx}" y="{ly}" width="13" height="13" rx="3" '
            f'fill="{fill_hex}" stroke="{border_hex}" stroke-width="1.8"{dash_attr}/>'
        )
        parts.append(
            f'<text x="{lx + 19}" y="{ly + 11}" fill="{TEXT_SECONDARY}" '
            f'font-family="{font_sans}" font-size="11.5" font-weight="600">{_svg_text(label)}</text>'
        )
        lx += 36 + len(label) * 7

    parts.append(
        f'<text x="{CANVAS_WIDTH - _MARGIN_X - 20}" y="{ly + 11}" text-anchor="end" fill="{TEXT_MUTED}" '
        f'font-family="{font_sans}" font-size="11">Cyan dot = Pest Spray active</text>'
    )

    for idx, line_txt in enumerate(vm["action_lines"][:2]):
        ay = _FOOTER_Y + 42 + idx * 18
        parts.append(
            f'<text x="{_MARGIN_X + 20}" y="{ay}" fill="{TEXT_PRIMARY if idx == 0 else TEXT_SECONDARY}" '
            f'font-family="{font_sans}" font-size="12" font-weight="{"600" if idx == 0 else "500"}">'
            f'• {_svg_text(line_txt)}</text>'
        )

    parts.append("</svg>")
    svg_str = "\n".join(parts)

    if out_path is not None:
        target = Path(out_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(svg_str, encoding="utf-8")

    return svg_str


def _load_pil_font(ImageFont_cls: Any, size: int, *, bold: bool = False, mono: bool = False) -> Any:
    if mono:
        candidates = (
            "C:/Windows/Fonts/consolab.ttf" if bold else "C:/Windows/Fonts/consola.ttf",
            "/System/Library/Fonts/Supplemental/Courier New Bold.ttf" if bold else "/System/Library/Fonts/Supplemental/Courier New.ttf",
            "/System/Library/Fonts/Menlo.ttc",
            "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
        )
    else:
        candidates = (
            "C:/Windows/Fonts/segoeuib.ttf" if bold else "C:/Windows/Fonts/segoeui.ttf",
            "C:/Windows/Fonts/arialbd.ttf" if bold else "C:/Windows/Fonts/arial.ttf",
            "/System/Library/Fonts/Supplemental/Arial Bold.ttf" if bold else "/System/Library/Fonts/Supplemental/Arial.ttf",
            "/System/Library/Fonts/Supplemental/Arial.ttf",
            "/System/Library/Fonts/Helvetica.ttc",
            "/Library/Fonts/Arial.ttf",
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
    dash = 7
    gap = 5
    # Top and bottom edges
    x = x0 + radius
    while x < x1 - radius:
        x_end = min(x + dash, x1 - radius)
        draw.line([(x, y0), (x_end, y0)], fill=outline, width=width)
        draw.line([(x, y1), (x_end, y1)], fill=outline, width=width)
        x += dash + gap
    # Left and right edges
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


def render_garden_grid_png(plan_res: dict[str, Any], out_path: Path) -> Path:
    """Render side-by-side 5x5 Garden Plot Grid as crisp 1280x680 PNG via optional Pillow."""
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError as exc:
        raise RuntimeError(
            "Pillow is not installed; pass a .svg path to --render for zero-dependency vector output."
        ) from exc

    vm = _collect_plan_view_model(plan_res)
    img = Image.new("RGB", (CANVAS_WIDTH, CANVAS_HEIGHT), _hex_to_rgb(BG_COLOR))
    draw = ImageDraw.Draw(img)

    f_title = _load_pil_font(ImageFont, 21, bold=True)
    f_panel = _load_pil_font(ImageFont, 16, bold=True)
    f_meta = _load_pil_font(ImageFont, 13, bold=True)
    f_sub = _load_pil_font(ImageFont, 12, bold=True)
    f_tile_lg = _load_pil_font(ImageFont, 12, bold=True)
    f_tile_md = _load_pil_font(ImageFont, 11, bold=True)
    f_tile_sm = _load_pil_font(ImageFont, 10, bold=True)
    f_mono_id = _load_pil_font(ImageFont, 11, bold=True, mono=True)
    f_mono_badge = _load_pil_font(ImageFont, 10, bold=True, mono=True)
    f_action = _load_pil_font(ImageFont, 12, bold=False)

    # Header card
    draw.rounded_rectangle(
        [_MARGIN_X, _HEADER_Y, CANVAS_WIDTH - _MARGIN_X, _HEADER_Y + _HEADER_H],
        radius=10,
        fill=PANEL_BG,
        outline=PANEL_BORDER,
        width=2,
    )
    draw.text((_MARGIN_X + 20, _HEADER_Y + 15), "Garden 5×5 Plot Map", font=f_title, fill=TEXT_PRIMARY)
    meta_str = f"{vm['mode_text']}  ·  Garden Lv {vm['level']}  ·  Unlocked {vm['unlocked']}/{vm['total_plots']}"
    draw.text((_MARGIN_X + 258, _HEADER_Y + 20), meta_str, font=f_meta, fill=TEXT_SECONDARY)

    stage_lbl = vm["stage_text"]
    s_bbox = draw.textbbox((0, 0), stage_lbl, font=f_sub)
    stage_w = max(180, (s_bbox[2] - s_bbox[0]) + 28)
    stage_x = CANVAS_WIDTH - _MARGIN_X - 16 - stage_w
    draw.rounded_rectangle(
        [stage_x, _HEADER_Y + 14, stage_x + stage_w, _HEADER_Y + 44],
        radius=8,
        fill="#192942",
        outline="#3B82F6",
        width=1,
    )
    _draw_centered_text(draw, stage_x + stage_w / 2, _HEADER_Y + 29, stage_lbl, f_sub, "#93C5FD")

    if vm["total_pests"] > 0:
        pest_lbl = f"PESTS x{vm['total_pests']}"
        p_bbox = draw.textbbox((0, 0), pest_lbl, font=f_mono_id)
        pest_w = max(92, (p_bbox[2] - p_bbox[0]) + 24)
        pest_x = stage_x - pest_w - 10
        draw.rounded_rectangle(
            [pest_x, _HEADER_Y + 14, pest_x + pest_w, _HEADER_Y + 44],
            radius=8,
            fill="#3D151D",
            outline=PEST_BORDER,
            width=2,
        )
        _draw_centered_text(draw, pest_x + pest_w / 2, _HEADER_Y + 29, pest_lbl, f_mono_id, "#FFD6DA")

    def _draw_panel(
        panel_x: int,
        title: str,
        subtitle: str,
        specs: list[list[dict[str, Any]]],
        lane_rect: tuple[int, int, int, int] | None = None,
    ) -> None:
        draw.rounded_rectangle(
            [panel_x, _PANEL_Y, panel_x + _PANEL_W, _PANEL_Y + _PANEL_H],
            radius=12,
            fill=PANEL_BG,
            outline=PANEL_BORDER,
            width=2,
        )
        draw.text((panel_x + 24, _PANEL_Y + 14), title, font=f_panel, fill=TEXT_PRIMARY)
        sub_box = draw.textbbox((0, 0), subtitle, font=f_sub)
        sub_w = sub_box[2] - sub_box[0]
        draw.text((panel_x + _PANEL_W - 24 - sub_w, _PANEL_Y + 17), subtitle, font=f_sub, fill=TEXT_SECONDARY)

        if lane_rect is not None:
            lx, ly, lw, lh = lane_rect
            draw.rounded_rectangle(
                [lx, ly, lx + lw, ly + lh],
                radius=10,
                fill="#0F273B",
                outline=LANE_ACCENT,
                width=2,
            )

        grid_x0 = panel_x + _GRID_OFFSET_X
        grid_y0 = _PANEL_Y + _GRID_OFFSET_Y
        for y in range(5):
            for x in range(5):
                spec = specs[y][x]
                tx = grid_x0 + x * (_TILE_W + _TILE_GAP)
                ty = grid_y0 + y * (_TILE_H + _TILE_GAP)
                b_width = max(1, round(spec["border_width"]))
                if spec["dashed"]:
                    _draw_dashed_rounded_rect(
                        draw,
                        (tx, ty, tx + _TILE_W, ty + _TILE_H),
                        radius=8,
                        fill=spec["bg"],
                        outline=spec["border"],
                        width=b_width,
                    )
                else:
                    draw.rounded_rectangle(
                        [tx, ty, tx + _TILE_W, ty + _TILE_H],
                        radius=8,
                        fill=spec["bg"],
                        outline=spec["border"],
                        width=b_width,
                    )

                draw.text((tx + 8, ty + 6), f"#{spec['plot_id']}", font=f_mono_id, fill=spec["id_color"])

                badge_w = 0
                if spec["badge_text"]:
                    btxt = spec["badge_text"]
                    bb = draw.textbbox((0, 0), btxt, font=f_mono_badge)
                    badge_w = max(24, (bb[2] - bb[0]) + 10)
                    bx = tx + _TILE_W - 6 - badge_w
                    by = ty + 6
                    draw.rounded_rectangle(
                        [bx, by, bx + badge_w, by + 16],
                        radius=5,
                        fill=spec["badge_bg"],
                    )
                    _draw_centered_text(draw, bx + badge_w / 2, by + 8, btxt, f_mono_badge, spec["badge_fg"])

                if spec["spray_dot"]:
                    sx = (tx + _TILE_W - 12 - badge_w - 4) if badge_w else (tx + _TILE_W - 12)
                    sy = ty + 14
                    draw.ellipse([sx - 4, sy - 4, sx + 4, sy + 4], fill=SPRAY_DOT)

                lines = spec["main_lines"]
                cx = tx + _TILE_W / 2
                if len(lines) == 1:
                    _draw_centered_text(draw, cx, ty + 41, lines[0], f_tile_lg, spec["main_color"])
                else:
                    _draw_centered_text(draw, cx, ty + 34, lines[0], f_tile_md, spec["main_color"])
                    _draw_centered_text(draw, cx, ty + 48, lines[1], f_tile_md, spec["main_color"])

                if spec["sub_label"]:
                    _draw_centered_text(draw, cx, ty + 66, spec["sub_label"], f_tile_sm, spec["sub_color"])

    _draw_panel(
        _LEFT_PANEL_X,
        "Current Garden (Live Mod + API)",
        vm["cur_meta"],
        vm["cur_specs"],
        lane_rect=None,
    )
    _draw_panel(
        _RIGHT_PANEL_X,
        "Recommended Plan",
        vm["lane_summary"],
        vm["rec_specs"],
        lane_rect=_lane_highlight_rect(vm["lane"]),
    )

    # Bottom Legend & Action Strip
    draw.rounded_rectangle(
        [_MARGIN_X, _FOOTER_Y, CANVAS_WIDTH - _MARGIN_X, _FOOTER_Y + _FOOTER_H],
        radius=10,
        fill=PANEL_BG,
        outline=PANEL_BORDER,
        width=2,
    )

    lx = _MARGIN_X + 20
    ly = _FOOTER_Y + 11
    for label, fill_hex, border_hex, is_dashed in _legend_items():
        if is_dashed:
            _draw_dashed_rounded_rect(
                draw,
                (lx, ly, lx + 13, ly + 13),
                radius=3,
                fill=fill_hex,
                outline=border_hex,
                width=2,
            )
        else:
            draw.rounded_rectangle(
                [lx, ly, lx + 13, ly + 13],
                radius=3,
                fill=fill_hex,
                outline=border_hex,
                width=2,
            )
        draw.text((lx + 19, ly - 1), label, font=f_sub, fill=TEXT_SECONDARY)
        lb = draw.textbbox((0, 0), label, font=f_sub)
        lx += 36 + (lb[2] - lb[0])

    note_str = "Cyan dot = Pest Spray active"
    nb = draw.textbbox((0, 0), note_str, font=f_action)
    draw.text((CANVAS_WIDTH - _MARGIN_X - 20 - (nb[2] - nb[0]), ly), note_str, font=f_action, fill=TEXT_MUTED)

    for idx, line_txt in enumerate(vm["action_lines"][:2]):
        ay = _FOOTER_Y + 31 + idx * 17
        font_use = f_sub if idx == 0 else f_action
        color_use = TEXT_PRIMARY if idx == 0 else TEXT_SECONDARY
        draw.text((_MARGIN_X + 20, ay), f"• {line_txt}", font=font_use, fill=color_use)

    target = Path(out_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    img.save(target, format="PNG")
    return target


def render_garden_grid(
    plan_res: dict[str, Any],
    out_path: Path | str | None = None,
    *,
    fallback_to_svg: bool = False,
) -> dict[str, Any]:
    """Render 5x5 Garden Plot Grid to PNG or SVG; defaults to PNG if Pillow available else SVG."""
    pil_ok = _has_pillow()
    if out_path is None or str(out_path).strip().lower() in ("", "auto"):
        ext = ".png" if pil_ok else ".svg"
        target = Path(sb_prices.CACHE_DIR) / f"garden_plots{ext}"
    else:
        target = Path(out_path)
        if not target.suffix:
            target = target.with_suffix(".png" if pil_ok else ".svg")

    suffix = target.suffix.lower()
    if suffix == ".svg":
        render_garden_grid_svg(plan_res, out_path=target)
        fmt = "svg"
    elif suffix == ".png":
        if not pil_ok and fallback_to_svg:
            target = target.with_suffix(".svg")
            render_garden_grid_svg(plan_res, out_path=target)
            fmt = "svg"
        else:
            render_garden_grid_png(plan_res, target)
            fmt = "png"
    else:
        raise ValueError(f"Unsupported render output format {target.suffix!r}; use .png or .svg.")

    return {
        "path": str(target),
        "format": fmt,
        "width": CANVAS_WIDTH,
        "height": CANVAS_HEIGHT,
    }
