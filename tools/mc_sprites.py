#!/usr/bin/env python3
"""Read-only official Minecraft JAR & Hypixel neurepo sprite/font loader (stdlib + lazy PIL)."""

from __future__ import annotations

import base64
import io
import json
import math
import os
from pathlib import Path
import re
import tempfile
from typing import Any
import urllib.error
import urllib.parse
import urllib.request
import zipfile

SPRITE_CACHE_DIR = Path(__file__).resolve().parent / ".cache" / "mc_sprites"
_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
_TEXTURE_URL_PATH_RE = re.compile(r"^/texture/([0-9a-fA-F]{16,128})$")
_NBT_VALUE_RE = re.compile(r'Value\s*:\s*"([^"]+)"')
_VERSION_TOKEN_RE = re.compile(r"(\d+|[a-zA-Z]+)")
_HEX_COLOR_RE = re.compile(r"^#?[0-9a-fA-F]{6}$")

SOIL_TEXTURE_PATHS: dict[str, str] = {
    "locked": "assets/minecraft/textures/block/coarse_dirt.png",
    "farmland": "assets/minecraft/textures/block/farmland_moist.png",
    "sand": "assets/minecraft/textures/block/sand.png",
    "soul_sand": "assets/minecraft/textures/block/soul_sand.png",
    "mycelium": "assets/minecraft/textures/block/mycelium_top.png",
    "netherrack": "assets/minecraft/textures/block/netherrack.png",
    "end_stone": "assets/minecraft/textures/block/end_stone.png",
}

SOIL_SIDE_TEXTURE_PATHS: dict[str, str] = {
    "farmland": "assets/minecraft/textures/block/dirt.png",
    "mycelium": "assets/minecraft/textures/block/mycelium_side.png",
}

CROP_TEXTURE_PATHS: dict[str, str] = {
    "wheat": "assets/minecraft/textures/item/wheat.png",
    "potato": "assets/minecraft/textures/item/potato.png",
    "carrot": "assets/minecraft/textures/item/carrot.png",
    "pumpkin": "assets/minecraft/textures/block/pumpkin_side.png",
    "melon": "assets/minecraft/textures/item/melon_slice.png",
    "cocoa_beans": "assets/minecraft/textures/item/cocoa_beans.png",
    "sugar_cane": "assets/minecraft/textures/item/sugar_cane.png",
    "cactus": "assets/minecraft/textures/block/cactus_side.png",
    "nether_wart": "assets/minecraft/textures/item/nether_wart.png",
    "red_mushroom": "assets/minecraft/textures/block/red_mushroom.png",
    "brown_mushroom": "assets/minecraft/textures/block/brown_mushroom.png",
    "sunflower": "assets/minecraft/textures/block/sunflower_front.png",
    "moonflower": "assets/minecraft/textures/block/blue_orchid.png",
    "wild_rose": "assets/minecraft/textures/block/rose_bush_top.png",
    "fire": "assets/minecraft/textures/block/fire_0.png",
    "dead_plant": "assets/minecraft/textures/block/dead_bush.png",
    "ethereal_vine": "assets/minecraft/textures/block/vine.png",
}

BLOCK_3D_TEXTURE_PAIRS: dict[str, tuple[str, str]] = {
    "pumpkin": (
        "assets/minecraft/textures/block/pumpkin_top.png",
        "assets/minecraft/textures/block/pumpkin_side.png",
    ),
    "cactus": (
        "assets/minecraft/textures/block/cactus_top.png",
        "assets/minecraft/textures/block/cactus_side.png",
    ),
}

_GLYPH_FALLBACK_MAP: dict[str, str] = {
    "\u00d7": "x",  # ×
    "\u2192": "->",  # →
    "\u2191": "^",  # ↑
    "\u2605": "*",  # ★
    "\u2713": "+",  # ✓
    "\u2026": "...",  # …
    "\u00b7": "|",  # ·
    "\u2022": "-",  # •
    "\u2014": "-",  # —
    "\u2013": "-",  # –
}


def _version_sort_key(path: Path) -> tuple[tuple[int, int | str], ...]:
    tokens = _VERSION_TOKEN_RE.findall(f"{path.parent.name}.{path.stem}")
    out: list[tuple[int, int | str]] = []
    for tok in tokens:
        if tok.isdigit():
            out.append((1, int(tok)))
        else:
            out.append((0, tok.lower()))
    return tuple(out)


def find_minecraft_jar(mc_dir: Path | str | None) -> Path | None:
    """Locate the highest-version official Minecraft client .jar (strictly read-only)."""
    if not mc_dir:
        return None
    base = Path(mc_dir)
    search_dirs = (
        base.parent.parent / "meta" / "versions",
        base / "versions",
        base.parent / "versions",
    )
    candidates: list[Path] = []
    for root in search_dirs:
        try:
            if not root.is_dir():
                continue
            candidates.extend(root.rglob("*.jar"))
        except OSError:
            continue

    for jar_path in sorted(candidates, key=_version_sort_key, reverse=True):
        try:
            with zipfile.ZipFile(jar_path, "r") as zf:
                names = set(zf.namelist())
                if (
                    "assets/minecraft/textures/font/ascii.png" in names
                    or "assets/minecraft/textures/item/wheat.png" in names
                ):
                    return jar_path
        except (OSError, zipfile.BadZipFile):
            continue
    return None


def extract_mc_texture(jar_path: Path | None, internal_path: str) -> bytes | None:
    """Read PNG/asset bytes from a Minecraft client .jar without modifying disk."""
    if jar_path is None or not internal_path:
        return None
    try:
        with zipfile.ZipFile(jar_path, "r") as zf:
            return zf.read(internal_path)
    except (OSError, zipfile.BadZipFile, KeyError):
        return None


def _normalize_skull_url(raw_url: str | None) -> str | None:
    if not raw_url or not isinstance(raw_url, str):
        return None
    parsed = urllib.parse.urlparse(raw_url.strip())
    if parsed.scheme not in ("http", "https"):
        return None
    if (parsed.hostname or "").lower() != "textures.minecraft.net":
        return None
    match = _TEXTURE_URL_PATH_RE.match(parsed.path or "")
    if not match:
        return None
    return f"https://textures.minecraft.net/texture/{match.group(1).lower()}"


def _extract_value_b64_from_nbttag(nbttag: Any) -> str | None:
    if isinstance(nbttag, str):
        m = _NBT_VALUE_RE.search(nbttag)
        return m.group(1) if m else None
    if isinstance(nbttag, dict):
        skull_owner = nbttag.get("SkullOwner")
        if isinstance(skull_owner, dict):
            props = skull_owner.get("Properties")
            if isinstance(props, dict):
                textures = props.get("textures")
                if isinstance(textures, list) and textures:
                    first = textures[0]
                    if isinstance(first, dict) and isinstance(first.get("Value"), str):
                        return first["Value"]
    return None


def find_neurepo_skull_url(mc_dir: Path | str | None, item_id: str) -> str | None:
    """Resolve an official textures.minecraft.net skin URL from local neurepo/skyblocker item JSON."""
    if not mc_dir or not item_id:
        return None
    clean_id = str(item_id).strip().upper()
    if not clean_id or "/" in clean_id or "\\" in clean_id or ".." in clean_id:
        return None

    base = Path(mc_dir)
    candidates: list[Path] = [
        base / "skyhanni" / "neurepo" / "items" / f"{clean_id}.json",
        base / "config" / "skyblocker" / "item-repo" / "items" / f"{clean_id}.json",
        base / "config" / "meowdding-repo-cache" / "items" / f"{clean_id}.json",
    ]
    meow_dir = base / "config" / "meowdding-repo-cache"
    try:
        if meow_dir.is_dir():
            for child in meow_dir.iterdir():
                if child.is_dir():
                    candidates.append(child / "items" / f"{clean_id}.json")
    except OSError:
        pass

    for item_path in candidates:
        try:
            if not item_path.is_file():
                continue
            data = json.loads(item_path.read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError):
            continue
        b64 = _extract_value_b64_from_nbttag(data.get("nbttag"))
        if not b64:
            continue
        try:
            padded = b64 + "=" * (-len(b64) % 4)
            decoded = json.loads(base64.b64decode(padded).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            continue
        raw_url = (
            decoded.get("textures", {}).get("SKIN", {}).get("url")
            if isinstance(decoded, dict)
            else None
        )
        normalized = _normalize_skull_url(raw_url)
        if normalized:
            return normalized
    return None


def fetch_or_load_skull_skin(
    url: str,
    *,
    cache_dir: Path = SPRITE_CACHE_DIR,
    allow_network: bool = False,
) -> bytes | None:
    """Load Mojang skull PNG from cache, optionally fetching from textures.minecraft.net."""
    normalized = _normalize_skull_url(url)
    if not normalized:
        return None
    tex_hash = normalized.rsplit("/", 1)[-1]
    cache_file = Path(cache_dir) / f"{tex_hash}.png"
    try:
        if cache_file.is_file():
            cached = cache_file.read_bytes()
            if cached.startswith(_PNG_MAGIC):
                return cached
    except OSError:
        pass

    if not allow_network:
        return None

    req = urllib.request.Request(
        normalized,
        headers={"User-Agent": "skyblock-agent/0.5.2"},
    )
    try:
        with urllib.request.urlopen(req, timeout=6) as resp:
            payload = resp.read()
    except (OSError, urllib.error.URLError, ValueError):
        return None

    if not isinstance(payload, (bytes, bytearray)) or not payload.startswith(_PNG_MAGIC):
        return None

    try:
        Path(cache_dir).mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(prefix=f"{tex_hash[:12]}_", suffix=".tmp", dir=str(cache_dir))
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(payload)
            os.replace(tmp_name, cache_file)
        except OSError:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
    except OSError:
        pass
    return bytes(payload)


def _scale_shade_rgba(px: tuple[int, int, int, int], factor: float) -> tuple[int, int, int, int]:
    r, g, b, a = px
    return (
        max(0, min(255, round(r * factor))),
        max(0, min(255, round(g * factor))),
        max(0, min(255, round(b * factor))),
        a,
    )


def _project_iso_cube(top_img: Any, front_img: Any, right_img: Any, size: int) -> Any:
    """Project three square RGBA faces onto an isometric cube using exact point sampling."""
    from PIL import Image

    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    top_rgba = top_img.convert("RGBA")
    front_rgba = front_img.convert("RGBA")
    right_rgba = right_img.convert("RGBA")

    tw, th = top_rgba.size
    fw, fh = front_rgba.size
    rw, rh = right_rgba.size
    top_px = top_rgba.load()
    front_px = front_rgba.load()
    right_px = right_rgba.load()
    out_px = out.load()

    # 2:1 dimetric pixel-art cube proportions centered in (size x size)
    cx = size * 0.5
    dx = size * 0.43
    dy = dx * 0.5
    side_h = size * 0.49
    total_h = 2.0 * dy + side_h
    top_y = (size - total_h) * 0.5
    cy = top_y + 2.0 * dy  # Front-top center vertex

    for py in range(size):
        y = py + 0.5
        for px in range(size):
            x = px + 0.5
            # 1. Top diamond face: Top=(cx, cy-2dy), RightTop=(cx+dx, cy-dy), LeftTop=(cx-dx, cy-dy), Center=(cx, cy)
            # Solving P(u,v) = Top + u*(dx, dy) + v*(-dx, dy) -> u - v = (x-cx)/dx, u + v = (y - (cy-2dy))/dy
            a_x = (x - cx) / dx
            b_y = (y - (cy - 2.0 * dy)) / dy
            u_top = 0.5 * (a_x + b_y)
            v_top = 0.5 * (b_y - a_x)
            if 0.0 <= u_top < 1.0 and 0.0 <= v_top < 1.0:
                tx = min(tw - 1, max(0, int(u_top * tw)))
                ty = min(th - 1, max(0, int(v_top * th)))
                rgba = top_px[tx, ty]
                if rgba[3] > 0:
                    out_px[px, py] = _scale_shade_rgba(rgba, 1.0)
                    continue

            # 2. Left/Front face: LeftTop=(cx-dx, cy-dy) -> Center=(cx, cy), vertical down side_h
            u_front = (x - (cx - dx)) / dx
            if 0.0 <= u_front < 1.0:
                y_top_front = (cy - dy) + u_front * dy
                v_front = (y - y_top_front) / side_h
                if 0.0 <= v_front < 1.0:
                    fx = min(fw - 1, max(0, int(u_front * fw)))
                    fy = min(fh - 1, max(0, int(v_front * fh)))
                    rgba = front_px[fx, fy]
                    if rgba[3] > 0:
                        out_px[px, py] = _scale_shade_rgba(rgba, 0.84)
                        continue

            # 3. Right face: Center=(cx, cy) -> RightTop=(cx+dx, cy-dy), vertical down side_h
            u_right = (x - cx) / dx
            if 0.0 <= u_right < 1.0:
                y_top_right = cy - u_right * dy
                v_right = (y - y_top_right) / side_h
                if 0.0 <= v_right < 1.0:
                    rx_i = min(rw - 1, max(0, int(u_right * rw)))
                    ry_i = min(rh - 1, max(0, int(v_right * rh)))
                    rgba = right_px[rx_i, ry_i]
                    if rgba[3] > 0:
                        out_px[px, py] = _scale_shade_rgba(rgba, 0.66)
    return out


def render_mc_skull_iso(skin_bytes: bytes, size: int = 36) -> Any | None:
    """Render an official Minecraft 64x64 player-head skin as a crisp 3D isometric cube."""
    if not skin_bytes or size <= 0:
        return None
    try:
        from PIL import Image
    except ImportError:
        return None

    try:
        skin = Image.open(io.BytesIO(skin_bytes)).convert("RGBA")
    except (OSError, ValueError):
        return None

    if skin.width < 64 or skin.height < 32:
        return None

    u = max(1, skin.width // 64)
    head_top = skin.crop((8 * u, 0 * u, 16 * u, 8 * u))
    head_front = skin.crop((8 * u, 8 * u, 16 * u, 16 * u))
    head_right = skin.crop((16 * u, 8 * u, 24 * u, 16 * u))

    if skin.height >= 64 * u:
        hat_top = skin.crop((40 * u, 0 * u, 48 * u, 8 * u))
        hat_front = skin.crop((40 * u, 8 * u, 48 * u, 16 * u))
        hat_right = skin.crop((48 * u, 8 * u, 56 * u, 16 * u))
        head_top = Image.alpha_composite(head_top, hat_top)
        head_front = Image.alpha_composite(head_front, hat_front)
        head_right = Image.alpha_composite(head_right, hat_right)

    return _project_iso_cube(head_top, head_front, head_right, size)


def render_mc_block_iso(top_bytes: bytes | None, side_bytes: bytes, size: int = 36) -> Any | None:
    """Render a Minecraft block texture pair (top + side) as a crisp 3D isometric cube."""
    if not side_bytes or size <= 0:
        return None
    try:
        from PIL import Image
    except ImportError:
        return None

    try:
        side_img = Image.open(io.BytesIO(side_bytes)).convert("RGBA")
        if side_img.height > side_img.width:
            side_img = side_img.crop((0, 0, side_img.width, side_img.width))
        if top_bytes:
            top_img = Image.open(io.BytesIO(top_bytes)).convert("RGBA")
            if top_img.height > top_img.width:
                top_img = top_img.crop((0, 0, top_img.width, top_img.width))
        else:
            top_img = side_img
    except (OSError, ValueError):
        return None

    return _project_iso_cube(top_img, side_img, side_img, size)


def render_mc_item_sprite(
    png_bytes: bytes,
    size: int = 36,
    *,
    tint_rgb: tuple[int, int, int] | None = None,
    crop_top_square: bool = False,
) -> Any | None:
    """Load a vanilla 16x16 item/block sprite and scale cleanly with Image.NEAREST."""
    if not png_bytes or size <= 0:
        return None
    try:
        from PIL import Image
    except ImportError:
        return None

    try:
        img = Image.open(io.BytesIO(png_bytes)).convert("RGBA")
    except (OSError, ValueError):
        return None

    if crop_top_square or img.height > img.width:
        img = img.crop((0, 0, img.width, img.width))

    if tint_rgb is not None:
        tr, tg, tb = tint_rgb
        px = img.load()
        for y in range(img.height):
            for x in range(img.width):
                r, g, b, a = px[x, y]
                if a > 0:
                    px[x, y] = (
                        (r * tr) // 255,
                        (g * tg) // 255,
                        (b * tb) // 255,
                        a,
                    )

    return img.resize((size, size), Image.Resampling.NEAREST)


def add_pixel_drop_shadow(sprite_rgba: Any, *, offset: int = 2, alpha: int = 185) -> Any:
    """Return a copy of sprite_rgba composited with a crisp offset pixel drop shadow."""
    from PIL import Image

    w, h = sprite_rgba.size
    canvas = Image.new("RGBA", (w + offset, h + offset), (0, 0, 0, 0))
    alpha_mask = sprite_rgba.getchannel("A")
    shadow_alpha = alpha_mask.point(lambda a: (a * alpha) // 255)
    shadow = Image.new("RGBA", (w, h), (0, 0, 0, 255))
    shadow.putalpha(shadow_alpha)
    canvas.alpha_composite(shadow, (offset, offset))
    canvas.alpha_composite(sprite_rgba, (0, 0))
    return canvas


def image_to_png_bytes(img: Any) -> bytes:
    """Encode a PIL Image as PNG bytes."""
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _parse_color_rgb(color: tuple[int, int, int] | str) -> tuple[int, int, int]:
    if isinstance(color, tuple) and len(color) >= 3:
        return (int(color[0]), int(color[1]), int(color[2]))
    if isinstance(color, str) and _HEX_COLOR_RE.match(color.strip()):
        h = color.strip().lstrip("#")
        return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
    return (255, 255, 255)


def _normalize_pixel_text(text: str) -> str:
    out: list[str] = []
    for ch in text:
        if ch in _GLYPH_FALLBACK_MAP:
            out.append(_GLYPH_FALLBACK_MAP[ch])
        elif 32 <= ord(ch) <= 126:
            out.append(ch)
        else:
            out.append("?")
    return "".join(out)


class MinecraftPixelFont:
    """Proportional bitmap renderer using Minecraft's official ascii.png (with PIL fallback)."""

    def __init__(self, ascii_png_bytes: bytes | None = None) -> None:
        self._cell: int = 8
        self._space_adv: int = 4
        self._glyphs: dict[int, tuple[Any, int]] = {}
        self._pil_available = False
        self._fallback_fonts: dict[int, Any] = {}

        try:
            from PIL import Image, ImageDraw, ImageFont  # noqa: F401
            self._pil_available = True
        except ImportError:
            return

        if not ascii_png_bytes:
            return

        try:
            from PIL import Image

            sheet = Image.open(io.BytesIO(ascii_png_bytes)).convert("RGBA")
        except (OSError, ValueError):
            return

        if sheet.width < 128 or sheet.height < 128:
            return

        cell = max(1, sheet.width // 16)
        self._cell = cell
        self._space_adv = max(2, cell // 2)
        alpha_band = sheet.getchannel("A")

        for code in range(33, 127):
            col = code % 16
            row = code // 16
            x0 = col * cell
            y0 = row * cell
            glyph_alpha = alpha_band.crop((x0, y0, x0 + cell, y0 + cell))
            g_px = glyph_alpha.load()
            min_x = cell
            max_x = -1
            for gx in range(cell):
                if any(g_px[gx, gy] > 16 for gy in range(cell)):
                    if gx < min_x:
                        min_x = gx
                    max_x = gx
            if max_x < min_x:
                continue
            cropped = glyph_alpha.crop((min_x, 0, max_x + 1, cell))
            advance = (max_x - min_x + 1) + 1
            self._glyphs[code] = (cropped, advance)

    @property
    def has_bitmap(self) -> bool:
        return bool(self._glyphs)

    def _get_fallback_font(self, scale: int) -> Any:
        from PIL import ImageFont

        px_size = max(10, int(round(scale * 7.5)))
        if px_size in self._fallback_fonts:
            return self._fallback_fonts[px_size]
        candidates = (
            "C:/Windows/Fonts/consolab.ttf",
            "C:/Windows/Fonts/consola.ttf",
            "/System/Library/Fonts/Menlo.ttc",
            "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
        )
        font_obj = None
        for path_str in candidates:
            if Path(path_str).is_file():
                try:
                    font_obj = ImageFont.truetype(path_str, size=px_size)
                    break
                except OSError:
                    continue
        if font_obj is None:
            try:
                font_obj = ImageFont.load_default(size=px_size)
            except TypeError:
                font_obj = ImageFont.load_default()
        self._fallback_fonts[px_size] = font_obj
        return font_obj

    def measure(self, text: str, scale: int = 2) -> tuple[int, int]:
        if not text:
            return (0, self._cell * scale)
        norm = _normalize_pixel_text(text)
        if self._glyphs:
            total_w = 0
            for ch in norm:
                code = ord(ch)
                if code == 32:
                    total_w += self._space_adv * scale
                elif code in self._glyphs:
                    total_w += self._glyphs[code][1] * scale
                else:
                    total_w += self._space_adv * scale
            if total_w > 0:
                total_w = max(0, total_w - scale)
            return (total_w, self._cell * scale)

        if not self._pil_available:
            return (len(norm) * 6 * scale, 8 * scale)

        from PIL import Image, ImageDraw

        tmp = Image.new("RGBA", (1, 1))
        draw = ImageDraw.Draw(tmp)
        font = self._get_fallback_font(scale)
        bbox = draw.textbbox((0, 0), norm, font=font)
        return (max(0, bbox[2] - bbox[0]), max(self._cell * scale, bbox[3] - bbox[1]))

    def draw(
        self,
        canvas_rgba: Any,
        xy: tuple[int, int],
        text: str,
        color_rgb: tuple[int, int, int] | str,
        scale: int = 2,
        shadow: bool = True,
    ) -> None:
        if not text or not self._pil_available:
            return
        from PIL import Image, ImageDraw

        norm = _normalize_pixel_text(text)
        r, g, b = _parse_color_rgb(color_rgb)
        sr, sg, sb = (r // 4, g // 4, b // 4)
        x0, y0 = int(round(xy[0])), int(round(xy[1]))

        if not self._glyphs:
            draw = ImageDraw.Draw(canvas_rgba)
            font = self._get_fallback_font(scale)
            if shadow:
                draw.text((x0 + scale, y0 + scale), norm, font=font, fill=(sr, sg, sb, 255))
            draw.text((x0, y0), norm, font=font, fill=(r, g, b, 255))
            return

        cx = x0
        for ch in norm:
            code = ord(ch)
            if code == 32 or code not in self._glyphs:
                cx += self._space_adv * scale
                continue
            alpha_mask, adv = self._glyphs[code]
            sw = alpha_mask.width * scale
            sh = alpha_mask.height * scale
            scaled_mask = alpha_mask.resize((sw, sh), Image.Resampling.NEAREST)
            if shadow:
                sh_tile = Image.new("RGBA", (sw, sh), (sr, sg, sb, 255))
                sh_tile.putalpha(scaled_mask)
                canvas_rgba.alpha_composite(sh_tile, (cx + scale, y0 + scale))
            fg_tile = Image.new("RGBA", (sw, sh), (r, g, b, 255))
            fg_tile.putalpha(scaled_mask)
            canvas_rgba.alpha_composite(fg_tile, (cx, y0))
            cx += adv * scale


def load_greenhouse_assets(
    plant_ids: set[str],
    *,
    mc_dir: Path | str | None = None,
    allow_network: bool = False,
) -> dict[str, Any]:
    """Load official JAR textures, Hypixel skull skins, and bitmap pixel font for one render pass."""
    assets: dict[str, Any] = {
        "pixel_font": MinecraftPixelFont(None),
        "soil_tiles": {},
        "soil_blocks": {},
        "crop_sprites": {},
        "crop_skins": {},
        "crop_blocks": {},
        "crop_items": {},
        "soil_b64": {},
        "soil_block_b64": {},
        "crop_b64": {},
        "greenhouse_icon": None,
        "greenhouse_icon_b64": None,
    }
    try:
        from PIL import Image  # noqa: F401
    except ImportError:
        return assets

    jar_path = find_minecraft_jar(mc_dir)
    if jar_path is not None:
        ascii_bytes = extract_mc_texture(jar_path, "assets/minecraft/textures/font/ascii.png")
        assets["pixel_font"] = MinecraftPixelFont(ascii_bytes)

        for soil_key, tex_path in SOIL_TEXTURE_PATHS.items():
            raw = extract_mc_texture(jar_path, tex_path)
            if raw:
                tile = render_mc_item_sprite(raw, 50)
                if tile is not None:
                    assets["soil_tiles"][soil_key] = tile
                    assets["soil_b64"][soil_key] = base64.b64encode(image_to_png_bytes(tile)).decode("ascii")

                if soil_key != "locked":
                    side_path = SOIL_SIDE_TEXTURE_PATHS.get(soil_key)
                    side_raw = extract_mc_texture(jar_path, side_path) if side_path else raw
                    blk = render_mc_block_iso(raw, side_raw or raw, 22)
                    if blk is not None:
                        assets["soil_blocks"][soil_key] = blk
                        assets["soil_block_b64"][soil_key] = base64.b64encode(image_to_png_bytes(blk)).decode("ascii")

        for pid in sorted(plant_ids):
            if pid in BLOCK_3D_TEXTURE_PAIRS:
                top_p, side_p = BLOCK_3D_TEXTURE_PAIRS[pid]
                side_b = extract_mc_texture(jar_path, side_p)
                top_b = extract_mc_texture(jar_path, top_p)
                if side_b:
                    assets["crop_blocks"][pid] = (top_b, side_b)
                    blk = render_mc_block_iso(top_b, side_b, 38)
                    if blk is not None:
                        assets["crop_sprites"][pid] = blk
                        assets["crop_b64"][pid] = base64.b64encode(image_to_png_bytes(blk)).decode("ascii")
                continue

            if pid in CROP_TEXTURE_PATHS:
                raw = extract_mc_texture(jar_path, CROP_TEXTURE_PATHS[pid])
                if raw:
                    assets["crop_items"][pid] = raw
                    tint = (92, 214, 148) if pid == "ethereal_vine" else None
                    spr = render_mc_item_sprite(
                        raw,
                        36,
                        tint_rgb=tint,
                        crop_top_square=(pid == "fire"),
                    )
                    if spr is not None:
                        assets["crop_sprites"][pid] = spr
                        assets["crop_b64"][pid] = base64.b64encode(image_to_png_bytes(spr)).decode("ascii")

    # Resolve Hypixel neurepo Mojang skull skins (40 mutations + fermento + greenhouse header)
    skull_targets = set(plant_ids) | {"greenhouse"}
    for pid in sorted(skull_targets):
        if pid in assets["crop_sprites"]:
            continue
        if pid in CROP_TEXTURE_PATHS and pid != "fermento":
            continue
        url = find_neurepo_skull_url(mc_dir, pid.upper())
        if not url:
            continue
        skin_bytes = fetch_or_load_skull_skin(url, allow_network=allow_network)
        if not skin_bytes:
            continue
        iso_size = 28 if pid == "greenhouse" else 38
        skull_img = render_mc_skull_iso(skin_bytes, size=iso_size)
        if skull_img is None:
            continue
        b64 = base64.b64encode(image_to_png_bytes(skull_img)).decode("ascii")
        if pid == "greenhouse":
            assets["greenhouse_icon"] = skull_img
            assets["greenhouse_icon_b64"] = b64
        else:
            assets["crop_skins"][pid] = skin_bytes
            assets["crop_sprites"][pid] = skull_img
            assets["crop_b64"][pid] = b64

    return assets


def get_sized_crop_sprite(assets: dict[str, Any], plant_id: str, size: int) -> Any | None:
    """Return a crisp pixel-art sprite for plant_id rendered natively at size x size."""
    if plant_id in assets.get("crop_skins", {}):
        return render_mc_skull_iso(assets["crop_skins"][plant_id], size=size)
    if plant_id in assets.get("crop_blocks", {}):
        top_b, side_b = assets["crop_blocks"][plant_id]
        return render_mc_block_iso(top_b, side_b, size=size)
    if plant_id in assets.get("crop_items", {}):
        tint = (92, 214, 148) if plant_id == "ethereal_vine" else None
        return render_mc_item_sprite(
            assets["crop_items"][plant_id],
            size=size,
            tint_rgb=tint,
            crop_top_square=(plant_id == "fire"),
        )
    base_spr = assets.get("crop_sprites", {}).get(plant_id)
    if base_spr is None:
        return None
    if base_spr.size == (size, size):
        return base_spr
    from PIL import Image

    return base_spr.resize((size, size), Image.Resampling.NEAREST)
