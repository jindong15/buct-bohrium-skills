---
name: review-logic-argument-audit
description: Full-document sentence-anchored logic and argumentation audit for scientific manuscripts (claim-evidence alignment, overclaim beyond data/design, correlational-vs-causal leaps, cross-section coherence from Intro promises to Results/Conclusions, and citation support checks). Protects intentional controls, explicit hypotheticals, and third-party attributions from false positives, rejects silent truncation, enforces calibrated severities and executable fixes.
---

# Logic & Argumentation Audit (`challenge-16d4414d`)

Audits claim-to-evidence integrity and cross-section coherence across the **entire** manuscript with **sentence-level anchors (`P03-S02`)** and **concrete, immediately executable revision steps**.

---

## Non-Negotiable Rules

1. **Full Coverage — Never Truncate Silently**: Verify every section (`Abstract` -> `Introduction` -> `Methods` -> `Results` -> `Discussion` -> `Conclusion` -> `Tables/Figures`) is indexed. If any file/page is unreadable, log it in `uncertainty` and set `status: "partial"`; never falsely claim full-text review.
2. **Sentence-Level Precision**: Every finding MUST pinpoint `sent_id` + `section` + exact `verbatim_quote` (never chapter-name only!).
3. **Zero False Positives on Protected Rhetorical Contexts**: Before flagging contradiction, verify the sentence is NOT:
   - An **intentional control group / ablation baseline**;
   - An **explicit hypothetical assumption / counterfactual scenario**;
   - An **attributed third-party view** (`Smith et al. argued...`).
4. **Calibrated Severity & Executable Fixes**: Use 4 categories (`factual_error`, `insufficient_evidence`, `normative_issue`, `advisory_suggestion`) and 4 severities (`critical`, `major`, `minor`, `advisory`). NEVER use generic filler like *"strengthen logic"* or *"add evidence"*—specify WHICH claim sentence, WHAT hedge/downgrade or evidence is needed, and WHERE.

---

## Bundled Files (`SKILL_DIR` = `/skills/weekly-skill`)

| File | Purpose | Dependencies |
|---|---|---|
| `scripts/build_claim_evidence_map.py` | Indexes full manuscript (JSON/DOCX/MD/TXT/PDF) with sentence IDs (`Pxx-Syy`), maps Intro promises, causal/correlation claims, directional signs, citation hooks, and rhetorical protection flags, emitting compact `logic_digest.md` (`<= 3 KB`). | Python 3.8+ stdlib (+ optional `pymupdf`) |
| `scripts/verify_logic_audit.py` | Verifies full-section coverage, sentence-level anchors, verbatim quote grounding, executable revision specificity, severity calibration, and Harbor `output_contract`. | Python 3.8+ stdlib |
| `references/logic_audit_rubric.md` | Cross-section alignment matrix, false-positive guardrails, and severity tiers. | Reference |
| `examples/self_test.py` | Zero-dependency test suite verifying sentence indexing, causal-overclaim detection, third-party protection flag, and vague-suggestion rejection. | Python 3.8+ stdlib |

---

## 3-Step Execution Workflow

### Step 1 — Build Claim-Evidence Map & Digest (1 call)
```bash
SKILL_DIR="/skills/weekly-skill"
mkdir -p /app/work/logic /app/output
python3 "$SKILL_DIR/scripts/build_claim_evidence_map.py" \
  --input-dir /input \
  --out-dir /app/work/logic
```
Read `/app/work/logic/logic_digest.md` first (`<= 3 KB`), then inspect `claim_evidence_map.json` across ALL sections.

### Step 2 — Audit Cross-Section Logic & Write `/app/output/result.json`
Cross-check ALL 6 review facets (`fact_verification`, `citation_support`, `method_design`, `statistical_reporting`, `argument_chain`, `academic_norms`): (a) Intro promises vs. Methods/Results deliverables; (b) Correlational/observational design vs. causal wording; (c) Abstract metrics & Table/Figure captions vs. Body Results; (d) Citation claims vs. cited context; (e) Implicit assumptions/alternative explanations. Explain severity calibration (`impact_on_main_claim`, `fixability`) per finding. Save `/app/output/result.json` (`case_id`, all `output_contract` fields, `findings[]`, `cross_section_checks[]`, `status`, `sources`, `uncertainty`, `change_records`) and `/app/output/logic_audit_report.md`.

### Step 3 — Deterministic Audit Gate (1 call)
```bash
python3 "$SKILL_DIR/scripts/verify_logic_audit.py" \
  --map /app/work/logic/claim_evidence_map.json \
  --result /app/output/result.json \
  --case /input/case.json \
  --out /app/work/logic/validation_report.json
```
Fix all reported errors until `passed: true` and `error_count: 0`.
