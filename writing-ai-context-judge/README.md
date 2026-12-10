# Contextual AI-Feature Editing Judge (`ai-53cb5f80` v4)

Context-aware binary judgment skill (`应修改` vs `应保留`) for **Bohrium Playground · `ai-53cb5f80` (科研写作｜语境判别：AI 特征是否构成编辑问题)**.

## Key v4 Improvements
- **Multi-bucket distant anchor sampling**: Categorizes distant anchors across `methods`, `results`, `discussion`, `limitations`, `ethics`, and `theory_proposition` (up to 3 per bucket) so late-document `Limitations` and `Ethics` sections are never crowded out by long `Methods` sections.
- **4-Question Context Decision Tree (`R1 = 50 pts` focus)**: Sharpens separation of protected academic functions (`Semantic Load Test`) from empty wrappers and observational-to-management overreach.
- **`common/` contract awareness & table-safe matching**: Reads `task-instruction.txt` / `output-requirements.md` and normalizes whitespace when matching candidate spans while prioritizing body highlights over summary tables.
- **Zero-dependency self-test**: `python3 examples/self_test.py`

## License
MIT License.
