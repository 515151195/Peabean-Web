"""与网络和数据库无关的转换流程。一个格子对应一颗豆子，None 表示空白。"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import warnings

import numpy as np
from PIL import Image, ImageCms, ImageOps, UnidentifiedImageError

from .color import color_coordinates, nearest_colors, select_limited_palette
from .palette import Palette, load_palette

MAX_SIDE = 256
MAX_FILE_BYTES = 20 * 1024 * 1024
MAX_INPUT_PIXELS = 25_000_000
ALGORITHM_VERSION = "0.1.0"


@dataclass(frozen=True, slots=True)
class ConversionOptions:
    width: int | None = None
    height: int | None = None
    long_edge: int = 64
    mode: str = "area"
    distance: str = "lab"
    max_colors: int | None = 32
    alpha_threshold: int = 128
    background: str | None = None
    outline: float = 0.0

    def validate(self) -> None:
        if self.width is not None and self.height is not None:
            raise ValueError("宽和高只能指定一个，另一边自动保持原图比例")
        for label, value in (("宽", self.width), ("高", self.height), ("长边", self.long_edge)):
            if value is not None and (type(value) is not int or not 1 <= value <= MAX_SIDE):
                raise ValueError(f"{label}必须是 1～{MAX_SIDE} 的整数")
        if self.mode not in ("area", "pixel"):
            raise ValueError("采样模式只能是 area 或 pixel")
        if self.distance not in ("lab", "rgb"):
            raise ValueError("颜色距离只能是 lab 或 rgb")
        if self.max_colors is not None and (type(self.max_colors) is not int or self.max_colors < 1):
            raise ValueError("最多颜色数必须为正整数，或使用 None 表示不限色")
        if type(self.alpha_threshold) is not int or not 1 <= self.alpha_threshold <= 255:
            raise ValueError("透明阈值必须是 1～255 的整数")
        if not np.isfinite(self.outline) or not 0 <= self.outline <= 2:
            raise ValueError("轮廓增强强度必须在 0～2 之间")
        if self.background is not None:
            parse_background(self.background)


@dataclass(slots=True)
class ConversionResult:
    pattern: dict
    original: Image.Image
    sampled: Image.Image
    preview: Image.Image


def parse_background(value: str) -> tuple[int, int, int]:
    if len(value) != 7 or not value.startswith("#"):
        raise ValueError("背景颜色必须采用 #RRGGBB 格式，例如 #FFFFFF")
    try:
        return tuple(int(value[i : i + 2], 16) for i in (1, 3, 5))
    except ValueError as exc:
        raise ValueError("背景颜色必须采用 #RRGGBB 格式，例如 #FFFFFF") from exc


def target_size(source_size: tuple[int, int], options: ConversionOptions) -> tuple[int, int]:
    options.validate()
    width, height = source_size
    if options.width is not None:
        target = (options.width, max(1, (height * options.width + width // 2) // width))
    elif options.height is not None:
        target = (max(1, (width * options.height + height // 2) // height), options.height)
    elif width >= height:
        target = (options.long_edge, max(1, (height * options.long_edge + width // 2) // width))
    else:
        target = (max(1, (width * options.long_edge + height // 2) // height), options.long_edge)
    if max(target) > MAX_SIDE:
        raise ValueError(f"保持比例后图纸为 {target[0]}×{target[1]}，超过长边 {MAX_SIDE} 颗限制；请减小尺寸或改用 --long-edge")
    return target


def _load_image(path: Path) -> tuple[Image.Image, dict, list[str]]:
    if not path.is_file():
        raise ValueError(f"找不到图片文件：{path}")
    if path.stat().st_size > MAX_FILE_BYTES:
        raise ValueError("图片文件不能超过 20 MiB")
    raw = path.read_bytes()
    notes: list[str] = []
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(raw)) as source:
                if source.format not in {"JPEG", "PNG", "WEBP"}:
                    raise ValueError("当前支持 JPEG、PNG 和静态 WebP；请先将其他格式转换为 PNG")
                if source.width * source.height > MAX_INPUT_PIXELS:
                    raise ValueError("图片分辨率不能超过 2500 万像素，请先缩小原图")
                if getattr(source, "n_frames", 1) > 1:
                    raise ValueError("暂不处理动画图片，请先导出其中一帧为静态 PNG")
                image = ImageOps.exif_transpose(source)
                rgba = image.convert("RGBA")
                profile = image.info.get("icc_profile")
                if profile:
                    try:
                        input_image = image if image.mode in ("RGB", "CMYK", "LAB") else image.convert("RGB")
                        corrected = ImageCms.profileToProfile(
                            input_image,
                            ImageCms.ImageCmsProfile(BytesIO(profile)),
                            ImageCms.createProfile("sRGB"),
                            outputMode="RGB",
                        )
                        corrected.putalpha(rgba.getchannel("A"))
                        rgba = corrected
                    except (ImageCms.PyCMSError, OSError, ValueError):
                        notes.append("原图 ICC 颜色配置无法转换，已按普通 sRGB 处理，颜色可能存在偏差。")
                metadata = {
                    "filename": path.name,
                    "sha256": sha256(raw).hexdigest(),
                    "format": source.format,
                    "width": rgba.width,
                    "height": rgba.height,
                }
                return rgba.copy(), metadata, notes
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise ValueError(f"无法读取图片，请检查文件是否完整以及分辨率是否过大：{path.name}") from exc


def _smooth(array: np.ndarray) -> np.ndarray:
    """小网格上使用可分离的 5 点高斯核，不依赖 OpenCV。"""
    kernel = (1 / 16, 4 / 16, 6 / 16, 4 / 16, 1 / 16)
    horizontal = np.pad(array, ((0, 0), (2, 2), (0, 0)), mode="edge")
    blurred = sum(weight * horizontal[:, i : i + array.shape[1]] for i, weight in enumerate(kernel))
    vertical = np.pad(blurred, ((2, 2), (0, 0), (0, 0)), mode="edge")
    return sum(weight * vertical[i : i + array.shape[0]] for i, weight in enumerate(kernel))


def _enhance_outline(rgb: np.ndarray, alpha: np.ndarray, strength: float) -> np.ndarray:
    if strength == 0:
        return rgb
    # 透明区域的隐藏 RGB 不参与模糊，避免透明边缘染黑。
    weight = alpha[..., None].astype(np.float64) / 255.0
    denominator = _smooth(weight)
    blurred = np.divide(
        _smooth(rgb * weight), denominator,
        out=rgb.astype(np.float64).copy(), where=denominator > 0,
    )
    return np.rint(np.clip(rgb + strength * (rgb - blurred), 0, 255)).astype(np.uint8)


def convert_image(
    image_path: str | Path,
    options: ConversionOptions | None = None,
    palette: Palette | None = None,
) -> ConversionResult:
    """读取图片并生成图纸；不会写文件，不依赖 Web 框架。"""
    options = options or ConversionOptions()
    options.validate()
    palette = palette or load_palette()
    original, source, notes = _load_image(Path(image_path))
    image = original
    if options.background is not None:
        image = Image.alpha_composite(
            Image.new("RGBA", original.size, (*parse_background(options.background), 255)), original
        )
    size = target_size(image.size, options)
    resampling = Image.Resampling.BOX if options.mode == "area" else Image.Resampling.NEAREST
    # Pillow 对 RGBA 缩放使用预乘 alpha，隐藏颜色不会污染可见边缘。
    sampled = image.resize(size, resample=resampling)
    rgba = np.asarray(sampled).copy()
    rgba[..., :3] = _enhance_outline(rgba[..., :3].astype(np.float64), rgba[..., 3], options.outline)
    sampled = Image.fromarray(rgba)
    visible = rgba[..., 3] >= options.alpha_threshold
    palette_rgb = np.array([color.rgb for color in palette.colors], dtype=np.uint8)
    coordinates = color_coordinates(palette_rgb, options.distance)
    grid = np.full((size[1], size[0]), -1, dtype=np.int32)
    if visible.any():
        points = color_coordinates(rgba[..., :3][visible], options.distance)
        initial = nearest_colors(points, coordinates)
        selected = select_limited_palette(initial, coordinates, options.max_colors)
        grid[visible] = selected[nearest_colors(points, coordinates[selected])]
    else:
        notes.append("当前透明阈值下所有格子均为空白，可调低 --alpha-threshold 或指定 --background。")
    output = np.zeros((*grid.shape, 4), dtype=np.uint8)
    output[visible, :3] = palette_rgb[grid[visible]]
    output[visible, 3] = 255
    used, counts = np.unique(grid[visible], return_counts=True)
    materials = [
        {**palette.colors[int(index)].to_dict(), "count": int(count)}
        for index, count in zip(used, counts)
    ]
    materials.sort(key=lambda entry: (-entry["count"], entry["code"]))
    cells = [[None if index < 0 else palette.colors[int(index)].code for index in row] for row in grid]
    settings = asdict(options)
    pattern = {
        "schema": "peabean.pattern",
        "schema_version": 1,
        "algorithm_version": ALGORITHM_VERSION,
        "source": source,
        "settings": settings,
        "palette": palette.to_dict(),
        "grid": {"width": size[0], "height": size[1], "cells": cells},
        "statistics": {
            "total_cells": size[0] * size[1],
            "bead_count": int(visible.sum()),
            "empty_cells": int((~visible).sum()),
            "color_count": len(materials),
            "materials": materials,
        },
        "notes": notes,
    }
    thumbnail = original.copy()
    thumbnail.thumbnail((1024, 1024))
    return ConversionResult(pattern, thumbnail, sampled, Image.fromarray(output))
