# Submission Overview (`reading-10-literature-notes` v2)

## 好任务
本 Skill 面向 **“文献总结与结构化笔记”** 任务：针对科研文献梳理中“笔记与原文脱节找不到出处、遗漏核心结论成立前提与局限条件、同义缩写词条重复拆分、对无页码的 XML/JSON 语料编造 PDF 页码”等高频痛点。
- **核心痛点**：通用摘要往往按通用模板套写，打乱论文本身的章节逻辑骨架，且缺少逐条回溯锚点与“机器可核验事实 vs 人工确认项”的边界区分。
- **不处理范围**：不捏造未在文献中出现的页码、样本量或对照组结论；缺失信息统一标为 `"unreported"` 并记入 `uncertainty`。

## 好作品
- **入口 `SKILL.md`（v2）**：三步轻量闭环（`index_paper_structure.py` 提取原始章节顺序、段落锚点与 `<= 3 KB` `agent_digest.md` → 编写结构化 `paper_card`/`section_summaries`/`knowledge_points` → `verify_notes_grounding.py` 逐字引文校验、别名冲突去重、导出现成可读 `structured_notes.md` 与 Harbor 契约门禁）。
- **零外部依赖多格式索引与核验脚本（v2）**：
  - `scripts/index_paper_structure.py`：支持 JSON、**JATS/PMC XML（`.xml/.nxml`）**、**LaTeX（`.tex`）**、Markdown/TXT 以及 PDF（兼容 PyMuPDF、`pypdf` 与 Poppler `pdftotext` 回退），自动识别缩写与图表引用，生成受控篇幅的 `paper_outline.md` 与 `<= 3 KB` `agent_digest.md`。
  - `scripts/verify_notes_grounding.py`：支持直接对 `/app/output/result.json` 校验（无需强制另写 `--notes` 冗余副本），核验 `paragraph_id` + 原文 `quote` 逐字回链、无 PDF 语料禁止编造 `page`、章节顺序一致性，以及新增**知识点跨词条别名冲突检测**。

## 好效果
- **离线自测验证**：纯标准库 Python 下通过 `examples/self_test.py` 端到端测试，验证 JATS XML 解析、`<= 3 KB` `agent_digest.md`、直接 `--result` 校验导出 `structured_notes.md`，以及精确拦截捏造引文、无 PDF 编造页码与知识点别名冲突。
- **真实赛题迭代记录**：已在 Bohrium Playground `product-arena-06-6d8cf72b` 参赛取得 `75.6667` 分（Attempt `#129943`），本次 v2 补齐 JATS XML/LaTeX/Poppler 多格式回退、紧凑摘要、单 JSON 校验与别名去重门禁及 `SUBMISSION.md`。
