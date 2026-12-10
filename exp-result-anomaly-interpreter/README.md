# exp-result-anomaly-interpreter

Harbor Skill for **Interpreting Experimental Results and Investigating Anomalies** (`challenge-8354c69a`).

## Structure
- `SKILL.md` — 4-step evidence-bound experimental data profiling, trend/anomaly analysis, and 5-part report workflow.
- `SUBMISSION.md` — Competition submission statement (`好任务` / `好作品` / `好效果`).
- `GITHUB_URL.txt` — Public GitHub link.
- `scripts/profile_experiment_data.py` — Profiles multi-sheet `.xlsx` (`sharedStrings` + `inlineStr`), batch raw traces, `.m` MATLAB scripts, CSV/JSON tables, and PDFs.
- `scripts/detect_trends_and_anomalies.py` — Computes IQR/MAD-Z/saturation anomalies with exact provenance and validates 5-part `result.json` + `output_contract`.
- `references/anomaly-interpretation-rules.md` — Statistical outlier, causal ranking, and ambiguity-retention rules.
- `examples/self_test.py` — Heterogeneous multi-format verification suite.
