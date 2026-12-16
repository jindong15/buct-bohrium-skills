# 多步骤数据分析 Agent Skill 提交说明（`data-multistep-analysis-agent` v2）

## 好任务
真实科研数据分析很少是单步脚本，而是一条跨越“多源数据导入与字段对齐 → 清洗与异常处理 → 假设校验与多题统计分析 → 发表级多图可视化 → 报告自动回填与契约打包”的完整工作链。基础 Agent 往往存在七类典型失效：只读取按字母序的第一张表而误选数据字典表、不核对 SQLite 与同源 CSV 快照一致性、忽略问题清单自顾自只算单一均值对比、跳过正态性与 Brown-Forsythe 方差齐性检验、相关预测变量被截断且缺多元 OLS 回归、遇到空表或损坏 `.db` 直接崩溃、以及正文/图表数字与底层计算结果脱节。本课题构建一套以显式分析计划（`analysis_plan.json`）驱动、具备阶段故障隔离与零漂移数值回填的多步骤分析 Agent Skill。

## 好作品
`data-multistep-analysis-agent` v2 保持纯 Python 3.8+ 标准库可运行（检测到 `scipy`/`matplotlib`/`PIL` 时自动增强），包含三大核心支柱：
1. **计划驱动的五阶段故障隔离流水线（`scripts/run_multistep_pipeline.py`）**：
   - **Stage 1 多源探查与跨来源对账（`--stop-after 1`）**：枚举所有 `.db`/`.sqlite`/`.sqlite3` 表与 CSV/TSV（依次检测 `utf-8-sig -> gb18030 -> latin-1`），自动识别字典表、提取列名括号单位、优先选择行数最多的 SQLite 非字典数据表，并对字段重合 `>= 80%` 的副表生成 `field_mapping` 与数值求和核对（`cross_source_reconciliation`），输出 `stage1_digest.md` 与 `auto_analysis_plan.json`；
   - **Stage 2 无静默填补清洗**：严格分离缺失、`<LOD`、哨兵（`-999`）、IQR 离群值（仅打 `OUTLIER_IQR` 标记不删行），同步导出 `cleaned_dataset.csv` 与去重版 `cleaned_dataset_dedup.csv`；
   - **Stage 3 全面推断、回归与问答引擎**：完成全部数值列描述统计、Shapiro/JB 正态性与 Brown-Forsythe 方差齐性检验、Welch/ANOVA 与 Mann-Whitney/Kruskal-Wallis 自动路由（含 Holm/BH-FDR 校正、效应量与确定性 `seed=42` 95% CI）、最多 20 个预测变量的相关与 Spearman $\rho$、纯高斯消元多元 OLS（含系数 SE/t/p/$R^2$/调整 $R^2$）、列联表卡方/Cramér's V、逐题中文解读（区分统计显著与实际意义）及精确重复敏感性对比表；支持对缺列问题标记 `skipped_missing_column` 而不崩溃；
   - **Stage 4 多图发表级导出**：为每个已执行问题生成独立矢量 SVG 与 `300 DPI` PNG（`matplotlib` > `PIL` > `stdlib`），全部具备完整坐标轴标题、刻度数值、`n=` 与误差线说明；
   - **Stage 5 零漂移报告与语义契约回填**：生成 8 节结构化 `analysis_report.md`、`backfill_manifest.json`、`reproduce.sh` 及基于字段名语义映射（附 `low_confidence_fields` 人工复核清单）的 `result.json`；任意阶段失败均触发故障隔离并强制走完 Stage 5 输出诚实的 `status: "partial"` 交付。
2. **全链路审计器（`scripts/audit_pipeline.py`）**：检查 5 个阶段无 `failed`、原始输入 SHA-256 未改动、清洗表行数一致、SVG 合法、`stage4` 与 `stage3` 图数一致、逐条回查 `backfill_manifest.json` 精度 `<= 1e-4`、`group_compare` 必含效应量与 CI，以及 Harbor `output_contract` 完整性。
3. **规范文档与自测套件**：新增 `references/analysis-plan-schema.md`，`examples/self_test.py` 完整覆盖多表/CSV 对账、缺列问题跳过、多元回归、空表、损坏 `.db`、`--stop-after 1`、`--resume-from 3` 及报告篡改拦截测试。

适用条件：端到端结构化 SQLite/CSV 科研数据分析、多题统计检验/回归、发表级出图与可复核报告生成；不替代缺失原始数据的因果推断或实验方案设计。

## 好效果
- **v1 平台实测结果**：`agent-6aefb2fd` 首版（Attempt `#163651`）在官方 Harbor 评测中一次获 **`72.6667`** 分，验证了 5 阶段检查点架构的有效性。
- **v2 针对性升级**：针对 v1 在“多表/字典表识别与跨来源对账、按 `task.md` 逐题编排分析计划、20 变量相关与多元 OLS 回归、空表/坏库/缺列故障隔离、多图完整刻度渲染、8 节报告与 `backfill_manifest` 逐项回算审计、以及 `result.json` 语义字段映射”等方面的短板完成全面升级，并经 `examples/self_test.py` 全部 9 组正/负向端到端自测验证通过（`rc=0`）。v2 正式评测分数以平台实际运行为准。
