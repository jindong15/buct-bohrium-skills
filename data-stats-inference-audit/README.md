# Statistical Analysis & Inference Co-Pilot (`data-stats-inference-audit` v4)

Composable 4-step statistical inference Co-Pilot for **Bohrium Playground · 2026-12** (`challenge-c0e1e220`, *统计分析与结果解读*).

## Architecture (v4 — Replacing Rigid 75 KB Black-Box Script)
- **`scripts/inspect_stats_case.py`**: Read-only profiler separating data vs dictionary tables, verifying SQLite-vs-CSV snapshot parity, extracting header/dictionary units, excluding ID columns, detecting integer-coded class columns, and recording SHA-256 checksums.
- **`scripts/stats_toolkit.py`**: Pure-stdlib importable library (auto-accelerates with `scipy`): `SQLAuditConnection`, generalized exact `t_ppf`, Welch/Classical ANOVA (`eta^2`, `omega^2`), Kruskal-Wallis (`epsilon^2`), Holm/BH-FDR, sorted multi-feature screening, multivariable OLS (`std_beta`, `SE_HC3`, `p_BH`, `p_HC3`, `VIF`, Breusch-Pagan, Cook's D), paired `t`/Wilcoxon, `2×2` Fisher exact + OR CI, 3-way sensitivity, `BackfillRegistry`, and strict finite JSON writer.
- **`scripts/validate_stats_result.py`**: Non-destructive verifier enforcing raw SHA-256 integrity, strict finite JSON, `output_contract` compliance, and `<= 1e-4` backfill drift; prose checks emit non-blocking `warnings`.

Offline self-test: `PYTHONDONTWRITEBYTECODE=1 python3 examples/self_test.py`
