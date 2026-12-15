# 多步骤数据分析 Agent Skill 提交说明（`data-multistep-analysis-agent`）

## 好任务
真实科研分析不是孤立的单步操作，而是“多源数据导入与字段对齐 → 清洗与异常处理 → 假设校验与统计分析 → 发表级可视化 → 报告自动回填”的串联流水线。任何一步的口径偏差（例如未记录清洗删掉了多少行、忽略 SQLite 中的完全重复记录、统计假设未校验、图表与正文各算一套数字、运行中途报错后无法断点恢复）都会导致最终结论整体失真且无法复核。本课题打造一套具备五阶段检查点、失败可回退/续跑、全链路同源回填与跨阶段数字一致性审计的多步骤科研数据分析 Agent Skill。

## 好作品
`data-multistep-analysis-agent` 将五个分析环节串通在同一可复跑环境中（原生支持 **SQLite 数据库 `.db`/`.sqlite`/`.sqlite3`** 与 CSV/TSV 表格，纯 Python 3.8+ 标准库即可完整运行，并自动兼容 `scipy`/`matplotlib` 加速）：
1. **五阶段检查点编排引擎（`scripts/run_multistep_pipeline.py`）**：
   - `stage1_ingest.json`：只读探查 SQLite（`sqlite_master`、`PRAGMA table_info`）与 CSV/TSV，锁定原始文件 SHA-256 与字段角色；
   - `stage2_clean.json` + `cleaned_dataset.csv`：修复编码/空白，识别缺失、`<LOD` 与哨兵代码（绝不静默填补），显式标注完全重复行并记录行数守恒；
   - `stage3_stats.json`：执行描述统计、正态性与方差齐性假设校验、自动路由参数/非参数检验（2 组 Welch t / Mann-Whitney U；>=3 组 ANOVA / Kruskal-Wallis + Holm-Bonferroni & BH-FDR 事后校正）、效应量与确定性 `seed=42` 95% 置信区间，并在存在完全重复行时自动输出全量 vs 去重敏感性对比；
   - `stage4_viz.json` + `figure_main.svg` + `figure_main.png`：直接消费上游阶段产物绘制 Okabe-Ito 色盲友好矢量 SVG 与 `300 DPI` PNG，附带图型选型与拒绝理由；
   - `stage5_report_audit.json` + `analysis_report.md` + `result.json`：所有报告正文与表格数值全部由 `stage1..4` JSON 自动回填，附带统计显著 vs 实际意义区分、不确定性与 Harbor 契约字段；支持 `--resume-from <1..5>` 断点续跑。
2. **全链路跨产物一致性审计器（`scripts/audit_pipeline.py`）**：核验 5 个阶段检查点齐全、原始输入 SHA-256 未被修改、SVG/300 DPI PNG 有效，并逐项回查 `analysis_report.md` 与 `result.json` 中的数值与 `stage3_stats.json` 误差 `<= 1e-4`。

适用条件：需要从原始 SQLite/CSV 表格一路产出清洗表、统计结果、发表级图表与可复核分析报告的端到端科研分析任务；不适用于非结构化文本挖掘或超出提供数据的因果/临床决策断言。

## 好效果
相较基础 Agent 分段即兴写代码、手工抄数写报告的模式，本 Skill 实现三项核心提升：
1. **断点可续跑、失败可定位**：5 个阶段产物解耦持久化于 `/app/work/pipeline/`，通过 `--resume-from` 可从任意阶段安全回退重跑。
2. **正文、表格、图形与 JSON 100% 同源**：彻底消除“正文里的均值/样本量/p 值和表图对不上”的科研报告顽疾，并由 `audit_pipeline.py` 自动化门禁验证。
3. **本地端到端自测（`examples/self_test.py`）**：在真实 SQLite 数据库（含完全重复记录）上完整跑通 5 个阶段、`--resume-from 3` 断点续跑，全部通过 `rc=0` 审计；负向测试人为篡改 `analysis_report.md` 中的主结果均值，被 `audit_pipeline.py` 准确捕获并拦截（`rc=1`）。正式案例评测分数以平台实际运行为准。
