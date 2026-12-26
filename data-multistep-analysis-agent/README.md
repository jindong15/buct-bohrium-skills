# Multistep Scientific Data Analysis Co-Pilot (`data-multistep-analysis-agent` v4)

Composable, transparent 4-step Co-Pilot Skill for **Bohrium Playground · 2026-12** (`agent-6aefb2fd`, *A Skill for Multistep Scientific Data Analysis*).

## Architecture (v4 — Replacing Rigid Black-Box Automation)
- **`scripts/inspect_workspace.py`**: Read-only profiler for `/input/case.json`, `task.md`, CSV/TSV, pure-stdlib `.xlsx`, and SQLite DBs (SHA-256 checksums, data-vs-dictionary separation, ID & integer class detection, unit extraction, duplicate/sentinel summary).
- **`scripts/sci_toolkit.py`**: Importable helper library (pure-stdlib compatible, auto-accelerates with `scipy`/`matplotlib`): `SQLAuditConnection`, `CleaningLedger` (zero silent imputation), exact Student-`t` CI, Welch ANOVA / Kruskal-Wallis / Holm & BH-FDR, multivariable OLS (`std_beta`, `SE_HC3`, `VIF`, Breusch-Pagan, Cook's D), 3-way sensitivity, Okabe-Ito dual PNG+SVG export (with stdlib SVG fallback), strict finite JSON writer, and dotted-name-safe `BackfillRegistry`.
- **`scripts/verify_deliverables.py`**: Non-destructive verifier checking raw SHA-256 immutability, strict finite `result.json`, `output_contract` compliance, recommended artifacts, and `<= 1e-4` zero-drift backfill reconciliation without overwriting custom agent content.

Offline self-test: `PYTHONDONTWRITEBYTECODE=1 python3 examples/self_test.py`
