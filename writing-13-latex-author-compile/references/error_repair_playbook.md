# LaTeX Error Repair & Template Migration Playbook (v3)

This playbook covers all six core LaTeX engineering challenges: package/source structure, math/units, wide/multi-page tables, bibliography convergence, template migration, and cascade error triage.

---

## 1. Source Structure & Recommended Package Load Order
Load preamble packages in conflict-free order (`geometry` early, `hyperref` late, `cleveref` last):
1. `\usepackage[margin=2.5cm]{geometry}` (or template-managed margins — never override journal class geometry)
2. `\usepackage{xcolor}` (before `colortbl`/`tikz`/`hyperref`)
3. `\usepackage{amsmath,amssymb,mathtools,amsthm}` (define theorem environments after `amsthm`)
4. `\usepackage{siunitx}`
5. `\usepackage{graphicx}` (plus `subcaption` — **never** combine `subfig` and `subcaption`!)
6. `\usepackage{booktabs,tabularx,multirow,longtable,threeparttable}`
7. `\usepackage[numbers,sort&compress]{natbib}` (or `\usepackage[backend=biber,...]{biblatex}` — never mix both)
8. `\usepackage[hidelinks]{hyperref}`
9. `\usepackage[capitalize,noabbrev]{cleveref}` (must follow `hyperref`)

**Engine rule**: For CJK (`ctex`, `xeCJK`, `fontspec`) or raw UTF-8 Greek/accented characters, compile with **`xelatex`** or **`lualatex`** and remove `\usepackage[utf8]{inputenc}` / `\usepackage[T1]{fontenc}`.

---

## 2. Math Formulas, Numbering, Units & Chemistry
- Prefer `\begin{equation}` or `\begin{align}` with `\label{eq:...}` and `\eqref{eq:...}` instead of deprecated `$$...$$` or `eqnarray`. Suppress intermediate line numbers with `\nonumber`.
- **Units & chemistry**: Keep units upright (`\SI{808}{nm}` or `\qty{808}{nm}`, `\mathrm{mol\,kg^{-1}}`), physical variables italic (`$T$`, `$P$`), and chemical species upright (`\mathrm{CO_2}`, `\mathrm{H_2O}`).
- **`siunitx` v2 vs v3**: Older TeX Live images use v2 (`\SI`, `\si`), while newer ones also support v3 (`\qty`, `\unit`). When porting legacy files or targeting unknown TeX Live snapshots, `\usepackage{siunitx}` with `\SI`/`\si` (or explicit `\mathrm{...}`) avoids undefined macro errors unless `\qty` is verified available.
- **Text-mode underscores/percents**: Escape `_`, `%`, `&`, `#` as `\_`, `\%`, `\&`, `\#` in prose, or wrap URLs/paths in `\url{...}` / `\texttt{...}`.

---

## 3. Wide Tables, Multi-Page Tables & Floats
- **Never mask overflow with `\resizebox{\textwidth}{!}{...}`**: It shrinks body text below readable font size. Instead:
  - Use `\begin{tabularx}{\linewidth}{@{}l X S[table-format=2.1]@{}}` with `X` wrapping columns and `@{}` trimming side padding.
  - Wrap tabular headers in `{Header}` inside `siunitx` `S` columns so text headers don't break decimal alignment.
  - For narrow margins or tight conference two-column tables (`table*`), switch `\small` or `\footnotesize` + `\setlength{\tabcolsep}{4pt}`.
- **Multi-page tables**: Use `\begin{longtable}` with `\endfirsthead` and `\endhead` (and avoid wrapping `longtable` inside a `table` float!).
- **Float placement**: Prefer `[htbp]` instead of strict `[h]`, or `\FloatBarrier` (`placeins`) between major sections; avoid `Float too large for page` by splitting oversized figures/tables.

---

## 4. Citations, Cross-References & Multi-Pass Convergence
- **Duplicate labels / dangling refs**: Fix duplicate `\label{...}` before assuming Pass 3 failed; verify every `\ref{...}` / `\eqref{...}` matches an exact `\label{...}`.
- **BibTeX vs Biber**:
  - `\bibliography{refs}` + `\bibliographystyle{...}` (or `natbib`) → run `engine` → `bibtex <stem>` → `engine` → `engine`.
  - `\addbibresource{refs.bib}` + `\usepackage{biblatex}` → run `engine` → `biber <stem>` → `engine` → `engine`.
- **Inspect `.blg` and `.pdf` text**: Even if `pdflatex`/`xelatex` returns exit code 0, check `.blg` for missing `.bib` entries and audit extracted PDF text for literal `??` or `[?]`.

---

## 5. Journal, Conference & CJK Template Migration
- **Standard classes (`IEEEtran`, `acmart`, `elsarticle`, `sn-jnl`, `ctexart`)**: Check availability first with `kpsewhich <class>.cls`. Keep template-mandated metadata blocks (`\begin{IEEEkeywords}`, `\ccsdesc`, `\cortext`, etc.) intact.
- **Chinese / Bilingual (`ctexart`, `ctexbook`, `xeCJK`)**: Probe installed fonts with `fc-list :lang=zh`. If proprietary fonts (SimSun/Times New Roman) are missing in Linux containers, configure installed fallbacks (e.g., `Noto Serif CJK SC`, `FandolSong`, `AR PL UMing CN`) or `ctex` Linux fontset (`fontset=fandol` / `fontset=ubuntu`) and record font substitutions in `change_records` & `build_environment`.
- **Missing proprietary `.cls`/`.sty`**: If `kpsewhich` confirms a required custom publisher class is absent and not bundled in `/input/`, **never fake success** — test structural integrity, set `status: "partial"`, and report the exact missing `.cls` and `kpsewhich` evidence in `uncertainty`.

---

## 6. Cascade Error Triage & Reproducible Build Reporting
- **Fix Pass 1 Root Cause First**: One unclosed `{`, missing `\end{tabular}`, or undefined macro in line 40 often triggers 10–30 cascading errors later (`Extra }`, `Runaway argument`, `! Emergency stop`). Always fix the earliest root cause (`primary_root_causes`) and immediately rebuild.
- **Record Reproducible Provenance**: Populate `build_environment` in `result.json` with exact `engine`, `engine_version`, `reproduce_commands`, `passes`, `loaded_packages_and_classes` (parsed from `.log`), and system fonts used.
