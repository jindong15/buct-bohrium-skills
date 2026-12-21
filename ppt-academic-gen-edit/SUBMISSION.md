# 学术 PPT 生成与编辑 Skill 提交说明（`ppt-academic-gen-edit` v3）

## 好任务
研究生组会、开题中期、答辩与基金评审中，科研人员既需要从论文材料生成逻辑清晰的学术演示稿，也经常需要对已有初稿 `.pptx` 进行多轮“外科手术式”局部修改（保留无关页原样、精准修订指定页、增删页面、替换真实插图/原生表格），并要求保留可核验的页级修改对比（diff）、回退快照与导出渲染检查。本课题聚焦“全量原文解析—模板继承/局部精准编辑—OOXML/溯源/示意图硬门禁—回退对比报告”闭环。

## 好作品
`ppt-academic-gen-edit` v3 包含两个核心脚本（纯 Python 3.8+ 标准库，自动协同 `python-pptx`、`pymupdf`/`pypdf`/`pdftotext`、`fc-list`、`soffice`/`pdftoppm`/`PIL`）：
1. **全量输入解析与双稿消歧（`scripts/inspect_presentation_case.py` v3）**：
   - 同时解析 `case.json`/`input.json` 与 `task.md`（提取 `slide_count_rule`、`duration_minutes`、`target_audience`、`required_output_files`、`contract_keys`）及脱敏 `resources.yaml`；
   - 支持 `.pdf`（`pymupdf -> pypdf -> pdftotext` + 去重内嵌图片提取 + 加密/扫描件诚实告警）、`.docx`（标准库段落与表格解析）、`.md/.txt/.tex/.csv/.tsv/.json` 并落盘完整正文至 `extracted_sources/`；
   - 原生 OOXML 深度解析 `.pptx` 模板与起始稿（`slide_size`、`major/minor` 的 `latin/ea/cs` 字体、`theme_colors`、`master_background`、版式角色推断、带 `slideMaster` 回退的占位符坐标、`slide_xml_sha256`、`baseline_issues` 与 `fc-list` 本地字体检测），消歧 `template_deck` 与 `starting_deck`，并构建图注优先且跨引用 OR 合并 `is_schematic_not_data` 的图表注册表。
2. **模板继承生成、真外科编辑与硬门禁审计（`scripts/edit_and_verify_deck.py` v3）**：
   - 存在真实模板/起始稿时杜绝静默合成降级（强制要求 `python-pptx`）；
   - **真外科编辑模式（`mode="edit"`）**：支持 `--backup-out` 回退快照与 SHA-256 记录；`keep` 页原样保留并在保存后复读校验 `untouched_verified: true`；`edit` 页仅改目标页并在替换新图前清理旧图避免堆叠；`remove` 页按逆序安全删除并清理悬空 `p14:sectionLst`；`add` 页继承现有版式并剔除空占位符；输出完整 `slide_diff.json`；
   - **生成模式（`mode="generate"`）**：清理模板示例页，支持封面元数据、页脚/页码、单/双栏、等比多图平铺与原生可编辑 PowerPoint 表格（`a:tbl`），全量配对 Latin+CJK（`<a:ea>`）字体、WCAG 对比度与 `>= 12 pt` 自适应防溢出；
   - **硬门禁质检**：校验画布越界、字号下限、带 `slideLayout/slideMaster` 回退的垂直文本溢出、图片畸变（`<= 5%`）、2D 元素重叠、非法/编造图表 ID、硬拦截 `role="results"` 仅引示意图、演讲备注长度（`>= 20` 字符）与去重（`Jaccard <= 0.85`）、`slide_count_rule`、LibreOffice PDF/PNG 页数一致性，并支持 `--sync-result` 与 `--md-report-out`。

## 好效果
通过 `examples/self_test.py` 在临时目录完成离线端到端验证：
- **正向测试 A（外科编辑模式）**：基于 3 页真实 `python-pptx` 起始稿执行 Slide 1 `keep`（保存后复核 `untouched_verified: true`）、Slide 2 `edit`（双栏+等比 Fig. 1）、Slide 3 `remove`（逆序真删）、Slide 4 `add`（原生 Table 1 + Fig. 2）及回退快照、`--sync-result`、`--md-report-out`，最终 3 页全部通过校验（`passed: true`, `error_count: 0`）；
- **正向测试 B（模板生成模式）**：基于真实多版式 `.pptx` 模板生成 3 页双语演示稿（封面元数据+双图平铺+原生表格），零空占位符、零重叠通过校验；
- **5 项负向拦截**：编造 `Fig. 9`、复读备注、仅引示意图 `Scheme 1` 充当结果页、超出 `slide_limit`、缺失 `output_contract` 字段（未传 `--sync-result`）均精确返回失败。
以上仅报告本地离线样例测试结果，正式得分以平台 Harbor 评测为准。
