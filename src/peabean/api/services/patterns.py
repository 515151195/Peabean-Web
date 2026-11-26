"""Web 层的图纸校验与导出适配，不改变原有转换算法。"""

import json
from collections import Counter
from copy import deepcopy
from pathlib import Path

import numpy as np
from PIL import Image

from peabean.api.infrastructure.storage import directory_size
from peabean.converter import ConversionOptions, ConversionResult, _load_image, convert_image
from peabean.exports import export_result


def edited_pattern(base: dict, cells: list[list[str | None]]) -> dict:
    pattern = deepcopy(base)
    width, height = base["grid"]["width"], base["grid"]["height"]
    if len(cells) != height or any(len(row) != width for row in cells):
        raise ValueError("编辑网格尺寸必须与原版本一致；改变尺寸请重新生成")
    colors = {color["code"]: color for color in pattern["palette"]["colors"]}
    counts = Counter(code for row in cells for code in row if code is not None)
    if any(code not in colors for code in counts):
        raise ValueError("网格包含不属于该版本色卡的色号")
    materials = [{**colors[code], "count": count} for code, count in counts.items()]
    materials.sort(key=lambda entry: (-entry["count"], entry["code"]))
    total = sum(counts.values())
    pattern["grid"]["cells"] = cells
    pattern["statistics"] = {
        "total_cells": width * height,
        "bead_count": total,
        "empty_cells": width * height - total,
        "color_count": len(materials),
        "materials": materials,
    }
    return pattern


def public_pattern(pattern: dict) -> dict:
    result = deepcopy(pattern)
    result["source"] = {
        "filename": "shared-pattern",
        "width": result["grid"]["width"],
        "height": result["grid"]["height"],
    }
    return result


def preview_image(pattern: dict) -> Image.Image:
    grid = pattern["grid"]
    colors = {color["code"]: (*color["rgb"], 255) for color in pattern["palette"]["colors"]}
    array = np.array(
        [[colors.get(code, (0, 0, 0, 0)) for code in row] for row in grid["cells"]], dtype=np.uint8
    )
    return Image.fromarray(array)


def render_pattern(pattern: dict, directory: Path, source: Path | None = None) -> int:
    preview = preview_image(pattern)
    original = preview
    if source is not None and source.is_file():
        original, _, _ = _load_image(source)
        original.thumbnail((1024, 1024))
    export_result(ConversionResult(pattern, original, preview, preview), directory)
    return directory_size(directory) + len(json.dumps(pattern, ensure_ascii=False).encode())


def convert_and_render(source: Path, options: dict, filename: str, directory: Path):
    result = convert_image(source, ConversionOptions(**options))
    result.pattern["source"]["filename"] = filename
    export_result(result, directory)
    size = directory_size(directory) + len(json.dumps(result.pattern, ensure_ascii=False).encode())
    return result.pattern, size
