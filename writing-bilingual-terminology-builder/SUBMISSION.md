# Submission Overview (`writing-bilingual-terminology-builder`)

## 好任务
本 Skill 面向 **“科研写作｜专业领域中英术语库建设”** 任务：针对中英学术写作与跨语言科研材料整理中“术语译法飘忽、同义词重复录入、缺少出处位置和概念使用边界、后续增补覆盖原有编号”的核心痛点。
- **支持三类核心场景**：`C01` 审校已有术语表并剥离无据旧笔记、`C02` 从文献材料与来源卡新建结构化中英术语库、`C03` 依据变更请求修订/合并词条并保留历史记录与稳定 ID。
- **期望产出**：完整交付 `terms.json`、`pending.json`、`sources.json`、`evidence.json`、`changes.json`、`run-log.json` 与 `summary.md` 七件套产物（严格文本格式）。
- **不处理范围**：离线环境中不声明完成未实际执行的联网检索；不为凑足目标条目数量而编造译文或引文。

## 好作品
- **入口 `SKILL.md`**：约定离线优先、来源卡与 `sources.json` 严格去重不重复计数、诚实使用 `missing/unread/access_failed/concept_mismatch` 待补证状态码、以及 `C03` 维护保留原始稳定 ID 的三步工作流。
- **预处理脚本 `scripts/ingest_terminology_case.py`**：纯 Python 标准库实现，自动识别 `C01`/`C02`/`C03` 模式，读取并去重 `sources.json` 与 `source-cards/*`，提取已有旧表、建表提纲及变更请求，生成 `<= 3 KB` 的 `term_digest.md`。
- **确定性核验脚本 `scripts/verify_terminology_outputs.py`**：逐一检查七件套文件齐全性、术语必填字段（中英文/子方向/定义/边界/别名/证据链/收录状态 `collected`）、每条引文在 `source-cards/` 中的逐字真伪、待补证状态码合法性、以及 `C03` 变更前后差异日志与零静默删词。
- **演示词库资源 `examples/sample_library/`**：附一套经过整理并脱敏验证的多孔材料气体吸附与膜分离离线演示词表，供评测与复用参考。

## 好效果
- 已在纯标准库 Python 环境下运行 `examples/self_test.py` 全链路离线自测，100% 通过：
  - 验证全部三种业务模式：`C01` 旧表审查、`C02` 基于来源卡建表（含将缺证条目正确放入 `pending.json`）、`C03` 变更请求更新与重复词形合并（验证旧 ID 稳定保留且 `changes.json` 完整记录前后变化）。
  - 验证负例拦截：成功拦截悬空 `evidence_id`、伪造文献原文引语与待补证理由编码错误（准确返回非零退出码）。
- **已知限制**：概念语义等价判定（判断是否真正 `concept_mismatch`）仍由基础模型结合上下文完成；当输入包未附文献全文或外部访问受限时，工具按 `access_failed` 或 `unread` 如实进入待补证队列，绝不猜测补全。
