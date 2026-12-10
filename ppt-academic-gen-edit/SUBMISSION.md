# SUBMISSION — ppt-academic-gen-edit (`ppt-6ad93034`)

## 好任务
本 Skill 面向「学术 PPT 生成与编辑」赛题，解决科研人员将论文/实验材料转化为学术汇报或对已有草稿做定向修订时的五类痛点：整段摘要硬塞进文本框、数字与图表引用脱离论文擅自编造、模板母版与字号风格被覆盖、局部改一页连带改坏其余页面且无前后对比与回退线索、演讲备注直接复制正文要点且缺失真实渲染自查。适用从论文新建汇报或按模板对现有 `.pptx` 做局域迭代，明确不处理与汇报无关的底层算法重训练，也不替代科研绘图数据拟合。

## 好作品
Skill 由入口规范、源码契约解析、PPTX 构建/局域编辑与确定性校验闭环组成：
1. **`SKILL.md`**：锁定“先读源材料与母版→零编造图号与指标→增量改页留痕→讲稿非复读→真实导出渲染或诚实报缺”流程；
2. **`scripts/inspect_presentation_case.py`**：纯标准库（可选配合 `PyMuPDF`、`python-pptx`）解析论文文本/PDF、提取全量 `Figure`/`Table` 注册表、模板版式列表及原始起始 `.pptx` 逐页快照，输出 `/app/work/ppt/source_registry.json`；
3. **`scripts/edit_and_verify_deck.py`**：支持依据 `slide_plan.json` 从模板生成或对已有 `.pptx` 做保留母版的定向编辑（优先 `python-pptx`，缺省环境提供标准库合法 OOXML 回退），输出逐页前后对比与回退说明 `slide_diff.json`，并自动拦截未在论文出现的虚假图号、过密要点、与正文高度雷同的演讲备注及 `output_contract` 缺项，尝试调用 `soffice` 渲染 PDF 并诚实记录工具缺失。

## 好效果
通过 `examples/self_test.py` 在临时目录构造带真实 OOXML 起始文稿、注册图表清单（`Fig. 1`、`Table 1`）与 `output_contract` 的端到端测试：
1. 正向测试验证了 2 页保留 + 第 2 页局域更新的合法 `.pptx` 生成、非空 `slide_diff.json`（准确标注 `unchanged` 与 `modified`）、独立口语化备注与契约全项通过（`passed: true`, `error_count: 0`）；
2. 负向拦截测试验证了当某页引用论文不存在的 `Fig. 9` 或演讲备注复制幻灯片要点（相似度 > 0.88）时，`edit_and_verify_deck.py` 均准确报错拦截（exit code `1`）。
仅报告本地自测验证，隐藏测试集实际得分以平台 Harbor 评测为准。
