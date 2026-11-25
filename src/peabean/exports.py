"""由同一份图纸数据生成文件，避免预览、色号与统计互相脱节。"""

from __future__ import annotations

import csv
import html
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .converter import ConversionResult


def _font(size: int = 14):
    return ImageFont.load_default(size=size)


def _checker(size: tuple[int, int], block: int = 12) -> Image.Image:
    image = Image.new("RGBA", size, "white")
    draw = ImageDraw.Draw(image)
    for y in range(0, size[1], block):
        for x in range(0, size[0], block):
            if (x // block + y // block) % 2 == 0:
                draw.rectangle((x, y, x + block - 1, y + block - 1), fill="#E9EDF2")
    return image


def _comparison(result: ConversionResult) -> Image.Image:
    width, height = result.preview.size
    factor = min(8, max(1, 512 // max(width, height)))
    panel_size = (width * factor, height * factor)
    # 即使是极窄图片，列标题也有足够空间。
    panel_width = max(180, panel_size[0])
    canvas = Image.new("RGB", (3 * (panel_width + 24) + 24, panel_size[1] + 100), "#F5F7FB")
    draw = ImageDraw.Draw(canvas)
    titles = ("Original", "Sampled / before palette", "Bead palette result")
    for i, (title, image) in enumerate(zip(titles, (result.original, result.sampled, result.preview))):
        x = 24 + i * (panel_width + 24)
        draw.text((x, 16), title, fill="#253047", font=_font(14))
        if i == 0:
            shown = image.resize(panel_size, Image.Resampling.LANCZOS)
        else:
            shown = image.resize(panel_size, Image.Resampling.NEAREST)
        checker = _checker(panel_size)
        checker.alpha_composite(shown.convert("RGBA"))
        canvas.paste(checker.convert("RGB"), (x + (panel_width - panel_size[0]) // 2, 44))
    stats = result.pattern["statistics"]
    draw.text((24, panel_size[1] + 60), f"{width} x {height} cells | {stats['bead_count']} beads | {stats['color_count']} colors", fill="#536176", font=_font(14))
    return canvas


def _grid_page(pattern: dict, start_x: int, start_y: int, end_x: int, end_y: int) -> Image.Image:
    cell, left, top = 28, 55, 68
    width, height = end_x - start_x, end_y - start_y
    image = Image.new("RGB", (max(360, left + width * cell + 24), top + height * cell + 42), "white")
    draw = ImageDraw.Draw(image)
    colors = {entry["code"]: entry for entry in pattern["palette"]["colors"]}
    draw.text((18, 12), f"MARD 221 | X {start_x + 1}-{end_x}, Y {start_y + 1}-{end_y}", fill="#253047", font=_font(15))
    for y in range(start_y, end_y):
        for x in range(start_x, end_x):
            px, py = left + (x - start_x) * cell, top + (y - start_y) * cell
            code = pattern["grid"]["cells"][y][x]
            if code is None:
                draw.rectangle((px, py, px + cell - 1, py + cell - 1), fill="#F0F3F7")
                draw.line((px + 11, py + 11, px + 17, py + 17), fill="#B8C1CD")
                draw.line((px + 11, py + 17, px + 17, py + 11), fill="#B8C1CD")
            else:
                color = colors[code]
                draw.rectangle((px, py, px + cell - 1, py + cell - 1), fill=color["hex"])
                r, g, b = color["rgb"]
                foreground = "#101827" if 0.2126 * r + 0.7152 * g + 0.0722 * b >= 145 else "white"
                font = _font(10)
                box = draw.textbbox((0, 0), code, font=font)
                draw.text((px + (cell - box[2]) / 2, py + (cell - (box[3] - box[1])) / 2 - box[1]), code, fill=foreground, font=font)
    for i in range(width + 1):
        x = left + i * cell
        major = (start_x + i) % 10 == 0
        draw.line((x, top, x, top + height * cell), fill="#536176" if major else "#B2BAC5", width=2 if major else 1)
    for i in range(height + 1):
        y = top + i * cell
        major = (start_y + i) % 10 == 0
        draw.line((left, y, left + width * cell, y), fill="#536176" if major else "#B2BAC5", width=2 if major else 1)
    for x in range(start_x, end_x):
        if x == start_x or x == end_x - 1 or (x + 1) % 5 == 0:
            draw.text((left + (x - start_x) * cell + cell / 2, top - 20), str(x + 1), fill="#536176", font=_font(11), anchor="mt")
    for y in range(start_y, end_y):
        if y == start_y or y == end_y - 1 or (y + 1) % 5 == 0:
            draw.text((left - 8, top + (y - start_y) * cell + cell / 2), str(y + 1), fill="#536176", font=_font(11), anchor="rm")
    draw.text((18, top + height * cell + 14), "Cross = empty (no bead). White cell with code = white bead.", fill="#536176", font=_font(11))
    return image


def _palette_legend(pattern: dict) -> Image.Image:
    materials = pattern["statistics"]["materials"]
    columns, tile_width, row_height = 3, 220, 42
    rows = max(1, (len(materials) + columns - 1) // columns)
    image = Image.new("RGB", (columns * tile_width + 32, rows * row_height + 80), "white")
    draw = ImageDraw.Draw(image)
    draw.text((16, 14), "MARD 221 - bead counts (screen reference colors)", fill="#253047", font=_font(16))
    if not materials:
        draw.text((16, 55), "No beads: the pattern is empty.", fill="#536176", font=_font())
    for i, entry in enumerate(materials):
        x, y = 16 + (i % columns) * tile_width, 52 + (i // columns) * row_height
        draw.rectangle((x, y, x + 28, y + 28), fill=entry["hex"], outline="#A1AABA")
        draw.text((x + 40, y + 2), f"{entry['code']}  x {entry['count']}", fill="#253047", font=_font(14))
        draw.text((x + 40, y + 19), entry["hex"], fill="#657287", font=_font(11))
    return image


def _report(result: ConversionResult, grid_files: list[str]) -> str:
    pattern = result.pattern
    stats, grid = pattern["statistics"], pattern["grid"]
    title = html.escape(pattern["source"]["filename"])
    links = "".join(f'<li><a href="{html.escape(name, quote=True)}">{html.escape(name)}</a></li>' for name in grid_files)
    notes = "".join(f"<li>{html.escape(note)}</li>" for note in pattern["notes"])
    return f"""<!doctype html>
<html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Peabean 图纸预览 · {title}</title>
<style>
body{{font:16px/1.7 system-ui,sans-serif;max-width:1100px;margin:32px auto;padding:0 20px;color:#233047;background:#f5f7fb}}
section{{background:white;border-radius:14px;padding:20px;margin:20px 0}}img{{max-width:100%;height:auto;border-radius:6px}}
a{{color:#2262bd}}code{{background:#eef1f7;padding:2px 5px}}.pixels{{image-rendering:pixelated;background:repeating-conic-gradient(#e9edf2 0% 25%,white 0% 50%) 0/24px 24px}}
</style><h1>Peabean 拼豆转换结果</h1><p>{title}</p>
<section><strong>{grid['width']} × {grid['height']} 格 · {stats['bead_count']} 颗豆子 · {stats['color_count']} 种颜色 · {stats['empty_cells']} 个空格</strong>
<p>尺寸已保持原图比例。棋盘格和带叉格子表示空白，不需要放豆子；白色豆子有自己的色号。</p></section>
<section><h2>原图 / 网格采样 / 色卡映射</h2><img src="comparison.png" alt="原图、采样图和拼豆图纸对比"></section>
<section><h2>拼豆效果</h2><img class="pixels" src="preview.png" alt="拼豆效果预览"></section>
<section><h2>用料与图纸</h2><img src="palette.png" alt="色号与用量图例"><ul>{links}
<li><a href="materials.csv">材料清单 CSV</a></li><li><a href="pattern.json">可编辑图纸数据 JSON</a></li></ul>
<p>CSV 使用 UTF-8 BOM，方便用 Excel 打开；用量是准确格子数，未额外增加损耗。</p></section>
<section><h2>本次参数</h2><pre>{html.escape(json.dumps(pattern['settings'], ensure_ascii=False, indent=2))}</pre>
<ul>{notes}</ul><p>色卡为固定版本的社区参考数据，屏幕色值不等同于实物。此原型保留图片背景，不执行自动抠图。</p></section></html>"""


def export_result(result: ConversionResult, output_dir: str | Path) -> Path:
    """写入一个新目录或空目录，拒绝覆盖已有文件。"""
    output_dir = Path(output_dir)
    if output_dir.exists() and (not output_dir.is_dir() or any(output_dir.iterdir())):
        raise ValueError(f"输出目录不是空目录，请换一个路径以保留已有结果：{output_dir}")
    output_dir.mkdir(parents=True, exist_ok=True)
    pattern = result.pattern
    (output_dir / "pattern.json").write_text(json.dumps(pattern, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    factor = min(16, max(1, 1024 // max(result.preview.size)))
    result.preview.resize((result.preview.width * factor, result.preview.height * factor), Image.Resampling.NEAREST).save(output_dir / "preview.png")
    result.sampled.save(output_dir / "sampled.png")
    result.preview.save(output_dir / "pixels.png")
    _comparison(result).save(output_dir / "comparison.png")
    _palette_legend(pattern).save(output_dir / "palette.png")
    with (output_dir / "materials.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["色卡", "色号", "颜色名称", "HEX", "颗数"])
        for entry in pattern["statistics"]["materials"]:
            writer.writerow([pattern["palette"]["title"], entry["code"], entry["name"], entry["hex"], entry["count"]])
    width, height = result.preview.size
    grid_files: list[str] = []
    for start_y in range(0, height, 64):
        for start_x in range(0, width, 64):
            filename = "grid.png" if width <= 64 and height <= 64 else f"grid-r{start_y // 64 + 1}-c{start_x // 64 + 1}.png"
            _grid_page(pattern, start_x, start_y, min(start_x + 64, width), min(start_y + 64, height)).save(output_dir / filename)
            grid_files.append(filename)
    (output_dir / "report.html").write_text(_report(result, grid_files), encoding="utf-8")
    return output_dir.resolve()
