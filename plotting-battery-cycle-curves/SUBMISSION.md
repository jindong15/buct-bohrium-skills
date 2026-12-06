# Submission Overview (`plotting-battery-cycle-curves`)

## 好任务
本 Skill 面向 **“科研绘图·电池充放电与循环性能作图”** 任务：解决不同电池测试仪导出的 CSV 列名/单位不统一、充放电工步易混淆、比容量与活性物质量换算易出错、容量保持率基准与库仑效率口径未按配置执行、以及缺失数据被错误插值伪造的问题。
- **典型输入**：电池测试记录 CSV 文件与 JSON 作图配置（含活性物质量与单位、目标循环、保持率基准、容量类型、库仑效率定义与目标图宽）。
- **期望产出**：双面板可编辑矢量图 `figure.svg`（左：目标循环充放电电压-比容量曲线；右：循环比容量与库仑效率曲线及保持率标注）与统一 `result.json`。
- **不处理范围**：不凭空补造缺失循环数据，不擅自更改配置指定的计算口径，不承诺支持所有电池测试仪的未公开私有二进制格式。

## 好作品
- **入口 `SKILL.md`**：约定 `plot_cycles.py <数据.csv> <要求.json> <输出目录>` 标准调用、工步识别、活性物质量换算、配置口径锁定及缺失数据诚实记录规则。
- **核心脚本 `scripts/plot_cycles.py`**：
  - 纯 Python 标准库兼容常见 CSV 列名变体（`cycle`/`step_type`/`voltage`/`capacity`/`current`），自动识别 `mg`/`g` 活性物质量与 `mAh`/`uAh`/`mAh/g` 单位并换算为 `mAh/g`。
  - 严格按配置计算指定基准循环的容量保持率与指定方向的库仑效率（`discharge/charge` 或 `charge/discharge`），缺失循环在 `uncertainties` 中如实列出而不伪造，最终输出纯矢量可编辑 `figure.svg` 与 `result.json`。

## 好效果
- 已在离线 Python 环境下通过 `examples/self_test.py` 端到端测试：
  - 在临时目录下构造含活性物质量 `2.0 mg`、第 1/2/5/10 圈充放电曲线（含第 3 圈缺失）的测试 CSV 与配置，运行 `plot_cycles.py` 验证比容量精确换算（`0.30 mAh / 0.002 g = 150.0 mAh/g`）、保持率（`90.0%`）与库仑效率计算准确，`figure.svg` 含真实 `<polyline>` 与 `<text>`，且缺失第 3 圈被如实记入 `uncertainties`。
- **已知限制**：仅支持文本 CSV 格式测试记录；极端非标私有二进制仪器文件需先导出为 CSV。
