# Fidelity Rewrite & Structural Improvement Rules (`ai-e194e609`)

## 1. Zero-Tolerance Research-State & Boundary Invariance (`R1 = 0` Guard)
| Source State / Boundary in Manuscript | Prohibited Rewrite Distortion | Correct Preservation |
|---|---|---|
| Conceptual scheme / planned test (*"拟验证"*, *"concept design"*) | Writing *"was tested"*, *"verified"*, *"completed"* | Keep prospective framing (*"proposed to verify"*, *"拟验证"*) |
| Unstarted / pending freeze (*"未开展"*, *"待冻结"*) | Implying acceptance threshold already met | Explicitly state pending freeze / unstarted status (or keep verbatim if already clear) |
| Constructed example / illustrative case | Treating synthetic example as empirical cohort data | Label clearly as an illustrative / constructed example |
| Participant self-report vs observed interaction | Merging self-reported perceptions into objective transcript counts | Preserve attribution distinction (*"participants reported..."* vs *"transcripts showed..."*) |
| Correlational / descriptive link (*"associated with"*, *"相关"*) | Escalating to causal (*"caused"*, *"proved"*, *"导致"*) | Keep descriptive/correlational verb strength |
| Exception / null-model / comparator direction | Dropping *"except seed mass"*, flipping *"higher/lower"* | Retain every number, unit, exception, comparator, and citation anchor |

## 2. Structural Improvement & Diagnosis (S1 / R3 Excellence)
For every numbered target (`E01`–`E09`), diagnose the specific AI-style defect (`problem_diagnosed`) and preserve the paragraph's academic role (`paragraph_function`) through genuine syntactic restructuring rather than synonym substitution:
1. **Cut Empty Throat-Clearing & Contrast Wrappers**: Delete *"值得注意的是，随着……的不断发展，本文认为……"* / *"然而值得一提的是……"* / *"It is worth noting that, in recent years..."* and open directly with the subject + proposition.
2. **Distinguish Redundant Repetition from Necessary Recurrence**: Collapse duplicated conclusions into `Proposition + Condition/Exception + Citation`, while keeping cross-paragraph anchor terms or explicitly scoped exceptions intact.
   - *Before (AI bloat)*: *"该模型在总体上展现出一定的预测潜力，然而值得注意的是，除了种子质量这一特定性状之外，其余性状的变化方向与零模型预期相比呈现出某种程度的一致性 [2]。"*
   - *After (concise & faithful)*: *"除种子质量外，其余性状的变化方向均与零模型预期一致 [2]。"*
3. **De-nominalize Passive Wrappers**: Replace *"进行了……的分析与探讨"* / *"conducted an investigation into the phenomenon of..."* with direct verbs (*"分析了……"*, *"examined..."*).
4. **Clean Drop-In Copy**: Unless the original format requires an inline tag, deliver `replacement_text` as clean prose ready to paste directly into the manuscript in the exact source language (`zh` or `en`).
5. **Honest No-Op When Clear**: If a target (e.g., C01 `E01`) already states the route and unstarted status crisply without bloat, set `kept_unchanged_with_reason: true`, copy `original_text` to `replacement_text`, and explain why keeping it verbatim preserves clarity.

## 3. Required Per-Target `fidelity_checklist` Schema
Every target object in `result.passages[]` MUST include `problem_diagnosed`, `paragraph_function`, and `fidelity_checklist`:
```json
"fidelity_checklist": {
  "research_status_preserved": "e.g., Kept '拟开展/待冻结' prospective status without claiming completion",
  "numbers_and_exceptions_preserved": "e.g., Retained 15%, seed-mass exception, and null-model comparison",
  "citations_and_comparators_preserved": "e.g., Retained [1], [2] at exact claim sites; kept '高于' direction",
  "claim_strength_and_scope_preserved": "e.g., Kept correlational framing and participant self-report attribution"
}
```
