# 科研数据可视化 Skill 提交说明（`data-research-viz-pub` v4）

## 好任务
科研数据可视化并非“随便画一张图”，而是从数据口径核对（数据表与字典表分离、ID 列剔除、缺失/异常/重复记录披露）、图表类型选型、视觉通道编码（位置/长度/色盲友好配色/形状区分）、完整统计与单位标注（精确 95% CI、Welch ANOVA/BH-FDR、`n=`、独立图注）到发表级导出（可编辑矢量 SVG/PDF 与 `>= 300 DPI` 位图）的完整证据链。基础 Agent 常见失误包括：误绘 `data_dictionary` 表或顺序 ID 列、无序分组强行画折线或饼图、截断柱状图基线误导差异、红绿配色在色盲或灰度打印下失效、误差线定义缺失、导出低分辨率位图且无法核对图上数值与原始 SQLite/CSV 是否一致。本作品构建一套快速、端到端可复跑、可核验的发表级双面板（`a` + `b`）科研出图 Skill。

## 好作品
`data-research-viz-pub` v4 保留 v1（`77.00` 分基线）极速一键式出图与严格回源对账的核心优势，并升级为**双面板（`a` + `b`）发表级出图引擎**，原生支持 **SQLite（`.db`/`.sqlite`/`.sqlite3`）、CSV/TSV 与纯标准库 `.xlsx`**：
1. **`scripts/inspect_viz_case.py`**：自动分离数据表与字典/参考表、剔除 `id`/`row_id`/顺序整数 ID 列、识别整数编码类别列（`target`/`class`/`cultivar`/`species`/`y`/`origin`/`variety`）、从表头与字典提取单位、校验 SQLite 与 CSV 快照一致性（`snapshot_parity`），输出含入选理由与被拒绝备选方案的 `viz_plan_digest.md`。
2. **`scripts/render_pub_figure.py`**：
   - 采用 Okabe-Ito 色盲与灰度双安全色板（`#0072B2`、`#D55E00`、`#009E73`、`#CC79A7`、`#E69F00`、`#56B4E9`）叠加不同标记形状，支持 `matplotlib` 与纯标准库 SVG+300 DPI PNG 双后端自动切换；
   - **分组比较双面板**（如 Iris / Wine）：Panel `a` = 箱线图 + 抖动散点 + 均值 ± 精确 Student-`t` 95% CI + `n=` + Welch ANOVA (`F`/`p`/`η²`)；Panel `b` = 前 2 个最显著区分特征散点图与加粗质心；
   - **连续多变量双面板**（如 Concrete）：Panel `a` = 最强预测变量散点 + OLS 拟合线 + 95% 置信带 + `r`/`ρ`/`R²`/`p`/`n=`；Panel `b` = 全量预测变量横向相关森林图（Fisher-z 95% CI + BH-FDR 显著性标记）；
   - 同步交付 `figure_main.svg`（可编辑 `<text>`、零嵌入 `<image>`）、`>= 300 DPI` `figure_main.png`（有 `matplotlib` 时附 `figure_main.pdf`）、可一键复跑的 `reproduce_figure.py`、独立图注 `figure_caption.md`、含去重敏感性对比的 `figure_data_manifest.json` 及 merge-safe 严格有限 `result.json`（`allow_nan=False`）。
3. **`scripts/audit_pub_figure.py`**：校验原输入 SHA-256 不可篡改、SVG XML 与 `<text>`、PNG `pHYs` DPI 标头、图注完整要素、严格有限 JSON、Harbor `output_contract` 全覆盖，并**独立重读原始 SQLite/CSV/XLSX 逐项复算均值/样本量/相关系数（容差 `<= 1e-4`）**。

## 好效果
相比基础 Agent 与无审计脚本，本 Skill 在三方面实现稳定增益：
1. **双面板信息密度与统计严谨度显著提升**：同时呈现主检验与多特征全局视图（均值±精确 `t` CI、Welch ANOVA、Fisher-z CI、BH-FDR、去重敏感性），杜绝单一散点或截断柱误导；
2. **发表级双格式交付与 1-to-1 回源对账**：矢量 SVG + 300 DPI PNG + `reproduce_figure.py` 齐全，并通过 `audit_pub_figure.py` 证明图上每个统计量与原始 SQLite/CSV 完全一致（容差 `<= 1e-4`）；
3. **本地双环境自测**：在临时 SQLite 分组库（含整数编码类别与字典干扰表）及连续多变量 CSV（含重复行）上通过 `rc=0` 全项校验，并精准拦截篡改数值与缺失图注要素等负向测试。正式得分以平台 Harbor 评测为准。
