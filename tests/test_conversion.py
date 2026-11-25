from __future__ import annotations

import csv
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from contextlib import redirect_stderr, redirect_stdout

import numpy as np
from PIL import Image, ImageCms

from peabean import ConversionOptions, convert_image, export_result, load_palette
from peabean.cli import main
from peabean.color import rgb_to_lab
from peabean.converter import target_size
from peabean.palette import BeadColor, Palette


TEST_PALETTE = Palette(
    id="test", title="Test", version="test-v1", source={},
    colors=(
        BeadColor("BLACK", (0, 0, 0)), BeadColor("WHITE", (255, 255, 255)),
        BeadColor("RED", (255, 0, 0)), BeadColor("GREEN", (0, 255, 0)),
        BeadColor("BLUE", (0, 0, 255)),
    ),
)


class ConversionTests(unittest.TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)

    def save(self, image: Image.Image, filename: str = "测试 图片.png", **kwargs) -> Path:
        path = self.root / filename
        image.save(path, **kwargs)
        return path

    def test_dimensions_preserve_ratio_and_round(self):
        self.assertEqual(target_size((100, 75), ConversionOptions(width=64)), (64, 48))
        self.assertEqual(target_size((75, 100), ConversionOptions(height=64)), (48, 64))
        self.assertEqual(target_size((75, 100), ConversionOptions()), (48, 64))
        self.assertEqual(target_size((100, 1), ConversionOptions(long_edge=64)), (64, 1))

    def test_invalid_dimensions_and_settings(self):
        invalid = [
            ConversionOptions(width=0), ConversionOptions(width=64, height=64),
            ConversionOptions(long_edge=257), ConversionOptions(alpha_threshold=0),
            ConversionOptions(outline=float("nan")), ConversionOptions(max_colors=0),
            ConversionOptions(background="#XYZXYZ"), ConversionOptions(mode="unknown"),
        ]
        for options in invalid:
            with self.subTest(options=options), self.assertRaises(ValueError):
                options.validate()
        with self.assertRaises(ValueError):
            target_size((1, 100), ConversionOptions(width=64))

    def test_lab_known_reference_values(self):
        values = rgb_to_lab(np.array([[0, 0, 0], [255, 255, 255], [255, 0, 0]]))
        np.testing.assert_allclose(values[0], [0, 0, 0], atol=0.001)
        np.testing.assert_allclose(values[1], [100, 0, 0], atol=0.001)
        np.testing.assert_allclose(values[2], [53.2408, 80.0925, 67.2032], atol=0.001)

    def test_bundled_palette_is_fixed_and_complete(self):
        palette = load_palette()
        self.assertEqual(len(palette.colors), 221)
        self.assertEqual(len({c.code for c in palette.colors}), 221)
        self.assertEqual(palette.version, load_palette().version)
        self.assertEqual(palette.source["commit"], "178dafbc9e77d3de556550dbd058270200129186")

    def test_palette_rejects_duplicates_and_filters_transparent(self):
        path = self.root / "palette.json"
        data = {"id": "test", "title": "test", "colors": [
            {"code": "R", "rgb": [255, 0, 0]},
            {"code": "T", "rgb": [255, 255, 255, 0]},
            {"code": "U", "rgb": [0, 0, 0], "unidentified": True},
        ]}
        path.write_text(json.dumps(data))
        self.assertEqual([c.code for c in load_palette(path).colors], ["R"])
        data["colors"].append({"code": "R", "rgb": [0, 0, 0]})
        path.write_text(json.dumps(data))
        with self.assertRaises(ValueError):
            load_palette(path)

    def test_empty_is_distinct_from_white(self):
        image = Image.new("RGBA", (2, 1))
        image.putdata([(255, 255, 255, 255), (255, 255, 255, 0)])
        result = convert_image(self.save(image), ConversionOptions(width=2), TEST_PALETTE)
        self.assertEqual(result.pattern["grid"]["cells"], [["WHITE", None]])
        self.assertEqual(result.pattern["statistics"]["bead_count"], 1)
        self.assertEqual(result.pattern["statistics"]["empty_cells"], 1)
        self.assertEqual(result.preview.getpixel((1, 0))[3], 0)

    def test_hidden_rgb_does_not_pollute_transparent_edge(self):
        image = Image.new("RGBA", (2, 1))
        image.putdata([(255, 0, 0, 255), (0, 0, 255, 0)])
        result = convert_image(self.save(image), ConversionOptions(width=1), TEST_PALETTE)
        self.assertEqual(result.pattern["grid"]["cells"], [["RED"]])
        self.assertEqual(result.sampled.getpixel((0, 0))[:3], (255, 0, 0))

    def test_outline_does_not_introduce_dark_transparent_halo(self):
        image = Image.new("RGBA", (5, 5))
        image.putpixel((2, 2), (255, 0, 0, 255))
        result = convert_image(self.save(image), ConversionOptions(width=5, outline=1), TEST_PALETTE)
        self.assertEqual(result.pattern["grid"]["cells"][2][2], "RED")
        self.assertEqual(result.pattern["statistics"]["bead_count"], 1)

    def test_threshold_and_explicit_background(self):
        image = Image.new("RGBA", (2, 1), (0, 0, 0, 100))
        path = self.save(image)
        empty = convert_image(path, ConversionOptions(width=2), TEST_PALETTE)
        self.assertEqual(empty.pattern["statistics"]["bead_count"], 0)
        self.assertTrue(empty.pattern["notes"])
        filled = convert_image(path, ConversionOptions(width=2, alpha_threshold=50), TEST_PALETTE)
        self.assertEqual(filled.pattern["statistics"]["bead_count"], 2)
        transparent = self.save(Image.new("RGBA", (1, 1)), "transparent.png")
        white = convert_image(transparent, ConversionOptions(width=1, background="#FFFFFF"), TEST_PALETTE)
        self.assertEqual(white.pattern["grid"]["cells"], [["WHITE"]])

    def test_exif_orientation_is_applied_before_dimensions(self):
        exif = Image.Exif()
        exif[274] = 6
        path = self.save(Image.new("RGB", (6, 4), "red"), "rotate.jpg", exif=exif)
        result = convert_image(path, ConversionOptions(long_edge=6))
        self.assertEqual((result.pattern["grid"]["width"], result.pattern["grid"]["height"]), (4, 6))
        self.assertEqual(result.pattern["source"]["width"], 4)

    def test_valid_and_invalid_icc_profiles(self):
        srgb = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
        path = self.save(Image.new("RGBA", (1, 1), (255, 0, 0, 180)), icc_profile=srgb)
        result = convert_image(path, ConversionOptions(width=1), TEST_PALETTE)
        self.assertEqual(result.pattern["grid"]["cells"], [["RED"]])
        self.assertFalse(result.pattern["notes"])
        broken = self.save(Image.new("RGB", (1, 1), "red"), "broken-icc.png", icc_profile=b"invalid")
        result = convert_image(broken, ConversionOptions(width=1), TEST_PALETTE)
        self.assertTrue(result.pattern["notes"])

    def test_pixel_mode_keeps_existing_pixels(self):
        image = Image.new("RGB", (2, 1))
        image.putdata([(255, 0, 0), (0, 0, 255)])
        path = self.save(image)
        result = convert_image(path, ConversionOptions(width=4, mode="pixel", max_colors=None), TEST_PALETTE)
        self.assertEqual(result.pattern["grid"]["cells"], [["RED", "RED", "BLUE", "BLUE"], ["RED", "RED", "BLUE", "BLUE"]])

    def test_limits_valid_codes_counts_and_determinism(self):
        rng = np.random.default_rng(42)
        image = Image.fromarray(rng.integers(0, 256, (24, 32, 3), dtype=np.uint8))
        path = self.save(image)
        for distance in ("rgb", "lab"):
            with self.subTest(distance=distance):
                options = ConversionOptions(width=32, max_colors=8, distance=distance)
                a, b = convert_image(path, options), convert_image(path, options)
                self.assertEqual(a.pattern, b.pattern)
                self.assertEqual(a.preview.tobytes(), b.preview.tobytes())
                stats = a.pattern["statistics"]
                self.assertLessEqual(stats["color_count"], 8)
                self.assertEqual(sum(m["count"] for m in stats["materials"]), 32 * 24)
                valid = {c.code for c in load_palette().colors}
                self.assertTrue(all(code in valid for row in a.pattern["grid"]["cells"] for code in row))

    def test_invalid_unsupported_and_animated_input(self):
        with self.assertRaises(ValueError):
            convert_image(self.root / "missing.png")
        bad = self.root / "bad.png"
        bad.write_bytes(b"not an image")
        with self.assertRaises(ValueError):
            convert_image(bad)
        bmp = self.save(Image.new("RGB", (1, 1)), "image.bmp")
        with self.assertRaises(ValueError):
            convert_image(bmp)
        animated = self.save(Image.new("RGBA", (2, 2), "red"), "animated.png", save_all=True, append_images=[Image.new("RGBA", (2, 2), "blue")], duration=100)
        with self.assertRaises(ValueError):
            convert_image(animated)

    def test_exports_match_pattern_and_do_not_overwrite(self):
        path = self.save(Image.new("RGBA", (4, 2), (255, 255, 255, 255)))
        result = convert_image(path, ConversionOptions(width=4))
        output = export_result(result, self.root / "output")
        expected = {"report.html", "preview.png", "pixels.png", "sampled.png", "comparison.png", "palette.png", "grid.png", "pattern.json", "materials.csv"}
        self.assertEqual({p.name for p in output.iterdir()}, expected)
        self.assertEqual(json.loads((output / "pattern.json").read_text()), result.pattern)
        with (output / "materials.csv").open(encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.reader(stream))
        self.assertEqual(sum(int(row[4]) for row in rows[1:]), 8)
        with Image.open(output / "pixels.png") as image:
            self.assertEqual(image.size, (4, 2))
        before = sha256((output / "pattern.json").read_bytes()).hexdigest()
        with self.assertRaises(ValueError):
            export_result(result, output)
        self.assertEqual(sha256((output / "pattern.json").read_bytes()).hexdigest(), before)

    def test_grid_exports_are_tiled_with_continuous_coordinates(self):
        result = convert_image(self.save(Image.new("RGB", (65, 2), "red")), ConversionOptions(width=65))
        output = export_result(result, self.root / "tiled")
        self.assertTrue((output / "grid-r1-c1.png").is_file())
        self.assertTrue((output / "grid-r1-c2.png").is_file())
        self.assertFalse((output / "grid.png").exists())
        report = (output / "report.html").read_text()
        self.assertIn("grid-r1-c2.png", report)

    def test_cli_chinese_paths_and_friendly_errors(self):
        path = self.save(Image.new("RGB", (6, 4), "red"))
        output = self.root / "命令行输出"
        with redirect_stdout(StringIO()) as stdout:
            status = main([str(path), "--width", "6", "--output", str(output)])
        self.assertEqual(status, 0)
        self.assertIn("转换完成", stdout.getvalue())
        with redirect_stderr(StringIO()) as stderr:
            status = main([str(path), "--output", str(output)])
        self.assertEqual(status, 2)
        self.assertNotIn("Traceback", stderr.getvalue())
        with redirect_stderr(StringIO()):
            status = main([str(path), "--width", "0"])
        self.assertEqual(status, 2)


if __name__ == "__main__":
    unittest.main()
