# SUBMISSION — plotting-g01-series-asset-style-unify (`challenge-c6011c12`, v2)

## 好任务
本 Skill 面向「G01｜系列图的素材与风格统一」任务：解决单篇论文或汇报中多张关联科研插图常见的“同类对象画法不一致、配色与字体割裂、增补或替换新图时风格跑偏、缺少可复用配置”问题。任务聚焦视觉规则统一、指定素材数量精准落实、原科学内容与朝向/节点数严格保持，以及沉淀可跨图复用的样式与素材注册表。

## 好作品
在 v1 锚点图优先（Anchor-First）与双注册表（`style_config.json` / `asset_mapping.json`）架构基础上，v2 新增两大核心增强：
1. **模块化 `<defs>` 矢量系列渲染器（`scripts/render_series_svg.py`）**：针对需要交付可编辑 SVG + PNG 预览的系列图案例，从同一份 `style_config.json` 自动生成共享 `<defs>` 箭头标记与图标符号库，批量渲染所有既有图、替换图与新增图，从底层保证配色、字族、线宽、圆角和横竖朝向 100% 统一，并自动调用 `cairosvg`/`rsvg-convert`/`inkscape` 生成 PNG 预览。
2. **跨图一致性双模态审计（`scripts/audit_series.py` v2）**：除校验 SVG XML 合法性、字体与色板命中率、横竖朝向保持及 `result.json` 契约外，新增基于 PIL 的位图画布底色跨图漂移检测（与锚点图对比背景 RGB 偏差，自动预警风格跑偏图稿）以及声明交付件完整性核查。

## 好效果
通过 `examples/self_test.py` 在临时沙盒完成 3 图系列（含 2 张已有横图 + 1 张新增竖图）零网络实测：
- `render_series_svg.py` 与 `build_style_registry.py` 协同输出完整 SVG + PNG 交付件及可复用配置，通过 `audit_series.py` 全项校验（`passed: true`, `error_count: 0`）；
- 负向用例精准拦截朝向翻转（竖图误渲染为横图）和非法配色/字体漂移。
以上仅报告本地合成样例验证结果，正式得分以平台 Harbor 评测为准。
