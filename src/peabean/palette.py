"""读取固定色卡快照，校验色号及屏幕参考色值。"""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from importlib.resources import files
import json
from pathlib import Path


@dataclass(frozen=True, slots=True)
class BeadColor:
    code: str
    rgb: tuple[int, int, int]
    name: str = ""

    @property
    def hex(self) -> str:
        return "#" + "".join(f"{channel:02X}" for channel in self.rgb)

    def to_dict(self) -> dict:
        return {"code": self.code, "name": self.name, "hex": self.hex, "rgb": list(self.rgb)}


@dataclass(frozen=True, slots=True)
class Palette:
    id: str
    title: str
    version: str
    colors: tuple[BeadColor, ...]
    source: dict

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "title": self.title,
            "version": self.version,
            "source": self.source,
            "colors": [color.to_dict() for color in self.colors],
        }


def load_palette(path: str | Path | None = None) -> Palette:
    """默认读取随包分发的 MARD 221；运行时不访问网络。"""
    if path is None:
        raw = files("peabean").joinpath("data/mard221.json").read_bytes()
    else:
        raw = Path(path).read_bytes()
    data = json.loads(raw)
    colors: list[BeadColor] = []
    codes: set[str] = set()
    for entry in data["colors"]:
        if entry.get("unidentified") or entry.get("transparency"):
            continue
        code = entry["code"]
        rgb = entry["rgb"]
        # 有 alpha 的色卡条目必须明确不透明，不能把透明豆当成普通豆。
        if len(rgb) == 4 and rgb[3] != 255:
            continue
        if not isinstance(code, str) or not code or code in codes:
            raise ValueError(f"色卡包含空色号或重复色号：{code!r}")
        if len(rgb) not in (3, 4) or any(type(v) is not int or not 0 <= v <= 255 for v in rgb):
            raise ValueError(f"色号 {code} 的 RGB 必须是 0～255 的整数")
        color = BeadColor(code, tuple(rgb[:3]), entry.get("name", ""))
        if "hex" in entry and entry["hex"][:7].upper() != color.hex:
            raise ValueError(f"色号 {code} 的 HEX 与 RGB 不一致")
        colors.append(color)
        codes.add(code)
    if not colors:
        raise ValueError("色卡没有可用于自动匹配的不透明颜色")
    return Palette(
        id=data["id"],
        title=data["title"],
        version="sha256:" + sha256(raw).hexdigest(),
        colors=tuple(colors),
        source=data.get("source", {}),
    )
