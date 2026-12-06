# Submission Overview (`writing-discussion-draft-guard` v2)

## 好任务
本 Skill 面向 **“科研写作｜讨论起草中的冗余防御性表达预防”** 任务：针对研究记录已齐备、合作者提供了讨论提纲、需要由 Agent 起草可继续编辑的讨论章节初稿的场景。
- **适用对象与输入**：研究记录、来源状态明确的讨论提纲、以及文体/字数/范围要求（支持 `input.json` / `case.json` 及随附 Markdown/TXT/JSON/DOCX 材料）。
- **期望产出**：主旨清晰、主张有据、真实局限与阴性结果保留准确、且可直接继续编辑的完整讨论正文（正文不附多余来源表或自评表），并在声明 JSON 契约时输出合法 `/app/output/result.json`。
- **不处理范围**：不执行文献检索、统计重分析、跨语种全文翻译或对已有定稿做无据删改。

## 好作品
- **入口 `SKILL.md`（v2）**：定义“事实直接陈述、未核实提纲保持开放假说、未来建议前瞻化、真实设计边界与阴性结果零丢失、严格按 `common/output-requirements.md` 输出洁净正文”的四条硬规矩与三步流程。
- **预处理脚本 `scripts/parse_draft_brief.py`（v2）**：纯 Python 标准库实现，兼容读取 `.docx` 正文与表格，自动归类提纲条目（`ESTABLISHED_FACT`、`UNVERIFIED_QUESTION`、`FUTURE_RECOMMENDATION`），提取设计边界、阴性结果与关键数值，输出 `<= 3 KB` 的 `draft_digest.md`。
- **对照范式 `references/drafting_evidence_rules.md`（v2）**：提供正面事实+真实边界与未核实提纲问题开放式表达的 Before→After 对照范式。
- **确定性核验脚本 `scripts/verify_discussion_draft.py`（v2）**：修复逐字子串误报，允许忠实的等价阴性/设计措辞改写（降级为非阻塞提示），过滤高频通用词避免误判，同时严格拦截完全删除科学边界、将未核实特定因素写成既定缺陷、混入空泛退让套话及正文中夹带自评表。

## 好效果
- 已在纯标准库 Python 环境下运行离线自测套件 `examples/self_test.py`：
  - 验证正例场景：对同时包含实证结论、非随机设计限定、等价改写阴性结果（`未见显著差异`）、真实 14 天随访局限与“温度波动会不会还有别的影响？”未核实提纲条目的案例，顺利通过全部核验项（`rc=0`）。
  - 验证负例拦截：成功拦截将“温度波动”未核实疑问写成既有研究缺陷、删除阴性结果、混入退让套话及正文夹带来源核对表的违规草稿（`rc=1`）。
- **已知限制**：完全脱离研究记录的复杂专业语义推理仍依赖基础模型结合 `draft_digest.md` 完成；若输入扫描 PDF 无可用文本层或材料缺失，会在输出 `uncertainties` 中如实登记。
