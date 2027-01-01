#!/usr/bin/env python3
"""Offline unit tests for tools/sb_greenhouse_render.py (Task 4: 10x10 SVG/PNG renderer)."""

import builtins
from pathlib import Path
import shutil
import struct
import sys
import unittest
from unittest import mock
import xml.etree.ElementTree as ET

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import sb_greenhouse  # noqa: E402
import sb_prices  # noqa: E402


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

    def test_render_svg_valid_xml_content_and_control_char_sanitization(self):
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

        # Core headers, compass, and 0..9 axis ticks
        self.assertIn("Custom &lt;Greenhouse &amp; Map&gt;", svg_str)
        self.assertIn("DISCOVER", svg_str)
        self.assertIn("12/100", svg_str)
        self.assertIn("N ↑", svg_str)
        for idx in range(10):
            self.assertIn(f">{idx}<", svg_str)

        # Target names, checklists, and Skyblocker paste commands
        for target in self.discover_plan["target_summary"]:
            self.assertIn(target["name"], svg_str)
        self.assertIn("Planting Checklist", svg_str)
        self.assertIn("Soil Checklist", svg_str)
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
        # Merged 3x3 rectangle should span 3*cell + 2*gap = 164px (> single cell ~52px)
        self.assertIn('width="164" height="164"', svg_3x3)

        out_png_3x3 = self.root / "godseed_3x3.png"
        saved_png = sb_greenhouse_render.render_greenhouse_image(plan_3x3, out_png_3x3)
        self.assertEqual(saved_png, out_png_3x3)
        data = out_png_3x3.read_bytes()
        self.assertTrue(data.startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertEqual(data[12:16], b"IHDR")
        self.assertEqual(struct.unpack(">II", data[16:24]), (1280, 720))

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
