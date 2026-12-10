# SUBMISSION — exp-param-constrained-opt (`challenge-ec02b694`)

## 好任务
本 Skill 面向「实验参数优化建议（Constrained Optimization of Experimental Parameters）」赛题，解决科研参数优化中常见的五类失效问题：参数脱离设备量程与安全阈值、仅追单一指标而突破机时与经费预算、搜索策略缺少停机判据、手算试剂与机时费用出错、把纸面规划方案误写成已测实验结论或官方安全审批。本方案基于输入约束产出 **3 版递进可行候选方案** 与精确费用/机时核算，严格不冒充真实实验执行、供应商报价或 EHS 批准。

## 好作品
1. **`SKILL.md`**：锁定有限参数域抽取、每题 3 版候选方案与成本-响应权衡、Python 确定性算术核验、约束冲突诚实降级与前瞻性边界声明；
2. **`scripts/extract_constraints.py`**：标准库解析 `/input/case.json`、`task.md` 及 `.json`/`.csv`/`.md`/`.xlsx`/`.pdf` 材料，抽出有限定义域（上下限、步长、离散取值）、定价/机时预约条款、预算时间上限与 `output_contract`；
3. **`scripts/verify_feasible_plans.py`**：逐方案逐实验点校验参数域越界与步长合规性，按定价条款精确重算 `total_cost` 与 `booking_hours`（误差容限 `1e-3`）及预算/时间上限，同时强检搜索策略、停机判据、安全签字确认项与前瞻性声明。

## 好效果
通过 `examples/self_test.py` 在临时沙盒构建催化反应工艺参数约束案例（含温度/催化剂用量/离散溶剂域、单次试剂费、机时费、固定开机费与预算/机时双上限）完成验证：
1. 正向测试中 `v1_screening`、`v2_pareto` 与 `v3_confirm` 3 版候选方案全部落在有限域与预算上限内，费用与机时重算零偏差，通过全部校验（`passed: true`, `error_count: 0`）；
2. 负向拦截测试中，分别注入超温参数（`145 °C > 130 °C`）、总费用虚报（与定价算式不符）及超预算（`> 4500`）三类错误，`verify_feasible_plans.py` 均准确检出报错并拦截（`passed: false`）。
仅报告本地自测结果，隐藏评测集实测表现以平台 Harbor 评测为准。
