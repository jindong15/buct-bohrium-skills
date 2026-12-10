---
name: exp-result-anomaly-interpreter
description: Evidence-bound experimental result interpretation and anomaly investigation workflow for Harbor challenge-8354c69a. Profiles heterogeneous multi-sheet .xlsx workbooks (sharedStrings + inlineStr), large folders of raw trace CSV/TXT files, MATLAB .m scripts, computational split/estimator tables, and full PDFs; computes reproducible trends and row-bound anomalies (IQR, MAD-Z, saturation, missingness); delivers all 5 required sections (trends, anomalies, ranked causes with supporting/excluding evidence, verification steps, follow-up experiments); and enforces strict zero-fabrication and ambiguity retention.
---

# Experimental Result Interpretation & Anomaly Investigation (`challenge-8354c69a`)

Delivers reproducible, row-grounded interpretation of heterogeneous experimental datasets (multi-sheet workbooks, batch raw traces, MATLAB analysis scripts, computational split/estimator evaluations, and PDFs) covering **trends**, **anomalies**, **ranked causes**, **verification steps**, and **follow-up experiments**.

---

## Core Operating Rules (Non-Negotiable)

1. **Inspect ALL Actual Files, Sheets & Scripts First**:
   - Never guess from filenames or domain labels. Parse EVERY sheet of `.xlsx` workbooks (`sharedStrings` + `inlineStr`), summarize all trace files in multi-file directories quantitatively, inspect `.m` MATLAB scripts for thresholds/formulas, and read `.pdf` methods/units directly.
2. **Row-Bound Statistics & Explicit Thresholds**:
   - Every reported trend (slope, inflection, plateau, replicate mean/SD, control delta, split/estimator variance) and every flagged anomaly MUST cite exact `(file, sheet, row_or_sample_id, metric, value, rule_threshold)`.
3. **All 5 Mandatory Deliverable Sections**:
   - Output all five linked sections in `/app/output/result.json` and `/app/output/interpretation_report.md`:
     1. `result_trends`
     2. `anomalies`
     3. `ranked_possible_causes` (ranked by evidence strength, naming BOTH **supporting evidence** and **excluding/conflicting evidence**, plus explicit correlation-vs-causation caveat)
     4. `verification_steps` (actionable checks pointing to exact files, sheets, logs, and controls)
     5. `follow_up_experiments`
4. **Zero-Fabrication & Ambiguity Retention**:
   - NEVER invent unmeasured wet-lab runs, replicate counts, missing instrument logs, or definitive physical causes. Explicitly preserve unresolved unit, method, or threshold ambiguities in `uncertainty`.

---

## Bundled Files (`SKILL_DIR` = `/skills/weekly-skill`)

| File | Purpose |
|---|---|
| `scripts/profile_experiment_data.py` | Pure stdlib (+ optional `openpyxl`, `scipy`, `fitz`) profiler handling multi-sheet `.xlsx` (including `inlineStr`), 100+ raw trace `.csv`/`.txt` folders (per-trace min/max/peak/AUC/saturation/NaN summary), `.m` MATLAB scripts, `.json`, and `.pdf` into `/app/work/exp/data_inventory.json` and `data_digest.md`. |
| `scripts/detect_trends_and_anomalies.py` | Deterministic analyzer computing group stats (`n`, `mean`, `sd`, `median`, `IQR`, `MAD`), trend slopes, and multi-rule anomaly flags (`iqr_1.5`, `iqr_3.0`, `mad_z >= 3.5`, `saturation`, `missing`), PLUS `--validate-result` checking all 5 mandatory sections, provenance citations, excluding evidence, and `output_contract`. |
| `references/anomaly-interpretation-rules.md` | IQR vs MAD-Z threshold selection, raw-trace saturation checks, causal ranking rubric, and ambiguity-retention templates. |
| `examples/self_test.py` | Self-contained suite testing multi-sheet `.xlsx` (`inlineStr` + outlier), raw trace folder (with 1 anomalous trace), and computational split/estimator + `.m` script, plus contract/provenance rejection checks. |

---

## 4-Step Execution Workflow

### Step 1 — Profile All Sheets, Traces, Scripts & PDFs (1 call)
```bash
SKILL_DIR="/skills/weekly-skill"
mkdir -p /app/work/exp /app/output
python3 "$SKILL_DIR/scripts/profile_experiment_data.py" \
  --input-dir /input \
  --out-dir /app/work/exp
```
Read `/app/work/exp/data_digest.md` (`<= 4 KB`) and inspect any logged unit/method/threshold ambiguities.

### Step 2 — Run Quantitative Trend & Anomaly Detection (1 call)
```bash
python3 "$SKILL_DIR/scripts/detect_trends_and_anomalies.py" \
  --inventory /app/work/exp/data_inventory.json \
  --out /app/work/exp/quantitative_findings.json
```
Inspect `/app/work/exp/quantitative_findings.json` and `references/anomaly-interpretation-rules.md`.

### Step 3 — Author 5-Part Evidence-Bound Report & `/app/output/result.json`
Write `/app/output/result.json` containing `case_id`, all `output_contract` fields, `result_trends`, `anomalies`, `ranked_possible_causes` (with `supporting_evidence`, `excluding_evidence`, `causation_caveat`), `verification_steps`, `follow_up_experiments`, `sources`, `status`, and `uncertainty`, plus `/app/output/interpretation_report.md`.

### Step 4 — Deterministic Provenance & Contract Validation (1 call)
```bash
python3 "$SKILL_DIR/scripts/detect_trends_and_anomalies.py" \
  --inventory /app/work/exp/data_inventory.json \
  --result /app/output/result.json \
  --validate-result \
  --out /app/work/exp/validation_report.json
```
Resolve every `error` until `"passed": true` and `"error_count": 0`.
