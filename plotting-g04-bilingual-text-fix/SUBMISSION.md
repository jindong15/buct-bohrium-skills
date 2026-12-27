# SUBMISSION — plotting-g04-bilingual-text-fix (`challenge-f2630d48`)

## 好任务
本 Skill 面向「科研绘图｜G04｜文字修正与中英双语排版」任务，解决科研插图在修订文字时最常踩中的四类硬伤：
1. **语言版本跑偏**：题目提示词为中文时，生图模型容易把本应保持英文的图稿擅自翻成中文，或擅自多出未要求的版本；
2. **科学符号与限定语丢失**：把短标签改成长标签或中英双语时，模型常为省空间擅自删减限定词、单位或 `α`/`μM`/`cm⁻¹` 等科学符号；
3. **长标签/双语排版遮挡图形**：文字扩展后与箭头、节点或相邻图元重叠；
4. **非目标区域连带走样**：仅改几处文字却把原有图形、配色或连接关系改坏。

**适用对象与输入/产出**：接收原始图稿、目标标签位置、给定准确替换文字/中英对照表、语言版本与字体要求（`/input/case.json`、`task.md` 与 `environment/resources.yaml`）；实际产出严格符合目标语言版本的修正图稿、标签核对记录与满足 `output_contract` 的 `/app/output/result.json`。不负责自行创造未给出的术语翻译，也不擅自修改未指定的图形内容。

## 好作品
Skill 采用「契约解析 → 字符与排版锁定 → 生图模型执行与复核 → 确定性校验」四段式流水线：
1. **`SKILL.md`**：定义语言版本锁定、科学字符零删减、非目标区域不变、基于 `environment/resources.yaml` 调用生图/改图模型及 5 步执行闭环与复核纠错流程；
2. **`scripts/inspect_case.py`**：纯标准库解析 `/input/case.json`、`task.md`、`environment/resources.yaml` 与输入图片尺寸，输出结构化 `/app/work/case_brief.json`（自动过滤敏感凭证字段）；
3. **`scripts/build_edit_plan.py`**：生成标签逐字核对清单与带非断行单位保护（不拆开数字与单位）的中英/长标签智能换行建议，构造包含 `[LANGUAGE_VERSION_LOCK]`、`[EXACT_LABEL_REPLACEMENTS]` 与 `[NON_TARGET_INVARIANCE]` 的锁定提示词 `/app/work/edit_prompt.txt`；
4. **`scripts/audit_text_edit.py`**：检查产出图像文件存在性、PNG/JPEG 文件头完整性、可选 PIL 非目标区域像素漂移比例、科学符号与目标文本完整核对记录、语言版本合规性，并对照 `output_contract` 校验 `/app/output/result.json`。
5. **`references/typography-and-symbol-rules.md`**：沉淀中英主副字号层级、希腊字母/上下标防失真与空白区外移避让规则。

## 好效果
使用 `examples/self_test.py` 在临时沙盒目录中构造两类典型验证案例并实际运行全流程脚本（`inspect_case.py` → `build_edit_plan.py` → `audit_text_edit.py`）：
1. **双语+科学符号扩写测试**：模拟含 `IC₅₀ = 12.5 μM`、`α-Synuclein (25 mg/kg)`、`cm⁻¹` 等长标签与中英双语要求，验证智能换行不拆散数字与单位，输出图与完整核对 `result.json` 一次通过校验（`passed: true`, `error_count: 0`）；
2. **仅英文版防跑偏+缺失符号拦截测试**：模拟中文任务描述但 `case.json` 要求 `language: "en"` 的场景，验证当 `result.json` 误含中文字符或遗漏 `μ` / `IC₅₀` 时，`audit_text_edit.py` 准确报错拦截（exit code `1`）。
本说明仅报告上述本地自测结果；隐藏评测集运行得分以平台 Harbor 实测为准。
