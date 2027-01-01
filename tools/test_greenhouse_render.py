#!/usr/bin/env python3
"""Offline unit tests for tools/mc_sprites.py and tools/sb_greenhouse_render.py (Task 6)."""

import base64
import builtins
import io
import json
from pathlib import Path
import shutil
import struct
import sys
import unittest
from unittest import mock
import xml.etree.ElementTree as ET
import zipfile

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import sb_greenhouse  # noqa: E402
import sb_prices  # noqa: E402


def _make_synthetic_skin_png() -> bytes:
    from PIL import Image

    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    # Head top (8,0)-(16,8), front (8,8)-(16,16), right (16,8)-(24,16)
    for y in range(0, 8):
        for x in range(8, 16):
            img.putpixel((x, y), (90, 210, 110, 255))
    for y in range(8, 16):
        for x in range(8, 16):
            img.putpixel((x, y), (60, 170, 80, 255))
    for y in range(8, 16):
        for x in range(16, 24):
            img.putpixel((x, y), (40, 130, 60, 255))
    # Hat overlay center pixels on front (40,8)-(48,16)
    for y in range(10, 14):
        for x in range(42, 46):
            img.putpixel((x, y), (255, 215, 0, 255))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _make_synthetic_ascii_png() -> bytes:
    from PIL import Image

    img = Image.new("RGBA", (128, 128), (0, 0, 0, 0))
    # Draw crisp non-empty 5x7 blocks for printable ASCII 33..126
    for code in range(33, 127):
        col = code % 16
        row = code // 16
        x0 = col * 8
        y0 = row * 8
        for dy in range(1, 7):
            for dx in range(1, 6):
                if (dx + dy + code) % 2 == 0:
                    img.putpixel((x0 + dx, y0 + dy), (255, 255, 255, 255))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _make_solid_16x16_png(rgba: tuple[int, int, int, int]) -> bytes:
    from PIL import Image

    img = Image.new("RGBA", (16, 16), rgba)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


class TestMcSprites(unittest.TestCase):
    def setUp(self):
        self.root = TOOLS_DIR / "_tmp_test_mc_sprites"
        shutil.rmtree(self.root, ignore_errors=True)
        self.root.mkdir(parents=True, exist_ok=True)

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_render_mc_skull_iso_and_block_iso(self):
        import mc_sprites

        skin_bytes = _make_synthetic_skin_png()
        iso = mc_sprites.render_mc_skull_iso(skin_bytes, size=36)
        self.assertIsNotNone(iso)
        self.assertEqual(iso.size, (36, 36))
        self.assertEqual(iso.mode, "RGBA")
        # Has both opaque head pixels and transparent corners
        self.assertEqual(iso.getpixel((0, 0))[3], 0)
        self.assertGreater(iso.getpixel((18, 18))[3], 0)
        # Hat overlay gold pixel should be visible near center of front/top area
        opaque_pixels = [p[:3] for p in iso.getdata() if p[3] > 0]
        self.assertTrue(any(r > 180 and g > 140 and b < 30 for r, g, b in opaque_pixels))

        top_b = _make_solid_16x16_png((200, 140, 20, 255))
        side_b = _make_solid_16x16_png((180, 100, 15, 255))
        blk = mc_sprites.render_mc_block_iso(top_b, side_b, size=24)
        self.assertIsNotNone(blk)
        self.assertEqual(blk.size, (24, 24))
        self.assertGreater(blk.getpixel((12, 12))[3], 0)

    def test_minecraft_pixel_font_measure_and_draw(self):
        from PIL import Image
        import mc_sprites

        font = mc_sprites.MinecraftPixelFont(_make_synthetic_ascii_png())
        w, h = font.measure("Hello World!", scale=2)
        self.assertGreater(w, 40)
        self.assertEqual(h, 16)

        canvas = Image.new("RGBA", (220, 40), (16, 0, 16, 255))
        font.draw(canvas, (8, 8), "Greenhouse", (255, 170, 0), scale=2, shadow=True)
        pixels = list(canvas.getdata())
        # Foreground gold pixels present
        self.assertIn((255, 170, 0, 255), pixels)
        # Drop shadow (r//4, g//4, b//4) = (63, 42, 0) present
        self.assertIn((63, 42, 0, 255), pixels)

    def test_find_neurepo_skull_url_and_offline_cache_security(self):
        import mc_sprites

        mc_dir = self.root / "mc_instance"
        neu_items = mc_dir / "skyhanni" / "neurepo" / "items"
        neu_items.mkdir(parents=True, exist_ok=True)
        tex_hash = "8eb5eee42535d68cce5bf9520137b7a36cb313dc65bdcd8804353a29194f922c"
        payload = json.dumps({"textures": {"SKIN": {"url": f"http://textures.minecraft.net/texture/{tex_hash}"}}})
        b64 = base64.b64encode(payload.encode("utf-8")).decode("ascii")
        (neu_items / "GREENHOUSE.json").write_text(
            json.dumps({"itemid": "minecraft:player_head", "nbttag": f'{{SkullOwner:{{Properties:{{textures:[0:{{Value:"{b64}"}}]}}}}}}'}),
            encoding="utf-8",
        )

        url = mc_sprites.find_neurepo_skull_url(mc_dir, "greenhouse")
        self.assertEqual(url, f"https://textures.minecraft.net/texture/{tex_hash}")

        cache_dir = self.root / "sprite_cache"
        # Non-textures.minecraft.net host must be rejected even if allow_network=True
        with mock.patch("urllib.request.urlopen", side_effect=AssertionError("Must reject untrusted host")):
            self.assertIsNone(
                mc_sprites.fetch_or_load_skull_skin(
                    f"https://evil.example.com/texture/{tex_hash}",
                    cache_dir=cache_dir,
                    allow_network=True,
                )
            )

        # Cache miss with allow_network=False makes zero network calls
        with mock.patch("urllib.request.urlopen", side_effect=AssertionError("Must stay offline")):
            self.assertIsNone(
                mc_sprites.fetch_or_load_skull_skin(
                    url,
                    cache_dir=cache_dir,
                    allow_network=False,
                )
            )

        # Cache hit works offline without network
        skin_bytes = _make_synthetic_skin_png()
        cache_dir.mkdir(parents=True, exist_ok=True)
        (cache_dir / f"{tex_hash}.png").write_bytes(skin_bytes)
        with mock.patch("urllib.request.urlopen", side_effect=AssertionError("Cache hit must not hit network")):
            loaded = mc_sprites.fetch_or_load_skull_skin(url, cache_dir=cache_dir, allow_network=True)
        self.assertEqual(loaded, skin_bytes)

    def test_find_minecraft_jar_and_extract_texture(self):
        import mc_sprites

        # Simulate Modrinth layout: <root>/meta/versions/26.3/26.3.jar and <root>/profiles/SB
        mc_dir = self.root / "Modrinth" / "profiles" / "SB"
        mc_dir.mkdir(parents=True, exist_ok=True)
        jar_dir = self.root / "Modrinth" / "meta" / "versions" / "26.3"
        jar_dir.mkdir(parents=True, exist_ok=True)
        jar_path = jar_dir / "26.3.jar"
        wheat_png = _make_solid_16x16_png((230, 190, 70, 255))
        with zipfile.ZipFile(jar_path, "w") as zf:
            zf.writestr("assets/minecraft/textures/item/wheat.png", wheat_png)
            zf.writestr("assets/minecraft/textures/font/ascii.png", _make_synthetic_ascii_png())

        found = mc_sprites.find_minecraft_jar(mc_dir)
        self.assertEqual(found, jar_path)
        self.assertEqual(mc_sprites.extract_mc_texture(found, "assets/minecraft/textures/item/wheat.png"), wheat_png)
        self.assertIsNone(mc_sprites.extract_mc_texture(found, "assets/minecraft/textures/item/missing.png"))


class TestGreenhouseRender(unittest.TestCase):
    def setUp(self):
        self.root = TOOLS_DIR / "_tmp_test_greenhouse_render"
        shutil.rmtree(self.root, ignore_errors=True)
        self.root.mkdir(parents=True, exist_ok=True)
        self.discover_plan = sb_greenhouse.compute_greenhouse_layout(
            {"mode": "normal", "garden": {"level": 12}},
            goal="discover",
        )

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_render_svg_hypixel_gui_and_control_char_sanitization(self):
        import sb_greenhouse_render

        dirty_plan = dict(self.discover_plan)
        dirty_plan["warnings"] = [
            "Untrusted\x00\x07\x1b\x7f <warn & check>",
            "Second\x0b\x0c\x1f warning",
        ]
        dirty_plan["notes"] = ["Note\x01 with <tag> & ampersand"]

        svg_str = sb_greenhouse_render.render_greenhouse_svg(
            dirty_plan,
            title="Custom\x00\x07\x1b\x7f <Greenhouse & Map>",
        )
        root_el = ET.fromstring(svg_str)
        self.assertTrue(root_el.tag.endswith("svg"))
        self.assertEqual(root_el.attrib.get("width"), "1280")
        self.assertEqual(root_el.attrib.get("height"), "720")
        self.assertEqual(root_el.attrib.get("viewBox"), "0 0 1280 720")

        # Authentic Minecraft / Hypixel GUI styling (no rounded SaaS dark-slate cards)
        self.assertIn('shape-rendering="crispEdges"', svg_str)
        self.assertIn("#100010", svg_str)
        self.assertIn("#5000FF", svg_str)
        self.assertIn("#28007F", svg_str)
        self.assertNotIn("#0f141e", svg_str.lower())
        self.assertNotIn('rx="10"', svg_str)
        self.assertNotIn('rx="12"', svg_str)

        # Core headers, compass, and 0..9 axis ticks
        self.assertIn("Custom &lt;Greenhouse &amp; Map&gt;", svg_str)
        self.assertIn("DISCOVER", svg_str)
        self.assertIn("12/100", svg_str)
        self.assertIn("N ↑", svg_str)
        for idx in range(10):
            self.assertIn(f">{idx}<", svg_str)

        # Target names, lists, and Skyblocker paste commands
        for target in self.discover_plan["target_summary"]:
            self.assertIn(target["name"], svg_str)
        self.assertIn("TARGET MUTATIONS", svg_str)
        self.assertIn("PLANTING LIST", svg_str)
        self.assertIn("SOIL BLOCKS", svg_str)
        self.assertIn("/skyblocker garden greenhouse paste", svg_str)
        self.assertIn("/skyblocker garden greenhouse rotate left|right", svg_str)

        # Control chars removed and XML escaped
        self.assertIn("Untrusted &lt;warn &amp; check&gt;", svg_str)
        for bad_ch in ("\x00", "\x07", "\x0b", "\x0c", "\x1b", "\x7f"):
            self.assertNotIn(bad_ch, svg_str)

    def test_multitile_2x2_and_3x3_with_expand_4_in_svg_and_png(self):
        import sb_greenhouse_render

        plan_2x2 = sb_greenhouse.compute_greenhouse_layout(
            {"mode": "normal", "garden": {"level": 12}},
            goal="target",
            targets=["noctilume"],
            expand=4,
            prices=sb_prices.MarketPrices(
                bazaar={"ETHEREAL_VINE": {"quick_status": {"buyPrice": 250000.0, "sellPrice": 240000.0}}}
            ),
        )
        self.assertTrue(plan_2x2["targets"])
        svg_2x2 = sb_greenhouse_render.render_greenhouse_svg(plan_2x2)
        ET.fromstring(svg_2x2)
        self.assertIn("Noctilume", svg_2x2)
        self.assertIn("+4 Expand", svg_2x2)
        self.assertIn("Ethereal Vine", svg_2x2)

        plan_3x3 = sb_greenhouse.compute_greenhouse_layout(
            {"mode": "normal", "garden": {"level": 12}},
            goal="target",
            targets=["godseed"],
            expand=4,
        )
        self.assertEqual(plan_3x3["targets"][0]["crop_id"], "godseed")
        svg_3x3 = sb_greenhouse_render.render_greenhouse_svg(plan_3x3)
        ET.fromstring(svg_3x3)
        self.assertIn("Godseed", svg_3x3)
        # Merged 3x3 rectangle spans 3*54 + 2*2 = 166px
        self.assertIn('width="166" height="166"', svg_3x3)

        out_png_3x3 = self.root / "godseed_3x3.png"
        saved_png = sb_greenhouse_render.render_greenhouse_image(plan_3x3, out_png_3x3)
        self.assertEqual(saved_png, out_png_3x3)
        data = out_png_3x3.read_bytes()
        self.assertTrue(data.startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertEqual(data[12:16], b"IHDR")
        self.assertEqual(struct.unpack(">II", data[16:24]), (1280, 720))

    def test_render_with_offline_jar_and_cached_skull_embeds_sprites(self):
        import sb_greenhouse_render
        import mc_sprites

        mc_dir = self.root / "Modrinth" / "profiles" / "SB"
        mc_dir.mkdir(parents=True, exist_ok=True)
        jar_dir = self.root / "Modrinth" / "meta" / "versions" / "26.3"
        jar_dir.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(jar_dir / "26.3.jar", "w") as zf:
            zf.writestr("assets/minecraft/textures/font/ascii.png", _make_synthetic_ascii_png())
            for path in mc_sprites.SOIL_TEXTURE_PATHS.values():
                zf.writestr(path, _make_solid_16x16_png((110, 70, 35, 255)))
            for path in mc_sprites.CROP_TEXTURE_PATHS.values():
                zf.writestr(path, _make_solid_16x16_png((230, 190, 60, 255)))

        neu_items = mc_dir / "skyhanni" / "neurepo" / "items"
        neu_items.mkdir(parents=True, exist_ok=True)
        tex_hash = "abcdef0123456789abcdef0123456789abcdef0123456789abcdef0123456789"
        payload = json.dumps({"textures": {"SKIN": {"url": f"http://textures.minecraft.net/texture/{tex_hash}"}}})
        b64 = base64.b64encode(payload.encode("utf-8")).decode("ascii")
        for item_id in ("GREENHOUSE", "DUSTGRAIN"):
            (neu_items / f"{item_id}.json").write_text(
                json.dumps({"nbttag": f'{{SkullOwner:{{Properties:{{textures:[0:{{Value:"{b64}"}}]}}}}}}'}),
                encoding="utf-8",
            )

        fake_cache = self.root / "mc_sprites_cache"
        fake_cache.mkdir(parents=True, exist_ok=True)
        (fake_cache / f"{tex_hash}.png").write_bytes(_make_synthetic_skin_png())

        plan_dust = sb_greenhouse.compute_greenhouse_layout(
            {"mode": "normal", "garden": {"level": 12}},
            goal="target",
            targets=["dustgrain"],
        )
        with (
            mock.patch.object(mc_sprites, "SPRITE_CACHE_DIR", fake_cache),
            mock.patch("urllib.request.urlopen", side_effect=AssertionError("Tests must stay 100% offline")),
        ):
            svg_with_sprites = sb_greenhouse_render.render_greenhouse_svg(
                plan_dust, mc_dir=mc_dir, allow_sprite_network=False
            )
            ET.fromstring(svg_with_sprites)
            self.assertIn("data:image/png;base64,", svg_with_sprites)
            self.assertIn('image-rendering="pixelated"', svg_with_sprites)

            out_png = self.root / "dust_with_sprites.png"
            saved_png = sb_greenhouse_render.render_greenhouse_image(
                plan_dust, out_png, mc_dir=mc_dir, allow_sprite_network=False
            )
            self.assertTrue(saved_png.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"))

    def test_render_image_svg_png_and_pillow_missing_fallback(self):
        import sb_greenhouse_render

        out_svg = self.root / "nested" / "layout.svg"
        saved_svg = sb_greenhouse_render.render_greenhouse_image(self.discover_plan, out_svg)
        self.assertEqual(saved_svg, out_svg)
        self.assertTrue(out_svg.is_file())
        ET.fromstring(out_svg.read_text(encoding="utf-8"))

        out_png = self.root / "nested" / "layout.png"
        saved_png = sb_greenhouse_render.render_greenhouse_image(self.discover_plan, out_png)
        self.assertEqual(saved_png, out_png)
        self.assertTrue(out_png.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"))

        # Long custom titles are clamped <= 26 chars so they never overlap the goal badge
        long_title = "Very Long Custom Greenhouse Layout Title Exceeding Header"
        svg_long = sb_greenhouse_render.render_greenhouse_svg(self.discover_plan, title=long_title)
        ET.fromstring(svg_long)
        self.assertNotIn(long_title, svg_long)
        self.assertIn("Very Long Custom Greenhou…", svg_long)

        # Non-.png/.svg suffix (e.g. .jpg) is rewritten to .png (or .svg when PIL absent)
        out_jpg = self.root / "nested" / "layout.jpg"
        saved_from_jpg = sb_greenhouse_render.render_greenhouse_image(self.discover_plan, out_jpg)
        self.assertEqual(saved_from_jpg, out_jpg.with_suffix(".png"))
        self.assertFalse(out_jpg.exists())
        self.assertTrue(saved_from_jpg.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"))

        # Mock PIL ImportError -> must gracefully fall back to .svg sibling without raising
        real_import = builtins.__import__

        def _no_pil_import(name, globals=None, locals=None, fromlist=(), level=0):
            if name == "PIL" or name.startswith("PIL."):
                raise ImportError("No module named 'PIL'")
            return real_import(name, globals, locals, fromlist, level)

        saved_modules = {
            k: v for k, v in sys.modules.items() if k == "PIL" or k.startswith("PIL.")
        }
        try:
            for k in list(saved_modules):
                sys.modules.pop(k, None)
            sys.modules["PIL"] = None  # type: ignore[assignment]
            fallback_png_req = self.root / "no_pil" / "greenhouse.png"
            with mock.patch("builtins.__import__", side_effect=_no_pil_import):
                actual_path = sb_greenhouse_render.render_greenhouse_image(
                    self.discover_plan, fallback_png_req
                )
            expected_svg = fallback_png_req.with_suffix(".svg")
            self.assertEqual(actual_path, expected_svg)
            self.assertTrue(expected_svg.is_file())
            self.assertFalse(fallback_png_req.exists())
            ET.fromstring(expected_svg.read_text(encoding="utf-8"))
        finally:
            for k in list(sys.modules):
                if k == "PIL" or k.startswith("PIL."):
                    sys.modules.pop(k, None)
            sys.modules.update(saved_modules)


if __name__ == "__main__":
    unittest.main()
