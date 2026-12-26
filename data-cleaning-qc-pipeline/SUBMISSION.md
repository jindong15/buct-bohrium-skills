# SUBMISSION — data-cleaning-qc-pipeline (`challenge-a0e888fa`, v4)

## 好任务
本 Skill 面向「科研数据清洗与处理」任务（重点应对带注入存储/编码/乱码/单位/重复/哨兵故障的已发表汇总表转录数据、数据字典、分指标单位/QC 规则与显式清洗工单）：解决通用脚本不读字典与工单、静默填补缺失值、拆毁 `mean ± SD` 汇总表达式、混池误报离群值以及报告数字与清洗表脱节的问题。

## 好作品
`data-cleaning-qc-pipeline` v4 精简重构了此前的黑盒脚本，升级为**工单忠实型 Co-Pilot 工具库**：
1. **`scripts/inspect_cleaning_case.py`**：分离数据表与字典/规则表，将字典表与工单原文完整嵌入 `cleaning_digest.md`，探查编码/BOM/乱码（`Âµ` 等）/分隔符/前导注释行/表头单位/重复/哨兵/`<LOD`/`mean ± SD` 并记录原文件 SHA-256（不假设存在 `quality-gold.md`）。
2. **`scripts/cleaning_toolkit.py`**：纯 Python 标准库可 `import` 工具库，支持多编码 CSV/TSV/`.xlsx` 读取、精确 `Decimal` SI 单位换算（含 `mg·L⁻¹`/`kg·m⁻³` 负指数与 `100L` 单字母单位防误删保护）、严格值分类（真值 `0` / 缺失 / `<LOD` / 哨兵 / 保留 `mean ± SD` / 非数值 / 越界，**零静默插补、零推断总体统计量**）、规范化去重、长表按指标分组 IQR/MAD 离群提示，以及从最终落盘 CSV 反算精确统计的 `compute_reconciled_qc_summary()`。
3. **`scripts/audit_cleaning_output.py`**：非破坏性校验原输入 SHA-256、输出 CSV 零 BOM/零乱码、`unit_conversion_map.json` 可逆性（`<= 1e-6`）、报告行数核对与严格有限 `result.json` 的 `output_contract` 全覆盖，绝不覆写自定义字段。

## 好效果
通过 `examples/self_test.py` 在临时目录完成离线验证：
- 带 BOM + `#` 前导行 + 分号分隔 + `Âµg/mL` 乱码 + `25300 kPa` 内嵌单位 + `12.4 ± 0.8` 汇总表达式 + 真值 `0` + `<LOD` + `-999` 哨兵 + `100L` 单字母单位 + 重复行的汇总表：全部精准分类与换算，零静默插补，审计 `passed: true` 且 2 条单位换算可逆；
- 长表分指标离群检测：正确区分 `pH` 与 `temp_K` 尺度不混池；负指数 `mg·L⁻¹ -> g/L` 换算精准；非可逆单位映射负向测试精准阻断。
以上仅报告本地离线验证结果，正式得分以平台 Harbor 评测为准。
