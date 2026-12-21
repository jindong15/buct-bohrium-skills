# 科研数据可视化 Skill 提交说明（`data-research-viz-pub` v2）

## 好任务
本 Skill 面向「科研数据可视化」（`challenge-9562cc8d`），将真实的 SQLite 数据库（如 UCI Concrete / Iris / Wine）或 CSV/TSV/XLSX 表格转化为可直接用于投稿与正式汇报的双面板发表级图件、独立图注、复现脚本与全链路数据一致性审计记录。重点解决数据字典干扰选表、随手挑列忽略最强相关变量、硬编码 `1.96` 误差线、缺失统计检验与灵敏度说明、配色不兼容色盲/灰度打印、以及图上数值与源表对不上等高频问题。

## 好作品
`data-research-viz-pub` v2 包含三大纯 Python 3.8+ 标准库模块（同时自动利用 `matplotlib` 渲染高质 SVG/PDF/300 DPI PNG）：
1. **表角色分离、单位提取与特征排序（`scripts/inspect_viz_case.py` v2）**：自动识别并隔离 `data_dictionary`/`metadata` 等 `reference` 表，仅从 `data` 表出图并从字典/列名后缀解析真实单位；支持纯标准库 `.xlsx` 与 SQLite-vs-CSV `snapshot_parity` 核查；排除单调 ID 列；按组间方差比或 `|Pearson r|` 自动优选 Panel A 与 Panel B 变量。
2. **精确统计引擎与双面板发表级渲染（`scripts/render_pub_figure.py` v2）**：
   - 内置纯标准库精确 `_t_ppf_975(df)`、 regularized incomplete beta / F / t 尾概率、Welch One-Way ANOVA（`F`, `df`, `p`, `ω²`）、成对 Welch t + BH-FDR、Pearson `r`（Fisher-z 95% CI）、Spearman `ρ`（含平均秩结处理）及 Full-vs-Deduplicated 灵敏度分析；
   - 支持双后端（`matplotlib` 与纯标准库 SVG + `300 DPI` `pHYs` PNG）输出双面板图：**分组比较**（Panel A 抖动散点+均值±精确 95% CI+Welch/BH-FDR 括号；Panel B 次要特征分类散点）、**连续回归**（Panel A 最强预测因子+OLS+95% 置信带；Panel B 排序相关系数森林图）、**时间序列**与**分布直方图**；
   - 统一 Okabe-Ito 色盲友好配色 + 不同形状标记兼容灰度打印，同步输出 `figure_main.svg`、`figure_main.png`（及 `figure_main.pdf`）、`reproduce_figure.py`、`figure_caption.md`、`figure_data_manifest.json` 与 `result.json`。
3. **独立视觉、无障碍与 Panel A+B 数据对账审计（`scripts/audit_pub_figure.py` v2）**：校验纯矢量无 `<image>`、可编辑 `<text>`、`>= 300 DPI` 非空白 PNG、`reproduce_figure.py`、图注必选要素（含重复值披露），并重读源表逐项核对 Panel A & B 的 `n`、`mean`、精确 `t`-CI、Welch `F`、Pearson `r`、Spearman `ρ` 与预测因子 `r`（误差 `<= 1e-4`）。

## 好效果
已通过离线双环境验证（`examples/self_test.py`）：
- 同时在纯标准库环境（`D:\python.exe`）与 `matplotlib 3.11.2` 环境中验证 3 组正向场景（含带 `data_dictionary` 干扰表的 SQLite 多特征分组比较、多变量连续回归与单变量分布图），以及 4 项负向拦截（篡改均值、篡改 Spearman `ρ`/Pearson `r`、SVG 内嵌 `<image>`、缺失 `output_contract` 字段），全部精确通过。
以上仅报告本地测试结果，正式得分以平台 Harbor 评测为准。
