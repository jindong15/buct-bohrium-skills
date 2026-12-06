# Submission Overview (`writing-bilingual-terminology-builder` v2)

## 好任务
本 Skill 面向 **“科研写作｜专业领域中英术语库建设”** 任务：针对中英学术写作与跨语言科研材料整理中“术语译法飘忽、同义词重复录入、同一论文多入口重复计数、缺少出处位置和概念使用边界、后续增补覆盖原有编号”的核心痛点。
- **支持三类核心场景**：`C01` 审校已有术语表并剥离无据旧笔记、`C02` 从文献材料与来源卡新建结构化中英术语库、`C03` 依据变更请求修订/合并词条并保留历史记录与稳定 ID。
- **期望产出**：完整交付 `terms.json`、`pending.json`、`sources.json`、`evidence.json`、`changes.json`、`run-log.json` 与 `summary.md` 七件套产物（严格文本格式）。
- **不处理范围**：离线环境中不声明完成未实际执行的联网检索；不为凑足目标条目数量而将“仅关键词出现”当成完整定义或编造译文/引文。

## 好作品
- **入口 `SKILL.md`（v2）**：约定离线优先、来源卡与 `sources.json` 及同一论文多入口（同 DOI/标题）严格去重、“关键词出现≠定义完成”、诚实使用 `missing/unread/access_failed/concept_mismatch` 待补证状态码、记录 `read_scope` 与离线全文受限影响，以及 `C03` 维护保留原始稳定 ID 的三步工作流。
- **预处理脚本 `scripts/ingest_terminology_case.py`（v2）**：纯 Python 标准库实现，自动识别 `C01`/`C02`/`C03` 模式，合并 `sources.json` 与 `source-cards/*`，并自动检测同 DOI/同标题/显式互指的**同论文多入口重复组 `duplicate_paper_groups`**，在 `<= 3 KB` 的 `term_digest.md` 中高亮提示规范主源与需归并别名源。
- **确定性核验脚本 `scripts/verify_terminology_outputs.py`（v2）**：逐一检查七件套文件齐全性、术语必填字段、标点/空白归一化后的本地引文真伪、待补证状态码合法性、`read_scope` 完整提示，以及 `C03` 维护中合并与移入 `pending.json` 条目的稳定 ID 追溯（零静默删词）。
- **演示词库资源 `examples/sample_library/`**：附一套脱敏验证的多孔材料气体吸附与膜分离离线演示词表，供评测与复用参考。

## 好效果
- 已在纯标准库 Python 环境下通过 `examples/self_test.py` 离线自测：
  - 验证 `C03` 维护及同论文多入口（同 DOI/标题 `S1` 与 `S1_mirror`）自动检出、同义词合并（`T2_dup`→`T1`）、无充分定义旧条目合法转入 `pending.json`（`access_failed`）并零警告通过校验（`rc=0`）。
  - 验证负例拦截：成功拦截伪造文献原文引语（`rc=1`）。
- **已知限制**：概念语义等价判定（判断是否真正 `concept_mismatch`）仍由基础模型结合上下文完成；当输入包未附文献全文或外部访问受限时，工具按 `access_failed` 或 `unread` 如实进入待补证队列，绝不猜测补全。
