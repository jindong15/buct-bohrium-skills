# 统计分析与结果解读 Skill 提交说明（`data-stats-inference-audit`, v2）

## 好任务
在真实科研数据分析中，常见问题不是“算不出 p 值”，而是误选字典/元数据表、忽视重复记录与异常值、跳过正态性与方差齐性检验直接套参数检验、多组/多特征/多相关性比较不做多重校正、连续多变量缺少多元 OLS 与共线性诊断（VIF）、忽略配对与列联表设计，以及报告只给裸 p 值而缺失效应量、准确置信区间、图表建议与“统计显著 vs 实际意义”区分。本课题提供零第三方依赖（兼容可选 `scipy.stats`）、可直接读取真实 SQLite 与 CSV/TSV/XLSX 的可复跑统计推断与审计流水线。

## 好作品
v2 围绕真实数据集快照与 SQLite 数据库（如多元连续回归、多特征多组比较、配对与列联表）完成全链路升级：
1. **表角色分类与快照校验（`scripts/inspect_stats_case.py`）**：自动区分 `data` 表与 `reference`/`dictionary` 表（优先选择最大行数数据表，防止误分析字典表）；内置坐标精确纯标准库 `.xlsx` 解析器；在 SQLite 与 CSV 并存时自动输出 `snapshot_parity` 行数与列重合度核查。
2. **全设计假设检验与敏感性引擎（`scripts/run_statistical_analysis.py`）**：
   - 修复补齐 `--corr-cols`、`--target-cols`、`--paired-cols`、`--contingency-cols`、`--alpha` 全部参数；以二分求根 `_t_ppf_975(df)` 替代小样本硬编码临界值；
   - 多组比较：同时输出 Classical One-Way ANOVA（含 `eta^2` 与 `omega^2`）、**Welch's One-Way ANOVA**、Kruskal-Wallis（`epsilon^2`）、Holm/BH-FDR 事后两两比较及多特征筛选（最多 20 个数值特征）；
   - 连续多变量：相关分析（最多 20 个预测变量，附 Holm/BH-FDR 校正）+ **纯标准库多元 OLS 回归**（主元高斯-约旦求逆，含奇异保护、`R^2`/`adj_R^2`/`RMSE`/`F`、`beta`/`std_beta`/`SE`/`t`/`p_bh_fdr`/`95% CI` 与辅助回归 **`VIF`**）；
   - 配对与列联表：Paired t-test（`Cohen's dz`）+ Wilcoxon 符号秩检验；卡方检验（`Cramér's V`）+ `2×2` log-gamma Fisher 精确检验与 Odds Ratio `95% CI`；
   - 报告内置 **Full Sample vs Deduplicated vs Outlier-Trimmed** 并排敏感性对照表、`chart_recommendations` 与语义化 `result.json` 字段映射。
3. **独立方法学审计器（`scripts/validate_stats_result.py`）**：校验无 `NaN`/`Infinity`、有限合法 `95% CI`（`lo <= hi`）、假设检验与效应量完备、多组与多相关性多重校正、连续多变量 OLS/VIF、敏感性表在报告中真实呈现、`chart_recommendations` 及 Harbor `output_contract` 合规。

## 好效果
通过 `examples/self_test.py` 在临时沙盒完成零外部依赖验证（3 组正向 + 3 项负向）：
- **正向 A（含 `data_dictionary` 干扰表与 2 条完全重复的 3 组 SQLite 库）**：自动跳过字典表选定主数据表，输出 Classical/Welch ANOVA（`omega^2`）、Kruskal-Wallis、Holm/BH-FDR 事后比较、多特征筛选与去重敏感性对照表，通过 `rc=0` 审计；
- **正向 B（含 3 预测变量、重复行与离群点的连续多元 CSV）**：输出多元 OLS（`R^2`、`adj_R^2`、`VIF`、`95% CI`）、相关性 BH-FDR 校正、离群点敏感性与图表建议，通过 `rc=0` 审计；
- **正向 C（配对 + `2×2` 列联表数据集）**：输出 Paired t-test（`Cohen's dz`）、Wilcoxon、卡方、`2×2` Fisher 精确检验、`Cramér's V` 与 OR `95% CI`，通过 `rc=0` 审计；
- **3 项负向拦截**：剥离效应量/假设检验、移除“统计显著 vs 实际意义”区分表述、以及存在重复行却缺失去重敏感性分析，均被 `validate_stats_result.py` 精确拦截（`rc=1`）。
以上仅报告本地自测验证结果，正式得分以平台 Harbor 固定案例评测为准。
