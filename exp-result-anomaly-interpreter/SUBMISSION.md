# SUBMISSION — exp-result-anomaly-interpreter (`challenge-8354c69a`, v2)

## 好任务
本 Skill 面向「实验结果解释与异常分析」任务：针对异构真实科研数据（多工作表 `.xlsx` 含 `inlineStr`、成百上千条原始 `.csv`/`.tsv`/`.txt` 传感器轨迹、MATLAB `.m` 脚本、多划分/多模型计算实验表及完整 `.pdf` 论文），完成可复核的趋势统计、分组比较、行级溯源异常检测与五段式循证报告，严禁编造未测数据或臆断单一因果。

## 好作品
在 v1 异构探查与五段式校验基础上，v2 重点补强了四项实战短板：
1. **原始数值 `.txt` 轨迹自动识别与全量表行保留（`scripts/profile_experiment_data.py` v2）**：自动区分空格/制表符分隔的数值轨迹 `.txt` 文件与普通文本说明，避免批量 `.txt` 传感器曲线漏检；同时将 CSV/TSV 保留上限提升至 `2000` 行、`.xlsx` 提升至 `1000` 行/表，并补齐 `pymupdf`/`pypdf`/`pdftotext` 多级 PDF 抽取。
2. **分组因子趋势统计 + 双向极值异常检测（`scripts/detect_trends_and_anomalies.py` v2）**：新增 `_grouped_summaries` 自动按低基数分组列（如 `estimator`、`split`、处理组、浓度/时间水平）计算组内 `n`/`mean`/`sd`/`median`/`min`/`max`，同时对批量原始轨迹检测 `max` 与 `min` 双向离群点、平顶饱和与缺失值，输出 `cv_pct` 与精确行级坐标。
3. **五段式循证与溯源门禁**：强制校验 `result_trends`、`anomalies`（含精确文件/表/行溯源）、`ranked_possible_causes`（含正反证据与相关性≠因果声明）、`verification_steps`、`follow_up_experiments` 及 `uncertainty` 歧义保留。

## 好效果
通过 `examples/self_test.py` 在临时沙盒完成 3 类异构场景（多工作表 `inlineStr` `.xlsx`、批量原始轨迹含异常峰、分组计算实验表 + MATLAB `.m` 脚本）零网络实测：全部精准检出异常点与分组均值/方差统计，并通过五段式报告校验（`passed: true`, `error_count: 0`）；负向测试成功拦截缺少行级溯源和缺失必填章节的伪造结果。以上仅报告本地自测结果，正式得分以平台 Harbor 评测为准。
