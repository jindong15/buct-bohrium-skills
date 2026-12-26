---
name: data-multistep-analysis-agent
description: Composable, transparent 4-step scientific data analysis Co-Pilot (v4) for SQLite databases, CSV/TSV, and .xlsx datasets. Provides a read-only workspace profiler (inspect_workspace.py), an importable pure-stdlib/scientific helper toolkit (sci_toolkit.py — SQL audit log, cleaning ledger with zero silent imputation, exact t-CI, Welch ANOVA, multivariable OLS + HC3 + VIF + BP, 3-way sensitivity, Okabe-Ito PNG/SVG plots, strict finite JSON, dotted-name-safe BackfillRegistry), and a non-destructive verifier (verify_deliverables.py) so the agent authors bespoke, question-driven analyses instead of generic black-box outputs.
---

# Multistep Scientific Data Analysis Co-Pilot (`data-multistep-analysis-agent` v4)

**Design principle**: Never force a rigid black-box report. Use the lightweight profiler + composable `sci_toolkit.py` library to write a **bespoke, question-specific `/app/output/reproduce_analysis.py`** that directly answers EVERY scientific question in `task.md`, produces **2–3 complementary non-redundant publication figures**, and passes non-destructive SHA-256 + contract + zero-drift verification.

## Core Guardrails
1. **Read Real Inputs First (Read-Only)**: Never mutate `/input`; separate `data` tables from `reference`/`dictionary` tables; exclude ID columns; log every SQLite query via `SQLAuditConnection` to `/app/output/sql_audit_log.sql`.
2. **Zero Silent Imputation & Explicit Duplicates**: Map sentinel values (`-999`/`-9999`) to empty with `_qc_flags`; NEVER impute missing values silently. Always report exact duplicate counts and run **3-way sensitivity (`Full` / `Deduplicated` / `Outlier-Trimmed`)**.
3. **Assumption-Checked Exact Inference**: Always report statistic, `df`, `p`, effect size, and finite 95% CI (exact Student-`t`, Holm/BH-FDR, Welch ANOVA, OLS `std_beta` + `VIF` + `SE_HC3` + Breusch-Pagan + Cook's D). Never claim causation from observational snapshots.
4. **Honest Partial Degradation**: On empty/corrupt inputs, emit typed limits in `result.json` (`status: "partial"`) rather than crashing or fabricating data.

## 4-Step Bespoke Workflow

```bash
SKILL_DIR="/skills/weekly-skill"
mkdir -p /app/work /app/output

# Step 1 — Profile all inputs, SHA-256, tables, IDs, units, duplicates & task constraints
python3 "$SKILL_DIR/scripts/inspect_workspace.py" --input-dir /input --out-dir /app/work
```
Read `/input/task.md`, `/app/work/case_digest.md`, and `references/scientific-analysis-playbook.md`. Break down **every concrete scientific question** in the case.

**Step 2 — Author & run `/app/output/reproduce_analysis.py` (`import sci_toolkit`)**:
- Load data via `SQLAuditConnection` (if SQLite) or CSV/TSV/`.xlsx`.
- Clean via `CleaningLedger.process(...)`; save `cleaned_data.csv` (and `cleaning_rules.json` / `cleaning_log.json`).
- Compute tailored statistics for each question in `task.md` plus `three_way_sensitivity(...)`.
- Generate **2–3 complementary Okabe-Ito publication figures** (300 DPI PNG + editable SVG via `save_pub_figure`, or `write_fallback_svg_bars` if matplotlib is absent) — NEVER plot the same univariate scatter twice.
- Save structured finite JSON (`write_strict_json("/app/output/stats_summary.json", ...)`) and register headline numbers in `BackfillRegistry` (`/app/output/backfill_manifest.json`).

**Step 3 — Author bespoke `/app/output/analysis_report.md` & `/app/output/result.json`**:
- Directly answer every question in `task.md` with full parameter tables (OLS coefficients/SE/HC3/p_BH/CI/VIF, group means/post-hoc), assumption verdicts, 3-way sensitivity comparison, **statistical vs. practical significance**, chart selection rationale, limitations, and uncertainty.
- Ensure `result.json` uses strict finite JSON (`allow_nan=False`), matches `case_id`, and satisfies 100% of `output_contract`.

```bash
# Step 4 — Non-destructive verification (SHA-256, finite JSON, contract & <= 1e-4 backfill drift)
python3 "$SKILL_DIR/scripts/verify_deliverables.py" \
  --profile /app/work/case_profile.json \
  --output-dir /app/output \
  --report analysis_report.md \
  --out-audit /app/work/audit_report.json
```
Confirm `"passed": true` and `"error_count": 0`. Fix any reported drift or missing contract key without stripping custom analysis.

## Resources
- Toolkit API & plot/stats playbook: `references/scientific-analysis-playbook.md`
- Scripts: `scripts/inspect_workspace.py`, `scripts/sci_toolkit.py`, `scripts/verify_deliverables.py`
- Offline self-test: `examples/self_test.py`
