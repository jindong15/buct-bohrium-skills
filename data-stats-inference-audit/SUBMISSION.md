# 统计分析与结果解读 Skill 提交说明（`data-stats-inference-audit`）

## 好任务
科研人员拿到实验记录、临床随访表或 SQLite 数据库快照后，核心诉求不仅是“算出一个 p 值”，而是要回答：数据是否存在缺失值、异常值与完全重复记录？数据分布与方差齐性是否满足参数检验前提？三组以上比较是否做了多重比较校正？差异的效应量和 95% 置信区间有多大？统计显著是否等于科研上的实际意义？现有基础 Agent 往往跳过数据字典与假设检验直接套用 t 检验、只报 p 值不报效应量与置信区间、静默忽略或静默删掉重复样本，且难以稳定复算 SQLite 数据库与大型真实表。本课题聚焦“假设先验校验—方法自动路由—效应量与置信区间绑定—重复敏感性分析—审慎科研解读”的全链路可复核统计 Skill。

## 好作品
`data-stats-inference-audit` 是一套原生支持 **SQLite 数据库（`.db`/`.sqlite`/`.sqlite3`）** 及 CSV/TSV/JSON/XLSX 表格的科研统计分析与审计 Skill，零第三方硬依赖（纯 Python 3.8+ 标准库即可完整运行，在安装 `scipy` 时自动升级至精确 Shapiro-Wilk/Levene/t/F/Mann-Whitney/Kruskal-Wallis 引擎）：
1. **数据源与数据库探查（`scripts/inspect_stats_case.py`）**：通过 `sqlite3` 遍历 `sqlite_master` 与 `PRAGMA table_info` 检查全部表结构、行数、空值数、完全重复行数及零方差/高缺失风险列，输出 `stats_profile.json` 与 `stats_digest.md`。
2. **假设校验与推断引擎（`scripts/run_statistical_analysis.py`）**：
   - 计算完整描述统计（`n`、缺失数、均值、标准差、中位数、IQR、分位数、偏度、超额峰度、IQR/修正 Z-score 异常计数）；
   - 自动执行正态性与方差齐性检验，按组数与前提自动路由（2 组：Welch t 检验 / Mann-Whitney U + Cohen's d / Hedges' g / Cliff's delta；>=3 组：单因素 ANOVA / Kruskal-Wallis H + $\eta^2$ / $\varepsilon^2$ + **Holm-Bonferroni 与 BH-FDR** 事后两两校正；连续变量：Pearson r / Spearman $\rho$ / OLS $R^2$）；
   - 为关键估计同时给出解析与确定性 `seed=42` 自助法 95% 置信区间；
   - 发现完全重复行时自动输出“全量 vs 去重”敏感性对照结果，绝不静默删行；
   - 输出 `statistical_results.json`、区分统计显著与实际意义的 `statistical_report.md` 及 Harbor `result.json`。
3. **统计规范与契约验证器（`scripts/validate_stats_result.py`）**：独立核验假设检验记录、效应量、95% 置信区间、多重比较校正、重复敏感性、实际意义区分及 `case_id`/`output_contract` 完整性。

适用条件：结构化实验/观测数据的描述统计、组间比较、相关性/线性回归分析与结果解读；不替代因果推断建模、复杂生存分析或专业实验样本量事前估算。

## 好效果
相较基础 Agent 的单次即兴脚本，本 Skill 在三个维度提供可复核提升：
1. **原生 SQLite + 重复敏感性全透明**：直接读取真实 SQLite 数据库与大样本快照，显式汇报并对比完全重复行对估计量与 p 值的影响。
2. **方法误用零容忍**：强制先查正态性与方差齐性再路由参数/非参数检验，多组比较强制附带 Holm-Bonferroni 与 BH-FDR 校正，杜绝“裸 p 值”报告。
3. **本地端到端自测（`examples/self_test.py`）**：在真实临时 SQLite `.db`（含完全重复记录、3 组分类与连续特征）和 CSV 测试集上全流程跑通并验证 `rc=0`；负向测试构造缺失效应量与缺失假设检验记录的残缺输出，被 `validate_stats_result.py` 准确拦截（`rc=1`）。正式案例评测表现以平台实际运行结果为准。
