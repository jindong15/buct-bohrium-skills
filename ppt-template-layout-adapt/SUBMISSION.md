# SUBMISSION — ppt-template-layout-adapt (`ppt-710fbc72`, v4)

## 好任务
本 Skill 面向「学术 PPT 模板与格式适配」任务：解决科研汇报适配组织模板时最常见的六类顽疾——多 `.pptx` 输入时模板与草稿原稿混淆、长论文 PDF/DOCX 截断导致后半段实验结果丢失、仅套用封面而正文页未继承模板母版与版式（或残留空白占位符）、图表拉伸与原生表格缺失、文本框溢出后被压到 `< 12 pt` 或中英文字体/对比度失衡，以及缺少改前/改后对比记录与导出渲染核验。

## 好作品
v3 在 v2 基础上完成从探查、继承排版到全量审计的全面重构：
1. **智能全源探查（`scripts/inspect_template.py`）**：通过 `case.json`/`task.md`/OOXML 启发式精准区分目标模板与草稿原稿；完整提取主题 Latin/EA/CS 字体与配色（含 `sysClr`）、母版背景色、`slideLayout` 占位符及 `fc-list` 本机可用字体；扫描草稿原稿中的原生表格、内嵌图片及基线缺陷（`baseline_issues`）；将 `.pdf`/`.docx`/`.md`/`.tex`/`.csv` 全文无截断写入 `extracted_sources/`，并提取 `slide_count_rule`、`duration_minutes` 与 `required_output_files` 约束。
2. **真母版占位符继承与富元素排版（`scripts/adapt_and_audit_deck.py`）**：严禁对真实模板退回空白合成；清理示例页（含 `p14:sectionLst` 引用）并自动剔除未使用的空白内容占位符；按 `TITLE`/`SUBTITLE`/`BODY`/`FOOTER`/`SLIDE_NUMBER`/`DATE` 精确匹配占位符；原生支持单栏、双栏文本/图/表、多图等比平铺（纵横比畸变 `<= 5%`）及带主题配色的可编辑原生表格；统一设置 Latin + CJK（`a:ea`）字体与 WCAG 对比度，并通过基于换行估算的非压缩字号步进（硬底线 `>= 12 pt`）防止文本框溢出。
3. **全量 OOXML 审计、渲染核验与一键同步**：新增形状 2D 碰撞重叠检测、文本框纵向溢出检测、跨非封面页 `2..N` 标题位置与字体一致性校验、图号/表号零编造与讲稿去重检查；支持 `--sync-result` 回写 `result.json` 与生成 `adaptation_report.md`，并在有 `soffice` 时校验 PDF 页数一致、字体嵌入与 PNG 空白页检测（缺失环境则如实记入 `uncertainty`）。

## 好效果
通过 `examples/self_test.py` 在临时沙盒完成正向与 10 类负向全项实测（`PYTHONDONTWRITEBYTECODE=1`，零网络依赖）：
- **正向用例**：构建含 3 种版式（Cover / Content / Two-Content）、主题字体配色、示例页及残缺草稿原稿（含原生表格、`4:1` 宽图及 `9 pt`/混杂字体基线缺陷）的完整沙盒；适配生成 5 页含封面、双栏图文、原生数据表、双图平铺与结论的双语汇报 `.pptx`，OOXML 审计一次通过（`passed: true`, `error_count: 0`, `unused_placeholder_count: 0`, `embedded_picture_count: 3`, `table_count: 1`, `slides_with_notes: 5`, `min_font_pt >= 12.0`），并同步产出 `result.json` 与 `adaptation_report.md`。
- **负向拦截**：精准捕获并拦截画布越界、文本框 12 pt 下仍纵向溢出、2D 形状重叠、`9 pt` 压缩字号、`4:1` 挤入 `1:1` 图片畸变、跨页标题字体或坐标漂移、编造 `Fig. 9`、照抄要点讲稿、缺少 `output_contract` 字段及模板 `slide_size` 不匹配等 10 类问题。
以上仅报告本地沙盒自测结果，正式评测得分以平台 Harbor 固定案例运行为准。
