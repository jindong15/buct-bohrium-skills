# Submission Overview (`review-method-stats-audit` v3)

## 好任务
本 Skill 面向 **“研究方法与统计审查”** 任务：依据全文与表格对科研稿件进行**研究设计、变量定义、统计方法、样本量与检验效能、结果报告**五大方法学维度的逐条核查，生成第三方可直接复核的句级/表级审查单；明确不承接文献综述、全文翻译、语言润色或代写录用决策。

## 好作品
- **入口 `SKILL.md`（v3）**：严格区分 `factual_error`、`insufficient_evidence`、`normative_issue` 与 `advisory_suggestion` 四类缺陷，按 `critical/major/minor/advisory` 分级；强制输出覆盖全部 5 大维度的 `facet_summary`（`defects_found | no_defect_verified | insufficient_source`）与 `source_hashes` 溯源记录。
- **预处理脚本 `scripts/extract_method_stats.py`（v3）**：纯标准库解析全篇句子与表格并记录输入文件 SHA-256 `source_hashes`，提取样本量 `N`/`n`、统计检验、精确/不等式 p 值与置信区间，自动执行**正文分组求和（`∑n_i vs N`）与正文/表格百分比-分母比值验算（`k/N vs %`）**，并生成配对设计误用非配对检验、多重比较及阈值 p 值等提示信号 `method_alerts`，输出于 `<= 3 KB` 的 `audit_digest.md`。
- **确定性核验脚本 `scripts/verify_audit_report.py`（v3）**：检验每条意见的段落/句/表锚点、原文摘录真实性、4 类缺陷合法性、具体可执行修改建议及 Harbor 契约字段，并对缺失 `facet_summary` 或遗漏摄取告警转交人工复核给出非阻塞提示。

## 好效果
- 已在纯标准库 Python 环境下通过 `examples/self_test.py` 离线测试：成功捕获正文分组人数矛盾（`45+50 ≠ 100`）、Table `T01` 百分比验算错误（`12/45 ≠ 40.0%`）、配对设计误用非配对 t 检验提示信号、未报告功效估算分类（`insufficient_evidence`）、`facet_summary` 零警告通过，以及对虚假引文和空泛建议的拦截（`rc=1`）。
- **已知限制**：PDF 扫描件在缺少 `pymupdf` 或文字层时需转入 `needs_human_review`；语义统计假设合理性仍需结合 `anchored_document.json` 由基础模型判断。
