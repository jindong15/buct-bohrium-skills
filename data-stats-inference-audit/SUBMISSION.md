# SUBMISSION — data-stats-inference-audit (`challenge-c0e1e220`, v4)

## 好任务
本 Skill 面向「统计分析与结果解读」任务（覆盖 SQLite 数据库与 CSV/TSV/`.xlsx` 科研数据快照）：解决基础 Agent 漏查数据字典与重复样本、只报裸 p 值缺效应量与置信区间、忽视多重比较校正与异方差稳健标准误、以及报告数字与 JSON 脱节的问题。

## 好作品
`data-stats-inference-audit` v4 移除此前 75 KB 的黑盒脚本，升级为**轻量探查 + 可组合统计推断库 + 非破坏性校验** Co-Pilot：
1. **`scripts/inspect_stats_case.py`**：记录原文件 SHA-256，分离数据表与字典表，校验 SQLite-vs-CSV 一致性，自动剔除 ID 列并识别整数类别列（如 `target`/`y`/`origin`/`variety`）与单位。
2. **`scripts/stats_toolkit.py`**：纯标准库可 `import` 统计库（有 `scipy` 时自动加速），内置只读 SQL 审计连接、广义精确 `t_ppf`、Classical/Welch ANOVA、Kruskal-Wallis、Holm/BH-FDR、按 `eta^2` 降序的多特征筛选、多元 OLS（含 `std_beta`、`SE_HC3`、`p_BH`、`p_HC3`、`VIF`、Breusch-Pagan、Cook's D）、配对/Wilcoxon、`2×2` Fisher+OR、3 轨敏感性与 `BackfillRegistry`。
3. **`scripts/validate_stats_result.py`**：非破坏性校验 SHA-256、严格有限 JSON（禁 `NaN`/`Infinity`）、`output_contract` 与 `<= 1e-4` 回填误差；报告措辞检查仅发非阻塞 `warnings`，绝不阻止 Agent 针对 `task.md` 写定制报告。

## 好效果
通过 `examples/self_test.py` 在临时目录验证：SQLite+字典分离、Wine 整数分类列识别、多特征筛选排序、OLS+HC3+BP+VIF、配对与 `2×2` Fisher、`BackfillRegistry` 对账全通过；报告漂移与原始 `NaN` token 两项负向守卫精准阻断。
以上仅报告本地离线验证结果，正式得分以平台 Harbor 评测为准。
