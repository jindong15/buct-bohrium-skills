# 科研数据可视化 Skill 提交说明（`data-research-viz-pub`）

## 好任务
科研数据可视化并非“随便画一张图”，而是从数据口径核对（缺失、异常、重复记录）、图表类型选型、视觉通道编码（位置/长度/色盲友好配色/形状区分）、完整统计与单位标注（误差线定义、`n=`、统计检验值、独立图注）到发表级导出（矢量 SVG/PDF 与 `>= 300 DPI` 位图）的完整证据链。基础 Agent 常见失误包括：无序分组强行画折线或饼图、截断柱状图基线误导差异、红绿配色在色盲或灰度打印下失效、误差线不标明是 SD 还是 95% CI、导出低分辨率位图且无法核对图上数值与原始数据表是否一致。本课题构建一套端到端可复跑、可核验的发表级科研出图 Skill。

## 好作品
`data-research-viz-pub` 原生支持 **SQLite 数据库（`.db`/`.sqlite`/`.sqlite3`）** 与 CSV/TSV 表格输入，自动在 `matplotlib` 出版引擎与纯 Python 标准库矢量 SVG + 300 DPI PNG 引擎之间无缝切换，由三大核心脚本与规范手册组成：
1. **数据画像与图型选型（`scripts/inspect_viz_case.py`）**：读取 SQLite/CSV 表结构、缺失与完全重复计数，根据变量类型与分析目的生成推荐图型、编码映射表及被拒绝备选图型的理由（`viz_profile.json` 与 `viz_plan_digest.md`）。
2. **发表级双格式出图引擎（`scripts/render_pub_figure.py`）**：
   - 采用 Okabe-Ito 色盲友好与灰度可辨色板（`#0072B2`、`#D55E00`、`#009E73`、`#CC79A7`、`#E69F00`、`#56B4E9`）叠加不同标记形状；
   - 自动渲染分组比较图（含均值、95% CI 误差棒、个体观测散点、`n=` 标注）或连续变量散点+线性回归图（含 Pearson r、$R^2$、方程与 `n=`）；
   - 同步输出可编辑矢量 `figure_main.svg`（可编辑 `<text>`、零嵌入位图）、`>= 300 DPI` 高清 `figure_main.png`（有 `matplotlib` 时附带 `figure_main.pdf`）、可独立阅读的 `figure_caption.md`、完整数据坐标清单 `figure_data_manifest.json` 及 Harbor `result.json`。
3. **图件与源数据一致性审计器（`scripts/audit_pub_figure.py`）**：解析 SVG XML 结构与 `<text>` 节点、校验 PNG 分辨率与 `pHYs` DPI 标头、独立重读原始 SQLite/CSV 复算全部聚合数值并与图件清单逐项比对（容差 `<= 1e-4`），同时核验独立图注与 Harbor `output_contract`。

适用条件：科研分组比较、相关性/回归趋势与分布展示的发表级静态二维图表生成；不负责三维分子渲染或交互式网页大屏制作。

## 好效果
相较基础 Agent 直接调用默认绘图代码，本 Skill 在三方面实现稳定增益：
1. **选型有依据、编码无障碍**：每张图均附带入选/拒绝图型对照与 Okabe-Ito 色盲+灰度双安全编码，杜绝截断柱基线与无意义饼图。
2. **双格式发表级交付与图数一致**：同步交付可编辑矢量 SVG 与 300 DPI PNG，并通过 `audit_pub_figure.py` 证明图上每个均值、置信区间、样本量或回归系数与原始 SQLite/CSV 完全一致。
3. **本地端到端自测（`examples/self_test.py`）**：在临时真实 SQLite 数据库（分组比较）与 CSV（连续散点回归）上生成 SVG+300 DPI PNG 并通过 `rc=0` 全项校验；负向测试篡改清单数值和图注缺失误差棒定义，均被审计脚本精准拦截（`rc=1`）。正式案例评测分数以平台实际运行为准。
