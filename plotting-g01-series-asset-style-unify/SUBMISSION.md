# SUBMISSION — plotting-g01-series-asset-style-unify (`challenge-c6011c12`)

## 好任务
本 Skill 面向「科研绘图｜G01｜系列图的素材与风格统一」任务，解决论文或汇报组图常见的一致性断层：
1. **同类对象画法与素材不统一**：不同图稿中的同一个反应模块、细胞或探针素材外观各异、数量也不严格对应；
2. **系列图配色与字体漂移**：图 1 用蓝灰宋体、图 2 变绿橙微软雅黑，增补或替换第 3 张图时难以沿用此前风格；
3. **重绘过程中篡改原始内容**：风格统一时无意翻转图幅横竖方向或丢失原始节点数。

**适用对象与输入/产出**：接收一组已有或待增补的科研图稿、对象与数量说明、给定素材、参考样式规则（`/input/case.json`、`task.md` 与 `environment/resources.yaml`）；实际产出风格一致的系列成品图（按契约要求包含可编辑 SVG 及 PNG 预览或统一位图）、可继续复用的 `style_config.json` 与 `asset_mapping.json` 配置，以及满足 `output_contract` 的 `/app/output/result.json`。不凭空捏造科学内容。

## 好作品
Skill 建立“锚点定调 → 配置固化 → 逐图校验”的系列图工程化体系：
1. **`SKILL.md`**：规范素材与数量精准映射、单一风格圣经锁定、原始内容/横竖版/节点数保留、Anchor-First 先锚定再批量统一以及可复用双配置产出；
2. **`scripts/inspect_case.py`**：标准库盘点系列全部图稿（含新增/替换图）、测量原图宽高方向、记录节点数量与可用绘图模型，输出 `/app/work/series_brief.json`；
3. **`scripts/build_style_registry.py`**：生成可直接复用的样式注册表 `style_config.json`（色板、字体、字号层级、线宽、圆角、锚点基准）与素材映射表 `asset_mapping.json`，同时为系列每张图生成带锚点锁定约束的提示词；
4. **`scripts/audit_series.py`**：自动检查产出图稿存在性、横竖版方向与原图一致性、SVG XML 合法性、跨图字体与色板一致性、可复用配置文件完整性以及 `/app/output/result.json` 契约合规性。

## 好效果
通过 `examples/self_test.py` 在临时沙盒构造 3 图系列任务（含 1 张锚点横版图、1 张普通横版图与 1 张新增竖版子图，输出 SVG+PNG+双配置）完成完整验证：
1. `build_style_registry.py` 成功导出 `style_config.json` 与 `asset_mapping.json` 并按锚点生成 3 份独立锁定提示词；
2. `audit_series.py` 校验 3 张图的矢量 SVG（`palette` 与 `font-family` 完全统一）、PNG 预览图方向（横/横/竖一一对应）及 `result.json` 全项通过（`passed: true`, `error_count: 0`）；
3. 反例测试验证：若某张 SVG 擅自换用其它字体或调色板之外的颜色，或输出图尺寸方向与源图相反，`audit_series.py` 准确报出 `Font mismatch` / `Orientation mismatch` 并返回非零退出码。
以上仅报告本地自测验证结果，隐藏评测集实测得分以平台 Harbor 评测为准。
