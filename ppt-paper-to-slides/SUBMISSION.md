# 学术论文转 PPT Skill 提交说明（`ppt-paper-to-slides` v3）

## 好任务
研究生组会、学术会议口头报告与论文答辩中，将复杂的学术论文（PDF / DOCX / Markdown / 附带模板 `.pptx` 与论文插图）转化为结构清晰、图文可溯源、可编辑且符合模板规范的演示文稿是一项高频痛点。基础 Agent 在这一链路中常见六类失真：直接搬运段落丢失“问题—方法—证据—限制”主线、编造论文中不存在的 Figure/Table 编号、将原理示意图当作定量实验证据、忽略模板母版与中英文字体配对（导致换机/导出崩版）、文字溢出或图片拉伸变形/元素重叠、以及演讲备注缺失或与页面要点逐字重复。本课题围绕“全量原文抽取—故事线分桶与图表注册—真实模板继承构建—OOXML/溯源/示意图硬门禁审计—渲染一致性校验”构建端到端可核验的学术论文转 PPT Skill。

## 好作品
`ppt-paper-to-slides` v3 基于 Python 3.8+ 标准库（自动兼容 `python-pptx`、`pymupdf`/`pypdf`/`pdftotext`、`fc-list`、`soffice`/`pdftoppm`/`PIL`），包含两个核心脚本与一套结构化规范：
1. **全量抽取、故事线分桶与模板画像（`scripts/extract_paper_storyline.py` v3）**：
   - 同时解析 `case.json`/`input.json` 与 `task.md`，抽取 `slide_count_rule`（`exact`/`min`/`max`）、`duration_minutes`、`target_audience`、`required_output_files` 与 `output_contract_keys`，并读取脱敏后的 `environment/resources.yaml`；
   - 支持 `.pdf`（`pymupdf -> pypdf -> pdftotext`，加密/扫描件诚实告警并去重抽取 `>= 120x120` 内嵌图）、`.docx`（标准库解析段落与表格）、`.md/.txt/.tex/.csv/.tsv/.json` 与独立图片，完整正文写入 `extracted_sources/` 供 Agent 精读；
   - 生成锚点块 `B001..`（含 `metrics_detected`）与 6 类故事线分桶；图表注册表优先识别正式图注（支持 `S1`/`1a`/中文图表），对 `is_schematic_not_data` 跨引用 OR 合并；
   - 以原生 OOXML 深度解析 `.pptx` 模板与原稿（`slide_size`、`safe_zone`、`major/minor` 的 `latin/ea/cs` 字体、`theme_colors`、`master_background`、版式角色推断、带 `slideMaster` 回退的占位符坐标、`fc-list` 本地字体缺失检测），产出向后兼容的 `paper_registry.json` 与紧凑的 `storyline_digest.md`。
2. **模板继承构建与硬门禁审计（`scripts/build_and_verify_deck.py` v3）**：
   - **杜绝静默降级**：当存在真实模板 `.pptx` 时强制要求 `python-pptx` 继承母版与版式（清理模板示例页及悬空 `p14:sectionLst`，移除空置未使用占位符）；
   - **丰富可编辑排版**：支持占位符类型精准匹配、封面元数据/页脚/页码、单栏、双栏对比、左文右图（多图等比平铺+`12 pt` 图注）、原生可编辑 PowerPoint 表格（主题色表头、斑马纹、WCAG 对比度）、Latin+CJK（`<a:ea>`）字体配对与不压碎字号（`>= 12 pt`）的智能自适应；
   - **全维度硬门禁质检**：校验 `slide_size` 一致性、合法模板版式、无空置占位符、非封面页标题字体与位置一致（`dx, dy <= 182880 EMU`）、画布越界、垂直文本溢出（含 `slide -> slideLayout -> slideMaster` 坐标回退）、图片变形（`<= 5%`）、2D 元素重叠、页级 `paper_anchors`、已注册图表 ID、硬拦截“仅引示意图充当结果页（`role="results"`）”、演讲备注长度（`>= 20` 字符）与去重（`Jaccard <= 0.85`）、`slide_count_rule`；
   - **诚实渲染与结果同步**：调用 LibreOffice/`pdftoppm`/`pymupdf` 校验 PDF 页数一致性、字体与空白页（无 `soffice` 时诚实记录于 `uncertainty`）；支持 `--sync-result` 自动同步 `result.json` 与 `--md-report-out` 输出 `evidence_and_render_report.md`。
3. **端到端离线自测（`examples/self_test.py`）**：覆盖真实多版式 `.pptx` 模板的 5 页双语正向测试（含 `.md`+`.docx`、双图平铺、原生表格、`--sync-result` 与报告）及 6 项负向拦截测试。

适用范围：学术论文（PDF/DOCX/Markdown/JSON/TeX/CSV）转组会/会议/答辩 `.pptx` 演示文稿；不替代专业美术重绘或涉密/未提供数据补造。

## 好效果
相较 v2，v3 完成了从“单页生成+基础几何校验”到“完整模板继承+全维度 OOXML 与溯源硬门禁”的升级：
1. **修复文档断链并补齐全量原文管线**：修正原 `SKILL.md` 中指向不存在文件的引用，并将 PDF/DOCX 完整文本落盘至 `extracted_sources/`。
2. **打通真实模板继承与双语排版**：引入 `p14:sectionLst` 清理、空占位符剔除、`<a:ea>` 中英文字体配对、WCAG 对比度、原生 `a:tbl` 表格、多图等比平铺及 `slideLayout/slideMaster` 回退坐标审查。
3. **收紧科学诚信门禁**：新增 `role="results"` 仅引用示意图的硬错误拦截、`slide_count_rule` 约束、演讲备注下限（`>= 20` 字符、`Jaccard <= 0.85`）及 `--sync-result` 一致性同步。
4. **本地离线自测通过**：详见 `examples/self_test.py` 实际运行输出（正向 5 页双语模板继承构建 `rc=0`，6 项负向拦截全部精确返回 `rc=1`）。正式案例评测分数以平台实际运行为准。
