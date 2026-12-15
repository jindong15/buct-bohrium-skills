# 实验方案可行性评估 Skill 提交说明（`exp-plan-feasibility-audit`）

## 好任务
许多实验方案在纸面上逻辑通顺，却在真正开工前卡在资源与合规约束上：仪器型号/精度是否匹配、预约机时是否排得开、耗材货期是否赶得上、样本量与时间/预算算术是否超限、参数是否越过有限允许域、以及动物/人体/危化品伦理安全审批需要多久。基础 Agent 往往只评论“技术路线合理”，把方案中未写明的要素默认当作已满足，或仅给一句“建议进一步确认”而无具体可执行条件。本课题围绕组织方真实科学材料、前瞻资源/价格/预约契约与多版本候选方案，构建一套七类约束逐项核验、四态资源分类与防放水审计的可行性评估 Skill。

## 好作品
`exp-plan-feasibility-audit` 为纯 Python 3.8+ 标准库可运行的三段式可行性审查流水线：
1. **多版本方案与资源契约解析（`scripts/inspect_feasibility_case.py`）**：读取 `/input/case.json`、`task.md` 及 PDF/XLSX/JSON/CSV 附件，抽取全部版本候选方案、设备/耗材库存与货期表、价格/预约契约、有限参数域及 Harbor `output_contract`。
2. **七类约束逐项评估引擎（`scripts/assess_plan_feasibility.py`）**：
   - 对每一版候选方案独立审查全部七大类别：假设与变量、对照组、设备材料（严格区分 `available`/`outsourceable`/`needs_procurement`/`unavailable` 四态）、时间与成本真实算术复核、有限参数域合法性、风险与异常降级预案、伦理与安全审批路径；
   - 严格贯彻“**未写明 ≠ 已满足**”原则，缺项自动标为 `missing_info` 或 `fail`；
   - 给出可执行结论（`feasible` / `conditionally_feasible` 附编号前置条件 / `infeasible` 附精确阻塞算术与条款依据），输出 `feasibility_matrix.json`、`feasibility_review_report.md` 与 `result.json`。
3. **防放水与契约独立审计器（`scripts/audit_feasibility_review.py`）**：复查所有候选版本与七类检查项无一遗漏，拦截“存在超预算/越界参数/缺项却误判为 `feasible`”的放水错误，并校验前瞻规划声明与 Harbor `output_contract`。

适用条件：实验开工前、内部评审前及多版本候选方案比选阶段的可行性审查；不替代正式实验室 EHS/IRB/IACUC 审批或供应商正式报价。

## 好效果
相较基础 Agent 的定性点评，本 Skill 提供三项可核验增益：
1. **彻底消除“未写即满足”漏判**：缺失对照组、缺失伦理状态或超预算/超机时均自动阻断并定位到具体条款与算术明细。
2. **结论可执行、条件可勾选**：`conditionally_feasible` 强制附带明确前置条件清单，便于课题组按项整改复跑。
3. **本地端到端自测（`examples/self_test.py`）**：在包含 3 版候选方案（1 版可行、1 版因需采购与待伦理审批为有条件可行、1 版因超预算与越界参数不可行）的测试集上准确判别全部三版结论并通过 `rc=0` 审计；负向测试将不可行方案强行篡改为 `feasible`，被防放水审计器精准拦截（`rc=1`）。正式案例评测分数以平台实际运行为准。
