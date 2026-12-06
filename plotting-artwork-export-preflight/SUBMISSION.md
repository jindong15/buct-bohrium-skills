# Submission Overview (`plotting-artwork-export-preflight`)

## 好任务
本 Skill 面向 **“科研绘图·规范导出与文件检查”** 任务：针对科研作图脚本在预览正常但导出后容易出现边缘文字裁切、字体未嵌入、物理尺寸/DPI/色彩空间（RGB/CMYK/灰度）/压缩方式不达标，以及缺乏真实落盘预检的痛点。
- **典型输入**：技术要求配置文件（JSON，含 `file_name`、格式、物理尺寸、DPI、色彩模式、压缩、字体、线宽与体积上限）及提供 `make_figure()` 函数的 Python 作图脚本。
- **期望产出**：按规范导出的真实 `TIFF`/`PDF`/`EPS` 图稿文件、基于落盘文件实测生成的 `preflight.json`（含逐项 `required`、`measured`、`pass` 与汇总 `all_pass`）及统一 `result.json`。
- **不处理范围**：不新增科学数据分析或重设计科研内容；不虚构未在外部软件实测的兼容性，不通过仅改文件头 DPI 或简单插值谎称恢复原生高分辨率细节。

## 好作品
- **入口 `SKILL.md`**：约定 `export_artwork.py <要求.json> <作图脚本.py> <输出目录>` 标准调用、矢量字体（Type 42）与防裁切导出规范、以及实测落盘预检原则。
- **核心脚本 `scripts/export_artwork.py`**：
  - 在加载 `make_figure()` 前配置 `matplotlib` 字体、线宽与 DPI 参数，调用 `make_figure()` 后按需调整物理画布尺寸、最小线宽与安全留白，再分别针对 `TIFF`（经由 `PIL.Image` 精确控制 `RGB/CMYK/L`、去透明白底合成、`lzw/deflate/packbits` 压缩与 `(dpi, dpi)` 元数据）、`PDF` 和 `EPS` 完成导出。
  - 导出后**回读真实落盘文件**（`PIL.Image` 读取 TIFF 像素尺寸/DPI/色彩模式/压缩方式；纯标准库解析 PDF `/MediaBox`、`/Font` 矢量流与 EPS `%%BoundingBox`），逐项比对 `required` 与 `measured` 生成 `preflight.json` 与 `result.json`。

## 好效果
- 已在离线 Python 环境下通过 `examples/self_test.py` 端到端测试：
  - 验证正例：合成 `85 mm × 60 mm`、`300 dpi`、`RGB`、`lzw` 压缩的 `TIFF` 图稿导出，脚本回读真实 TIFF 文件头测得 `1004 × 709 px`（`85.01 × 60.03 mm`）、`300.0 dpi`、`RGB`、`tiff_lzw`，`preflight.json` 全部通过（`all_pass: true`）。
  - 验证负例：当配置限制 `max_size_mb = 0.0001` 时，脚本如实测出超出体积上限并在 `preflight.json` 中诚实输出 `pass: false`、`all_pass: false`（退出码 `1`）。
- **已知限制**：完整 `matplotlib` 矢量图渲染依赖运行环境安装 `matplotlib`；纯文本环境下的 EPS/PDF 字体细节检查基于文件结构标记，未调用外部 Adobe/Ghostscript 渲染器。
