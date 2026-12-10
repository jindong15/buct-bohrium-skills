# SUBMISSION — plotting-g03-local-edit-version-guard (`challenge-0000dcf9`)

## 好任务
本 Skill 面向「科研绘图｜G03｜局部修改与连续版本保护」任务，专门解决科研插图局部修改与多轮迭代中最常出现的两类问题：
1. **局部改动波及全局**：仅想替换某个纳米粒子材质、电极颜色或细胞器形态时，背景、相邻对象或标注跟着发生漂移；
2. **多轮修改选错底图 / 覆盖前序成果**：连续改到第 2、3 轮时误回初始底图或未继承前几轮已确认修改，导致之前调好的细节丢失。

**适用对象与输入/产出**：接收原始底图、版本依赖说明、目标区域与局部修改要求（颜色/材质/形状/替换素材）及保护范围（`/input/case.json`、`task.md`、`environment/resources.yaml`）；产出严格基于指定底图修改后的图像、修改前后对照与简明修改记录，以及满足 `output_contract` 的 `/app/output/result.json`。不负责脱离输入凭空捏造不存在的实验细节，也不越界承担 G04 的成组双语文字排版任务。

## 好作品
Skill 将版本号与依赖关系从“自然语言记忆”升级为可校验的版本有向无环图（DAG）：
1. **`SKILL.md`**：规范底图版本锁定、累计继承锁、保护区不变性及 4 步连续编辑闭环；
2. **`scripts/inspect_case.py`**：纯标准库解析各轮修改与版本依赖，计算输入底图与替换素材的 SHA-256 指纹，拓扑排序生成 `/app/work/version_plan.json` 及每轮必须继承的祖先已确认修改列表（`inherited_confirmed_edits`）；
3. **`scripts/build_round_prompt.py`**：按拓扑顺序为每一轮生成包含 `[BASE_VERSION]`（附实际底图 SHA-256）、`[EXACT_LOCAL_EDIT]`、`[INHERITED_CONFIRMED_EDITS_LOCK]` 与 `[PROTECTED_REGIONS_UNCHANGED]` 四段式锁定提示词；
4. **`scripts/version_audit.py`**：计算修改前后局域像素变化包围盒与变化比例（PIL）、生成 Before/After 横向对照图，并校验 `result.json` 中每一轮 `base_version` 血缘与 `output_contract` 完整性。

## 好效果
通过 `examples/self_test.py` 在临时沙盒目录模拟典型双轮连续版本修改链路（`v0 -> R1 改左侧纳米颗粒为金壳 -> R2 基于 R1 将右侧连接箭改虚线并保留 R1 金壳`）完成端到端脚本实测：
1. `inspect_case.py` 正确识别拓扑顺序 `['R1', 'R2']` 并自动为 `R2` 注入 `R1` 的继承锁定条款；
2. `version_audit.py` 成功生成 Before/After 拼接对比图并测得局部像素变动包围盒与变动比例，血缘与 `output_contract` 校验全部通过（`passed: true`, `error_count: 0`）；
3. 反例测试验证：若 `result.json` 中 `R2` 误填为 `base_version: "v0"`，`version_audit.py` 准确报出 `Wrong base_version for R2` 并返回非零退出码拦截。
以上仅反映本地合成样例脚本验证结果，隐藏评测集实测得分以平台运行为准。
