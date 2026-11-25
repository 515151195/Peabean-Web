"""命令行只负责参数和文件输出，转换算法可以独立复用。"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

from .converter import ConversionOptions, convert_image
from .exports import export_result


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="peabean",
        description="将 JPEG / PNG / 静态 WebP 转成 MARD 221 拼豆图纸；默认保持图片比例。",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("image", type=Path, help="图片文件路径，中文或空格路径请加引号")
    dimensions = parser.add_mutually_exclusive_group()
    dimensions.add_argument("--width", type=int, help="图纸宽度（颗），高度按比例计算")
    dimensions.add_argument("--height", type=int, help="图纸高度（颗），宽度按比例计算")
    dimensions.add_argument("--long-edge", type=int, default=64, help="图纸长边（颗），未指定宽高时生效，最大 256")
    parser.add_argument("--max-colors", type=int, default=32, help="最多使用几种颜色；0 表示不限色")
    parser.add_argument("--mode", choices=("area", "pixel"), default="area", help="area 适合照片/插画；pixel 使用最近邻，适合像素画")
    parser.add_argument("--distance", choices=("lab", "rgb"), default="lab", help="lab 使用 ΔE76，rgb 用于比较基础颜色距离")
    parser.add_argument("--outline", type=float, default=0.0, help="轮廓增强强度，0～2，0 关闭，建议先试 0.5")
    parser.add_argument("--alpha-threshold", type=int, default=128, help="alpha 低于此值的格子为空白，范围 1～255")
    parser.add_argument("--background", help="将透明部分铺成指定背景，例如 '#FFFFFF'；不指定则保留空白")
    parser.add_argument("--output", type=Path, help="输出目录，必须是新目录或空目录；默认在 outputs 下自动命名")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    if args.max_colors < 0:
        parser.error("--max-colors 不能为负数；0 表示不限色")
    options = ConversionOptions(
        width=args.width, height=args.height, long_edge=args.long_edge,
        mode=args.mode, distance=args.distance,
        max_colors=None if args.max_colors == 0 else args.max_colors,
        alpha_threshold=args.alpha_threshold, background=args.background, outline=args.outline,
    )
    try:
        if args.output is not None and args.output.exists() and (not args.output.is_dir() or any(args.output.iterdir())):
            raise ValueError("指定的输出目录已存在且不为空；请换一个 --output，已有结果不会被覆盖")
        result = convert_image(args.image, options)
        grid = result.pattern["grid"]
        output = args.output
        if output is None:
            base = Path("outputs") / f"{args.image.stem}-{grid['width']}x{grid['height']}"
            output = base
            suffix = 2
            while output.exists():
                output = base.with_name(f"{base.name}-{suffix}")
                suffix += 1
        destination = export_result(result, output)
    except (ValueError, OSError) as exc:
        print(f"转换失败：{exc}", file=sys.stderr)
        return 2
    stats = result.pattern["statistics"]
    print(f"转换完成：{grid['width']} × {grid['height']} 格，{stats['bead_count']} 颗，{stats['color_count']} 色，{stats['empty_cells']} 个空白格")
    print(f"输出目录：{destination}")
    print(f"请双击查看：{destination / 'report.html'}")
    for note in result.pattern["notes"]:
        print(f"提示：{note}")
    return 0
