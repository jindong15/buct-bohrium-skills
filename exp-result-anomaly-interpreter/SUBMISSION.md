# SUBMISSION — exp-result-anomaly-interpreter (`challenge-8354c69a`)

## 好任务
本 Skill 面向「实验结果解释与异常分析（Interpreting Experimental Results and Investigating Anomalies）」赛题，专门应对真实科研交付物的异构数据痛点——如批量原始曲线目录（如上百条力学/谱学轨迹）、含多工作表（含 `inlineStr`）的 `.xlsx` 工作簿、配套 MATLAB `.m` 阈值脚本、以及多划分/多估计器计算实验表——解决常规 Agent 只看表层文件、正常波动误判异常、因果倒置且缺排除证据、复核清单空洞无法执行的问题。严格禁止凭空编造湿实验复测记录，并原样保留源材料中的单位、方法与阈值歧义。

## 好作品
1. **`SKILL.md`**：定义“全文件/全工作表先读→行级可复算统计与阈值→五段式循证报告→零杜撰与歧义保留”4 步工作流；
2. **`scripts/profile_experiment_data.py`**：纯标准库（可选配合 `PyMuPDF`）实现多 Sheet `.xlsx`（同时兼容 `sharedStrings.xml` 与 `inlineStr`）、大批量原始轨迹文件（自动汇总每条曲线点数、峰值、均值、缺失值与连续平顶饱和步数）、`.m` 脚本文本常量与表格的统一梳理；
3. **`scripts/detect_trends_and_anomalies.py`**：采用 `1.5×IQR` 与 `MAD Z-score >= 3.5` 双鲁棒规则及饱和/缺失检测，自动产出带精准 `(文件, Sheet, 行号/样本ID)` 溯源的异常清单，并在 `--validate-result` 中硬校验五段式结论完整性、原因正反证据齐备性及契约合标性。

## 好效果
通过 `examples/self_test.py` 在临时沙盒同时构造三类异构输入（1 个采用 `inlineStr` 存储的多 Sheet `.xlsx` 异常样本表、6 条批量原始力学轨迹含 1 条平顶饱和兼峰值离群轨迹、以及 1 份含阈值常量的 `.m` 脚本）完成实测：
1. `profile_experiment_data.py` 无外部依赖一次性完整解析 `.xlsx` 双 Sheet、6 条原始轨迹统计摘要与 `.m` 常量；
2. `detect_trends_and_anomalies.py` 精确检出 `.xlsx` 中 `row_7:Sample_Outlier`（`MAD-Z > 3.5`）及第 6 条轨迹的饱和异常（`near_constant_steps >= 30%`）与高幅异常，合法五段式报告校验通过（`passed: true`, `error_count: 0`）；
3. 反例测试中，当 `result.json` 缺少 `follow_up_experiments` 或某条异常缺少文件/行号来源追溯时，校验器准确报错拦截（exit code `1`）。
仅报告本地自测验证，隐藏测试集实际表现以平台 Harbor 评测为准。
