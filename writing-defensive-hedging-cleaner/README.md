# Defensive Hedging Cleaner (`challenge-44dab433` v4)

Surgical, boundary-preserving defensive-hedging cleanup skill for **Bohrium Playground · `challenge-44dab433` (科研写作｜去除稿件中的冗余防御性表达)**.

## Key v4 Improvements
- **Robust input classification & contract ingestion**: Reads `task.md` and `output-contract.md` explicitly, fixes file routing when filenames contain both `manuscript`/`draft` and `material`, and falls back safely if `draft_text` would otherwise be empty.
- **Expanded redundant-hedging recall**: Catches preemptive self-sabotage and stacked hedges (`might merely reflect chance`, `far from conclusive`, `仅仅是偶然`, `可能是假阳性`, unmeasured lifestyle/socioeconomic confounder lists).
- **Direct `--revised` / `--result` verify & smart numeric guard**: Verifies `/app/output/revised_discussion.md` or `result.json` directly without duplicating `revision_bundle.json`, and allows strawman `100%` removal while hard-blocking dropped study measurements & `p`-values.
- **Zero-dependency self-test**: `python3 examples/self_test.py`

## License
MIT License.
