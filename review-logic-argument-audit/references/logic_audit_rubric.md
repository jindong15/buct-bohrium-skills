# Logic & Argumentation Audit Rubric (`challenge-16d4414d`)

## 5 Logic & Coherence Inspection Targets
1. **Claim-Data Alignment**: Conclusion strength matches statistical/experimental support (no turning weak/non-significant trends into definitive efficacy).
2. **Causal vs. Correlational Leap**: Cross-sectional/observational/retrospective/correlational designs MUST NOT use causal claims (`proves`, `causes`, `leads to`) without causal inference design.
3. **Cross-Section Consistency**:
   - Intro commitments/hypotheses <-> Methods & Results delivery
   - Abstract metrics/conclusions <-> Body Results & Tables
   - Directional signs (`increase`/`decrease`) consistent across text and tables
4. **Inference Chain & Alternative Explanations**: Hidden assumptions surfaced; plausible confounders/rival explanations addressed.
5. **Citation Grounding**: Claimed support aligns with what cited work plausibly establishes.

## Mandatory False-Positive Guardrails
Do NOT mark as author contradiction:
- Intentional negative/vehicle/sham control comparisons (`control group`, `baseline`, `ablation`, `对照组`).
- Explicit hypothetical assumptions (`assuming that...`, `under idealized conditions...`, `假设`).
- Attributed prior-author views (`Previous studies [5] suggested...`, `有学者认为`).

## Executable Revision Standard
Every suggestion MUST specify: **(1) target sentence ID**, **(2) exact wording downgrade OR exact evidence/control to add**, and **(3) why that closes the logical gap**.
