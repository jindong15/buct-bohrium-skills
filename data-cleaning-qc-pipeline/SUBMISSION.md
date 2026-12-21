# 科研数据清洗与处理 Skill 提交说明（`data-cleaning-qc-pipeline`, v2）

## 好任务
在真实科研场景中，文献汇总转录表、仪器导出表与多源台账常混杂 UTF-8 BOM / CP1252 / GB18030 编码错位、乱码符号（`Âµg/mL`、`Â±`、`âˆ’`）、文件头注释/横幅行、字典干扰表、科学计数法与脚注混排（`1.2×10^2`、`12.5*`）、`mean ± SD` 聚合表达、多日期格式、宽/长表多指标单位混用（`mg/L`、`ug/L`、`K -> degC`）、哨兵缺失值（`-999`、`<LOD` vs 真值 `0`）、近似重复记录，以及质量报告数字与清洗表对不上等高频问题。本课题提供零第三方依赖、可复跑、零静默填补、100% 对账的工单式数据清洗与质控流水线。

## 好作品
v2 基于纯 Python 3.8+ 标准库完成全面升级，由三段式脚本组成：
1. **智能探查与表角色分离（`scripts/inspect_cleaning_case.py`）**：准确评分区分 `utf-8-sig`/`utf-8`/`utf-16`/`cp1252` 与 `gb18030`；内置按单元格坐标 `r` 属性对齐的纯标准库 `.xlsx` 解析器（跳空列不左移）；自动识别 `#` 注释与横幅行；区分 `data_tables` 与 `reference_tables`（避免误洗 `data_dictionary.csv`），并记录全量输入 SHA-256。
2. **工单驱动清洗引擎（`scripts/run_cleaning_pipeline.py`）**：
   - 支持单表与多表（`.csv`/`.tsv`/`.xlsx`）拼接并保留 `_source_file` 溯源；
   - 修复常见 mojibake 与全角字符，完整保留 `mean ± SD` 聚合值（不清空、不推断未给出总体统计量），支持科学计数法、脚注剥离、内嵌单位提取与 ISO-8601 日期规范化；
   - 内置基于 `decimal.Decimal` 的精确十进制 SI 量纲换算引擎（同时支持宽表与长表 `metric_column + per_metric_rules`），拒绝无摩尔质量依据的跨量纲换算（标记 `AMBIGUOUS_UNIT_NO_MOLAR_MASS`）；
   - 新增 Tukey IQR 与 Modified Z-score（MAD）提示性离群诊断（`STAT_OUTLIER_REVIEW`，不删改有效数据）；
   - 产出 `cleaned_data.csv`（可选剥离 `_qc_flags` 至旁路表）、`cleaning_log.json`（含 `defect_ledger` 与复现元数据）、`unit_conversion_map.json`、`data_quality_report.md` 及语义化映射的 `result.json`。
3. **独立对账与可逆性审计器（`scripts/audit_cleaning_output.py`）**：验证原始 SHA-256 未变、零残留 BOM 与零残留 mojibake、零残留完全/近似重复、所有 `unit_conversion_map.json` 换算满足 `<= 1e-6` 相对可逆误差、零未授权填补（覆盖缺失/`<LOD`/哨兵/非数值/超界），以及 `cleaned_data.csv`、`cleaning_log.json`、`data_quality_report.md` 与 `result.json` 的数值 100% 一致。

## 好效果
通过 `examples/self_test.py` 在临时沙盒中完成零外部依赖端到端验证：
- **正向用例 A（宽表复杂脏数据）**：含 `#` 注释头、UTF-8 BOM、乱码（`Âµg/mL`、`Â±`）、干扰表 `data_dictionary.csv`、内嵌单位 `500 ug/L`、科学计数法 `1.2×10^2`、脚注 `12.5*`、保留 `mean ± SD`、混合日期转 ISO-8601、完全/近似重复冲突、`-999`、`<LOD`、真值 `0`、超界 pH 及 IQR/MAD 提示性离群检测，全流程通过 `rc=0` 独立审计；
- **正向用例 B（长表多指标 + 跳空列 `.xlsx`）**：验证 `metric_column` 按指标换算（`K -> degC`、`ng/mL -> mg/L`）、无摩尔质量跨量纲（`mmol/L -> mg/L`）诚实拦截标记，以及跳过空单元格的 `.xlsx` 精确列对齐，全流程通过 `rc=0` 审计；
- **4 项负向门禁**：篡改报告行数、静默把 `<LOD` 填补为 `0`、篡改 `unit_conversion_map.json` 破坏可逆性、以及向清洗后 CSV 注入残留 mojibake，均被 `audit_cleaning_output.py` 精确拦截（`rc=1`）。
以上仅报告本地自测验证结果，正式得分以平台 Harbor 固定案例评测为准。
