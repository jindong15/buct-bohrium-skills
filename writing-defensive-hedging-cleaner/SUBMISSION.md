# Submission Overview (`writing-defensive-hedging-cleaner` v4)

## 好任务
本 Skill 面向 **“去除稿件中的冗余防御性表达”** 任务：针对论文讨论节常见的“先立靶子再退缩（适用于所有情况 → 需谨慎）、堆砌材料未提及的混杂猜想、以及先发制人式自我否定套话”，在精准清理退让废话的同时，严格保护**真实研究设计限定（非随机/回顾性/小样本）、阴性/无显著结果、已报告局限、作者未来建议与锁定范围**。
- **核心痛点**：常规去退让往往连带删掉 `non-randomized` 或 `no significant difference` 导致事实反转（触发 `R <= 40` 封顶）；而此前规则把无危害的稻草人声明中 `100%` 误当核心数值拦截，或在 DW01/DW02 间要求冗余拷贝多份文件也消耗了宝贵的模型推理预算。
- **不处理范围**：不修改研究事实与统计显著性结论，不改动锁定或忠实翻译段落；原稿若已准确克制，诚实原样保留并记录 `no_op_justified: true`。

## 好作品
- **入口 `SKILL.md`（v4）**：三步轻量闭环（`analyze_defensive_hedging.py` 生成 `<= 3 KB` `hedging_digest.md` → 单次撰写 `/app/output/revised_discussion.md` + `result.json` → `--revised`/`--result` 直接门禁校验），省去冗余中间 JSON 抄写，完整覆盖 DW01/DW02 交付规范及 S3 可配置性 / S4 复现状态要求。
- **零外部依赖分析器 `scripts/analyze_defensive_hedging.py`（v4）**：修复文件分类优先级（文件名含 `原稿`/`draft`/`discussion`/`manuscript` 时即便含 `材料`/`material` 也优先识别为待改稿），纳入 `task.md` 与 `output-contract.md` 读取，并扩充“先发制人自我否定/伪混杂猜测/不能推广至全部”等中英文冗余设防识别词典。
- **零外部依赖边界核验器 `scripts/verify_revision_boundaries.py`（v4）**：支持 `--revised` 与 `--result` 免中间包直验，严格锁定研究设计限定、阴性结果（允许等价忠实表达）、统计 `p` 值、实质性实验数值与锁定段落，同时将删去稻草人声明中的 `100%` 或单字序号降为非阻塞提示。

## 好效果
- **离线自测验证**：纯标准库 Python 下通过 `examples/self_test.py` 全链路测试，验证 `task.md` + `manuscript_materials.md` 文件分类正确性、扩充自我否定套话检出、删去稻草人 `100%` 无误报放行、单文件直验模式以及删去 `non-randomized` / `p = 0.41` 硬拦截。
- **真实赛题迭代记录**：已在 Bohrium Playground `challenge-44dab433` 连续参赛（v1 `#139798` `77.27` → v2 `#145229` `78.0` → v3 `#145733` `76.33`），本次 v4 消除单字/`100%` 误报与中间 JSON 冗余，并扩充冗余设防召回与文件分类健壮性。
