# Submission Overview (`writing-defensive-hedging-cleaner` v3)

## 好任务
本 Skill 面向 **“科研写作｜去除稿件中的冗余防御性表达”** 任务：对照真实研究记录与编辑锁定要求，精准清理讨论稿中多轮润色引入的“先设强主张再自相否认”、“无记录支撑的泛化混杂因素臆测”与“堆砌式空泛退让”，同时**严守科研事实与边界**：保留非随机/观察性设计限定、阴性结果、明确报告局限、作者后续研究建议与忠实锁定范围。

## 好作品
- **入口 `SKILL.md`（v3）**：明确区分 DW01（洁净可执行正文 + 3 列材料溯源改动表）与 DW02（`result.json` 结构化契约），强调准确稿件可原样保持（No-Op），并保护作者后续建议与忠实翻译段落。
- **预处理脚本 `scripts/analyze_defensive_hedging.py`（v3）**：纯 Python 标准库实现，兼容 JSON/MD/TXT/DOCX（含表格文本）并记录 SHA-256 `source_hashes`，扩展中英文空泛退让与未测混杂臆测模式，将研究设计限定、阴性结果、明确局限与 `author_future_suggestions` 共同输出于 `<= 3 KB` 的 `hedging_digest.md`。
- **确定性核验脚本 `scripts/verify_revision_boundaries.py`（v3）**：交付前强制校验关键数值、p 值与锁定段落零篡改，在保留全删拦截（`rc=1`）的同时将设计限定或阴性结果的同义改写（如 `no significant difference` → `did not differ`）降级为非阻塞提示，消除等价润色误报。

## 好效果
- 已在纯标准库 Python 下通过 `examples/self_test.py` 离线测试：成功验证冗余设防清理（含等价阴性结果改写通过 `rc=0`）、作者后续建议保留、干净稿件 No-Op 保留，以及完全删除非随机设计与阴性结果时的阻塞拦截（`rc=1`）。
- **已知限制**：语义层面的专业语气打磨仍依靠基础模型结合 `hedging_digest.md` 完成；若输入研究记录或原稿缺失，会在 `uncertainties` 中如实登记并标记 `status` 为 `partial`/`indeterminate`。
