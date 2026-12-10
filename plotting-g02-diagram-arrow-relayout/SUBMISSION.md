# SUBMISSION — plotting-g02-diagram-arrow-relayout (`challenge-1233bebf`)

## 好任务
本 Skill 面向「科研绘图｜G02｜关系图的箭头校正与版面重排」任务，解决机制示意图、流程图或技术框架图在“改错箭头”和“横版转竖版/竖版转横版”时常见的三大问题：
1. **箭头指反或连错对象**：修正后局部箭头方向依旧延续旧图惯性，或抑制关系 `-|` 退化成普通箭头；
2. **版面重排后节点与文字拥挤遮挡**：横改竖时直接缩放导致字体挤在一起、连线穿过文字块；
3. **擅自删减内容腾空间**：为适配新画幅丢掉边缘节点、抑制支路或反馈标注。

**适用对象与输入/产出**：接收原始关系图、节点与边清单、箭头修正说明与目标版面方向要求（`/input/case.json`、`task.md` 与 `environment/resources.yaml`）；实际产出方向正确、无遮挡、零漏节点的关系图成品与逐边核对说明，以及满足 `output_contract` 的 `/app/output/result.json`。正确科学关系完全由输入给出，Skill 不自行杜撰机制或删改科学结论。

## 好作品
Skill 将关系图重构拆为“拓扑求解 → 导引与逐边锁定 → 视觉校验”三层机制：
1. **`SKILL.md`**：明确箭头类型（激活 `->`、抑制 `-|`、双向 `<->`、虚线反馈）零篡改、重排零删节点、先拓扑分层再出图与逐边视觉复核的 5 步工作流；
2. **`scripts/inspect_case.py`**：标准库解析节点、边列表、纠错说明、目标横竖版方向（`vertical`/`horizontal`）及 `environment/resources.yaml` 可用绘图模型；
3. **`scripts/plan_topology.py`**：执行带环检测的最长路径拓扑分层算法，将反馈/回环边自动分流至外侧通道（`outer_feedback_lane`），生成高可读的纯矢量导引线框图 `/app/work/layout_wireframe.svg`、逐边核对表 `/app/work/edge_checklist.json` 与分层次全边锁定提示词 `/app/work/diagram_prompt.txt`；
4. **`scripts/validate_output.py`**：校验证书产物图像格式与横竖版画幅方向（`width <= height` vs `width >= height`）、核对 `result.json` 中 `E01..En` 逐边覆盖率与 `output_contract` 完整性。

## 好效果
通过 `examples/self_test.py` 在临时沙盒中构造 6 节点横向转纵向（`horizontal -> vertical`）机制图案例完成完整实测（含 1 条反向箭头修正、1 条抑制 `-|` 连线与 1 条跨层虚线反馈闭环）：
1. `plan_topology.py` 成功识别回环边并分配 5 层纵向排布，生成有效 `layout_wireframe.svg` 及完整 6 边 `edge_checklist.json`；
2. `validate_output.py` 对符合竖版尺寸（`600x880`）且覆盖全部边核对记录的产出通过验证（`passed: true`, `error_count: 0`）；
3. 反例拦截测试验证：当输出图像误用横版宽高（`900x520`）或 `result.json` 漏报某条边时，校验器准确报错并返回非零退出码。
以上仅陈述本地合成测试与结构校验结果，隐藏测试集得分以平台实际评测为准。
