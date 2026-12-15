# SUBMISSION — ppt-template-layout-adapt (`ppt-710fbc72`, v2)

## 好任务
本 Skill 面向「学术 PPT 模板与格式适配」任务：解决科研汇报适配组织模板时最常见的五类失败——仅套用封面与前三页导致后半册版式脱节、从 PDF 论文或既有草稿 PPT 迁入内容时丢图/丢备注、图表图片被拉伸变形、文本框溢出后把字号压到不可读（`< 12 pt`），以及缺少可独立复核的页级证据映射与导出渲染校验。

## 好作品
v2 对前后端管线进行了全面补齐：
1. **全源探查（`scripts/inspect_template.py`）**：同时解析目标模板 `.pptx`（版心 EMU、主题中英文字体与配色、`slideLayout` 与占位符坐标）、原始草稿 `.pptx`（逐页文本、演讲备注与自动解包至 `extracted_media/` 的内嵌图片）、原始 `.pdf` 论文正文（支持 `pymupdf`/`pypdf`/`pdftotext` 多级回退）及独立附图尺寸，并建立论文 `Figure`/`Table` 合法引用白名单与 `slide_limit`/`output_contract` 约束清单。
2. **模板继承 + 等比配图 + 备注写入（`scripts/adapt_and_audit_deck.py`）**：在 `python-pptx` 下真正保留目标模板母版与 `slideLayout` 继承关系；为图文页自动规划左右双栏（左侧要点 50%、右侧等比锁框图片 47% + 12 pt 图注，纵横比畸变 `< 1%`），全册统一主题字体、开启 `word_wrap` 与字号层级（标题 24–28 pt / 正文 15–18 pt），并将独立口语化 `speaker_notes` 写入每页 `notesSlide`（同时提供无依赖 OOXML 回退）。
3. **OOXML 批量一致性与溯源审计**：直接解包产出的 `.pptx` 校验全册 `1..N` 页的 `slideLayout` 关系、形状/图片版心越界、`>= 12 pt` 字号底线、跨页标题字体一致性、图片纵横比畸变 `<= 5%`、演讲备注非照抄要点以及 `Figure`/`Table` 零编造；同时尝试调用 `soffice` + `pdftoppm`/`pymupdf` 导出 PDF 与逐页 PNG 预览并如实记录环境限制。

## 好效果
通过 `examples/self_test.py` 在临时沙盒完成正向与负向全项实测（不依赖网络）：
- 正向用例（3 页模板适配 + `4:1` 宽图等比双栏嵌入 + 独立演讲备注 + `Fig. 1` 溯源）：输出 `adapted_presentation.pptx` 完整通过 OOXML 审计（`passed: true`, `error_count: 0`, `slides_with_notes: 3`, `embedded_picture_count: 1`, `title_fonts: ["Calibri"]`）；
- 负向用例：精准拦截画布越界、`9 pt` 压缩字号、跨页字体混用（`Times New Roman`）、`4:1` 图片挤入 `1:1` 拉伸变形、编造 `Fig. 9` 以及演讲备注照抄要点。
以上仅报告本地自测验证结果，正式得分以平台 Harbor 固定案例评测为准。
