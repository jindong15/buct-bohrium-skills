# SUBMISSION — ppt-template-layout-adapt (`ppt-710fbc72`)

## 好任务
本 Skill 面向「学术 PPT 模板与格式适配」赛题，重点解决模板套用中的“半截工程”和隐性崩版问题：例如前两页套用母版而后面仍混用旧字体、为塞进长段文字把字号压到不可读、强行拉伸图表破坏纵横比、文本框越界裁切以及导出缺失校验。适用将科研汇报套入固定学术模板并做全册逐页一致性核查，明确不替代科研数据分析本身。

## 好作品
1. **`SKILL.md`**：建立“模板结构解析→逐页母版映射与等比图表约束→全册 OOXML 底层审计→导出校验”4 步工作流；
2. **`scripts/inspect_template.py`**：纯标准库读取 `.pptx` OOXML 结构，精确提取模板画幅尺寸（EMU）、主题主副字体（`majorFont`/`minorFont`）、主题调色板及全部 `slideLayout` 占位框坐标，生成 `/app/work/ppt/template_profile.json`；
3. **`scripts/adapt_and_audit_deck.py`**：套用模板尺寸、字体与布局生成可编辑 `.pptx`，并直接扫描输出 `.pptx` 压缩包内每一页 `slide*.xml` 与 `rels`，硬校验四项指标：`slideLayout` 继承关系、任意形状越界溢出、小于 `12 pt` 压扁字号或跨页字体飘移、以及 `ppt/media/*` 原图真实像素比与渲染框长宽比偏差（`> 5%` 即拦截），同时校验 `result.json` 契约并诚实记录渲染工具可用状态。

## 好效果
通过 `examples/self_test.py` 在临时沙盒构造模板与 3 页科研汇报完成实测：
1. 正向全册审计验证：`inspect_template.py` 正确识别模板字体 `"Calibri"` 与 16:9 画幅，生成的 3 页 `.pptx` 全部绑定 `slideLayout1.xml`、字号 `>= 18 pt`、零越界、`output_contract` 一次通过（`passed: true`, `error_count: 0`）；
2. 负向故障注入验证：当在 `.pptx` 中注入超界文本框、压扁至 `9 pt` 的小字、跨页混用不一致字体或纵横比被拉伸 2 倍的 PNG 图时，`audit_pptx_ooxml` 精确捕捉全部 4 类版式违规并返回报错（`passed: false`）。
仅报告本地自测验证，隐藏测试集实际表现以平台 Harbor 评测为准。
