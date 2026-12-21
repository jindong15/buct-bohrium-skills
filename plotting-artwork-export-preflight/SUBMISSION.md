# SUBMISSION — plotting-artwork-export-preflight (`challenge-aa714625`, v2)

## 好任务
本 Skill 面向「科研绘图·规范导出与文件检查（S06）」任务：解决科研图表在交互预览正常、导出交付期刊时常见的六类问题——物理宽度/高度偏差或图例/旋转刻度被裁边、透明对象/软蒙版违反 `transparency_allowed: false`、PDF/EPS 描边线宽（含网格线、刻度、误差棒、图例框）细于 `min_line_width_pt`、字体未按 `embed`（非 Type 3）/ `outline`（全转曲无字体）要求处理、TIFF 色彩空间/DPI/压缩标签错误，以及预检报告 `preflight.json` 未基于真实落盘文件量测。

## 好作品
v2 严格对齐官方 6.2–6.4 评测入口与输出契约：
1. **根目录直跑入口（`export_artwork.py` + `scripts/export_artwork.py` 包装）**：支持 `python -X utf8 export_artwork.py <要求.json> <作图脚本.py> <输出目录>`，仅依赖预装的 `matplotlib`、`numpy`、`Pillow`、`pymupdf`（`fitz`）、`pypdf`，零外部程序、零联网。
2. **全要素导出引擎**：
   - **精确尺寸与零裁边**：按 `width_mm` 与 `max_height_mm` 保持纵横比设定画布，通过 `fig.get_tightbbox(renderer)` 迭代内收坐标轴/外置图例与长刻度标签，关闭 `bbox_inches="tight"` 确保成图宽度误差远小于 `±0.5 mm` 且四边无裁切。
   - **白底透明拼合**：遍历全树 Artist（含 `Legend` 默认 `0.8` 透明框、`fill_between`、`scatter` colormap、`contour`、`imshow` RGBA 数组等），按 `c_out = alpha * c + (1 - alpha) * 1.0` 拼合至白底，同时保留 `alpha=0` / `'none'` 透明底不误填白。
   - **双层线宽与字体控制**：Artist 属性层 + `RendererPdf`/`RendererPS` 渲染钩子双层钳制非零描边线宽 `>= min_line_width_pt`（绝不改动 `lw=0` 的纯填充路径）；`embed` 模式下强制 `pdf.fonttype=42` / `ps.fonttype=42`，`outline` 模式下通过 `_draw_text_as_path` 实现全文本纯矢量转曲（零字体、零可提取文本）。
   - **TIFF 规范输出**：完整支持 `RGB` / `CMYK` / `Grayscale`、`LZW` 或无压缩以及真实 DPI 渲染与标签写入。
3. **真实落盘预检（`preflight.json`）**：顶层严格输出 `file`、`checks`、`all_pass`，并从真实输出文件读取格式、物理尺寸、有效 DPI（含 PDF 内嵌位图）、色彩模式、压缩格式、字体嵌入/转曲、最小描边线宽、`/ExtGState` `/ca`/`/CA`/`/SMask` 透明度及文件大小（`1 MB = 1024 × 1024` 字节）。

## 好效果
在隔离虚拟环境（`matplotlib 3.11.2`, `numpy 2.5.5`, `Pillow 13.0.0`, `pymupdf 2.3`, `pypdf 7.4.2`）中运行 `examples/self_test.py` 全部 **11 项**压力测试并全部通过（含 `plot`/`errorbar`/`fill_between(alpha=0.3)`/`bar`/`scatter(cmap, alpha=0.55)`/`contour`/`grid(alpha=0.3, lw=0.15)`/`minorticks`/旋转刻度/数学公式/外置 `framealpha=0.8` 图例及 RGBA `imshow`）：
1. TIFF RGB 300 dpi LZW（含四边 2 px 白边防裁切验证）通过；
2. TIFF CMYK 600 dpi LZW 通过；
3. TIFF Grayscale 300 dpi 无压缩通过；
4. PDF `embed`（`min_line_width_pt=0.5`，无透明度，无 Type 3，文字可提取，防裁切）通过；
5. PDF `outline`（`min_line_width_pt=0.75`，0 字体，0 可提取文本，渲染非空白，防裁切）通过；
6. PDF 内嵌 RGBA `imshow`（白底拼合，实测有效 `dpi >= 300`）通过；
7. EPS `embed`（`min_line_width_pt=0.5`，兼容 matplotlib 3.11 `showpage` 结尾）通过；
8. EPS `outline`（`min_line_width_pt=0.6`，零字体资源）通过；
9. 严苛 `max_height_mm=55` 限高测试通过；
10. 极小 `max_file_size_mb=0.0001` 负向用例如实返回 `all_pass: false`（退出码 `1`）；
11. `scripts/export_artwork.py` 包装器回归通过。
以上仅报告本地自测验证结果，正式得分以平台 Harbor 评测为准。
