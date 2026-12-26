# SUBMISSION — data-multistep-analysis-agent (`agent-6aefb2fd`, v4)

## 好任务
本 Skill 面向「多步骤数据分析 Agent」任务（覆盖带重复与离群的多元回归表、多组分类比较表、含数据字典与整数类别编码的 SQLite 数据库等真实科研快照）：解决基础 Agent 在多步链条中常见的数据字典漏读、静默插补缺失/哨兵值、SQL 过程不可追溯、统计前提漏检、图表单一重复以及报告数字与计算结果脱节的问题。

## 好作品
`data-multistep-analysis-agent` v4 彻底重构了此前臃肿的黑盒流水线，升级为**轻量探查器 + 可组合科学工具库 + 定制分析脚本 + 非破坏性核验器**的四步 Co-Pilot 架构：
1. **`scripts/inspect_workspace.py`**：只读探查 CSV/TSV/纯标准库 `.xlsx`/SQLite，记录原文件 SHA-256，分离数据表与字典/参考表，识别 ID 列、整数类别列（如 `target`/`y`/`origin`）、表头与字典单位、精确重复与哨兵值，输出精炼 `case_digest.md`。
2. **`scripts/sci_toolkit.py`**：供 Agent 在 `/app/output/reproduce_analysis.py` 中直接 `import` 调用（纯标准库可运行，有 `scipy`/`matplotlib` 时自动加速），内置只读 SQL 审计连接（`sql_audit_log.sql`）、零静默插补清洗台账、精确 Student-`t` 临界值、Classical/Welch ANOVA + Kruskal-Wallis + Holm/BH-FDR、多元 OLS（含 `std_beta`、`SE_HC3`、`p_BH`、`VIF`、Breusch-Pagan、Cook's D）、3 轨敏感性分析、Okabe-Ito 色盲友好 PNG+SVG 双导出（及纯标准库 SVG 兜底）、严格有限 JSON 写入器（`allow_nan=False`）与支持含 `.` 列名的 `BackfillRegistry`。
3. **`scripts/verify_deliverables.py`**：非破坏性校验原输入 SHA-256、`result.json` 严格有限性与 `output_contract` 全字段、以及 `backfill_manifest.json` 到报告的 `<= 1e-4` 零漂移核对，绝不覆写 Agent 针对 `task.md` 撰写的定制结论。

## 好效果
通过 `examples/self_test.py` 在临时目录完成离线验证：
- 多元回归场景（含精确重复、`-999` 哨兵值、含 `.` 列名 `water.ratio`）：精准剔除 `row_id`、识别 1 行重复与 1 个哨兵且零静默插补、完成 OLS+HC3+BP+VIF 与 3 轨敏感性分析、`BackfillRegistry` 零漂移核对通过；
- SQLite + 整数类别场景（含字典干扰表）：正确分离字典表并提取 `%vol` 单位、识别 `target` 分类列、生成 `sql_audit_log.sql` 并完成 Welch ANOVA + 3 组 Holm/BH-FDR 事后检验；
- 负向与数值边界：报告数字漂移精准阻断、`NaN`/`Infinity` 自动清洗为合法有限 JSON、`t_ppf(0.975, 10)` 与精确值一致。
以上仅报告本地离线验证结果，正式得分以平台 Harbor 评测为准。
