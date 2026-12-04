# Submission Overview (`writing-defensive-hedging-cleaner` v2)

## 好任务
本 Skill 面向 **“科研写作｜去除稿件中的冗余防御性表达”** 任务：对照真实研究记录与编辑锁定要求，精准清理讨论稿中多轮润色引入的“先设强主张再自相否认”、“无记录支撑的泛化混杂因素臆测”与“堆砌式空泛退让”，同时**严守科研事实与边界**：保留非随机/观察性设计限定、阴性结果、明确报告局限与忠实锁定范围。

## 好作品
- **入口 `SKILL.md`（v2）**：明确区分 DW01（洁净可执行正文交付）与 DW02（`result.json` 结构化契约），强调已准确稿件可直接保持原样（No-Op），并保护合理中性学术限定。
- **预处理脚本 `scripts/analyze_defensive_hedging.py`（v2）**：纯 Python 标准库实现，兼容 `case.json`/`input.json`/`common/output-requirements.md`/DOCX，全面覆盖中英文多余设防模式与中性边界标记，输出 `<= 3 KB` 的 `hedging_digest.md`。
- **确定性核验脚本 `scripts/verify_revision_boundaries.py`**：交付前强制校验关键数值、p 值、非随机设计限定、阴性结果零丢失，锁定段落零篡改，每处主要改动均附材料依据。

## 好效果
- 已在纯标准库 Python 下通过 `examples/self_test.py` 中英双语用例自测，100% 通过正例清理、干净稿件 No-Op 保留以及删改边界自动拦截验证。
- 本 Skill v1 已在 Bohrium Playground 平台实际运行（Attempt `#139798`），v2 补充扩展了中文多余退让正则、中性边界不误删标记与 `input.json` 自动发现能力。
