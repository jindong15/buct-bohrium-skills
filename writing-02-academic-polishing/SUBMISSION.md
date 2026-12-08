# Submission Overview (`writing-02-academic-polishing` v3)

## 好任务
本 Skill 面向 **“学术语言润色”** 任务：针对科技论文与学术报告“语法和表达虽顺，但润色过程中悄悄篡改数值/统计符号、改变作者谨慎断言强度（把相关改写成因果）、丢失否定条件、或引入中英文混用/中式英语（Chinglish）”的高频问题。
- **核心痛点**：通用润色常把 `associated with` 误改写成 `proves/causes`，把 `p < 0.05` 或 `±` 误差篡改或删漏，破坏 `(Author, Year)`/`\cite{}`/`Fig.` 锚点，或在长文中混用英美拼写与缩写未首出定义；手工逐句抄录原文构造 `change_log` 又极易耗尽 Agent 上下文预算。
- **不处理范围**：不代做文献检索补引、实验设计修改或审稿回复信立场替作者做主；语义边界模糊处统一标注 `requires_author_confirmation: true`。

## 好作品
- **入口 `SKILL.md`（v3）**：三步轻量闭环（`inspect` 锁定受保护实体与语体问题 → 一次性输出干净改稿 + `--mode auto-diff` 自动句对齐与词级差异生成 → `--mode verify` 契约与语义守恒门禁）。
- **零外部依赖脚本 `scripts/polish_guard_and_diff.py`（v3）**：
  - `inspect`：扫描数值、统计不等式与不确定度（`p < 0.05`、`±`、`%`）、Author-Year / Pandoc / LaTeX / 数字引用、`Fig./Table/Eq.` 与 `$...$` 公式，检测英文 Chinglish 与中文口语化表达（如“做了实验”“非常明显”“大大提高”“很多研究”），识别缩写首出与英美拼写/连字符漂移，生成紧凑 `inspect_digest.md`。
  - `auto-diff`：通过 `SequenceMatcher` 自动完成原稿与润色稿句级对齐并生成 `[-old-] [+new+]` 词级差异与 `change_log.md`，同时统计 `requires_author_confirmation_count`。
  - `verify` / 全局护栏：硬性拦截数值/统计符号/`±` 篡改、引用与公式丢失、双向断言强度漂移（相关性升格为因果）、否定词丢失及术语表违例，并校验 Harbor `output_contract`。

## 好效果
- **离线自测验证**：纯标准库 Python 下通过 `examples/self_test.py` 端到端测试，验证可正确通过规范润色并拦截 `associated with -> causes` 因果越界、否定词丢失、数学公式丢失、`p < 0.05` / `±` 统计符号篡改，以及中文口语化检出与 `(Author, Year)` 引用保护。
- **真实赛题迭代记录**：本 Skill 已在 Bohrium Playground `product-arena-02-7051d92d` 连续运行并迭代（v1 `#129969` `65.0` 分 → v2 `#132915` `68.3333` 分），本次 v3 进一步补全 `SUBMISSION.md`、Author-Year 引用保护、统计不等式/`±` 护栏与中文学术口语检测。
