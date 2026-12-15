# 学术论文转 PPT Skill 提交说明（`ppt-paper-to-slides` v2）

## 好任务
研究生组会、学术会议口头报告与论文答辩中，最耗时的工作之一是将一篇结构复杂的学术论文（PDF / Markdown / 附带模板 `.pptx` 与论文插图）提炼成逻辑清晰、图文对应、演讲备注与幻灯片互补且视觉规范的演示文稿。基础 Agent 生成学术 PPT 时常见五大失真：编造论文中并不存在的 Figure/Table 编号、将原理示意图误当作定量实验证据、生硬复制大段论文原文导致文字溢出或字号被压碎（`< 12 pt`）、插图拉扁变形（纵横比失真 `> 5%`）、以及演讲备注与页面要点逐字重复。本课题围绕“零编造图表索引—故事线结构化—等比双栏图文排版—OOXML 几何与字号审计—PDF/PNG 预览导出”构建端到端可核验的论文转学术 PPT Skill。

## 好作品
`ppt-paper-to-slides` v2 是一套纯 Python 3.8+ 标准库可运行（自动兼容 `pymupdf`/`pypdf`/`pdftotext`、`python-pptx`、`soffice`/`pdftoppm`）的学术论文转 PPT 流水线，包含三大核心模块：
1. **多引擎论文解析与图表注册表（`scripts/extract_paper_storyline.py`）**：
   - 自动按 `pymupdf -> pypdf/PyPDF2 -> pdftotext` 链式提取真实 PDF 正文（不假设存在预抽文本层），并同时发现输入目录中的真实插图资源与 `.pptx` 母版/主题字体（`major_latin`/`minor_latin`）；
   - 抽取全部真实 `Figure`/`Table`/`Scheme`/`图`/`表` 编号及图注预览，标记原理示意图（`is_schematic_not_data`），生成 `paper_registry.json` 与紧凑的 `storyline_digest.md`。
2. **模板保真构建与 OOXML 几何审计（`scripts/build_and_verify_deck.py`）**：
   - 支持保留模板 `.pptx` 母版与主题字体，对图文页采用“左文右图”双栏布局，所有插入图片经 `_fit_box_aspect` 严格等比缩放（纵横比失真 `<= 5%`），统一 `word_wrap=True`、标题 `24–28 pt`、正文 `15–18 pt`、图注 `12 pt`；
   - 自动阻断未注册的编造图表编号、超过 5 条要点的页面拥挤风险、以及与页面要点高度雷同（Jaccard `> 0.88`）的演讲备注；
   - 对输出 `.pptx` 执行原生 OOXML 几何审查（画布越界、字号 `< 12 pt`、图片变形 `> 5%`），并在运行环境具备 LibreOffice/`pdftoppm`/`pymupdf` 时渲染真实 PDF 与逐页 PNG 预览图，同时核验 `case_id` 与全部 Harbor `output_contract` 字段。
3. **端到端自测（`examples/self_test.py`）**：内置真实等比插图嵌入正向测试与编造 `Figure 9`/抄袭备注负向拦截测试。

适用条件：学术论文（PDF/Markdown/JSON）转组会/会议/答辩 `.pptx` 演示文稿，支持带模板或无模板生成；不替代深度美术重绘或涉密未公开图表补造。

## 好效果
相较 v1 与基础 Agent，v2 版本实现了四项可核验改进：
1. **多引擎 PDF 与真实插图管线**：打通 `pymupdf`/`pypdf`/`pdftotext` 解析链并支持将论文真实图件按原纵横比自动排入双栏图文页。
2. **硬门禁 OOXML 视觉质检**：自动拦截画布越界、`< 12 pt` 过小字号与 `> 5%` 图片拉伸，避免肉眼难发现的排版破损。
3. **严格溯源与备注互补**：每页绑定 `paper_anchors` 与已注册图表编号，通过 Jaccard 阈值确保演讲备注提供额外讲解而非复读页面要点。
4. **本地自测通过**：在包含真实插图与模板的本地端到端测试中，正向构建生成有效 OOXML `.pptx` 并通过全部几何/溯源/契约审计（`rc=0`）；负向测试精准拦截编造 `Figure 9` 与复读备注（`rc=1`）。正式案例评测分数以平台实际运行为准。
