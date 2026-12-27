# SUBMISSION — data-cleaning-qc-pipeline (`challenge-a0e888fa`, v5)

## 好任务
本 Skill 面向「科研数据清洗与处理」真实场景——特别是针对从已发表科研论文转录的汇总表数据（含注入的编码/BOM/乱码/前导注释/内嵌单位/重复记录/哨兵值/`<LOD` 故障）、配套数据字典、分指标单位与 QC 规则以及显式清洗工单。科研清洗与普通“自动填补表格”截然不同：基础 Agent 和通用黑盒流水线极易犯下五类致命错误：
1. 不逐条读字典与清洗工单，把 `quality-gold.md` 当成必然存在的输入；
2. 静默将缺失值、`-999` 哨兵值或 `<LOD` 填补为均值/零值，篡改真实科学记录；
3. 粗暴拆分或丢弃已发表的 `mean ± SD` 汇总表达式，或试图臆测总体 `SD`/`SE`/`n`/`p`；
4. 在长表结构下混池计算 IQR/MAD 离群值，导致不同量纲指标相互污染；
5. 单位换算不可逆、行账不闭合（`rows_raw - duplicates != rows_cleaned`），以及清洗报告中的数字与最终落盘 CSV 脱节。

## 好作品
`data-cleaning-qc-pipeline` v5 在 v4（已验证刷新个人新高 `72.00` 的工单忠实型 Co-Pilot 架构）基础上进一步升级为**脚手架加速的工单忠实型清洗 Co-Pilot 工具库**，零外部强制依赖（纯 Python 3.8+ 标准库）：
1. **`scripts/inspect_cleaning_case.py`（故障特征扫描 + 只读多源解析 + 脚手架生成）**：
   - 自动支持 CSV/TSV、纯标准库 `.xlsx` 与只读 SQLite（`.db`/`.sqlite`/`.sqlite3`），严格分离数据表与字典/规则表；
   - 自动扫描并汇总 BOM、乱码标记（`Âµ`、`Â°`、`Â±`、`Ã—` 等）、前导注释行数、分隔符、缺失值、哨兵值、`<LOD`、`mean ± SD` 汇总表达式、精确重复数以及各列内嵌单位变体；
   - 将字典表与工单文档完整嵌入 `cleaning_digest.md`（不假设 `quality-gold.md` 存在），并通过 `--emit-scaffold` 一键生成已预接好输入文件与 `cleaning_toolkit` 的 `reproduce_cleaning_scaffold.py` 模板，显著节省 64 步/900s 预算。
2. **`scripts/cleaning_toolkit.py`（可组合纯标准库清洗原语）**：
   - 多编码读取与乱码修复；精确 `Decimal` SI 单位换算（含 `mg·L⁻¹`/`kg·m⁻³` 负指数、`kPa -> MPa` 与 `_fmt_decimal` 消除 `5E+2`），内置单字母 SI 单位保护（不误伤 `100L`、`25C`）；
   - 严格值分类器：区分真值 `0`、`missing`、`below_lod`、`sentinel_missing`、`aggregate_expr`（原样保留 `mean ± SD`）、`invalid_non_numeric` 与 `out_of_range_qc`——**零静默插补、零臆测总体统计量**；
   - 规范化主建去重 + `write_dropped_duplicates_csv()` 导出可逆删重明细；
   - 长表分指标 `grouped_long_outliers()`（IQR + MAD 双判定，绝不混池）；
   - `build_before_after_impact_table()` 生成清洗前后**纯观测**分布对照表（零插补/零编造）；
   - `compute_reconciled_qc_summary()` 直接从最终落盘 CSV 反算精确 QC 统计 + `write_strict_json()`（`allow_nan=False`）。
3. **`scripts/audit_cleaning_output.py`（非破坏性核验与行账闭合审计）**：
   - 核验原输入 SHA-256 不可篡改、输出 CSV 零 BOM/零乱码、`unit_conversion_map.json` 数学可逆性（`<= 1e-6`）、`cleaning_log.json` 行账闭合与推荐溯源件（`applied_rules.json` / `reproduce_cleaning.py`）、报告行数核对以及严格有限 `result.json` 的 `output_contract` 全覆盖，绝不覆写 Agent 编写的自定义字段。

## 好效果
通过 `examples/self_test.py` 在临时目录与双 Python 环境（`D:\python.exe` + `.venv`）完成端到端离线验证：
- 带 BOM + `#` 前导行 + 分号分隔 + `Âµg/mL` 乱码 + `25300 kPa` 内嵌单位 + `12.4 ± 0.8` 汇总表达式 + 真值 `0` + `<LOD` + `-999` 哨兵 + `100L` 单字母单位 + 重复行的汇总表：全部精准识别与换算，零静默插补，自动导出 `dropped_duplicates.csv` 与纯观测清洗前后对照表，`audit_cleaning_output.py` 校验 `passed: true` 且 2 条单位换算可逆；
- 脚手架 `--emit-scaffold` 生成的脚本语法完整并可直接运行；
- 只读 SQLite 回退与长表分指标离群检测（`pH` vs `temp_K` 不混池）、负指数单位换算（`mg·L⁻¹ -> g/L`）均通过；
- 负向守卫精准拦截非可逆单位换算与 `cleaning_log.json` 行账失配。
以上仅报告本地离线自测结果，正式得分以平台 Harbor 评测为准。
