# SUBMISSION — ppt-academic-gen-edit (`ppt-6ad93034`, v2)

## 好任务
本 Skill 面向「学术 PPT 生成与编辑」任务：解决科研汇报制作与多轮修改中的核心痛点——论文正文硬塞进页面、图号/数据凭印象编造、图表图片嵌入被拉伸或越界、局部改页破坏母版和未改动页、多轮修改缺乏逐页 diff 与回退定位，以及演讲备注直接照抄页面要点。

## 好作品
在 v1 溯源拦截与逐页差分留痕的基础上，v2 重点补强了四大工程能力：
1. **全源探查与媒体解包（`scripts/inspect_presentation_case.py`）**：支持 `pymupdf`/`pypdf`/`pdftotext` 多级 PDF 正文抽取，自动解析模板 `.pptx` 主题字体/版式及既有草稿 `.pptx` 逐页内容与内嵌图片（解包至 `extracted_media/`），并登记 `/input/` 独立附图尺寸与合法 `Figure`/`Table` 白名单。
2. **外科手术改页 + 双栏等比配图（`scripts/edit_and_verify_deck.py`）**：编辑模式下严格跳过 `action: "keep"` 未改动页以保护原稿；在新建或编辑图文页时自动采用左右双栏（要点 50% + 等比锁框图片 47% + 12 pt 图注），开启 `word_wrap` 并继承模板主题字体与可读字号层级，同时写入独立口语化 `notesSlide` 演讲备注。
3. **OOXML 几何与内容双层审计 + PDF/PNG 导出校验**：在阻止编造 `Figure`/`Table` 引用、照抄备注（`Jaccard > 0.88`）和要点超载之外，新增 OOXML 级画布越界检查、字号底线检查（`>= 12 pt`）与图片纵横比畸变检查（`<= 5%`），并自动尝试 `soffice` + `pdftoppm`/`pymupdf` 渲染 PDF 与逐页 PNG 预览，工具缺失时如实记录至 `uncertainty`。

## 好效果
通过 `examples/self_test.py` 在临时沙盒完成本地实测（不依赖网络）：
- 正向用例（基于 `starting_deck.pptx` 保留第 1 页、外科手术修改第 2 页并等比嵌入 `Fig. 1` 图片与独立演讲备注）：`verify_and_emit` 全部通过（`passed: true`, `error_count: 0`, `embedded_picture_count: 1`），`slide_diff.json` 准确标记第 1 页 `unchanged`、第 2 页 `modified`；
- 负向用例：精准拦截编造的 `Fig. 9` 引用与照抄页面要点的 `speaker_notes`。
以上仅报告本地自测验证结果，正式得分以平台 Harbor 固定案例评测为准。
