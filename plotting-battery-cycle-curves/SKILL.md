---
name: plotting-battery-cycle-curves
description: Electrochemistry battery charge/discharge voltage-profile and cycle-performance vector SVG plotter. Identifies charge/discharge steps across CSV column variants, converts capacity units using active mass (mg/g), computes capacity retention and Coulombic efficiency strictly per JSON config, handles missing data honestly without fabrication, and outputs figure.svg and result.json.
---

# Battery Charge/Discharge & Cycle Performance Plotter (`challenge-c855eb23`)

Parses battery test CSV logs and JSON plotting specifications, identifies charge/discharge phases, converts capacity to `mAh/g` using active mass, computes retention and Coulombic efficiency strictly per config, and outputs a dual-panel pure-vector `figure.svg` and `result.json`.

---

## Core Rules (Non-Negotiable)

1. **Step & Phase Identification**: Identify charge vs. discharge steps from explicit step/mode columns (`charge`/`discharge`) or current sign; never mix rest/OCV steps into charge/discharge curves.
2. **Exact Unit & Active-Mass Conversion**: Convert raw capacity (`mAh`/`Ah`/`uAh`) to `mAh/g` using `active_mass` (`mg` or `g`); if input is already specific capacity (`mAh/g`), do not divide twice.
3. **Config-Bound Metrics**: Strictly follow `target_cycles`, `retention_base_cycle`, `capacity_type` (`discharge`/`charge`), `ce_definition` (`discharge/charge` vs `charge/discharge`), and target figure width.
4. **Honest Missing-Data Handling**: Skip missing/NaN cycles cleanly—NEVER fabricate missing cycles or measurements; record any missing target cycles in `result.json` `uncertainties`.

---

## Bundled Files (`SKILL_DIR` = `/skills/weekly-skill`)

| File | Purpose |
|---|---|
| `scripts/plot_cycles.py` | CLI `plot_cycles.py <数据.csv> <要求.json> <输出目录>` performing column mapping, active-mass unit conversion, charge/discharge separation, retention & CE calculation, dual-panel vector `figure.svg` rendering, and `result.json` output. |
| `examples/self_test.py` | Synthesizes a multi-cycle battery test CSV (with active mass in mg, missing cycle gap, charge/discharge steps) in `tempfile`, runs `plot_cycles.py`, and verifies specific capacity, retention, CE, `figure.svg` vector primitives, and honest missing-cycle reporting. |

---

## 2-Step Execution Workflow

### Step 1 — Run `plot_cycles.py` on Case Inputs (1 call)
```bash
SKILL_DIR="/skills/weekly-skill"
python3 "$SKILL_DIR/scripts/plot_cycles.py" \
  /input/<data.csv> \
  /input/<requirements.json> \
  /app/output
```
### Step 2 — Verify `/app/output/figure.svg` & `/app/output/result.json`
Confirm `figure.svg` renders both voltage-capacity profiles and cycle performance + Coulombic efficiency with exact units (`mAh/g`, `V`, `%`), and `result.json` records computed retention and any missing data honestly.
