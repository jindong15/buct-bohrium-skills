# Submission Overview (`writing-04-reference-manager` v3)

## 好任务
本 Skill 面向 **“参考文献与引用管理”** 任务：解决科研写作中“多格式混合文献库（BibTeX/RIS/EndNote/CNKI/纯文本）去重混乱、正文/图表标题/附录与文末列表编号脱节、以及将文献整段堆砌在段尾而非句级挂接”的高频痛点。
- **核心痛点**：盲目合并同作者同年不同论文会导致引用错指；缺失 DOI/卷期页码若被模型自动补全会产生虚假文献信息；手动重排上标/顺序编号极易漏改跨段引用并出现孤儿编号。
- **不处理范围**：不联网编造未给出的 DOI 或卷期页码；缺失元数据一律保留在 `missing_metadata` 与 `uncertainty` 中供作者确认。

## 好作品
- **入口 `SKILL.md`（v3）**：三步闭环（`parse-dedup` 自动探测目标体例 + 多格式合并去重 + 输出紧凑 `library_digest.md` → 句级精准挂接 `[@key]` → `sync-and-verify` 双向重排与契约门禁）。
- **零外部依赖引擎 `scripts/ref_manager.py`（v3）**：
  - 支持 `.bib`/`.ris`/`.enw`/CNKI(RefWorks)/CSL-JSON/纯文本六格式解析，并新增 **`--style auto`** 自动从 `task.md`/`case.json` 识别 `GB/T 7714-2015`、`APA 7th`、`IEEE`、`Nature`、**`Vancouver`** 与 `BibTeX` 及上标要求。
  - 可解释去重（DOI 精确匹配 + `SequenceMatcher >= 0.90` + 作者校验，优先保留正式发表版并回填缺失字段），同作者同年不同标题强制写入 `non_merge_pairs[]` 防误并。
  - 正文/图表/附录 ↔ 文献列表双向重排（兼容 `[@key]`、`\cite{}`、`[N]`/`[N-M]`/`^[N]` 与 `(Author, Year)` 混用），新增**段尾集中堆砌引用告警**与基于 `unified_diff` 的可核验 `change_records`。

## 好效果
- **离线自测验证**：纯标准库 Python 下通过 `examples/self_test.py` 全链路测试，验证 5 种输入源去重与防误并、GB/T 7714 中英文混排（`等` / `et al.`）、APA 7th 同年 `a/b` 消歧、`--style auto` 体例探测、`vancouver` 输出、段尾引用堆砌告警与 `change_records` 生成，以及孤儿/越界编号拦截。
- **真实赛题迭代记录**：已在 Bohrium Playground `product-arena-03-429cc14d` 实际参赛运行（`#129970` `64.0` 分），本次 v3 新增 `--style auto`、`vancouver` 样式、段尾堆砌引用告警与 Diff 溯源及 `SUBMISSION.md`。
