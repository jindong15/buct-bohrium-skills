# SUBMISSION — ppt-paper-to-slides (`ppt-c7b80f0d`, v4)

## 好任务
本 Skill 面向「论文转学术 PPT」任务：解决通用 Agent 把论文段落堆成纯项目符号文字墙、PDF 矢量插图漏提取、图表编号与引用错位、把示意图充当定量实验结果、覆盖模板母版/字体、演讲备注照抄正文以及 `result.json` 与渲染结果脱节的问题。

## 好作品
`ppt-paper-to-slides` v4 由两大脚本与配套版面规范协同构成：
1. **`scripts/extract_paper_storyline.py`（v4）**：全量落盘论文原文至 `extracted_sources/`，构建带 `is_schematic_not_data` 标记的图表注册表，解析 `.pptx` 模板主版/版式/配色/字体；新增 **PDF 矢量图页面渲染与高信息量图区自动裁剪兜底**（PyMuPDF + PIL），确保纯矢量绘图论文也能提取实图供幻灯片引用。
2. **`scripts/build_and_verify_deck.py`（v4）**：保持真实模板母版/版式继承（无静默降级、清 `p14:sectionLst` 与空占位符）、Latin+CJK（`a:ea`）字体与 WCAG 对比度；新增 **4 种顶会级视觉布局原语**（`kpi_strip` 圆角 KPI 卡片、`two_column_cards` 对称对比卡、`figure_evidence` 58%/40% 黄金分割实图页、`academic_table` 三线学术原生 `a:tbl`）；LibreOffice 渲染后自动生成 `/app/work/ppt/deck_contact_sheet.png` 缩略图墙供视觉密实度复检；`--sync-result` 采用合并安全模式，绝不覆写自定义字段。

## 好效果
通过 `examples/self_test.py` 在临时目录完成离线验证：
- 5 页混搭 4 种视觉布局（封面 + `kpi_strip` + `two_column_cards` + `figure_evidence` + `academic_table`）正向全通过（`passed: true`, `error_count: 0`）；
- 验证 PDF 矢量图自动裁剪函数正常输出裁剪图；验证 `--sync-result` 完整保留 `custom_agent_note` 自定义字段；
- 负向守卫精准阻断在 `role="results"` 页仅引用示意图 `Fig. 1`。
以上仅报告本地离线验证结果，正式得分以平台 Harbor 评测为准。
