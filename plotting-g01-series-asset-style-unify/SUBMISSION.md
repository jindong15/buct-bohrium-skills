# SUBMISSION — plotting-g01-series-asset-style-unify (`challenge-c6011c12`, v4)

## 好任务
本 Skill 面向「G01｜系列图的素材与风格统一」任务：解决单篇论文或汇报中多张关联科研插图常见的“同类对象画法不一致、配色与字体割裂、参考图色板未自动提取、增补或替换新图时风格跑偏、节点重叠或数量对不上、缺少可复用配置”问题。同时支持多模态生图/编辑模型（Mode A）与可编辑矢量 SVG+PNG（Mode B）两类真实科研场景，明确不处理捏造科学结论或无依据改动原图科学关系。

## 好作品
v3 在 v2 锚点图优先（Anchor-First）架构基础上完成四模块全面升级：
1. **素材分类与参考图色板采样（`scripts/inspect_case.py` v3）**：自动区分 `canonical_asset_files`、`reference_style_images` 与 `source_series_figures`；解析已有 SVG 的尺寸、朝向、文字、色值与节点数；利用 PIL 自动采样参考图背景色与前 5 主色调，供样式表继承；同时兼容 `case.json` 与 `task.md` 的多格式 `output_contract` 与脱敏 `resources.yaml`。
2. **数据驱动样式表与增量复用（`scripts/build_style_registry.py` v3）**：按 `显式 style_rules > 参考图采样色板 > 科学扁平默认色板` 优先级构建 `style_config.json` 与 `asset_mapping.json`；生成含 `[INPUT_IMAGE_ROLES]`、`[STYLE_BIBLE_LOCK]`、`[CONTENT_AND_ORIENTATION_LOCK]`、`[ASSIGNED_ASSETS_AND_EXACT_COUNTS]` 与 `[NEGATIVE_CONSTRAINTS]` 的多模态提示词；支持 `--add-figure-json` 增量新增 Figure N+1。
3. **模块化 `<defs>` 矢量渲染器（`scripts/render_series_svg.py` v3）**：内置 14 个科学图标并支持安全内联外部 SVG 素材（剥离 `<script>` 与规范化 `viewBox`）及 base64 位图图标；按 `count` 绘制真实数量小图标（`1–6` 全画，`>6` 画 5 个 + `×K`）；支持显式坐标/`row-col` 网格/自动多行防重叠布局、分区面板、图例条、中英文 `<tspan>` 自动换行、以及带激活/抑制（T-bar）/双向箭头与贝塞尔回环弧的连线路由。支持 `--figure-id` 单图增量重绘与多后端 PNG 导出。
4. **跨图一致性硬门禁审计与 Contact Sheet（`scripts/audit_series.py` v3）**：校验跨图字体统一、彩色色板合规率（`<= 35%` 越界）、2D 节点框零重叠、节点数量精准一致、朝向与来源长宽比、位图空白/底色 RGB 漂移（`>30` 警告，`>75` 阻断）与色相直方图余弦相似度；自动拼合带标签与底色色块的 `series_contact_sheet.png`，支持 `--sync-result` 与 `--md-report-out`。

## 好效果
通过 `examples/self_test.py` 在临时目录完成离线端到端验证：
- 正向 3 图系列（6 节点自动多行换行横图锚点 + `count=3` 图标计数 + 外部 SVG 素材内联 + 抑制连线 + 分区面板；4 节点横图；3 节点中英双语竖图）并包含真实参考图色板采样、`--sync-result`、`--contact-sheet-out` 与 `--md-report-out`，全部通过（`passed: true`, `error_count: 0`）；
- 5 项负向拦截（字体漂移、横竖朝向翻转、色板跑偏、节点数不匹配、位图黑底 vs 白底严重漂移）全部精准拦截并返回错误。
以上仅报告本地合成样例验证结果，正式得分以平台 Harbor 评测为准。
