# SUBMISSION — plotting-g04-bilingual-text-fix (`challenge-f2630d48`, v2)

## 好任务
本 Skill 面向「G04｜文字修正与中英双语排版」任务：解决科研插图标签修正中常见的四大失真——因中文任务说明含“中英文对照表”而被误判为双语输出、长标签或科学符号（`μM`/`µM`、`cm⁻¹`、`kg/m³`、`°C`/`℃`、`Å`、`MPa`）丢失或被擅自删减、无空格中文标签断行失衡或遮挡箭头、以及改字时误重绘非目标图形。

## 好作品
`plotting-g04-bilingual-text-fix` v2 由三个纯 Python 3.8+ 标准库脚本（自动兼容 `PIL` 像素差异与对比图）协同构成：
1. **语言优先级锁定与规格解析（`scripts/inspect_case.py` v2）**：修复语言模式推断优先级，确保显式单语指令（如“按中英文对照表保持英文版”）精准锁定为 `en` 而非误判 `bilingual`；同步识别 `bilingual_order`（`en_above_zh`/`zh_above_en`/`inline`）、读取 `.svg`/PNG/JPG 尺寸、解析 `case.json`+`task.md` 契约并脱敏读取 `resources.yaml`。
2. **扩展符号单位锁与中英智能换行（`scripts/build_edit_plan.py` v2）**：扩展希腊字母、`μ`/`µ`、`℃`/`Å`/`MPa`/`kg/m³`/`mA/cm²`/`cm⁻¹` 等符号与单位正则；针对英文保护“数字+单位”不拆行，针对无空格中文按视觉宽度与标点平衡断行；按 `bilingual_order` 生成精确双语排布与强约束提示词。
3. **差异叠图 QA、SVG 文本核查与契约审计（`scripts/audit_text_edit.py` v2）**：生成 **Source | Output | Red-Highlighted Diff Overlay** 三栏差异图（`--diff-overlay-out`）并预警过小/过大像素改动（`< 0.0002` 或 `> 0.40`）；支持直接解析输出 `.svg` `<text>` 进行目标文本与语言纯度校验；检查单语模式文件卫生、微符号 `µ`/`μ` 等价与全部数字单位锁，并支持 `--sync-result` 与 Markdown 核对表（`label_verification_report.md`）。

## 好效果
通过 `examples/self_test.py` 在临时目录完成离线验证：
- **3 组正向场景**：(1) 含“按中英文对照表保持英文版”的中文 `task.md` 精准锁为 `en`（校验 `μM`/`°C`/`cm⁻¹`/`kg/m³` 锁、差异叠图 PNG 与核对表报告）；(2) 中文长标签平衡断行；(3) 双语配对排版全部通过（`passed: true`, `error_count: 0`）；
- **3 项负向拦截**：仅英文模式泄漏中文字符、缺失受保护符号/单位、缺失 `output_contract` 必填字段均精确阻断（`passed: false`）。
以上仅报告本地离线验证结果，正式得分以平台 Harbor 评测为准。
