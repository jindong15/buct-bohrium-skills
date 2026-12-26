---
name: data-stats-inference-audit
description: Composable, assumption-checked statistical inference Co-Pilot (v4) for SQLite databases, CSV/TSV, and .xlsx datasets. Provides inspect_stats_case.py (SHA-256, data-vs-dictionary separation, snapshot parity, ID & Wine integer class detection, unit extraction), stats_toolkit.py (SQLAuditConnection, generalized exact t-CI, Welch/Classical ANOVA, Kruskal-Wallis, sorted multi-feature screening, OLS + HC3 + BP + Cook's D + VIF + p_BH, paired/Fisher 2x2, 3-way sensitivity, BackfillRegistry, strict finite JSON), and non-destructive validate_stats_result.py.
---

# Statistical Analysis & Inference Co-Pilot (`data-stats-inference-audit` — v4)

**Design principle**: Never force a rigid black-box report. Inspect the real data schema first, then author a **bespoke `/app/output/reproduce_analysis.py`** importing `stats_toolkit.py` so every hypothesis, assumption check, sensitivity track, and interpretation directly answers `task.md`.

## Core Guardrails
1. **Read Real Inputs & Log SQL**: Never mutate `/input`; separate `data` vs `reference/dictionary` tables; exclude ID columns; verify SQLite-vs-CSV `snapshot_parity`; log every SQL query via `SQLAuditConnection` to `/app/output/sql_audit_log.sql`.
2. **Never Silently Drop Duplicates or Outliers**: Disclose exact counts and run **3-way sensitivity (`Full` / `Deduplicated` / `Outlier-Trimmed`)**.
3. **Never Report Bare p-Values**: Pair every test with statistic, `df`, exact `p`, Holm/BH-FDR adjusted `p` (when multiple comparisons), effect size, and finite CI (using generalized exact `t_ppf(prob, df)` honoring `alpha`).
4. **Honest Scientific Interpretation**: Distinguish statistical vs. practical significance; never interpret a 95% CI as an individual prediction interval; never claim causation from observational snapshots; write strict finite JSON (`allow_nan=False`).

## 4-Step Bespoke Workflow

```bash
SKILL_DIR="/skills/weekly-skill"
mkdir -p /app/work/stats /app/output

# Step 1 — Inspect tables, units, IDs, integer classes, duplicates & snapshot parity
python3 "$SKILL_DIR/scripts/inspect_stats_case.py" --input-dir /input --out-dir /app/work/stats
```
Read `/input/task.md`, `/app/work/stats/stats_digest.md`, and `references/statistical-decision-rules.md`.

**Step 2 — Author & run `/app/output/reproduce_analysis.py` (`import stats_toolkit`)**:
- Load data via `SQLAuditConnection` (if SQLite) or CSV/TSV/`.xlsx`.
- Run tailored inference (`anova_suite`, `screen_features`, `ols_regression`, `paired_test`, `fisher_2x2`) plus `three_way_sensitivity(...)`.
- Save `/app/output/statistical_results.json` via `write_strict_json()` and register headline metrics in `BackfillRegistry` (`/app/output/backfill_manifest.json`).

**Step 3 — Author bespoke `/app/output/statistical_report.md` & `/app/output/result.json`**:
- Directly answer every question in `task.md` with complete parameter tables (including `SE_HC3`/`p_HC3`/`VIF`/residual diagnostics for OLS, or post-hoc Holm/BH-FDR for ANOVA), 3-way sensitivity comparison, practical significance, chart recommendations, and honest limits.

```bash
# Step 4 — Non-destructive SHA-256, strict JSON, contract & <= 1e-4 drift validation
python3 "$SKILL_DIR/scripts/validate_stats_result.py" \
  --profile /app/work/stats/stats_profile.json \
  --output-dir /app/output \
  --report statistical_report.md \
  --out-audit /app/work/stats/audit_report.json
```
Confirm `"passed": true` and `"error_count": 0` (prose checks remain non-blocking `warnings` so custom reports are never falsely blocked).

## Resources
- Decision routing & rules: `references/statistical-decision-rules.md`
- Scripts: `scripts/inspect_stats_case.py`, `scripts/stats_toolkit.py`, `scripts/validate_stats_result.py`
- Offline self-test: `examples/self_test.py`
