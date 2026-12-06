# Submission Overview (`plotting-bio-sample-errorbar`)

## 好任务
本 Skill 面向 **“科研绘图·生物实验样本计数与误差线”** 任务：解决生物实验作图中常见的“把技术重复误算为独立样本 `n`、配对设计缺失未整体剔除、对数数据直接算算术均值、以及散点/误差线与英文图注不一致”等问题。
- **典型输入**：原始实验表 `raw.csv` 与实验设计配置 `design.json`（含组别、独立个体标识、技术重复列、配对标识、误差线类型与线性/对数口径）。
- **期望产出**：矢量统计图 `figure.svg`、600 dpi 位图 `figure.png`、英文图注 `caption.txt` 与统一 `result.json`。
- **不处理范围**：不擅自更改 `design.json` 口径，不额外增加显著性检验（如 p 值计算）或推导未依据的新科学结论。

## 好作品
- **入口 `SKILL.md`**：锁定“技术重复先聚合至独立个体→配对缺项整例剔除→线性算术/对数 `log10` 几何均值与误差线计算→图注与图元严格一致”的执行规则与 `make_plot.py <raw.csv> <design.json> <输出目录>` 调用约定。
- **核心脚本 `scripts/make_plot.py`**：
  - 自动兼容常见 CSV 列名变体与 `design.json` 配置字段，先按 `(group, subject_id)` 聚合技术重复，配对模式下自动剔除缺项个体并保留完整配对连线。
  - 线性口径输出算术均值，对数口径先取 `log10` 聚合计算再还原 `10^x` 输出几何均值与非对称误差线；同步生成纯矢量 `figure.svg`、600 dpi `figure.png` 与精确描述有效样本数 `n` 及统计口径的英文 `caption.txt`。

## 好效果
- 已在离线 Python 环境下通过 `examples/self_test.py` 端到端测试：
  - 验证配对 + 技术重复 + `log10` 几何均值场景：9 条原始记录（含 3 个完整配对个体各 2 次技术重复 + 1 个缺项个体）正确聚合并剔除缺项后得到 `n = 3`，`figure.png` 实测为 `600 dpi`，`figure.svg` 含真实散点/误差线/配对连线，`caption.txt` 准确写出 `n = 3`、`geometric mean` 与 `log10`。
- **已知限制**：极端非标准列名需在 `design.json` 中显式指定列名映射；不处理超过双因素嵌套的复杂混合效应模型。
