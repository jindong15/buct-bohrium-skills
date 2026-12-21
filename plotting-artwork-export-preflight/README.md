# plotting-artwork-export-preflight

Harbor Skill for **Scientific Artwork Normative Export & Preflight Inspection** (`challenge-aa714625`, S06, v2).

## Structure
- `export_artwork.py` — Canonical root-level CLI entrypoint: `python -X utf8 export_artwork.py <requirements.json> <plot_script.py> <output_dir>`.
- `scripts/export_artwork.py` — Thin wrapper delegating to root `export_artwork.py`.
- `SKILL.md` — Operational contract and execution workflow.
- `SUBMISSION.md` — Competition submission statement (`好任务` / `好作品` / `好效果`).
- `GITHUB_URL.txt` — Public GitHub link.
- `examples/self_test.py` — Offline `tempfile` suite covering PIL TIFF checks and 11 full `matplotlib`/`pymupdf`/`pypdf` stress tests.
