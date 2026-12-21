# data-cleaning-qc-pipeline

Auditable, deterministic scientific data cleaning and quality-control Skill (`challenge-a0e888fa`, v2). Pure Python 3.8+ stdlib — zero external dependencies.

## Key Capabilities
- Accurate encoding detection (`utf-8-sig`/`utf-8`/`utf-16`/`cp1252` vs `gb18030`), preamble/comment skipping, mojibake repair, and data-vs-reference table separation.
- Coordinate-accurate `.xlsx` reading + multi-table `.csv`/`.tsv`/`.xlsx` concatenation with `_source_file` provenance.
- Strict separation of true `0`, preserved `mean ± SD` aggregates, missing, `<LOD`/`ND`/`BDL`, sentinels (`-999`/`-9999`), non-numeric invalid, and QC bounds violations — zero silent imputation.
- Exact `Decimal` SI dimensional unit conversion (wide & long-format `per_metric_rules`), ISO-8601 date normalization, and advisory Tukey IQR / MAD outlier flags.
- Independent reconciliation & reversibility audit (`audit_cleaning_output.py`).

## Layout
- `SKILL.md` — Workflow, guardrails, and `workorder_rules.json` schema
- `SUBMISSION.md` — Competition submission statement (`好任务` / `好作品` / `好效果`)
- `GITHUB_URL.txt` — Public GitHub link
- `references/cleaning-workorder-rules.md` — Taxonomy & SI dimensional conversion guide
- `scripts/inspect_cleaning_case.py` — Input/encoding/table-role profiler & XLSX reader
- `scripts/run_cleaning_pipeline.py` — Workorder-driven cleaning & QC report engine
- `scripts/audit_cleaning_output.py` — Independent SHA-256, reversibility, mojibake & reconciliation auditor
- `examples/self_test.py` — Zero-dependency positive (wide CSV + long CSV + XLSX) & 4 negative guard tests
