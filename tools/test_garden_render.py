import builtins
import contextlib
import io
import json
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

import sb_garden
import sb_opt
import sb_prices


def _make_sample_detail() -> dict:
    return {
        "meta": {
            "uuid": "0" * 32,
            "profile_id": "1" * 32,
            "profile_name": "Banana",
            "mode": "normal",
        },
        "garden": {
            "enabled": True,
            "level": 8,
            "xp": 15000,
            "brass": 120,
            "unlocked_plots": 7,
            "unlocked_plots_ids": [
                "beginner_1",
                "beginner_2",
                "beginner_3",
                "beginner_4",
                "intermediate_1",
                "intermediate_3",
                "advanced_4",
            ],
            "crop_milestones": {
                "WHEAT": 500_000,
                "CARROT_ITEM": 200_000,
                "POTATO_ITEM": 50_000,
                "PUMPKIN": 10_000,
            },
            "jacobs_contest": {
                "unique_brackets": {
                    "gold": ["WHEAT"],
                    "silver": ["CARROT_ITEM"],
                    "bronze": ["POTATO_ITEM"],
                },
                "personal_bests": {
                    "WHEAT": 1_000_000,
                    "CARROT_ITEM": 3_000_000,
                    "POTATO_ITEM": 3_000_000,
                    "PUMPKIN": 1_000_000,
                },
            },
            "greenhouse": {
                "upgrades": {"plot_limit": 1, "growth_speed": 2, "yield": 1},
            },
        },
    }


def _make_sample_plan(root: Path) -> dict:
    inst = root / "mc_inst"
    uuid = "0" * 32
    (inst / "config" / "skyblockapi").mkdir(parents=True, exist_ok=True)
    (inst / "config" / "skyhanni").mkdir(parents=True, exist_ok=True)
    now_ms = 1_800_000_000_000
    (inst / "config" / "skyblockapi" / "plots.json").write_text(
        json.dumps(
            {
                "@skyblockapi:data": {
                    uuid: {
                        "Banana": [
                            {
                                "id": 2,
                                "name": "Wheat <A&B>",
                                "pest": {"pest": 2, "inaccurate": False},
                                "deskIcon": "minecraft:wheat",
                                "isGreenhouse": False,
                                "locked": False,
                            },
                            {
                                "id": 5,
                                "name": "GH <Main & 1>",
                                "pest": {"pest": 0, "inaccurate": False},
                                "isGreenhouse": True,
                                "locked": False,
                            },
                        ]
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    (inst / "config" / "skyhanni" / "config.json").write_text(
        json.dumps(
            {
                "storage": {
                    "players": {
                        uuid: {
                            "profiles": {
                                "Banana": {
                                    "garden": {
                                        "plotData": {
                                            "1": {
                                                "id": 1,
                                                "name": "Potato Lane",
                                                "pests": 0,
                                                "sprayExpiryTime": now_ms + 600_000,
                                                "locked": False,
                                                "uncleared": False,
                                            },
                                            "3": {
                                                "id": 3,
                                                "name": "3",
                                                "pests": 0,
                                                "locked": False,
                                                "uncleared": True,
                                            },
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    return sb_garden.compute_garden_plot_plan(
        _make_sample_detail(), instance_dir=inst, now_ms=now_ms
    )


class TestGardenRender(unittest.TestCase):
    def setUp(self):
        self.root = TOOLS_DIR / "_tmp_test_garden_render"
        shutil.rmtree(self.root, ignore_errors=True)
        self.root.mkdir(parents=True, exist_ok=True)
        self.plan = _make_sample_plan(self.root)

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_render_svg_valid_xml_badges_and_escaping(self):
        import sb_garden_render

        out_svg = self.root / "plots.svg"
        svg_str = sb_garden_render.render_garden_grid_svg(self.plan, out_path=out_svg)
        self.assertTrue(out_svg.is_file())
        self.assertEqual(out_svg.read_text(encoding="utf-8"), svg_str)

        root_el = ET.fromstring(svg_str)
        self.assertTrue(root_el.tag.endswith("svg"))
        self.assertEqual(root_el.attrib.get("viewBox"), "0 0 1280 680")
        self.assertEqual(root_el.attrib.get("width"), "1280")
        self.assertEqual(root_el.attrib.get("height"), "680")

        # All 25 plots (Barn + #1..#24) present
        self.assertIn("BARN", svg_str)
        for pid in range(1, 25):
            self.assertIn(f"#{pid}", svg_str)

        # Badges & key markers
        self.assertIn("x2", svg_str)
        self.assertIn("GH", svg_str)
        self.assertIn("+UNLOCK", svg_str)
        self.assertIn("Current Garden", svg_str)
        self.assertIn("Recommended Plan", svg_str)

        # XML escaping for custom plot names containing < and &
        self.assertIn("Wheat &lt;A&amp;B&gt;", svg_str)
        self.assertNotIn("Wheat <A&B>", svg_str)

    def test_render_png_valid_1280x680_when_pillow_available(self):
        import sb_garden_render

        out_png = self.root / "plots.png"
        res_path = sb_garden_render.render_garden_grid_png(self.plan, out_png)
        self.assertEqual(Path(res_path), out_png)
        self.assertTrue(out_png.is_file())

        data = out_png.read_bytes()
        self.assertTrue(data.startswith(b"\x89PNG\r\n\x1a\n"))
        # PNG IHDR chunk starts at byte 8 (4 len + 4 'IHDR' + 4 width + 4 height)
        self.assertEqual(data[12:16], b"IHDR")
        width, height = struct.unpack(">II", data[16:24])
        self.assertEqual((width, height), (1280, 680))

        dispatched = sb_garden_render.render_garden_grid(self.plan, out_png)
        self.assertEqual(
            dispatched,
            {"path": str(out_png), "format": "png", "width": 1280, "height": 680},
        )

    def test_graceful_fallback_when_pillow_missing(self):
        real_import = builtins.__import__

        def _no_pil_import(name, globals=None, locals=None, fromlist=(), level=0):
            if name == "PIL" or name.startswith("PIL."):
                raise ImportError("No module named 'PIL'")
            return real_import(name, globals, locals, fromlist, level)

        saved_modules = {
            k: v for k, v in sys.modules.items() if k == "PIL" or k.startswith("PIL.") or k == "sb_garden_render"
        }
        try:
            for k in list(saved_modules):
                sys.modules.pop(k, None)
            sys.modules["PIL"] = None  # type: ignore[assignment]
            with mock.patch("builtins.__import__", side_effect=_no_pil_import):
                import sb_garden_render

                # SVG works with zero external deps
                svg_out = self.root / "no_pil.svg"
                svg_text = sb_garden_render.render_garden_grid_svg(self.plan, svg_out)
                ET.fromstring(svg_text)
                self.assertTrue(svg_out.is_file())

                # Auto dispatch falls back to .svg when PIL is absent
                with mock.patch.object(sb_prices, "CACHE_DIR", self.root / "cache"):
                    auto_res = sb_garden_render.render_garden_grid(self.plan, "auto")
                self.assertEqual(auto_res["format"], "svg")
                self.assertTrue(auto_res["path"].endswith(".svg"))
                self.assertTrue(Path(auto_res["path"]).is_file())

                # Explicit PNG raises clear actionable RuntimeError
                with self.assertRaises(RuntimeError) as ctx:
                    sb_garden_render.render_garden_grid_png(self.plan, self.root / "fail.png")
                self.assertIn("Pillow", str(ctx.exception))
                self.assertIn(".svg", str(ctx.exception))
        finally:
            for k in list(sys.modules):
                if k == "PIL" or k.startswith("PIL.") or k == "sb_garden_render":
                    sys.modules.pop(k, None)
            sys.modules.update(saved_modules)

    def test_cli_garden_plots_render_json_and_text(self):
        detail = _make_sample_detail()
        tmp_svg = self.root / "cli_plots.svg"
        fake_cache = self.root / "cache"
        with (
            mock.patch.object(
                sb_opt,
                "_load_runtime_context",
                return_value=(detail, {"profile_name": "Banana"}, sb_prices.MarketPrices(), [], None),
            ),
            mock.patch.object(
                sb_prices,
                "load_market_prices",
                side_effect=AssertionError("garden-plots must not fetch prices"),
            ),
            mock.patch.object(sb_prices, "CACHE_DIR", fake_cache),
        ):
            buf_json = io.StringIO()
            with contextlib.redirect_stdout(buf_json):
                rc = sb_opt.main(["garden-plots", "--render", str(tmp_svg), "--format", "json"])
            self.assertEqual(rc, 0)
            parsed = json.loads(buf_json.getvalue())
            self.assertEqual(parsed.get("rendered_file"), str(tmp_svg))
            self.assertTrue(tmp_svg.is_file())
            ET.fromstring(tmp_svg.read_text(encoding="utf-8"))

            buf_text = io.StringIO()
            with contextlib.redirect_stdout(buf_text):
                rc_txt = sb_opt.main(["garden-plots", "--render", str(tmp_svg), "--format", "text"])
            self.assertEqual(rc_txt, 0)
            self.assertIn(f"Rendered visual grid: {tmp_svg}", buf_text.getvalue())

            # --render without path uses default cache dir (never mc_instance_dir)
            buf_auto = io.StringIO()
            with contextlib.redirect_stdout(buf_auto):
                rc_auto = sb_opt.main(["garden-plots", "--render", "--format", "json"])
            self.assertEqual(rc_auto, 0)
            auto_parsed = json.loads(buf_auto.getvalue())
            auto_path = Path(auto_parsed["rendered_file"])
            self.assertTrue(auto_path.is_file())
            self.assertEqual(auto_path.parent, fake_cache)

            # --format md includes rendered visual grid line and markdown wrapper
            buf_md = io.StringIO()
            with contextlib.redirect_stdout(buf_md):
                rc_md = sb_opt.main(["garden-plots", "--render", str(tmp_svg), "--format", "md"])
            self.assertEqual(rc_md, 0)
            md_out = buf_md.getvalue()
            self.assertIn("# Skyblock Optimizer: `garden-plots`", md_out)
            self.assertIn(f"Rendered visual grid: {tmp_svg}", md_out)
            ET.fromstring(tmp_svg.read_text(encoding="utf-8"))

    def test_malformed_cells_and_macos_font_fallbacks(self):
        import sb_garden_render

        bad_grid = [[None, "bad", {"plot_id": None}, {"plot_id": True, "pests": True}, {"plot_id": 5}] for _ in range(5)]
        bad_plan = {
            "garden_level": None,
            "unlocked_count": True,
            "total_plots": 24,
            "stage": "early",
            "current_grid": {"grid": bad_grid, "total_pests": None},
            "recommended_grid": bad_grid,
        }
        svg_str = sb_garden_render.render_garden_grid_svg(bad_plan)
        ET.fromstring(svg_str)

        checked_paths: list[str] = []

        class _FakeFontCls:
            @staticmethod
            def truetype(path, size=12):
                checked_paths.append(path)
                if path == "/System/Library/Fonts/Helvetica.ttc":
                    return "MAC_FONT"
                raise OSError("missing")

            @staticmethod
            def load_default(size=12):
                return "DEFAULT"

        with mock.patch.object(
            sb_garden_render.Path,
            "is_file",
            autospec=True,
            side_effect=lambda self_p: str(self_p).replace("\\", "/") in (
                "/System/Library/Fonts/Supplemental/Arial.ttf",
                "/System/Library/Fonts/Helvetica.ttc",
                "/Library/Fonts/Arial.ttf",
            ),
        ):
            res = sb_garden_render._load_pil_font(_FakeFontCls, 14)
        self.assertEqual(res, "MAC_FONT")
        self.assertIn("/System/Library/Fonts/Supplemental/Arial.ttf", checked_paths)

    def test_lane_highlight_rejects_bool_and_svg_strips_xml_control_chars(self):
        import sb_garden_render

        self.assertIsNone(sb_garden_render._lane_highlight_rect({"axis": "row", "index": True}))
        self.assertIsNone(sb_garden_render._lane_highlight_rect({"axis": "col", "index": False}))
        self.assertIsNone(sb_garden_render._lane_highlight_rect({"axis": "row", "index": 5}))

        dirty_plan = json.loads(json.dumps(self.plan))
        dirty_plan["current_grid"]["grid"][2][1]["name"] = "Bad\x00\x07\x0b\x0c\x1fName"
        dirty_plan["next_actions"] = ["Action\x01\x08\x1eText"]
        svg_str = sb_garden_render.render_garden_grid_svg(dirty_plan)
        ET.fromstring(svg_str)
        self.assertIn("BadName", svg_str)
        self.assertIn("ActionText", svg_str)


if __name__ == "__main__":
    unittest.main()
