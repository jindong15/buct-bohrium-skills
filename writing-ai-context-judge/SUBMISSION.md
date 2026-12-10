# Submission Overview (`writing-ai-context-judge` v4)

## 好任务
本 Skill 面向 **“语境判别：AI 特征是否构成编辑问题”** 科研编辑审查任务：针对确定性规则初筛标出的 Word（`.docx`）黄色高亮候选表达（`C01-1`..`C03-12`），严格二元裁定 **`应修改`** 或 **`应保留`**，指出语境功能、原文可回查依据与处理方向，且**绝不越界改写原文或扩大候选范围**。
- **核心痛点**：初筛脚本只看表面句式（如排比、过渡词、限定语），无法区分“空泛 AI 套话 / 观察性数据过度外推管理处方（`应修改`）”与“承担正式定义、方法先后顺序、测量互证、临床或伦理边界的正常学术表达（`应保留`）”；同时长文档（如 C02 生态、C03 社会学）中若仅按前 12 个段落截断远端锚点，会漏掉文末关键的 `Limitations`/`Ethics`/`Discussion` 依据。
- **不处理范围**：不输出改写稿，不对未编号句子妄下编辑结论，不输出模棱两可的“建议微调”中间判定。

## 好作品
- **入口 `SKILL.md`（v4）**：三步闭环（读取 `common/task-instruction.txt`、`common/output-requirements.md` 与 `judge_digest.md` → 四步语境决策树：语义负载测试 / 过度外推测试 / 空壳包装测试 / 跨章节远端核验 → 确定性门禁），完整覆盖 S3 可配置性与 S4 复现状态要求。
- **零外部依赖提取器 `scripts/extract_docx_candidates.py`（v4）**：提取 `.docx` 黄色高亮候选、正文优先于汇总表去重及 `source_hashes`，并将远端上下文检索升级为**分桶采样（Methods / Results / Discussion / Limitations / Ethics / Theory 各取代表段，最多 18 条）**，彻底解决长文档漏采文末 `Limitations` 与 `Ethics` 锚点的问题。
- **零外部依赖核验器 `scripts/verify_context_judgments.py`**：强制 100% 候选编号覆盖、严格 `应修改`/`应保留` 二元判定、禁止全文改写键、引文回查提示与双向 `handling_direction` 检查。

## 好效果
- **离线自测验证**：纯标准库 Python 下通过 `examples/self_test.py` 端到端测试，验证即使文档包含 15+ 段早期 `Methods` 内容，分桶采样仍能同时捕获 `Methods` 与文末 `Limitations`/`Ethics` 远端锚点，且精确拦截非二元判定与候选漏判。
- **真实赛题迭代记录**：已在 Bohrium Playground `ai-53cb5f80` 多次实测（v1 `#142446` `63.0` → v2 `#145249` `68.3333` → v3 `#145732` `63.6667`），本次 v4 针对性修复远端锚点截断盲区并强化四问判定决策树。
