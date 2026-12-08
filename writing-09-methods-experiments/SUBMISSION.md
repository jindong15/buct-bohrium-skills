# Submission Overview (`writing-09-methods-experiments` v2)

## 好任务
本 Skill 面向 **“方法与实验章节写作”** 任务：针对从零散代码、YAML/JSON 配置、训练日志、CSV 表格与实验笔记整理 Methods & Experiments 章节时，极易出现的“超参数前后文件不一致、正文数值与参数表冲突、补全未报告的随机种子/硬件环境/划分比例、以及只写流程不写可执行细节与局限边界”等痛点。
- **核心痛点**：不同配置文件或脚本 CLI 参数常存在数值冲突（如 `config.yaml` 中 `lr=1e-3` 而 `train.log` 为 `5e-4`），若 Agent 擅自选定一个值或脑补缺失的 GPU/种子，会导致实验不可复现。
- **不处理范围**：不编造缺失的硬件、种子、数据集划分或基线配置；所有未报道项与跨文件冲突一律显式记入 `gaps_and_author_confirmation` 与 `uncertainty`。

## 好作品
- **入口 `SKILL.md`（v2）**：三步轻量闭环（`extract` 提取事实账本 + `agent_digest.md` → 单次撰写 `/app/output/methods_and_experiments.md` 与 `result.json` → `verify` 参数表↔正文↔账本一致性与契约门禁）。
- **零外部依赖审计器 `scripts/methods_fact_auditor.py`（v2）**：
  - `extract`：支持 JSON、YAML/TOML/INI、`.py`/`.sh`/`.log` 的 `key: value` 与 `--cli-flag` 提取，统计 CSV/TSV 行列结构（`csv_summaries`），中英文双语匹配五大可复现性槽位（随机种子、硬件、软件版本、数据集划分、重复轮次），自动标记跨文件冲突并生成 `<= 3 KB` 的 `agent_digest.md`（含参数来源初表）。
  - `verify`：支持 `--manuscript` 直接核验外部 Markdown 稿件（避免 JSON 内重复抄录正文），核对 `parameter_table` 与来源账本、正文数字一致，并强制要求在 `gaps_and_author_confirmation` 中披露全部配置冲突与缺失槽位。

## 好效果
- **离线自测验证**：纯标准库 Python 下通过 `examples/self_test.py` 全链路测试，验证 CLI 参数与 CSV 结构提取、中文复现槽位识别、`<= 3 KB` `agent_digest.md` 生成、`--manuscript` 直接核验模式，以及篡改 `batch_size` 数值冲突拦截。
- **真实赛题迭代记录**：已在 Bohrium Playground `product-arena-05-64faa4a2` 参赛出分（v1 `#129973` `69.0` 分），本次 v2 新增 CLI 参数解析、CSV 摘要、紧凑摘要文件、`--manuscript` 免重复模式与 `SUBMISSION.md`。
