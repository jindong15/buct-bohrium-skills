# Submission Overview (`writing-08-intro-related-work` v2)

## 好任务
本 Skill 面向 **“引言与相关工作写作”** 任务：针对引言空洞套话（“近年来引起广泛关注”）、Related Work 沦为按年份堆叠的流水账、研究空白与所引文献局限性脱节、贡献列表夸大未在后文验证，甚至出现幻觉引文等高频质量问题。
- **核心痛点**：通用模型在没有约束时容易顺手编造参考文献 Key，或者把引言贡献写成“大幅提升一切指标”的空泛断言，且跨路线技术对比缺失共同维度。
- **不处理范围**：不凭空检索或捏造输入材料之外的文献与实验结论；超出输入事实的解释性推断显式标注待作者确认。

## 好作品
- **入口 `SKILL.md`（v2）**：三步闭环（`index` 索引多格式文献库与图表数值并输出 `<= 3 KB` `evidence_digest.md` → 按路线分组建模并单次输出 `/app/output/intro_and_related_work.md` 与 `result.json` → `verify` 引文真实性、主题分组、空白推演与贡献 1-to-1 证据映射校验）。
- **零外部依赖审计器 `scripts/intro_evidence_auditor.py`（v2）**：
  - `index`：支持 `.bib`、`.json`、`.ris` 与 `.md`/`.txt` 引文与编号参考文献提取，同步索引材料中的 `Fig./Table/Eq.` 与定量指标，生成 `evidence_bank.json` 与 `evidence_digest.md`。
  - `verify`：支持 `--manuscript` 直接核验外部稿件（免除双份正文冗余），拦截幻觉引文 Key、校验 `>= 2` 主题路线分组与基于引文局限性的研究空白推导、检验贡献与实验/图表证据 1-to-1 映射，并新增“连续年份流水账写法”与空洞套话开篇告警。

## 好效果
- **离线自测验证**：纯标准库 Python 下通过 `examples/self_test.py` 端到端测试，验证 `.bib`/`.ris`/`.md` 文献索引、`<= 3 KB` `evidence_digest.md`、`--manuscript` 直接校验模式、年份流水账告警，以及幻觉引文 `[@ghost2026]` 拦截。
- **真实赛题迭代记录**：已在 Bohrium Playground `product-arena-04-4b82ad21` 参赛出分（v1 `#129971` `67.0` 分），本次 v2 新增 `.ris`/`.md` 解析、紧凑摘要、流水账检测、`--manuscript` 模式与 `SUBMISSION.md`。
