# 统计分析与结果解读 Skill 提交说明（`data-stats-inference-audit`, v3）

## 好任务
科研数据分析最容易翻车的不是“算不出数字”，而是方法误用与证据链缺失：把 ID 列或整数分类标签（如 Wine `y`/`target`）混入连续回归、误把 `data_dictionary` 表当成主数据表、不检验正态性/方差齐性/多元回归残差异方差、只给裸 `p` 值不报效应量与精确 `t`-CI、多重比较未校正、发现重复或异常值却静默删除、忽略单位口径、以及报告与 JSON 数字对不上。本课题提供一套可复跑、假设完备、带残差诊断与独立验证门禁的统计分析与科学解读 Skill。

## 好作品
`data-stats-inference-audit` v3 保持纯 Python 3.8+ 标准库可运行（检测到 `scipy` 时自动增强），由三段式脚本组成：
1. **多源探查、ID 剔除、单位与字典提取（`scripts/inspect_stats_case.py`）**：
   - 支持 SQLite（`.db`/`.sqlite`/`.sqlite3`）、CSV/TSV 与坐标精确稀疏 `.xlsx`，分离 `data` 表与 `reference`/字典表，并核对 SQLite-vs-CSV `snapshot_parity`；
   - 自动识别并剔除 `id`/`row_id`/顺序整数 ID 列，扩展整数分类列识别（含 `y`/`target`/`origin`/`variety` 等），提取括号单位（如 `strength (MPa)`）并解析字典表预览内嵌至 `stats_digest.md`；
   - 记录全量输入 SHA-256 与只读 SQL 审计查询。
2. **假设校验、HC3 稳健回归与敏感性引擎（`scripts/run_statistical_analysis.py`）**：
   - 修复并打通 `--target-cols` 多特征筛选参数（按 `η²` 降序 + Holm/BH-FDR 校正）与智能默认目标列选择；
   - 新增广义 `_t_ppf(prob, df)`，所有置信区间严格遵循 `--alpha`；
   - 完整覆盖两组 Welch t / Mann-Whitney U、多组 Classical ANOVA（`η²`/`ω²`）/ Welch One-Way ANOVA / Kruskal-Wallis（`ε²`）、Per-Group 描述统计与正态性明细表、Pearson/Spearman（BH-FDR）、配对 t / Wilcoxon、列联表卡方 / `2×2` Fisher 精确检验与 OR CI；
   - **多元 OLS 残差与稳健性升级**：新增残差正态性检验、**Breusch-Pagan 异方差检验**、帽子矩阵杠杆值、高残差计数、最大 Cook's D，以及 **HC3 异方差稳健标准误（`se_hc3`, `p_hc3`）**；
   - 产出 `statistical_results.json`、`statistical_report.md`（带 `Unit` 列、可复核数值块、三轨敏感性表与图表建议）、`reproduce.sh`、`sql_audit_log.sql`（SQLite 场景）、空/坏源诚实 `status: "partial"` 交付、`--sync-result` 及严格 `allow_nan=False` 有限 JSON。
3. **独立严谨性与一致性验证器（`scripts/validate_stats_result.py`）**：核验原始 SHA-256 未改、`reproduce.sh`/`sql_audit_log.sql` 齐全、零 `NaN`/`Infinity`、假设检验与效应量/CI 完备、OLS `residual_diagnostics` 与 `se_hc3` 齐备、报告关键指标（`rows_total`, `target_mean`, `target_sd`）精度 `<= 1e-4`、敏感性表与统计/实际意义区分说明以及 Harbor 契约完整性。

## 好效果
- **平台实测进展**：
  - `challenge-c0e1e220` v1（Attempt `#163648`）：`71.6667` 分；
  - `challenge-c0e1e220` v2（Attempt `#174744`）：**`74.6667`** 分（**`+3.0000`** 显著涨分！）。
- **v3 针对性升级与双环境本地验证（`examples/self_test.py`）**：补齐 `--target-cols` 死参数修复、ID 列剔除、单位与字典解析、OLS 残差正态/Breusch-Pagan/Cook's D/HC3 稳健 SE、Per-Group 描述与正态性明细表、`sql_audit_log.sql`、`reproduce.sh` 与空/坏源优雅降级，在纯标准库 `D:\python.exe` 与含科学栈 `.venv` 双环境下全场景自测均通过（`rc=0` / 负向 `rc=1`）。正式得分以平台 Harbor 评测为准。
