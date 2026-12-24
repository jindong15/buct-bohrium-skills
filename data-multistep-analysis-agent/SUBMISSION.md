# 多步骤数据分析 Agent Skill 提交说明（`data-multistep-analysis-agent` v3）

## 好任务
真实科研数据分析是一条横跨“多源数据导入与字段对齐 → 规则化清洗与异常处理 → 精确假设检验与多题统计分析 → 发表级多图可视化与选型说明 → 报告自动回填与契约打包”的端到端工作链。基础 Agent 往往存在以下高频失效：误选按字母序排在前面的数据字典表、把 ID 列或整数分类标签（如 UCI Wine `target`）混入连续回归、不核对 SQLite 与同源 CSV 快照一致性、硬编码 `1.96` 替代精确 `t` 临界值、缺少 Welch ANOVA / 多特征筛选 / OLS 共线性 VIF / 3 轨敏感性对照、遇到空表或损坏 `.db` 直接崩溃、以及正文/图表/JSON 数字脱节。本作品提供一套 **一键直出基线 + 可选计划精修 + 故障隔离 + 列表路径零漂移回填审计** 的多步骤科研数据分析 Agent Skill。

## 好作品
`data-multistep-analysis-agent` v3 保持纯 Python 3.8+ 标准库可运行（检测到 `scipy`/`matplotlib`/`PIL` 时自动增强），采用 **Fast-Start 3 步工作流**（`Step 0` 审阅需求 → `Step 1` 一条命令产出完整可审计基线 → `Step 2` 仅按需精修 `analysis_plan.json` 或 `--sync-result` 补丁 → `Step 3` 独立审计门禁）：
1. **五阶段故障隔离流水线（`scripts/run_multistep_pipeline.py`）**：
   - **Stage 1 多源探查、SQL 审计与跨源对账**：支持 SQLite（`.db`/`.sqlite`/`.sqlite3`，真实执行并记录只读 SQL 至 `sql_audit_log.sql`）、多编码 CSV/TSV（`utf-8-sig -> gb18030 -> latin-1`）及纯标准库稀疏 `.xlsx` 解析；自动剔除 `id`/`row_id`/顺序整数 ID 列、分离字典表、扩展整数分类列识别（含 `target`/`y`/`origin`/`variety` 等）、提取括号单位；当列重合 `>= 75%` 时执行数值加和与分类频次一致性核对（`cross_source_reconciliation`）。
   - **Stage 2 优先级清洗规则与三轨快照**：支持千分位、脚注符号（`*†‡§`）与空白分隔单位后缀解析；同时打标 `OUTLIER_IQR`、`OUTLIER_MAD` 与 `EXACT_DUPLICATE_ROW`（零静默填补、零删行），落盘 `cleaning_rules.json` 及 `cleaned_dataset.csv` / `cleaned_dataset_dedup.csv` / `cleaned_dataset_no_outliers.csv`。
   - **Stage 3 精确 `t`-CI 统计与多题引擎**：内置纯标准库二分求根 `_t_ppf_975(df)`（无 `scipy` 也精确替代硬编码 `1.96`）；三组及以上自动在 `oneway_anova` / `welch_anova`（含 `omega^2`）/ `kruskal_wallis` 间按正态性与 Brown-Forsythe 方差齐性路由，双轨 Holm/BH-FDR 校正；新增多特征组间筛选（按 `η²` 降序 + BH-FDR）；多元 OLS 输出模型 `F`/`p`、`std_beta`、精确 `t`-CI、`p_BH` 与 `VIF` 共线性预警；`2×2` 列联表附带 Fisher 精确检验与 Woolf OR 95% CI；输出 **Full vs Dedup vs Outlier-Trimmed 三轨敏感性对照表**；计划解析兼容键名别名（`group`/`target`/`predictors`），单题异常局部隔离不崩全链。
   - **Stage 4 双面板发表级可视化与选型理由**：`matplotlib` 后端支持分组均值 ± 精确 `t`-CI 叠加确定性抖动散点、回归 `Observed vs Predicted + 标准化 β 森林图`、以及相关 `散点 + 95% 置信带 + Pearson r Fisher-CI 森林图`；无 `matplotlib` 时回退纯标准库矢量 SVG + PIL/stdlib 300-DPI PNG，并落盘 `chart_rationale` 与 `rejected_alternatives` 至 `figure_captions.md`。
   - **Stage 5 零漂移报告与有限 JSON 契约打包**：修复 `backfill_manifest.json` 为 **列表路径（List Path）** 并逐题精准绑定，彻底支持含 `.` 列名（如 `sepal.length`）与多目标计划；扩展 8 节中文报告与语义化 `output_contract` 映射（含 schema 类型感知与 `--sync-result`），全量 JSON 严格 `allow_nan=False`。
2. **独立审计器（`scripts/audit_pipeline.py`）**：同时支持列表路径与旧式点路径贪婪解析，核验 5 阶段无失败、原始 SHA-256 未改、必交产物（含 `cleaning_rules.json`、`figure_captions.md`、`sql_audit_log.sql`）齐全、SVG 合法且零位图内嵌、图表选型理由非空、`backfill_manifest.json` 精度 `<= 1e-4`、`result.json` 无 `NaN`/`Infinity` 及契约字段完整。
3. **14 组全场景自测套件（`examples/self_test.py`）**：覆盖 SQLite、断点续跑、报告篡改拦截、多表/字典/SQL 审计、含 `.` 列名双目标、子集回归、`--resume-from 2` 自动切源、别名与缺列隔离、Concrete 式含 ID/重复/离群多元 OLS+3 轨敏感性、Wine 式整数 `target`+多特征筛选、稀疏 `.xlsx`、空表、坏 `.db` 与 `--stop-after 1`。

适用条件：端到端结构化 SQLite/CSV/XLSX 科研数据分析、多题统计检验/回归、发表级出图与可复核报告生成；不替代缺失原始数据的因果推断或实验方案设计。

## 好效果
- **历史平台实测复盘**：
  - `agent-6aefb2fd` v1（Attempt `#163651`）：**`72.6667`** 分；
  - `agent-6aefb2fd` v2（Attempt `#166521`）：`70.0` 分（复盘定位三大掉分根因：① `backfill_manifest.json` 硬绑 `primary` 字段且点号路径在含 `.` 列名下导致 `audit_pipeline.py` 必败；② `--stop-after 1 -> 手写 JSON -> --resume-from 2` 流程过度繁琐且不自动切表；③ 缺精确 `_t_ppf_975(df)`、Welch ANOVA、多特征筛选、OLS VIF/标准化系数与 ID/Wine `target` 识别）。
- **v3 针对性修复与本地验证**：围绕上述全部根因完成升级，并在双 Python 环境（纯标准库 `D:\python.exe` 与含科学栈 `.venv`）下完成 `examples/self_test.py` 全部 14 组正/负向端到端自测（`rc=0`）。v3 正式评测分数以平台实际运行为准。
