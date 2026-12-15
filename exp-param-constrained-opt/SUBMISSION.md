# SUBMISSION — exp-param-constrained-opt (`challenge-ec02b694`, v2)

## 好任务
本 Skill 面向「实验参数优化建议」任务：在给定有限参数域（上下界、步长或离散允许值）、耦合约束、试剂耗材单价、仪器机时费率与预算/时间硬上限下，生成 3 版可执行的候选实验参数方案并给出明确搜索策略、停止条件、安全确认项与前瞻性规划诚实声明，杜绝拍脑袋估算费用、隐性越界以及把预测当成实测结论。

## 好作品
在 v1 确定性约束与算术门禁的基础上，v2 新增主动求解能力与更全的多格式合同解析：
1. **全格式约束与合同解析（`scripts/extract_constraints.py` v2）**：补齐 `pymupdf`/`pypdf`/`pdftotext` 多级 PDF 解析与 `/input/` 内独立 `.json` 价格/预约合同自动摄取，确保组织方所有资源、单价、机时和参数域条款零遗漏。
2. **确定性 Pareto 三版本候选生成器（新增 `scripts/optimize_plans.py`）**：根据硬预算与硬机时上限精确求解 `max_feasible_runs`，在有限离散参数网格内自动构建三版差异化方案（`v1_screening` 边界+中心筛选、`v2_pareto_balanced` 预算内最大分辨率三水平 DOE、`v3_tight_budget` 低成本序贯先导试验），同步精确计算 `reagent_cost`、`booking_hours`、`booking_cost`、`total_cost`、`budget_headroom` 与 `hours_headroom`，遇到无解冲突时显式输出 `infeasible` 诊断。
3. **零容忍算术与边界审计（`scripts/verify_feasible_plans.py`）**：对交付的 `/app/output/result.json` 逐条校验参数区间/步长/允许集、总费用与机时算术（误差 `<= 1e-4`）、预算/机时上限、停止条件、安全确认清单与前瞻性诚实声明。

## 好效果
通过 `examples/self_test.py` 在临时沙盒完成本地零网络实测：
- 正向用例：`optimize_plans.py` 自动求解 `max_feasible_runs` 并生成 3 版差异化候选方案，经 `verify_feasible_plans.py` 全项校验通过（`passed: true`, `error_count: 0`）；
- 负向用例：精准拦截超温越界（`160 °C > 120 °C`）、预算超支与费用算术不符。
以上仅报告本地自测验证结果，正式得分以平台 Harbor 固定案例评测为准。
