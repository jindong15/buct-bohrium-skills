# SUBMISSION — plotting-g04-bilingual-text-fix (`challenge-f2630d48`, v3)

## 好任务
本 Skill 面向「G04｜文字修正与中英双语排版」任务：解决科研插图标签修正中常见的四大失真——因中文任务说明含“中英文对照表”而被误判为双语输出、长标签或科学符号（`μM`/`µM`、`cm⁻¹`、`kg/m³`、`°C`/`℃`、`Å`、`MPa`）丢失或被擅自删减、无空格中文标签断行失衡或遮挡箭头、以及改字时误重绘非目标图形。

## 好作品
`plotting-g04-bilingual-text-fix` v3 由三个纯 Python 3.8+ 标准库脚本（自动兼容 `PIL` 像素差异、三栏对比图与局部放大图）协同构成，采用**精简 4 步闭环 + 非阻塞启发式检查**设计：
1. **语言优先级锁定与规格解析（`scripts/inspect_case.py`）**：确保显式单语指令（如“按中英文对照表保持英文版”）精准锁定为 `en` 而非误判 `bilingual`；识别 `bilingual_order`（`en_above_zh`/`zh_above_en`/`inline`）、读取 `.svg`/PNG/JPG 尺寸并脱敏解析 `resources.yaml`。
2. **扩展符号单位锁、中英智能换行与强约束 Prompt（`scripts/build_edit_plan.py`）**：锁定希腊字母、`μ`/`µ`、`℃`/`°C`/`Å`/`MPa`/`kg/m³`/`mA/cm²`/`cm⁻¹` 等符号与单位；英文保护“数字+单位”不拆行，无空格中文按视觉宽度平衡断行；提示词强制要求所有非目标曲线/箭头/形状/配色/背景像素 100% 保持原样。
3. **差异叠图 + 局部放大裁剪 + 合并安全非阻塞审计（`scripts/audit_text_edit.py` v3）**：全部辅助检查图（`diff_overlay.png` 与自动定位像素变化外接框放大的 `diff_zoom.png`）严格输出至 `/app/work/`，避免污染 `/app/output/`；**仅对致命契约与文件损坏报错**（`result.json` 非法/`case_id` 不符/缺必填字段/图片缺失或损坏/SVG XML 非法），启发式文本/符号/单位/漂移阈值检查降级为非阻塞 `warnings`，杜绝误杀正确视觉产出；`--sync-result` 仅补齐缺失键，绝不覆写自定义字段。

## 好效果
通过 `examples/self_test.py` 在临时目录完成离线验证：
- **3 组正向场景**：含“中英文对照表+保持英文版”陷阱精准锁 `en`（生成 `diff_overlay.png` 与 `diff_zoom.png` 且 `/app/output/` 零污染、自定义字段完整保留）、长无空格中文标签平衡断行、双语配对排版全部通过（`passed: true`, `error_count: 0`）；
- **非阻塞警告与 3 项致命守卫**：启发式文本/符号/中文混入检查均准确触发 `warnings` 且不阻断（`passed: true`）；缺少 `output_contract` 必填键、`case_id` 不符、PNG 文件头损坏均精准拦截（`passed: false`）。
以上仅报告本地离线验证结果，正式得分以平台 Harbor 评测为准。
