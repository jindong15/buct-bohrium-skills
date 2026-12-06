---
name: plotting-bio-sample-errorbar
description: Biological experiment sample-counting, technical-replicate aggregation, paired-design completeness, linear/log10 geometric mean & error-bar plotting, and consistent English caption generation. Runs make_plot.py <raw.csv> <design.json> <output_dir> to emit vector figure.svg, 600 dpi figure.png, caption.txt, and result.json.
---

# Biological Sample Counter, Error-Bar Plotter & Captioner (`challenge-c4f793cd`)

Aggregates technical replicates to independent biological individuals, handles paired-design exclusions, computes exact linear or `log10` geometric summary statistics and error bars, and generates `figure.svg`, 600 dpi `figure.png`, `caption.txt`, and `result.json` with 100% consistency.

---

## Core Statistical & Plotting Rules (Non-Negotiable)

1. **Aggregate Technical Replicates First**: Average technical replicates per independent biological individual (`sample_id` / `subject_id`) before computing group `n`, center values, and error bars.
2. **Paired Design Completeness**: When `design.json` specifies a paired design, drop any individual missing one or more conditions and connect paired individual points with lines.
3. **Linear vs. `log10` Scale**:
   - `linear`: arithmetic mean of replicates -> arithmetic mean and SD / SEM / 95% CI across individuals.
   - `log` / `log10`: convert raw values via `log10` first, aggregate replicates and compute mean ± error in `log10` space, then transform back (`10^x`) to display geometric mean and asymmetric error bars in original units.
4. **Consistency & Scope**: Plot every valid individual point without clipping; match `caption.txt` (English) 1-to-1 with exact `n`, center metric, error-bar definition, and scale. Do NOT add unrequested significance tests (p-values).

---

## Bundled Files (`SKILL_DIR` = `/skills/weekly-skill`)

| File | Purpose |
|---|---|
| `scripts/make_plot.py` | CLI `make_plot.py <raw.csv> <design.json> <输出目录>` performing replicate aggregation, paired filtering, linear/log10 stats, SVG + 600 dpi PNG plotting, and English `caption.txt` + `result.json`. |
| `examples/self_test.py` | Zero-external-data self-test verifying technical-replicate collapse (`n=3` vs 9 rows), incomplete-pair exclusion, log10 geometric mean, 600 dpi PNG, SVG, and `caption.txt` consistency. |

---

## 2-Step Execution Workflow

### Step 1 — Run `make_plot.py` on Case Inputs (1 call)
```bash
SKILL_DIR="/skills/weekly-skill"
python3 "$SKILL_DIR/scripts/make_plot.py" \
  /input/<raw.csv> \
  /input/<design.json> \
  /app/output
```
### Step 2 — Verify Outputs
Confirm `/app/output/figure.svg`, `figure.png` (600 dpi), `caption.txt` (English), and `result.json` exist and report matching `n`, center, and error-bar definitions.
