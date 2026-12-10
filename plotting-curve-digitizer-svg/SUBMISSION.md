# SUBMISSION — plotting-curve-digitizer-svg (`challenge-c429b75d`, v2)

## 好任务
本 Skill 面向「S05｜曲线图片的数据恢复与可编辑重绘」任务：在历史论文或报告仅存 PNG/JPG 曲线图/竖棒图而原始数据与作图工程文件丢失时，结合 `meta.json` 给定坐标刻度、轴类型（线性轴、`log10` 对数轴、按坐标框高度比例）与系列配色信息，恢复图面可辨认的 `(series, x, y)` 数据表，并重绘文字和数据图元均真实可编辑的纯矢量 `figure.svg`。明确不将其扩展为自然风景照、概念插画或复杂工程图矢量化，也不宣称恢复结果等同于丢失的原始仪器测量记录。

## 好作品
相比 v1，v2 对真实测试容器接口与视觉抽取管线做了四项关键重构：
1. **Harbor 全路径与多元 `meta.json` 兼容**：根路径提供 `digitize.py` 入口兼容 `digitize.py <图片> <meta.json> <输出目录>` 直接调用；同时自动读取 `/input/case.json` 填充 `case_id` 与 `output_contract`；`_normalize_meta` 统一支持平铺范围、嵌套 `x_axis`/`y_axis`/`axes`、`x_ticks`/`y_ticks` 自动定标、中英文与 Matplotlib `tab:` 配色名以及三种纵轴模式（`linear`/`log10`/`box_height_ratio`）。
2. **开/闭坐标框鲁棒定标**：基于最长中性暗灰连通线段检测左右/底/顶脊线（可容忍曲线穿轴断点），天然适配缺顶边和缺右边的双脊线（open 2-spine）论文附图，避免硬编码默认边距导致标定漂移。
3. **RGB+HSV 最近邻分类与交叉追踪**：对彩色系列自动屏蔽中性灰黑网格线/坐标文字，采用逐列质心速度延续追踪处理多曲线交叉，并支持 `1–2 px` 极细竖棒/离散柱状图检测及可选 `--debug-overlay` 叠加点自查图。
4. **纯矢量 `figure.svg` 与确定性门禁**：仅生成语义化 `<polyline>`/`<rect>`（附 `data-series` 属性）与可编辑 `<text>`（标题、轴标签、刻度与图例），零 `<image>` 位图嵌入；`scripts/validate_output.py` 在交付前自动核查 `data.csv`、SVG XML 与 `result.json` 契约。

## 好效果
通过升级后的 `examples/self_test.py` 在临时沙盒构建三类独立合成验证图完成实测（不依赖网络）：
1. **双曲线开放双脊线图（线性轴 + 中文配色名 `"红"`/`"蓝"` + `x_ticks`/`y_ticks` + 图内图例屏蔽）**：两曲线恢复均方绝对误差均小于 `2.0`，精确避开内嵌图例框污染；
2. **对数纵轴单曲线图（嵌套 `x_axis`/`y_axis` + `y_scale: "log10"`，横跨 `1` 至 `1000`）**：恢复值相对真实指数曲线的最大相对误差低于 `15%`；
3. **按坐标框高度比例竖棒图（`y_scale: "box_height_ratio"` + `1-2 px` 细竖棒）**：4 根竖棒位置与高度比例误差小于 `0.03`，输出纯矢量 `<rect data-series=...>` 与零 `<image>` 通过 `validate_output.py`（`passed: true`, `error_count: 0`）。
以上仅报告本地合成样例脚本验证结果，隐藏评测集实测得分以平台 Harbor 评测为准。
