"""颜色空间与匹配。Lab 使用 sRGB / D65，距离是 ΔE76。"""

from __future__ import annotations

import numpy as np


def rgb_to_lab(rgb: np.ndarray) -> np.ndarray:
    """输入 (..., 3) 的 0～255 sRGB，输出相同形状的 CIELAB。"""
    srgb = np.asarray(rgb, dtype=np.float64) / 255.0
    linear = np.where(srgb <= 0.04045, srgb / 12.92, ((srgb + 0.055) / 1.055) ** 2.4)
    matrix = np.array(
        [[0.4124564, 0.3575761, 0.1804375],
         [0.2126729, 0.7151522, 0.0721750],
         [0.0193339, 0.1191920, 0.9503041]]
    )
    xyz = linear @ matrix.T / np.array([0.95047, 1.0, 1.08883])
    delta = 6 / 29
    f = np.where(xyz > delta**3, np.cbrt(xyz), xyz / (3 * delta**2) + 4 / 29)
    return np.stack(
        [116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])],
        axis=-1,
    )


def color_coordinates(rgb: np.ndarray, distance: str) -> np.ndarray:
    if distance == "lab":
        return rgb_to_lab(rgb)
    if distance == "rgb":
        return np.asarray(rgb, dtype=np.float64)
    raise ValueError("颜色距离只能使用 lab 或 rgb")


def nearest_colors(points: np.ndarray, palette: np.ndarray) -> np.ndarray:
    """分块匹配，避免一次建立像素数 × 色卡数 × 3 的巨大数组。"""
    indices = np.empty(len(points), dtype=np.int32)
    for start in range(0, len(points), 1024):
        block = points[start : start + 1024]
        distances = np.sum((block[:, None, :] - palette[None, :, :]) ** 2, axis=-1)
        indices[start : start + len(block)] = np.argmin(distances, axis=1)
    return indices


def select_limited_palette(
    initial_indices: np.ndarray, palette: np.ndarray, max_colors: int | None
) -> np.ndarray:
    """频次加权的贪心选色，再由调用方把原始格子重新映射到所选色卡。

    每轮选择能最大幅度降低已有颜色加权平方误差的色号；这比直接保留
    最常见的 K 色更能照顾小面积对比色，但不理解眼睛等语义细节。
    """
    used, counts = np.unique(initial_indices, return_counts=True)
    if max_colors is None or len(used) <= max_colors:
        return used
    coordinates = palette[used]
    squared = np.sum((coordinates[:, None, :] - coordinates[None, :, :]) ** 2, axis=-1)
    weights = counts.astype(np.float64)
    # 第一个色号选取加权总误差最小的代表色；并列时按色卡顺序确定。
    first = int(np.argmin(weights @ squared))
    selected = [first]
    best = squared[:, first].copy()
    while len(selected) < max_colors:
        errors = weights @ np.minimum(best[:, None], squared)
        errors[selected] = np.inf
        candidate = int(np.argmin(errors))
        selected.append(candidate)
        best = np.minimum(best, squared[:, candidate])
    return np.sort(used[selected])
