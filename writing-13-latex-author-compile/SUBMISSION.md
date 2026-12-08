# Submission Overview (`writing-13-latex-author-compile` v3)

## 好任务
本 Skill 面向 **“LaTeX 写作与编译”** 科研工程任务，解决科技论文在创建、跨期刊/学位模板迁移、公式表格排版以及源码修复中的高频痛点：
- **核心痛点**：通用 Agent 处理 LaTeX 时常硬编码 `main.tex`、忽略 `\input` 子文件、被 Pass 1 级联报错淹没、忽略 `bibtex`/`biber` 多遍收敛与 `.blg` 告警、或用 `\resizebox` 掩盖宽表溢出；即使编译返回 0，PDF 内仍常残留 `??` / `[?]` 未解析引用、空白页或缺少可复现构建记录（宏包版本、引擎与精确命令序列）。
- **不处理范围**：不伪造缺失的商业/专有 `.cls` 模板或系统字体，遇到环境缺失时如实探测并标注 `status: "partial"` 与 `uncertainty`。

## 好作品
- **精简入口 `SKILL.md`（v3）**：四步闭环（`inspect` 静态预审 → `build` 收敛编译与日志/PDF审计 → `diff` 行级变更溯源 → `validate` 契约与诚实性门禁），围绕 `output_contract` 与 Harbor 预算优化上下文开销。
- **零外部依赖统一工具链 `scripts/latex_toolkit.py`（v3，纯 Python 标准库）**：
  1. `--mode inspect`：自动发现入口 `.tex` 与 `\input`/`\include` 树，探测 TeX 引擎及 `kpsewhich`/`fc-list`/`pdftotext`/`pdfinfo`/`pdftoppm`，执行**编译前静态审计**（缺失宏包与本地 `.cls/.sty`、宏包加载顺序与冲突如 `hyperref`/`cleveref`/`subfig+subcaption`、重复 `\label`、悬空 `\ref`、`.bib` 缺失条目、缺失插图/包含文件、模板元数据与未转义下划线），并生成 `<= 3 KB` 的 `agent_digest.md`。
  2. `--mode build`：Pass 1 Fail-Fast 止损并输出去重后的根因列表 `primary_root_causes`（含 `file:line` 与 `fix_hint`）；自动触发 `bibtex`/`biber` 并解析 `.blg`（`bib_diagnostics`）；按 `rerun_needed` 自动推进至多 4 遍收敛；从 `.log` 提取 `loaded_packages_and_classes` 与可复现命令链 `reproduce_commands`；使用 PyMuPDF 或 Poppler（`pdftotext`/`pdfinfo`/`pdftoppm`）审计成品 PDF 的 `??`/`[?]` 与空白页并渲染 PNG 预览。
  3. `--mode diff`：基于 `difflib.unified_diff` 自动比对原始工程与交付工程，生成带 `file:Lstart-Lend` 精确行号溯源的 `change_records`。
  4. `--mode validate`：递归校验所有 `\input` 子文件的 `\begin`/`\end` 配对、`case_id` 与 `output_contract` 全字段覆盖，并强制执行**诚实性门禁**（当 `build_report.compile_succeeded` 为 `False` 时拒绝 `status: "success"`）。
- **工程参考手册**：`references/latex_production_templates.md` 与新增 `references/error_repair_playbook.md`，系统覆盖宏包加载序、公式单位正斜体、`tabularx`/`longtable` 跨页表、`natbib`/`biblatex`、`ctexart` 字体回退与级联排错。

## 好效果
- **离线全链路验证**：纯标准库 Python 下通过 `examples/self_test.py` 端到端测试，实测覆盖静态引用/包序/缺失资源预审、`agent_digest.md` 体积约束（`<= 3 KB`）、`.log` 级联去重与包版本提取、`.blg` 解析、`diff` 精确行号生成以及诚实性门禁拦截。
- **真实赛题迭代记录**：本作品基于 Bohrium Playground 平台 `product-arena-07-865de7e4` 持续迭代——v1 首版（Attempt `#129974`）得分 `47.3333`；v2 两轮重提交（`#131975`、`#132750`）因平台评测节点 `JudgeUnavailable` 未完成出分；本次 v3 补齐静态图谱预审、`.blg` 解析、Poppler PDF 审计回退、Diff 溯源与 `SUBMISSION.md`，全面强化可核验性与一次编译通过率。
