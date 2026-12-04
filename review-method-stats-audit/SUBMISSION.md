# Submission Overview (`review-method-stats-audit` v2)

## 好任务
本 Skill 面向 **“研究方法与统计审查”** 任务：依据全文与表格对科研稿件进行**研究设计、变量定义、统计方法、样本量与检验效能、结果报告**五大方法学维度的逐条核查，生成第三方可直接复核的句级/表级审查单。

## 好作品
- **入口 `SKILL.md`（v2）**：严格区分 `factual_error`（确凿计算/检验方法错误）、`insufficient_evidence`（仅未报告而非做错）、`normative_issue`（报告规范缺失）与 `advisory_suggestion`（稳健性建议），按 `critical/major/minor/advisory` 分级，绝不把未报告当成算错、绝不全部标为严重缺陷。
- **预处理脚本 `scripts/extract_method_stats.py`（v2）**：纯标准库解析全篇句子与表格，提取样本量 `N`/`n`、统计检验、精确/不等式 p 值与置信区间，并自动执行 **分组人数求和一致性（`∑n_i vs N`）与百分比-分母比值验算**，将算术异常候选直接呈现于 `<= 3 KB` 的 `audit_digest.md`。
- **确定性核验脚本 `scripts/verify_audit_report.py`**：检验每条意见的段落/句/表锚点、原文摘录真实性、4 类缺陷合法性、具体可执行修改建议及 Harbor 契约字段。

## 好效果
- 已通过 `examples/self_test.py` 全量离线测试，成功验证能自动捕获分组样本数加和矛盾（`45+50 ≠ 100`）、配对数据误用非配对 t 检验、区分未报告功效估算（`insufficient_evidence`），并拦截虚假引文与空泛修改建议。
- 本 Skill v1 已在 Bohrium Playground 平台完成真实运行（Attempt `#139802`），v2 重点增强了自动算术交叉验算候选摘要与全 5+6 维度检查覆盖。
