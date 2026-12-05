# Submission Overview (`writing-ai-context-judge` v3)

## 好任务
本 Skill 面向 **“科研写作｜语境判别：AI 特征是否构成编辑问题”** 任务：针对编辑团队先用规则脚本标出“疑似 AI 式表达（如对比排比、编号列表、强调连接词）”后，由 Skill 结合上下文精准区分“形式命中但学术功能正常（应保留）”与“确实冗余/套话/越界（应修改）”的场景。
- **典型输入**：带黄色高亮候选锚点的 Word（`.docx`）完整原稿、候选清单与 `input.json` / 编辑锁定范围。
- **期望产出**：逐条输出严格二元结论（仅限 `应修改` 或 `应保留`）、观察到的表达特征、语境功能、可回查原文依据及双要素处理方向，且**不改写原文、不超出给定候选范围**。
- **不处理范围**：不生成替代改写稿，不把未经圈定的正文段落纳入编辑判断。

## 好作品
- **入口 `SKILL.md`（v3）**：固化“当前句→相邻段→远端方法/结果/局限/伦理/理论锚点”三层语境核查流程、严格二选一裁决与双要素 `handling_direction`（改写项同时注明清理对象与保留事实；保留项注明受保护的学术功能），并明确 `/skills/weekly-skill` 零依赖挂载与异常状态规范。
- **纯标准库 Word 解析脚本 `scripts/extract_docx_candidates.py`（v3）**：使用 `zipfile` + `xml.etree.ElementTree` 直接解析 `.docx` 中的 `<w:highlight w:val="yellow"/>` 与黄色底纹高亮片段（正文与表格），在编号重复提及时优先锁定黄色高亮正文段防止产生伪编号，记录输入文件 SHA-256 `source_hashes`，并自动提取最多 12 条 `distant_context_anchors` 写入 `candidates_index.json` 与 `<= 3 KB` 的 `judge_digest.md`。
- **确定性核验脚本 `scripts/verify_context_judgments.py`（v3）**：强制检查候选编号 100% 覆盖、严格二元裁决、无全文改写、引文可回查与外层契约字段，并对 `应修改` 缺少保留说明或 `应保留` 理由过短给出非阻塞质量告警。

## 好效果
- 已在纯标准库 Python 环境下通过 `examples/self_test.py` 离线验证：
  - 在临时目录下构造含“未高亮说明提及 `C01-1`”、`Methods`/`Discussion and Limitations` 章节锚点及黄色高亮 `C01-1`、`C01-2` 的 `.docx` 文档，验证脚本优先锁定高亮正文段不产生重复编号、准确提取 `distant_context_anchors` 与 `source_hashes`，并零警告通过校验。
  - 验证负例拦截：成功拒绝漏掉候选编号与非二元折中结论（返回退出码 `1`）。
- **已知限制**：对长文跨章节隐含逻辑关联仍依赖基础模型结合 `distant_context_anchors` 与完整段落上下文作出语义判定；若 Word 文档缺失或损坏会如实记入 `uncertainties`。
