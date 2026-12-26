# SUBMISSION — data-research-viz-pub (`challenge-9562cc8d`, v3)

## 好任务
本 Skill 面向「科研数据可视化」任务（支持 SQLite 数据库与 CSV/TSV/`.xlsx` 快照）：解决通用 Agent 误把数据字典当数据绘制、忽略单位与样本量、使用色盲不友好配色、输出不可编辑嵌图 SVG，以及图注数值与原始统计脱节的问题。

## 好作品
`data-research-viz-pub` v3 移除此前 49 KB 的黑盒脚本，升级为**轻量探查 + 可组合出版级绘图工具库 + 非破坏性对账审计** Co-Pilot：
1. **`scripts/inspect_viz_case.py`**：记录原文件 SHA-256，分离数据表与字典表，自动提取表头/字典单位并剔除 ID 列。
2. **`scripts/pub_viz_toolkit.py`**：提供 Okabe-Ito 色盲友好配色与差异化点型、精确 Student-`t` CI、分组抖动+均值 95% CI、散点+OLS 95% 置信带、森林图、显著性括号、`>= 300 DPI` PNG + 纯矢量 SVG 双导出（无 matplotlib 时纯标准库 SVG 兜底）以及 `FigureManifest`。
3. **`scripts/audit_pub_figure.py`**：非破坏性校验 SHA-256、SVG 无嵌图、PNG 文件头、`figure_data_manifest.json` ↔ `figure_caption.md` 误差 `<= 1e-4` 对账以及严格有限 `result.json`。

## 好效果
通过 `examples/self_test.py` 在临时目录验证：SQLite+字典分离与单位提取（`MPa`）、双面板图/SVG 兜底导出、`FigureManifest` 对账全通过；SVG 嵌入位图 `<image>` 与图注数值漂移两项负向守卫精准阻断。
以上仅报告本地离线验证结果，正式得分以平台 Harbor 评测为准。
