# Submission Overview (`plotting-fluorescence-panel-scalebar`)

## 好任务
本 Skill 面向 **“科研绘图·荧光显微组图与比例尺”** 任务：解决多样品多通道荧光显微拼图中常见的“通道顺序错乱、不同样品各自拉伸亮度导致强弱不可比、比例尺未按物理像素尺寸换算、以及组图裁剪拉伸或文字不可编辑”等问题。
- **典型输入**：`figure.json` 组图配置与多页 16 位灰度 TIFF 显微图像（含 OME-XML 或同名 JSON 元数据）。
- **期望产出**：位图+可编辑文字的 `figure.svg`、`figure.pdf`、300 dpi `figure.png`、记录实测元数据与显示范围的 `figure_info.json`，以及 `result.json`。
- **不处理范围**：不擅自裁剪或非等比拉伸视野，不用生图模型重绘或篡改显微结构，不增加细胞计数/图像分割等额外分析。

## 好作品
- **入口 `SKILL.md`**：定义通道/物理像素尺寸读取、跨样品同通道统一显示范围、伪彩与加性 Merge 合成、比例尺严格换算以及原视野原比例保留规范。
- **核心脚本 `scripts/make_figure.py`**：
  - 使用 `PIL.Image`（`ImageSequence`）逐页读取 16 位灰度 TIFF，并自动解析 OME-XML（`PhysicalSizeX`/`PhysicalSizeXUnit`）或 JSON 元数据完成 `nm → µm` 单位换算。
  - 若配置未显式指定显示范围，跨全部样品统计同一通道的全局 `[vmin, vmax]` 并统一映射，保证不同样品荧光强度严格可比；按 `scale_bar_um / pixel_size_um` 精确绘制比例尺。
  - 导出含可编辑 `<text>` 与内嵌无损位图的 `figure.svg`、300 dpi `figure.png`、`figure.pdf` 及详实 `figure_info.json`。

## 好效果
- 已在离线 Python 环境下通过 `examples/self_test.py` 端到端测试：
  - 在临时目录下合成 2 个含 OME-XML（`PhysicalSizeX="0.5" µm`）的双通道 16 位 TIFF 样品，运行 `make_figure.py` 验证同通道显示范围跨样品一致、比例尺精确换算为 `40.0 px`（`20 µm`）、`figure.png` 实测 `300 dpi`、`figure.pdf` 与可编辑 `figure.svg` 均完整生成。
- **已知限制**：高度非标的私有显微格式需先转为标准多页 TIFF 或在 `figure.json` 中显式提供元数据。
