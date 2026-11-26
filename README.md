# Peabean · 拼豆图纸与个人作品库

## FastAPI 后端

账号、邮箱验证、个人仓库、文件夹、标签、版本、回收站、分享和后台转换接口已接入。

```bash
cd /Users/a5151/peabean-web
uv sync --locked
uv run peabean-server
```

打开 http://127.0.0.1:8000/docs。默认本地 SQLite + 后台任务 + 文件邮件，可直接开始调接口。

**注册后需要验证邮箱**：在 `data/mail/*.eml` 查看验证链接，打开并确认，再用 Swagger 的 Authorize 登录。没有默认账号或默认管理员密码。

完整使用、MySQL + Redis + ARQ、Docker Compose、接口流程和数据规则见 **[后端说明](docs/BACKEND.md)**。

后端按路由、服务、ORM 模型、请求结构、基础设施和后台任务分层，见 **[目录与阅读顺序](docs/ARCHITECTURE.md)**。

下方保留算法 CLI 的用法。

图片转换模块也可以独立通过命令行使用，不需要数据库、服务器或模型 API。

## 立即试一张图片

本机已有 `uv`。在终端执行：

```bash
cd /Users/a5151/peabean-web
uv sync
uv run peabean "/图片的完整路径/你的图片.png"
```

也可以把图片放进 `inputs/`：

```bash
uv run peabean "inputs/头像.png" --width 64
```

默认把长边缩放为 64 颗，按比例计算另一边；有宽度参数时按指定宽度计算高度。完成后，终端打印输出目录。用 Finder 打开其中的 **`report.html`**，即可离线查看原图、采样结果、拼豆效果、用料图例和网格图链接。

同一图片重复运行会自动使用新目录，不覆盖上次结果。中文和带空格路径请用引号包住。输入路径必须替换成你自己的实际图片文件。

仓库还提供了合成示例 `examples/demo.png`，可先检查环境：

```bash
uv run peabean examples/demo.png
```

已经生成的示例结果在 `outputs/demo/report.html`。

## 建议这样比较效果

```bash
# 首次：默认 Lab 色差匹配，最多 32 色，长边 64 颗
uv run peabean "inputs/头像.png"

# 更精细：长边 96 颗，最多 48 色
uv run peabean "inputs/头像.png" --long-edge 96 --max-colors 48

# 不限颜色：保留当前色卡范围内的最近颜色，检查限色是否损失细节
uv run peabean "inputs/头像.png" --width 64 --max-colors 0

# 像素画：最近邻采样；原图宽 32 像素时指定 32 可避免重采样
uv run peabean "inputs/像素画.png" --width 32 --mode pixel --max-colors 0

# 轻度轮廓增强（默认关闭）
uv run peabean "inputs/头像.png" --width 64 --outline 0.5

# 将原有透明部分铺成白色豆子；不会自动删除图片已有背景
uv run peabean "inputs/透明图.png" --background '#FFFFFF'

# 指定一个新目录，适合保存不同实验结果
uv run peabean "inputs/头像.png" --width 64 --output outputs/first-test

# 查看全部参数
uv run peabean --help
```

| 参数 | 默认值 | 含义 |
| --- | --- | --- |
| `--long-edge` | `64` | 图纸长边颗数，与 `--width`、`--height` 互斥 |
| `--width` / `--height` | 不指定 | 只指定一边，另一边保持比例计算 |
| `--max-colors` | `32` | 最多用色数，`0` 表示不限色；实际可能更少 |
| `--mode` | `area` | `area` 区域采样；`pixel` 最近邻采样 |
| `--distance` | `lab` | `lab` 是 CIELAB ΔE76；`rgb` 作为基础对照 |
| `--outline` | `0` | 轮廓增强，范围 0～2；先尝试 0.5 |
| `--alpha-threshold` | `128` | 缩放后 alpha 低于该值的格子不放豆子，范围 1～255 |
| `--background` | 不指定 | 保留透明空白；指定 `#RRGGBB` 则先铺底色 |
| `--output` | 自动命名 | 新目录或空目录，已有结果不会覆盖 |

## 会得到哪些文件

| 文件 | 用途 |
| --- | --- |
| `report.html` | 双击打开的离线结果页面，建议先看这个 |
| `comparison.png` | 原图、网格采样、最终色卡结果的横向比较 |
| `preview.png` | 最近邻放大的透明背景拼豆效果图 |
| `pixels.png` | 原始网格分辨率的结果，一像素等于一颗豆子 |
| `sampled.png` | 匹配色卡前的网格采样结果，便于定位颜色变化原因 |
| `grid.png` | 带色号、坐标、每十格粗线的网格图 |
| `grid-r*-c*.png` | 超过 64×64 格时，分成最多 64×64 的图块，坐标连续 |
| `palette.png` | 按数量排列的色号及用量图例 |
| `materials.csv` | 带 UTF-8 BOM 的材料清单，可用 Excel 打开 |
| `pattern.json` | 网格色号、空白状态、完整色卡快照、参数、来源和用量 |

网格上的叉号表示**不放豆子的空白格**；白色豆子有色号，计入总颗数。材料清单没有擅自增加损耗。色卡未提供颜色名称时留空，按色号辨认。

## 当前边界

- 支持 JPEG、PNG、静态 WebP；动画、SVG、HEIC 等要先转成静态 PNG。
- 单文件最多 20 MiB，输入最多 2500 万像素；图纸任意一边最多 256 颗。
- 默认保持比例，整数颗数会有四舍五入；特别细长的图片会保证短边至少一格。
- 默认保留图片已有背景，不做自动抠图；透明 PNG 的空白能够保留。
- 限色是确定性的加权贪心近似，会尽量降低色差，但不理解眼睛、文字等重要细节。请和 `--max-colors 0` 的结果比较。
- 轮廓增强是 alpha 加权的轻度锐化，不会凭空恢复低分辨率细节。
- 当前 Lab 匹配是 **ΔE76，不是 CIEDE2000**；目前不加入抖动。采样阶段仍是 sRGB 编码值上的 BOX/最近邻，后续可比较线性光采样等方案。
- 结果文件和参数可复现；不同依赖版本可能影响边缘采样，安装使用 `uv.lock` 固定依赖。
- 色卡是社区整理的屏幕参考色值，不等同于厂商实测；真实豆子以实物为准。数据来源与许可见 `THIRD_PARTY_NOTICES.md`。
- FastAPI 已提供上传、账户、作品库及网格保存接口；网页交互、PDF 和 Agent 后续接入。

## 代码阅读顺序

```text
src/peabean/
├── palette.py       # 色卡数据结构、读取、校验和版本
├── color.py         # sRGB → Lab、最近色、限色
├── converter.py     # 参数、读图、透明处理、采样、完整转换
├── exports.py       # 对比图、网格图、JSON、CSV、离线报告
├── cli.py           # 命令行参数与友好错误提示
└── data/            # 固定色卡与第三方许可
tests/               # 算法和输出一致性的关键回归检查
```

Python 里可以直接调用转换逻辑，后面 FastAPI 也调用同一入口：

```python
from peabean import ConversionOptions, convert_image, export_result

result = convert_image(
    "inputs/头像.png",
    ConversionOptions(width=64, max_colors=32),
)
print(result.pattern["statistics"])
export_result(result, "outputs/python-example")
```

`pattern.json` 使用 `schema_version: 1`；`grid.cells[y][x]` 是色号字符串或 `null`。色卡完整快照内嵌在文件里，之后色卡更新也不改变已经导出的图纸。

## 检查

```bash
uv run python -m unittest discover -s tests -v
```

目前的回归检查覆盖比例、EXIF 方向、透明边缘、空白与白豆区分、有效色号、限色、确定性、材料统计、图块导出及错误输入。合成图片验证不能代替真实图片和实际拼制反馈。
