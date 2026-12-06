# Submission Overview (`plotting-curve-digitizer-svg`)

## 好任务
本 Skill 面向 **“科研绘图·曲线图片的数据恢复与可编辑重绘”** 任务：解决历史科研资料仅存 PNG/JPG 折线图或竖棒图、缺少原始数据表与可编辑矢量图稿的痛点。
- **典型输入**：PNG/JPG 二维折线图或竖棒图，及提供坐标范围、轴类型（线性/对数/坐标框高度比例）、轴标题与各系列名称/颜色的 `meta.json`。
- **期望产出**：表头固定为 `series,x,y` 的 `data.csv`、文字与数据对象均真正可编辑的纯矢量 `figure.svg`（严禁内嵌原位图），以及统一 `result.json`。
- **不处理范围**：不宣称找回原始实验测量记录；不处理自然照片、概念插画或复杂工程图纸矢量化。

## 好作品
- **入口 `SKILL.md`**：定义 `digitize.py <图片> <meta.json> <输出目录>` 标准调用、坐标标定与颜色系列分离原则、以及纯矢量 SVG 零位图嵌入规范。
- **核心脚本 `scripts/digitize.py`**：
  - 使用 `PIL.Image` 自动扫描深色横/纵坐标轴边框定位绘图区 `(x0, y0, x1, y1)`，支持线性轴、对数轴（`log10`）及坐标框高度比例（`box_height_ratio`）标定。
  - 按 `meta.json` 指定的十六进制/RGB/常见颜色名在 RGB 空间匹配分离各曲线或竖棒系列，折线图按列采样中位像素坐标、竖棒图聚类提取棒顶高度，导出 `data.csv`（`series,x,y`）。
  - 纯 Python XML 生成标准 SVG，所有坐标轴、刻度、图例与曲线/竖棒均为独立 `<line>`、`<polyline>`、`<rect>` 与可编辑 `<text>` 元素，零 `<image>` 标签。

## 好效果
- 已在离线 Python 环境下通过 `examples/self_test.py` 端到端测试：
  - 在临时目录下合成双系列（蓝色与红色）PNG 折线图与配套 `meta.json`，运行 `digitize.py` 成功定位坐标框、准确分离两个系列并恢复 `(x, y)` 数值（均方误差内精确还原曲线走势），生成的 `figure.svg` 经检查含真实 `<polyline>` 与可编辑 `<text>` 元素且无 `<image>` 嵌入。
- **已知限制**：极端低对比度、密集网格线遮挡或图例颜色完全重合的复杂图像可能出现局部像素串扰，需在 `meta.json` 中提供清晰系列配色。
