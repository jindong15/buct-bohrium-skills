# Scientific Chart, Spectrum, Statistical Plot & Scale-Bar Protocol (Reading 02)

## 1. Evidence-Tier Classification
Every extracted value in `result.json` MUST be tagged with one of:
- `directly_readable`: printed numeric tick/data label or value from an accompanying source table.
- `calibrated_estimate`: computed via `--mode calibrate` from pixel coordinates against verified axis ticks or a scale bar (include `±1px` resolution tolerance).
- `unreported_or_unreadable`: occluded curves, missing error-bar definitions (`SD`/`SEM`/`CI`), missing units, or figure captions lacking image pixels (`unreported_missing_pixels` — NEVER fabricate).

## 2. Chart-Type Checklist
- **Line / Scatter / Kinetics**: Axis scale (`linear` vs `log10` vs `dual-y`), exact units, legend-to-curve mapping, calibrated `(x, y)` series, peak/onset/crossover values.
- **Spectra (UV-Vis / PL / FTIR / XRD / XPS / Raman)**: Wavelength/wavenumber/2θ/BE unit, peak centers, relative/normalized intensities, baseline shifts.
- **Bar / Box / Violin**: Group/treatment labels, bar height or median/IQR, explicit error-bar definition (`±SD` vs `±SEM`), significance brackets (`* p<0.05`, `** p<0.01`, `ns`).
- **Microscopy (SEM / TEM / Confocal)**: Scale-bar pixel length -> physical unit (`nm`/`μm`), particle size or feature counts with tolerance.
- **Accompanying Tables**: Extract ALL rows and columns from `.csv`/`.tsv`/`.json`/`.md`/`.pdf` without dropping headers or footnotes.
