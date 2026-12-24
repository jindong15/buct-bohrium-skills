# 科研数据清洗与处理 Skill 提交说明（`data-cleaning-qc-pipeline`, v3）

## 好任务
在真实科研场景中，文献汇总转录表、仪器导出表与多源台账常混杂 UTF-8 BOM / CP1252 / GB18030 编码错位、乱码符号（`Âµg/mL`、`Â±`、`âˆ’`）、文件头注释/横幅行、字典干扰表、内嵌单位与负指数 SI 写法（`25300 kPa`、`500 ug·L⁻¹`、`100L`）、脚注混排、保留的 `mean ± SD` 聚合表达、多日期格式、宽/长表多指标单位混用、哨兵缺失值（`-999`/`<LOD` vs 真值 `0`）、近似重复记录，以及质量报告数字与清洗表对不上等高频问题。本课题提供零第三方依赖、一键启动、可复跑、零静默填补、100% 对账的工单式数据清洗与质控流水线。

## 好作品
v3 基于纯 Python 3.8+ 标准库完成关键缺陷修复与全面增强，采用 **Fast-Start 3 步工作流**：
1. **智能探查、字典自动解析与摘要内嵌（`scripts/inspect_cleaning_case.py`）**：
   - 准确评分区分 `utf-8-sig`/`utf-8`/`utf-16`/`cp1252` 与 `gb18030`；内置按 `r` 属性精确对齐的纯标准库稀疏 `.xlsx` 解析器；
   - 自动分离 `data_tables` 与 `reference_tables`，并将字典表自动结构化解析至 `parsed_dictionary`（提取目标单位、上下限、主键与哨兵值），同时抽取数据表列名括号单位（如 `strength (MPa)`）；
   - 将字典表预览与规则摘录直接内嵌至 `cleaning_digest.md`，省去重复读文件回合；对异常文件做容错告警而不崩溃。
2. **工单驱动清洗引擎（`scripts/run_cleaning_pipeline.py`）**：
   - **字典与表头单位自动播种 + 大小写不敏感匹配**：按 `显式 workorder > case.json / rule_docs > parsed_dictionary` 优先级自动加载 `primary_keys`/`qc_bounds`/`per_metric_rules`；
   - **修复宽表内嵌单位静默丢失隐患**：针对任意数值列提取的内嵌单位（如 `strength (MPa)` 列里的 `25300 kPa`），均按 `Decimal` 精确换算并记录至 `unit_conversion_map.json`；若无目标单位或无法换算则显式标记 `INLINE_UNIT_UNCONVERTED` / `AMBIGUOUS_UNIT_NO_MOLAR_MASS` 并写入人工复核清单；
   - **修复单字母单位被脚注误剥离**：严格保护 `L/C/F/K/W/J/A/V/M/g/m/s/h/d/t` 等单位不被当成脚注，同时支持 `mg·L⁻¹` / `ug L-1` / `kg·m⁻³` 负指数 SI 写法及扩展单位集（`GPa/hPa/psi`、`mg/dL`、`g/cm3`、`kJ/mol`、`mA/V/Hz`、`cm2/m2` 等）；
   - **修复长表离群值混池误报**：`metric_column` 场景下严格按指标分组计算 Tukey IQR 与 Modified Z-score（MAD `|Z| > 3.5`），避免跨量纲误判；
   - **完整交付与下游统计就绪表**：新增 `applied_rules.json`、`reproduce.sh`、8 节结构化 Markdown 报告、`downstream_readiness`（明确不推断未给出的总体统计量）、空表 `status: "partial"` 优雅交付、需求文件名同步镜像、schema 类型感知语义映射、`--sync-result` 以及严格 `allow_nan=False` 有限 JSON。
3. **独立对账、有限 JSON 与可逆性审计器（`scripts/audit_cleaning_output.py`）**：验证原始 SHA-256 未变、`applied_rules.json`/`reproduce.sh` 齐全、零残留 BOM/mojibake、零残留重复、单位换算可逆误差 `<= 1e-6`、零静默填补、零 `NaN`/`Infinity` 非法 JSON token，以及 CSV/log/report/result.json 数值 100% 一致。

## 好效果
- **平台实测复盘**：`challenge-a0e888fa` v1（Attempt `#163647`）得分 **`71.6667`**；v2（Attempt `#174725`）得分 `71.3333`。复盘定位核心短板为：宽表内嵌单位未换算静默丢失、`reference_tables` 未自动播种且未内嵌摘要、长表离群检测混池、`FOOTNOTE_NUM_RE` 误伤单字母单位、缺负指数 SI 单位与 `applied_rules.json`/`reproduce.sh`/`downstream_readiness`。
- **v3 本地双环境全场景自测（`examples/self_test.py`）**：在纯标准库 `D:\python.exe` 与含科学栈 `.venv` 双环境下均完整通过——包含宽表脏数据（字典自动播种 + `25300 kPa -> 25.3 MPa` + `100L` 保护 + `ug·L⁻¹` + 日期 + 重复 + `mean ± SD`）、长表大小写不敏感与按指标分组离群检测（混合 `temp`/`pressure` 零误报且真离群精准检出）、稀疏 `.xlsx`、空表 `partial`、`--sync-result` 以及 4 项负向篡改/填补/不可逆/乱码门禁拦截（`rc=0` / 负向 `rc=1`）。正式得分以平台 Harbor 评测为准。
